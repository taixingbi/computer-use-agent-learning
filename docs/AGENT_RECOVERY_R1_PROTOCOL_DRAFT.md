# Paper B, R1: harness and pre-registration protocol (DRAFT for project-lead approval)

**Status:** draft, 2026-12-25. **Not approved, not implemented, not run.** Nothing in this document authorizes code or device runs. If approved, R1 builds a harness and runs only validation smokes. It produces a frozen pre-registration for R2. No baseline or mechanism results are produced in R1.

**Inputs:**
- `docs/AGENT_RECOVERY_RESEARCH_PROPOSAL.md`;
- `docs/AGENT_RECOVERY_FAILURE_TAXONOMY.md`;
- `docs/AGENT_RECOVERY_R0_LITERATURE.md`.

## 0. What R0 changed (the scope is narrowed)

Prior work (2026 preprints, mostly read at the abstract level) already covers four things:
- intent/outcome logging with idempotency keys and reconciliation for agent tool calls;
- measurement of duplicate side effects by fault timing;
- conversation-snapshot crash recovery: lossless when tool results are snapshotted, for crashes between tool calls;
- restore-vs-recompute KV policies on servers.

**Paper B therefore does not claim these.** They become the fixed substrate and the baselines.

The candidate contribution is narrowed to what R0 found no prior work on:
- **G1, resource-coupled recovery.** On one unified-memory device, the fault (memory pressure, guard kill) and the recovery (KV restore, recompute, replay) compete for the same memory. Does recovery re-trigger the fault?
- **G3, a device-aware recovery decision.** Restore, recompute, replay, replan or *defer* (wait for headroom), chosen by measured headroom, prefill reserve and SSD write budget.
- **G4, crashes mid-decode and mid-tool**, with or without verified KV.
- **G5, trajectory fidelity after resume**: restore vs recompute vs uninterrupted.

**Revised research questions:**
- **RQ1, baselines under real memory faults.** How do B0–B6 (§3) perform when the interruption is a real memory event on device? Measures: success, time, re-fault rate, lost work, duplicates.
- **RQ2, the decision.** Does a resource-aware choice (M2) lower the re-fault rate or the recovery time against the best fixed policy (B5) and the server default (B6), with no loss in correctness?
- **RQ3, overhead and fidelity.** The cost in normal operation, and trajectory divergence after resume.

**The entry rule is reordered.** RQ2 is entered if R2 shows that B5 leaves either a ≥ 20% recovery-time gap to a per-episode oracle choice, or a re-fault rate ≥ 5%. If neither holds, Paper B becomes a characterisation result: "prior-art recovery is sufficient on device". That is a valid outcome.

**Kill criterion at R2.** If B3 or B5, both prior art, reach ≥ 99% recovery success with a re-fault rate < 1% under real memory faults, there is no resource-aware contribution to make. Report the characterisation and stop.

## 1. R1 deliverables
1. **Harness:**
   - a scripted (non-LLM) agent and an LLM agent driver;
   - deterministic mock tools (file workspace, message outbox, key-value API), each with an external side-effect ledger;
   - a fault injector;
   - an end-to-end oracle;
   - metric extraction.
2. **Validation smokes R1-E1 … R1-E7** (§5), with reports.
3. **The R2 pre-registration**, frozen with code hashes: workloads, seeds, fault schedule, baselines, gates (§6), budgets, analysis code.
4. **A literature addendum:** a full-text reading of the closest prior art, with any scope change recorded *before* the freeze. The papers are A11 (exactly-once), A12 (session recovery), A16 (UndoBench), K9 (restore/recompute policy), "Idempotency Is Not Recovery", and "Safe Continuation in LLM Agents".

## 2. Workloads (synthetic only)
- **Task families.** Each family is specified by its required end state, so the oracle checks external state rather than the agent's own claim:
  - **T-file:** multi-step edits in a sandboxed workspace;
  - **T-outbox:** compose and send messages, where each must be sent exactly once;
  - **T-kv:** read-modify-write API calls, some idempotent and some not.
- **Splits.** Dev and held-out task instances are generated from disjoint seeds. Held-out instances are used once, in R4.
- **Model.** An on-device model through the existing MLX harness (Qwen3-VL-8B or gemma-4-E4B). The choice is made in R1 by failure-free task success (R1-E4), and greedy decoding is used. No personal data, no real external services, no network.

## 3. Baselines and mechanism (built in R2/R3, defined now)

| ID | Recovery strategy | Source |
|---|---|---|
| B0 | Restart from scratch | proposal |
| B1 | Transcript replay; recompute KV; re-issue the pending step | proposal; A12 no-snapshot arm |
| B2 | Verified KV restore only (Paper A), then continue | Paper A |
| B3 | Transcript plus tool-result snapshot, replay; no side-effect log | A12 lossless arm |
| B4 | Durable-execution journal (LLM call as an activity), no idempotency keys | durable-workflow practice |
| B5 | B4 + idempotency keys + read-back reconciliation; fixed policy: restore if verified KV exists, else recompute | prior art; the **substrate** |
| B6 | B5 with the server-default policy "always recompute" | server default |
| **M2** | B5 + a resource-aware decision: restore / recompute / replay / replan / defer by headroom, prefill reserve and write budget; a fixed, pre-registered rule, not learned | candidate contribution (built only if RQ2 is entered) |

