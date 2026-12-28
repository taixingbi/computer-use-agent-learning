# P4-D1 Phase C: incremental KV persistence on the MLX cache

**Phase C gates:** C1, C2, C3 and C4 **pass**; C5 (secondary) **passes**. Coverage is incomplete under the write cap (§3, §5).

**Persistence decision:** **CONDITIONAL GO**. It needs C1–C4 to pass, and Phase E's E6 failed (§6): in the Phase E trace, most offloads were a session's first, so the byte savings shrank to 15%.

**Run details:**

- Scripts `experiments/p4d1/kvdelta.py` (store), `persist_tests.py` (part 1), `persist_part2.py` (part 2, Amendment 1) and `analyze_persist.py`.
- Results in `results/p4d1/persist/`, merged into `analysis.json`.
- Protocol §6, plus Amendment 1.

## 1. Validated cache semantics (before implementation)

For gemma-4-E4B, `language_model.make_cache()` returns 24 cache layers: 20 `RotatingKVCache` (sliding window 512, keep 0) and 4 `KVCache`. The other 18 layers share KV.

| Cache type | Behaviour on update | Consequence |
|---|---|---|
| `KVCache` | writes only the new positions | a delta is the new positions; old ones never change |
| `RotatingKVCache`, multi-token | buffer put in temporal order, trimmed to the newest 511, new entries appended (`_idx` = L) | the buffer is the newest L entries |
| `RotatingKVCache`, 1-token (decode) | overwrites slot `_idx` in place; measured: L = 512, `_idx` = 3 after 3 decode steps from offset 600 | the buffer is **rotated**; naive appending would be wrong |

In both rotating cases the physical buffer is a fixed function of the newest L entries T: it is T when `_idx` = L, and T[L−_idx:] ++ T[:L−_idx] otherwise. Each entry's K/V is written once.

**Store design:**

- Each delta stores the newest min(S, L) entries per layer, in temporal order, plus (offset, `_idx`, L).
- The base stores raw physical buffers.
- Restore rebuilds each rotating layer by rotation.

**A defect found and fixed before the freeze:** reordering rotated buffers on save gave semantically correct but bit-different downstream K/V once decoding resumed.

**Not supported (asserted):**

- `keep` > 0;
- other cache types, which are saved whole.

## 2. Formats

| Format | Each save writes |
|---|---|
| FULL | the whole state (P4-D0 format) |
| CHUNKED | KVCache layers as 256-token chunks, each complete chunk written once; rotating layers whole every save |
| APPEND | base, then a delta per save |
| COMPACT (primary incremental format) | APPEND with a fresh base after every 4 deltas; old files deleted |

- Every file is fsynced and has a SHA-256 in the manifest; the manifest bytes are counted.
- Verified restore checks every chunk.
- Partial recovery: at the first bad delta, restore the valid prefix and prefill the remaining tokens.

## 3. Correctness (C1)

- **Cases:** 33 of the 36 planned (prefix length × seed × format) completed; missing (not run, write cap): 4K/seed 7003 for FULL, CHUNKED and APPEND.
- **Per case:** a 1K, 2K or 4K prefix, then 8 turns, each a 96-token extend plus 16 greedy decode tokens. After every save there was an offload and a verified restore.
- **Result:** 297 saves, every one **bit-equal on all 24 layers** to a never-offloaded reference (keys, values, offset, `_idx`). All 33 final 16-token continuations were identical.

## 4. Bytes, latency and footprint (C2, C3, C5)

All values are medians over seeds, except "mean" bytes. Restores are verified, from files just written (likely warm in the page cache).

| Prefix | Format | Base (MB) | Bytes per turn, mean (MB) | Write amplification (median) | Save (ms) | Restore after turn 8 (ms) | On disk after turn 8 (MB, files) | Recompute of the same history (s) |
|---|---|---|---|---|---|---|---|---|
| 1K | FULL | 58.7 | 46.0 | 7.16 | 31.6 | 23.1 | 52.4 (1) | 2.02 |
| 1K | CHUNKED | 58.7 | 24.5 | 3.80 | 23.3 | 23.4 | 52.4 (33) | 2.07 |
| 1K | APPEND | 58.7 | 6.43 | 1.00 | 12.5 | 50.5 | 110.2 (9) | 2.11 |
| 1K | COMPACT | 58.7 | 11.5 | 1.00 | 12.2 | 32.1 | 66.2 (4) | 2.40 |
| 2K | FULL | 117.4 | 62.8 | 9.78 | 42.3 | 34.3 | 69.2 (1) | 5.08 |
| 2K | CHUNKED | 117.5 | 24.5 | 3.80 | 23.5 | 30.8 | 69.2 (49) | 4.92 |
| 2K | APPEND | 117.4 | 6.43 | 1.00 | 13.8 | 74.5 | 168.9 (9) | 5.00 |
| 2K | COMPACT | 117.4 | 13.6 | 1.00 | 13.0 | 40.5 | 83.0 (4) | 5.02 |
| 4K | FULL | 171.9 | 96.3 | 15.0 | 64.7 | 47.5 | 102.8 (1) | 8.82 |
| 4K | CHUNKED | 172.0 | 24.5 | 3.80 | 25.9 | 48.0 | 102.8 (81) | 8.86 |
| 4K | APPEND | 171.9 | 6.43 | 1.00 | 16.5 | 107.3 | 223.4 (9) | 8.85 |
| 4K | COMPACT | 171.9 | 17.8 | 1.00 | 13.6 | 53.7 | 116.5 (4) | 8.05 |

