# P4-B sentinel on/off development check (Amendment 1 §3)

**Date:** 2026-12-21, 20:08–20:40. **Data:** development only (`dev-sent` session IDs). **Output:** `results/p4b/sentinel_dev/`, `reports/figures/p4b/sentinel_dev.png`.

**Result: MATERIAL CHANGE → STOP.** By the materiality rule fixed in Amendment 1 §3, the sentinel must be redesigned and reviewed before the primary run. The primary run has **not** been started. No protocol change, threshold change or estimator change has been made.

## 1. Validity of the run

| Check | Value | Status |
|---|---|---|
| Requests aligned with the server log | 206 / 206 | PASS |
| Errors, retries, dispatch-guard skips | 0, 0, 0 | PASS |
| Stopping rules fired | none; RUN_OK reached | PASS |
| Memory pressure (max) / swap growth | 1 / 0 MB | PASS |
| OS thermal state (max) | 0 (nominal) | — |
| Power / display asleep samples | AC only / 0 | PASS |
| Planned order executed | 8K×4 ON→OFF, 8K×6 OFF→ON, 4K×8 ON→OFF, ISO 8K OFF→ON, ISO 4K ON→OFF | PASS |
| LM Studio restored | qwen/qwen3-vl-8b, 8192, parallel 4 | PASS |

**Cool baseline** (warm-up then sentinel, three times): 0.518, 0.532, 0.567 s per 1K tokens; median 0.532. Block sentinel ratios: 0.974–1.016. **No block flagged** (> 1.05).

**Disclosed guard gap.** The P4-B guard class in this run, and in both smoke runs, did not call the runner's existing `Runner.checks()`, which covers critical pressure, available memory, power change and battery policy. Still active:
- the preflight (pressure, power, battery policy);
- the swap-growth stop;
- the thermal stops;
- the per-request dispatch memory guard.

The samples confirm that none of the omitted checks would have fired: pressure stayed ≤ 1 and power stayed on AC. Guards for any later run now call `Runner.checks()` before every request (§5).

## 2. Pre-registered comparison (boundary cells)

R comes from server-reported cached tokens. T is against the ISO cell of the same L and the same sentinel condition. CIs come from a 95% cluster bootstrap over logical sessions (5,000 resamples, seed 1).

| Cell | Sentinel | R observed [CI] | T observed [CI] | Observed class | R predicted (P2-G) | Predicted class |
|---|---|---|---|---|---|---|
| 8K × N=4 RR | ON | 1.000 [1.000, 1.000] | 1.061 [1.045, 1.077] | not contended | 1.00 | not contended |
| 8K × N=4 RR | OFF | 1.000 [1.000, 1.000] | 1.032 [1.025, 1.040] | not contended | 1.00 | not contended |
| 8K × N=6 RR | ON | 0.000 [0.000, 0.000] | 13.30 [13.24, 13.34] | contended | 0.00 | contended |
| 8K × N=6 RR | OFF | 0.000 [0.000, 0.0001] | 13.29 [13.18, 13.41] | contended | 0.00 | contended |
| **4K × N=8 RR** | **ON** | 1.000 [1.000, 1.000] | **1.244 [1.203, 1.285]** | **partial** | 0.00 | contended |
| **4K × N=8 RR** | **OFF** | 1.000 [1.000, 1.000] | **1.009 [0.990, 1.027]** | **not contended** | 0.00 | contended |

ISO revisit TTFT (geometric mean):

| ISO | ON | OFF |
|---|---|---|
| 4K | 0.278 s | 0.277 s |
| 8K | 0.317 s | 0.319 s |

The two conditions match closely, so the ISO denominators are not where the difference comes from.

**Materiality rule:** a material change is any boundary cell whose class differs between ON and OFF, or |ΔR| ≥ 0.10.

| Cell | ΔR | Class ON / OFF | Material |
|---|---|---|---|
| 8K × 4 | 0.000 | same | no |
| 8K × 6 | −0.0001 | same | no |
| **4K × 8** | **0.000** | **partial / not contended** | **yes** |

**Decision (pre-registered): redesign the sentinel before the primary run.**

## 3. What the material change is (descriptive)

- **Residency is not what changed.** Every 4K×8 revisit got 3,840 cached tokens under both conditions; R = 1.000 for both.
- **Restore latency changed.** With the sentinel ON, 4K×8 revisits took about 0.35 s each, against 0.28 s with it OFF. The slowdown is spread evenly over both blocks and all positions in the block. It is not a first-after-idle effect.

