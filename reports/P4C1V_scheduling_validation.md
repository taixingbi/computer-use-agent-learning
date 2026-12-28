# P4-C1-V scheduling validation

**Decision (protocol §9.2): NO-GO for HG, and NO-GO for the CG replication.**

**Why:** both fail **S1(a)**, the pooled high-contention P95 gate.

| Policy / FIFO (HS pooled P95 A2FT) | Ratio | Larger upper bound | Required |
|---|---|---|---|
| HG | 0.925 | 1.017 | ratio ≤ 0.90 and upper < 1.00 |
| CG | 0.924 | 1.016 | same |

The frozen rule gives NO-GO whenever S1(a) fails, so neither decision can be CONDITIONAL GO.

**Every other gate passed for both policies:**
- **S1(b) retention:** 0.96.
- **S2 low contention:** 1.001 and 0.996.
- **S3:** fairness and starvation.
- **S4:** NZ and MN at 1.00.
- **S5 not-one-trace:** per-trace ratios ≤ 1.00 in 5 of 5 HS traces, and every leave-one-out pooled ratio ≤ 0.95.
- **S6 (HG only):** HG vs CG 1.000 on HS and 1.005 on LS.

**The failure is preserved and the gate is not relaxed.** The section below explains it. It does not change it.

**Data and code:**
- **Data:** 6 holdout sessions; 11 new traces × FIFO, CA, CG and HG; 704 scored, streamed requests (mean 48–58 output tokens) (`results/p4c1v/primary.json`).
- **Code:** `experiments/p4c1v/analyze.py`, reusing the P4-C1 metric and bootstrap functions unchanged.

## 1. Integrity

| Gate | Result |
|---|---|
| **V** | Pass. 6/6 sessions; 828/828 requests aligned (704 scored plus warm-ups and sentinels); 44/44 runs verified; no stop, skip or invariant violation; the code hash equal to the frozen hash in every session; LM Studio restored after every session |
| **E** | 704/704 = 1.00 model B agreement |
| **OPP** | 74% of HS FIFO decisions had ≥ 2 heads (bar 30%) |

**Runtime conditions:**
- AC power throughout.
- Memory pressure 1; swap growth ≤ 18 MB per session.
- OS thermal state ≤ 1 ("fair", sessions 4–6). This is an OS indicator only, not evidence of throttling.
- Sentinel ratio ≤ 1.043, 0 flags.

## 2. High contention (HS, 5 new traces)

**HS per-trace P95 ratios.** Each point is one trace. All 15 are below 1.

![HS per-trace ratios](figures/p4c1v/hs_per_trace_ratios.png)

**Per-trace P95 A2FT:**

| Trace | FIFO P95 (s) | CA / FIFO | CG / FIFO | HG / FIFO | HG gate share | Hit share (CA, CG and HG / FIFO) |
|---|---|---|---|---|---|---|
| HS 9521 | 81.6 | 0.62 | 0.62 | 0.62 | 0.56 | 0.50 / 0.00 |
| HS 9522 | 77.3 | 0.69 | 0.69 | 0.69 | 0.75 | 0.50 / 0.00 |
| HS 9523 | 41.0 | 0.73 | 0.73 | 0.73 | 0.19 | 0.63 / 0.00 |
| **HS 9524** | **115.1** | 0.94 | 0.95 | 0.95 | 0.88 | 0.13 / 0.00 |
| HS 9525 | 63.6 | 0.76 | 0.76 | 0.76 | 0.56 | 0.50 / 0.00 |
| Geometric mean | — | 0.74 | 0.74 | 0.74 | — | — |

**Pooled HS ratios** (95% CIs: trace cluster; paired request level):

| Statistic | HG / FIFO | CG / FIFO | CA / FIFO |
|---|---|---|---|
| **P95 A2FT** | **0.925** [0.657, 0.946]; [0.672, 1.017] | 0.924; upper 1.016 | 0.922; upper 1.013 |
| P95 A2C | 0.927; upper 1.016 | 0.926 | — |
| Mean A2FT | 0.741; upper 0.843 | 0.745; upper 0.841 | — |
| P50 A2FT | 0.732; upper 1.005 | 0.796; upper 0.998 | — |
| Leave-one-out pooled P95 | 0.932 (any of 9521, 9522, 9523, 9525 left out); **0.722 (9524 left out)** | the same | — |
| HG / CA | 1.003; upper 1.009 | CG / CA 1.003 | — |

**What sinks S1(a): one long-tail trace hides the gain.**
- HS 9524 has the longest FIFO tail: P95 115 s, against 41–82 s for the others. Its sparse, bursty arrivals produced one long overload episode.
- The pooled P95 is the 95th percentile of all 80 HS requests, so it is almost entirely HS 9524's tail.
- On that trace only 12.5% of requests can be hits under any policy, so reordering helps little (0.95).
- With HS 9524 left out, the pooled ratio is 0.722.

**The protocol's tail-robustness concern, in the reverse direction.** P4-C1 asked whether its gain came from one long FIFO tail. Here every HS trace improves (S5 passes), but the pooled P95 is driven by the trace that improves least. The frozen gate measures the pooled tail, and the pooled tail is not 0.90.

**Throughput and waiting** (HS means over traces):

| Measure | FIFO | CA, CG, HG |
|---|---|---|
| Throughput (requests per minute) | 5.39 | 6.26–6.28 |
| P95 wait (s) | 71.3 | 56.1–56.3 |
| Hit share | 0.00 | 0.45 |

