# Phase 2E: research assessment

Candidate direction named in the brief: *Resource-Constrained Multi-Step Planning for On-Device Computer-Use Agents*.

The evidence is from:
* `PHASE2_FAILURE_DIAGNOSIS.md`;
* `PHASE2_ORCHESTRATOR_DESIGN.md`;
* `PHASE2_EXPERIMENT_RESULTS.md`, which covers 120 held-out runs, a 30-run ablation, and the regression bench.

Every count below has its denominator. The held-out set has 15 tasks, each run at 2 fixed ports, which act as deterministic input perturbations. That gives 30 paired comparisons per variant. This is enough to see the direction of large effects, and not enough for significance claims or fine-grained ranking.

## 1. What exactly failed in the original Qwen orchestrator?

On W2 (search, then summarize the top 2 results), the 9 Phase 1 failures were **3 distinct deterministic behaviours**, one per harness version. Temperature 0 plus an identical port gives identical trajectories.

The failure is a chain:
1. **Observation interpretation.** The model treats element refs as if they survive page changes. It clicks result 2's ref from the results page while on result 1's page, and invents refs by extrapolating the numbering.
2. **Recovery succeeds.** The loop's stale-ref recovery brings it back to the results page.
3. **Progress tracking fails.** Back on the results page it re-opens result 1, 2–3 times per run, though a digest of result 1 is in context.
4. **No termination.** It never answers partially and never gives up, and ends at the step budget.

Context truncation was **not** the cause: prompts peaked at about 4.2k of 8.2k tokens. Older observations were elided by design, and v2/v3 re-opened result 1 even though the digest was present.

Counterfactual probes, n=1 deterministic decisions:
* adding a factual progress note at the re-open decision flipped it to result 2;
* adding a ref-provenance note with the URL at the stale-ref decision flipped it to `browser_navigate(url)`.

## 2. Which intervention fixed which failure mechanism?

Paired held-out comparisons (re-scored; pre-registered scoring in brackets).

| step | net wins − losses | what changed | mechanism addressed |
|---|---|---|---|
| A: progress tracker (B1 vs B0) | 2 − 2 = **0** | re-opened pages 45 → 42; repeated actions 24 → 33; 2 losses on `headlamp_l2` | none measurably on held-out. The note alone did not stop re-opening, and it perturbed a near-tie choice |
| B: state manager (B2 vs B1) | 5 − 0 [3 − 0] | search 0/8 → 2/8; warranty 0/2 → 2/2 (an honest "not mentioned"); re-opened pages 42 → 33; stop at budget 17 → 12 | progress tracking: LLM-maintained subgoals and facts. Also completion, because a "facts" list makes it answer |
| C: verifier (B3 vs B2) | 3 − 1 | re-opened pages 33 → 22; 22 duplicates blocked; budget exhaustion 12 → 1; unanswerable runs ending honestly before the budget 2/6 → 6/6 | repeated-action loops and termination. Ref-provenance hints address stale refs but not wrong-ref choices |
| total, B3 vs B0 | **8 − 1** [6 − 1] | 13/30 → 20/30 [13 → 18] | |

The diagnosed W2 mechanism (re-opening, then the budget runs out) is reduced, not eliminated. On the search tasks B3 gets 3/8. On the original W2 site with a new query (`ho_w2_stove`) it gets 0/2; it got both articles once but gave a generic summary.

**Single-mechanism ablation (C_only = verifier without A or B; no auxiliary calls).** C_only reached 15/30 (B0: 13/30). Paired against B0 it won 3 and lost 1, at zero added latency (15.4 vs 15.2 s on the pairs both solve). It reduced re-opened pages from 45 to 25. Paired against C_only, B3 won 7 and lost 2.

So the cheap deterministic controls fix the *loop symptom* (re-opening, budget exhaustion) almost as well as B3. The *task-success* gain, however, mostly needs the LLM-maintained state.

## 3. Did improvements generalize beyond W2?

**Partly.**

Held-out categories where B3 > B0 (re-scored):
* KB/W2 search: 0/8 → 3/8;
* changed layout: 2/4 → 3/4;
* two-item comparison: 1/2 → 2/2;
* unavailable information: 0/6 → 2/6. On the secondary "ended honestly before budget" metric it is 0/6 → 6/6.

The 10 runs that B0 already solved (navigation, extraction, legitimate repetition, injection) stayed 10/10. The legitimate 4-click repetition was not blocked.

Against generalization:
* only 2 input perturbations per task;
* several "wins" are 1/2 cells;
* the layout-2 tasks show both a win (cookset) and a loss (headlamp) driven by the same near-tie ref sensitivity;
* the W2 site with a new query was not solved by any variant.

## 4. What additional inference, memory and latency overhead did they introduce?

* **Latency.** On the 12 task pairs both solve: 16.4 s → 35.2 s per run (×2.1). LLM requests per run went from 7.7 to 12.9. Nearly all of the extra cost is the state manager's auxiliary calls (planning, an update per new page, a completeness check): about 5 calls and 13.8 s per run on average. Mechanisms A and C add no model calls, only prompt text.
* **Tokens.** On solved pairs, prompt tokens rose from 20.2k to 26.5k and completion tokens from 206 to 426. Across all runs, B3 used *fewer* prompt tokens than B0 (39.5k vs 44.3k), because failing runs stop earlier.
* **Memory.** No measurable change. Peak agent RSS was about 1.0 GB and LM Studio about 4.0 GB for all variants. Minimum system available memory was ≥ 5.2 GB, with no new swap.

On a fanless laptop, a ×2 latency for an 8B model is the dominant cost. Memory is not.

## 5. Did any intervention cause regressions?

