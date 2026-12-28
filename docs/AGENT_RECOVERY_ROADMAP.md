# Roadmap: resource-aware recovery for on-device LLM agents (Paper B)

**Status:** proposal, 2026-12-25 (D24). Every phase below needs the project lead's go-ahead. **R0 is the only phase that could start without device runs.** No phase is authorized yet.

**Update 2026-12-25 (D28): CLOSED.** R0–R2 are done. The kill criterion fired; R3 (controller M2) and R4 (held-out) are **NO-GO**, and seeds 4000–4999 stay unused. See `reports/MEMORY_RECOVERY_FINAL_CLOSURE.md`. The table below is kept as the historical plan. The new, separate track on model and service failures lives in `research/llm-failure-recovery/` and has its own roadmap.

**Update 2026-12-26 (D33–D35): calibration phases, not R3/R4.**
- **PB-C1** (`docs/PAPER_B_C1_CALIBRATION_PROTOCOL.md`): real memory pressure can be generated, measured and released safely. It cannot be held in band with Qwen serving, and the OS never reports pressure. NO-GO.
- **PB-C2** (`docs/PAPER_B_C2_CALIBRATION_PROTOCOL.md`): the feedback series stopped in its first trial (watchdog defect, then thermal level 2). NO-GO.
- **PB-C2b** (`docs/PAPER_B_C2B_CALIBRATION_PROTOCOL.md`): with a 12 s request interval, runs were safe and thermally viable. The feedback cycle low was in band 84–92% of the window (gate 90%), and a fixed allocation did as well. NO-GO.
- **No recovery experiment is authorised.** Any further calibration needs a new approval.

**Update 2026-12-26 (D36): R3 event-triggered recovery, CHARACTERIZATION COMPLETE.**
- A new pre-registered experiment (`docs/PAPER_B_R3_EVENT_TRIGGERED_RECOVERY_PROTOCOL.md`), not the historical M2 R3 phase in the table below.
- **Design:** B5 vs B6 with measured headroom held at about 6.25 GiB at the recovery boundary.
- **Results:** 72/72 recovered, 0 duplicates, 0 safety stops. No memory-dependent failure mode and no ranking change; the known restore-vs-recompute trade-off was reproduced.
- **Recommendation:** close Paper B as a characterisation result. No further phase is authorised.

**Update 2026-12-27 (D37): FINAL STATUS — ARCHIVED — CHARACTERIZATION COMPLETE — NOT SUBMITTED.**
- **Why it stops:**
  - The pre-registered R2 controller-development gate was not met. The kill criterion fired (B5 243/243, memory-schedule re-fault 0/36), and the RQ2 entry rule failed (gap 0.5% against the required 20%; re-fault 0% against the required 5%).
  - R3 did not reveal a new memory-dependent failure mode.
- **Phases:** no phase in the table below, or any other Paper B phase, will run. That covers controller M1/M2, held-out R4, R5, R6 and further memory-pressure calibration.
- **Final report:** `reports/PAPER_B_FINAL_TECHNICAL_REPORT.md`.
- **Submission:** none; nothing submitted, uploaded or pushed.

**Principle: baseline-first, static-first, gate-frozen.**
- Measure what simple strategies achieve before building anything.
- Build a fixed policy before any adaptive one.
- Freeze each gate before its data, as in P4.

| Phase | Goal | Work | Device runs | Exit gate (frozen at its pre-registration) |
|---|---|---|---|---|
| **R0** Literature and novelty (**done** 2026-12-25: NARROW, not stop; `docs/AGENT_RECOVERY_R0_LITERATURE.md`) | Decide whether the contribution is new | Review: checkpoint/restart, write-ahead logging, idempotency and exactly-once effects, saga compensation, durable-execution frameworks, LLM-agent fault tolerance, KV persistence in serving systems | None | Novelty statement written. If prior work already covers on-device agent recovery with an end-to-end correctness bar, narrow or stop |
| **R1** Harness and pre-registration — **DONE 2026-12-25 (D26): all frozen criteria met; GO for R2 pending approval** (`docs/AGENT_RECOVERY_R1_PROTOCOL.md`, `docs/AGENT_RECOVERY_R2_PREREGISTRATION.md`, `reports/R1_validation.md`) | A deterministic test bed | Synthetic task families; mock tools with external side-effect ledgers; fault injector at the five fault points; oracle; metrics; pre-registration of G-B…G-4 | Smoke only (synthetic, small) | Harness unit tests pass; the oracle agrees with hand-labelled outcomes on a dev set; pre-registration committed before any baseline data |
| **R2** Baselines (RQ1) — **DONE 2026-12-25 (D27): kill criterion fired (B5 243/243, 0 projected re-faults); characterisation result; RQ2 not entered** (`reports/R2_results.md`) | Characterise B0–B6 (pre-registration §3) | ≥ 200 injected failures per baseline, F1/F2/F3/F6/F7 | Yes, under the Paper A guards and a write budget | **G-B:** report only. Also measure failure-free task success (the F8 baseline) |
| **R3** Mechanism (RQ2, RQ4) | Durable log, idempotency, reconciliation, validation (M1) with a fixed per-class policy | Build M1; dev-set tuning only; freeze | Yes | **G-1** correctness (with positive control), **G-2** benefit, **G-3** overhead, **G-4** safety |
| **R4** Held-out evaluation | Confirm on new task families and seeds | Run once on held-out data | Yes | The same gates on held-out data; negative results reported as such |
| **R5** Resource-aware choice (RQ3, conditional) | Choose restore / recompute / replay / replan by resource state | Entered only by the RQ3 entry rule | Yes | Frozen benefit gate against the fixed policy. If not entered or NO-GO, the paper is "static recovery policy", which is a valid outcome |
| **R6** Later classes (optional) | F4 network (local mock remote), F5 tool errors | Extend the injector | Yes | Separate gates |

**Budgets to set at R1:**
- an SSD write cap with a refusal threshold (P4 practice);
- the elapsed-time cap per session;
- the same AC-power, lid, headroom, swap and thermal guards as Paper A.

**Dependencies on Paper A:**
- the verified KV checkpoint component (K4), re-validated in R1;
- the safety harness;
- the device measurement methodology.

No Paper A gate is reused as Paper B evidence.

**Decision points for the project lead:**
1. Approve R0 (desk work).
2. After R0: continue, narrow or stop.
3. Approve R1 and its pre-registration.
4. After R2: build M1 or publish the baseline characterisation alone.
