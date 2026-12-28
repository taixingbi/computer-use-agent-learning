# P4-D0 Phase B: revisit-probability prediction

**Decision: GO under the frozen gates (B1–B5 all pass), with material caveats** (section 6). Past session behavior does predict reuse within 60 s better than recency, frequency and per-session-rate baselines. The gain is statistically clear but modest in absolute terms, it is concentrated at the top of the ranking, and one secondary-label fit failed numerically.

Protocol: `docs/P4D0_PROTOCOL.md`, sections 3–6. Code: `experiments/p4d0/traces.py`, `predictor_rt.py`, `revisit.py`. Results: `results/p4d0/revisit/{dev,holdout,models}.json`.

## 1. Data and evaluation design

- **Source.** The public Mooncake FAST'25 traces (Apache-2.0; SHA-256 verified). Conversation: 12,031 requests over 1 h. Tool-agent: 23,608 requests. Each request has a timestamp and prefix block hashes; there is no text.
- **What is real and what is synthetic.** Session reuse timing is real: sessions are reconstructed by prefix-chain linking (≥ 2 shared leading blocks). It is datacenter timing, not on-device. Packing sessions onto "personal devices" (about 1 request per 20 s per device; 5 s for bursty) is synthetic.
- **Splits.** Chronological, by session start: train 0–30 min, dev 30–42 min, holdout 42–60 min. The splits share no sessions. Models are fitted on train only and never refitted. Dev served only the frozen selection rule (logit vs rf at y60), which picked `logit`.

| Condition (holdout) | Devices | Requests | Sessions | Prediction rows |
|---|---|---|---|---|
| normal (conversation, 20 s) | 61 | 3,080 | 2,135 | 55,593 |
| bursty (conversation, 5 s) | 15 | 3,080 | 2,167 | 231,386 |
| shift_toolagent (tool-agent, 20 s; trained on conversation) | 56 | 2,841 | 1,916 | 50,334 |

A prediction row is one candidate session at one arrival: every other session on the device seen within 30 min. Features use only accesses before the arrival. Labels that run past the end of the trace are censored.

## 2. Primary result: normal holdout, y60 (revisit within 60 s)

- 49,304 rows, 2,384 events, base rate 4.8%.
- CIs are 95%, from a cluster bootstrap over 61 devices (1,000 resamples).

| Predictor | PR-AUC [95% CI] | ROC-AUC | Brier | BSS | ECE |
|---|---|---|---|---|---|
| lru (recency) | 0.100 [0.090, 0.110] | 0.736 | 0.0444 | 0.043 | 0.004 |
| agetab (calibrated recency) | 0.106 [0.094, 0.118] | 0.739 | 0.0444 | 0.043 | 0.004 |
| lfu (frequency) | 0.072 [0.060, 0.087] | 0.593 | 0.0460 | 0.006 | 0.021 |
| hist (per-session Poisson rate) | 0.103 [0.086, 0.124] | 0.708 | 0.0455 | 0.019 | 0.016 |
| rf (recency × frequency table) | 0.125 [0.108, 0.146] | 0.750 | 0.0440 | 0.050 | 0.003 |
| **logit (selected)** | **0.142 [0.118, 0.167]** | **0.761** | **0.0437** | **0.057** | **0.004** |

Paired PR-AUC difference, logit − baseline, 95% CI:

| Baseline | Difference CI |
|---|---|
| lru | [+0.025, +0.063] |
| agetab | [+0.021, +0.055] |
| lfu | [+0.057, +0.083] |
| hist | [+0.029, +0.049] |
| rf (the other candidate) | [+0.008, +0.024] |

**Operating points** (threshold chosen on dev for recall ≥ 0.80, applied unchanged to holdout):

| Predictor | Precision | Recall | FPR | FNR |
|---|---|---|---|---|
| lru | 0.083 | 0.810 | 0.452 | 0.190 |
| agetab | 0.071 | 0.881 | 0.582 | 0.119 |
| hist | 0.078 | 0.826 | 0.495 | 0.174 |
| rf | 0.070 | 0.891 | 0.600 | 0.109 |
| logit | 0.085 | 0.821 | 0.450 | 0.179 |

At p ≥ 0.5 no row is predicted positive: the highest calibrated probability is about 0.42.

**Calibration** (logit, reliability bins of predicted probability vs observed frequency):

| Bin | Rows | Mean predicted | Observed |
|---|---|---|---|
| 0–0.1 | 43,696 | 0.037 | 0.035 |
| 0.1–0.2 | 4,744 | 0.133 | 0.136 |
| 0.2–0.3 | 807 | 0.232 | 0.229 |
| 0.3–0.4 | 49 | 0.329 | 0.327 |
| 0.4–0.5 | 8 | 0.418 | 0.375 |

