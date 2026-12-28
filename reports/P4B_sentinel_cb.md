# P4-B counterbalanced end-of-block sentinel check (Amendment 3)

**Date:** 2026-12-21, 21:17–22:07. **Data:** development only (`dev-cb` IDs). **Output:** `results/p4b/sentinel_cb1/`, `results/p4b/sentinel_cb2/`, `results/p4b/sentinel_cb.json`, `reports/figures/p4b/sentinel_cb.png`.

**Result: NOT MATERIAL. Sentinel validation: PASS.** All five pre-registered criteria are false, and the check is valid on every validity condition. The end-of-block sentinel is adopted for the primary run, as Amendment 3 §3 provides. The earlier in-block result (`reports/P4B_sentinel_dev.md`, commit `160924e`) is unchanged and not reinterpreted.

## 1. Validity

| Condition (Amendment 3 §3) | Value | Status |
|---|---|---|
| Server-log alignment | 330 / 330 requests; every run verified after it finished | PASS |
| Errors / stopping rules | 0 / none; both sessions RUN_OK | PASS |
| Runtime check after every reset | 12 resets (6 per session); configuration exact each time | PASS |
| Memory pressure / swap growth | 1 / 0 MB | PASS |
| Power | AC throughout | PASS |
| `Runner.checks()` invoked before every request | 165 / 165 in each session | PASS |
| All 4 pairs complete | yes | PASS |
| LM Studio restored after each session | qwen/qwen3-vl-8b, 8192, parallel 4 | PASS |

Cool baselines were 0.530 (cb1) and 0.527 (cb2) s per 1K tokens. The 10 end-of-block sentinels read 0.978–0.996 × baseline, so **no block was flagged**.

## 2. Pre-registered comparison: 4K × 8 RR

**Pooled over 4 pairs** (96 revisits and 32 clusters per condition; T against ISO 4K of the same condition):

| | R [CI] | T [CI] | Class | Revisit TTFT (gm) |
|---|---|---|---|---|
| Sentinel ON | 1.000 [1.000, 1.000] | 1.039 [1.027, 1.051] | not contended | 0.287 s |
| Sentinel OFF | 1.000 [1.000, 1.000] | 1.009 [0.980, 1.040] | not contended | 0.284 s |

S3 (first request of each block dropped from T): not contended under both conditions.

**Per pair** (T against the ISO run of the same condition, same experiment session):

| Pair | Order | ON: class, T | OFF: class, T | Λ (ON/OFF) |
|---|---|---|---|---|
| 1 | ON → OFF | not contended, 1.033 | not contended, 1.007 | 0.987 |
| 2 | OFF → ON | not contended, 1.034 | not contended, 0.982 | 1.014 |
| 3 | OFF → ON | not contended, 1.039 | not contended, 1.021 | 1.021 |
| 4 | ON → OFF | not contended, 1.051 | not contended, 1.028 | 1.026 |

**Latency, carry-over and first requests:**

| Quantity | Value | 95% CI |
|---|---|---|
| Λ, all revisits | 1.012 | [0.996, 1.026] |
| Λ_b1, block 1 (no prior sentinel in either condition; control) | 1.002 | [0.984, 1.021] |
| **Λ_carry**, blocks ≥ 2 (ON blocks follow an end-of-block sentinel) | **1.018** | **[1.002, 1.033]** |
| ΔR_carry | 0.000 | (R = 1.00 in every block) |
| First session request per block, ON / OFF (descriptive; n = 4 each) | 1.089 (0.300 s vs 0.276 s) | — |
| Λ by order: ON→OFF pairs / OFF→ON pairs | 1.006 / 1.017 | — |

**Materiality:**

| Criterion | Value | Material |
|---|---|---|
| 1. Pooled class differs | not contended / not contended | no |
| 2. \|ΔR\| ≥ 0.10 | 0.000 | no |
| 3. Pair class differs in ≥ 2 of 4 pairs | 0 of 4 | no |
| 4. Λ ≥ 1.10 with CI lower > 1.05 | 1.012 [0.996, 1.026] | no |
| 5. Λ_carry ≥ 1.10 with CI lower > 1.05, or \|ΔR_carry\| ≥ 0.10 | 1.018 [1.002, 1.033]; 0.000 | no |

**Decision (pre-registered): not material.**

## 3. Reading

- **The in-block slowdown is gone.** Under the Amendment 1 design, 4K × 8 revisits ran at 0.35 s with the sentinel and 0.28 s without (T 1.244). With the sentinel at block end, revisit TTFT is 0.287 s with it and 0.284 s without.
- **A small carry-over exists.** Revisits in blocks after an end-of-block sentinel are about 1.8% slower; the CI excludes 1 but not much else. This is far below the 10% materiality bound, so it cannot move a class boundary on its own. Block 1, with no prior sentinel, shows no difference (1.002), as designed. Disk-store eviction is larger in ON runs (254–274 MiB vs 144–164 MiB per run), consistent with the sentinel's records displacing some others. Reported residency is still 1.00.
- **Why T(ON) exceeds T(OFF) in every pair.** The ISO denominator is faster under ON (0.276 s vs 0.281 s), and Λ adds about 1%. Neither is large enough to matter here. Both T values sit in "not contended", with upper CI bounds ≤ 1.051.
- **First request per block:** 9% slower under ON, but n = 4 per condition; descriptive only. S3 removes these requests from T in the primary run.
- **No order effect** of note (1.006 vs 1.017).

## 4. Limitations

- Four pairs, one cell (4K × 8 RR), one runtime build.
- The cache was reset before every run. The primary run does not reset between cells, so carry-over from preceding cells is bounded only by the within-run measure (Λ_carry).
- Cache tier (memory vs disk) is not observable; restore latency is measured through client TTFT.
- The sentinel now measures the thermal state at the **end** of a block. That is after about 50 s of load, not before the block's requests.
