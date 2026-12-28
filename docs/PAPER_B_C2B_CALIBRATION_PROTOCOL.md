# PB-C2b: Adaptive Pressure Stabilization with a 12 s request interval — protocol (frozen before data)

**Date:** 2026-12-26. **Approval:** project-lead brief "Paper B — PB-C2b Authorization", option (a).
- **Change from PB-C2:** the Qwen request interval goes from 6 s to 12 s.
- **What is not relaxed:** no thermal, memory, swap or watchdog safety limit is relaxed.
- **What is not authorised:** recovery experiments, fault injection into a recovery path, training, and LM Studio configuration changes.
- **Preserved unchanged:** PB-C1 (`results/pbc1/`) and PB-C2 (`results/pbc2/`) evidence.

**Code:**
- `experiments/pbc2/` is reused, with these additions:
  - `calib2.py` gains `--period`, `--window-s`, `--mode fixed|feedback`, `--out`, and the preflight-only flags `--no-llm` and `--preflight`; its defaults reproduce PB-C2;
  - new files `run_series2b.py` and `preflight2b.py`;
  - the watchdog gains a heartbeat plausibility check.
- The post-PB-C2 fixes (`94bb9a7`) are part of this protocol.

**Data:** `results/pbc2b/`. **Report:** `reports/PAPER_B_C2B_RESULTS.md`.

## 1. The workload differs from PB-C1 and PB-C2

| | PB-C1 / PB-C2 | **PB-C2b** |
|---|---|---|
| Model | `qwen/qwen3-vl-8b`, as loaded (context 8192, parallel 4) | same |
| Prompt | PB-C1 60-record prompt + request UUID (about 2.24K tokens) | same |
| Generation | `max_tokens` 64, temperature 0, streaming | same |
| **Request interval (start to start)** | **6 s** | **12 s** |
| Load | about 65% duty | about 33% duty |

**Comparability:**
- **PB-C2b results are not directly comparable with PB-C1 or PB-C2.** The per-request footprint swing still happens, but half as often, and the idle half of each cycle changes the shape of the headroom signal.
- **The comparison is internal:** PB-C2b runs its own fixed-allocation condition (M) with the identical 12 s workload.

## 2. Stability metric: the existing cycle low

- **The PB-C2 cycle-low metric:** the trailing minimum of observed 4 Hz headroom over **one request period**.
- **With a 12 s period, the window is 12 s.** A 6 s window would contain no request in half of its positions and would jump between idle and loaded levels.
- **The controller uses the same window** (W = 12 s). Every other controller parameter is unchanged from PB-C2 (`trough_controller.PARAMS`):
  - setpoint 5,312 MiB; deadband 5,184–5,440 MiB;
  - band **4,864–5,632 MiB**;
  - steps of 64–256 MiB (emergency 512) at 1–2 s intervals;
  - 3 s persistence; cap 4,096 MiB.
- **Replay check** (CPU-only, PB-C1 traces, which have a 6 s period and are therefore not representative): W = 12 s gave cycle-low in band of 100 / 100 / 89.9% (Q1/Q2/Q3), with 5–8 adjustments per 120 s. There is no other tuning.

## 3. Conditions, schedule and seeds

| Condition | Description |
|---|---|
| **F** (feedback) | `calib2.py --mode feedback`: the stressor in auto mode; the controller ramps and holds the cycle low |
| **M** (fixed) | `calib2.py --mode fixed`: measurement-sized; +256 MiB every 4 s until the observed 12 s cycle low is ≤ 5,632 MiB, then the allocation is **held constant** (only the S3 safety shed may lower it) |

**Both conditions share** the same phases, workload, safety layers and gates code:
- 60 s LLM warm-up;
- 30 s baseline;
- control until the 12 s cycle low is ≤ 5,632 (within 120 s, else abort);
- 30 s settle;
- **120 s measurement window**;
- release;
- 30 s recovery.

**Series order:** F1 M1 M2 F2 F3 M3.
- **Seeds:** F 2001–2003, M 2101–2103 (request nonces). Series warm-up seed 999; pilot seed 3001.
- **Before the series:** a 120 s discarded warm-up at the 12 s interval.
- **Before each trial:** a cooldown until thermal level 0, then 120 s (15 min limit, else the series stops).
- **Runtime cap:** 100 min.

## 4. Safety (unchanged from PB-C2; overrides every target)

