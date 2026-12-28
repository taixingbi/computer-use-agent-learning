# P4-C1-V prediction validation

**Decision (protocol §9.1): GO** for the frozen history-based predictor HL256, on the P4-C1-V holdout FIFO runs. Every preregistered criterion passed.

**The caveat, registered before any result.** Yq agreement is mostly residency arithmetic, because model B is exact on this runtime (704/704 here). The GO is therefore a GO for *detecting contention that is present at a decision*. It is not a GO for forecasting future arrivals. On the future-only label Yf, HL256 has precision 0.19 at a 41% false-positive rate, as every predictor does.

**Data:**
- **Holdout:** 6 sessions; 11 new traces × 4 policies = 44 runs, 704 scored requests (`results/p4c1v/primary.json` → `prediction`). The primary scope is the 11 FIFO runs: 176 labelled Yq decisions.
- **Development:** the P4-C and P4-C1 logs (`results/p4c1v/dev/predictor_dev.json`). Used for selection only, never as evidence.
- **Code:** `experiments/p4c1v/predict_eval.py`, `experiments/p4c1v/design.py`.

## 1. The predictor (frozen before the holdout)

**HL256** = Q(256) ∨ A(256). It flags a decision when either:
- **Q:** FIFO service of the queue would push a resident queued request out of the cache (the P4-C1 `queue` gate); or
- **A:** a queued head-of-line revisit has already lost ≥ 256 tokens of the prefix it could reuse. Model B gives the residency; the scheduler's own dispatch history gives the prefix.

It is deterministic, uses only decision-time information, and needs no training. It was chosen from 8 candidates by the frozen rule (protocol §3.3).

**Why it beats the P4-C1 gate on recall.** The P4-C1 `queue` gate saw only losses still ahead of a queued request. Component A adds the losses that already happened, which the P4-C1 report had identified as the cause of its 0.569 recall.

A calibrated variant was not justified: a deterministic candidate met the dev bounds.

## 2. Holdout results (FIFO runs, decision level)

**Yq** (primary), n = 176 decisions, 83 events, base rate 0.47. The CI is a 95% trace-cluster bootstrap over 11 traces.

| Predictor | TP | FP | FN | Precision | Recall [95% CI] | False-positive rate | False-negative rate |
|---|---|---|---|---|---|---|---|
| **HL256 (selected)** | **83** | **0** | **0** | **1.00** | **1.00 [1.00, 1.00]** | **0.00** | **0.00** |
| queue (P4-C1 gate) | 61 | 0 | 22 | 1.00 | 0.73 [0.57, 0.86] | 0.00 | 0.27 |
| history (P4-C1 comparator) | 77 | 3 | 6 | 0.96 | 0.93 | 0.03 | 0.07 |
| static | 83 | 3 | 0 | 0.97 | 1.00 | 0.03 | 0.00 |

The other candidates were also replayed, for reference only:
- **HLE60:** identical to HL256 on this data.
- **HLR60:** precision 0.97 (3 false positives from recently served sessions).

**Y4** (one of the next 4 dispatches is an event; includes requests not yet arrived): n = 143, 60 events, base rate 0.42.

| Predictor | Precision [95% CI] | Recall [95% CI] | False-positive rate |
|---|---|---|---|
| **HL256** | **0.91 [0.85, 0.97]** | **0.98 [0.95, 1.00]** | 0.07 |
| queue | 0.90 | 0.87 | 0.07 |
| history | 0.87 | 0.98 | 0.11 |
| static | 0.87 | 0.98 | 0.11 |

**Yf** (an event among the next 4 dispatches that arrive after the decision; future arrivals only): n = 143, 13 events, base rate 0.09.

| Predictor | Precision | Recall | False-positive rate |
|---|---|---|---|
| HL256 | 0.19 | 0.92 | 0.41 |
| queue | 0.09 | 0.38 | 0.41 |
| history / static | 0.18 | 0.92 | 0.43 |

