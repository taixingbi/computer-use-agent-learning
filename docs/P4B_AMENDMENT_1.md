# P4-B protocol: Amendment 1 (conditional approval, 2026-12-21)

**What this amends.** `docs/P4B_PROTOCOL.md` and `docs/P4B_MEASUREMENT_PLAN.md`, both at commit `d405e90`. Those files stay as proposed.

**Precedence.** Where this amendment and the originals differ, this amendment governs.

**Timing.** Written before any P4-B request was sent. §3 is fixed before the sentinel development run.

**Approved scope (unchanged from the proposal):**
- the 816-request primary design (ISO + RR + ZIPF × N {2, 4, 8} × L {2K, 4K, 8K}, 2 reps, 3 experiment sessions of ≤ 45 minutes);
- exploratory: N = 6 and 16, SEQ and BURST;
- one request in flight; the 10K cap;
- counterbalanced order (rep 2 = reverse of rep 1);
- the 50 s on / 60 s off schedule;
- the pre-registered thresholds and gates;
- the request mix (1-token non-streamed, every 4th streamed at 64 tokens);
- no controller, no RL.

**The primary run does not start until every smoke gate in §4 passes and the sentinel check in §3 is reviewed.**

## 1. Correction 1: observation is independent of the estimator

| Quantity | Source | Never from |
|---|---|---|
| **Observed cached tokens** | LM Studio server log, `Prompt cache restore: cached_tokens=…`, aligned per request | The P2-G estimator |
| **Expected reusable prefix E** | The rendered token IDs of the request and of the same session's previous request: longest common prefix, capped at prompt tokens − 1, floored to 256-token chunks. A property of the prompts, not of any cache model. | The P2-G estimator |
| **Observed residency R** | Σ observed cached tokens / Σ E over revisits | The P2-G estimator |
| **Observed TTFT ratio T and observed class** | Client timings and the R above, with the §5 rules of the protocol | The P2-G estimator |
| **Predicted cached tokens, predicted R, predicted class** | The frozen P2-G record-LRU estimator, replayed on the actual request sequence (parameters exactly as in `results/p2g/frozen_model.json`) | — |

**H1 and H2 are evaluated separately, on separate data paths:**
- **H2 (estimator validity):** per-request agreement between observed and predicted cached tokens. It says nothing about contention.
- **H1 (capacity):** the observed class (from observed data only) against the predicted class (from the estimator only). It is scored whether or not H2 passes. A failing H2 is reported next to H1, but it does not change H1's computation.

**Classification of misses.** The measurement plan's labels ("capacity eviction (inferred)", "unexplained shortfall") are **attributions**, computed after R. They never feed back into R, T or the observed class.

**The estimator is frozen:**
- kv 4 MiB, rot 10 MiB, budget 1,600 MiB, window 2 chunks;
- no parameter may change after any P4-B outcome has been seen, including smoke and sentinel-development data;
- the analysis code reads these values from the frozen file and refuses to run if they differ.

## 2. Development data used before the primary run

| Run | Purpose | Data use |
|---|---|---|
| **Smoke** (`results/p4b/smoke/`) | The eight implementation gates (§4) | Development only; never pooled with primary data |
| **Sentinel development** (`results/p4b/sentinel_dev/`) | Correction 2 (§3) | Development only; never pooled with primary data |

**Separation from the primary run:**
- both use dev-only session identities (prefix `dev-`);
- neither uses the primary plan's seeds;
- the primary plan and its seeds are fixed in code before either runs (`experiments/p4b/run.py`, `plan_primary`, seed 11).

## 3. Correction 2: sentinel on/off development check (fixed before the run)

**Question.** Does the per-block sentinel (a 2,048-token cold prompt, about 112 MiB of cache records) change observed residency or the contention class near the predicted cache boundary?

### Design

One fresh experiment session (model load, cool-start gate, 3 baseline sentinels, idle baseline). Every cell starts a new block, after the 60 s idle gap, so the sentinel condition is constant within a cell.

| Cell | Why | Conditions |
|---|---|---|
| 8K × RR × N = 4 | Last resident level at 8K (predicted R = 1.00) | Sentinel ON, sentinel OFF |
| 8K × RR × N = 6 | First collapsed level at 8K (predicted R = 0.00) | ON, OFF |
| 4K × RR × N = 8 | Borderline (predicted R 0.85–0.94) | ON, OFF |
| ISO 4K, ISO 8K | T denominators | ON, OFF |

- **Pairing and order:** ON and OFF of each cell run back to back, alternating which goes first across cells: 8K×4 ON→OFF; 8K×6 OFF→ON; 4K×8 ON→OFF; ISO 8K OFF→ON; ISO 4K ON→OFF. Each run uses fresh session identities.
- **Unchanged from the protocol:** the warm-up (≤ 200 tokens) at each block start under both conditions, the request mix, the schedule and the stopping rules.
- **One repetition per cell-condition.**

### Analysis and materiality rule

Observed data only, as in §1.