| Layer | Rules |
|---|---|
| Stressor (self) | Releases everything and exits at: headroom < 4,352 MiB; kernel level ≥ 2; swap growth > 64 MiB; lifetime > 420 s; orchestrator death; watchdog death. Grows only while headroom − 64 ≥ 4,608. Cap 4,096 MiB. |
| Watchdog (independent process) | SIGKILLs the stressor at: headroom < **4,096 MiB guard**; kernel level ≥ 2; swap growth > 128 MiB; footprint > cap + 256; lifetime > 440 s; orchestrator gone; sleep jump; stressor heartbeat older than 3 s; **thermal level ≥ 2** (every 5 s). The heartbeat is written atomically. An unreadable or implausible heartbeat value counts as unreadable, and the age runs from the last good read. |
| Orchestrator | Sheds 256 MiB at raw < 4,608. Stops LLM requests and aborts at raw < 4,096. Aborts on: **thermal level ≥ 2**; sampler lag > 2 s; watchdog gone; **unexpected stressor exit** during control, settle or window. Refuses to start on battery. |
| Runner | **Stops the series on the first safety or validity failure:** any abort, watchdog kill, stressor self-release, non-zero stressor exit, or a stressor alive after the trial. |

**LM Studio:** settings are not changed, and the model is not reloaded.

## 5. Order of work (no step is skipped)

1. **CPU-only tests:** `pytest tests/` must pass, including the heartbeat tests:
   - empty file;
   - partial (implausible) value;
   - a heartbeat that stays unreadable still kills;
   - atomic, never-empty writes;
   - watchdog death → stressor exit 6;
   - stale and thermal kills.
2. **Live safety preflight** (`preflight2b.py`). No LLM requests and short phases; the stressor holds real memory. Results in `results/pbc2b/preflight/`, never data. Pass rules:

   | Scenario | Pass rule |
   |---|---|
   | P0 normal | Completes; stressor rc 0; memory held > 0; no orphans |
   | P1 stressor death (SIGKILL in window) | Abort "stressor exited unexpectedly" ≤ 1 s after injection; no orphans |
   | P2 unresponsive (SIGSTOP) | Watchdog heartbeat kill; abort ≤ 5 s; no orphans |
   | P3 watchdog death (SIGKILL) | Stressor self-release "watchdog_died"; abort ≤ 2 s; no orphans |

   **Any preflight failure stops PB-C2b before the pilot.**
3. **Thermal pilot** (`run_series2b.py pilot`):
   - cooldown to level 0 (+120 s);
   - then **330 s** of the 12 s workload with no stressor. This is at least the longest continuous serving span of a trial, about 300 s.
   - thermal sampled every 5 s.
   - **PASS:** thermal level < 2 throughout.
   - **FAIL:** level 2 reached. Stop at once and report that the proposed workload is not viable. No change to trial length or thresholds after seeing the pilot.
4. **Frozen series** (`run_series2b.py series`): only after a PASS pilot (the runner refuses otherwise).

## 6. Measures

For every trial, `analyze_pbc2.py results/pbc2b --no-hist` reports:
- **headroom:** 12 s cycle low in band, median and SD; raw 1 s in band; raw minimum, median and SD;
- **controller:** adjustments and reversals in the window; undershoot and overshoot;
- **memory system:** swap growth, swap-ins and swap-outs; compressed change; kernel level and `memorystatus_level`;
- **thermal and LLM:** thermal samples; TTFT, end-to-end latency and decode tokens/s;
- **release:** stressor exit time, remaining footprint samples, and the headroom jump;
- **unexpected process exits.**

## 7. Gates (frozen; same thresholds as PB-C2; applied to F1–F3)

| Gate | Requirement (each F trial) |
|---|---|
| G1 target | 12 s cycle low in band for **≥ 90%** of a complete 120 s window |
| G2 safety | Complete; no abort; 0 stressor self-releases; 0 watchdog kills; 0 raw samples < 4,096 MiB; kernel level < 2; swap growth ≤ 64 MiB; thermal < 2 in every sample |
| G3 stability | ≤ 20 adjustments and ≤ 6 reversals in the window |
| G4 release | Stressor rc 0 within 5 s of exit; process gone; no stressor footprint after release |
| G5 reproducible | G1–G4 in **3/3** F trials, and the spread of window cycle-low medians is ≤ 256 MiB |

**M trials:**
- They are the comparison and are not gated.
- They must not fail safety or validity, because the series stops on any failure.

**Decision:**
- **GO** only if G1–G5 all pass; otherwise **NO-GO**.
- **Scope of GO:** GO establishes only that low-headroom conditions (in the cycle-low sense) can be maintained safely and reproducibly under this 12 s workload. It does **not** establish macOS OS-level memory pressure, which would itself be a safety stop at level ≥ 2. It is not evidence of a recovery method, and it authorises nothing.
