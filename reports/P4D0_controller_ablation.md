# P4-D0 Phase D: minimal Predict → Detect & React → Recover controller ablation

**Decision: CONDITIONAL GO under the frozen rule.** D2, D3 and D5 pass; D1 fails, and D4 fails as well.

- **Reactive offloading** to SSD, with restore, carries the gain.
- **Verified recovery** removes every failed and silently corrupted response.
- **The predictive stage adds essentially nothing** at the preregistered cost weight: 4% fewer bytes written, no latency change.

The frozen CONDITIONAL GO rule does not mention D4. D4's failure (a lower Jain index) is reported here in full, not hidden by the decision label.

**Run and provenance.**
- Protocol: `docs/P4D0_PROTOCOL.md` section 8, plus amendment 1 and freeze 2. The harness was committed before any real run (`b583708`). One measurement fix (decision time vs I/O) came from the dev check and was committed before the primary (`ae6033f`).
- Run: 2026-12-23 19:31–19:49 EST, 3 chains, AC power. Swap stayed at 1,604 MB (no growth) and pressure at 1. LM Studio was restored after every chain.
- Code: `experiments/p4d0/ablation.py`, `analyze_ablation.py`. Results: `results/p4d0/ablation/primary/`.

## 1. What was run

**Workloads.**
- The 6 holdout "normal" devices with the most requests (Phase B conditions), first 24 requests each: 144 requests, 99 first turns and 45 revisits.
- 14–19 sessions per device; arrival spans 344–538 s of real trace time.

**Execution.**
- A single worker with FIFO dispatch runs on a virtual clock.
- Every prefill, restore, offload write, SHA-256 and recompute ran for real on Gemma-4-E4B (MLX). Measured durations advance the clock; idle gaps are skipped.

**What is synthetic.**
- Token content: a 512–1,024-token initial prefix plus 96 tokens per turn.
- Mixing sessions onto a device.
- The 256 MiB fast-memory budget, and the pressure events that halve it to 128 MiB for 300 s at 1/3 and 2/3 of the span. Both are **simulated**: enforced by the controller on its own state bytes, with no OS pressure induced.
- Failure injection: 10% of written files bit-flipped, 5% deleted, by hash of (device, session, write index), the same rule for every policy.

**Policies.**

| Policy | Prediction | Reaction | Restore |
|---|---|---|---|
| LRU | none | evict LRU on overflow | — |
| REACT | none | offload LRU victims on overflow and immediately at pressure events | unverified |
| PRED | p300 (frozen rf; amendment 1) with cost rule: EVICT if p300·(t_c − t_r) < λ·GB, λ = 2 s/GB; else KEEP or OFFLOAD; victims by lowest p300·t_c | at its own decision points only | unverified |
| PRED_REACT | as PRED | plus immediate shedding at pressure events | unverified |
| PRR | as PRED | as PRED_REACT | SHA-256 verified; Missing or Corrupt → RECOMPUTE |

## 2. Results (pooled over 6 devices × 24 requests)

| Metric | LRU | REACT | PRED | PRED_REACT | PRR |
|---|---|---|---|---|---|
| P50 TTFT (s) | 1.254 | 1.074 | 1.074 | 1.075 | 1.099 |
| P95 TTFT (s) | 2.698 | 1.791 | 1.753 | 1.735 | 1.840 |
| Mean TTFT (s) | 1.317 | 0.966 | 0.957 | 0.923 | 0.992 |
| Revisits: P50 / P95 / mean (s) | 1.367 / 2.820 / 1.269 | 0.165 / 1.379 / 0.294 | 0.155 / 1.602 / 0.304 | 0.150 / 1.524 / 0.289 | 0.158 / 1.840 / 0.449 |
| Reuse rate (hits / revisits) | 0.33 | 0.98 | 0.96 | 0.96 | 0.89 |
| Recomputed tokens / seconds | 32,192 / 43.5 | 1,120 / 1.1 | 1,728 / 2.1 | 1,728 / 2.1 | 5,088 / 7.0 |
| SSD file bytes written | 0 | 5.94 GB | 5.72 GB | 5.72 GB | 5.72 GB |
| Offload writes / never restored | 0 / 0 | 116 / 87 | 109 / 81 | 109 / 81 | 109 / 84 |
| Evictions / evicted then revisited ≤ 300 s | 116 / 30 | 0 / 0 | 7 / 1 | 7 / 1 | 7 / 1 |
| Failed requests | 0 | 1 | 1 | 1 | **0** |
| Silently wrong (tainted) outputs | 0 | 5 | 7 | 7 | **0** |
| Injected failures recovered | — | 0 | 0 | 0 | **4** |
| Mean / peak resident state (MB) | 114 / 245 | 114 / 245 | 112 / 245 | 112 / 245 | 112 / 245 |
| Over-budget MB·s | 0 | 0 | 0 | 0 | 0 |
| Jain index (per-session mean TTFT), min / mean over devices | 0.779 / 0.874 | 0.793 / 0.876 | 0.741 / 0.868 | 0.745 / 0.869 | 0.704 / 0.864 |
| Max wait (s) | 2.70 | 1.81 | 2.57 | 2.49 | 2.11 |
| Decision time P99, max over devices (ms) | 0.04 | 0.03 | 0.08 | 0.13 | 0.10 |

- **Operation I/O triggered by the controller** (offload write, fsync, checksum), P99 per post-service step: REACT 18–37 ms; PRR 48–79 ms, which includes SHA-256.
- **Memory use.** Resident state never exceeded the budget at a post-service check under any policy. At 245 MB, peak resident is about four 56–62 MB states.

