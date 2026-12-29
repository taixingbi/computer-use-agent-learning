# Literature check: cross-agent semantic failure detection and constraint verification

Checked 2026-12-29, about 20 searches. Not a systematic review. arXiv items are preprints unless a venue is given; nothing was reproduced.
Read depth: **FT** = PDF downloaded and keyword-searched, relevant passages read (not cover to cover). **ABS** = abstract page. **SNIP** = search result only.

## Bottom line

- The broad idea is taken. Global-task verification, compiled constraints, provenance-based localisation and constraint loss at handoffs each have direct 2026 prior work.
- What may be left is a measurement: on natural failures, step by step, how much does cross-agent state add over (1) the original request given to the same verifier and (2) a deterministic joint checker? I found no paper reporting that three-way comparison.
- The strongest prior result points towards a NO-GO for a method claim: giving the inspector the original problem does most of the work (2609.32802).

## Closest works

| Work | What it does | Shared with our idea | Leaves open | Depth |
|---|---|---|---|---|
| Seeing the Facts Is Not Enough, https://arxiv.org/abs/2609.32802 | Same inspector with output only, whole chain, or original problem, on a faulted 4-agent chain. Qwen3-14B: 0.208 without inspector, no change with output only, 0.817 with the problem. Whole chain adds 0.025-0.104; the problem adds 0.271-0.550 | **Direct local vs global verifier ablation** | One planted fault, maths, inspector at the end of the chain, accuracy rather than detection recall/false alarms; no joint constraints or state | FT |
| MAS-ProVe, https://arxiv.org/abs/2602.03053 | Process verification over 6 MAS frameworks and 4 context strategies. Step-only is comparable to, sometimes better than, full history; no consistent gain from verification | Context given to a step verifier in a MAS | Context means trajectory history, not user constraints; reasoning benchmarks and GAIA | FT |
| VeriMAP, https://arxiv.org/abs/2510.17109 (EACL 2026) | Planner writes per-subtask checks in Python and natural language, which "distill global context into local checks" | Formalised checks after each agent step | No detection of constraints the planner itself omits, as far as I saw | FT |
| Signed but Not Safe, https://arxiv.org/abs/2611.07483 | Orchestrator extracts each requirement as quote + predicate; code verifies the merged decision. Verifier catches 78.7% vs 59.0% for LLM checker; oracle manifest removes the remaining unsafe commits | Requirement ledger, executable checks, cross-branch requirements | Checks the merger's decision, not every step; synthetic tasks, mostly attacks | FT |
| What Survives Preregistered Testing in Handoffs?, https://arxiv.org/abs/2612.04274 | 8,000+ workflows with requirements that are locally valid but jointly violated. No visibility, reread or form effect replicated; defines "extendability" (a feasible completion exists) | Joint constraints, request visibility, feasibility notion | Varies agents' and merger's context, not a step verifier's | FT |
| Global Coherence, https://arxiv.org/abs/2610.02036 | Theory and ten studies of "every agent right, team wrong". TeamBench shared budget overspent 5/5; 4/5 with live count shown; 0/5 when the harness owns the budget | Joint violations, stale state, provenance | Very small runs (n=5 per arm here); enforcement, not LLM verifier recall | FT |
| When Local Guarantees Do Not Compose, https://arxiv.org/abs/2611.39149 | Three planners share one budget. Sequential runs break a limit in 20.7% of feasible budgeted requests; joint cost check plus certification prevents it | Joint budget across components | Structured components, not constraints lost in messages | FT |
| BRIDGE, https://arxiv.org/abs/2610.17805 (in earlier audit) | Provenance graph of messages, observations and contract obligations; repairs before release. Graph 75.6% vs flat checklist 68.9% success | **Provenance ablation at handoffs** | Reports task success, not detection against a global-request LLM verifier | FT |
| C2-FAIC, Lost in the Handoff, https://aclanthology.org/2026.realm-1.89/ | Contract ledger held outside agent context, checked at each handoff. Reminders keep only 53% of required routing markers | Constraint loss and handoff gate | Marker/privacy/instruction retention, not joint semantic constraints | ABS |
| When "Must" Becomes "Maybe", https://arxiv.org/abs/2608.24569 | Blocker deactivation 97.2% after multihop compression; restoring the text cuts forbidden action from 85.2% to 0.0% | Measures constraint weakening, and that endpoints can hide it | Safety blockers; not detectability by verifier type | ABS |
| Governance at the Boundary, https://arxiv.org/abs/2608.16055 | 626 episodes: discovered facts dropped at handoffs 0% single loop, 56% pipeline, 85% orchestrator (32B); 3-6% for gpt-4.1-mini | Measured loss in delegation; strong model dependence | Facts found by agents, not the user's constraints; no local/global verifier comparison | FT |
| CHIEF, https://arxiv.org/abs/2602.23701 | Dependency graph plus synthesised subtask oracles, backtracking to the root cause; its example is a stated constraint ignored by a web agent | Dependency-based localisation of constraint violations | Post hoc; graph and oracles are LLM-made | FT |
| VerifyMAS, https://arxiv.org/abs/2605.17467 | Tests failure hypotheses against the full trajectory because local logs miss global failures | Global vs local argument | Post hoc attribution, trained verifier | ABS |
| Meta-Agent, https://arxiv.org/abs/2605.25233 | Checks each output against a contract before release; attributes to local, upstream or structural cause | Nearly the proposed online system | Contracts built by the same system; no constraint-loss measurement found | FT |
| HiMAP-Travel, https://arxiv.org/abs/2603.04750 | Shared monitor checks budget, uniqueness and mode before each commit; executors reject infeasible sub-goals | Cross-agent state, online joint check, infeasibility | Trained policy, hand-coded constraints, one domain | FT |
| TAPE, https://arxiv.org/abs/2602.19633 | Defines dead-end states under budgets; solver chooses a feasible path and re-plans on mismatch | Early infeasibility | Single agent | FT |
| TravelPlanner + SMT, https://arxiv.org/abs/2404.11891 (NAACL 2025) | LLM formalises the request; solver reaches 93.9% and returns the unsatisfiable core | Constraint formalisation, infeasibility | Whole-request solving, not per agent step | ABS |
| TeamBench, https://arxiv.org/abs/2605.07073 | Verifiers approve 49% of grader-failing submissions; removing the verifier raises mean partial score | Warns against LLM verifiers | Mostly final certification | ABS |