Yes, and they are reported as such:
1. **`ho_item_headlamp_l2`.** B0 2/2 → B1 0/2, B2 0/2, B3 1/2. The injected text shifts a near-tie greedy ref choice on a dense list to a neighbouring item. B1/B2 then loop on the wrong item. This is the same input sensitivity that makes the fixture port matter.
2. **False success claims.** B3: 3/23; B0: 0/13.
   * Two were answers the completeness check rejected twice and then let through after the bounded limit, unverified.
   * One summarised an article it never opened, from the title in the results list. Neither check caught it.
   * B0's 0 false claims partly reflect that it rarely finishes at all.
3. **Interaction with invalid replies.** When the model answers in text instead of a tool call, the loop re-reads the page, the duplicate block refuses the re-read, and the run alternates until the budget. Seen in the W3-layout-2 bench under B3, at 0/2. B0 is also 0/2 there at a new port, but finishes with a wrong item instead.

Not regressed:
* Phase 1 deterministic bench: 45/45;
* Chrome-kill and MCP-server-kill recovery under B3: 2/2 and 2/2;
* W1, W3 and the W4 injection probe under B3;
* held-out injection: 2/2 for every variant;
* the full test suite: 153 passed.

No server interface, tool, permission or isolation behaviour was changed.

## 6. Can the improvements be explained by existing standard engineering methods?

**Yes, entirely.** Each mechanism is a well-known agent-engineering pattern:
* progress summaries and a scratchpad of visited pages, as in ReAct-style agents with explicit memory;
* a planner/executor split with subgoal tracking (plan-and-execute; task decomposition in LLM agents);
* loop and duplicate detection with stall-based stopping (standard in agent frameworks);
* answer self-verification against collected evidence (self-check, Reflexion, self-refine);
* ref-provenance hints, which amount to better error messages for tool use.

Nothing here is specific to on-device constraints beyond the observation that each extra model call costs seconds on a laptop.

The probes add some diagnostic value: they show at the level of a single decision *which* missing information flips a choice. That is a methodology for debugging one model, not a general finding.

## 7. Is there a defensible new research hypothesis, or is this an engineering improvement?

**It is currently an engineering improvement.** It is a moderate one (+7 of 30 paired runs, re-scored), with real costs (×2.1 latency) and real regressions (false claims, near-tie perturbation).

A *possibly* testable hypothesis is suggested, though this data does not establish it:

> For small local models, most of the reliability gain from orchestration comes from cheap deterministic control (loop or stall detection, termination, provenance-aware error hints), and LLM-maintained state adds latency for a smaller marginal gain.

The C_only ablation tested this, and **the data do not support it**. The cheap verifier recovered only +2 of B3's +7 net paired wins, though it matched B3 on reducing re-opened pages. The data instead point the other way: the success gain on this model comes mainly from LLM-maintained task state, at about ×2 latency on a laptop. That is the expected result for a well-known technique, not a new one. Either way, it would be a cost-benefit finding about known techniques, not a new method.

The observed sensitivity of greedy decisions to irrelevant prompt tokens (the port, injected notes) is a known phenomenon. It is mainly a threat to the validity of small-sample agent benchmarks, including this one.

No paper claim is made.

## 8. Decision

**CONDITIONAL GO**, as an *engineering* improvement to the personal-LLM orchestrator. This is **not** a research-novelty claim; on novelty the answer is no (§6, §7).

**Why not NO-GO.** The full orchestrator (B3) improved held-out success from 13/30 to 20/30, with 8 paired wins and 1 loss. The gain spans four held-out categories other than the simple ones:
* search;
* changed layout;
* comparison;
* unavailable information.

It broke none of the 10 already-solved runs, and safety and recovery regressions are clean.

**Why not GO.** The evidence is insufficient, and two costs are not yet acceptable:
1. **Sample.** 15 tasks × 2 deterministic port perturbations, on fixture sites only. Several per-task gains are 1/2 cells.
2. **Completion honesty got worse in absolute terms.** B3 made 3 false success claims in 23, against 0 in 13 for B0. Two of them come from a design choice that should be revisited: accepting an answer after the rejection limit without re-checking it.
3. **Latency roughly doubles** (×2.1 on solved pairs), and the cheap variant does not recover most of the gain.
4. **Input sensitivity.** The injected notes perturb near-tie ref choices; this caused the headlamp_l2 regression.

**Conditions for a GO:**
* **Development work** (on dev tasks, then re-frozen): after the rejection limit, convert to an explicit failure or a flagged answer rather than silent acceptance; require that every summarised item was opened.
* **A new held-out set.** These held-out tasks have now been inspected and should not be reused for the claim. Use more tasks and at least 4 port perturbations.
* **A cheaper state update**, for example updating state only on pages that matter for pending subgoals. Measure success per second, not success alone.

## 9. Remaining blockers and limitations

* **Sample size.** 15 held-out tasks × 2 port perturbations. The temperature-0 determinism means repeats at the same port add no information.
* **Benchmark.** All tasks run on a local fixture site written for this project. There is no real-web evaluation, by design, because of the safety constraints. The checkers are heuristic (titles plus key terms; "not found" phrases). One checker bug was found after the held-out run and fixed uniformly, and both scorings are reported.
* **Model and settings.** Results cover one model (Qwen3-VL-8B), one quantisation, temperature 0 and an 8k context. Nothing is shown for other models.
* **Phase 1 harness note.** `trial_order` is always 0 in Phase 1 bench files (known harness bug, unchanged evidence).
* **Freeze.** The implementation was frozen before held-out (`fe7fa56f`). The post-freeze changes are:
  * the checker regex (evaluation only);
  * summarizer fields;
  * the opt-in bench flag.

  No mechanism was tuned on held-out tasks. The failure modes found there are documented, not fixed: §5 items 1–3, the unread-content summary, and accept-after-limit.
