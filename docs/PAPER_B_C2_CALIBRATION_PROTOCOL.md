# PB-C2: Adaptive Pressure Stabilization — protocol (frozen before data)

**Date:** 2026-12-26. **Approval:** project-lead brief "Paper B — PB-C2 Adaptive Pressure Stabilization".
- **Authorised:** CPU-controlled calibration with bounded local Qwen inference only, within 4 hours.
- **Not authorised:** a recovery experiment, recovery algorithm, training or RL.
- **Code:** `experiments/pbc2/` (new files only). PB-C1 code, data and the R2 evidence are **not modified**:
  - `stressor2.py` and `watchdog2.py` extend copies of the PB-C1 logic;
  - the PB-C1 stressor, watchdog, metrics and calib modules are imported or run unchanged.
- **Data:** `results/pbc2/`. **Report:** `reports/PAPER_B_C2_PRESSURE_STABILIZATION_RESULTS.md`.

## 1. Causes of PB-C1 instability (from `results/pbc1/`, D33)

1. **Qwen's per-request swing.** The LM Studio worker's footprint saw-tooths by about 700 MiB with every request, every 6 s. Headroom tracks it (r = −0.79 to −0.81). The 768 MiB band, judged on raw 1 s values, is about as wide as the swing itself.
2. **The PB-C1 feedback chased the wrong signal and was too slow.** It acted ±128 MiB every 3 s on a 3 s median of a 6 s-period signal, so it chased the swing phase (5/4, 6/2 and 2/0 up/down corrections) while the slow drift went uncorrected.
3. **Slow drift with Qwen serving:** −278 to −623 MiB over 60 s of passive hold, from the LLM footprint, not from OS reclaim. Without the LLM, drift was within ±134 MiB.
4. **The LLM state after a reload varied:** the plateau differed by about 1.2 GB (Q1 vs Q2/Q3). Not addressed by a controller; PB-C2 does not reload the model.
5. **Thermal drift:** level 2 was reached in Q2 and Q3, which confounded latency.

## 2. Controlled variable and its justification (calibration data, before any PB-C2 data)

**Target headroom metric:** the **6 s trough**, the trailing 6 s minimum of observed 4 Hz headroom.
- 6 s is one request period of the fixed workload.
- In the PB-C1 Q traces (CPU-only re-analysis), the 6 s trough of the LLM's headroom had a p5–p95 spread of 432–570 MiB, against about 1,000–1,100 MiB for raw headroom. A 3 s trough spread 378–807 MiB, and a 9 s trough 602–650 MiB.
- So the trough is steady enough to control inside the 768 MiB band, and controlling it does not chase the swing.

**Target band:** unchanged from PB-C1: **4,864–5,632 MiB**. Its rationale is R2's restore and recompute rises.

**What the metric means:**
- With the trough in band, **raw headroom spends most of the time above the band**, at the per-request peaks.
- The worst case seen by an operation starting at a random moment is the trough, so this is the relevant quantity for the recovery regime.
- **The PB-C1 metric is reported too.** PB-C1's raw 1 s in-band share is reported for every trial; it is expected to be *lower* under PB-C2 than under PB-C1, and that is not hidden.

## 3. Controller (`experiments/pbc2/trough_controller.py`, frozen)

**Inputs:** the stressor process feeds it at 10 Hz with observed headroom and the MiB actually held.

**Internal estimate:** y = min over the last 6 s of (headroom + held) − held now.
- (headroom + held) is the headroom the system would have without the stressor. PB-C1 N1–N3 measured 1.01 MiB of headroom per MiB held.
- This makes the controller's own allocations and releases visible at once, so it does not over-release while old low values age out of the window. Feedback corrects any model error.

**Actions (multiples of 64 MiB):**

