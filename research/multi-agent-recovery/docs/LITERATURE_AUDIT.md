# Prior-art audit: dependency-aware selective recovery in multi-agent LLM workflows

Audit date: 2026-12-28. Question: "Can finding the root-cause step, then re-executing only it and its downstream dependents, restore task correctness without restarting the whole workflow?"

## 0. Verdict

**The method is already published, and the question has largely been answered "yes, when the faulty step is known and dependencies are recorded".** One arXiv paper calls it "a well-established pattern in distributed systems" (Agent-Kernel), another implements DAG impact propagation plus affected-only recomputation (REVISE), and at least five public student repositories (Oct-Dec 2026; four identify as UC San Diego CSE 291A projects) run nearly this exact experiment. What remains is empirical and conditional, mainly recovery under *imperfect* localization.

### How to read the evidence labels

- **[FT]** full text fetched; relevant sections searched/read, not read cover to cover.
- **[ABS]** arXiv abstract page opened only.
- **[README]** repository README opened. Not peer reviewed; numbers are self-reported and were not reproduced.
- **[SEARCH]** seen only in search results; not opened.

arXiv entries are preprints unless a venue is given. Dates are the arXiv citation dates. No results were reproduced.

## 1. Closest prior art (area D, recovery)

| Work | Evidence | What it does | Headline numbers | Overlap |
|---|---|---|---|---|
| **REVISE: Validity-Guided Recovery for Online Revisions in Agent Workflows**, Qi et al., 2026-09, https://arxiv.org/abs/2609.00643 | FT | Intersects a change with recorded data/control dependencies, propagates impact through the executed DAG, recomputes only the affected region; falls back to suffix/full restart if provenance is incomplete; revalidates before commit | 15,939 executions all match the full-restart oracle; LangGraph model calls -56.0% vs restart, -43.6% vs dynamic suffix; repository replay only -12.94% recomputation vs suffix, end-to-end latency change not significant | **DIRECT** (mechanism); trigger is a user revision, not a diagnosed fault |
| **fork() for Agents: Agent Kernel**, Chadha & Banerjee, 2026-11, https://arxiv.org/abs/2611.31727 | FT | "Sub-Graph Recovery": resets the failed node and its transitive descendants, preserves completed siblings | 14,434 runs; 100% recovery within budget 3 vs 55% whole-trajectory replay; ~10x faster than adapted Sherlock | **DIRECT** (mechanism); trigger is a raised exception, mainly transient crashes |
| **Dependency-Guided Rollback Repair for Memory-Augmented Agents**, Wang et al., 2026-08, https://arxiv.org/abs/2608.10502 | FT | Typed provenance graph from faulty memory to actions; trace downstream, keep independently supported items, selectively replay | 150 cases: 85.3% recovery vs 77.3% LLM-judge repair, 41.8% fewer LLM calls; but recurrence 26.6% vs 12.1% | **DIRECT** (mechanism); memory agents, faults diagnosed upstream |
| **Atomic Task Graph**, Zhang et al., 2026-07, https://arxiv.org/abs/2607.01942 | FT | Explicit DAG; on failure, localizes the error source from graph history and repairs only the affected region | Steps -18% to -25% vs PoG on ALFWorld/WebShop/ScienceWorld | **DIRECT** (localize + affected-only repair); not evaluated as a multi-agent handoff system |
| **EDGAR**, Yang et al., 2026-12, https://arxiv.org/abs/2612.05065 | FT | Verifier diagnoses; dependency closure gives rollback scope; learned controller picks continue / rollback / restart / reflective restart | See ablation note below | **DIRECT**; restores a chronological prefix, not a closure, in stateful environments |
| **BRIDGE**, Su et al., 2026-10, https://arxiv.org/abs/2610.17805 | FT | Selective handoff repair over a provenance graph, gated by estimated benefit vs harm; verify-before-commit | Up to +12.3 pp on SILO-BENCH, +11.1 on TeamBench; +2.0% tokens at best; 69.8% F1 on 562 MAST traces; 87.5% of unselected repairs change nothing | **DIRECT** for handoff detection+repair; repairs *before* downstream release, so it does not study post-propagation re-execution |
| **Repair or Resample? (SymTrace/SymFail)**, Luan et al., 2026-08, https://arxiv.org/abs/2608.25920 | FT | Event graph, replays prefix from log, regenerates downstream of an anchor; symptom-driven intervention | 536 annotated natural failures; unguided rerun repairs 6.90%, guided single intervention 20.15% | **DIRECT**; downstream regeneration, no persistent-side-effect evaluation |
| **ReCore: Repair the Core, Not the Symptom**, Song et al., 2026-07, https://arxiv.org/abs/2607.01767 | FT | Picks a compact connected core of a failed planning graph to repair | Recovery 0.625, 1,389 vs 10,333 tokens per successful repair (full plan); exact root recall 0.43-0.76 by model | **DIRECT/PARTIAL**; mainly synthetic call graphs, includes an oracle region |
| **Minimal Repair Family Recovery (GCJR)**, Li et al., 2026-08, https://arxiv.org/abs/2608.29228 | ABS | Slices the dependency graph; replay verifies minimal *sets* of repairs | 1.000 family exact match; replay calls -55.1% vs exhaustive; LLM pilot only 24 cases | PARTIAL; shows a single root cause can be the wrong target |
| **DART**, Yang et al., 2026-05, https://arxiv.org/abs/2605.23311 | ABS | Localizes failed instance, certifies whether a local restore is valid given committed downstream work, else blocks | All evaluated commitment-sensitive cases recovered | **DIRECT** for local recovery with committed consumers |
| **Sherlock**, Ro et al., 2025-11, https://arxiv.org/abs/2511.00330 | ABS | Selective verification with speculative execution; roll back to last verified output on failure | +18.3% accuracy vs no verification; up to -48.7% time | **DIRECT** for verifier-triggered DAG rollback |
| **ALAS**, Geng & Chang, 2025-11, https://arxiv.org/abs/2511.03094 | ABS | Versioned execution log plus localized repair of the minimal affected region; idempotency keys, compensation | 83.7% success, -60% tokens on job-shop scheduling | **DIRECT** (localized repair) for planning/scheduling |
| **DoVer**, Ma et al., 2025-12, https://arxiv.org/abs/2512.06749 | ABS | Hypothesizes the fault, intervenes, replays | Flips 18-28% of failed trials (GAIA/AssistantBench), 49% on GSMPlus/AG2 | PARTIAL; end-to-end diagnosis to recovery, not closure-scoped |
| **AgentDebugX**, Zhu et al., 2026-07, https://arxiv.org/abs/2607.18754 | ABS | Detect, Attribute, Recover, Rerun loop | 28.8% exact agent+step; repairs 13/73 GAIA failures in one rerun | PARTIAL |
| **Conformal Agent Error Attribution**, Feng et al., 2026-05 (listed by ICML 2026), https://arxiv.org/abs/2605.06788 | FT | Predicts a contiguous set containing the decisive error; rolls back to its first step | GSM8K variants: LF success 0.77/0.68/0.75 vs top-1 0.76/0.67/0.71, within one SD | **PARTIAL, important**: already links localization uncertainty to rollback scope; linear suffix, not DAG |
| **AgentRewind**, Zhuang et al., 2026-08, https://arxiv.org/abs/2608.14380 | ABS | Aligned checkpoints of context and environment | Improves success over baselines (no figure in abstract) | PARTIAL |
| **Rollback-Induced Reflection**, Yu et al., 2026-09, https://arxiv.org/abs/2609.18304 | ABS | Chooses rollback boundary and what knowledge survives | Consistent average gains, no figure in abstract | PARTIAL |
| **CoAgent**, Lyu et al., 2026-06, https://arxiv.org/abs/2606.15376 | ABS | Concurrency control on shared live state with agentic repair and compensation | Not extracted | PARTIAL (shared state) |
| **AgentGit**, Li et al., 2025-11, https://arxiv.org/abs/2511.00628 | ABS | Commit/revert/branch on LangGraph | Less redundant computation | PARTIAL |
| **DenoiseFlow**, Yan et al., 2026-02, https://arxiv.org/abs/2603.00532 | ABS | Influence-based root-cause localization, targeted recovery | 83.3% average accuracy, cost -40% to -56% | PARTIAL; reasoning/code/QA |
| **SpecLM**, Mao et al., 2026-11, https://arxiv.org/abs/2612.30721 | ABS | Propagates deltas to downstream agents to merge, instead of rolling back | 1.75-2.5x speedup with four agents | PARTIAL; delta merge is an alternative to re-execution |

