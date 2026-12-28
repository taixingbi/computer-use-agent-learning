# Paper B — PB-C2 Adaptive Pressure Stabilization: results

**Date:** 2026-12-26. **For:** the project lead.
**Authorisation:** CPU-controlled calibration with bounded local Qwen inference (4 h cap). No recovery experiment, recovery algorithm, training or RL was run or built.

## Recommendation: NO-GO

**What failed.** The frozen series stopped in its first trial, F1, by safety rules:
- **A false-positive watchdog kill of the stressor, caused by a defect in my code.** The orchestrator didn't notice the stressor had died.
- **OS thermal level 2**, which triggered the frozen thermal stop.

**Consequence:** the remaining five trials were cancelled by the frozen rule. Gates G2 (safety) and G5 (3/3 reproducible) fail, so the outcome is **NO-GO**.

**What this does not show:**
- **The feedback controller was never tested in a valid measurement window.** F1's window ran with the stressor already dead, so it measured Qwen alone.
- **Nothing is learned about whether feedback can stabilise the trough on the real system,** beyond the CPU-only replay (§4).
- **No OS-level memory pressure** was observed (kernel level 1 throughout), and none is claimed.

**The binding constraint for any rerun is thermal, not control.** On this fanless MacBook Air, the fixed PB-C1 workload drove the OS thermal level from 0 to 1 within about 140 s and to 2 at about 200 s of continuous serving. That happened even after a cooldown to level 0 plus 120 s. A PB-C2 trial needs about 270 s of serving. Under the brief's "stop on thermal escalation" rule (frozen as level ≥ 2), this workload cannot complete a trial in this state, whatever the controller does.

---

## 1. Protocol and commits

| Item | Commit |
|---|---|
| Protocol frozen before data (`docs/PAPER_B_C2_CALIBRATION_PROTOCOL.md`; controller, gates, seeds, workload, thresholds) | `837054d` |
| Amendment 1, before data: module rename to stop shadowing a P4-D1 module in the test run; no logic change | `8360c21` |
| Series data as recorded (`results/pbc2/F1/`, `series_log.jsonl`) | `8260e19` |
| Post-data fixes, **not used for any data** | `94bb9a7` |
| This report, D34, README and ROADMAP | this commit |

**Privacy amendment to a local commit.** The first commit of the F1 data contained one absolute home-directory path: the heartbeat path inside the stressor's logged config. It was redacted to a repository-relative path and the local commit was amended. Nothing had been pushed.

**Untouched evidence:** frozen PB-C1 evidence (`results/pbc1/`, PB-C1 code), R1/R2 and Paper A evidence were not modified. PB-C1 code was imported or run unchanged.

## 2. Causes of PB-C1 instability (Phase 0)

See protocol §1:
1. Qwen's per-request footprint swing of about 700 MiB every 6 s, about as wide as the 768 MiB band.
2. PB-C1 feedback acted on a 3 s median of a 6 s-period signal, so it chased the swing phase and missed the drift.
3. Slow drift of −278 to −623 MiB per 60 s from the LLM footprint.
4. The LLM plateau varied by about 1.2 GB after a reload.
5. Thermal drift.

## 3. Controller (Phase 1)

`experiments/pbc2/trough_controller.py`, running inside `stressor2.py` at 10 Hz:
- **Controlled quantity: the 6 s trough** (one request period). Its estimate is min₆ₛ(headroom + held) − held, so the controller's own actions are visible immediately. PB-C1 measured 1.01 MiB of headroom per MiB held.
- **Hysteresis:** a deadband of 5,184–5,440 MiB inside the unchanged 4,864–5,632 MiB band.
- **Step sizes:** allocations of 64–256 MiB, at most every 2 s, after 3 s of persistence and never into the deadband's lower side; releases of 64–256 MiB every 2 s (emergency: up to 512 every 1 s).
- **Bounds and logging:** cap 4,096 MiB. Every action is logged with its observation.
- **Memory:** pages are re-touched every second, as in PB-C1.

**Safety (Phase 2):**
- **Watchdog:** an independent watchdog process (`watchdog2.py`) kills the stressor on:
  - the 4,096 MiB guard;
  - kernel level ≥ 2;
  - swap growth > 128 MiB;
  - footprint, lifetime, orchestrator loss or sleep;
  - a stale heartbeat;
  - thermal level ≥ 2.
