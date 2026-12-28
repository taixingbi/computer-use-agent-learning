# P4-B-V Phase 1: prefix-cache capacity validation

**Date:** 2026-12-22. Five validation sessions, 08:00–10:59, all on AC power.
**Protocol:** `docs/P4BV_PROTOCOL.md`. Predictions were frozen before any data was collected (`results/p4bv/frozen_predictions.json`, commit da6d921).
**Analysis:** `experiments/p4bv/analyze.py phase1` → `results/p4bv/phase1.json`.
**Figure:** `reports/figures/p4bv/residency_observed_vs_predicted.png`.

**Workloads:** every run used fresh prefix IDs and seeds that did not appear in any P2-G, P4-A or P4-B workload. Nothing was tuned on these results. Neither the A nor the B parameters changed after the freeze.

## 1. Pre-registered outcome

| Item | Result |
|---|---|
| Validity | **Valid**. 5/5 session checks pass; 1,122/1,122 requests aligned with the server log; every cache reset showed the expected runtime; 3 runs of 4K × 8 RR; 82 informative revisits (≥ 40 required) |
| Model A (budget 1,600 MiB, frozen P2-G fit) | **FAIL** |
| Model B (budget 1,792 MiB, runtime-reported store cap) | **PASS** |
| M2: Δ B − A in revisit agreement | +0.128 [0.085, 0.171] |
| **Decision** | **B validated, better than A** |
| Q-cliff: is the 8K RR cliff reproducible? | **Yes** |
| Q-signal: is residency a reliable independent signal? | **No, by the pre-registered rule.** Rep band agreement 0.857 < 0.90; see §3 |

The decision row follows the protocol's decision table. "Better" applies only to the workloads and runtime configuration below.

### M1: revisit chunk agreement, with 95% cluster-bootstrap CIs

643 scored revisits in 196 clusters.

| Model | Overall | 4K | 8K | M3: run band agreement | PASS rule |
|---|---|---|---|---|---|
| A (1,600 MiB) | 0.872 [0.829, 0.915] | **0.778** [0.692, 0.855] | 0.969 [0.946, 0.988] | 0.853 | fails: 4K below 0.95, M3 below 0.90 |
| B (1,792 MiB) | **1.000** [1.000, 1.000] | 1.000 | 1.000 | 1.000 | passes |

### M4: informative revisits (where A and B disagree)

| Model | Agreement on the 82 informative revisits |
|---|---|
| A | 0/82 |
| B | 82/82 |

The informative revisits came from 4K × 8 RR, 8K × 6 ZIPF and 8K × 8 ZIPF.

### A's five band disagreements (B had none)

| Cell | Rep | Observed R | A predicted | B predicted |
|---|---|---|---|---|
| 4K × 8 RR | 1 | 1.00 | 0.00 | 1.00 |
| 4K × 8 RR | 2 | 1.00 | 0.00 | 1.00 |
| 4K × 8 RR | 3 | 1.00 | 0.00 | 1.00 |
| 8K × 6 ZIPF | 2 | 1.00 | 0.944 | 1.00 |
| 8K × 8 ZIPF | 2 | 1.00 | 0.875 | 1.00 |

4K × 8 RR is the cell that failed in P4-B. It was fully resident in all three fresh reps, as B predicted.

## 2. Cliff (Q-cliff)

| Cell | Revisit residency R per rep | Revisit TTFT |
|---|---|---|
| 8K × 4 RR | 1.00, 1.00, 1.00 | 0.331 s |
| 8K × 5 RR (boundary) | 0.00, 0.00, 0.00 | 4.21–4.22 s |
| 8K × 6 RR | 0.00, 0.00 | 4.21–4.24 s |
| 8K × 8 RR | 0.00, 0.00 | 4.22–4.23 s |
| 4K × 8 RR | 1.00, 1.00, 1.00 | 0.284–0.290 s |
| 4K × 9 RR (boundary) | 0.00, 0.00, 0.00 | 2.10 s |

The R values printed as 0.00 are below 0.0001; they count only the 5 template tokens.

**The cliff is reproducible and sharp.** At 8K it lies between N = 4 and N = 5, and at 4K between N = 8 and N = 9. Both models predicted both boundaries. Under ZIPF, losses are partial and depend on the exact sequence: 8K × 8 ZIPF gave R = 0.72, 1.00 and 0.875. B predicted each of these values exactly.

## 3. Is residency a reliable independent signal? (Q-signal)

| Criterion | Value | Required | Result |
|---|---|---|---|
| (i) The R band agrees across reps of a cell | 12/14 cells = 0.857 | ≥ 0.90 | **fails** |
| (ii) Excluding thermally flagged blocks (S1) changes no band | no changes; 0 of 82 blocks were flagged | none | passes |
| (iii) Runs in the "between" band | 1/34 = 2.9% | ≤ 10% | passes |

**Verdict: not reliable, by the pre-registered rule.** We do not change the rule.

**What caused the failure.** Both disagreeing cells are ZIPF cells:
- **8K × 6 ZIPF:** reps gave 1.00, 1.00 and 0.947. The 0.947 falls just below the 0.95 "resident" line.
- **8K × 8 ZIPF:** reps gave 0.72, 1.00 and 0.875.

By design, each ZIPF rep uses a different seeded access sequence, and B predicted every one of those per-rep values exactly. So the spread between reps is real variation between workloads, not measurement noise.

