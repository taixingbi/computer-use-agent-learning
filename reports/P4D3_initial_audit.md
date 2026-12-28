# P4-D3 initial audit: MLX allocator cache

Date: 2026-12-24. Engine: LM Studio's bundled MLX Python, MLX **0.32.5**, mlx_vlm, gemma-4-E4B-it-MLX-4bit. Hardware: Apple M5, 24 GB unified memory, recommended working set 19.07 GB. Probe: `experiments/p4d3/audit_probe.py`, result `results/p4d3/audit/audit.json`.

## 1. P4-D2 evidence re-read

- **P4-D2 `enforce()` already called `mx.clear_cache()` after every shed**, and the store's `evict()` clears too.
- Yet the 4 Hz samples show the MLX cache building up between clears:

| P4-D2 policy | MLX active P50 (MB) | MLX cache P50 / P95 / max (MB) | Footprint P50 / P95 (MB) |
|---|---|---|---|
| FIXED (s21) | 6,851 | 366 / 2,802 / 3,285 | 8,295 / 10,873 |
| D2 (s21, s22) | 6,713–6,755 | 408–413 / 2,930–3,365 / 3,422–3,446 | 8,171–8,201 / 11,074–11,191 |
| LRU (s21) | 7,186 | 552 / 3,475 / 5,116 | 9,018 / 11,335 |

- So the cache that builds up between clears is **3–9× the 360 MB KV budget**, and LRU is not the only source. The "2.5 → 4.2 GB" summary in P4-D2 understated how general the effect is.

## 2. Allocator API and semantics (installed headers, not assumptions)

| Question | Answer | Source |
|---|---|---|
| APIs | `get_active_memory`, `get_cache_memory`, `get_peak_memory`, `reset_peak_memory`, `clear_cache`, `set_cache_limit`, `set_memory_limit`, `set_wired_limit`, `synchronize`, `device_info` | `mx.*` (0.32.5) |
| Active versus cached | *Active* = bytes in buffers held by live arrays. *Cache* = Metal buffers whose arrays were freed, kept in a size-keyed pool for reuse. A cached buffer is reused only for a request between its size and min(2× size, size + 2 pages) | `buffer_cache.h` (`reuse_from_cache`) |
| What `clear_cache()` releases | Every pooled buffer (`BufferCache::clear()` frees each). Active buffers are never in the pool, so weights and live KV cannot be released by it | `allocator.h`, `buffer_cache.h` |
| Thread safety | Allocator state is behind one mutex. A buffer goes to the pool only when its array is freed, which MLX does after the GPU work that uses it completes | `allocator.h`. The ordering is inferred from MLX's design, and was confirmed only by the stress test below |
| Synchronisation | Not required for correctness by the API. P4-D3 policies still call `mx.synchronize()` first and clear only between requests | Design choice |
| Default limits | Memory limit 22.8 GB (1.5 × recommended working set, capped). The cache limit defaults to the memory limit, so on this machine MLX will not trim the cache for its own limit before roughly 17–18 GB in use (measured below) | `memory.h` doc; measured |
| OS pressure awareness | No API or documented hook. Nothing indicates MLX releases cache on OS memory pressure | Headers; tested in Phase B S6 |

## 3. Probe results

| Check | Result |
|---|---|
| Cache after clear = 0 | 3/3 (8,573 MB → 0 in 114 ms; 73 MB in 0.7 ms; 3 MB in 0.4 ms) |
| Active unchanged by clear | 3/3 |
| Tokens identical: 32 greedy tokens, with clears between prefill and decode and mid-decode | yes |
| Live KV fingerprint identical after clears | yes |
| Weight fingerprint identical (start and end of probe) | yes |
| **Concurrent stress:** 374 clears from another thread every 5 ms during prefill + decode (not a policy) | no error; tokens and KV fingerprint identical |
| **OS-visible release:** 6,061 MB cleared, measured 1 s later | footprint −6,096 MB; system non-reclaimable memory −6,098 MB; 61 ms |
| Idle cache, no pressure, 20 s | 6,061 MB unchanged; footprint unchanged |
| Reallocation cost: 1,024-token prefill after a clear against warm, 4 alternations | 0.915–0.925 s against 0.916–0.948 s (no penalty) |

