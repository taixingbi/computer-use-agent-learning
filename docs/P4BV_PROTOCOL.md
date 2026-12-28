# P4-B-V protocol: capacity-model validation and latency-drift diagnosis

**Status:** pre-registered 2026-12-22, before any P4-B-V data. **Frozen inputs:** `results/p4bv/frozen_predictions.json` (models, plan, planned predictions, estimator code hash), `experiments/p4bv/design.py`.

**Unchanged:**
- the P4-B protocol, its amendments, raw results, the frozen estimator, thresholds and decisions D10/D11;
- H1 and H2 of P4-B, which are not re-evaluated.

**Data separation:**
- **Development diagnostics (not used for scoring):** all P4-B data, including the primary run, plus the P4-B-V smoke (`dev-v` IDs).
- **Validation data:** fresh, `val` IDs only.

## Phase 1: capacity-model validation

### 1.1 Candidates (fixed; never tuned on P4-B-V data)

| Model | Definition |
|---|---|
| **A** | The frozen P2-G record-LRU estimator: kv 4 MiB, rot 10 MiB, window 2 chunks, **budget 1,600 MiB** |
| **B** | The same code and sizes, **budget 1,792 MiB**: the runtime-reported disk-store cap (`cap_mib=1792.0`, `limiter=max_kv_size`) |

- No other candidate is introduced.
- B's budget is a value read from the runtime, not fitted. Whether the disk-store size is the *effective* prefix-cache capacity is exactly what is tested; it is not assumed.

### 1.2 Design