| Quantity | Rule |
|---|---|
| Observed R (ON) vs R (OFF), per boundary cell | Reported with cluster-bootstrap CIs over logical sessions |
| Observed class (ON) vs class (OFF), per boundary cell | Protocol §5 rules; T against the ISO cell of the same L **and the same sentinel condition** |
| **Material change** | **Any boundary cell whose observed class differs between ON and OFF, or with \|R(ON) − R(OFF)\| ≥ 0.10.** |

- **If material:** stop. The sentinel protocol is redesigned and reviewed before the primary run. Candidate redesigns, not chosen in advance:
  - a shorter sentinel (1K, 56 MiB);
  - the sentinel at the end of each block;
  - the sentinel in every k-th block only.
- **If not material:** the primary run keeps the sentinel as proposed.

**Limitations, stated in advance:**
- One repetition, so run-to-run variation near the borderline cell can flip a class without any sentinel effect. The rule treats any flip as material (conservative).
- The estimator's predicted R for the actual ON and OFF sequences is reported next to the observed values (prediction only), to show how much of any difference the cache model expects.

## 4. Smoke gates

Each gate is reported as PASS or FAIL. **Any FAIL stops the work for review.**

| # | Gate | Test | PASS criterion |
|---|---|---|---|
| S1 | Warm-up writes nothing to the cache | (a) The same warm-up prompt sent twice. (b) A cached 2K probe X, then 3 warm-ups, then X again. | (a) Both have server cached tokens = 0. (b) X's repeat after the warm-ups restores the same cached tokens as its repeat before them, i.e. the warm-ups displaced nothing. |
| S2 | Model load establishes an empty cache | X cached (repeat shows cached > 0), then a model reload with the same settings, then X again | X after the reload has cached = 0. The first disk-usage line after the reload shows `lifetime_evicted_mib` = 0. |
| S3 | Sentinel is cold, with the expected footprint | A fresh sentinel; then the identical sentinel once more (smoke only) | First: cached = 0. Repeat: cached = 2,048 (8 chunks). The footprint is 8 chunks × (4 + 10) MiB = 112 MiB, **inferred** from the frozen record sizes. The disk-usage line deltas are reported where a clean pair of lines exists (not required). |
| S4 | Request/server-log matching | All smoke requests | ≥ 99% aligned; prompt-token match on every aligned request; no request in the log without a client row |
| S5 | Residency computed from observed tokens | (a) Unit test: rows whose estimator prediction differs from observed cached tokens. (b) Smoke mini-cells: R recomputed independently from raw server-log values. | (a) R follows the observed tokens only. (b) Identical R, to 1e-9. |
| S6 | Counterbalanced order implemented | (a) Unit tests of `plan_primary`. (b) The smoke mini-plan's executed order (from `phases.jsonl`) against its planned order. | (a) Rep 2 is the exact reverse of rep 1; 3 experiment sessions, each estimated at ≤ 38 min of measurement; no cell straddles a session boundary; all 42 cell-runs present once. (b) Identical. |
| S7 | Thermal and memory safety checks work | (a) Unit tests: the guards stop on thermal 3, thermal 2 twice, swap growth > 512 MB, 3 errors, a failure rate > 2% after 50 requests, and the elapsed cap. (b) Live: an 11,000-token prompt is refused by the dispatch guard without reaching the server. (c) Live: a guard check before every request; the sentinel flag is computed per block. | All three hold; pressure ≤ 1 and no swap growth during the smoke |
| S8 | Runtime settings restored | `lms ps --json` after the chain's restore step | Exactly one model loaded: qwen/qwen3-vl-8b, context 8192, parallel 4 |

**Also recorded in the smoke run:**
- at the start: the runtime settings (Gemma 32K, parallel 1; Nomic) and `lms version`;
- the in-flight count at every dispatch (must be 1);
- an 8K mini-cell, to observe memory at the largest context.

## 5. Smoke outcome (added after the smoke run, 2026-12-21)

The smoke test did **not** pass: S1 and S3 fail under the criteria above (`reports/P4B_smoke.md`).
- **Cause:** a token-level prefix reuse after short prompts, which this amendment did not anticipate.
- **Disclosed gate-code correction:** S7 initially failed because of a gate-code input error (refused rows read from the wrong file). It was re-evaluated on the same data and passes. No criterion was changed.
- **Not run:** the sentinel development check (§3) and the primary run.
- **Proposed changes** P1–P5 are listed in the smoke report and await review. They are not part of this amendment until approved.

## 6. Sentinel on/off outcome (added after the development check, 2026-12-21)

**Material change; the pre-registered rule says to stop.** Full results are in `reports/P4B_sentinel_dev.md`.

| Cell | Class ON | Class OFF |
|---|---|---|
| **4K × 8 RR** | **partial** (T 1.244 [1.203, 1.285]) | **not contended** (T 1.009 [0.990, 1.027]) |
| 8K × 4 RR | not contended | not contended |
| 8K × 6 RR | contended | contended |

- **4K × 8:** R = 1.00 in both conditions, so the change is a restore-latency effect, not a residency effect.
- **ΔR** is 0.000 or less in all three boundary cells.

**Decision:** the sentinel is to be redesigned and reviewed before the primary run. No redesign has been chosen; the options are listed in the report (§6). The protocol, thresholds and estimator are unchanged.
