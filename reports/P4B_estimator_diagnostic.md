# P4-B cache estimator diagnostic (development data)

**Date:** 2026-12-21. **Script:** `experiments/p4b/estimator_diag.py`. **Output:** `results/p4b/estimator_diag.json`.

**Scope and rules:**
- **Data:** every P4-B development session with aligned server logs (smoke, smoke2, sentinel_dev).
- **Estimator:** the frozen P2-G record-LRU estimator (kv 4 MiB, rot 10 MiB, budget 1,600 MiB, window 2 chunks) is replayed unchanged, once per model load.
- **Nothing fitted or changed:** no parameter is fitted, H1 and H2 keep their original definitions, and no threshold changes.
- **Counterfactual budget:** the replay with 1,792 MiB is **post hoc and diagnostic only**. It locates the cause; it is not validation and feeds no decision.

## 1. Predicted vs observed cached tokens

Session requests aligned to the server log. "Chunk-level" is the H2 measure (Amendment 2 P2).

| L | Requests (revisits) | Chunk-level agreement | Exact-token agreement | Over-predicted | Under-predicted | Σ observed cached, revisits | Σ predicted | Σ expected reusable |
|---|---|---|---|---|---|---|---|---|
| 2K | 96 (76) | **1.00** | 1.00 | 0 | 0 | 136,192 | 136,192 | 136,192 |
| 4K | 80 (62) | **0.40** | 0.375 | 0 | **50** | 238,080 | 53,760 | 238,080 |
| 8K | 112 (86) | **1.00** | 0.955 | 0 | 5 | 396,810 | 396,800 | 682,496 |

- **Errors go one way:** the frozen estimator never over-predicts. Every 4K error is a predicted miss that the runtime actually served in full.
- **The 8K exact-token differences** (5 requests, +5 tokens each) are the chat-template token reuse recorded in Amendment 2 P1. They are not chunk errors.

**By cell** (revisit residency R = Σ cached / Σ expected reusable):

| Source | Cell | Sentinel | R observed | R predicted (1,600) | Chunk agreement | R predicted (1,792, post hoc) |
|---|---|---|---|---|---|---|
| sentinel_dev | **4K × 8 RR** | ON | 1.00 | **0.00** | 0.25 | 1.00 |
| sentinel_dev | **4K × 8 RR** | OFF | 1.00 | **0.00** | 0.25 | 1.00 |
| sentinel_dev | 8K × 4 RR | ON / OFF | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 | 1.00 |
| sentinel_dev | 8K × 6 RR | ON / OFF | 0.00 / 0.00 | 0.00 / 0.00 | 1.00 | 0.00 |
| sentinel_dev | ISO 4K, ISO 8K | ON / OFF | 1.00 | 1.00 | 1.00 | 1.00 |
| smoke, smoke2 | 2K × 2 RR / ZIPF, ISO 2K, 8K × 2 RR | ON | 1.00 | 1.00 | 1.00 | 1.00 |

The whole 4K disagreement comes from one cell, 4K × 8 RR. The 0.25 agreement there is the 8 first visits, which are cold in both prediction and observation.

## 2. Possible causes, ordered by the evidence

1. **Budget: fitted 1,600 MiB versus the runtime's 1,792 MiB.**
   - The server log reports `disk budget: stage=final target_tokens=32,768 desired_gib=1.75 cap_gib=1.75 limiter=max_kv_size` and `cap_mib=1792.0` in every usage line.
   - The estimator's own docstring derives 1,792 MiB from the engine source. P2-G replaced it with a fitted 1,600 MiB, because 1,792 "over-predicted survival in the capacity phase" (`results/p2g/frozen_model.json`).
   - A rendered 4K session prompt is 4,101 tokens, or 16 chunk keys. Eight RR sessions sit just under the 1,792 MiB store at 14 MiB per chunk, but over 1,600. In the estimator's LRU, the next session to be visited is always the oldest, so a budget even slightly too small evicts exactly the records needed next. Predicted residency falls from 1.0 to 0.0.
   - The post hoc replay at 1,792 MiB agrees on every development request (1.00 at 2K, 4K and 8K). So the 4K failure is fully accounted for by the budget **on this data**.
2. **The eviction policy is not strict record-level LRU in every regime.**
   - P2-G's capacity phase found the opposite error at 1,792 (over-predicted survival). One budget value cannot fit both data sets, so the record-level LRU mechanism is probably right in some regimes and wrong in others.
   - Possible differences: which records the runtime evicts first (stale per-visit tail chunks, or rotating records outside the window), or the moment at which the budget is enforced.
   - The runtime does not log individual evictions, so this cannot be resolved from P4-B data.
3. **A second cache tier.**
   - In the sentinel check, 4K × 8 kept full reported residency with the store at its cap (1,782–1,791 MiB used of 1,792).
   - The in-block sentinel slowed those restores by about 25% without reducing reported cached tokens. That fits restores being served from a different tier (memory versus disk) depending on recent writes.
   - The estimator models only the disk store. This is a hypothesis: the runtime does not report the tier.