| Element | Setting |
|---|---|
| Cells (grid) | L ∈ {4K, 8K} × N ∈ {4, 6, 8} × {RR, ZIPF} |
| Boundary cells | 4K × 9 RR (B's predicted boundary: B 0.00); 8K × 5 RR (both predict the 8K RR cliff between N = 4 and 5) |
| Repetitions | 3 for the informative and boundary cells (4K × 8 RR, 4K × 9 RR, 8K × 4 RR, 8K × 5 RR, 8K × 6 ZIPF, 8K × 8 ZIPF); 2 for the others. 42 cell runs |
| Fresh requests | New session texts (random nonces). ZIPF orders from new seeds (`4100 + 10·rep + N`; P4-B used `7 + N`). RR order is fixed by definition |
| Reset | Before **every** cell run: unload and reload Gemma (32,768, parallel 1), runtime check, 60 s idle gap. Each run starts with an empty cache, so A and B are replayed from an empty state per run |
| Order | Rep 1 seeded random (plan seed 2024), rep 2 its reverse, rep 3 a new seeded order. Packed into 5 experiment sessions of about 30 min; one ISO 4K and one ISO 8K run per session (TTFT reference only) |
| Schedule | Cool start (≥ 120 s, thermal nominal, 3 baselines, 120 s idle); 50 s blocks; **end-of-block sentinel**; 60 s gaps; one request in flight; 10K prompt cap; 45 min hard cap per session |
| Requests | As P4-B: 1-token non-streamed, every 4th streamed at 64 tokens; 4 visits per session |

### 1.3 Measurements

| Quantity | Source | Role |
|---|---|---|
| Server-reported cached tokens | Server log, aligned per request | **Observed residency** (the only ground truth) |
| Predicted cached tokens, A and B | Frozen code replayed on the actual request sequence of each run, from empty after its reset | Prediction |
| Residency R per run | Σ cached / Σ expected reusable over revisits | Observed |
| **Disk-store eviction evidence** | `lifetime_evicted_mib`, `used_mib`, `records` from the server log (about every 2 min), per run | Reported **separately** from residency; never used to compute R |
| Session reuse distance | Per revisit: requests and MiB of distinct other prompts since the session's previous visit (from token IDs) | Descriptive |
| TTFT, time under load | Client timing; elapsed, cumulative active time, time since previous request | Descriptive |
| Process and GPU memory, GPU utilisation | Sampler (LM Studio footprint; IORegistry GPU in-use memory and device utilisation) | Descriptive |
| Thermal | OS thermal state; end-of-block sentinel ratio vs cool baseline | Descriptive / S1 |

### 1.4 Metrics, CIs and decision (fixed)

- **Scored set:** revisits (session requests that are not the session's first visit) in non-ISO `val` runs. Each must be aligned, error-free and token-matched.
- **Agreement:** a revisit agrees with model m if `observed // 256 == predicted_m // 256` (chunk level).
- **CIs:** 95% percentile cluster bootstrap, 5,000 resamples, seed 1. Clusters are logical session × run. The A–B difference is **paired**: the same resampled clusters for both models.

| # | Metric | Definition |
|---|---|---|
| M1 | Revisit agreement, per model | Overall, and per L |
| M2 | Δ = agreement(B) − agreement(A) | Overall, paired CI |
| M3 | Run-level band agreement, per model | Share of cell runs where band(R_obs) = band(R_pred). Bands: resident ≥ 0.95 > between > 0.90 ≥ lost |
| M4 | Informative-set agreement | M1 restricted to revisits where A and B predict different chunk counts |

**Model PASS:** M1 ≥ 0.95 overall **and** at each L, with each CI lower bound ≥ 0.90, **and** M3 ≥ 0.90.

**Decision:**

| Outcome | Rule |
|---|---|
| **B validated, better than A** | B passes and Δ CI lower > 0 |
| **A validated, better than B** | A passes and Δ CI upper < 0 |
| **Both pass, not distinguishable** | Both pass and the Δ CI includes 0 |
| **One passes, difference not significant** | Reported as that model passing, with the comparison inconclusive |
| **FAIL** | Neither passes: the capacity model is not an adequate predictor on this runtime |
| **INCONCLUSIVE** | Any validity condition below fails |

**Validity:**
- ≥ 99% of requests aligned;
- no stopping rule fired in a session that contributes scored runs;
- the runtime check passes after every reset;
- ≥ 2 valid runs of 4K × 8 RR, the cell where A and B differ by design;
- ≥ 40 revisits in the informative set (M4).

**Secondary questions (fixed rules):**

| Question | Rule |
|---|---|
| **Q-cliff: is the 8K RR cliff reproducible?** | Yes if 8K × 4 RR has R ≥ 0.95 in every rep, and 8K × 6 RR and 8K × 8 RR have R ≤ 0.10 in every rep. 8K × 5 RR locates the cliff (descriptive) |
| **Q-signal: is residency a reliable, independent contention signal?** | Yes if (i) the R band agrees across reps in ≥ 90% of cells, (ii) excluding thermally flagged blocks (S1) changes the R band of no cell, and (iii) R is never in the "between" band in more than 10% of runs. (iii) checks that R is effectively binary at the cell level, as observed in P4-B |

## Phase 2: latency-drift diagnosis

**Target:** the post hoc additive slowdown of cached revisits (+0.06–0.08 s) late in P4-B primary session 3.

### 2.1 Design

Two experiment sessions (D1, D2), after the validation sessions. Same cool start and guards; end-of-block sentinel on every block. Each session repeats a **cycle**:

1. **History block H**, about 45 s:
   - **THRASH:** cold 8K prompts with fresh prefixes; heavy disk-store writes and evictions.
   - **LIGHT:** cached revisits of one 4K prefix.
   - **IDLE:** no requests, a 45 s wait.
2. 60 s idle gap.
3. **Probe block P**, the same in every cycle:
   1. warm-up: first request after idle;
   2. persistent prefix X (4K, the same in every cycle): its cached tokens show whether the history evicted it, and its TTFT when cached;
   3. a new 4K anchor prefix, cold (compute, per 1K tokens);
   4. 4 revisits of that anchor (cached restores, about 3,840 cached tokens);
   5. one cold 2K prompt;
   6. the end-of-block sentinel.
4. 60 s idle gap.

**Order:**
- D1 history sequence: T L I | I L T | L T I | I T L. Each history appears once per triple, and positions rotate.
- D2 is the reverse of D1.
- At most 12 cycles. No new cycle starts if it would pass 42 minutes.

**Recorded:** thermal state, sentinel ratio, GPU device utilisation and in-use memory, LM Studio footprint, cached tokens, elapsed and cumulative active time.

### 2.2 Metrics and decision (fixed)

Per P block:
- **restore** = geometric mean of the 4 anchor revisits;
- **compute** = cold 4K anchor TTFT per 1K tokens;
- **cold2k** = cold 2K TTFT per 1K tokens;
- **first** = warm-up TTFT;
- **X** = cached tokens and TTFT.

| # | Metric | Definition |
|---|---|---|
| D-time | Drift, per session | gm(restore, last third of cycles) ÷ gm(restore, first third); same for compute |
| D-hist | History effect, pooled | gm(restore after THRASH) ÷ gm(after IDLE), and LIGHT ÷ IDLE; same for compute |
| D-first | First-request effect | First anchor revisit ÷ later anchor revisits; warm-up TTFT over time (descriptive) |

CIs: percentile bootstrap over cycles (5,000 resamples, seed 1).

| Conclusion | Rule |
|---|---|
| **Drift reproduced** | D-time(restore) ≥ 1.10 with CI lower > 1.05 in at least one session |
| **Drift controlled** | D-time(restore) CI within [0.95, 1.05] in both sessions, **and** both D-hist(restore) CIs within [0.95, 1.05] |
| **Inconclusive** | Otherwise |

**Attribution** (only if the drift or a history effect is reproduced):
- **History:** D-hist(restore, THRASH) ≥ 1.10 with CI lower > 1.05.
- **Heat-consistent:** compute slows too (D-time compute CI lower > 1.00), restore and compute slow in similar proportion (the ratio of their D-time values has a CI containing 1), and sentinel ratios are higher late than early. The OS thermal state alone is never sufficient.
- **Restore-path specific:** restore slows (CI lower > 1.05) while compute does not (CI includes 1).
- **Unidentified:** none of these. It is retained as a limitation.

## Phase 3: research decisions (rules)

| Question | Answered by |
|---|---|
| Does B predict residency better than A on fresh data? | §1.4 decision (Δ and model PASS) |
| Is the capacity cliff reproducible? | Q-cliff |
| Is residency a reliable independent contention signal? | Q-signal |
| Can latency drift be controlled enough for scheduler comparisons? | "Drift controlled" → yes. "Drift reproduced" → no, unless an interleaved control (ISO probe in every block window) is added to any scheduler comparison. "Inconclusive" → stop and report |

If Phase 1 is INCONCLUSIVE or Phase 2 is inconclusive, stop and report. The estimator is never refitted, and no candidate is added.

## Safety (unchanged from P4-B; Amendment 3 §4)

- `Runner.checks()` before every request: SafetyGuard (memory pressure, available memory, swap), power-source change, battery policy.
- P4-B guards: swap > 512 MB, thermal critical or serious twice, 3 errors or > 2% failures, 45 min hard cap.
- Runtime check at start, after every reset and after every run.
- Per-run server-log verification and checkpoint.
- No overwrite of an existing session directory; no automatic rerun.
- LM Studio restored to qwen/qwen3-vl-8b, 8192, parallel 4 after every session and on abort.

## Smoke (development, `dev-v` IDs; before any validation session)

| # | Gate |
|---|---|
| V1 | Every smoke request aligned |
| V2 | After each reset, the first session request has fewer than 256 cached tokens, and the runtime check passes |
| V3 | A and B replay per run; predictions are produced for every scored-type row |
| V4 | End-of-block sentinel present in every block |
| V5 | GPU fields present in the samples |
| V6 | Checkpoint written after every run; `Runner.checks()` count = request count |
| V7 | One drift cycle of each history runs and produces every probe |
| V8 | LM Studio restored |

If any gate fails: stop and report.