**EDGAR ablation: a warning.** With memory and verifier held fixed, its "dependency replay" scope is about equal to "retry latest" and "whole restart" on ALFWorld/WebShop/CronQ (90.3/29.3/78.3 vs 90.4/31.4/78.6 vs 91.4/28.8/79.1). On four ToolMaze columns it matches retry-latest (44.5/43.1/48.2/44.6 vs 44.5/43.5/48.3/44.8) and beats restart (42.4/30.9/46.8/34.2). Closure scope is therefore not automatically a success-rate gain over plain local retry.

### Public repositories running nearly this experiment

All opened as [README]; the first also had its LaTeX report searched. In every one where the README is explicit, **the fault location is supplied to the recovery method**.

| Repository | Setup | Self-reported result |
|---|---|---|
| https://github.com/liule66/selective-recovery-mas (CSE 291A; created 2026-10-28) | 4 templates incl. payments/email; dev/held-out split; restart, suffix, message closure, fact closure, memoized replay, delta | 304 held-out faulty runs: restart 100% correct at cost 1.00; message closure 99.7% at 0.65; memoized 100% at 0.56; delta 100% at 0.44; no recovery 36.8% |
| https://github.com/krishnasharma7/agent-state-recovery (CSE 291A) | 3 domains, 7 agents, shared board, faults incl. dropped notes | 1,188 faulted runs: full reset 98.9%, selective + replay check 98.6%, 31% fewer calls; without the check, up to 2.6% missed damage and dropped-note correctness as low as 33% |
| https://github.com/Yitang233/agent-rewind (CSE 291A) | Read-hash verification, 4 workloads, Qwen2.5-7B **local** | 4.7 of 24 steps rerun vs 12.2 suffix and 22.5 restart; audits detected 8/15 faults vs 15/15 always-verify |
| https://github.com/Srivatsan6923/cone-fault-recovery | Dependency cone + early stop + effect reconciliation, Qwen2.5-7B **local** | 708 faulted runs: 100% correct for CONE *and* for checkpoint+saga; restart without effect handling 8% |
| https://github.com/avimehta30/Failure-Propagation-and-Recovery-in-Multi-Agent-Systems (CSE 291A) | Researcher-planner-executor, 8 tickets | Selective 161/204 vs restart 157/204 (p = 0.54), 0.49x tokens; restart added 55 repeated sends, selective 0 |
| https://github.com/UtkarshRjn/MAS-selective-recovery | MBPP, WorkBench, UndoBench | Safe completions of 156: claim rerun 139/141, suffix 137/141, restart 122/129 (two models). README says faults are "flagged"; oracle vs detected not stated |
| https://github.com/HahhaNa/multiagent-failure-prop-recov | AgentDojo; interventional commit gate that localizes and rolls back; selective recovery with probing | README lists an offline-detector study; I did not extract results |