Every FIFO revisit lost its prefix on HS. Under HO (stress) the FIFO hit share was also 0.00.

## 3. Low contention, normal and near-capacity load

| Trace | CA / FIFO P95 | CG / FIFO | HG / FIFO | Gate share (CG, HG) |
|---|---|---|---|---|
| LS 9621 | 1.000 | 0.996 | 1.001 | 0, 0 |
| LS 9622 | **1.032** | 0.995 | 0.994 | 0, 0 |
| LN 9721 | 1.002 | 1.004 | 1.001 | 0, 0 |
| NZ 9821 (near capacity) | **1.148** | 1.001 | 1.001 | 0, 0 |
| MN 9921 (mixed, normal load) | 1.009 | 1.000 | 0.999 | 0, 0 |

**Pooled LS:**

| Policy / FIFO | Ratio | Larger upper bound |
|---|---|---|
| HG | 1.001 | 1.001 |
| CG | 0.996 | 0.997 |
| CA | 1.000 | **1.194** |

**Always-on CA again regressed where nothing was contended.** NZ P95 rose 15% (CA worst-session mean A2FT 15.2 s vs FIFO 13.5 s), LS 9622 rose 3%, and CA's Jain index fell from 0.94 to 0.74 on LS.

**Both gates stayed off on every low and near trace,** so CG and HG matched FIFO within 0.6%. This P4-C result, CA's low-contention regression, is replicated, and so is the gate's protection against it.

**Low-contention trade-off.** HG's higher activation (0.59 of HS decisions vs CG's 0.33) cost nothing at low contention. Its gate was never on there, and S6 holds: HG / CG on LS 1.005, upper 1.006.

## 4. Fairness and starvation (S3)

| Measure | HG | CG |
|---|---|---|
| Max wait vs FIFO (HS, NZ, MN) | Lower or equal on every HS trace (HS 9524: 104.8 vs 110.6 s); NZ 19.35 vs 19.33 s; MN equal | The same within 0.6 s |
| Worst-session mean A2FT, HS geometric mean vs FIFO | 0.80 | 0.83 |
| Starvation events (non-overloaded) | 0 | 0 |
| Bypass-bound or override violations | 0 | 0 |
| Jain index vs FIFO on HS | 0.92× | 0.90× |

**Decision reasons over all CG/HG runs:**

| Reason | CG | HG |
|---|---|---|
| Gate on, CA choice | 12 | 14 |
| Gate on, CA choice equals FIFO | 0 | 3 |
| Gate off, FIFO | 39 | 35 |
| Waiting-time override | 62 | 61 |
| Single head | 63 | 63 |

The Jain index falls because reordering serves resident sessions first, not because any session starves.

**Scheduler time per decision** (live, including the gate): P50 about 3 ms on HS and 0.6–1.2 ms elsewhere; maximum 5.8 ms. Service times are seconds.

## 5. Overload stress (HO 9971; no gate)

| Policy / FIFO P95 | Ratio | Gate share |
|---|---|---|
| CA | 0.909 | — |
| CG | 0.929 | 0.62 |
| HG | 0.912 | 0.81 |

Smaller gains than P4-C1's HO trace (0.49). Hit shares were 0.06, so almost nothing was recoverable.

## 6. Gate validity across traces (reported)

| Measure | CG | HG |
|---|---|---|
| Spearman ρ, gate share vs FIFO event share (11 traces) | 0.91 | 0.91 |
| Separation (every high-contention trace above every low trace) | Yes | Yes |

## 7. Decisions

| Gate | HG | CG |
|---|---|---|
| V / E / OPP | pass | pass |
| **S1(a): pooled P95 ≤ 0.90, upper < 1.00** | **fail (0.925, 1.017)** | **fail (0.924, 1.016)** |
| S1(b): retention ≥ 0.70 | pass (0.96) | pass (0.96) |
| S2: low contention | pass | pass |
| S3: fairness | pass | pass |
| S4: NZ, MN | pass | pass |
| S5: not one trace | pass | pass |
| S6: HG vs CG | pass | n/a |
| **Decision** | **NO-GO** | **NO-GO** |

**Observed:**
- Gating CA with either predictor kept *all* of CA's high-contention improvement: retention 0.96; HG / CA 1.003.
- It improved every one of 5 new HS traces: per-trace ratios 0.62–0.95, geometric mean 0.74; mean A2FT −26%.
- It removed CA's low-contention and near-capacity regressions: NZ 1.148 → 1.001.
- Fairness held.

**Not established on this holdout:** the preregistered pooled-P95 improvement of ≥ 10% at high contention. The pooled P95 is dominated by one trace whose tail is not recoverable.

**Relation to P4-C1 (D14).** P4-C1's CG GO (pooled 0.644 on 3 HS traces) stands as a frozen result. On 5 independent HS traces, the same pooled criterion is not met. The P4-C1 GO should therefore be read as trace-dependent in its pooled-P95 form. The per-trace and mean improvements replicate.

**Hypothesis, not tested:** a pooled-tail criterion over traces of very different load mostly measures the heaviest trace. A per-trace or stratified criterion would test the same claim more fairly. Any such criterion would need a new frozen protocol and new data; it is not applied here.

**HG vs CG.** On scheduling outcomes they are indistinguishable. HG's added value is in prediction recall (the prediction report), not in latency.
