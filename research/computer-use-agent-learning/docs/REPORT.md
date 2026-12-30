# Single-agent computer use: failure analysis and post-training opportunities

**Decision: NO-GO for post-training now.** The frozen gap test (G1) failed: the two models do not share one dominant cause of failure across families. The study is also incomplete: Qwen's runs of the cheap fixes and all learning-signal samples are missing. This is therefore "no trainable gap was established", not "no gap exists".

All tasks are simulated and generated for this study. **None is a MyPCBench or other official benchmark result.** No model was trained.

## 1. Setup
Two local 4-bit models (`google/gemma-4-e4b`, `qwen/qwen3-vl-8b`) each act alone on eight held-out task families (calendar, mail, shop, bookings, ledger, to-dos, files, contacts). Code grades the final state. Rules were frozen before any held-out run (`PROTOCOL.md`). Arms:

- **B0** original agent. **B1** careful instructions. **B2** conditions listed first. **B3** written state. **B4** demonstrations. **B5** lessons from failures. **B6** read-only SQL.
- **O1** all needed facts given. **DEC** facts given, one reply listing the actions. **O2** correct actions given.

## 2. What ran

| Block | Gemma | Qwen |
|---|---|---|
| Held-out B0 | 24/24 tasks | 15 of 24 |
| O1, O2, DEC, B1 | 24/24 each | 16 of 24 each |
| B2 | 24/24 | 6 of 24 |
| B3-B6 | 24/24 each | not run |
| Repeated samples (G3), RETRY, Gemma with reasoning on (THINK), browser version | not run | not run |

The server was shared with another project, about 50 minutes were lost to a queue error of ours, and Gemma was slower than planned. Qwen's process ended on a server timeout at 02:07; one B0 run (`h_reschedule`) is missing. The run order was changed on time grounds before any held-out Qwen run (deviation D1). No seed set was completed by every main arm in both models, so the protocol's "reported set" does not exist. Each model is reported on its own tasks and nothing is pooled.

## 3. Baseline and arms (tasks solved)

| Arm | Gemma (24) | Difference to B0, points [95% interval] | Qwen |
|---|---|---|---|
| B0 | 4 | | 5/15 |
| O1 facts given | 11 | +29 [0, 58] | 7/16 |
| DEC facts, one reply | 14 | +42 [13, 75] | 5/16 |
| O2 actions given | 20 | +67 [33, 96] | 14/16 |
| B1 instructions | 6 | +8 [-8, 29] | 6/16 |
| B2 conditions listed | 9 | +21 [0, 46] | 3/6 |
| B3 written state | 4 | 0 [-13, 13] | - |
| B4 demonstrations | 5 | +4 [0, 17] | - |
| B5 failure lessons | 6 | +8 [0, 29] | - |
| B6 SQL | 4 | 0 [-13, 13] | - |

| B0 detail | Gemma | Qwen |
|---|---|---|
| Single conditions met | 69% | 75% |
| Tool calls rejected | 64/222 | 24/134 |
| Turns per task | 9.0 | 9.1 |
| Prompt / completion tokens per task | 19,550 / 816 | 25,126 / 1,230 |
| Said "done" with a wrong result | 17 of 20 failures | 9 of 10 failures |

Two arms were barely used as intended by Gemma: a state block appeared in 6 of 242 B3 turns, and SQL was used in 2 of 24 B6 runs. Their null results say little about explicit state or SQL.

## 4. Per family (B0 / O1 / DEC / O2)

| Family | Gemma (of 3) | Qwen (of 2) |
|---|---|---|
| Hotel choice | 3 / 3 / 3 / 3 | 2 / 2 / 1 / 2 |
| Repair visit | 0 / 3 / 3 / 3 | 2 / 1 / 1 / 2 |
| Conference trip | 0 / 0 / 0 / 3 | 1 / 0 / 1 / 2 |
| Team dinner | 0 / 0 / 3 / 3 | 0 / 1 / 1 / 2 |
| Invoices | 0 / 0 / 2 / 3 | 0 / 1 / 0 / 2 |
| Reschedule | 0 / 2 / 2 / 0 | 0 of 1 / 1 / 0 / 2 |
| Handover | 1 / 2 / 1 / 3 | 0 / 1 / 0 / 0 |
| To-do cleanup | 0 / 1 / 0 / 2 | 0 / 0 / 1 / 2 |

## 5. Failure taxonomy

**What went wrong first** (rule-based label, B0):

| Label | Gemma (20) | Qwen (10) |
|---|---|---|
| Wrong choice against a condition | 7 | 1 |
| State tracking | 6 | 2 |
| Needed record never read | 4 | 6 |
| No progress | 3 | 1 |

