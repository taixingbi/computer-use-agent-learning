# Multi-agent failure detection, diagnosis and recovery: results

2026-12-28/29, 8-hour study. Local `qwen/qwen3-vl-8b`, simulated office applications. These are not MyPCBench results: the official environment was not run (`PHASE1_MYPCBENCH_FEASIBILITY.md`).

## 1. Decision

**NO-GO for dependency-aware selective recovery as a paper contribution.**

1. **A simple method matches it.** Checking each step when it finishes, and retrying it once with the check's message, repaired the same number of natural failures (13/31), with about half the recovery tokens. It also sent no wrong irreversible message.
2. **Recovery scope is not what limits success.** With the same feedback, a full restart repaired 12/31 and selective recovery 13/31. Scope changes cost only.
3. **The mechanism is published** (REVISE, Agent-Kernel, EDGAR; `LITERATURE_AUDIT.md`).

**How this relates to the frozen rule** (`PROTOCOL.md` §7). GO fails, because online check-and-retry matches selective recovery on both success and tokens. The CONDITIONAL GO clause can be argued to hold: when the whole-trace LLM blamed a wrong step on *injected* faults (49 runs), `suffix` repaired 24 and `verified` 10, a 29-point gap. We do not rely on it, for three reasons: it needs the weakest localizer, the free checks plus the per-step LLM blamed a wrong step in only 1 of 209 injected failures, and on natural failures every scope repaired 0 without feedback. Choosing NO-GO here is a judgement stricter than the literal rule.

## 2. Validity: read first
- **The held-out templates were not unseen.** A first held-out run was discarded after an audit found two harness defects (correct answers written as plain text were dropped; "March 19, 2027" was scored as wrong). Both fixes are generic, but they were made after seeing results on these templates (`PROTOCOL.md` §9).
- **The restart-with-feedback control is post hoc.** The protocol compared a restart *without* feedback to selective recovery *with* it, which was unfair to the restart.
- **Few independent cases.** 64 natural tasks come from 8 templates. Of the 13 repairs, 12 come from two templates that share one cause, an empty contact search. The intervals below treat runs as independent and are too narrow.
- **One 8B model, one re-execution draw, simulated applications,** a fixed decomposition with gold-annotated steps.
- **Injected faults favour recovery and the checks:** they never recur, and several checks target exactly those fault types.
- **Latency is approximate.** Another job shared the model server during part of the first run, whose cached replies are reused, and four calls ran at once. Rely on tokens.

## 3. Failures

| | Tasks | Correct | 95% CI | Tokens per run |
|---|---|---|---|---|
| Multi-agent | 64 | 33 (52%) | 40-63% | 8,271 |
| Single agent | 64 | 31 (48%) | 37-60% | 22,743 |

No detectable accuracy difference (paired: 8 vs 10 discordant tasks, p = 0.81). The multi-agent version used about a third of the tokens, because each agent sees only its own step.

Every one of the 31 multi-agent failures spread: 2.5 other steps ended up wrong on average. Four runs (`interview_loop`) had two independent faults. Two kinds of first error:
- **Empty lookup, 12:** the contact search returned nothing, and the agent reported zero people or gave up.
- **Wrong choice, 19:** a train that arrives too late, a lower-rated product, or a wrong or mis-sized calendar slot.

**Injected:** 218 units on 32 tasks that were correct when clean, 7 fault kinds; 209 changed the outcome and 9 were masked. 27 eligible units were not started before the cutoff, and 203 were skipped because the clean run was already wrong. On the two tool faults run on both systems, single and multi-agent did equally badly (0/31 vs 0/31; 2/31 vs 2/31).

## 4. Detection and diagnosis

Natural runs: 31 failed, 33 correct. "Right step" is a share of all failures.

| Check | Failures flagged | False alarms | Precision | Right step, natural | Right step, injected (218) | Tokens |
|---|---|---|---|---|---|---|
| None | 0/31 | 0/33 | - | - | - | 0 |
| Final state, LLM | 7/31 | 4/33 | 64% | names none | names none | 450 |
| Whole trace, LLM | 17/31 | 10/33 | 63% | 11/31 | 74/218 | 1,054 |
| Each step, LLM | 17/31 | 1/33 | 94% | 1/31 | 103/218 | 1,744 |
| Each step, deterministic | 19/31 | 0/33 | 100% | 15/31 | 193/218 | 0 |
| Deterministic + LLM per step | 24/31 | 1/33 | 96% | 16/31 | 217/218 | 1,744 |

- **Injected faults overstate diagnosis:** the combined check finds the right step in 99.5% of injected failures and 52% of natural ones.
- **Wrong choices are the open problem.** Deterministic checks located 12/12 empty lookups but 3/19 wrong choices. The LLM checks located 1/19 each: the verifier shares the agent's blind spots.
- **Delay.** Per-step checks can fire as soon as the faulty step ends. Waiting for the end lets 4.0 more steps run on average (3.0 for injected).

## 5. Recovery

### Natural failures (31)

| Method | Repaired | 95% CI | Runs with a wrong irreversible effect left | Tokens incl. detection |
|---|---|---|---|---|
| Restart, no feedback | 2 (6%) | 2-21% | 11 | 8,441 |
| Restart + feedback (post hoc) | 12 (39%) | 24-56% | 19 | 6,043 |
| Selective + feedback | 13 (42%) | 26-59% | 18 | 3,085 |
| **Check each step at once + retry** | **13 (42%)** | 26-59% | **0** | **1,656** |
| Oracle step, "the result is wrong" | 15 (48%) | 32-65% | 19 | 4,105 |
| Oracle step and correct output | 27 (87%) | 71-95% | 31 | 2,809 |