These are not archival publications, but they remove any claim to be first to run the comparison, and they show what a small-budget version finds: large cost savings, near-equal correctness, and side-effect handling mattering more than scope.

## 2. Transactions, rollback, side effects (area D continued)

| Work | Evidence | Contribution | Overlap |
|---|---|---|---|
| SagaLLM, Chang & Geng, 2025, PVLDB 18, https://arxiv.org/abs/2503.11951 | ABS | Saga transactions, dependency analysis, compensation for multi-agent planning | PARTIAL |
| Atomix, Mohammadi et al., 2026-02, https://arxiv.org/abs/2602.14849 | ABS | Progress-aware transactions; gates irreversible effects | PARTIAL; effect-layer baseline |
| Mnemosyne, Chang et al., 2026-06, https://arxiv.org/abs/2607.00269 | ABS | Deterministic admission, dependency-safe compensation; local repair edits nearly 10x fewer operations than global recompute | PARTIAL |
| Robust Agent Compensation, Perera et al., 2026-05, https://arxiv.org/abs/2605.03409 | ABS | Log-based compensation; 1.5-8x or more better latency and tokens than LLM-based recovery | PARTIAL |
| STRATUS, Chen et al., 2025-05, https://arxiv.org/abs/2506.02009 | ABS | Transactional No-Regression for SRE agents; at least 1.5x success | BACKGROUND |
| GoEX, Patil et al., 2024-04, https://arxiv.org/abs/2404.06921 | ABS | Undo and damage confinement | BACKGROUND |
| When Tool Calls Succeed but Workflows Fail, Trofimov & Novikov, 2026-09, https://arxiv.org/abs/2609.15397 | ABS | Eight external-effect anomalies; limits of black-box tools over 98,291 MCP tools | PARTIAL |
| Agent Recovery Gone Wrong, same first authors, 2026-11, https://arxiv.org/abs/2611.31554 | ABS | AppWorld: est. 24.6% of confirmed partial executions are followed by harmful recovery | PARTIAL; naturally occurring harm |
| Safe to Resume?, Wu et al., 2026-08, https://arxiv.org/abs/2608.29381 | ABS | Five rollback failure modes, including double payment | PARTIAL |
| Resume Means Resume, Khan, 2026-08, https://arxiv.org/abs/2608.03836 | ABS | LangGraph is at-least-once across crashes | BACKGROUND |
| Exercised, Rarely Recovered, Hapuarachchi, 2026-11, https://arxiv.org/abs/2611.27090 | ABS | Only 19 of 128 public recovery reports describe full recovery | BACKGROUND; motivation |
| Crab, Wu et al., 2026-04, https://arxiv.org/abs/2604.28138 | ABS | OS-aware sandbox checkpoints; recovery correctness 8% to 100% | BACKGROUND |
| Planarian, Guo et al., 2026-09, https://arxiv.org/abs/2609.35366 | ABS | Snapshot/rollback/fork over local and remote state | BACKGROUND |
| Repeating Work Can Lower Energy, Panigrahy et al., 2026-11, https://arxiv.org/abs/2611.10315 | ABS | Restart 22% lower energy per success after early failures; continuing 24% lower after late ones | PARTIAL; selective is not always cheaper |
| LangGraph time travel docs, https://docs.langchain.com/oss/python/langgraph/use-time-travel | SEARCH | Nodes after the checkpoint re-execute, including API calls | BACKGROUND; practical suffix baseline |

