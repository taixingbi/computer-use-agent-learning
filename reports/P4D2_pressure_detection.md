# P4-D2 Phase B: pressure detection

**Decision for detection: GO under the frozen gates.** B1–B5 all pass on three holdout traces.

**What passed.** The detector selected on development data has three parts:

- the median-filtered rise in external non-reclaimable use;
- hysteresis;
- a slowly adapting baseline.

On holdout it produced **0 false triggers** in 0.31 h of negative time, which covered:

- normal inference;
- idle;
- a CPU-heavy co-tenant;
- release tails.

It detected **18 of 18 real memory events**, with a median latency of 2.0 s after the co-tenant reached 1 GiB. The P4-D1 rule, on the same traces, triggered falsely **139** times.

**Limits:**

- 0.31 h of negatives bounds the false-trigger rate only to ≤ 9.8 per hour (95%, Poisson).
- The detection margin is narrow. In one trace the filtered rise in negatives reached 758 MB, against the 1,000 MB threshold.

**Run details:**

| Item | Detail |
|---|---|
| Protocol | §§2–5, Amendment 0 |
| Selection | `experiments/p4d2/select_detector.py` → `results/p4d2/dev/selection.json` |
| Evaluation | `experiments/p4d2/eval_detection.py` → `results/p4d2/holdout/detection_eval.json` |
| Development traces (pre-freeze) | `results/p4d2/dev/probe_dev{,2}.json` |
| Holdout traces | `results/p4d2/holdout/probe_h{11,12,13}.json` |
| Holdout runs | 07:04–07:37 EST, 2026-12-24, after the freeze at `ba8d9b8`. AC power; every LM Studio model unloaded; LM Studio restored and verified after each run. |

## 1. What is real

| Item | Status |
|---|---|
| Memory pressure | **Real.** A separate process held incompressible anonymous memory: 1,536 MiB (moderate), 2,048 MiB (sustained, and three 6 s bursts at maximum rate), and 3,072 MiB (high). |
| CPU co-tenant | **Real.** 4 busy processes, about 6 MB each. |
| Signals | **Real**, user-level: host_statistics64, pressure level, swap, our own phys_footprint, MLX allocator counters. Sampled at 4 Hz on a thread; lateness P99 ≤ 11 ms. |
| Inference load | **Real**, continuous gemma-4-E4B prefill and decode on synthetic text: 307–327 requests per trace. |
| Ground truth | The co-tenant's **measured** footprint (Amendment 0). No detector sees it. |
| Evaluation | Offline, on recorded traces, with the same code that runs online. Every detector sees identical samples. |

The labels never use a synthetic budget change as "pressure".

## 2. Why inference looks like memory pressure (development, confirmed on holdout)

| Quantity (SD over negative samples) | Inference | Idle | CPU co-tenant |
|---|---|---|---|
| `external` (P4-D1 signal) | 386–571 MB | 122–417 MB | 289–374 MB |
| Own footprint | 1,378–1,726 MB | 7 MB (dev) | — |
| Absolute headroom | 1,386–1,664 MB | 44–110 MB (dev) | — |

- **The noise is not from non-atomic sampling,** which was P4-D1's hypothesis. The footprint read before and after each system read differed by 0 MB in every dev sample.
- **The mechanism.** While MLX runs, Metal moves our own memory between wired (2.5 GB idle → 8.6 GB busy) and anonymous pages. Our phys_footprint swings by about ±1.5 GB and does not cancel those moves exactly. The residual noise in `external` is several hundred MB, with a level offset of up to about 800 MB between busy and idle (dev seed 2).
- **Absolute headroom is dominated by our own inference.** A 1.5–2 GiB co-tenant moves headroom less than one long prefill does.
- **Background drift from other processes:** about ±500 MB within a 10-minute run.

## 3. Holdout results (3 traces; 0.306 h of negative samples; 9 non-burst and 9 burst events)

| Detector | False episodes (per h; 95% upper) | Sample FPR | Precision | Recall | Non-burst events | Bursts | Median latency from 1 GiB (from command) | Median recovery | Negative time at floor | Update P99 |
|---|---|---|---|---|---|---|---|---|---|---|
| **sustained (frozen D2)** | **0** (0; ≤ 9.8) | **0.000** | **1.000** | 0.932 | **9 / 9** | **9 / 9** | **2.0 s** (4.75 s) | 3.0 s | 0.0% | 0.6 µs |
| D1_external (P4-D1) | 139 (454; ≤ 521) | 0.360 | 0.567 | 0.999 | 9 / 9 | 9 / 9 | 0.0 s (2.5 s) | 2.75 s | 5.3% | 9.9 µs |
| combined (sustained ∨ headroom < 1.5 GB ∨ pressure ≥ 2) | 1 (3.3; ≤ 15.5) | 0.001 | 0.998 | 0.932 | 9 / 9 | 9 / 9 | 2.0 s | 3.0 s | 0.1% | 0.7 µs |
| headroom (`h_on` 2,586 MB) | 0 | 0.000 | 1.000 | 0.007 | 2 / 9 | 0 / 9 | 23.3 s | 0.1 s | 0.0% | 0.2 µs |
| os_pressure (level ≥ 2) | 1 (3.3; ≤ 15.5) | 0.001 | 0.429 | 0.001 | 1 / 9 | 0 / 9 | 35.0 s | 0.0 s | 0.1% | 0.1 µs |