Feedback rows use the deterministic check, which flagged 19 of the 31; tokens are averaged over all 31. All 12 repaired restarts and all 13 selective repairs had already sent a wrong message or order.

- **Natural errors repeat.** Re-running the true faulty step without feedback repaired 2/31, whatever the scope. A restart does no better, so matching it means little.
- **Feedback is the active ingredient:** 13 vs 2 of 31, p = 0.007 (paired, runs treated as independent). By cause: 12/12 empty lookups, 1/19 wrong choices.
- **Even a perfect locator is not enough:** pointing at the right step and saying it is wrong fixed 3/19 wrong choices.
- **The LLM per-step check adds cost and no repairs:** still 13/31.

### Injected failures (209): recovery scope against diagnosis error

Success / steps re-run. The blamed step was varied over every step.

| Re-executes | Right step (209) | Upstream of it (277) | Downstream (384) | Unrelated (434) |
|---|---|---|---|---|
| Blamed step only | 29% / 1.0 | 0% | 0% | 0% |
| Handoff descendants | 68% / 2.1 | 42% | 0% | 0% |
| + observed state reads | 92% / 2.8 | 94% / 4.6 | 0% | 0% |
| All later steps (checkpoint) | 100% / 4.0 | 100% / 5.4 | 0% | 45% / 3.2 |
| Only what changed (`verified`) | 100% / 2.4 | 6% | 20% | 13% |
| `verified`, else all later steps | 100% / 2.4 | 100% / 5.2 | 20% | 49% / 3.1 |
| `verified`, else next suspect (`probe`) | 100% / 2.4 | 100% / 3.8 | 98% / 5.1 | 99.5% / 5.7 |
| Full restart | 100% / 6.2 | 100% | 100% | 100% |

- **Replication:** with the right step, re-running only what changed matches a restart with 61% fewer tokens (3,064 vs 7,906).
- **Handoff graphs miss shared state:** following declared handoffs alone loses 32% of repairs.
- **Being wrong is cheap to survive only by checkpoint or probing.** Probing a wrong diagnosis approaches the cost of a restart, and refute-and-move-on is published (DoVer, REFLECT).
- **Threats from the structural study did not appear:** re-running an innocent step left the outcome unchanged in 888 of 889 cases (natural and injected failures).

### System level (all runs, failures and correct ones)

| | Natural, 64 | Injected, 218 | Wrong irreversible effect left, injected failures (209) |
|---|---|---|---|
| No verification | 33 (52%) | 9 (4%) | not measured |
| End-of-run check, selective + feedback | 46 (72%) | 191 (88%) | 123 |
| Per-step check + retry | 46 (72%) | 191 (88%) | 5 |

The deterministic check is used in both rows. A standard outbox, holding messages until the run is verified, should remove most of the side-effect gap; it was not tested.

## 6. Ablations
- **Without feedback:** 13 to 0 of 31 natural repairs at the same diagnosis (`det/verified`).
- **Without idempotency or versioned views:** live-state re-execution (`in_place`) gave the same success (2/31; 209/209), so versioned views were not needed here. Identical re-sends were deduplicated in every arm; removing that was not tested.
- **Verify the repair, then restart if rejected:** 11/31, below plain feedback (13/31), at more tokens.
- **Uninformative feedback can hurt:** on injected faults, "the result is wrong" lowered success from 209/209 to 194/209.

## 7. Representative trajectories
1. **Repaired by feedback (`bill_split-900`, natural).** The `members` agent searches "trip team", "trip team member", "trip team lead", finds nothing, and reports 0 people. `share` returns 0. `requests` has no addresses, so it **emails two invented addresses**. The free check says "field emails is missing or empty"; the retry finds the team. Checked at once, no bad email goes out. Checked at the end, the state is repaired but both emails are already sent. The final-state and whole-trace LLM checks also catch this one, but only at the end. A restart without feedback fails.
2. **Missed by everything (`gift_purchase-901`, natural).** Asked for the highest-rated backpack within $60, the agent buys one rated 3.9 for $51 although one rated 4.6 costs $37. The order, ledger, remaining budget and email are all consistently wrong. No check fires, and a restart repeats the choice.
3. **Easy injected case (`expense_report-900`, `handoff_wrong`).** The meal cap is changed from 60 to 72 in the handoff. The grounding check sees that 72 cannot be derived from anything the agent read. Re-running that step repairs the run, because the fault does not recur.

## 8. Do standard mechanisms already solve it?
- **Transient faults: yes.** Read-back and schema checks per step, one retry, idempotent sends.
- **Visibly empty or incomplete results: yes,** with the same check and its message (12/12).
- **Plausible wrong choices: no,** and dependency-aware recovery does not help either. The bottleneck is detection and correction, not scope.

## 9. Novelty
No method claim survives. Two empirical points may be useful but are not enough for a paper on their own: injected faults greatly overstate recoverability (restart 100% vs 6%; right step 99.5% vs 52%), and the recovery-scope-by-diagnosis-error table above. The first may be known in other forms; it was not searched for. The literature audit covers about 25 searches, mostly abstracts.

## 10. Recommended next phase
Do not build a better recovery planner. If the track continues, run a small feasibility test of **detecting plausible wrong choices in natural failures**:
1. New, unseen templates and at least two agent models, natural failures only.
2. Compare a different-model verifier, checks generated from the instruction (for example "arrives before 11:00" becomes a predicate), and self-consistency voting, all with per-step check-and-retry.
3. Baseline to beat: deterministic per-step checks with one retry and an outbox.
4. Stop if no method locates at least half of the wrong choices at a false-alarm rate of 5% or less. Search the verifier literature first.