**Growth without clearing.** Twelve new sessions with prefix lengths 512–1,152, each evicted after its request:

| After prefill # | 1 | 2 | 4 | 6 | 8 | 10 | 11 | 12 |
|---|---|---|---|---|---|---|---|---|
| Cache (MB) | 831 | 2,027 | 4,120 | 6,065 | 7,767 | 9,831 | 10,748 | 10,230 |
| Footprint (MB) | 8,297 | 9,493 | 11,587 | 13,531 | 15,233 | 16,984 | 17,901 | 17,383 |

- **With a clear after each request**, the cache measured before the clear was 807–1,240 MB and the footprint stayed at 7.9–8.3 GB.
- **Prefill time was the same with and without clearing**, 0.76–1.37 s, apart from one 2.31 s outlier without clearing.
- **The growth is not a leak.** Prefills of different lengths cannot reuse each other's buffers (the size-match rule above). The pool fell back slightly at about 17.3 GB of active plus cached memory, consistent with an internal limit near 0.95 × the recommended working set (18.1 GB). That figure is inferred; the constant is not in the headers.
- **But this machine cannot afford it.** Other processes held about 10.3 GB before the model loaded.
- **Resident size (`ri_resident_size`) is not usable for MLX memory.** After loading it read 6,025 MB, then fell to 1,140 MB while active memory stayed at 6.5 GB. Most Metal buffer memory is evidently not counted as resident. P4-D3 uses phys_footprint, plus the MLX counters for attribution.

## 4. Safety event during the audit

- **What happened:** swap used rose from **2,741 MB to 5,556 MB**, and the run's device writes were **3.21 GB**, mostly swap-out.
- **Causes:**
  1. My first weight fingerprint cast whole parameter arrays to uint32, which put 7.5 GB of temporaries into the cache. It was cleared before the next stage, but footprint briefly reached 14.9 GB.
  2. The growth-without-clearing stage took footprint to 17.9 GB.
- **No harm beyond swap:**
  - pressure stayed at level 1 (normal) throughout;
  - there was no co-tenant and no out-of-memory event;
  - LM Studio was restored healthy;
  - swap used fell back to 4.9 GB within minutes.
- **Corrective actions, before any other run:**
  - the weight fingerprint now works in 32 MB slices;
  - every later stage without clearing has a safety cap (clear at available < 4 GiB or footprint > 15 GB);
  - the harness guard in Phases C/D aborts a run at 64 MiB of swap growth;
  - the phase stop is re-based to the post-audit swap value (5,148 MB) with a 1,024 MiB limit;
  - the audit's 3.21 GB is charged to the P4-D3 write ledger.
- **What I don't count it as:** a pressure or stability result. It was an uncontrolled probe, not an experiment.

## 5. Signals available

| Signal | Status |
|---|---|
| MLX active, cache, peak memory | Measured (MLX API) |
| Process phys_footprint | Measured (proc_pid_rusage) |
| Process resident size | Measured, but **not meaningful for Metal memory** (above) |
| System available, compressor, wired, anonymous, purgeable | Measured (host_statistics64) |
| Kernel pressure level, swap | Measured (sysctl) |
| GPU device utilisation % | Measured, OS-reported (IOKit AGXAccelerator `PerformanceStatistics`, user-level), 1 Hz |
| Power, energy, temperature | **Unavailable** without root. Process CPU seconds is the only energy proxy |
| KV bytes | Measured (sum of K/V array bytes) |

## 6. Consequences for the design

1. **The default allocator is the dangerous baseline.** It can hold more than 10 GB of unused memory on a machine with about 14 GB to spare, so policy A must run under a guard, and its trips are an outcome.
2. **Clearing is cheap:** about 10 ms per GB, with no measurable reallocation penalty for prefills of this size. A latency regression is therefore not expected from the clear itself, but must be measured.
3. **The P4-D2 detector measures external pressure** (`used − own footprint`). It cannot see self-inflicted cache growth, so a pure pressure trigger may never fire when the risk is our own cache. This motivated hypothesis H3 and the secondary policy CS (§§4 and 6 of the protocol), registered before any policy run.
4. **`set_cache_limit` is MLX's built-in bound.** It is included as secondary comparator L.
