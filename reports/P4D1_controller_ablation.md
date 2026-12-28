# P4-D1 Phase E: controller ablation (measured, MLX, real co-tenant)

**Gates:**

| Pass | Fail |
|---|---|
| E3 recovery, E4 fairness, E7 resource (as written, but not specific; see §4) | E1 prediction value, E2 controller latency, E5 overhead (as frozen; diagnosed in §3), E6 incremental |

**Headline:**

- **Prediction adds no demonstrable value at the controller level.**
- **Verified recovery** is the component that clearly works: 0 wrong outputs, against 10–12 wrong outputs for every unverified policy.
- **Incremental (COMPACT) persistence** cut SSD bytes by 15%, not the ≥ 50% the gate required.

**Run details:**

- Script `experiments/p4d1/ablation.py`; analysis `experiments/p4d1/analyze_ablation.py` → `results/p4d1/ablation/analysis.json`.
- Protocol §8, Amendment 1.
- Run 22:13–22:35 EST on 2026-12-23: three chains of 2 devices, each through `run_mlx.sh` (AC check, all LM Studio models unloaded, restore and verify).

## 1. Setup

| Item | Value |
|---|---|
| Workload | 6 holdout devices (12, 11, 35, 40, 47, 0), excluding the six devices P4-D0's ablation ran; first 30 requests each, 180 per policy |
| Execution | One worker, FIFO, virtual clock that skips idle gaps; every prefill, restore, write, fsync and SHA-256 runs for real on gemma-4-E4B (MLX) |
| Requests | First turn = prefix (512–1,024 tokens) + 96; each revisit = 96 tokens; synthetic token content |
| Budget | 256 MB. Reactive policies: min(256, OS-derived budget, protocol §7.2) |
| Memory pressure | **Real** co-tenant: 2,048 MiB of incompressible anonymous memory, held during requests [10, 20) of **every** run of **every** policy |
| Failure injection | 10% bit flip and 5% delete per write, deterministic by hash |
| λ, θ, predictor | λ = 2 s/GB; θ and predictor (rf600) frozen from Phase B dev |
| Policies | LRU; REACT (reactive, FULL, no verification); PRED (prediction, fixed budget); PRED_REACT; PRR (prediction + reactive + verified recovery, FULL); PRR-INC (PRR with COMPACT persistence) |

**Fairness:** slowdown = TTFT ÷ policy-independent ideal. The ideal comes from measured medians pooled over all runs: cold prefill 0.991 ms/token for a first turn, and the hit extend 0.118 s for a revisit.

## 2. Results (180 requests per policy; ratios of pooled statistics; 95% cluster bootstrap over 6 devices)

| Policy | P50 TTFT (s) | P95 TTFT (s) | Mean (s) | SSD GB | Offload writes (unused) | Hits / restores / recomputes | Failed / **wrong** outputs | Jain | Worst-session slowdown | Mean resident (MB) |
|---|---|---|---|---|---|---|---|---|---|---|
| LRU | 1.040 | 1.427 | 0.825 | 0 | 0 | 44 / 0 / 27 | 0 / 0 | 0.540 | 8.82 | 212 |
| REACT | 0.697 | 1.353 | 0.688 | 8.04 | 159 (106) | 67 / 53 / 4 | 4 / **11** | 0.819 | 5.33 | 79 |
| PRED | 0.701 | 1.335 | 0.681 | 5.09 | 101 (79) | 70 / 22 / 1 | 1 / **10** | 0.924 | 2.99 | 211 |
| PRED_REACT | 0.649 | 1.341 | 0.682 | 7.68 | 153 (105) | 69 / 48 / 2 | 2 / **12** | 0.901 | 3.22 | 81 |
| PRR | 0.741 | 1.383 | 0.758 | 7.56 | 150 (110) | 61 / 40 / 10 | 0 / 0 | 0.658 | 6.85 | 84 |
| PRR-INC | 0.749 | 1.422 | 0.763 | 6.41 | 153 (110) | 63 / 43 / 8 | 0 / 0 | 0.662 | 7.28 | 81 |

- **Starvation:** none. 0 requests waited more than 30 s; the maximum wait was 1.36–1.47 s.
- **Process footprint:** mean 8.5–8.9 GB and peak 10.8–10.9 GB for every policy. It is dominated by the model and allocator, so KV policy differences are invisible at this scale.
- **Over-budget:** 0–2.6 MB·s.

### Paired comparisons

| Comparison | Bytes ratio [95% CI] | P95 TTFT ratio [95% CI] |
|---|---|---|
| PRED_REACT / REACT (prediction value) | 0.956 [0.936, 0.978] | 0.991 [0.969, 1.070] |
| PRR / LRU (whole controller) | — (LRU writes nothing) | 0.969 [0.908, 1.173] |
| PRR-INC / PRR (incremental persistence) | 0.848 [0.819, 0.872] | 1.028 [0.928, 1.056] |
| PRR / REACT | 0.941 [0.920, 0.970] | 1.022 [0.996, 1.155] |
| PRED / LRU | — | 0.935 [0.879, 1.014] |
| REACT / LRU | — | 0.948 [0.861, 1.008] |

