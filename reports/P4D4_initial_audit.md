# P4-D4 Phase A: repository state and MLX cache-limit API audit

**Date:** 2026-12-24, 13:10–13:40 EST. **Probe:** `experiments/p4d4/audit_probe.py` → `results/p4d4/audit/audit.json` (one engine session, 82 s).

## 1. Repository state

- `HEAD` = `7f942a0` (P4-D3 final report), working tree clean, matching the reported latest commit.
- P4-D3 reports, protocol and results read before any change: `P4D3_final_decision`, `_initial_audit`, `_allocator_characterization`, `_cache_clearing`, `_pressure_results`, `P4D2_final_decision`, `DEVICE_ADAPTIVE_KV_TIERING.md`, `RESEARCH_DECISIONS.md` (D19), `P4_ROADMAP.md`.
- P4-D3 code reused unchanged: sensors, `MemStore`, fingerprints, the P4-D3 workload generator (`experiments/p4d3/{common,wl}.py`).
- **Environment at start:** AC power, battery 100%, no thermal warnings, swap 3,557 MB (below the P4-D3 end value), LM Studio idle with `qwen/qwen3-vl-8b`.

## 2. Installed implementation

- **MLX 0.32.5** in the LM Studio engine Python (`app-mlx-generate-mac26-arm64@45`), Apple M5, 24 GiB, recommended working set 19.07 GB.
- **API:** `mx.set_cache_limit(limit: int) -> int` (also `mx.metal.set_cache_limit`), `get_cache_memory`, `get_active_memory`, `get_peak_memory`, `reset_peak_memory`, `clear_cache`, `set_memory_limit`, `set_wired_limit`. There is **no getter** for the cache limit; the setter returns the previous value.
- **Header** (`include/mlx/memory.h`): "If using more than the given limit, free memory will be reclaimed from the cache on the next allocation. To disable the cache, set the limit to 0. The cache limit defaults to the memory limit."
- **The binary has no `.cpp`.** The allocator logic was read from the public upstream source at the same tag (`mlx/backend/metal/allocator.cpp`, v0.32.5) and every behaviour that matters was then checked empirically (§3):

```
constructor:   block_limit_ = min(1.5 * max_recommended_working_set, 0.95 * memory_size)
               gc_limit_    = min(0.95 * max_recommended_working_set, block_limit_)
               max_pool_size_ = block_limit_                       // the cache limit's default
set_cache_limit(L):  lock; swap(L, max_pool_size_); return old     // trims nothing
free(buf):     lock; active -= len; if (cache_size < max_pool_size_) recycle_to_cache(buf) else release(buf)
malloc(n):     lock; buf = reuse_from_cache(n)     // a pooled buffer in [n, min(2n, n + 2 pages))
               if miss: if (active + cache + n >= gc_limit_) release_cached_buffers(active + cache + n - gc_limit_)
                        allocate a new buffer
               active += len
               if (cache_size > max_pool_size_) release_cached_buffers(cache_size - max_pool_size_)
release_cached_buffers(k): if k >= 0.9 * pool: clear everything; else free least-recently-used buffers until k freed
```

## 3. Answers to the eight questions

