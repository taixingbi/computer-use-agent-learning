# P4-C1 device-aware resource profiler

**Decision (protocol §9.3): CONDITIONAL GO.** Two reasons:
1. **Overhead bound narrowly failed:** profiler CPU was **1.05%** of one core at 1 Hz, against a ≤ 1% bound. The other two bounds pass: RSS 28 MB (≤ 60 MB) and 99.3% of samples delivered (≥ 99%).
2. **Eviction is not fully runtime-reported:** KV eviction is available per request only as an estimate. The runtime's own eviction counter is logged sparsely (about 20 lines per session).

The metric classification itself is complete.

**Code:** `experiments/p4c1/profiler.py`, built on the P4-A sampler (`src/adaptive_memory/runtime/observability.py`). It is passive: no root, no setting changes.

**Results:** `results/p4c1/profiler/`:
- `inventory.json`: classification and a live reading;
- `overhead.json`: a 10-minute 1 Hz idle run, LM Studio with qwen loaded and idle;
- `sessions.json`: per-session summary of the 5 evaluation sessions.

## 1. Metric inventory

There are 34 metrics:

| Class | Count |
|---|---|
| Measured | 21 |
| Runtime-reported | 3 |
| Estimated | 4 |
| Unavailable | 6 |

**Unified memory.** On this Mac, CPU and GPU share one physical memory. The GPU driver's in-use memory and the LLM worker's footprint count the same pages and are never summed.

| Category | Metric | Class | Source | Value or behaviour observed in P4-C1 |
|---|---|---|---|---|
| CPU | Utilisation, load, core counts | measured | psutil / `getloadavg` / sysctl | 10 cores (4 performance + 6 efficiency). System CPU 4.5–5.0% mean per session; LLM worker 10–14% of one core |
| GPU | Device utilisation | measured (undocumented, system-wide) | IORegistry AGX PerformanceStatistics | 20–37% session mean; 84–96% while a request is in flight; 1.4% idle |
| GPU | In-use memory | measured (driver view of unified memory) | Same | ≤ 8.9 GB |
| GPU | Inference latency | measured | Client stream timing + server cached tokens | See the scheduling report |
| GPU | Power, temperature, clocks | **unavailable** | Need root (powermetrics/SMC) | Not attempted |
| Memory | Physical memory | measured | `hw.memsize` | 24,576 MiB |
| Memory | Process footprint (LLM worker) | measured | `proc_pid_rusage` phys_footprint (includes Metal) | ≤ 9.9 GB |
| Memory | Available memory | **estimated** by the OS (free + inactive pages) | host_statistics64 | See §3: noisy |
| Memory | Pressure | measured | `kern.memorystatus_vm_pressure_level` | 1 (normal) throughout |
| Memory | Swap use and growth | measured | `vm.swapusage` | About 1.58 GB in use (pre-existing). Growth 0–10 MB per session |
| KV cache | Store budget | runtime-reported | Server log (budget / `cap_mib`) | 1,792 MiB |
| KV cache | Store used, records, lifetime evicted MiB | runtime-reported, **sparse** | Server log "VLM prompt cache disk usage" | About 20 lines per session (roughly after warm-up and at a few points per run), not per request |
| KV cache | Estimated footprint | estimated | Model B record accounting | Matches the runtime-reported used MiB within a median of 5 MiB (60 comparable lines; max 168 MiB, where the log line falls between saves) |
| KV cache | Cached tokens per request | runtime-reported | Server log, aligned per request | 750/750 aligned |
| KV cache | Residency per session | estimated | Model B | Exact against cached tokens, 640/640 |
| KV cache | Eviction events | estimated per request; runtime lifetime counter sparse | Residency shortfall of revisits; `lifetime_evicted_mib` | Runtime counter up to 4,950 MiB (about 4.8 GiB) per run on HS |
| KV cache | KV bytes in RAM; pin, evict and resize controls | **unavailable** | No split or API exposed | — |
| SSD | Free capacity | measured | statvfs | 683 of 926 GiB free |
| SSD | System read/write volume | measured | IOKit block-storage counters | Writes 12–35 GB and reads 38–43 GB per session |
| SSD | Engine read/write volume | measured | Per-process counters (`ri_diskio`) | Engine **wrote 11.5–17.5 GB per session** (its KV store) and read 31–40 GB (mostly model reloads at each cache reset) |
| SSD | KV-file throughput and I/O latency | measured | `offload_cost.py`, `ssd_aging.py` | Cold read 5.0–11.6 GB/s; 16 KiB random read P50 about 0.09 ms (offloading-cost report) |
| SSD | Engine cache-file size | measured | `lsof` after each session | 1.23–2.10 GB. It can exceed the 1,792 MiB (1.88 GB) budget: the unlinked file is not compacted |
| SSD | Controller cache | **unavailable** | Outside the OS view | Inferred from read speeds (offloading-cost report §3) |
| Thermal | OS thermal state | measured (OS indicator, not a temperature) | NSProcessInfo | 0–1 in every session. "Fair" (1) appeared in sessions 3 and 5. **Not evidence of throttling** |
| Thermal | Time under load | measured | Share of sampler ticks with a request in flight | 0.2–0.3 of session time |
| Thermal | First-after-idle effect | measured | First request after ≥ 2 s idle vs same-class requests | Geometric-mean first-token ratio 1.07 (n = 90 requests) |
| Thermal | Temperature, clocks | **unavailable** | Need root | Not attempted |