**Positive controls:**
- B5 with reconciliation off must produce duplicates at P2/P3;
- B2 with verification off must produce wrong state at P7.

## 4. Fault model

| Point | Where the fault is injected |
|---|---|
| P0 | Before the intent record |
| P1 | Intent durable, before dispatch |
| P2 | In flight / late commit (bounded in-flight window) |
| P3 | Effect applied, acknowledgement lost |
| P4 | Ack received, outcome not yet durable |
| P5 | Mid-prefill |
| P6 | Mid-decode |
| P7 | During the KV checkpoint write (torn checkpoint) |
| P8 | During restore (a fault inside recovery) |
| P9 | Real co-tenant growth crossing the headroom guard, causing a guard-initiated stop |

Also: tool redelivery, and partial batch effects.

**Fault kinds:**
- SIGKILL of the agent process (SIGTERM escalation rules as in Paper A);
- guard-initiated stop;
- injected tool error.

**Excluded:**
- power loss and sleep, which the safety rules forbid;
- network (F4), which is later work.

## 5. R1 validation smokes (harness checks; no baseline comparison)

| # | Check | Pass criterion |
|---|---|---|
| R1-E1 | Oracle and ledger against about 60 hand-labelled episodes (3 families) | 100% agreement on dev; every disagreement fixed and re-labelled before the freeze |
| R1-E2 | Fault-injector reachability, scripted agent, P0–P9 plus redelivery | Every point hit deterministically; same seed gives an identical ledger |
| R1-E3 | Positive controls (scripted agent) | Duplicates at P2/P3 without reconciliation; wrong state at P7 without verification |
| R1-E4 | Failure-free success of the on-device model, dev tasks, 3 seeds, pass^k | Report only; freezes the list of eligible tasks (F8 separation) |
| R1-E5 | Determinism: uninterrupted vs restore vs recompute resume at P6, small n | Report only; decides whether replay can be treated as deterministic |
| R1-E6 | Overhead microbenchmark: fsync per record; KV checkpoint write cost | Report only; sizes the G-3 budget |
| R1-E7 | Reproduce A12's lossless snapshot result for crashes between tool calls (one family) | Matches qualitatively. If not, the harness is suspect and R1 does not close |

## 6. Gates to be frozen at the end of R1 (for R2–R4)
- **G-B (R2, descriptive).** At least 200 injected faults per baseline across the fault points. Report Wilson 95% CIs for the six outcome categories, the re-fault rate, the false-success rate, time to recovery and lost work.
- **G-1 (correctness, M2).** 0 duplicate effects and 0 "completed but wrong" outcomes attributable to recovery, with an upper 95% bound < 1%. The positive controls must fire.
- **G-2 (benefit, M2 against B5 and B6).** At least one of:
  - re-fault rate lower, with the lower CI of the difference > 0, at non-inferior success (margin 2 pp);
  - median time to recovery ≤ 0.8×, at non-inferior success.
- **G-3 (overhead).** Failure-free P95 latency ≤ 1.10× of no logging; writes within the per-task budget fixed from R1-E6.
- **G-4 (safety).** No recovery breaches the Paper A headroom guard; swap growth 0.
- **Held-out (R4).** G-1 to G-4 on held-out task instances and seeds, run once.

## 7. Metrics
- **Outcomes:** the proposal §4 categories; S1–S5 success.
- **Timing and work:** time to recovery; lost work (redone committed steps, recomputed tokens).
- **Duplicates and false success:** duplicates per 100 faults; false-success rate (agent claims success while the ledger disagrees).
- **Memory during recovery:** re-fault rate; minimum headroom during recovery.
- **Reliability and fidelity:** pass^k; trajectory divergence (first divergent token and step).
- **Cost:** SSD device bytes per task (IOKit); failure-free overhead.

## 8. Safety and budgets (R1)
- **Paper A guards apply unchanged:** AC power, lid open, `caffeinate -i -s`; 4 GiB headroom guard; swap, pressure and thermal stops; LM Studio unloaded and restored around engine sessions.
- **Budgets (proposed):**
  - SSD writes for R1: refusal at 8 GB, hard limit 10 GB;
  - elapsed time ≤ 6 h;
  - smoke scale only.
- **No real external services, no personal data, no network.**

## 9. Decisions requested from the project lead
1. Approve R1 as scoped here (harness plus smokes plus pre-registration; no baseline results).
2. Approve the narrowed contribution (G1/G3/G4/G5) and the reordered RQ2 entry rule with its kill criterion.
3. Choose the model for R1-E4: Qwen3-VL-8B (memory-tight, which makes G1 more likely to matter) or gemma-4-E4B (more headroom).
4. Approve the R1 write and time budgets.