**No predictor here forecasts future arrivals.** HL256 flags contention that is present. Whether the next newcomer will be hurt depends on arrivals the scheduler cannot see. A tiering controller that must offload *before* a loss needs a revisit-probability model; that model does not exist yet.

**By workload** (HL256, Yq, FIFO runs):

| Workload | Decisions | Base rate | Precision | Recall | False-positive rate |
|---|---|---|---|---|---|
| HS (5 traces) | 80 | 0.88 | 1.00 | 1.00 | 0.00 |
| HO (stress) | 16 | 0.81 | 1.00 | 1.00 | 0.00 |
| LS (2), LN, NZ, MN | 16–32 each | 0.00 | n/a | n/a | 0.00 (never fired) |

The queue gate's recall was 0.73 on HS and 0.77 on HO. MN had no residency loss under FIFO on this seed. In P4-C1, MN 9901 had a 0.88 base rate, so MN is trace-dependent.

**Other policies** (descriptive; their own reorderings change the labels):

| Policies | HL256 precision | HL256 recall | queue precision | queue recall |
|---|---|---|---|---|
| CA, CG, HG | 0.85 | 0.98 | 0.75 | 0.52–0.54 |

## 3. Calibration, stability, overhead

**Calibration.** Probabilities are the dev frequency of Yq per flag state, frozen before the holdout.

| Predictor | Brier | Skill vs base rate | Reliability (flag on / off): predicted → observed |
|---|---|---|---|
| **HL256** | **0.000** | **1.00** | 1.00 → 1.00 (n 83) / 0.004 → 0.00 (n 93) |
| history | 0.049 | 0.80 | 0.93 → 0.96 / 0.08 → 0.06 |
| static | 0.031 | 0.88 | 0.79 → 0.97 / 0.00 → 0.00 |
| queue | 0.102 | 0.59 | 1.00 → 1.00 / 0.23 → 0.19 |

**Other measures:**

| Measure | Result |
|---|---|
| Decision agreement with budget × 0.95 / × 1.05 | 1.00 / 1.00 (HL256, queue, history) |
| Low-contention false activation | 0.00 in the FIFO replay over LS and LN (48 decisions), and 0.00 in the live HG gate share on LS and LN |
| Predictor cost per decision (Python replay) | HL256 median 0.39 ms, P99 2.4 ms. The queue simulation dominates; A adds about 0.03 ms |
| Model B agreement (E) | 704/704 = 1.00 |

## 4. Decision

| Criterion (§9.1) | Required | Observed | |
|---|---|---|---|
| Labelled decisions / base rate | ≥ 100 / 0.05–0.95 | 176 / 0.47 | pass |
| E | ≥ 0.95 | 1.00 | pass |
| Yq precision / recall | ≥ 0.95 / ≥ 0.80 | 1.00 / 1.00 | pass |
| Lower 95% bounds (trace cluster) | precision ≥ 0.90 / recall ≥ 0.70 | 1.00 / 1.00 | pass |
| Yq false-positive rate | ≤ 0.05 | 0.00 | pass |
| Low-contention false activation (replay and live) | ≤ 0.05 | 0.00 / 0.00 | pass |
| Y4 precision / recall | ≥ 0.80 / ≥ 0.70 | 0.91 / 0.98 | pass |
| Budget ±5% agreement | ≥ 0.90 | 1.00 / 1.00 | pass |

**GO.**

**Observed:** on 11 new traces, a deterministic, decision-time predictor detects present contention without error, never fires at low contention, and is stable at the capacity boundary.

**Not supported:**
- forecasting of future arrivals (Yf);
- any device other than this MacBook Air;
- any runtime where model B is not exact. A depends on model B's residency estimate.

**Disclosures:**
- **Exploratory look:** the candidate set was written after an exploratory look at the development data (protocol §3.2).
- **Interim dry run:** a functional dry run of the analysis on sessions 1–2 was made during the holdout (`results/p4c1v/deviations.log`). Nothing was changed afterwards.