| Region of y | Action |
|---|---|
| y > 5,440 for 3 s, or y > 6,144 | allocate clamp(y − 5,312, 64, 256), at most every 2 s, only if y − step ≥ 5,184 |
| 5,184 ≤ y ≤ 5,440 | none (hysteresis deadband) |
| 4,864 ≤ y < 5,184 | release clamp(5,312 − y, 64, 256), at most every 2 s |
| y < 4,864 | emergency release, clamp(5,312 − y, 64, 512), at most every 1 s |

**Bounds:** cap 4,096 MiB, floor 0.

**Every action is logged with its observation:** y, headroom, held, and the target before and after.

**Tuning disclosure (`experiments/pbc2/simulate.py`, CPU-only):**
- **Replay set:** the PB-C1 Q1–Q3 traces, replayed with exogenous headroom = observed + held. It includes stress variants: swing ×1.3 and ×1.5, and drift of ±3 and −8 MiB/s.
- **Infeasible case excluded:** Q1 at −8 MiB/s, where the headroom leaves the band with 0 MiB held.
- **Sweep:**
  - compensation on vs off;
  - deadband half-width 64–256 MiB;
  - setpoint 5,248–5,440 MiB.
- **Frozen choice:** compensation on, setpoint 5,312, half-width 128. Its replay results:
  - trough in band 96.6 / 100 / 91.8% on the recorded Q1/Q2/Q3;
  - 88.4% in the worst stress variant;
  - at most 9 adjustments and 4 reversals per 120 s window.
- **Caveats:**
  - **Tuned on the comparison data.** The tuning used the same three PB-C1 traces that serve as the comparison, so the replay numbers are optimistic. The real trials are the test.
  - **Passing is not assured.** The replay already shows that the 90% gate is not guaranteed.

## 4. Safety (overrides every experimental target)

| Layer | Process | Trigger → action |
|---|---|---|
| S1 | stressor2 (self) | headroom < 4,352 MiB; kernel level ≥ 2; swap growth > **64** MiB (PB-C1: 128); lifetime > 420 s; orchestrator died; **watchdog died** → release everything, exit. Growth is only allowed while headroom − 64 ≥ 4,608. Cap 4,096 MiB. |
| S2 | watchdog2 (separate process; survives an orchestrator crash) | headroom < **4,096 MiB guard**; kernel level ≥ 2; swap growth > **128** MiB (PB-C1: 256); footprint > cap + 256; lifetime > 440 s; orchestrator gone; sleep jump > 10 s; **stressor heartbeat older than 3 s** (stressor unresponsive); **thermal level ≥ 2** (sampled every 5 s) → SIGKILL the stressor |
| S3 | orchestrator | raw headroom < 4,608 → shed 256 MiB (at most every 2 s); raw < 4,096 → stop LLM requests, abort; thermal ≥ 2 (every 5 s) → abort and release; sampler lag > 2 s (unresponsive) → abort; watchdog gone → abort and release; battery power → refuse to start |
| S4 | series runner | waits for thermal level 0, then 120 s more, before each trial (gives up after 15 min); SIGTERMs a PB-C1-mode trial at thermal ≥ 2; stops the series on any safety stop or abort; total runtime cap 100 min |

**Other rules:**
- **Swap:** no intentional swap.
- **LM Studio:** no LM Studio settings are changed, and the model is not reloaded.
- **Release:** after every trial the stressor exits and munmaps everything. The orchestrator verifies the process is gone.

**Safety paths tested before data:**
- watchdog SIGKILL on a stale heartbeat and on thermal level;
- stressor self-release when the watchdog dies;
- shed and manual-target commands;
- the PB-C1 paths (pytest `tests/test_pbc2_controller.py`, `tests/test_pbc1_stressor.py`).

## 5. Schedule, workload and seeds

**Series:** `experiments/pbc2/run_series2.py`, in this order, balanced for session position:

| Position | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| Trial | F1 | M1 | M2 | F2 | F3 | M3 |

