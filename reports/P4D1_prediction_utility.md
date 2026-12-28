# P4-D1 Phase B: prediction utility

**Decision: NO-GO.** No deployable predictor gives a meaningful controller-level benefit over reactive-only offloading or over a simple recency baseline, under the frozen gates.

**What was run:** a simulation on the Mooncake conversation trace's timing, driven by cost models fitted to P4-D0 measurements. There is no MLX execution in this phase.

**Data and setup:**

- Predictors fit on train.
- θ calibrated on dev (66 devices).
- Evaluated on holdout (61 devices, ≤ 40 requests each, 667 revisits).
- Freeze record: `results/p4d1/utility/frozen.json`, SHA-256 prefix `e4dd42507e65e2a0`, commit `149c46f`. It was written before the holdout run.

**Caveat:** the holdout window was already used in P4-D0, so this is a reused confirmation window. See the [audit](P4D1_initial_audit.md) §3.

## 1. Label quality (y600, holdout snapshot rows: n = 12,142, 6,060 positive, base rate 0.499)

| Predictor | PR-AUC | ROC-AUC | Brier | ECE | BSS |
|---|---|---|---|---|---|
| recency (age table) | 0.548 | 0.559 | 0.305 | 0.232 | 0.241 |
| lfu | 0.612 | 0.619 | 0.396 | 0.395 | 0.014 |
| hist (H = 600 s) | **0.676** | 0.634 | 0.358 | 0.353 | 0.110 |
| logit_d0 (frozen P4-D0 y60) | 0.654 | 0.628 | 0.419 | 0.423 | −0.041 |
| rf600 (recency-frequency) | 0.649 | 0.616 | 0.300 | 0.250 | 0.254 |
| logit600 (damped Newton) | 0.663 | **0.636** | **0.298** | 0.254 | **0.258** |

- **Ranking is weak for every predictor:** ROC-AUC is 0.56–0.64.
- **Calibration is moderate:** the best ECE is 0.23–0.25, from recency, rf600 and logit600.
- **logit600 fit:** the damped fit converged. It is the best-calibrated model, but it ranks no better than the historical rate.
- **Ranking and value differ:** a better PR-AUC did **not** produce a better controller (§2), which is why the brief asked not to optimize PR-AUC alone.

## 2. Controller-level utility

**Setup:**

- Budget 256 MB, with simulated pressure events at 128 MB.
- Failure injection: 10% bit flips and 5% deletes per write.
- Verified recovery in every writing arm. There were 0 failed and 0 tainted outputs in every arm.
- Net cost = Σ TTFT + λ · GB written.

| λ (s/GB) | Arm | Net cost (s) | Σ TTFT (s) | GB written | Unused GB | Missed reuse | Offload precision |
|---|---|---|---|---|---|---|---|
| 0.5 | LRU | 2,079.5 | 2,079.5 | 0 | 0 | 482 | — |
| 0.5 | REACT_R (reactive-only) | 1,792.6 | 1,732.9 | 119.3 | 95.1 | 84 | 0.19 |
| 0.5 | recency@cal | 1,779.5 | 1,721.0 | 117.2 | 94.5 | 81 | 0.19 |
| 0.5 | **COST (rf600@cal)** | 1,777.7 | 1,719.4 | 116.6 | 94.8 | 80 | 0.18 |
| 0.5 | ORACLE (non-deployable) | 1,685.4 | 1,679.0 | 12.8 | 2.1 | 58 | 0.83 |
| 2 | LRU | 2,079.5 | 2,079.5 | 0 | 0 | 482 | — |
| 2 | REACT_R | 1,971.6 | 1,732.9 | 119.3 | 95.1 | 84 | 0.19 |
| 2 | recency@cal | 1,955.3 | 1,721.0 | 117.2 | 94.5 | 81 | 0.19 |
| 2 | **COST** | 1,952.9 | 1,720.9 | 116.0 | 94.3 | 82 | 0.18 |
| 2 | ORACLE | 1,704.6 | 1,679.0 | 12.8 | 2.1 | 58 | 0.83 |
| 8 | LRU | 2,079.5 | 2,079.5 | 0 | 0 | 482 | — |
| 8 | REACT_R | 2,687.6 | 1,732.9 | 119.3 | 95.1 | 84 | 0.19 |
| 8 | recency@cal | 2,046.7 | 2,046.7 | 0 | 0 | 482 | — |
| 8 | **COST** | 2,026.9 | 2,026.9 | 0 | 0 | 465 | — |
| 8 | ORACLE | 1,781.5 | 1,679.0 | 12.8 | 2.1 | 58 | 0.83 |