## 3. Gates (protocol §8.4)

| Gate | Result | Value |
|---|---|---|
| E1 prediction value | **fail** | PRED_REACT / REACT bytes 0.956 (gate ≤ 0.70) |
| E2 controller latency | **fail** | PRR / LRU P95 0.969, CI upper 1.17 (gate ≤ 0.90, upper < 1) |
| E3 recovery | **pass** | PRR and PRR-INC: 0 failed, 0 wrong outputs. 20 damaged-file restores were detected (10 in PRR, 10 in PRR-INC), and every one was recovered: 18 by full recompute, 2 (PRR-INC) by partial restore from the valid chunks plus prefill of the rest. No damaged file was restored undetected (0 wrong outputs) |
| E4 fairness | pass | PRR Jain 0.658 ≥ LRU 0.540 − 0.05; worst-session slowdown 6.85 ≤ 1.25 × 8.82 |
| E5 overhead | **fail (as frozen)** | PRR decision P99 5.73 ms (gate ≤ 5 ms) |
| E6 incremental | **fail** | PRR-INC / PRR bytes 0.848 (gate ≤ 0.50); P95 1.028 (≤ 1.10, pass); 0 / 0 failures (pass) |
| E7 resource | pass, as written | on every device the budget fell to 64 MB (< 0.75 × 256) during the co-tenant hold; resident ≤ 1.25 × budget at every step; no safety event. **Not specific**: see §4 |

**E5 diagnosis.**

- The frozen metric is the wall time of the post-service step minus the store's own timed operations.
- On steps that offload or evict, it also includes untimed work: the failure-injection file damage (a test artifact), offload-log bookkeeping, and allocator `clear_cache`.
- On the post-service steps with **no** offload or evict (n = 35 for PRR), P99 is **0.44 ms**; it is 0.37–0.44 ms for every reactive policy.
- The decision logic, including OS-signal sampling, is therefore well inside 5 ms. The gate is still reported as failed, because the metric was frozen.

## 4. Interpretation

1. **Prediction (E1).**
   - With live OS budgets, prediction changed SSD bytes by only −4.4% against reactive-only, and changed P95 by nothing.
   - Without the reactive budget (PRED vs LRU), prediction gave the best fairness (Jain 0.92) and wrote 37% less than REACT. But that comes from writing less often under a higher budget, not from choosing better: 78% of PRED's offload writes were never restored, against 67% for REACT.
   - This matches Phase B: history features cannot pick which sessions return.
2. **Whole controller (E2).**
   - Every writing policy beats LRU at the median: 0.65–0.75 s against 1.04 s, because restores (≈ 0.1 s) replace recomputes (≈ 1 s).
   - The P95 differences are within noise with 6 devices: the P95 is set by cold first turns, which every policy pays.
   - PRR pays for verification and for recomputing the 10 sessions whose files it detected as damaged; unverified policies "save" that time by silently returning wrong outputs.
3. **Recovery (E3).** This is the clearest result of the phase. With 15% injected damage per write, the unverified policies produced 10–12 wrong outputs and 1–4 hard failures each; the verified policies produced none.
4. **Incremental persistence (E6).**
   - COMPACT cut bytes per offload write from 50.4 to 41.9 MB (−17%), and total bytes by 15%.
   - The Phase C gain (−75 to −81% per appended turn) does not carry over, because in this trace **most offloads are a session's first**: 110 of 150 offload writes were never restored, so the base snapshot dominates.
   - Detected damage also forces a fresh base.
   - Incremental persistence helps when sessions are offloaded repeatedly after a few turns each, which these devices rarely did.
5. **Resource signal under inference (E7).**
   - During active MLX inference the external-use signal's rolling SD was 670–780 MB (median; 90th percentile about 1.1 GB), against 0.2–1.2 MB in the idle Phase D test.
   - The reason is that system counters and our own footprint are not sampled atomically while MLX allocates and frees large transient buffers.
   - The conservative estimate (mean + 2·SD) therefore pinned the reactive policies' budget at the 64 MB floor for 55–68% of steps **outside** the co-tenant window.
   - So E7 passes by its letter, but the "reactive" policies were mostly running at a 64 MB budget, whatever the real pressure. That is why their mean resident state was about 80 MB, against about 211 MB for the fixed-budget policies.
   - This is the same specificity failure as D2, and stronger.

## 5. Limitations

- **Small sample:** 6 devices × 30 requests, so the CIs are wide.
- **Reused holdout:** the devices are new to P4-D0's ablation, but the window was used in P4-D0's prediction evaluation.
- **Synthetic content:** token content and session placement on devices are synthetic; the traces come from a datacenter.
- **Harness:** a virtual clock, no decode, one worker, one Mac, one model.
- **Warm restores:** restores read files that had just been written, so they are likely warm in the page cache; cold restores would be slower (P4-D0: 42–82 ms verified at 1–4K tokens).
- **Injection rates:** the injected damage rate (15% per write) is far above any realistic SSD error rate. It tests the recovery path; it does not estimate field reliability.
- **Unmatched background:** the co-tenant schedule is matched across policies, but background activity from other processes is not.
