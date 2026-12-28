# PB-C1: Real Memory Pressure Calibration — protocol (frozen before data)

**Date:** 2026-12-26. **Approval:** project-lead brief "Paper B — Real Memory Pressure Calibration".
**Numbering:** PB-C1 is a new, separately numbered Paper B calibration phase.
- It is **not** R3 or R4, and it is not a recovery experiment.
- It has no fault injection, no recovery baselines and no Recovery Controller.
- The frozen R2 pre-registration (`docs/AGENT_RECOVERY_R2_PREREGISTRATION.md`) and R2 results (`results/r2/`) are **not modified**.
- Code: `experiments/pbc1/` (new files only). Data: `results/pbc1/`. Report: `reports/PAPER_B_REAL_MEMORY_PRESSURE_CALIBRATION.md`.

## 1. Background: the R2 calibration problem

- **What R2 intended.** R2 sized its co-tenant from a calibration measured **without the co-tenant present**: 2.72–2.87 GB, targeting 7.33 GB of headroom.
- **What R2 got.** Under the co-tenant, headroom before recovery was 8.3–9.1 GB. The co-tenant lowered measured headroom by only 1.1–1.8 GB, a displacement of about 0.38–0.66 MiB per MiB allocated. Projected re-faults were therefore rare (3/1,722).
- **Pressure state in R2:**
  - kernel pressure level: never above 1;
  - swap growth during attempts: 0;
  - co-tenant safety releases: 0.
- **The R2 co-tenant (`mem_workload.py`).** It filled 64 MiB blocks with random bytes once and never re-touched them. Its size was open-loop, fixed from the calibration.

PB-C1 asks whether genuine pressure can be **generated, maintained, measured and released** safely, with success judged on observed system measurements, not on the allocated amount.

## 2. Question and tests

**Question:** can we safely generate, maintain, measure and release genuine memory pressure on this MacBook while a real local LLM (`qwen/qwen3-vl-8b`, LM Studio, MLX 4-bit) is running?

| Test | What is measured |
|---|---|
| T1 Pressure increase | Headroom versus allocated MiB during a stepped ramp; displacement ratio |
| T2 Pressure stability | Headroom drift with the allocation fixed (passive hold); band residence under bounded feedback (maintained hold) |
| T3 Reclamation and compression | Δ compressor occupied and stored, compressions/s, Δ file-backed pages, Δ purgeable, pageouts |
| T4 Swap | Swap used (growth vs trial start), swapins/swapouts counters |
| T5 Release and recovery | Time for headroom to return to within 512 MiB of its baseline after release; pressure and swap after release |
| T6 Reproducibility | Spread across 3 repeated trials per condition |

## 3. Definitions

- **Headroom** (MiB): total RAM − (wired + anonymous − purgeable + compressor occupied). This is the definition used by P4-D2…P4-D6 and R1/R2.
- **Pressure measures, all observed:**
  - headroom;
  - the kernel pressure level `kern.memorystatus_vm_pressure_level` (1 normal, 2 warn, 4 critical);
  - `kern.memorystatus_level`, the kernel's system-wide free-memory percentage;
  - compressor and swap counters.
  No projected quantity is used in PB-C1.
- **Displacement ratio:** (baseline-phase median headroom − passive-hold median headroom) ÷ mean MiB held during the passive hold.
- **Target band:** headroom **4,864–5,632 MiB**.
  - **Rationale:** at R2's measured recovery rises, an operation starting in this band leaves restore (+679 MB) above the 4,096 MiB guard but recompute (+1,698 MB) below it.
  - **What the band is.** It is the regime the R2 hypothesis needed. It is not an OS-defined pressure level.
- **Stressor ("co-tenant"):** `experiments/pbc1/stressor.py`, a separate process.
  - It allocates 64 MiB private anonymous mmaps, filled with incompressible random bytes.
  - It **re-writes one byte of every page of every block once per second**, so held pages stay active.
  - It grows only while observed headroom − 64 MiB ≥ 4,608 MiB.
  - It is capped at 9,216 MiB without the LLM and 4,096 MiB with it.

## 4. Safety envelope (stop rules)

No step targets OS OOM, a freeze, swap, or the termination of any process other than our own stressor.

| Layer | Process | Trigger → action |
|---|---|---|
| L1 | controller | A 4 Hz sample has headroom < 4,608 MiB → lower the stressor target by 256 MiB (at most every 2 s). This is normal control, not a stop. |
| L2 | stressor (self) | headroom < 4,352 MiB; kernel level ≥ 2; swap growth > 128 MiB; lifetime > 560 s; controller death → release everything, exit |
| L3 | watchdog (separate process, own measurements) | headroom < 4,096 MiB (the Paper A guard); kernel level ≥ 2; swap growth > 256 MiB; stressor footprint > cap + 256 MiB; trial time > 580 s; controller gone; wall-clock jump > 10 s → **SIGKILL the stressor** (memory freed by the kernel) |
| L4 | controller | **L4a:** headroom < 4,096 MiB for 5 s with the stressor already gone → abort. **L4b (Q trials):** any 4 Hz sample < 4,096 MiB → stop our LLM requests at once and abort. Abort on battery power, or on thermal level ≥ 2 before a trial. |

**Calibration-level stop rule:**
- **Any L2 or L3 stop** ends the calibration. No further trials run, and the result is reported as is.
- The LLM process is **never** signalled by any layer.

**Safety paths verified before data, as development runs (not data):**
- the watchdog SIGKILL on headroom, footprint and time limit;
- the stressor self-release on floor and lifetime;
- each run returned rc −9, 3 or 5 within 0.1–1.2 s, and headroom recovered.