## 3. Failure taxonomy and attribution (area A)

Accuracies below use different splits, models and ground-truth settings, so they are not a leaderboard.

| Work | Evidence | Reported localization |
|---|---|---|
| MAST, Cemri et al., 2025-03, https://arxiv.org/abs/2503.13657 | ABS | Taxonomy: 14 modes, 3 categories, 1600+ traces, kappa 0.88 |
| Who&When, Zhang et al., 2025-04, https://arxiv.org/abs/2505.00212 | ABS | Best agent 53.5%, best step **14.2%** |
| TRAIL, Deshpande et al., 2025-05, https://arxiv.org/abs/2505.08638 | ABS | Best model 11% on 148 traces |
| AgenTracer, Zhang et al., 2025-09 (ICLR 2026), https://arxiv.org/abs/2509.03312 | FT | Up to 18.18% better than large proprietary models; feedback gives +4.8-14.2% task gains |
| AgentDebug, Zhu et al., 2025-09, https://arxiv.org/abs/2509.25370 | ABS | +17% step accuracy vs strongest baseline; up to 26% relative task gain |
| TraceElephant, Chen et al., 2026-04, https://arxiv.org/abs/2604.22708 | FT | Full traces improve step accuracy 76% relative to output-only |
| Adaptive Influence Graphs, Bakish et al., 2026-08, https://arxiv.org/abs/2608.24361 | FT | Step **55.2%** (algorithm-generated) but **29.3%** (hand-crafted); 64.0% within one step |
| CoLFA, Luo et al., 2026-11, https://arxiv.org/abs/2611.14980 | ABS+FT | Best exact step accuracy in its five settings, up to 97.6% fewer tokens. Abstract and HTML versions report different setting counts |
| BLADE, Guo et al., 2026-10, https://arxiv.org/abs/2610.18780 | ABS | Audits handoffs; +2.2-11.1 pp step vs all-at-once on 1,228 runs |
| RecordRoute, Duan et al., 2026-11, https://arxiv.org/abs/2611.33022 | ABS | 77.47% pooled *joint mode-diagnosis* accuracy with actor/step fixed; not step accuracy |
| Causal Agent Replay, Shah, 2026-06, https://arxiv.org/abs/2606.08275 | ABS | Interventional attribution; validated on synthetic causal models |
| OAT, Yeh et al., 2026-07, https://arxiv.org/abs/2607.12747 | ABS | Unsupervised; +20% / +7% F1, 200-5000x faster |
| ASCon https://arxiv.org/abs/2608.10646; DuoTrace https://arxiv.org/abs/2608.29646 | ABS | Step detection +10.63%; step attribution +7.7% |
| Dependable Long-Horizon LLM Agents, Wang et al., 2026-11, https://arxiv.org/abs/2611.13254 | ABS | In 37 of 88 Who&When runs the fault entered *before* the labelled decisive step; own-state restore would have sufficed in 35 of 95 |

Implication: exact localization on natural traces is still well below what oracle-based recovery studies assume. The last row also means that "decisive step" labels may be the wrong seed for a downstream closure.

## 4. Detection and handoff verification (area B)