**Pooled P95 TTFT ratios.** Paired over identical requests; the upper bound is the larger of the trace-cluster and request-level bootstraps (2,000 resamples).

| Comparison | Ratio | Cluster CI | Paired CI | Upper |
|---|---|---|---|---|
| PRR / LRU | 0.682 | [0.584, 0.936] | [0.535, 0.908] | 0.936 |
| REACT / LRU | 0.664 | [0.535, 0.928] | [0.520, 0.901] | 0.928 |
| PRED / LRU | 0.650 | [0.536, 0.919] | [0.510, 0.892] | 0.919 |
| PRED_REACT / REACT | 0.969 | [0.853, 1.269] | [0.908, 1.216] | 1.269 |
| PRR / REACT | 1.027 | [0.928, 1.625] | [0.944, 1.280] | 1.625 |
| PRR / PRED_REACT | 1.060 | [0.953, 1.281] | [0.887, 1.330] | 1.330 |

**Secondary (post hoc, not a gate): revisit requests only** (n = 44–45), where cache policy can matter. First turns are always cold prefills, the same for every policy.
- PRR / LRU: P95 0.653 (upper 0.887); mean 0.354.
- REACT / LRU: P95 0.489 (upper 0.553); mean 0.233.
- PRR / REACT: P95 1.334 (upper 9.35); mean 1.455. The 4 recoveries (recomputes) and the SHA-256 checks cost latency on revisits.

## 3. Frozen gates

| Gate | Criterion | Result | Pass |
|---|---|---|---|
| D1 | PRR bytes ≤ 0.70 × REACT and P95 ratio ≤ 1.10 | 0.963×; 1.027 | **no** |
| D2 | PRR / LRU P95 ≤ 0.90, upper < 1.0 | 0.682, upper 0.936 | yes |
| D3 | PRR: 0 failed, 0 tainted; injected failures recovered | 0 / 0; 4 recovered | yes |
| D4 | Jain(PRR) ≥ Jain(LRU) − 0.05 and max wait ≤ 2× LRU | Jain min 0.704 vs 0.779 (fails); max wait 2.11 vs 2.70 s (passes) | **no** |
| D5 | decision time P99 ≤ 5 ms | 0.10 ms | yes |

## 4. Interpretation

1. **Detect & React (offloading) delivers the benefit.**
   - Against LRU, reactive offloading turns about two thirds of revisits from recompute misses into ~20 ms restores. Reuse rises from 0.33 to 0.98, and recomputed tokens fall from 32K to 1K.
   - Pooled P95 falls to 0.66–0.68×, and revisit mean latency to about 0.23–0.35×.
2. **Predict adds almost nothing at λ = 2 s/GB.**
   - The cost rule says offloading is worth it when p300 · (t_c − t_r) ≥ λ · GB. For a 1K state, that means about p300 ≥ 0.13, which most recently used sessions exceed.
   - So the predictive policies evicted only 7 states, writing 4% fewer bytes. One of the 7 evictions was a wrong prediction (revisited within 300 s).
   - Meanwhile **74–75% of all offload writes were never read back**, under REACT and PRR alike. That is the waste prediction should target, and the preregistered λ prevents it. Section 5 quantifies the trade-off by simulation.
3. **Recover works, and costs latency.**
   - Without verification, 3 restores of bit-flipped files were served silently. Their sessions then produced 5–7 wrong outputs until rebuilt, and 1 deleted file became a failed request.
   - PRR caught all 4 injected failures and recomputed them: 0 wrong, 0 failed. The price is recompute time (7.0 s vs 1.1–2.1 s) and checksum I/O, which raises revisit tail latency against REACT.
4. **The fairness gate fails for a benign reason, but it does fail.**
   - Jain over per-session mean TTFT drops when some sessions are served from cache and others, single-turn sessions, are not. Recoveries add further spread for PRR.
   - No request starved: maximum wait was 2.1 s against LRU's 2.7 s.
   - The criterion was frozen. Its failure is reported, and the metric choice is a lesson for P4-D1: use per-request slowdown against a policy-independent reference.

## 5. Diagnostic: the write/latency trade-off over λ (post hoc, simulated)

To see whether a different cost weight would let prediction cut wasted writes, I replayed the same 6 traces under the controller logic, with the measured cost model instead of the model. This is a simulation, not a measurement, and it is not used for any gate. See `reports/P4D0_recovery_tests.md`, section 4.

Results:
- **Frozen rf predictor.** It has no useful intermediate λ: 6.6 GB of writes with 6 of 45 revisits missed at λ = 2, against 1.4 GB with 38 missed at λ = 4.
- **Oracle** (knows whether the session returns within 300 s). At λ = 1–8 it writes 0.71 GB (about 88% less) with 3 misses and a modeled revisit mean of 0.22 s.
- **Conclusion.** The Predict stage is limited by prediction quality, not by the mechanism.

## 6. Limitations

- 6 devices × 24 requests, on one machine with one model. With only 45 revisits, the revisit-subset CIs are wide.
- Memory budget and pressure are simulated; no OS pressure was induced.
- TTFT only: no decoded tokens enter the state, so the latency difference between policies comes from prefill, restore and recompute.
- Virtual time skips idle gaps. Background offloading during idle time is therefore not credited; controller I/O is charged to the worker.
- The device mixing of datacenter sessions is synthetic.
