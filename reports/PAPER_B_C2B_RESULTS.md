# Paper B — PB-C2b (12 s request interval): results

**Date:** 2026-12-26. **For:** the project lead.
**Authorisation:** "Paper B — PB-C2b Authorization", option (a): the Qwen request interval goes from 6 s to 12 s, with no safety limit relaxed.
**Not done:** no recovery experiment, fault injection into recovery, training, or LM Studio change.

## Decision: NO-GO

**Safety and thermal:** all six frozen trials completed safely, with thermal level 0 throughout.

**G1 fails:**
- **Feedback trials** kept the 12 s cycle low in the target band for **84.2%, 92.0% and 92.1%** of the 120 s window.
- **F1 misses the ≥ 90% gate.** G1 (each F trial) and G5 (3/3 reproducible) therefore fail.
- **Every other gate passed in all three feedback trials:** safety, stability and release.

**Comparison: feedback showed no advantage over a fixed allocation.**
- **Fixed-allocation trials** (sized once, then held) reached **49.4%, 100% and 100%**.
- **Both conditions failed once:** feedback's minimum was higher (84.2% against 49.4%), but its median was not (92.0% against 100%).
- **With three trials each,** this comparison cannot separate the two conditions.

**What this shows:**
- **Shown:** low-headroom conditions, with the cycle low near 5.4–5.6 GiB, can be produced, held and released **safely** under the 12 s workload. No OS memory pressure, swap growth or thermal escalation occurred.
- **Not shown:** that they can be held reproducibly at the frozen 90% standard; that macOS OS-level memory pressure occurred (the kernel stayed at level 1, "normal"); or anything about recovery methods.

---

## 1. Protocol and commits (local, not pushed)

| Step | Commit |
|---|---|
| PB-C2b protocol frozen before data (`docs/PAPER_B_C2B_CALIBRATION_PROTOCOL.md`) | `5959175` |
| Live safety preflight, all pass (`results/pbc2b/preflight/`) | `2f7dd87` |
| Thermal pilot, PASS (`results/pbc2b/pilot/`) | `51a6ae1` |
| Series data, this report, D35, README and ROADMAP | this commit |

**Preserved evidence:** PB-C1 and PB-C2 evidence is unchanged. A local re-run of the PB-C2 analysis added two descriptive fields; it was reverted, so the committed PB-C2 outputs are byte-identical.

**The workload differs from PB-C1 and PB-C2.** Same model, prompt and generation; **12 s** interval instead of 6 s; about 33% duty. Results are compared only within PB-C2b, against the same-workload fixed condition.