| Work | Evidence | Finding | Overlap |
|---|---|---|---|
| Hallucination Snowball, Singh & Pawar, 2026-06, https://arxiv.org/abs/2608.14588 | ABS | 346 injections: boundary gates cut survival 58.4% to 16.2%; end checking gains only 2.3 pp | **DIRECT** to handoff vs final verification |
| Signed but Not Safe, Chen & Zhu, 2026-11, https://arxiv.org/abs/2611.07483 | ABS | Same trajectories: deterministic verifier caught 78.7% of violations vs 59.0% for LLM checker; preregistered | **DIRECT** to deterministic vs LLM checks |
| Maat, Elina, 2026-09, https://arxiv.org/abs/2609.34017 | ABS | Deterministic handoff contracts, 522 trials; hand review found 37% of halts were false alarms | **DIRECT** |
| Repairing Upstream Faults in Staged Pipelines, Bu & Peng, 2026-09, https://arxiv.org/abs/2609.32802 | ABS | Giving the next agent the original task more than doubles Qwen3-14B accuracy under fault; output-only inspector does not help | PARTIAL; one-line baseline |
| What Survives Preregistered Testing in Handoffs?, Chen & Zhu, 2026-12, https://arxiv.org/abs/2612.04274 | ABS | 8,000+ workflows: no handoff-interface effect replicated across task sets; single agent cheapest and never dominated | **Threat to the premise** |
| C2-FAIC https://aclanthology.org/2026.realm-1.89/; DEFER https://arxiv.org/abs/2610.07657 | SEARCH | Contract ledger; deterministic gates before an LLM panel | PARTIAL |

The planned verification comparison is therefore mostly replication.

## 5. Error propagation (area C)

| Work | Evidence | Finding | Overlap |
|---|---|---|---|
| MAS-FIRE, Jia et al., 2026-02, https://arxiv.org/abs/2602.19843 | ABS | 15 fault types; closed-loop designs neutralize over 40% of faults that collapse linear workflows | DIRECT to injection study |
| When Messages Go Wrong, Zhou et al., 2026-10, https://arxiv.org/abs/2610.15459 | ABS | 29,000+ executions; success 53.0% flat vs 3.3% sequential and 3.2% hierarchical | DIRECT to handoff faults/topology |
| REPA / ErrPropBench-10, Yu et al., 2026-11, https://arxiv.org/abs/2611.31063 | ABS | Predicts propagation (Spearman 0.84); guides targeted RAG recovery | DIRECT to propagation |
| AgentCheck, Mazumder et al., 2026-07, https://arxiv.org/abs/2607.11098 | ABS | Record, inject, replay; retry fixes timeouts, not stale data | PARTIAL |
| AgentFaultBench, Gupta, 2026-11, https://arxiv.org/abs/2611.20711 | ABS | State-verified tool-fault recovery; advice often does not help | PARTIAL |

I did not find a dedicated study isolating shared-state *inconsistency* followed by selective recovery on standard benchmarks. CoAgent and the agent-state-recovery repository come closest.

## 6. MyPCBench and computer use

- **MyPCBench**, Jang et al., 2026-06, https://arxiv.org/abs/2606.16748 [FT]: 184 tasks, 17 simulated web apps; best model fully solves 55.4%. Uses a QEMU/KVM Ubuntu VM in Docker (4 vCPU, 8 GB) and an **LLM-as-judge rubric**, not deterministic state checking. That grader is a poor fit for claims about exact state restoration.
- **OS-RecoveryEval / "Latent Failure, Distant Repair"**, Hu et al., 2026-10, https://arxiv.org/abs/2610.27645 [FT]: **the natural MyPCBench recovery extension already exists.** 619 natural failures over all 184 tasks, 2,250 takeover states, three hint tiers separating detection, localization and repair. Recovered states: 102 unaided, 145 told an error exists, 226 told where. Even with location, most states stay unrepaired. Single-agent takeover; does not test dependency-scoped re-execution.
- **ReTrace / Lost in Recovery**, Bang et al., 2026-10, https://arxiv.org/abs/2610.27954 [ABS]: transition-consistent recovery for computer-use agents.

Any MyPCBench-based plan must position itself against OS-RecoveryEval first.

## 7. Classical equivalents (area E)

| Work | Evidence | Equivalence |
|---|---|---|
| **RETRO: Intrusion Recovery Using Selective Re-execution**, Kim et al., OSDI 2010, https://people.csail.mit.edu/nickolai/papers/kim-retro.pdf | Opened (abstract/introduction) | **Same algorithm**: dependency graph, undo the bad action, re-execute only affected legitimate actions, predicates for semantic early stop, compensation for external effects |
| **Self-Healing Workflow Systems under Attacks**, Yu, Liu, Zang, ICDCS 2004, https://pure.psu.edu/en/publications/self-healing-workflow-systems-under-attacks/ | SEARCH (page blocked) | **Same problem in workflows**: trace damage from a reported malicious task through data and control dependencies, then repair |
| Recovery from Malicious Transactions, https://s2.ist.psu.edu/paper/1167.pdf | SEARCH | Selective undo of bad and affected transactions |
| Build Systems a la Carte, Mokhov et al., ICFP 2018, https://www.microsoft.com/en-us/research/publication/build-systems-la-carte | SEARCH | Minimal rebuild; early cutoff |
| Kepler provenance / smart re-run, Altintas et al., 2006, https://rd.springer.com/content/pdf/10.1007/11890850_14.pdf | SEARCH | Reuse intermediate results on workflow re-run |
| Spark RDD lineage, Dryad, Erlang rest_for_one | Seen only as cited inside Agent-Kernel | Recompute lost partitions / failed vertices and dependents |
| Temporal event history, https://docs.temporal.io/encyclopedia/event-history.md | SEARCH | Durable replay; recovers crashes, not recorded-but-wrong results |