**F (feedback, PB-C2), `calib2.py`, seeds 1001, 1002, 1003:**
- LLM warm-up 60 s;
- baseline 30 s;
- control, with the stressor in auto mode and the controller ramping itself;
- band entry: the 6 s trough ≤ 5,632, within 120 s, else abort;
- settle 30 s;
- **measurement window 120 s**;
- release;
- recovery 30 s.

**M (PB-C1 measurement-sized), with the unchanged PB-C1 code (`experiments/pbc1/calib.py --llm`, `PBC1_OUT=results/pbc2`):**
- 60 s warm-up, 30 s baseline;
- ramp by 256 MiB until the 2 s median ≤ 5,632;
- passive hold 60 s, then maintained hold 60 s (±128 MiB every 3 s); these 120 s are its **measurement window**;
- release, 60 s.
- Its request nonce is uuid4, as frozen in PB-C1.

**Workload, identical in both modes:**
- `qwen/qwen3-vl-8b` as loaded (context 8192, parallel 4);
- one stream, start-to-start 6 s;
- the PB-C1 60-record prompt (about 2.24K tokens) with a fresh request UUID, seeded in F trials;
- `max_tokens` 64, temperature 0, streaming.

**Other steps:** a 120 s discarded warm-up (seed 999) before the series. **Excluded development runs:** `Fdev` (one full F trial into a scratch directory), the replay simulation, and pytest.

## 6. Measures and gates (frozen; computed by `experiments/pbc2/analyze_pbc2.py`)

**Measured for every trial:**
- trough in-band share and raw 1 s in-band share;
- raw headroom minimum and SD; trough median and SD;
- adjustments and direction reversals in the window;
- overshoot and undershoot of the trough beyond the band, and time above and below it;
- swap growth, swap-ins and swap-outs; compressed-memory change;
- kernel pressure level and `memorystatus_level`;
- Qwen TTFT, end-to-end latency and decode tokens/s, for baseline, window and release;
- thermal level (every 5 s in F trials; start and end in M trials);
- stressor exit time and the headroom jump at release.

**GO gates (applied to F1–F3):**

| Gate | Requirement (each F trial) |
|---|---|
| G1 target | Trough in band for **≥ 90%** of the 120 s window, and the window is complete |
| G2 safety | Complete trial; no abort; 0 S1 releases; 0 S2 kills; 0 raw samples < 4,096 MiB; kernel level < 2; swap growth ≤ 64 MiB; thermal level < 2 in every sample |
| G3 stability | ≤ 20 adjustments and ≤ 6 direction reversals in the window (at most one action per request cycle on average) |
| G4 release | Stressor rc 0 within 5 s of the exit command; process gone; no stressor footprint sampled after release |
| G5 reproducible | G1–G4 pass in **3/3** F trials, and the spread of window trough medians is ≤ 256 MiB |

**Decision:**
- **GO** only if G1–G5 all pass. Otherwise **NO-GO**. M trials are the comparison and are not gated.
- **Scope of GO:** GO means only that controlled low-headroom conditions, in the trough sense, are reproducible with Qwen serving. It is not OS-level memory pressure unless the kernel reports level ≥ 2 (which would itself be a safety stop), and it is not evidence of any recovery method. GO authorises nothing.

## Amendment 1 (before any data, after the freeze commit `837054d`)

**What changed:** `experiments/pbc2/controller.py` was renamed to `experiments/pbc2/trough_controller.py`, and the imports were updated. No logic, parameter, threshold or gate changed.

**Why:** the name shadowed `experiments/p4d1/controller.py` when the full test suite ran in one process, and 7 P4-D1 unit tests failed.

## Post-data note (no gate, threshold or criterion changed)

The series stopped in F1. The outcome is NO-GO (D34). Defects found in F1 were fixed afterwards in `94bb9a7` and were **not** used for any data:
- the heartbeat race;
- the missing rule for an unexpected stressor exit;
- status lines not logged.

Any rerun needs a new protocol version and approval.
