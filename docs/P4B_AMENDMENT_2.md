# P4-B protocol: Amendment 2 (approved changes P1, P2, P4; 2026-12-21)

**What this amends.** `docs/P4B_PROTOCOL.md`, `docs/P4B_MEASUREMENT_PLAN.md` and `docs/P4B_AMENDMENT_1.md`. Those files stay as written; where they differ from this amendment, this amendment governs.

**Origin.** The first smoke test (`reports/P4B_smoke.md`) found that the server reuses the token prefix of an immediately preceding short request. The user approved proposals P1, P2 and P4; P3 was not adopted.

**Timing.** Written before the smoke re-run. No P4-B outcome data exist beyond the first smoke run's development data.

**Unchanged:** the frozen estimator, the contention thresholds, the gates G1/G2/H1, the primary design and plan, the sentinel development check (Amendment 1 §3), and the other smoke gates.

## P1. "Cold" means no chunk restored

- **Definition.** A warm-up, sentinel, baseline sentinel or session first visit is **cold** if the server-reported cached tokens are **< 256**, meaning no 256-token chunk was restored from the prompt cache.
- **Recorded separately.** Any cached count between 1 and 255 is the **token-level reuse** of a short preceding request. It goes in its own field (`token_reuse = rt_cached if 0 < rt_cached < 256`) and is summarised per run.
- **Observed residency R is unchanged:** Σ server cached tokens / Σ expected reusable tokens over revisits. No rounding is applied to observed values.

**Revised smoke gates:**

| Gate | Revised PASS criterion |
|---|---|
| S1 Warm-up writes nothing to the disk-chunk cache | (a) Both identical warm-ups have cached < 256, and every warm-up in the run has cached < 256. (b) The cached probe X restores the same cached tokens after three warm-ups as before them (> 0). Token-level reuse values are reported. |
| S3 Sentinel cold, expected footprint | Every sentinel (dedicated, baseline and block) has cached < 256. The dedicated sentinel's identical repeat restores 2,048 tokens (8 chunks, so 112 MiB inferred). |

## P2. H2 compares chunk-level restores

- **H2 agreement:** the share of aligned session requests with ⌊observed cached / 256⌋ = ⌊predicted cached / 256⌋, overall and at each context length. The threshold (≥ 0.95) is unchanged.
- **Exact-token agreement** is reported next to it, with the number of requests where the two differ only by token-level reuse.
- **H1 is unaffected:** it uses observed R and the observed class, as in Amendment 1 §1.

## P4. Cool baseline shares the block request context

- **New baseline procedure.** Each of the 3 cool-baseline sentinels is preceded by a warm-up (the same ≤ 200-token form as in blocks), 20 s apart, so the baseline sentinels sit in the same position as block sentinels (after an idle gap and a warm-up).
- **Baseline value:** the median of the three, as before. The > 5% flag rule is unchanged.
- **Reported in the smoke output (descriptive, not a gate):** the ratio of each block sentinel to the baseline. In a short cool smoke run it is expected to be near 1.0, against 0.93 in the first smoke run.

## Outcome

The smoke re-run under this amendment passed all eight gates (`reports/P4B_smoke.md`, re-run section; data in `results/p4b/smoke2/`). Block sentinel ratios to the new cool baseline were 0.994–1.001.
