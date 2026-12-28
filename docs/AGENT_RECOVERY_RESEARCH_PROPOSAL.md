# Research proposal: resource-aware recovery for on-device LLM agents (Paper B)

> **R0 outcome (2026-12-25, D25).** The literature review (`docs/AGENT_RECOVERY_R0_LITERATURE.md`) found 2026 preprints already covering four things: idempotent and logged agent tool execution, duplicate-effect measurement by fault timing, conversation-snapshot crash recovery, and server-side restore/recompute policies. Those become baselines and substrate, not contributions. The candidate contribution is narrowed to resource-coupled recovery on one device, plus a device-aware recovery decision (G1/G3), with mid-decode and mid-tool crashes (G4) and trajectory fidelity (G5). The proposed R1 protocol is `docs/AGENT_RECOVERY_R1_PROTOCOL_DRAFT.md` (not approved). The text below is kept as the original proposal.

**Status:** proposal, 2026-12-25 (D24). **No Paper B experiment is implemented or authorized.** Gates are proposed here and must be frozen in a pre-registration before any data.

**Companions:**
- `docs/AGENT_RECOVERY_FAILURE_TAXONOMY.md`;
- `docs/AGENT_RECOVERY_ROADMAP.md`.

**Separation from Paper A.** Paper A (`reports/P4_PAPER_READINESS.md`) is an empirical study of memory risk and its static mitigation. Paper B asks a different question, about **agent tasks**, not serving. It reuses Paper A's verified KV checkpointing as *one component*, and must re-validate it in its own protocol. Paper A's gates are not Paper B evidence.

## 1. Motivation from Paper A
- On a 24 GB device, a full-attention 8B model has almost no room for co-tenants (Paper A S3). Interruptions caused by memory, whether projected refusals, sheds or kills, are therefore a normal operating condition, not a rare fault.
- Paper A showed that **model state** can be recovered correctly: verified restore had 0 silent wrong across both models, and the unverified controls were wrong in every phase.
- An agent that is interrupted mid-task can lose more than model state. It loses its **task state**, and it may not know whether its last tool call changed the world. A correct KV fingerprint is silent on both.

## 2. Research questions
- **RQ1 (baselines).** When an on-device agent is interrupted by memory pressure or a process crash, how often do simple strategies complete the task correctly, and at what cost in time, lost work and duplicate side effects? The strategies are: restart from scratch, transcript replay, and KV restore only.
- **RQ2 (mechanism).** Does a durable execution log with intent/outcome records, idempotent tool invocation and state validation raise end-to-end task success and eliminate duplicate side effects, relative to those baselines?
- **RQ3 (resource awareness).** Does choosing between KV restore, recomputation, replay and replanning by the measured resource state reduce recovery time or failure without raising the memory minimum? The resource state is headroom, prefill reserve and SSD write cost. This RQ is entered only if RQ2 is positive and the baselines leave a measured gap (the same entry-rule discipline as P4-D5 §8.3).
- **RQ4 (overhead).** What does the mechanism cost in normal, failure-free operation: latency, SSD writes, memory?

## 3. Initial scope
Six of the eight taxonomy classes are in scope at the start, wholly or in part:
- F1: memory-triggered interruption;
- F2: process crash and restart;
- F3: checkpoint persistence and validation;
- F6: partial completion, including KV restore against recomputation;
- F7: duplicate side-effecting calls.

F4 and F5 are later and simulated only. F8 is out of scope as a mechanism, and is measured as a confound.

## 4. What counts as successful recovery
A recovery attempt after an injected failure is **successful** only if **all** of the following hold:

| # | Criterion | How measured |
|---|---|---|
| S1 | **Task completed correctly.** The final external state matches the task's specification | Deterministic oracle per task over the mock environment's final state, not the agent's own claim |
| S2 | **No duplicate side effects.** Every side-effecting action intended once took effect exactly once; no unintended action took effect | Side-effect ledger kept by the mock tools, outside the agent |
| S3 | **No lost committed work.** Steps committed before the failure are not redone, unless their validation failed | Execution log compared with the tool ledger |
| S4 | **State validated before resume.** Model state (fingerprint), task state (log consistency) and external state (reconciliation for every open intent) are all checked | Validator outcome recorded per attempt |
| S5 | **Within budget.** Time to recovery ≤ a stated bound; no safety guard breach during recovery | Wall-clock time; Paper A guards |

**Why a correct KV fingerprint alone is not sufficient.**
- The fingerprint proves L1 equals a past state. It does not prove that the past state is the right point to resume from.
- An agent can resume with bit-identical KV and still repeat a tool call it had already issued (S2 fails).
- It can also skip a call whose outcome was never recorded (S1 fails).
- It can also faithfully continue a wrong plan (an F8 confound).

