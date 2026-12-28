# P4-D0 Phase C: programmable MLX KV-cache control

**Decision: GO under the frozen gates (C1–C6 all pass).** The minimal harness performs KEEP, OFFLOAD, RESTORE, EVICT and RECOMPUTE explicitly. Restored states continue bit-identically, multiple states stay isolated, and the memory of an offloaded state is returned to the OS. That last point holds at the median and only after `mx.clear_cache`, and the measurement carries large allocator transients (section 3).

**Setup.**
- Model: `gemma-4-E4B-it-MLX-4bit` (the study model; LM Studio's copy, read-only).
- Runtime: the installed MLX engine Python (mlx 0.32.5, mlx_vlm 0.8.3).
- Isolation: every LM Studio model was unloaded during the run.
- Run: 2026-12-23 19:21–19:26 EST, on AC power. Swap stayed at 1,604 MB (no growth) and pressure at 1. LM Studio was restored afterwards.

Code: `experiments/p4d0/kvctl.py` (the store), `mlx_cache_tests.py` (the tests), `analyze_mlx.py` (the gates). Results: `results/p4d0/mlx/full.json`, `full_gates.json`.

## 1. Operations

| Operation | Implementation | Verified by |
|---|---|---|
| KEEP | arrays stay referenced by the store | isolation test: 4 resident states |
| OFFLOAD | `save_safetensors` + fsync + SHA-256; drop references; `mx.clear_cache` | file bytes, process disk counter, memory at 3 levels |
| RESTORE | optional SHA-256 check → `mx.load` → `from_state`; typed `MissingState` / `CorruptState`; never falls back by itself | greedy continuation vs recomputed reference; cold-read proof (`mincore` = 0 pages) |
| EVICT | drop references + delete file | file absent; memory |
| RECOMPUTE | prefill the full token history | recovery output identical to reference |

Nothing here forks or patches the inference engine. The store uses public MLX and mlx_vlm APIs from outside.

## 2. Correctness and cost

Medians over 5 repetitions per size. Every restore is from a file verified cold (0 resident pages), 30/30.

| Prefix | State | File | Recompute | Offload write + fsync | Cold restore, unverified | Cold restore, SHA-256 verified | Verified / recompute | Identical continuations | Max \|Δlogit\| |
|---|---|---|---|---|---|---|---|---|---|
| 1K | 56.0 MB | 56.0 MB | 0.932 s | 70 ms | 14.9 ms | 42.0 ms | 0.045 | 5/5 | 0.0 |
| 2K | 112.0 MB | 112.0 MB | 1.975 s | 103 ms | 21.4 ms | 60.6 ms | 0.031 | 5/5 | 0.0 |
| 4K | 164.0 MB | 164.0 MB | 4.294 s | 121 ms | 29.1 ms | 82.0 ms | 0.019 | 5/5 | 0.0 |

- State size grows sub-linearly (56 → 112 → 164 MB): most Gemma-4 layers use a 512-token sliding window, and 18 layers share KV.
- SHA-256 verification roughly triples restore time, but restore stays 2–5% of recompute.
- Isolation passed:
  - 4 independent 1K states were kept, offloaded and restored in the order 0, 1, 3, 2;
  - each matched its own reference exactly (Δlogit 0) and no other reference.

## 3. Memory release at three levels

Each sample is taken at a settled point: `mx.clear_cache`, unless stated otherwise, then 0.2 s.

| Prefix | Active-memory drop / state | Footprint drop on logical release (no `clear_cache`) | Allocator cache after logical release | OS footprint drop after OFFLOAD + `clear_cache` (median) | OS drop / state |
|---|---|---|---|---|---|
| 1K | 1.01 | −38 MB (none) | 84 MB | 46 MB | 0.82 |
| 2K | 1.00 | −56 MB (none) | 168 MB | 112.5 MB | 1.00 |
| 4K | 1.00 | −16 MB (none) | 164 MB | 148 MB | 0.91 |

The three levels behave differently:
- **Logical release** (dropping the Python reference) frees nothing visible to the OS. MLX moves the buffers into its allocator cache.
- **Allocator reuse.** After a logical release, building a new same-size state added +0.03 MB of footprint: the cached buffers were reused.
- **OS-visible reclamation** happens only after `mx.clear_cache`, and is then typically 82–100% of the state's bytes.

**Caveat on measurement noise.** `phys_footprint` includes Metal buffers and is noisy:
- In 2 of 15 trials, the "settled" sample after prefill was 1.1–1.9 GB above baseline. Those buffers were released by the next `clear_cache`.
- In the allocator-reuse test, the footprint stayed 1.77 GB above its starting value after the final `clear_cache`.
- Over the whole run the footprint ended 288 MB above its post-load value.

So OS-visible release is real and usually complete, but not instantaneous or guaranteed by a single call. A controller should treat OS-level headroom as observed, not assumed.

## 4. Repeated-offload amplification

5 rounds of OFFLOAD + RESTORE on an unchanged 2K state (112 MB):

| Mode | File bytes | Process disk counter |
|---|---|---|
| naive (always rewrite) | 560.0 MB (5.00×) | 560.0 MB |
| skip-clean (an intact file of the same version exists) | 112.0 MB (1.00×) | 112.0 MB |

**Dirty appends remain the real cost.** After an append, the state must be rewritten in full; there is no delta format. Each of 3 appends of 128 tokens grew the state by 2 MB but required a 59–63 MB rewrite (about 30× write amplification).

The first post-restore rewrite was smaller than the live state (59 vs 112 MB). Restored arrays are compact, while live caches carry step padding.

## 5. Failure behavior

All failures were injected on the harness's own files only.

| Injected failure | Verified restore | Unverified restore | Recovery (RECOMPUTE) output |
|---|---|---|---|
| file missing | `MissingState` | `MissingState` | identical |
| truncated to 50% | `CorruptState` | `CorruptState` (load error) | identical |
| 256 bit flips in the data half | `CorruptState` (checksum) | **loads silently; continuation wrong (max \|Δlogit\| 20.3)** | identical when verified |
| zeroed 64-byte header | `CorruptState` | `CorruptState` (load error) | identical |

Recovery cost was 2.4–2.6 s for a 2K history, equal to a recompute.

The one case that defeats an unverified restore is payload corruption. safetensors does not checksum its data, so a store without its own checksum serves wrong output without any error. This is why the Phase D recovery stage verifies before use.

## 6. Gates

| Gate | Criterion | Result | Pass |
|---|---|---|---|
| C1 | identical tokens, \|Δlogit\| ≤ 1e-3 | 15/15, 0.0 | yes |
| C2 | isolation 4/4 | 4/4 | yes |
| C3a | active-memory drop ≥ 90% of state | ≥ 100% | yes |
| C3b | median OS footprint drop ≥ 50% of state, every size | 82% / 100% / 91% | yes |
| C4 | verified cold restore ≤ 0.25 × recompute at 2K and 4K | 0.031 / 0.019 | yes |
| C5 | verified restore detects every injection; recoveries identical | 4/4 detected, 4/4 identical | yes |
| C6 | skip-clean 1 write per unchanged state; naive one per round | 1.00 vs 5.00 | yes |

## 7. SSD writes

- Full run: 3,635 MiB (3.81 GB) of file bytes, against 3,643 MiB on the process disk counter.
- Development smokes, all 3 attempts: 2,759 MiB (2.89 GB).
- Phase C total: 6.7 GB, within the frozen ≤ 10 GB budget.

## 8. Limitations

- One model, one device, one MLX version.
- Synthetic text.
- This is a library harness, not a server: no HTTP interface, no concurrency, no batching.
- Footprint attribution covers the whole process; KV bytes are known exactly only at the array level.
- Cold reads are achieved by dropping our own file's pages. No system-wide cache control is used.