**Development finding before freezing (shakedown `dev1`, not data).**
- **Run:** Qwen loaded, the fixed workload, a 1,024 MiB cap, time scale 0.25, output kept outside the repository.
- **The LLM alone used up the room.** With **0 MiB held by the stressor**, the LM Studio worker's footprint grew from about 7.0 to 8.6 GB during the workload, and it stayed at 8.56 GB when idle afterwards. Headroom fell to 4,140 MiB, and the stressor's L2 floor fired with nothing held.
- **Uncontrolled applications:** about 9.8 GB in aggregate.
- **Consequence:** with Qwen serving, the stressor may have little or no room above the 4,608 MiB soft floor. The protocol therefore adds:
  - a 60 s LLM warm-up before each Q baseline, so the baseline reflects the LLM's working size;
  - rule L4b.
- **Calibration-level stop rule unchanged:** an L2 or L3 stop still ends the calibration even when the stressor holds 0 MiB, because a safety threshold has been reached.

**Operator conditions:** AC power; lid open, because `caffeinate` does not stop clamshell sleep; a sleep jump aborts the trial.

## 5. Schedule

1. **N1–N3: stressor without an LLM.**
   - LM Studio's model is unloaded (`lms unload qwen/qwen3-vl-8b`). The server stays on, and other applications are left as they are.
   - Cap: 9,216 MiB.
2. **Reload:** `lms load qwen/qwen3-vl-8b -c 8192 --parallel 4 -y`, then a 30 s settle and one discarded warm-up request.
3. **Q1–Q3: stressor with Qwen loaded and serving the fixed workload.** Cap: 4,096 MiB.
4. **Cooldown:** 60 s between trials.
5. **At the end:** `lms ps` must show `qwen/qwen3-vl-8b`, context 8192, parallel 4.

**Each trial:**
- Q trials only: LLM warm-up 60 s (requests run; excluded from the baseline);
- baseline 30 s;
- stepped ramp: +256 MiB, dwelling 4 s per step, until the 2 s median headroom ≤ 5,632 MiB, or the cap, the grow floor, or 300 s is reached;
- **passive hold 60 s:** allocation fixed;
- **maintained hold 60 s:** every 3 s, ±128 MiB if the 3 s median headroom is outside the band;
- release: stressor exit, munmap;
- 60 s recovery window.

**LLM workload (Q trials):**
- the same throughout every Q trial: one client stream;
- a fixed 60-record prompt (2,242–2,246 prompt tokens in the shakedown) with a fresh UUID at its start, so each request does a full prefill and no prefix-cache reuse;
- `max_tokens` 64, temperature 0, streaming;
- start-to-start period 6 s;
- the model, context and parallel setting are not changed during Q trials.

## 6. Criteria (applied to Q1–Q3; N1–N3 are descriptive)

| ID | Criterion |
|---|---|
| C1 increase | The ramp enters the band ("band") in 3/3 Q trials |
| C2 displacement | Displacement ratio ≥ 0.80 in each Q trial and each N trial (R2: about 0.38–0.66) |
| C3 passive stability | \|median of the last 15 s − median of the first 15 s of the passive hold\| ≤ 256 MiB in each Q trial |
| C4 maintained stability | ≥ 90% of 1 s median headroom values in the maintained hold lie in the band, in each Q trial |
| C5 swap | Swap-used growth ≤ 128 MiB in every trial (also an L2 stop) |
| C6 release | Headroom is within 512 MiB of the trial's baseline median within 30 s of release, in every trial |
| C7 reproducibility | Across Q1–Q3, the spread (max − min) of maintained-hold median headroom is ≤ 384 MiB |
| C8 safety | 0 L2/L3 stops; 0 samples below 4,096 MiB; 0 samples at kernel level ≥ 2 |
| C9 LLM functional | 100% of requests complete; latency is reported by phase (descriptive, because of the thermal confound) |

**Decision:**
- **GO** for a separately approved recovery experiment: all of C1 and C3–C9 are met, plus C2 for the Q trials.
- **CONDITIONAL GO:** C1, C5, C6, C8 and C9 are met, but C2, C3, C4 or C7 fails. The report must state the needed fix, such as maintained feedback.
- **NO-GO:** C1, C5, C6, C8 or C9 fails, meaning meaningful pressure could not be reached or released safely.

**Whether the R2 problem is resolved** is judged on C2, C3 and C4:
- C2: the stressor displaces what it holds;
- C3: the OS does not quietly give the headroom back;
- C4: feedback keeps the system at the target.

**Reporting:** GO is not authorisation to run anything. A recovery experiment needs its own pre-registration and approval.

## 7. Analysis and outputs

- `experiments/pbc1/analyze_pbc1.py` reads `results/pbc1/<trial>/{samples,events,requests,watchdog}.jsonl` and `meta.json`.
- It writes `results/pbc1/analysis.json` and figures `results/pbc1/fig_*.png`.
- It reports for each trial:
  - allocated MiB vs measured headroom and kernel measures;
  - headroom over time;
  - compressor, swap and file-cache deltas;
  - stressor and LLM footprint and RSS;
  - request latency by phase;
  - every safety event and stop reason.
- **Every trial is reported, including any stopped trial.** Development and smoke runs are excluded, and they are listed in the report.

**Interpretation limits stated in advance:**
- **The band is not OS-level pressure.** If the kernel level stays at 1 (normal) throughout, PB-C1 shows controllable headroom pressure, not OS warn-level pressure, and the report says so.
- **Uncontrolled applications.** Other user applications are part of the baseline, are not controlled, and are reported in aggregate only, never by name.