Write amplification = bytes written per save ÷ K/V bytes of the 112 tokens appended since the previous save.

| Ratio (gate) | 1K | 2K | 4K |
|---|---|---|---|
| COMPACT / FULL mean bytes per turn (C2: ≤ 0.30) | 0.250 | 0.216 | 0.185 |
| COMPACT / FULL restore after turn 8 (C3: ≤ 2.0) | 1.39 | 1.18 | 1.13 |
| COMPACT restore / recompute (C3: ≤ 0.25) | 0.013 | 0.008 | 0.007 |
| COMPACT / FULL on-disk footprint (C5: ≤ 1.5) | 1.26 | 1.20 | 1.13 |
| APPEND / FULL bytes per turn (secondary) | 0.140 | 0.102 | 0.067 |
| APPEND / FULL restore (secondary) | 2.18 | 2.17 | 2.26 |
| CHUNKED / FULL bytes per turn (secondary) | 0.533 | 0.391 | 0.255 |

The 4K figures use the seeds that completed for each format (FULL, CHUNKED and APPEND seeds 7001–7002; COMPACT seeds 7001–7003. The COMPACT 4K restore ratio is 1.13 with all three seeds).

**Findings:**

- **Bytes.** A delta for a 112-token turn is 6.43 MB at every prefix length, with write amplification ≈ 1.00. FULL rewrites 46–96 MB per turn (write amplification 7–15), growing with the history.
- **Restore cost of APPEND.** Uncompacted APPEND restores take about 2.2× FULL's. The base keeps the long rotating buffers of the first multi-token prefill, which are later trimmed, so a restore reads about 2× the bytes. COMPACT bounds that at 1.2–1.4× FULL, and all restores stay ≤ 1.3% of recompute.
- **CHUNKED** is limited by the rotating layers, which must be rewritten whole: 20 of the 24 cache layers, and most of the bytes for this model.

## 5. Integrity and recovery (C4) and memory release

### Verified mode: C4 pass

28 damage cases were run on our own files at a 2K prefix, after a base and 4 turns (5 saves):

- APPEND and COMPACT: 4 cases × 3 seeds each;
- FULL and CHUNKED: 2 cases × seed 7001 each.

| Format | Damage | Outcome (all detected) |
|---|---|---|
| APPEND, COMPACT | 256-byte flip in the base | restore refused (SHA mismatch) → full recompute (6 / 6) |
| APPEND, COMPACT | flip in a middle delta | **partial restore**: valid prefix + prefill of the rest (6 / 6) |
| APPEND, COMPACT | middle delta deleted | partial restore (6 / 6) |
| APPEND, COMPACT | last delta truncated to half | partial restore (6 / 6) |
| FULL, CHUNKED | flip in the newest file | restore refused → recompute (2 / 2) |
| FULL, CHUNKED | newest file deleted | restore refused → recompute (2 / 2) |

- **Detection:** 28 / 28. Silent wrong states: **0**. Recovered without an exception: 28 / 28.
- **Partial restores** re-prefilled only 112–336 tokens, with a median of 0.59 s. A full recompute of the same 2.5K-token history takes about 5 s (§4).
- **Continuations after recovery:**
  - The 16-token greedy continuation matched the never-offloaded reference in 20 of 28 cases.
  - All 8 mismatches are seed 7002, **including its full-recompute cases**.
  - The cause is numerical, not a persistence defect: re-prefilling decoded tokens in one multi-token pass is not bit-identical to building them one token at a time, and seed 7002's greedy path is sensitive to that.
  - So recovery is *detected and semantically valid*. It is not guaranteed bit-identical when decoded tokens are rebuilt. This is recorded, not gated.

### Unverified mode (`verify=False`)

Under the write cap only 2 of the planned 12 cases ran (Amendment 1, item e). A bit flip in the newest FULL file and in the newest CHUNKED file was **restored without any error** and gave a different continuation, so the state was silently wrong in 2 / 2. That matches the dev-seed smoke: 6 / 6 flips were undetected without verification, and deletes and truncations always failed loudly. Verification is therefore what makes incremental persistence safe; the format alone does not.

### Memory release

At a 2K prefix plus 3 turns, with state 60.2 MB: after an offload and `mx.clear_cache()`, the process `phys_footprint` fell by **60.25–60.27 MB in every format** (1.00× the state bytes), and MLX active memory fell by 60.25 MB.

### Skipped (write cap, Amendment 1)

- 10 of the 12 unverified damage cases;
- the 4K/seed 7003 cases for FULL, CHUNKED and APPEND.

Part-2 writes were 6.47 GB of its 6.5 GB budget.


## 6. In the controller (Phase E, E6)

- With COMPACT, PRR-INC wrote **0.848×** PRR's bytes (95% CI 0.819–0.872), at P95 TTFT 1.03×, with 0 failed and 0 wrong outputs. The gate required ≤ 0.50, so **E6 fails**.
- The per-turn saving (75–81% per appended turn) applies only to the second and later offloads of a session. In the Phase E trace, most offloads are a session's first: 110 of 150 offload writes were never restored, and detected damage forces a fresh base.
- See [P4D1_controller_ablation.md](P4D1_controller_ablation.md) §4.

## 7. Limitations

- One model and its cache layout (keep = 0, two cache types).
- The store sits in the library harness; no server integration.
- Restores were warm.
- Partial recovery prefills the missing tokens in one multi-token pass, so it is not bit-identical when the missing tokens had been decoded one at a time.
- The manifest is held in memory, and written only for accounting.
- Phase C writes were capped (Amendment 1), so some planned items did not run; they are listed above.