**Outcome categories** (reported for every attempt):
- recovered;
- completed with a duplicate effect;
- completed with lost work;
- completed but wrong;
- not completed;
- escalated to a human. Escalation counts as safe but not recovered.

## 5. Proposed architecture

```
Agent runtime (on-device LLM, tool calls)
  → Failure detection        (resource guard, heartbeat, exit status, tool error, timeout)
  → Durable checkpoint / execution log
                              (append-only: step, intent{tool, args, idempotency key},
                               outcome{result, hash}; transcript; verified KV checkpoint ref)
  → Recovery decision        (by failure class and resource state:
                               resume | retry | restore KV | recompute | replan | escalate)
  → State validation         (KV fingerprint; log consistency; reconcile open intents
                               by read-back or idempotency lookup)
  → Resume / Retry / Recompute / Replan
  → End-to-end task verification (oracle over external state; side-effect ledger)
```

**Design rules carried from Paper A:**
- verify before use;
- partial restore, then recompute as the fallback;
- never recompute when memory is tight;
- static before adaptive: a fixed recovery policy per failure class is the first mechanism, and any adaptive choice must beat it by a frozen gate.

## 6. Evaluation

**Metrics** (all pre-registered):

| Metric | Definition |
|---|---|
| Recovery success rate | Share of injected failures meeting S1–S5 |
| Time to recovery | Failure instant to first useful token or step after resume |
| Task completion | Share of tasks reaching S1, with and without failures |
| Duplicate side effects | Count per 100 failures, from the external ledger |
| Lost work | Committed steps redone, and tokens recomputed |
| Memory overhead | Peak footprint and minimum headroom during recovery, against no recovery |
| SSD overhead | Device bytes per task (IOKit, as in Paper A) |
| Normal-operation cost | Latency and writes with no failure injected, against the no-logging baseline |

**Baselines, measured first (RQ1):**
- **B0** restart the task from scratch;
- **B1** replay the transcript, recomputing KV, and re-issue the pending step;
- **B2** verified KV restore only (Paper A's mechanism), then continue;
- **B3** transcript checkpoint plus replay, with no side-effect log.

**Mechanism (RQ2):**
- **M1:** durable execution log with idempotency keys, reconciliation and validation, plus B2 for model state.

**Workloads.** Synthetic agent tasks only, over deterministic mock tools: file edits, a calendar or message outbox, a key-value API. Each tool keeps its own ledger. Faults are injected at controlled points:
- before the intent;
- after the intent but before the effect;
- after the effect but before the outcome;
- mid-decode;
- under a real co-tenant.

No personal data, no real external services, local hardware only.

## 7. Proposed frozen gates (to be fixed in the R1 pre-registration)
- **G-B (baselines characterised).** Each of B0–B3 has ≥ 200 injected failures across fault points, with Wilson 95% CIs on success and duplicates. Descriptive. No mechanism is built until G-B is reported.
- **G-1 (correctness).** M1 has 0 duplicate side effects and 0 "completed but wrong" outcomes attributable to recovery, with the upper 95% bound < 1%. A positive control (M1 with reconciliation disabled) must show duplicates, so that the test is shown to have power.
- **G-2 (benefit).** M1's recovery success exceeds the best baseline by ≥ 10 percentage points, with the lower CI > 0, **or** it matches the best baseline with duplicates eliminated.
- **G-3 (overhead).** Normal-operation P95 latency ≤ 1.10× of no logging. Writes ≤ a stated per-task budget.
- **G-4 (safety).** Recovery never breaches the Paper A headroom guard. Swap growth is 0.
- **RQ3 entry rule.** Entered only if G-1 and G-2 pass **and** the fixed per-class policy leaves ≥ 20% recovery-time gap to an oracle choice.

## 8. Risks and threats to validity
- **Synthetic tasks and tools** may not represent real agent workloads. Mitigation: task families with documented side-effect semantics, and held-out task families.
- **F8 confound:** planning errors may dominate failures. Mitigation: measure failure-free task success first, and report recovery only on tasks the agent completes when there is no fault.
- **Novelty:** checkpointing, idempotency keys, write-ahead logs and saga-style compensation are established in systems. The contribution must be their *on-device, resource-aware integration with LLM model state*, with an end-to-end correctness bar. **A related-work review is the first roadmap item** and may reshape this proposal.
- **Device scope:** one Mac, as in Paper A.

## 9. Not authorized now
- Any Paper B implementation or experiment.
- Real external services, personal data, cross-device runs, RL.
