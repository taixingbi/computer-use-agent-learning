# Decision-making with complete information: pilot report (2026-12-30)

**Decision: NO-GO for post-training (D42).** With every fact supplied, Gemma with reasoning on decides 13 of 18 new tasks correctly and Qwen 4 of 18. The weakness is severe in Qwen but is not shared: both models fail most tasks in only one of six families (airport rides), and the frozen rule needed three. D41 stands unchanged.

All tasks are simulated and written for this study. **None is a MyPCBench task and no number is a MyPCBench result.** No model was trained. Rules, sizes and deviations: `DECISION_PROTOCOL.md`.

## 1. What ran

Six new families, modelled on types of request in the official MyPCBench list: airport ride, cancellations, groceries, project plan, gifts, bills. Each task has one correct answer, found by exhaustive search. Models: `google/gemma-4-e4b` and `qwen/qwen3-vl-8b`, both 4-bit, one loaded at a time.

| Arm | Gemma | Qwen |
|---|---|---|
| All facts, one reply (`F`, main measure) | 18 of 18 tasks | 18 of 18 |
| Facts + constraints written out (`R`) | 6 of 12 | 4 of 12 |
| Simple prompting: check every candidate (`P`) | **not run** | 12 of 12 |
| Model writes a program (`C`) | **not run** | 5 of 12 |
| Correct actions given (`O2`, oracle) | 6 of 12 | 6 of 12 |
| Repeated samples | 9 of 24 | 24 of 24 |
| Original agent (`B0`), acting with facts (`O1`), second attempts with feedback | **not run** | **not run** |

Server time was about 105 minutes instead of the planned 180, because another project shared the server. About 10 minutes were lost to an oversized probe of ours.

## 2. Results

| Tasks correct | Gemma | Qwen |
|---|---|---|
| **All facts (`F`)** | **13/18 (72%)** | **4/18 (22%)** |
| Constraints written out (`R`) | 5/6 (same tasks with `F`: 4) | 2/4 (`F`: 1) |
| Simple prompting (`P`) | - | 1/12 (`F`: 4) |
| Model-written program (`C`) | - | 1/5 (`F`: 2) |
| Correct actions given (`O2`) | 6/6 | 6/6 |

| Family, `F` | Gemma | Qwen | Both fail at least 2 of 3 |
|---|---|---|---|
| Airport ride | 1/3 | 0/3 | **yes** |
| Cancellations | 3/3 | 1/3 | no |
| Groceries | 3/3 | 1/3 | no |
| Project plan | 3/3 | 0/3 | no |
| Gifts | 1/3 | 2/3 | no |
| Bills | 2/3 | 0/3 | no |

- **Execution is not the problem here:** both models carry out the correct actions in 6 of 6 tasks.
- **Gemma's 5 errors** are lapses in applying rules it states correctly (it notes "pickup from 13:30" and picks 13:20), searches that stop early (gifts), and paying a bill twice.
- **Qwen's 14 errors:** 9 replies reach the length limit without an answer. Seven of these are repetition loops, often after a wrong calculation; two are unfinished searches, one of which (gifts) had already found the right combination. The other 5 are finished but wrong, for example 28 March to 8 April counted as 21 days, or the refund rule reversed. Without the cut-off replies Qwen has 4 of 9.
- **The program arm** mostly failed on use of the data: 3 of 5 programs looped over the records in the wrong way. Repairing that slip afterwards still gives 1 of 5, because the logic was wrong too.

## 3. Reasoning setting

- **Gemma's switch is real:** "none" gives 0 reasoning tokens; on is also the default. The earlier study ran with it off.
- **Matched comparison on 16 tasks of the earlier study, all facts given:**

| Gemma | Frozen parser | Any valid JSON layout |
|---|---|---|
| Reasoning off | 9/16 | 9/16 |
| Reasoning on | 10/16 | **13/16** |