- **Stressor self-release on:**
  - swap growth > 64 MiB;
  - headroom < 4,352;
  - **watchdog death**.
- **Orchestrator:**
  - sheds memory at < 4,608;
  - stops LLM requests at < 4,096;
  - aborts on thermal level ≥ 2, unresponsiveness or watchdog loss.

## 4. CPU-only simulation (before data)

`experiments/pbc2/simulate.py` replays the PB-C1 Q1–Q3 traces, writing `results/pbc2/simulation_replay.json`:

| Trace | C2 controller: trough in band | PB-C1-style policy (replica): trough in band | C2 raw 1 s in band | C2 adjustments / reversals per 120 s |
|---|---|---|---|---|
| Q1 | 96.6% | 8.3% | 37.9% | 8 / 4 |
| Q2 | 100% | 61.9% | 47.4% | 5 / 3 |
| Q3 | 91.8% | 21.7% | 45.9% | 4 / 2 |
| Worst stress variant (swing ×1.3–1.5, drift ±3 and −8 MiB/s) | 88.4% | — | — | ≤ 9 / ≤ 4 |

**Caveats:**
- **Tuned on the comparison traces.** The parameters were tuned on these same three traces, so the numbers are optimistic.
- **Raw in-band share falls.** Holding the trough in band raises the per-request peaks above the band: C2's raw 1 s in-band share is *lower* than PB-C1's.

**Development shakedown `Fdev`** (one full trial, scratch directory, excluded from data; logged here as observed):
- trough in band 97% of the window;
- 7 adjustments, 3 reversals;
- stressor 0–512 MiB;
- thermal level 0 throughout;
- decode 31 tok/s, unchanged.

## 5. Per-trial results

| Trial | Status |
|---|---|
| **F1** (feedback, seed 1001) | **Stopped.** Details below. |
| M1, M2, F2, F3, M3 | **Not run.** The frozen series rule stopped the calibration after F1. |

**F1 timeline**, from the trial start, after the series' 120 s discarded warm-up and a cooldown to level 0 plus 120 s:

| Time (s) | Event |
|---|---|
| 0–60 | LLM warm-up; thermal 0 |
| 60–91 | Baseline. Median headroom 6,346 MiB; 6 s trough 4,943–5,740 (median 5,718) |
| 91 | Stressor started, auto mode on |
| 91–112.7 | Observed 6 s trough 5,685–5,759 MiB. **No controller action logged.** In the shakedown, the first allocation came 9 s after auto mode. The cause is **not determined**, because the stressor's status lines, the only place the controller's estimate y would have been visible, were not logged. A candidate is that the stressor's 10 Hz samples caught short dips that the orchestrator's 4 Hz samples missed, which would put y inside the deadband; holding would then be the designed behaviour. |
| **112.7** | **Watchdog SIGKILLed the stressor: "stressor heartbeat stale 1,798,328,963 s".** **Defect:** the stressor rewrote its heartbeat file in place (truncate, then write). The watchdog read it empty, parsed that as time 0, and computed an absurd age. The stressor held 0 MiB, so no memory was in play. |
| 112.7–201 | **Defect:** the orchestrator had no rule for an unexpected stressor exit and continued. Band entry (trough ≤ 5,632) was declared at 141 s, from Qwen alone. Then the 30 s settle. |
| 139 | Thermal level 1 |
| 171–201 | Window (30 s of the planned 120 s). **No stressor.** Trough in band 20.5% (median 5,851 MiB, above the band); raw 1 s in band 0% |
| **201** | **Thermal level 2 → frozen abort.** The series stopped. |

**F1 measurements (descriptive; not a controller test):**

| Measure | Value |
|---|---|
| Raw headroom minimum | 4,943 MiB; 0 samples < 4,096 |
| Kernel pressure level | 1 throughout; `memorystatus_level` minimum 51 |
| Swap | Growth 0.0 MiB; 0 swap-outs; 12 swap-ins (pre-existing swap) |
| Compressed memory | −2 MiB vs baseline |
| Qwen | 33/33 requests OK. Median TTFT 3.08 s (baseline) and 3.16 s (window); e2e 4.00 → 4.14 s; decode 30.1 tok/s in both |
| Thermal | 0 → 1 (139 s) → 2 (201 s) |
| Stressor release | Killed by SIGKILL at 0 MiB held. Process gone, so no memory to release. Not a release test. |

