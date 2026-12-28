# P4-C: KV-cache offloading feasibility (isolated proof of concept)

**Date:** 2026-12-22, 18:34–18:36, on AC power. LM Studio models were unloaded for the run, and `qwen/qwen3-vl-8b` (8192 context, parallel 4) was restored afterwards (`results/p4c/offload/restore_check.json`).
- **Script:** `experiments/p4c/offload_poc.py`, run with the installed engine's own Python (`app-mlx-generate-mac26-arm64@45`, Python 3.11.9, `mlx` 0.32.5, `mlx_vlm` 0.8.3), read-only.
- **Model:** `gemma-4-E4B-it-MLX-4bit` (load 3.9 s).
- **Raw results:** `results/p4c/offload/poc.json` (full run), `poc_smoke.json` (1K smoke).
- **Data:** synthetic seeded word-list text only. HF offline flags were set, so there was no network access.

This is the protocol §11 test. The capability audit (`reports/P4C_offloading_capability_audit.md`) found that real KV export and restore are supported by the engine's public library calls, so no backend change was needed.

## What was tested

For 4,096- and 8,192-token prefixes, with 3 repetitions each:
1. **Prefill.** Chunked prefill (2,048-token steps) of the prefix into a fresh cache: the recompute cost.
2. **Export.** Every layer cache's `state` (K and V arrays) and `meta_state` are written with `mx.save_safetensors`, then fsync'd.
3. **Drop.** The in-memory cache is dropped, and MLX active memory is measured before and after.
4. **Read back:**
   - **warm:** a plain read straight after the write;
   - **cold:** the same bytes rewritten through an `F_NOCACHE` descriptor with fsync, then read through `F_NOCACHE`.
5. **Restore.** `mx.load` and `Cache.from_state`, with classes and meta read from the file.
6. **Correctness.** The same 128-token suffix and 16 greedy decode steps are run on the restored cache and on a reference cache built by recomputing the prefix from scratch.

## Results (mean, with range over 3 repetitions)

| | 4K prefix | 8K prefix |
|---|---|---|
| Serialized file size | 172 MB (164 MiB of state) | 239 MB (228 MiB) |
| Memory reclaimed when the in-memory cache is dropped | 164 MiB | 228 MiB |
| Export (serialize + write + fsync) | 28 ms (19–38) | 29 ms (26–33) |
| Read, warm | 23 ms (15–32) | 27 ms (19–35) |
| Read, `F_NOCACHE` copy | 23 ms (18–30); 5.4–9.0 GB/s | 30 ms (25–38); 5.9–9.0 GB/s |
| Deserialize + `from_state` | 10 ms (7–12) | 11 ms (9–14) |
| **Restore total (cold read + deserialize)** | **32 ms (25–42)** | **41 ms (34–52)** |
| Offload + restore total | 60 ms (50–79) | 70 ms (62–81) |
| Recompute prefill, this standalone script | 4.18 s (3.99–4.40) | 11.37 s (9.47–13.93) |
| Recompute (cold TTFT) in LM Studio's engine (P4-B-V) | 2.10 s | 4.21 s |
| Suffix prefill on restored cache vs reference | 0.146 vs 0.145 s | 0.192 vs 0.222 s |
| max \|Δ logit\|, restored vs recomputed reference | **0.0** (all reps) | **0.0** (all reps) |
| Greedy tokens identical (16 steps) | **3/3** | **3/3** |

### What the correctness result shows

- **Bit-identical.** The restored cache produces the same logits and the same 16 greedy tokens as recomputing the prefix.
- **No silent recomputation.** On the restored cache, the suffix takes 0.15–0.19 s, the same as on the in-memory reference and far below the 4–14 s a re-prefill would take.

### Break-even

**Formula.** Offloading beats evicting and recomputing when `t_export + π · t_restore < π · t_recompute`. That is, when the revisit probability π exceeds `t_export / (t_recompute − t_restore)`.

**Measured costs.** Taking LM Studio's own recompute (conservative, because it is faster than this script's):

| | 4K | 8K |
|---|---|---|
| Break-even revisit probability | about 1.3% | about 0.7% |
| Restore speedup over recompute | about 65× | about 103× |

**Interpretation:**
- On this device, SSD offload pays for itself in latency for any prefix with more than a percent or two chance of being reused.
- The binding costs are SSD occupancy (170–240 MB per prefix) and write volume, not time.
- Repeated offload of the same prefix also accumulates I/O: about 0.2 GB written per 8K prefix per offload.

## Interpretation and caveats

1. **The runtime already does this.** LM Studio's store restores serialized KV from an SSD-backed file in every cross-session revisit. P4-B-V's 0.28 s (4K) and 0.33 s (8K) revisit TTFTs include this restore plus about 261 suffix tokens. This PoC isolates and confirms the mechanism outside LM Studio, with explicit timing and a correctness check.
2. **The store keeps more per prefix than the minimal state:**
   - minimal state: 164 MiB (4K) and 228 MiB (8K);
   - the engine store: about 210 MiB (4K) and 434 MiB (8K), from P2-G/P4-B-V record sizes.

   The engine keeps a sliding-window record for every 256-token chunk, so that it can restore at any chunk boundary (prefix sharing and branch restores). Storing only the final state would fit about 1.9× more 8K prefixes in the same 1.75 GiB budget, but would lose arbitrary-boundary restores. This is a design trade-off for a future tiering controller, not something P4-C changes.
3. **Was the read really from SSD?** It is not verified.
   - `F_NOCACHE` was set on both the rewrite and the read, and the observed 5–9 GB/s is plausible for this machine's internal SSD.
   - Without root (`purge`), it cannot be proven that no unified-buffer-cache page served the read.
   - The read is reported as "F_NOCACHE read" and not as a guaranteed cold-media read.
4. **The standalone script prefills more slowly than LM Studio's engine** (about 1.0 vs 0.51 ms/token at 4K), and its 8K recompute times rose over the repetitions (9.5 → 13.9 s). The break-even above therefore uses LM Studio's faster recompute. The rise is not attributed to heat, because temperature was not measured.
5. **Memory reclaimed is MLX active memory.** It does not cover OS-level page cache or compressed memory. With unified memory, a page-cached file still uses the same physical memory until the OS drops it.
6. **Scope:**
   - one model, single sequence, 4K and 8K;
   - 3 repetitions each (6 runs in total);
   - no concurrency;
   - no long-horizon SSD wear measurement.