- **Sampling cost:** one 4 Hz sample, all reads, P99 0.27 ms.
- **Sustained detector, per event:**
  - latency from reaching 1 GiB is 1.5–2.75 s;
  - latency from the co-tenant command is 1.75–5.5 s, which includes the 2 s the 512 MiB/s ramp takes to reach 1 GiB;
  - recovery after release is 2.75–3.5 s.
- **D1_external's false episodes, by segment:** 59 during plain inference, 26 during the CPU co-tenant, 2 during idle, and 52 in the gaps between positive events inside the pressure blocks.
- **Combined's and os_pressure's one false episode** was the kernel pressure level staying at warn just after the high co-tenant released (trace 11).
- **Margin of the sustained detector.** The largest filtered rise in negatives was 231, 273 and 758 MB in traces 11, 12 and 13, against `t_on` = 1,000 MB. The 99th percentile was 99–183 MB. Trace 13's 758 MB came within 242 MB of a false trigger.

## 4. Gates (protocol §5.5)

| Gate | Result | Value |
|---|---|---|
| B1 specificity | **pass** | 0 false episodes; FPR 0.0% (gate 0 and ≤ 0.5%) |
| B2 sensitivity | **pass** | 9 / 9 non-burst events; 9 / 9 bursts (gate all, and ≥ 2/3) |
| B3 latency | **pass** | median 2.0 s from 1 GiB (gate ≤ 2.5 s); median recovery 3.0 s (gate ≤ 6 s) |
| B4 overhead | **pass** | update P99 0.6 µs (gate ≤ 0.5 ms); sample P99 0.27 ms (gate ≤ 5 ms) |
| B5 vs P4-D1 | **pass** | 0 vs 139 false episodes; equal non-burst TPR (1.0) |

**Detection: GO.**

## 5. Interpretation

1. **What made the difference is attribution plus filtering, not a new signal.**
   - The signal is the same P4-D1 external-use estimate.
   - Three changes remove the false triggers:
     - a robust centre (median of 8) instead of the conservative `mean + 2·SD`;
     - a magnitude threshold above the inference noise (1 GB rise instead of a proportional cut from the first MB);
     - a persistence requirement (4 consecutive samples) with hysteresis.
   - A slow baseline (τ = 120 s while off; frozen while on) absorbs background drift without absorbing a 75 s co-tenant.
2. **The two "absolute" signals the brief suggested do not work on this machine:**
   - **Headroom** is dominated by our own MLX working set. A threshold below the inference noise catches only the 3 GiB events, and late.
   - **The kernel pressure level** changes only near the safety limit, around 3–3.5 GiB of co-tenant memory here. It is a guard, not a detector, as P3-R found.
3. **Combining them adds no recall and adds a false trigger.** The pressure level lingered at warn after a release. The frozen choice, the simpler sustained detector, was the better one.
4. **The cost is latency.** Detection comes about 2 s after the co-tenant reaches 1 GiB, about 4.75 s after it starts. The P4-D1 rule reacted at once, because it reacted to everything.
5. **The minimum detectable event is roughly 1 GB.** By design, external growth below `t_on` is ignored, and so is slow growth on the scale of τ. A slow leak of a few GB over minutes in another process would be absorbed into the baseline and missed. No such workload was tested.

## 6. Limitations

- **Little negative time.** 0.31 h of holdout negatives (3 × about 6 minutes) supports "much better than P4-D1" (0 vs 139). It does *not* support a field false-trigger rate: the 95% upper bound is 9.8 per hour.
- **Narrow margin:** 758 MB against 1,000 MB in one trace (§3).
- **Limited conditions:**
  - one machine, one model, one inference pattern;
  - co-tenant types: incompressible anonymous memory and a CPU spinner only. Not tested: file-backed or compressible memory, GPU memory from another process, or a co-tenant that grows slowly.
- **Fixed sampling rate.** Detection latency is quantised at 0.25 s.
- **The high event in trace 11.** The kernel pressure level reached warn at 3,073 MiB; the dev runs reached it at 3,584 MiB. The probe's frozen safety stop lowered the co-tenant to about 2,560 MiB. The event stayed positive.
- **Development labels.** The two dev traces were labelled by interpolation (Amendment 0); only holdout labels are measured footprints.