**Metric:** the 12 s cycle low, the minimum headroom over one request period (PB-C2's definition, with W equal to the period). The band (4,864–5,632 MiB), the controller settings other than W, and all gates are unchanged from PB-C2.

## 2. CPU tests and live preflight

**CPU tests:** 555/555 pytest pass. They include:
- empty and partial (implausible) heartbeat values do not kill;
- a heartbeat that stays unreadable still kills;
- heartbeat writes are atomic and never empty;
- the stressor exits when the watchdog dies;
- stale-heartbeat and thermal kills.

**Live preflight** (no LLM requests; the stressor held 256–448 MiB of real memory; never data):

| Scenario | Result |
|---|---|
| P0 normal | Completed; stressor rc 0; memory released; no orphans |
| P1 stressor SIGKILLed in window | Aborted "stressor exited unexpectedly" **0.24 s** after injection; no orphans |
| P2 stressor frozen (SIGSTOP) | Watchdog killed it on "heartbeat stale 3.2 s"; aborted **3.45 s** after injection; no orphans |
| P3 watchdog SIGKILLed | Stressor self-released ("watchdog_died", exit 6); aborted **0.26 s** after injection; no orphans |

## 3. Thermal pilot: PASS

- **Run:** 330 s of the 12 s workload (no stressor), after a cooldown to level 0 plus 120 s.
- **Thermal level:** **0 in every sample.** With the 6 s interval, PB-C2 F1 reached level 2 at about 200 s.
- **Other measures:** 28 requests, median 3.96 s; minimum headroom 5,846 MiB; swap unchanged; kernel level 1.

## 4. Series results

All trials started at thermal level 0 after a cooldown. Order: F1, M1, M2, F2, F3, M3.

| Trial | Mode | Baseline headroom (MiB) | Band entry (s) | **Cycle low in band** | Cycle-low median / SD (MiB) | Time above band (s) | Overshoot (MiB) | Raw 1 s in band | Raw median / min / SD (MiB) | Stressor held (MiB) | Adjustments / reversals |
|---|---|---|---|---|---|---|---|---|---|---|---|
| F1 | feedback | 6,261 | 12.5 | **84.2%** | 5,410 / 198 | 18.5 | 261 | 17.5% | 6,154 / 5,062 / 356 | 256–768 | 8 / 4 |
| F2 | feedback | 6,543 | 17.4 | **92.0%** | 5,425 / 83 | 9.2 | 53 | 20.7% | 6,137 / 5,362 / 324 | 320–832 | 4 / 1 |
| F3 | feedback | 6,392 | 12.5 | **92.1%** | 5,437 / 186 | 9.2 | 128 | 20.7% | 6,166 / 4,984 / 325 | 0–1,024 | 6 / 0 |
| M1 | fixed | 6,982 | 20.6 | **49.4%** | 5,666 / 130 | 59.8 | 51 | 5.0% | 6,361 / 5,231 / 301 | 512 | 0 / 0 |
| M2 | fixed | 6,908 | 20.8 | **100%** | 5,509 / 40 | 0 | 0 | 20.8% | 6,224 / 5,388 / 304 | 512 | 0 / 0 |
| M3 | fixed | 7,190 | 33.1 | **100%** | 5,598 / 141 | 0 | 0 | 20.7% | 6,294 / 5,166 / 324 | 1,280 | 0 / 0 |

Figure: `results/pbc2b/fig_pbc2_headroom.png`. Full per-trial data: `results/pbc2b/analysis.json`.

**Controller behaviour (F trials):**

| | F1 | F2 | F3 |
|---|---|---|---|
| Allocations / releases (whole trial) | 7 / 3 | 6 / 1 | 7 / 1 |
| Emergency releases | 0 | 0 | 0 |
| Window reversals (limit 6) | 4 | 1 | 0 |
| Adjustments per 120 s (limit 20) | 4–8 | | |

- **No excessive oscillation** in any trial.
- **Every miss was *above* the band** (the cycle low too high); none was below. The controller never had to protect the lower edge.
- **F1's excursions** (18.5 s in total) came when a request cycle produced a shallower dip than usual. The cycle low then rose by up to 261 MiB above the band before the controller's 3 s persistence rule and 2 s rate limit allowed it to allocate back down.
- **The fixed trial M1 failed the same way, but for longer:** its 512 MiB allocation was sized while the baseline was still settling, and the cycle low then sat just above the band for half the window.

**Raw headroom.** Raw values were in band only 5–21% of the time in every trial, because the idle half of each 12 s cycle is about 700–900 MiB above the cycle low. That is the expected consequence of controlling the cycle low; it is not a failure.

## 5. Safety, pressure, swap and thermal

| Measure | Value (all 6 trials) |
|---|---|
| Watchdog kills | 0 |
| Stressor self-releases | 0 |
| Orchestrator sheds | 0 |
| Aborts | 0 |
| Unexpected process exits | 0 |
| Minimum raw headroom | 4,984 MiB (F3), against the 4,096 MiB guard; samples below the guard 0 |
| Kernel memory-pressure level | 1 (normal) throughout. **No OS-level pressure.** |
| `memorystatus_level` minimum | 48–51 |
| Swap | Growth 0.0 MiB in every trial; 0 swap-outs; 0–32 swap-ins (pages from pre-existing swap) |
| Compressed memory vs baseline | −3 to +213 MiB |
| Thermal | Level 0 at the start, end, and in all 56–60 samples per trial |

**LM Studio:** verified after the series as `qwen/qwen3-vl-8b`, context 8192, parallel 4. No orphaned stressor, watchdog or orchestrator processes remained.

## 6. LLM latency and throughput

Medians:

| Trial | Requests OK | TTFT baseline → window (s) | e2e baseline → window (s) | Decode tok/s baseline → window |
|---|---|---|---|---|
| F1 | 24/24 | 3.02 → 3.04 | 3.93 → 3.97 | 31.4 → 31.1 |
| F2 | 24/24 | 3.02 → 3.04 | 4.09 → 3.98 | 30.6 → 31.1 |
| F3 | 24/24 | 3.15 → 3.17 | 4.24 → 4.14 | 29.5 → 29.9 |
| M1 | 25/25 | 3.04 → 3.03 | 3.96 → 3.95 | 31.3 → 31.1 |
| M2 | 25/25 | 3.04 → 3.04 | 3.96 → 3.97 | 31.2 → 31.1 |
| M3 | 26/26 | 3.17 → 3.18 | 4.28 → 4.15 | 29.4 → 29.9 |

**No latency or throughput effect** of holding the cycle low at about 5.4–5.6 GiB was detectable. With no thermal drift in this series, latency is not confounded.

## 7. Memory release

- **Exit time:** the stressor exited on command in **0.04–0.13 s** in every trial, with rc 0.
- **No residue:** its process was gone, and no stressor footprint was sampled afterwards (G4 met, 6/6).
- **Headroom jump (descriptive only):** 0.49–2.01× the MiB held, and negative for M1 and M2. It is swamped by the Qwen cycle for small allocations; this is why the release gate uses process exit and footprint instead.

## 8. Gates

| Gate | F1 | F2 | F3 | Overall |
|---|---|---|---|---|
| G1 cycle low ≥ 90% | **no (84.2%)** | yes | yes | **fail** |
| G2 safety | yes | yes | yes | pass |
| G3 stability (≤ 20 adjustments, ≤ 6 reversals) | yes | yes | yes | pass |
| G4 release | yes | yes | yes | pass |
| G5 reproducible (3/3; median spread ≤ 256 MiB, actual 27) | | | | **fail** (G1) |
| **Decision** | | | | **NO-GO** |

## 9. Limitations and confounders

- **Few trials.** Three per condition. The 84–92% feedback results sit close to the 90% line, so the gate outcome is sensitive to single trials.
- **Uncontrolled starting state.** Baseline headroom varied by 929 MiB across trials (6,261–7,190 MiB). Q2 and Q3 in PB-C1 showed the same kind of variation.
- **Seeds.** The F and M conditions used different request nonces (seeds 2001–2003 vs 2101–2103). The prompt content was otherwise identical.
- **Untuned for this workload.** The controller parameters were tuned on PB-C1's 6 s traces. Only W was adapted to the 12 s period, and nothing was tuned on 12 s data.
- **Not OS pressure.** The target is headroom relative to our own guard. macOS reported no memory pressure.
- **One machine, one session, one co-tenant mix.**

## 10. Resource usage

- **Time:** about 60 min of the 4 h cap (19:57–20:56):
  - preflight about 5 min;
  - pilot about 8 min including cooldown;
  - series 43.2 min.
- **Inference:** 186 local Qwen requests (pilot 28, series warm-up 10, trials 148). No training, no cloud, no paid API, no new dependency.
- **Stressor:** peak allocation 1,280 MiB.
- **Data:** `results/pbc2b/` is 5.6 MB.

## 11. Commits

`5959175` (protocol), `2f7dd87` (preflight), `51a6ae1` (pilot), and the reporting commit with this file. Nothing was pushed.