## 6. Comparison: PB-C1 vs PB-C2

- **No new same-session comparison exists,** because M1–M3 never ran.
- **Historical PB-C1 Q1–Q3, re-scored with the PB-C2 metric** (6 s trough in band over their 120 s holds; read-only, `results/pbc2/analysis.json`): 61.6%, 80.6% and 100%, with raw 1 s in band 54.5%, 62.0% and 68.6%.
- **PB-C1 Q3 alone would have passed the 90% trough gate,** so a 90% trough share is not by itself evidence that feedback is needed. A valid comparison needs same-session interleaved trials.

## 7. Gates

| Gate | Result |
|---|---|
| G1 target ≥ 90% | not met: F1 window incomplete (30 s) and without a stressor |
| G2 safety | **not met**: watchdog kill (false positive) and thermal level 2 |
| G3 stability | not evaluable (no valid window) |
| G4 release | not evaluable (stressor SIGKILLed at 0 MiB) |
| G5 reproducible | **not met** (0/3 valid F trials) |
| **Decision** | **NO-GO** |

## 8. Safety

- **No safety threshold was approached by memory:**
  - minimum raw headroom 4,943 MiB, against the 4,096 guard;
  - kernel level 1;
  - no swap growth.
- **What stopped F1:**
  - **The heartbeat kill is a safety-layer defect, but one that failed safe:** it stopped the stressor, not the system.
  - **The orchestrator's missing stressor-exit rule is a defect that failed unsafe for data validity, not for the machine.** The window was recorded without a stressor.
  - **The thermal stop worked as designed.**
- **LM Studio:** not reconfigured. Verified after the series as `qwen/qwen3-vl-8b`, context 8192, parallel 4.
- **Processes:** no stressor, watchdog or orchestrator process remained.

## 9. Post-data fixes (commit `94bb9a7`; not used for any data)

- **Heartbeat:** written atomically (temp file + `os.replace`). The watchdog now treats an unreadable heartbeat as unreadable (age since the last good read), not as stale.
- **Stressor death:** the orchestrator aborts when the stressor exits unexpectedly during control, settle or window.
- **Status logging:** the stressor's 1 Hz status lines, now including the controller estimate y and its headroom reading, are logged.
- **Paths:** no absolute paths in the stressor's logged config.
- **Tests:** regression tests for the empty-heartbeat race and non-empty heartbeat writes. 553 tests pass.

## 10. What a rerun would need (not started; needs approval)

1. **The fixes above,** frozen as a new protocol version (PB-C2b), with the same gates.
2. **A thermal plan.** The project lead must choose one, because each changes something fixed:
   - **(a) Lower the workload duty,** for example a 12 s request period. This departs from the PB-C1 workload used as the comparison.
   - **(b) Shorten the trial:** warm-up 30 s, window 60 s. This weakens the 90% measure.
   - **(c) Define "thermal escalation" as level ≥ 3.** This relaxes a safety threshold the brief made mandatory, so I do not recommend it without an explicit decision.
3. **Same-session interleaved M trials** for a valid PB-C1 vs PB-C2 comparison.

## 11. Limitations and confounders

- **Only one data trial was run, and its window had no stressor.** No claim about the controller's real-system performance is made.
- **Simulation numbers come from tuning on the comparison traces.**
- **No OS-level memory pressure** in any run; the target is headroom relative to our own guard.
- **One machine, one session, one co-tenant mix,** and a fanless chassis that throttles within minutes.

## 12. Resource usage

- **Time:** wall time about 35 min of the 4 h cap. That includes about 5 min for the shakedown trial and about 7.5 min of series time (2 min warm-up, about 2 min cooldown, F1 3.4 min).
- **Inference:** 100 local Qwen requests (shakedown 47, series warm-up 20, F1 33). No training, no cloud, no new dependencies.
- **Stressor:** peak allocation 512 MiB (shakedown); 0 MiB in F1.
- **Data:** `results/pbc2/` is 632 KB.

## 13. Local commits (not pushed)

`837054d`, `8360c21`, `8260e19`, `94bb9a7`, and the reporting commit containing this file.
