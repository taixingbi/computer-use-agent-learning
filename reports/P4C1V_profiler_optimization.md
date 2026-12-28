# P4-C1-V resource profiler optimisation

**Decision (protocol §9.3): CONDITIONAL GO.**

The lean configuration P1 meets every overhead and signal criterion:

| Criterion | Result | Bound |
|---|---|---|
| CPU | **0.30% of one core**; upper 95% bound 0.35% (3 paired blocks) | ≤ 1% |
| Peak RSS | 26 MB | ≤ 60 MB |
| Samples delivered | 99.4% | ≥ 99% |
| Each controller-required signal | Present in 100% of samples | ≥ 99% |

The only remaining condition is the one the rule names: on LM Studio, per-request KV eviction is still **estimated** (model B), not measured or runtime-reported. That is a property of the runtime, not of the profiler.

**Code and data:**
- `experiments/p4c1v/profiler_lean.py` (a subclass; the shared sampler in `src/adaptive_memory/runtime/observability.py` is unchanged);
- `results/p4c1v/profiler/paired_overhead.json` and the per-block files.

## 1. What cost 1.05%

The P4-C1 sampler has two threads.

**The fast 1 Hz loop** reads:
- memory, pressure and swap;
- the LLM worker's footprint, CPU and disk counters;
- GPU utilisation (in-process IOKit);
- thermal state;
- system disk counters.

**The slow thread, every 5 s,** did two process-wide operations:
1. **LM Studio pid refresh:** `psutil.process_iter` over every process, reading each one's executable path and full command line (to find the LLM and embedding workers);
2. **background scan:** `proc_pid_rusage` on every readable process (the footprint of all other apps).

Over a 180 s block, P0's slow thread used 1.37 s of CPU and the fast loop 0.45 s. The slow thread is about 75% of the overhead, matching the P4-C1 estimate of 0.79% for the scan.

## 2. Configurations and paired measurement

**Configurations.** The fast loop is identical in all three.

| Configuration | Slow thread |
|---|---|
| **P0 (P4-C1)** | Full pid refresh and background scan every 5 s |
| **P1 (lean)** | Every 5 s, only a liveness check of the already-known LM Studio pids. A full refresh only if one of them has exited, or every 60 s. Background scan every 60 s |
| **P2 (minimal)** | As P1, with no background scan |

**Design** (protocol §11):
- 3 repetitions of the 4 blocks B, P0, P1 and P2, in rotated order, 180 s each.
- Each block runs in a fresh subprocess, so `getrusage` isolates it.
- Baseline B is the same subprocess sleeping.
- Condition: LM Studio with qwen loaded and idle, nothing else running (2026-12-23, 11:14–11:50, after the holdout).

**Results.** Overhead is block CPU minus the paired baseline (B ≈ 0.0001%).

| Configuration | Overhead per repetition (% of one core) | Mean | Upper 95% (t, n = 3) | Peak RSS | Delivered (minimum) | Controller signals present | Background footprint present |
|---|---|---|---|---|---|---|---|
| P0 (P4-C1) | 1.043, 1.049, 0.993 | **1.03** | 1.11 | 26.5 MB | 99.4% | 100% | 100% of samples |
| **P1 (lean)** | 0.327, 0.292, 0.290 | **0.30** | **0.35** | 25.9 MB | 99.4% | 100% | 66% (first 60 s of each block have none yet) |
| P2 (minimal) | 0.320, 0.283, 0.284 | 0.30 | 0.35 | 25.9 MB | 99.4% | 100% | 0% |

**P0 replicates P4-C1:** 1.03% here, 1.05% there.

**Lean costs the same as minimal.** P1 and P2 differ by 0.007%, so a 60 s background scan is essentially free. P1 is the recommended configuration: it keeps the background-app diagnostic at a 60 s cadence.

**Recommendation:**
- Use P1 for future runs.
- Pid changes are still caught within 5 s, because each LM Studio reload changes the worker pid and the liveness check sees it.
- The P4-C1-V holdout itself ran with P0, the unchanged sampler, so its sessions are comparable with P4-C1.

**Controller-required signals** (protocol §11):
- available memory, pressure, swap and swap growth;
- LLM worker footprint;
- GPU device utilisation;
- thermal state;
- system and LLM-worker disk counters.

Each was present in every fast sample of every P1 and P2 block.

## 3. Metric classification

The P4-C1 inventory (`results/p4c1/profiler/inventory.json`, 34 metrics) is carried forward unchanged. The P4-C1-V additions:

| Metric | Class | Source | Note |
|---|---|---|---|
| Engine SSD writes per session | measured | per-process `ri_diskio` counters (LLM worker), summed over worker restarts | Holdout: 8.2–18.6 GB per session; 93.0 GB over the smoke and 6 sessions. System-wide 168 GB |
| Profiler CPU, RSS and delivery | measured | `getrusage` in an isolated subprocess | This report |
| Gate inputs (lost-prefix tokens, queued loss) | estimated | model B plus the scheduler's dispatch history | Logged per decision |
| **Per-request eviction bytes, LM Studio** | **estimated** | model B record accounting (14 MiB per evicted 256-token chunk), checked against cached tokens (704/704) | The runtime's `lifetime_evicted_mib` appears only on sparse log lines. **Not measured per request** |
| KV state bytes, llama.cpp slot API | measured | state-file size and the server's `n_written` in the save response | See the backend audit. There, eviction is an explicit action by the caller, not an inference |
| KV state bytes, MLX library | measured | `mx.get_active_memory` before and after drop (P4-C1) | Library level, not inside LM Studio |

**Class counts.** The 34 P4-C1 metrics are unchanged. The new rows add 2 measured, 1 estimated and 2 backend-specific measured metrics.

**Unavailable without root:**
- GPU power, temperature and clocks;
- per-process GPU memory;
- the SSD controller cache.

On unified memory, GPU in-use memory and the worker footprint are never summed.

## 4. Decision

| Criterion (§9.3) | Required | Observed (P1) | |
|---|---|---|---|
| CPU (mean and upper 95%) | ≤ 1% of one core | 0.30% / 0.35% | pass |
| RSS | ≤ 60 MB | 26 MB | pass |
| Delivered | ≥ 99% | 99.4% | pass |
| Controller signals | ≥ 99% each | 100% | pass |
| Classification | complete | complete | pass |
| Per-request eviction measured or runtime-reported on this backend | yes | **no** (LM Studio: estimated) | condition |

**CONDITIONAL GO.**

**What would make it GO:** a backend where eviction is an explicit, reported action. The llama.cpp slot API (backend audit) is one. Profiling such a backend would make eviction measured by construction. That is not done here.
