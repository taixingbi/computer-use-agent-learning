# P4-B protocol: Amendment 3 (end-of-block sentinel; counterbalanced development check)

**Date:** 2026-12-21. Written and committed **before** any data under this design was collected.

**Context.** Review decision on the sentinel check at commit `160924e`:
- That result is accepted as a valid development result. It is not reinterpreted here.
- The end-of-block sentinel is selected for testing.
- The primary run stays not started.

**Unchanged:**
- the original protocol and Amendments 1–2 (frozen estimator, H1/H2 definitions, §5 thresholds, gates G1/G2, stopping rules);
- the primary plan (seed 11).

## 1. End-of-block sentinel (design under test)

| | Amendment 1 (in-block) | **Amendment 3 (end of block)** |
|---|---|---|
| Block order | gap → warm-up → **sentinel** → session requests | gap → warm-up → session requests → **sentinel** → gap |
| When it runs | Before the block's measured requests | After the block's last measured request, before the idle gap. It runs when the 50 s budget is reached and after the last block of a cell run |
| Size | 2,048 tokens, fresh nonce | Unchanged |
| Thermal flag | sentinel s/1K > 1.05 × cool baseline | Unchanged rule; the flag now describes the block's **end** state (after ≈ 50 s of load) |
| Cool baseline | 3 × (warm-up + sentinel), 20 s apart | Unchanged |

- **Excluded from all outcomes.** Sentinel rows (`kind = sentinel`), warm-ups and baseline requests never enter R, T, A, fairness or the sensitivity model. These use session requests only, as before. The sentinel's ratio is still a covariate (S2), assigned to the block it closes.
- **Time-under-load measurements are kept:** elapsed time, cumulative active time and time since the previous request, per request.
- **Carry-over to check.** An end-of-block sentinel's cache records can persist into the *next* block. §3 tests this directly.

## 2. Counterbalanced development check (dev data only, `dev-cb` IDs)

**Cell:** 4K × RR × N = 8 (the sensitive boundary). ISO 4K serves as the T denominator.

**Cache reset before every run.**
- Procedure: unload Gemma, reload it with identical settings (32,768, parallel 1), wait 10 s, then check that the runtime is exactly the approved configuration.
- Smoke gate S2 showed this empties the prompt cache.
- So every run, ON or OFF, starts from the same empty-cache state. Across-run carry-over is removed by design; within-run carry-over (block 1 → block 2) is what §3 measures.

| Experiment session | Order of runs (each run preceded by reset → 60 s idle gap) |
|---|---|
| **cb1** | ISO ON · ISO OFF · **pair 1: ON → OFF** · **pair 2: OFF → ON** |
| **cb2** | ISO OFF · ISO ON · **pair 3: OFF → ON** · **pair 4: ON → OFF** |

- **Counterbalancing:** each order is run twice (pairs 1 and 4 ON→OFF; pairs 2 and 3 OFF→ON). The design is ABBA within and across sessions.
- **Held constant across all runs:**
  - model configuration;
  - prompt lengths and construction;
  - access pattern (RR, 4 visits per session);
  - request count (32 per 4K×8 run, 8 per ISO run) and the streaming mix;
  - the reset procedure;
  - cool start (≥ 120 s and thermal nominal, then 3 baselines and 120 s idle);
  - 50 s blocks and 60 s gaps;
  - no background workloads (none started by the runner; LM Studio runs only Gemma and Nomic).
- **Each experiment session:** about 27 minutes, with a hard stop at 45 minutes.
- **Same guards as a primary session** (see §4):
  - runtime check;
  - per-run server-log verification and checkpoint;
  - `Runner.checks()` before every request.

## 3. Analysis and materiality (fixed before the data)

Observed data only (Amendment 1 §1). CIs: 95% percentile cluster bootstrap, 5,000 resamples, seed 1. Clusters are logical session × run. ON and OFF arms are resampled independently.