**Which missing piece explains it** (oracle arms; families in brackets):

| Cause | Pattern | Gemma (20) | Qwen (10) |
|---|---|---|---|
| Information | facts are enough | 6 (3) | 2 (2) |
| Acting | right plan in one reply, wrong while acting | 5 (2) | 1 (1) |
| Decision | wrong even with all facts | 5 (3) | 5 (5) |
| Execution | fails with the correct actions given | 4 (2) | 2 (1) |

Examples:
- *Decision:* Qwen (development) says a chair with 6 in stock meets an order for 8. In one conference task Gemma, given all facts, books a farther hotel although the policy prefers the closest.
- *Execution:* in all three rescheduling tasks with the correct actions given, Gemma omits the required end time, gets an error, never moves the meeting and still reports success.
- *Feedback ignored:* in all three dinner tasks Gemma repeats one rejected call (`end must be HH:MM`) until the step limit. The frozen label is "no progress".

Each oracle arm is one run per task, so single attributions are noisy; three of Gemma's one-reply plans used an unexpected JSON shape. Reading them leniently changes no count (`results/cual/sensitivity.json`).

## 6. Decision rule

| Gate | Result |
|---|---|
| G1 one shared cause, at least 30% of failures and 4 of 8 families, in both models | **Fail.** Gemma's largest is information (30%, 3 families). Decision is 50% in 5 families for Qwen but 25% in 3 for Gemma. No Gemma cause reaches 4 families |
| G2 cheap fixes close less than half of B0 to O2 | **Not testable as defined** (pooled). Gemma alone: the best, B2, closes 5 of 16 tasks (31%) |
| G3 at least 30% of development groups mixed, both models | **Not tested** |
| G4 disjoint families | Met by design |
| G5 open question | Partly: one narrow question (section 8) |

The rule says NO-GO if G1 fails. Missing Qwen runs cannot change this, because Gemma's side already fails.

**After the fact, not part of the rule:** adding "acting" and "decision" gives "still wrong with every fact supplied": 10 of 20 Gemma failures in 4 families and 6 of 10 Qwen failures in 5. This is the most plausible shared weakness. It was formed after seeing the data and mixes two problems that need different training, so it is a hypothesis for a new test, not a finding.

## 7. Learning opportunity
- **Cheap fixes** did not close Gemma's gap; listing the conditions first helped most, with an interval that touches zero. Six comparisons were made without correction.
- **Transfer:** lessons and demonstrations from other families gave Gemma +2 and +1 tasks of 24, which cannot be told from zero. This is in line with published evidence that failure lessons rarely transfer (arXiv 2610.22984).
- **Signal:** exact code grading gives a reward for every run, and partial condition scores exist. Whether repeated attempts vary enough to learn from is unknown (G3 not run).

**Proposed data and rewards, only if a later test passes:**

| Weakness | Training data | Reward |
|---|---|---|
| Decision | Generated records, conditions and a solver's answer; new families held out | All conditions met; partial score only as a diagnostic, since dense rewards can hurt transfer |
| Acting and feedback | Full episodes, including rejected calls and their repair | Final state correct; penalty for repeating a rejected call |
| Information | Episodes in which a needed record must be found | Final state correct; needed records read before the first change |
| Execution | Required arguments, formats, no false "done" | Schema-valid call. First try argument checks or constrained decoding, which need no training |

## 8. Literature and novelty
Details: `LITERATURE_BENCHMARKS.md`, `LITERATURE_LEARNING.md`; web search only, mostly preprints. Deficit-targeted reinforcement learning (TRACE), solver-derived rewards in stateful tools (VHD-Play), 8B deficit-targeted fine-tuning (EvoSynth) and oracle ladders (SANA, LifeArcBench) are published. One question appears open, with medium confidence: **does training only the decision step improve full agent episodes, checked by repeating the oracle ladder?** The nearest evidence suggests it does not.

**Benchmarks** (`BENCHMARK_COMPATIBILITY.md`): MyPCBench is a single-agent benchmark; it needs x86-64 KVM and a paid judge, so it was not run. iOSWorld fits this machine best but needs the missing iOS Simulator.

## 9. Limits
- Small samples: 24 tasks for Gemma, at most 16 for Qwen; seeds within a family are similar, so families matter more than tasks.
- One temperature-0 run per task; self-made tasks with structured tools, not screens.
- Gemma ran with its reasoning mode off. The control with it on did not run, so its decision and execution errors may partly reflect that setting.
- Instructions, state format and lessons are one version each; others might do better.
- The baseline is below 40% for both models, but on generated tasks; the rate says nothing about real use.
