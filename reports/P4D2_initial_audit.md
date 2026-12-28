# P4-D2 initial audit (Phase A)

**Date:** 2026-12-24, 06:28–07:10 EST.

**Scope:** what P4-D2 inherits from P4-D1 (`c470d59`, decision D17), what the runtime guards and profiler can and cannot measure, and the defects found before the freeze.

**Protocol:** [docs/P4D2_PROTOCOL.md](../docs/P4D2_PROTOCOL.md). The gates and selection rule were committed in `c414e8e` before any detector result was seen.

## 1. Reviewed

| Item | Finding relevant to P4-D2 |
|---|---|
| [P4D1_final_decision.md](P4D1_final_decision.md) | Prediction NO-GO, persistence CONDITIONAL GO, resource control NO-GO, recovery GO. These stand. |
| [P4D1_resource_control.md](P4D1_resource_control.md) | The external-use rule responds to a real 2 GiB co-tenant in 0.8–1.5 s. It also cut the budget with no co-tenant (D2 failure) because of +586 MB of unrelated growth, relative to a fixed start-of-run baseline. |
| [P4D1_controller_ablation.md](P4D1_controller_ablation.md) | Under inference, the rule's rolling SD was about 0.7 GB, and its budget sat at the floor 55–68% of the time outside pressure windows. P4-D1 *attributed* this to non-atomic sampling; it was not tested. |
| [DEVICE_ADAPTIVE_KV_TIERING.md](../docs/DEVICE_ADAPTIVE_KV_TIERING.md) §7 | Framework Predict → Detect & React → Recover; the COMPACT incremental store; verified restore. |
| `src/adaptive_memory/runtime/resource_monitor.py` (P3-R1 lean profiler) | host_statistics64, pressure level, swap, proc_pid_rusage: user-level only, no root. Unchanged. |
| `src/adaptive_memory/runtime/mem_workload.py` (P3-R2 allocator) | Incompressible anonymous mmaps with its own guards. **Defect for this use:** `held_mb` is reported only when a target is reached (§3). |
| `experiments/p4d0/run_mlx.sh` | AC check, unload all LM Studio models, `caffeinate -i -s`, restore and record. Reused unchanged, inside the new `run_p4d2.sh`. |
| [P3R_dynamic_resource_pressure.md](P3R_dynamic_resource_pressure.md) §7 | No OS metric met the P3-R reliability rule. The kernel pressure level stayed at 1 across the safe range. Between-request readings were less noisy on dev, but holdout did not reproduce this. |
| [P4A_resource_observability.md](P4A_resource_observability.md) | The allocator's footprint tracks held memory to within 1 MB after a constant base. Available memory is not a reliable attribution signal. |

## 2. Measurement capability

| Quantity | Status in P4-D2 |
|---|---|
| System memory counters (wired, anonymous, purgeable, compressor, free, inactive, file-backed), swap, pressure level, `memorystatus_level` | measured, 4 Hz, user-level |
| Own phys_footprint (read before and after each system read) | measured |
| MLX allocator active and cache bytes | measured (MLX API) |
| Co-tenant phys_footprint (ground truth only, never shown to detectors) | measured, from Amendment 0 |
| Device-level bytes written, all processes (IOKit `IOBlockStorageDriver` statistics) | **measured, new.** It is user-level; P4-D1 counted only store bytes. |
| Engine-process bytes written (proc_pid_rusage) | measured |
| GPU utilisation, temperature, power, KV bytes inside the footprint | **not available**; never filled in |

## 3. Defects found and fixed before the freeze

1. **Co-tenant acknowledgements are late.** `held_mb` is sent only on "reached". During a 512 MiB/s ramp, labels from it lag by up to 4 s, which would *understate* detection latency.
   - **Fix (Amendment 0):** ground truth = the co-tenant's measured footprint minus its base.
   - The two development traces recorded before the fix are relabelled by linear interpolation between each command and its acknowledgement.
2. **CPU co-tenant did not run in the first development trace.** multiprocessing's spawn mode cannot pickle a function defined in `-c` code.
   - **Fix:** fork context. Verified: 4 workers at 100% CPU, about 6 MB each, all reaped on stop.
   - The first trace's CPU segment is treated as inference-only (protocol §5.1).
3. **Sampler thread name clash.** `Sampler._stop` shadowed `threading.Thread._stop`, and the first probe attempt crashed at exit with no data. It was renamed; that attempt wrote 0.37 GB at device level, which is in the ledger.

## 4. Development findings that shape the design

Source: first development trace, `results/p4d2/dev/probe_dev.json`. 2,283 samples at 4 Hz; 381 synthetic requests on gemma-4-E4B.

- **The sampler thread keeps time during MLX inference:** lateness P99 10 ms, maximum 51 ms.
- **The P4-D1 noise is not from non-atomic sampling:** skew is 0 MB on every sample. The noise comes from MLX/Metal moving our own memory between accounting classes during GPU work:

| Signal | Idle | No co-tenant, inference |
|---|---|---|
| wired | 2,484 MB | 8,555 MB |
| anonymous | 10,030 MB | 4,490 MB |
| own footprint SD | 7 MB | 1,900 MB |

  The footprint does not cancel these moves exactly, so `external` has an SD of about 400 MB during inference against about 100 MB idle.
- **Absolute headroom is dominated by our own inference:** 7,390 ± 1,845 MB with no co-tenant, against 8,583 ± 110 MB idle. A 1.5 GiB co-tenant moves it less than inference does.
- **The kernel pressure level** reached warn (2) only at 3,584 MiB of co-tenant memory. It is a guard, not a control signal, as P3-R found.
- **"High" level:** by the frozen rule, the development ramp stopped at 3,584 MiB (pressure warn), so "high" = 3,072 MiB. Swap did not grow during the ramp.
- **Background drift within a run:** about ±500 MB in `external` with no co-tenant.
- **Swap before P4-D2:** 1,596 MB. It rose to 1,915 MB during the first, crashed probe attempt, most likely while gemma was loading with LM Studio unloaded (the in-run guard takes its baseline after the load). It stayed at 1,915 MB through both later development runs. The protocol adds a cumulative stop at +1,024 MB.

## 5. Baseline numbers carried forward (not re-measured)

| Item | Value |
|---|---|
| P4-D1 full controller P95 TTFT vs LRU | 0.969 [0.908, 1.173] |
| Incremental bytes per appended turn | −75 to −81% |
| Incremental end-to-end bytes | −15% |
| Verified recovery, P4-D1 | 0 wrong outputs, against 10–12 per unverified policy |
| P4-D1 cumulative writes | about 61.1 GB, 1.8% over its 60 GB cap |