| 4K×8 non-streamed revisits | ON | OFF |
|---|---|---|
| First in block | 0.275 s (n=1) | 0.278 s (n=1) |
| Positions 2–4 | 0.359 s (n=2) | 0.281 s (n=2) |
| Positions 5+ | 0.350 s (n=15) | 0.280 s (n=15) |
| Mean time since the previous request | 1.13 s | 1.13 s |

- **A milder version at 8K×4.** T was 1.061 with the sentinel and 1.032 without. Both stay inside "not contended", so the effect does not reach materiality there.
- **What could explain it (not tested).** Both conditions report full cached-token reuse. A plausible mechanism is that the sentinel's ~112 MiB of records changes *where* the restored records come from, for example memory versus the disk store. The runtime does not expose which tier served a restore, so this is a hypothesis, not a finding.
- **Order is confounded.** The 4K×8 pair ran ON then OFF, one repetition each. ON directly followed the 8K×6 cells, which evicted heavily. So a carry-over effect of run order cannot be separated from a sentinel effect in this pair. The rule treats any flip as material; this is the conservative outcome the limitation anticipated.

## 4. Estimator observations (development data; the estimator is not changed)

These rows are development data and **not H2 evidence**. They are reported because they bear directly on the primary hypotheses.

| | Value |
|---|---|
| Chunk-level agreement, all session requests | 0.727 (n = 176) |
| at 8K | 1.00 |
| at 4K | **0.40** |
| Exact-token agreement | 0.688 |
| Unexpected hits (observed > predicted) | 55 |
| Unexplained shortfalls (observed < predicted) | 0 |

- **4K×8:** replayed on the actual request sequence, the frozen P2-G estimator predicts total eviction (R = 0.00) in both conditions. The runtime kept everything (R = 1.00).
- **8K:** prediction and observation agree exactly.
- **Consequence for the primary hypotheses.** If the same holds in the primary run, H2 at 4K would fail the 0.95 criterion. H1's predicted class would also be wrong for 4K×8. These are statements about the frozen model's adequacy, which the primary run is meant to test.
- **No estimator parameter has been changed** (Amendment 1 §1). A future decision to refit it would be a new protocol, outside P4-B's confirmatory scope.
- **Cost model.** The P4-A cost model predicts T = 6.3 for the 8K×6 cell. The observed T is 13.3: an 8K full miss costs about 4.2 s against 0.32 s for a hit. Predicted T is used only for the predicted class. At R = 0 both classes are "contended", so this does not change any class.

## 5. Changes made to the runner after the check (not run; guards only)

The user asked for unattended continuation under fixed rules, so the primary runner gained guards that only stop runs or add checks. None of them changes a protocol outcome or threshold:

| Guard | Behaviour |
|---|---|
| `Runner.checks()` before every request | SafetyGuard (pressure, available memory, swap), power-source change, battery policy (closes the §1 gap) |
| Runtime check | The loaded models must equal Gemma 4 E4B (32,768, parallel 1) + Nomic, at session start and after every cell |
| Per-cell server-log verification and checkpoint | After each cell, every request of the cell (its warm-ups and sentinels included) must align to a server-log cache restore, without error and with matching token counts. Otherwise the session stops. Verified cells are appended to `checkpoint.json` |
| No overwrite or rerun | An existing primary session directory is never overwritten. Nothing resumes automatically |
| Sleep detection | Also on non-streamed requests |
| Session cap | Hard stop at 45 min (protocol: no new cell past 45 min, hard stop at 50 min) |
| Primary analysis code | Pre-registered G1, G2, H1, H2, classes, S1/S3 sensitivity, sensitivity model, contention point. Written before any primary data and dry-run on smoke data only |

The primary analysis code is not used by this report.

## 6. Redesign options, for review only (none chosen, none implemented)

1. **Sentinel at the end of each block.** It is measured after the block's session requests and before the idle gap, so its records enter the cache after the measured revisits, not among them. Its records still sit in the store for the next block.
2. **Shorter sentinel (1K, ~56 MiB).** This halves the footprint. It may only weaken the effect, not remove it.
3. **Sentinel in every k-th block, or only in ISO cells.** This keeps a thermal readout and removes the sentinel from most contention cells. The S1 rule would then use interpolated flags.
4. **No in-block sentinel.** Thermal drift would be read from the ISO cells, interleaved by the counterbalanced plan, and from the block warm-up TTFT.

Any option needs its own on/off dev check. It also needs a repeated 4K×8 pair in both orders, to separate a sentinel effect from run order. That check needs approval before it runs.

## 7. Limitations

- One repetition per cell-condition; the order within the 4K×8 pair is confounded with condition.
- The restore tier (memory or disk) is not exposed by the runtime, so the mechanism is a hypothesis only.
- Development data only; nothing here is primary evidence, and no thresholds were changed.