| # | Question | Answer | Evidence |
|---|---|---|---|
| Q1 | Does the limit apply to cached or total memory? | **Cached (unused) buffers only.** Total use is bounded separately by the memory limit and the GC limit | Source; probe: active memory unchanged by every trim |
| Q2 | Are active tensors, weights and live KV excluded? | **Yes.** Only freed buffers enter the pool | Active change during the lazy-trim test: +4.0 MB (the probe's own 4 MiB array). Weights fingerprint equal before and after all stages. Tokens, KV fingerprints and restore fingerprints identical at default, 1 GiB, 256 MiB and 0 |
| Q3 | Can it be set before model initialisation? | **Yes** | Set to 512 MiB before `load()`; returned the default; cache max 0.03 MB during the 6,486 MB load |
| Q4 | Does a change require synchronisation? | **Not for memory safety.** The setter holds the allocator mutex, and trims touch only unused buffers | 328 changes (0 / 256 MiB / 1 GiB / default) from another thread every 5 ms during a 1,024 prefill + 32 decode: no error, tokens identical. Stress only: P4-D4 changes limits only at safe points |
| Q5 | Minimum supported value? | **0** (disables caching: every freed buffer is released). 1 and 4,096 accepted. −1 and 2^70: `TypeError` (size_t binding) | Probe |
| Q6 | Enforced in prefill, decoding and KV restoration? | **Yes, at each allocation**, whichever phase allocates | 50 Hz tracker per phase (§4) |
| Q7 | Can allocator memory exceed the limit transiently? | **Yes, by one freed buffer, until the next allocation.** A free is recycled whenever the cache is below the limit, however large the buffer. Lowering the limit trims nothing until the next allocation | C256: 754 MB after a 1,024-token prefill (one ≈ 512 MiB logits buffer), 61 MB after the next decode. C1024: 1,614 MB peak during a 4K recompute. Lazy test: limit lowered 22.8 GiB → 256 MiB with 3,188 MB cached: unchanged for 0.5 s, then 0 after one 64-byte allocation (≥ 90% had to go, so the whole pool was cleared) |
| Q8 | Is the limit process-local? | **Yes** (per-process allocator singleton) | A child process reported the default 24,481,313,587 B while the parent was at 512 MiB. The parent's limit was unchanged after the child set 0 |

- **Largest single buffer in this workload:** the full-sequence logits. 262,144 vocabulary × 2 bytes × chunk length gives 512 MiB for 1,024 tokens and 1 GiB for the 2,048-token chunks used in W1 recomputes.
- That size is the basis of the frozen overshoot allowance of 1,152 MiB (gate E1a in the protocol).

## 4. Per-phase enforcement and cost (single probe, n = 1 per cell; descriptive)

**Cache maximum at 50 Hz, then at the end of the phase (MB):**

| Phase | default* | C1024 | C256 | C0 |
|---|---|---|---|---|
| prefill 1,024 | 603 / 1,115 | 566 / 1,115 | 271 / 754 | 0 / 0 |
| decode 32 | 61 / 61 | 1,016 / 1,016 | 61 / 61 | 0 / 0 |
| extend to 4,096 | skipped (headroom) | 1,042 / 1,024 | 290 / 750 | 0 / 0 |
| KV export / restore | 26 / 31 | 1,024 / 1,024 | 145 / 161 | 0 / 0 |
| recompute (4,112 tokens) | 543 / 1,201 (1,072 tokens) | 1,614 / 1,024 | 264 / 320 | 0 / 0 |

\* The default reference clears between phases, so its numbers are per phase, not cumulative. Its 4K stage was skipped by the audit's own safety rule (it needed ≥ 10 GiB headroom; 9.0 GB was available).

**Active peak (MB):** 7,485 for a 1,024 prefill and 8,274 for the 4K extension, against 6,486 of weights, identical across limits. **The cache limit does not bound active temporaries.**

**Time (s), same requests:**

| Phase | C1024 | C256 | C0 |
|---|---|---|---|
| prefill 1,024 | 0.913 | 0.927 | 0.940 |
| extend to 4,096 | 3.029 | 3.058 | 3.117 |
| recompute 4,112 | 4.187 | 4.114 | 4.259 |
| decode 16 (long) | 0.695 | 0.632 | 0.700 |

- **C0 is about 2–3% slower** on prefill and recompute.
- The others are within noise (n = 1).

**OS visibility of a trim:**
- In the lazy test, footprint fell from 10,613 to 7,429 MB (−3,184 MB, for 3,188 MB trimmed).
- Headroom rose from 7,009 to 10,133 MB.

## 5. Correctness in the probe

| Check | Result |
|---|---|
| Tokens (decode 32, decode 16 at 4K context, decode 16 after restore) | Identical across C1024, C256 and C0. Decode 32 also identical to the default |
| KV fingerprints after decode and after recompute | Identical across limits |
| Restored KV fingerprint equals exported | 4 / 4 configurations |
| Weights fingerprint | Unchanged after every configuration and at the end |

- **Why the default differs on the long-context checks:** the default skipped its 4K stage, so its later checks used a shorter history. The default is not compared on those items; this is not a mismatch.

## 6. Safety and writes

| Item | Value |
|---|---|
| Swap | 3,557 → 3,557 MB |
| Pressure | Normal throughout |
| Minimum headroom | 7,009 MB (lazy test, before the trim) |
| AC power | Yes, throughout |
| Device writes (all processes) | 0.326 GB |
| Process writes | 290 MB, mostly the three 88 MB KV state files (deleted at the end) |

- The default-limit stage grew the cache by 3.2 GB in three bounded prefills. No unrestricted growth was run.
- **Background memory is higher than in P4-D3.** Other processes held about 9.3 GB non-reclaimable before our load, against about 5.5 GB in P4-D3. After loading the model, about 5.2 GB was left above the 4 GiB guard.
- That is less margin than P4-D3 had, and it is not controlled, so it is recorded per run.

## 7. Consequences for the protocol

1. **What the limit bounds and what it does not:**
   - it bounds the cache, but only up to one buffer and only at the next allocation;
   - it does not bound active temporaries or total process memory.
   - So enforcement gate E1a allows one 2,048-token logits buffer (1,152 MiB), and E1b requires the cache to be at the limit most of the time.
2. **0 is supported** and is included as a correctness-only configuration (C0).
3. **Limits are set before each run at a safe point,** in the serving process (process-local).
