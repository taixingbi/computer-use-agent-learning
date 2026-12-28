# P4-C1 contention prediction

**Decision (protocol §9.1): CONDITIONAL GO.**

The frozen gate predictor (`queue`) was perfectly precise on held-out FIFO runs:
- precision 1.00 and false-positive rate 0.00;
- stable under a ±5% capacity change;
- its activation tracks observed contention across traces (ρ = 0.83).

Its recall, 0.569, is below the 0.60 GO bar, so the rule gives CONDITIONAL GO.

**Data:**
- **Held-out:** P4-C1 evaluation sessions 1–5, 10 traces × 4 policies, 640 scored requests (`results/p4c1/primary.json` → `prediction`).
- **Development:** replay of the P4-C logs plus a simulation on dev seeds (`results/p4c1/dev/`). It is used only to select the gate and is not evidence.
- **Code:** `experiments/p4c1/predict_eval.py`, `experiments/p4c1/design.py`.

## 1. What is predicted, and against what

**The predictors** (protocol §3) answer, at each scheduling decision and with only decision-time information:

> *Would serving the current queue in arrival order lose cache residency?*

| Predictor | Rule |
|---|---|
| static | Fires when the footprint of all sessions seen so far exceeds 1,792 MiB |
| **queue** (frozen gate) | Fires when a model-B simulation of FIFO service of the queue leaves a currently resident queued request with ≥ 256 fewer cached tokens |
| history | As queue, plus sessions served in the last 60 s |

**The labels** come from server-reported cached tokens only:

| Label | Definition |
|---|---|
| **Yq** (primary) | A request queued at the decision is served with less of its reusable prefix than it could reuse |
| Y4 | One of the next 4 dispatches is such an event. It includes requests that had not yet arrived, so it tests forecasting |

**What these labels can and cannot show.** Model B's one-step residency predictions were exact again in P4-C1: 640/640 requests (§3). Agreement on Yq therefore partly reflects residency arithmetic, not foresight. Y4 and the trace-level check are the stricter tests. They show the predictor is *not* a forecaster of future arrivals (Y4 recall 0.57), and nothing here should be read as one.

## 2. Held-out results (decision level)

**FIFO runs (primary scope), n = 160 labelled decisions, Yq base rate 0.36:**

| Predictor | Precision | Recall | False-positive rate | Accuracy | Y4 precision | Y4 recall |
|---|---|---|---|---|---|---|
| static | 0.75 | 1.00 | 0.19 | 0.88 | 0.73 | 0.94 |
| **queue (frozen)** | **1.00** | **0.57** | **0.00** | 0.84 | 0.84 | 0.57 |
| history | 0.88 | 0.86 | 0.07 | 0.91 | 0.85 | 0.85 |

**By workload (FIFO runs, queue predictor, Yq):**

| Workload | Base rate | Precision | Recall | False-positive rate |
|---|---|---|---|---|
| HS (high contention) | 0.69 | 1.00 | 0.45 | 0.00 |
| HO (overloaded stress) | 0.69 | 1.00 | 0.64 | 0.00 |
| MN (mixed lengths) | 0.88 | 1.00 | 0.79 | 0.00 |
| LS, LN, NZ | 0.00 | n/a | n/a | 0.00 (never fired; nothing was lost) |

The static predictor fired on 69% of NZ decisions without a single loss. That is the false alarm the queue gate avoids.

**Other policies (descriptive).** The labels depend on the order actually executed.

| Policies | Queue precision | Queue recall |
|---|---|---|
| RR | 1.00 | 0.51 |
| CA | 0.71 | 0.46 |
| CG | 0.87 | 0.53 |

Precision falls under CA and CG because those runs reorder the queue. A loss the predictor forecast under FIFO order may then not happen, or happen to another request.

**Why recall is 0.57.** The queue predictor flags only losses still ahead of a queued request whose prefix is resident now. In the 6 × 8K cyclic workloads, many queued requests had lost their prefix *before* the decision. Yq counts those, and the predictor deliberately ignores them, because no reordering can recover them. The history comparator includes recently served sessions and reaches 0.86 recall, at the price of 7% false positives. The frozen choice was made on development data for scheduling quality (fewest activations), not for recall.

## 3. Cached-token accuracy, overhead, stability

| Measure | Result |
|---|---|
| Model B predicted vs server-reported cached tokens (whole chunks) | **640/640** (all policies; streamed multi-token outputs). P4-C1 is the first test with every request generating output (mean 51–59 tokens) |
| Predictor cost per decision (Python, replay) | static about 1 µs; queue about 0.38 ms median (P99 1.7 ms); history about 0.40 ms |
| CG scheduler time per live decision (including the gate) | P50 0.7–2.1 ms, max 4.6 ms, against service times of seconds |
| Decision agreement with budget × 0.95 / × 1.05 (FIFO runs) | queue 1.00 / 0.93; history 1.00 / 0.93; static 0.94 / 1.00 |
| Flag changes between consecutive decisions (FIFO runs) | static 0.04, queue 0.09, history 0.07 |

The disagreement at ×1.05 comes from the near-capacity boundary. With 5% more budget, a fifth 8K prefix partly fits, so some losses disappear.

## 4. Trace level: does gate activation track real contention?

![gate vs observed contention](figures/p4c1/gate_vs_observed_contention.png)

**Spearman ρ = 0.83** across the 10 traces, between the CG run's gate share and the FIFO run's share of residency-loss events.
- **Separation:** every high-contention trace (HS, HO) had a gate share of 0.19–0.38; every low-contention trace (LS, LN) had 0.
- **NZ (5 × 8K Zipf):** no residency was lost under FIFO and the gate never fired.
- **MN (mixed 8K/4K, normal load):** the gate fired on 50% of decisions while FIFO lost residency on only 12.5% of requests.
  - In the CG run it lost residency on 6% of requests.
  - Its hit share rose from 0.44 to 0.50 and P95 dropped by 2%.
  - That is the gate's largest over-activation, and it stayed within the non-regression limit.

## 5. Decision

| Criterion (§9.1) | Required | Observed |
|---|---|---|
| Labelled FIFO decisions / base rate | ≥ 100 / 0.05–0.95 | 160 / 0.36 |
| Precision | ≥ 0.85 | **1.00** |
| Recall | ≥ 0.60 | **0.569 — fails** |
| False-positive rate | ≤ 0.10 | 0.00 |
| Budget ±5% agreement | ≥ 0.90 | 1.00 / 0.93 |
| E (model B agreement) | ≥ 0.95 | 1.00 |
| G5 ρ and separation | ≥ 0.60, yes | 0.83, yes |

**CONDITIONAL GO.**

**Observed:** the gate is precise and stable, and it tracks contention well enough to drive scheduling (see the scheduling report).

**Hypotheses, not yet tested:**
- The history variant's higher recall would help a controller that must protect prefixes before they are lost. That use is OFFLOAD, not reordering.
- None of the predictors forecasts future arrivals. That is a revisit-probability model, still to be built.

The comparators were not tuned on these data, and nothing in §3 of the protocol was changed.