**What this means for using R as a signal:**
- Per run, R is fully determined by the access sequence, given the cache model.
- Per cell, R is not binary under skewed access near capacity: the same (L, N, pattern) can land in different bands.
- A cell label such as "8K × 8 ZIPF" is therefore not enough to characterize contention. The signal has to be computed from the actual sequence, or from R observed per run.

This is an interpretation, not a re-scoring. We had not anticipated, when pre-registering criterion (i), that ZIPF reps differ by design. We record this as a design limitation of that criterion.

**Is R independent of latency?** R comes from the runtime's own `cached_tokens` report for each request, not from timing.
- When R = 1, revisit TTFT stayed within 0.275–0.290 s (4K) and 0.315–0.332 s (8K).
- When R = 0, it was 2.10 s (4K) and 4.21–4.24 s (8K).

R and TTFT never contradicted each other at the run level.

## 4. Eviction evidence, kept separate from residency

The runtime's disk-usage line (`used_mib`, `lifetime_evicted_mib`, records) is logged only about every 2 minutes. These are store-level counters; they do not say which prefix was evicted. Observations:
- **Evictions happened in cells that stayed fully resident:**
  - 4K × 8 RR: about 254–274 MiB evicted per run, R = 1.00;
  - 4K × 8 ZIPF: 60–80 MiB, R = 1.00;
  - 8K × 6 ZIPF: 718–738 MiB, R = 0.947–1.00.

  The counters do not say which records went. The evictions are consistent with dropping records that were never revisited, such as suffixes and the sentinel, but this is not directly observed.
- **Eviction counters are therefore not a residency proxy.** A positive eviction delta does not mean revisits missed.
- The maximum reported store usage was 1,790.7 MiB (301 records), against `cap_mib = 1792.0`.

**What we do not claim.** We do not claim that the runtime-reported disk-cache size is necessarily the effective prefix-cache capacity. What we observed:
- A record-LRU model whose budget equals that reported cap predicted all 643 scored revisits correctly on these workloads: one request in flight, parallel 1, 4K and 8K prefixes, 256-token chunks, gemma 32K context.
- That is consistent with the reported cap being the effective capacity here. It is not proof for other configurations: parallel > 1, other lengths, mixed lengths, other models, or a different `max_kv_size`.
- KV physical allocation is not observed.

## 5. Reuse distance

Reuse distance is the MiB of new prefix data written since the previous visit to the same prefix (`reuse_distance_bins_new_MiB`):

| Reuse distance (MiB) | n | Observed share fully cached | A predicted | B predicted |
|---|---|---|---|---|
| 0–800 | 375 | 1.00 | 0.83 | 1.00 |
| 800–1,400 | 43 | 1.00 | 0.65 | 1.00 |
| 1,400–1,700 | 5 | 0.80 | 0.00 | 0.80 |
| 1,700–1,800 | 51 | 0.00 | 0.00 | 0.00 |
| 1,800–2,400 | 116 | 0.00 | 0.00 | 0.00 |
| ≥ 2,400 | 53 | 0.00 | 0.00 | 0.00 |

The effective boundary lies between about 1,400 and 1,800 MiB of intervening new data. The 1,400–1,700 bin is thin (n = 5), so the data cannot place the boundary more finely than that.

## 6. TTFT, memory, GPU and thermal

| Measure | Value | Status |
|---|---|---|
| Isolated (ISO) cached revisit TTFT across the five sessions | 4K 0.275–0.278 s; 8K 0.315–0.318 s | measured. Range ≤ 1.2%, so no session-level drift was seen here |
| LM Studio process footprint, max | 9,971 MB | measured |
| GPU in-use memory, max | 8,880 MB | measured. Reported separately and not summed with the footprint, because they overlap |
| GPU utilization | per-run means 22–64% (44 runs) | measured as the system reports it; not a cache measure |
| Memory pressure | ≤ 1 throughout | measured |
| Swap growth per session | val_s1 81 MB; val_s2 0; val_s3 34 MB; val_s4 57 MB; val_s5 5 MB | measured. No guard tripped; recorded as observed |
| OS thermal state | 0 in every session | measured |
| Sentinel flags | 0 of 82 blocks | measured |
| Load time | 36.1 min active across five sessions | measured. Each session ≤ 45 min, duty cycle respected |
| Hardware temperature, clocks, power | not measured | unavailable without root |
| Prefix-cache hit rate as a runtime counter | not available | R is computed from per-request `cached_tokens`, which the runtime does expose |

## 7. Limitations

1. **Narrow scope.** One model (gemma, 32K context), parallel 1, one request in flight, 4K/8K prefixes with a 128-token suffix, a 10K cap. The result does not cover:
   - 2K or 16K;
   - mixed lengths;
   - concurrency;
   - other runtimes or devices; Mac mini cross-device runs remain deferred.
2. **Criterion (i) was underspecified for ZIPF.** Q-signal fails on variation that B fully explains (§3). A future protocol should compare reps on identical sequences, or score R per run against a prediction. That would be a new pre-registration.
3. **The boundary is located only coarsely** (1,400–1,800 MiB of reuse distance; n = 5 in the critical bin).
4. **Store-level eviction counters are coarse:** about 2-minute resolution, and not per record.
5. **Neither the P2-G estimator nor P4-B is re-scored.** Model A remains the frozen P2-G estimator. P4-B's H1, H2, thresholds and decisions D10/D11 stand as recorded. B's validation is new evidence. Adopting B in any later protocol requires that protocol's own pre-registration.
6. **Small swap growth** (≤ 81 MB) occurred in 4 of 5 sessions. It is recorded, not explained.