## 3. Frozen gates

| Gate | Criterion | Result | Pass |
|---|---|---|---|
| B1 | margin over best baseline ≥ 0.03 and every paired CI > 0 | margin +0.036 over agetab; lowest CI bound +0.021 | yes |
| B2 | ROC-AUC ≥ 0.75 and PR-AUC ≥ 2× base rate | 0.761; 0.142 vs 0.097 | yes |
| B3 | ECE ≤ 0.05 and BSS > 0 | 0.004; 0.057 | yes |
| B4 | P99 overhead ≤ 50 µs | 2.46 µs (pure Python; rf 0.25 µs) | yes |
| B5 | bursty and tool-agent shift: PR-AUC ≥ best baseline − 0.01 and BSS > 0 | bursty 0.139 vs 0.108; shift 0.148 vs 0.120; BSS 0.057 / 0.062 | yes |

## 4. Secondary horizons and robustness

All rows are holdout. Each cell is PR-AUC; for logit, ROC-AUC follows in parentheses.

| Condition / label | Base rate | lru | agetab | hist | rf | logit |
|---|---|---|---|---|---|---|
| normal y30 | 0.026 | 0.048 | 0.060 | 0.053 | 0.068 | 0.079 (0.758) |
| normal y300 | 0.194 | 0.312 | 0.300 | 0.345 | **0.365** | 0.194 (0.500), **fit diverged** |
| normal y4 (next 4 dispatches) | 0.057 | 0.124 | 0.120 | 0.129 | 0.147 | 0.154 (0.762) |
| bursty y60 | 0.050 | 0.106 | 0.108 | 0.104 | 0.128 | 0.139 (0.762) |
| bursty y4 | 0.016 | 0.030 | 0.032 | 0.036 | 0.041 | 0.042 (0.751) |
| shift y60 | 0.054 | 0.114 | 0.120 | 0.106 | 0.137 | 0.148 (0.766) |
| shift y300 | 0.210 | 0.339 | 0.327 | 0.358 | **0.381** | 0.210 (0.500), diverged |

- The ranking order logit > rf > recency/rate > frequency holds at 30 s, 60 s and the next 4 dispatches, under both burstiness and the tool-agent shift. That shift changes the workload type; the model was trained only on conversations.
- At 300 s, rf is best: it beats hist by +0.020 and lru by +0.053. I have not bootstrapped these differences, so they are descriptive.

## 5. Defect: the y300 logistic fit diverged

- The IRLS fit has no step control. For y300 it diverged to max |w| ≈ 1.6 × 10¹³ and outputs a constant: ROC-AUC exactly 0.500 on dev and holdout. numpy's `exp` overflow warning during fitting was the symptom.
- This was visible on dev before the holdout. I did not check secondary labels then.
- The primary label (y60) is unaffected: its fit is sane and well calibrated.
- The model files are frozen, so the bug is left in place and reported.
- Phase D uses the frozen train-fitted `rf` for y300, by amendment 1, which applies the same dev-selection principle.
- A future fit needs damped Newton steps or line search, with a convergence check.

## 6. What the GO does and does not mean

**Supported.**
- Session history adds real information beyond recency for short-horizon reuse:
  - PR-AUC rises from 0.10–0.11 to 0.14 (+35% relative), with every paired CI above 0;
  - calibration is excellent, and inference costs a few microseconds.
- The ordering is stable across burstiness and a workload-type shift.

**Not supported, or weak.**
- **Absolute predictability is low.** ROC-AUC is about 0.76, the highest predicted probability is about 0.4, and at 80% recall precision is only 8.5%, with about 45% of non-revisits flagged.
- **The gain is concentrated at the top of the ranking.** At the dev-chosen recall ≈ 0.8 operating point, logit's precision and FPR (0.085 / 0.450) are almost the same as plain LRU's (0.083 / 0.452). A threshold policy run at high recall gains almost nothing over recency. Gains come where the ranking decides which few states to keep.
- **The trace is datacenter, not personal.** Turn gaps are real, but devices are synthetic mixtures of independent sessions, so cross-session correlation within a real user's day is absent. The B1 margin barely clears its threshold (0.036 vs 0.03).

**Not claimed.** On-device or cross-device generalization; real personal-usage patterns; any memorization effect. The traces are not deterministic, and the holdout sessions are disjoint from train.

## 7. Disclosures

- Whole-trace descriptive statistics and a train-only in-sample check were computed before the freeze (protocol section 2).
- B1's absolute margin was chosen after that train-only check.
- There were no refits and no gate changes.
