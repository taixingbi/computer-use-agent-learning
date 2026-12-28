# Memory Recovery (Paper B) — decision log (index)

This file indexes the Paper B decisions. **The authoritative entries remain in `docs/RESEARCH_DECISIONS.md`** and are not duplicated or rewritten here.

| Decision | Date | Summary | Evidence |
|---|---|---|---|
| D25 | 2026-12-25 | R0 review done; scope narrowed to resource-coupled on-device recovery (G1, G3–G5); R1 protocol drafted | `docs/AGENT_RECOVERY_R0_LITERATURE.md`, `docs/AGENT_RECOVERY_R1_PROTOCOL_DRAFT.md` |
| (R1 approval) | 2026-12-25 | R1 authorized: Qwen primary, 6 h, SSD 8/10 GB, six failure scenarios | user authorization; recorded in D26 |
| D26 | 2026-12-25 | R1 frozen (`055b330`) before validation; amendments 0–2; all frozen acceptance criteria met; GO for R2 pending approval | `reports/R1_validation.md` |
| (R2 budget) | 2026-12-25 | Pre-start estimate 210 GB > 150 GB cap → stopped for approval; **Option A** approved (refuse at 220 GB, hard cap 260 GB, schedule unchanged) | `results/r2/write_estimate.json` (`395af20`) |
| (R2 pre-data) | 2026-12-25 | Schedule, controls and analysis readings declared before data | `docs/AGENT_RECOVERY_R2_RUNLOG.md` (`fbdf693`) |
| D27 | 2026-12-25 | R2 complete, 1,728 episodes; kill criterion fired; characterisation result; RQ2 not entered | `reports/R2_results.md` |
| D28 | 2026-12-25 | **Memory Recovery closed.** NO-GO for R3 and R4; no new memory experiments; the insufficient-stress confound is recorded as the central limitation; re-opening needs a new pre-registration with a corrected calibration | `reports/MEMORY_RECOVERY_FINAL_CLOSURE.md` |
| D33 | 2026-12-26 | PB-C1 real memory pressure calibration: safe, 1:1 displacement, not holdable with Qwen serving, no OS-level pressure; NO-GO | `reports/PAPER_B_REAL_MEMORY_PRESSURE_CALIBRATION.md` |
| D34 | 2026-12-26 | PB-C2 adaptive stabilization: series stopped in F1 (watchdog false-positive kill, then thermal level 2); NO-GO | `reports/PAPER_B_C2_PRESSURE_STABILIZATION_RESULTS.md` |
| D35 | 2026-12-26 | PB-C2b (12 s interval): safe and thermally viable; feedback 84–92% in band against a 90% gate, no better than fixed; NO-GO | `reports/PAPER_B_C2B_RESULTS.md` |
| D36 | 2026-12-26 | R3 event-triggered recovery under constrained memory: 72/72 recovered, 0 duplicates, no ranking change; CHARACTERIZATION COMPLETE | `reports/PAPER_B_R3_EVENT_TRIGGERED_RECOVERY_RESULTS.md` |
| D37 | 2026-12-27 | **Final closure: ARCHIVED — CHARACTERIZATION COMPLETE — NOT SUBMITTED.** R2 controller gate not met; R3 found no new memory-dependent failure mode; evidence re-verified | `reports/PAPER_B_FINAL_TECHNICAL_REPORT.md` |

**Paper A boundary.** The Paper A restore-position audit (`docs/PAPER_A_RESTORE_POSITION_AUDIT.md`) found no Paper A result affected. Paper A's frozen evidence is unchanged.