## 2. Overhead (10 min, 1 Hz, idle)

| Measure | Result | Bound |
|---|---|---|
| Process CPU (user + system) | 6.31 s in 600 s = **1.05%** of one core | ≤ 1% — **fails** |
| — of which: fast 1 Hz loop | 1.53 s (0.26%) | — |
| — of which: the all-process background scan every 5 s | 4.75 s (0.79%) | — |
| Peak RSS | 28 MB | ≤ 60 MB — passes |
| Samples delivered | 596 / 600 (99.3%) | ≥ 99% — passes |
| Per-sample cost during the evaluation sessions | About 3.1 ms | — |

**How to meet the bound (not tested, so not claimed as a result).** The overhead is dominated by the optional background-application scan. With the scan disabled or slowed to every 30 s, the fast loop alone would be about 0.3% of a core.

## 3. Signal quality: available memory

| Condition | Mean | SD | Range | P95 step between samples |
|---|---|---|---|---|
| Idle, qwen loaded (600 samples) | 9,618 MiB | 164 MiB | 9,194–9,853 MiB | 48 MiB |
| Evaluation sessions | — | 1,409–1,706 MiB | minimum 4,488 MiB | — |

During sessions the swings come from model reloads and file cache. The macOS "available" estimate (free + inactive pages) moves by hundreds of MiB at idle and by GiB under load, while pressure stays at 1. It is not usable as a precise control signal without calibration, which was not attempted here. Pressure level and swap growth were stable.

## 4. Findings relevant to tiering

- **The engine store's write volume is large, even though its size is capped:** 11.5–17.5 GB written per 37-minute evaluation session, and 16–21 GB per P4-C session (max_tokens = 1, heavier miss rates).
  - The protocol's statement that "disk writes are bounded by the runtime's 1.75 GiB store" describes the store's **size**, not its write volume. That is corrected here.
  - SSD write volume belongs in the controller's cost (μ in `docs/DEVICE_ADAPTIVE_KV_TIERING.md`).
- **The runtime-reported store usage is consistent with model B,** so model B can stand in for a per-request store-usage counter that the runtime doesn't provide.
- **GPU utilisation is about 90% while a request is in flight and about 1% at idle.** It is a usable busy/idle indicator, but it is system-wide.
- **Thermal:** within one 37-minute session, the OS thermal state never passed "fair". The first-after-idle penalty is small (1.07×).