## Other areas

**Failure shares.** MAST (https://arxiv.org/abs/2503.13657, FT): system design 44.2%, inter-agent misalignment 32.3%, task verification 23.5% in the main taxonomy figure. Other figures in the same PDF use other samples (inter-agent 31.41% and 36.9%). Strict loss modes are small: information withholding 0.8%, loss of conversation history 2.8%, ignored other agent's input 1.9%. "Disobey task specification" is 11.8% and may hide some constraint loss. Who&When (https://arxiv.org/abs/2505.00212, ABS): the abstract gives accuracy (53.5% agent, 14.2% step), no such share. I found no share for its successors.

**Guards and runtime enforcement (all ABS).** AgentSpec https://arxiv.org/abs/2503.18666; GuardAgent https://arxiv.org/abs/2406.09187; ShieldAgent https://arxiv.org/abs/2503.22738; VeriGuard https://arxiv.org/abs/2510.05156; Agent-C (SMT temporal constraints during generation) https://arxiv.org/abs/2512.23738. Checking actions against rules at runtime is mature.

**Policy or instructions to code (all ABS).** ToolGuard https://arxiv.org/abs/2507.16459; Z3 policy checks on tau-bench https://arxiv.org/abs/2603.20449; NOMOS https://arxiv.org/abs/2610.11030 (violations 66.3% to 2.6% airline); ContextCov https://arxiv.org/abs/2603.00822. Warnings: VerifierBench https://arxiv.org/abs/2610.28679 (generated verifiers often reject valid solutions); the survey https://arxiv.org/abs/2608.14590 calls specification the bottleneck.

**Step-level process verification (ABS).** AgentProcessBench https://arxiv.org/abs/2603.14465; ToolPRMBench https://arxiv.org/abs/2601.12294; MASRubric (pre-broadcast audit of messages; +2.83 points at best on maths) https://arxiv.org/abs/2602.23258.

**Stale shared state.** Verified concurrency anomalies https://arxiv.org/abs/2606.17182 (ABS) formalises stale generation. Version checks are a deterministic baseline.

**Computer use.** The group page lists MyPCBench, Odysseys, iOSWorld and CUAWright; I saw no title there on multi-agent verification. CUA verifiers judge trajectories: Universal Verifier/CUAVerifierBench https://arxiv.org/abs/2604.06240; AgentHorizon https://arxiv.org/abs/2610.11050 (best judge 80.9% balanced accuracy); VeriCUA https://arxiv.org/abs/2610.40578 (all ABS).

**Classical equivalent of early infeasibility.** Maggi, Westergaard, Montali, van der Aalst, "Runtime Verification of LTL-Based Declarative Process Models" (RV 2011), https://www.vdaalst.com/publications/p677.pdf (SNIP): detects conflicting constraints immediately in running process instances.

## Baselines to include

1. Same LLM verifier, output only, each step.
2. **Same LLM verifier plus the original request, each step.** The baseline to beat.
3. Same plus the full message history (separates more text from structured state).
4. **Deterministic checks on true shared state**: joint budget, time order, IDs, versions. Report hand-written and LLM-extracted constraints separately, plus an oracle-constraint ceiling.
5. Requirement ledger checked at handoffs (C2-FAIC / signed-manifest style) and planner-written checks (VeriMAP style).
6. No verifier, but the original request passed to every specialist (re-grounding).
7. Single agent with the whole request at matched tokens; final-state-only check.
8. For localisation: all-at-once LLM, first failing check, and a dependency-graph method (CHIEF or BRIDGE style).

## Claim verdicts

| Claim | Verdict | Confidence | Closest paper |
|---|---|---|---|
| (a) Global task context beats local-context step verification | **Partly taken; core effect published.** Open: checks after every step, natural failures, detection recall and false alarms, multi-constraint tasks. MAS-ProVe shows more history alone does not reliably help | High on the core effect; medium on the open part | 2609.32802 |
| (b) User constraints as executable checks after each agent step | **Taken** as a method | High | VeriMAP; Signed but Not Safe; HiMAP-Travel |
| (c) Cross-agent state, provenance or dependencies to localise root cause | **Taken** | High | CHIEF; BRIDGE; BLADE https://arxiv.org/abs/2610.18780 (ABS) |
| (d) Share of failures invisible to local verification because the constraint was lost in delegation | **Partly taken.** Loss rates are measured; the share of failures that a local verifier cannot see was not found | Medium | Governance at the Boundary; "Must" Becomes "Maybe" |
| (e) Early infeasibility detection in LLM multi-agent workflows | **Partly taken.** Pieces exist (infeasible sub-goal rejection, dead ends, unsat cores). A solver check of remaining satisfiability after each agent step, with constraints passed by message, was not found | Medium-low: two or three targeted searches, and the idea is classical | HiMAP-Travel; TAPE |

## Implications

- Do not claim a method. (d), with (a) as a controlled comparison, is the best remaining question, and it is empirical.
- By construction, a verifier that never sees a lost constraint cannot detect it. Showing only that is trivial. Report how often it happens naturally, and what remains after baseline 2.
- "Multi-agent-specific" needs a gain over baselines 2 and 4 together. If deterministic checks on shared state close the gap, this matches the stated NO-GO condition.
- Expect strong model dependence: handoff loss was 56-85% on a 32B model and 3-6% on a stronger one. A small-model-only result will be challenged.
- Report injected and natural failures separately; much of the closest work injects or plants faults.

## Limits

Citation graphs were not followed, and OpenReview and paywalled work were not searched separately. "Not found" means not found in these searches. Read 2609.32802, 2612.04274, 2611.07483 and 2610.02036 in full before making any novelty claim.