What LLMs add: outputs are stochastic, text rarely matches exactly (which weakens early cutoff), reads through long contexts create undeclared dependencies, and faults are semantic rather than signalled.

## 8. The five closest works and what each leaves open

1. **REVISE.** Leaves open: faults rather than revisions. The changed item is known, so there is no detection or localization error, and effects are still staged.
2. **Agent-Kernel (SGR).** Leaves open: silent semantic errors, where descendants have already completed on bad input; external effects. Both are stated limitations.
3. **Dependency-guided rollback repair.** Leaves open: multi-agent handoffs, diagnosis (explicitly out of scope), irreversible effects, and sensitivity to missing provenance edges (named as a limitation, not measured in the parts I read).
4. **EDGAR.** Leaves open: multi-agent shared state and external effects; how success varies with diagnosis error. It does run diagnosis and scope selection end to end, so "nobody has closed the loop" is false.
5. **liule66/selective-recovery-mas** (unreviewed). Leaves open: localization (oracle supplied), one workflow shape, one hosted model, synthetic templates, one fault per run.

Close behind: Conformal Attribution (uncertainty-aware but linear rollback), DART (commitment-aware local restore), BRIDGE (pre-release handoff repair), SymTrace (natural failures).

## 9. Baselines that must be included

1. Full restart, with **and without** idempotency/effect guards. An unguarded restart is a straw man: CONE's restart scores 8% from duplicate payments, while checkpoint+saga scores 100%.
2. Suffix replay from the faulty step (LangGraph-style). This is the real competitor, not restart.
3. **Memoized replay with input hashing and early cutoff** (build-system style). Strongest simple baseline; needs no explicit closure computation.
4. Local retry of the last or flagged step (ties dependency replay in EDGAR's ablation).
5. Declared-DAG descendant reset (Agent-Kernel SGR) and REVISE-style recovery with conservative fallback.
6. Conformal or top-k set rollback, for imperfect localization.
7. Always-verify / handoff gates that prevent propagation, plus re-grounding with the original task.
8. Single agent with full context at equal token budget.
9. Oracle location + oracle dependencies; oracle location + inferred dependencies; predicted location + oracle dependencies.
10. Random and "restart from first step" localizers as floors, and best-of-n resampling at matched cost.

## 10. Candidate residual gaps

Probabilities are my subjective estimate that no public work already answers the item as stated. They are not measured, and search coverage is incomplete.

| Gap | P(open) | Reason for doubt |
|---|---|---|
| G1. Localization-error to recovery curve on DAGs: vary the seed error (miss, too late, too early, wrong branch) and find where selective loses to suffix or restart, at matched cost | **55%** | Conformal rollback covers the linear case; EDGAR learns scope; OS-RecoveryEval varies hints. Two targeted searches found no such DAG study |
| G2. DAG-structured uncertainty sets: re-execute the union closure of a calibrated candidate set, with a restart threshold | **45%** | Natural next step from conformal attribution + REVISE; likely being worked on |
| G3. Missing/implicit dependency edges (long-context reads, omissions, shared state) as the cause of silent incorrect reuse, measured against counterfactual ground truth | **35%** | agent-state-recovery measures missed damage; liule66 measures precision/recall by granularity; REVISE falls back conservatively |
| G4. Closed-loop detection, localization and selective recovery on *natural* multi-agent failures with deterministic persistent-state grading | **40%** | SymTrace has natural failures; DoVer and AgentDebugX close the loop; the combination with state and effects appears missing |
| G5. Multi-agent selective recovery on MyPCBench specifically | **65%** open, **low value** | Benchmark port; expensive VM, LLM-judge grading, OS-RecoveryEval adjacent |
| G6. Recovery with irreversible effects already emitted | **20%** | Atomix, RAC, DART, CONE, liule66, agent-rewind |
| G7. Selective recovery saves tokens at equal correctness given an oracle fault | **<3%** | Answered repeatedly |
| G8. Handoff vs final, deterministic vs LLM verification | **10%** | Snowball, Signed but Not Safe, Maat |

G1 is the best small-budget target. It is falsifiable, needs no VM, and a negative answer ("at realistic 15-55% step accuracy, suffix or restart wins") is still informative. It is an empirical characterization, not a new method.

## 11. Novelty verdict on the method

**Taint/dependency-closure selective re-execution is not novel, as an algorithm or as an application to LLM agents.** The algorithm dates at least to workflow attack recovery (2004) and RETRO (2010). LLM-agent versions appeared repeatedly in 2025-2026. Adding hashes, early cutoff, conservative fallback, compensation or idempotency keys is also covered. Presenting it as the contribution should be a NO-GO. A study of *when it fails under realistic diagnosis* is a CONDITIONAL GO, provided it beats or explains memoized replay and guarded suffix replay.

## 12. Limits of this audit

- About 25 web searches, not a systematic review; paywalled work, non-English work and OpenReview submissions were not separately searched.
- Most papers were checked at abstract level. "Leaves open" statements for FT entries come from targeted section searches and could miss appendix experiments.
- Citation graphs were not followed for REVISE, Agent-Kernel or Conformal Attribution. Do this before committing to G1 or G2.
- READMEs may change; student projects may become papers.
- Read in full before writing any novelty claim: REVISE, EDGAR, Conformal Attribution, SymTrace, DART.

## Follow-up: misdiagnosis and early cutoff

Added 2026-12-28. Finding under test (from the coordinator's CPU simulation, not checked here): memoized replay with early cutoff nearly always fails when an *ancestor* of the true root is blamed (5%, vs 100% suffix and 96% full closure), and a proposed "probe" policy treats an unchanged re-execution as evidence against the diagnosis and moves to the next suspect.

Reading depth: method and relevant result sections of the six named papers, plus REFLECT, were read or keyword-searched in full text; long appendices were not read line by line. For the two named repositories, the liule66 LaTeX report's design section was read and the krishnasharma7 README was searched; the latter's PDF report was not opened. Ten searches were run.

### Answers

| Claim | Verdict | Confidence |
|---|---|---|
| (a) Recovery success as a function of localization error | **Partly published** | High that partial results exist; moderate (~65%) that a DAG curve by error direction and recovery policy is new |
| (b) Early cutoff / memoization fails under misdiagnosis | **Not found** | Moderate (~75%) that it is unreported; but it follows almost directly from the definition of early cutoff |
| (c) Unchanged re-execution refutes a diagnosis; move to next suspect | **Partly published; the general loop is published** | High (~90%) for the loop; moderate (~60%) that the specific "output unchanged" trigger inside selective recovery is new |

### (a) Evidence

- **REFLECT**, Lin et al., https://arxiv.org/abs/2606.09071 [FT]. Closest. "Intervening at a deliberately wrong step (mean distance 2.6) drops accuracy to 46.2% while adherence stays high (60.3%), confirming that the localization target, not the act of intervention itself, drives correction." The correct hint scores 78.7% (119 WTQ examples). This is one wrong-step condition on a linear trace, not a curve, and does not compare recovery scopes. It also reports 88% correction when the plan is within 3 steps and followed.
- **Conformal Agent Error Attribution**, https://arxiv.org/abs/2605.06788 [FT]. Reports success, *coverage* ("the fraction of tasks where the state is rolled back at least to the decisive error") and cost per method. It does not stratify success by error size, and is linear.
- **CUADebug**, Zhang et al., https://arxiv.org/abs/2608.02643 [FT]. Predicted vs human-oracle root cause in continual re-rollout: 21.53% (machine) and 25.69% (their method) vs 29.17% (oracle) task success. Two or three points, not a curve.
- **ReplayRCA**, Canale & Soulis, https://arxiv.org/abs/2610.41025 [FT, searched]. "Forcing a strong model to intervene at the last step costs it 17.1 points"; a random-step baseline scores -0.6 causal repair.
- **REVISE** varies *provenance* quality, not diagnosis: recomputation ratios "of 50.0%, 81.7%, and 100% under complete, half, and unknown provenance".
- **DART** audits whether the failed instance is correctly identified and abstains if it is not unique; I found no success-vs-error result. **EDGAR**, **SymTrace**: none found. SymTrace's replay-fidelity audit uses the human-annotated target.
- **liule66** and **krishnasharma7**: every recovery method receives the true fault. The former: "Every recovery method is told the faulty unit".

### (b) Evidence

No source found states this. The nearest passages:

- **liule66** report (https://github.com/liule66/selective-recovery-mas): "During redo a unit is re-executed if it is the faulty one or if a recorded hash differs ... This is memoization with early cutoff, as in build systems, and it is sound in the sense that a reused result was computed from inputs equal to its current ones." That soundness is relative to inputs; the consequence of naming the wrong unit is not discussed.
- Same report, on source faults: "re-running the researcher repeats it, and its output agrees with the inputs a verifier checks it against." This is the same mechanism (re-execution reproduces the bad value) from a different cause.
- **krishnasharma7** shows a different under-invalidation failure: a silently dropped note, fixed by a replay check. The blamed item is still correct.

A reviewer may call (b) obvious: if nothing changes at the blamed node, a minimal rebuild does nothing. Its value is as a measured warning about a strong baseline, not as a theorem.

### (c) Evidence

- **DoVer**, https://arxiv.org/abs/2512.06749 [FT]: "If the failure resolves, the hypothesis is supported; if it persists despite faithful intervention, the hypothesis is refuted. This process enables an iterative cycle of hypothesis generation and validation." REFLECT's authors say DoVer does not feed this back: "if an intervention fails, the hypothesis is labeled Refuted, but no re-localization occurs."
- **REFLECT** [FT] closes that loop: "on failure, it relocalizes on the best candidate trace and continues to the next round." It also tries *earlier* steps around the suspect "Because localization may be off by one or two steps". This is the main threat to the probe claim.
- **CausalFlow**, Bonagiri, Borkar et al., https://arxiv.org/abs/2605.25338 [FT, searched]: intervenes on candidate steps, re-executes what follows, and gives no responsibility to a step that no intervention can rescue.
- **Causal Agent Replay**, https://arxiv.org/abs/2606.08275 [FT]: `do_resample` re-draws a step "from the unchanged policy" to measure its causal sensitivity. It warns that "an early irrelevant step shows an effect too, because it re-rolls the genuinely pivotal step downstream".
- **HahhaNa/multiagent-failure-prop-recov**, https://github.com/HahhaNa/multiagent-failure-prop-recov (design document and code opened): "a flagged write is localized by binary search over the fork index and repaired by rolling back to its source". This is causal bisection by re-execution in a multi-agent pipeline. Its separate "sequential probing" tests which *downstream* artifacts depend on a *known* fault.
- **GCJR**, https://arxiv.org/abs/2608.29228 [FT, searched]: replays graph-constrained candidate repairs, memoizes requests, keeps those that succeed.
- **AgentDebugX** bisects by re-reading the trace, not by re-execution.
- **FAMAS** (spectrum analysis over repeated replays), https://arxiv.org/abs/2509.13782 [SEARCH], and **Thought-ICS** (localize, backtrack, resample, repeat), https://arxiv.org/abs/2602.02416 [SEARCH; described inside REFLECT].
- **Classical:** decision-theoretic troubleshooting (Heckerman, Breese, Rommelse), https://www.microsoft.com/en-us/research/publication/decision-theoretic-troubleshooting/ [SEARCH]: repair a component, observe, update beliefs, move to the next by probability/cost ratio. The Breese and Heckerman follow-up, https://arxiv.org/pdf/1302.3563 [opened, first pages], says: "we can repair a component and then observe the behavior of the device to infer likely faults". The probe order (descendants, ancestors, rest) should be compared with this ordering.

**What remains distinct.** The published loops judge a suspect by the *task outcome* after replaying the whole suffix, usually with a verifier or known answer. The probe uses a *local* signal, whether the suspect's own output changed, which is available before any downstream work and needs no verifier. I did not find that used to trigger re-diagnosis within dependency-scoped recovery.

### Validity threats to test before claiming the finding

1. **Determinism.** The ancestor failure needs the innocent step to reproduce its output exactly. liule66 reports the opposite in practice: a fresh plan "states even its unaffected steps in new words", so hash cutoff does not fire. The 5% figure may shrink with sampling, or with free-text outputs.
2. **False refutation.** A truly faulty step with a systematic error (bad source, model misconception) repeats the same wrong output. The probe would then clear the guilty step. SymTrace reproduces 80.78% of failures per execution under controlled replay, so this is not rare. Report the probe's false-refutation rate against fault persistence.
3. **False confirmation.** With stochastic outputs, an innocent step can change and stop the probe early. "Some outcome changes" is weaker than "the outcome becomes correct".
4. **Trivial fix as a baseline.** Forcing re-execution of the blamed root's full closure already gives 96% in the simulation. The probe must win on cost at equal success, including against "cutoff fired at the root, so fall back to closure or suffix".
5. **Side effects.** Each probe of an effectful step can duplicate an effect.

### Revised estimates (these supersede section 10 for G1)

- G1 (localization-error curve on DAGs): P(open) **50%**, down from 55%, because REFLECT already has a wrong-step condition.
- "Early cutoff is brittle to ancestor blame" as an empirical warning: P(open) **75%**, modest significance alone.
- "Probe" as a method: P(open) **30%** as stated broadly; **55-60%** if narrowed to a verifier-free, local-output refutation signal for dependency-scoped recovery. REFLECT, DoVer and an unchanged-root fallback must be baselines.