| # | Quantity | Definition |
|---|---|---|
| Q1 | Residency R | Σ server cached / Σ expected reusable over revisits; pooled per condition and per run |
| Q2 | T and class | Pooled: gm(non-streamed revisit TTFT) ÷ gm(ISO 4K, same condition, both sessions), with the §5 rules. Per run: against the ISO run of the same condition in the same experiment session |
| Q3 | Sentinel latency ratio **Λ** | gm(revisit TTFT, ON) ÷ gm(revisit TTFT, OFF), pooled over the 4 pairs. This is the restore-latency comparison: the runtime does not log restore timing (its log has 1 s resolution), so the client revisit TTFT of a 1-token non-streamed request with about 3,840 cached and about 260 uncached tokens serves as the proxy |
| Q4 | Carry-over **Λ_carry** and **ΔR_carry** | Λ and ΔR restricted to revisits in block 2 or later of a run. In ON runs these blocks follow an end-of-block sentinel; in OFF runs they follow nothing. **Λ_b1** (block 1 only, where no sentinel has yet run in either condition, because of the reset) is the built-in control |
| Q5 | First-request effect | Revisit TTFT of the first session request in each block, ON ÷ OFF (descriptive); pooled class under S3 |
| Q6 | Order effect | Λ in the ON→OFF pairs vs the OFF→ON pairs (descriptive); per-pair classes |
| Q7 | Cache store state | Disk-store used MiB, cap and evicted MiB from the server log, per run (descriptive) |

**Material change (decision), if any of these holds:**
1. the pooled class differs between ON and OFF;
2. |R(ON) − R(OFF)| ≥ 0.10, pooled;
3. the per-pair class differs between ON and OFF in **2 or more of the 4 pairs**;
4. **Λ ≥ 1.10 with CI lower bound > 1.05**, a latency shift large enough to move a cell across the T ≤ 1.10 boundary;
5. carry-over: **Λ_carry ≥ 1.10 with CI lower bound > 1.05**, or |ΔR_carry| ≥ 0.10.

**Decision:**
- **Any of these → material:** STOP and report. No further sentinel variants are tried automatically.
- **None → not material:** the end-of-block sentinel is a candidate for the primary run, subject to review. The primary run is **not** started automatically.

**Validity (otherwise the check is reported as inconclusive, not as "not material"):**
- every run is verified against the server log (100% alignment, no errors, token counts match);
- no stopping rule fires;
- the runtime check passes after every reset;
- memory pressure ≤ 1, AC power throughout;
- `Runner.checks()` is invoked before every request (call count = request count, recorded).

**Limitations, stated in advance:**
- Four pairs is a small sample.
- Resetting before each run makes runs independent, but the primary run does not reset between cells. Carry-over from *preceding cells* in the primary sequence is therefore only bounded by Q4 (within-run carry-over), not measured.
- The restore tier (memory or disk) is not observable.

## 4. Safety-guard invocation (applies to this check and any later run)

| Guard | Where it is invoked | Stop reason |
|---|---|---|
| Memory pressure, available memory, swap growth (SafetyGuard, `configs/runtime.yaml`) | `Runner.checks()` via `Guards.check()` before every request | `SAFETY ABORT` |
| Power-source change, battery policy | `Runner.checks()` before every request | `PAUSED` |
| Swap > 512 MB above start (P4-B) | `Guards.check()` | `swap_growth` |
| OS thermal state critical / serious twice | `Guards.check()` | `thermal_*` |
| Model configuration | Session start, after every reset, after every cell run | `unexpected_runtime` |
| Server-log matching | After every cell run | `log_match_failed` |
| Duration | `Guards.check()`, 45 min hard cap | `elapsed_cap` |
| System sleep | After every request | `system_sleep` |

`guard_checks.json` records the number of `Guards.check()` calls, `Runner.checks()` calls and requests. An integration test drives each guard to a stop through the real code path (`tests/integration/test_p4b_safety_guards.py`).

## 5. Outcome (added after the check, 2026-12-21)

**Not material: all five criteria false; the check is valid.**
- 330/330 requests aligned; 12 resets, all with the exact runtime configuration;
- `Runner.checks()` invoked before all 330 requests;
- no stopping rules fired.

| Measure | Value |
|---|---|
| Pooled class, ON / OFF | not contended / not contended |
| ΔR | 0.000 |
| Pair classes | identical in 4 of 4 pairs |
| Λ | 1.012 [0.996, 1.026] |
| Λ_carry | 1.018 [1.002, 1.033] |

Full results are in `reports/P4B_sentinel_cb.md`.

**Adopted for the primary run (as §3 provides):** the end-of-block sentinel. `primary()` sets the sentinel position to "end" and closes each session's last block with its sentinel. Everything else in the primary protocol is unchanged.