Offload precision is the fraction of offload writes that were restored before eviction or the end of the run.

The other calibrated predictors fell within ±0.3% of COST at every λ: lfu, hist, logit_d0 and logit600. Full results are in `results/p4d1/utility/holdout.json`.

### Paired comparisons (relative net cost; 95% cluster bootstrap over 61 devices)

| λ | COST vs REACT_R | COST vs recency@cal | COST vs LRU | ORACLE vs REACT_R |
|---|---|---|---|---|
| 0.5 | −0.83% [−1.38, −0.34] | −0.10% [−0.54, +0.36] | −16.8% [−19.8, −14.0] | −6.0% [−6.9, −5.1] |
| 2 | −0.95% [−1.54, −0.39] | −0.12% [−0.59, +0.36] | −6.4% [−9.0, −4.0] | −13.5% [−14.4, −12.8] |
| 8 | −24.6% [−25.7, −23.3] | −0.74% [−1.42, −0.11] | −2.0% [−3.1, −0.9] | −33.7% [−34.6, −32.9] |

### Gates (frozen in protocol §5.4)

| λ | B1 (≤ −3% vs REACT_R, CI < 0) | B2 (CI < 0 vs recency) | B3 (missed reuse ≤ REACT_R + 10% of revisits) |
|---|---|---|---|
| 0.5 | fail (−0.8%) | fail | pass |
| 2 | fail (−0.9%) | fail | pass |
| 8 | pass (−24.6%) | pass | **fail** (465 vs 84 + 67) |

Regimes passing all three gates: 0 of 3. **Decision: NO-GO.**

## 3. Interpretation

1. **The decision rule degenerates to one of two fixed policies.**
   - At λ ≤ 2, writes are cheap relative to a recompute: about 1 s at 1K tokens, against about 0.1 s for 56 MB at λ = 2. Nearly every victim passes p · Δt ≥ θλ·GB for any p the predictors output, so COST behaves like reactive-only.
   - At λ = 8, nearly every victim fails the test, so COST behaves like LRU, with slightly better victim choice. That is why it misses reuse.
   - In between, the predictors do not separate sessions sharply enough for θ to select a useful subset. Every deployable arm has 18–19% offload precision, against 83% for the oracle.
2. **The headroom is real, but not reachable with these features.**
   - The oracle cuts net cost by 6–34% against reactive-only.
   - It writes 89% fewer bytes: 12.8 GB against 119 GB.
   - It misses fewer reuses: 58 against 84.
   - So the cost of writing for sessions that never return (95 of 119 GB) is the main lever. But history-only features (age, count, inter-arrival) cannot tell which session will return within 600 s at this trace's base rate of about 0.5.
3. **Victim selection adds little.**
   - At λ = 8, COST's victim choice gives −2.0% vs LRU and −0.7% vs recency. These are significant but small.
4. **P4-D0's "GO (modest)" for revisit prediction does not carry over to decision value.**
   - P4-D0's GO was about label metrics. Here, with the decision label and the cost-aware rule, the benefit over reactive-only is under 1% wherever missed reuse stays acceptable.

## 4. What this does not show

- That prediction is useless in general. Content-aware features (task type, user activity, an explicit "conversation open" signal) were not available in the public traces and might change this.
- Anything about measured MLX latency. This phase is a simulation; Phase E measures.

## 5. Limitations

- Cost models are linear fits to P4-D0 measurements.
- The memory budget and pressure events are simulated in this phase.
- Sessions are placed on devices synthetically; the traces come from a datacenter.
- The holdout is reused (§ caveat above).
- Revisit counts are small: 667 revisits in total over 61 holdout devices.