With reasoning on, 6 of the 7 earlier failures are solved and 2 of the 9 earlier successes are lost (lenient reading, added afterwards and applied to both). This is not statistically clear (exact sign test p = 0.29), but it suggests that part of Gemma's "decision" failures in D41 came from the setting.
- **Qwen3-VL-8B has no switch:** the server log says the setting is skipped. It was asked to think step by step.

## 4. Learning signal

Four samples per task at temperature 0.7, on one task per family that the model had failed.

| | Gemma (3 tasks, 3 samples each) | Qwen (6 tasks, 4 each) |
|---|---|---|
| Tasks with both right and wrong answers | 2 of 3 | 4 of 6 |
| Never right | ride | ride |
| Samples correct | 4/9 | 10/24 |

- **Variation exists**, so a relative-reward method such as GRPO would have something to compare. Gemma's sample is incomplete, so gate G3 is not passed.
- **Greedy decoding exaggerates Qwen's weakness.** All six tasks were failures at temperature 0, yet 10 of 24 samples are right and only 2 are cut off (limit 3,000 tokens). Part of this is selection, because failed tasks tend to do better when repeated.
- **The reward agrees with the environment:** 74 of 74 decisions got the same grade when carried out. Tested shortcuts earn 0-19%.
- **It can reward bad reasoning.** Of 6 correct samples read in full, 2 were right for a wrong reason, both in bills. Among options that meet all constraints, a random pick is right 49% of the time for rides and 42% for groceries. A training reward would need more candidates per task or checks of intermediate values.
- **Feedback on failed checks was not tested.**

## 5. Decision rule

| Gate | Result |
|---|---|
| G1 shared deficiency: at most 70% in both models, and 3 families where both fail | **Fail, on both parts.** Gemma has 72%; 1 shared family |
| G2 not solved by simple prompting or model-written code | Incomplete. Qwen: neither helped. Gemma: not run |
| G3 learning signal | Incomplete. Qwen 4 of 6 mixed; Gemma too few samples; reward needs repair |
| G4 open research gap | Partly (section 6) |

G1 alone gives NO-GO. It was settled before the last block, so the missing runs cannot change it.

## 6. Literature

`LITERATURE_LEARNING.md` remains the main review. A short update (three web searches, abstracts and snippets only) found more neighbours and no direct test of "train the decision, measure the full agent":

- Constraint-verified GRPO on Qwen3-8B, including tool use: SEVerA, https://arxiv.org/abs/2603.25111
- Travel planning with constraint-gated rewards on Qwen3-4B: https://arxiv.org/abs/2612.36912
- A scheduling solver as reward for 3B models: https://arxiv.org/abs/2604.17573
- An explicit program in front of an unchanged 8B model, 43.0% to 91.2% on one domain: https://arxiv.org/abs/2610.19148
- Computer-use agents fail inconsistently, partly in deciding: https://arxiv.org/abs/2604.17849

The first three make a plain "solver reward for constraints" paper less novel. The fourth supports trying deterministic help before training. Lawrence Jang's publication list, the starting point of this line, is mainly benchmarks and environments; judged by title only, none targets decisions under complete information.

## 7. Benchmark status

MyPCBench was inspected again (commit `937ec498`, 184 tasks). It still cannot run here: it needs Linux with `/dev/kvm` and about 8 GB per virtual machine, and its default judge is a paid model. iOSWorld still lacks the iOS Simulator. No official result exists in this study.

## 8. Limits

- 18 tasks per model in the main arm, one temperature-0 run each, three per family. Gemma's 72% is close to the 70% line, and one task would move it; the family condition would still fail.
- The families differ in difficulty for reasons of our design; the rates say nothing about real use.
- Without `B0` and `O1`, this study does not separate finding facts from deciding on the new families. D41 has that comparison for other families.
- The comparison of models also compares a model with a reasoning mode to one without.
- Lenient reading, results without cut-offs and the reading of samples were added after the data were seen.