4. **Chat-template tokens at design time (an error in the design-stage feasibility study).**
   - The feasibility simulation (`experiments/p4b/feasibility.py`, D6) built prompts of exactly L tokens. Rendered prompts are L + 4 or L + 5, which adds a chunk key at 4K.
   - With real prompt lengths, the frozen estimator predicts **0.00** for 4K × 8 RR in the primary plan, not the "0.85–0.94, borderline" in `reports/P4B_design_review.md`.
   - This does not change how H1 is scored: predictions are always replayed on the actual request sequence. It does mean 4K × 8 RR will probably **not** be a borderline (unscored) cell, contrary to the design review.

**Prediction only: the primary plan (seed 11) replayed with real prompt lengths.** Under both budgets, every primary cell is predicted fully resident except 8K × 8 RR (0.00), with one exception: **4K × 8 RR is the only primary cell whose prediction depends on the budget** (1,600: 0.00; 1,792: 1.00).

## 3. Does the primary protocol remain scientifically meaningful?

**Observed outcomes: yes.**
- R, T, the observed classes, the contention points N\*(L, pattern), fairness and the TTFT cost of contention come only from server-reported cached tokens and client timings (Amendment 1 §1). The estimator plays no part in them.
- The development data show these measurements behave as intended: full residency where expected, total loss at 8K × 6, and alignment of 100%.

**H2: meaningful, but its outcome is largely foreseeable.** Projection from development data, not a result:
- the primary plan has 240 session requests at 4K, 64 of them in 4K × 8 RR (48 revisits);
- if that cell behaves as in development, 4K agreement is about 0.80 and overall about 0.93, both below 0.95;
- H2 would fail. That is a legitimate pre-registered test of the frozen model on fresh data, but it would mostly confirm what this diagnostic already shows.

**H1: weak, as defined.**
- Of the 18 non-ISO primary cells, the frozen estimator predicts contention in only 8K × 8 RR and 4K × 8 RR. The other 16 are far from capacity and agree almost by construction.
- If 4K × 8 RR is observed not contended, as in development, H1 scores about 17/18 = 0.94 ≥ 0.90 and is "supported", even though the estimator failed in one of only two informative cells.
- **H1 is not changed.** If the primary run goes ahead, the H1 result must be reported with its per-cell disagreements next to the headline. `primary_analysis.json` already lists them under `H1.disagreements`.

**Conclusion.** The primary run would still produce a valid, estimator-independent map of contention for 2K–8K × N ≤ 8. As a test of the capacity model, it is close to settled in advance at 4K, and H1 cannot separate a good model from one that fails at the cliff. **The estimator is inadequate as a predictor near capacity on this runtime.** Whether to run the primary anyway, as an observational map with the estimator test reported as expected-negative, is a decision for review.

## 4. Proposed preregistered validation study (fresh data; not run, not approved)

**P4-B-V: capacity-model validation near the cache cliff.**

| Element | Proposal |
|---|---|
| **Candidates, fixed in advance** | (a) the frozen P2-G estimator (1,600 MiB) unchanged; (b) the same mechanism with the budget **read from the runtime log** (`cap_mib`, here 1,792), not fitted to outcomes. No other variants; no fitting on the validation data |
| **Fresh data** | New seeds, new session texts and new request orders, never seen by either candidate. Dev data (smoke, sentinel_dev, the Amendment 3 check) is used only for the design |
| **Cells** | Chosen around predicted capacity, where models disagree. Each crossed with RR and ZIPF, 3 reps, with a cache reset before each cell run so states are comparable: 2K × N ∈ {12, 14}, 4K × N ∈ {6, 7, 8, 9}, 8K × N ∈ {3, 4, 5}. No 16K contexts. The chunk counts span the 1,600 → 1,792 MiB range |
| **Order** | Randomized and counterbalanced, fixed by seed before the run |
| **Primary metric** | Per-request chunk-level agreement between predicted and server-reported cached tokens, **restricted to revisits** (first visits are trivially cold) |
| **Secondary** | Per-cell class agreement (R ≥ 0.95, 0.90–0.95, ≤ 0.90); calibration of predicted vs observed R |
| **Pre-set pass criterion** | Revisit chunk-level agreement ≥ 0.95, with 95% cluster-bootstrap CI lower bound ≥ 0.90, at each L, and class agreement in ≥ 90% of cells. Candidates are compared on the same requests (paired) |
| **Interpretation** | A candidate that passes is described as validated **only for this runtime build and model** (CLI commit recorded). Failing both → the capacity model is dropped from P4-C/D design, and contention is treated as an empirical, measured quantity |
| **Safety and schedule** | The same guards as P4-B (Amendment 3 §4), 50 s / 60 s blocks, sessions ≤ 45 min. About 2 sessions (estimate to be computed before approval) |

Nothing in this proposal changes P4-B's H1, H2 or thresholds.
