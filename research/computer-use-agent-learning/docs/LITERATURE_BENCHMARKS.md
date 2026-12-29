# Computer-use benchmark audit (2026-12-29)

Reading depth: **F** = most of the main text, plus relevant appendix parts; **P** = PDF obtained, only targeted sections read; **A** = abstract, blog or README only. Figures are the authors' unless marked *inference*.

## 1. MyPCBench

[arXiv 2606.16748](https://arxiv.org/abs/2606.16748) (F), [repo](https://github.com/ljang0/MyPCBench) (README).

- **Single-agent?** Yes: one model, one ReAct loop per task. The paper never mentions multi-agent use.
- **Stated purpose:** testing agents "as personal assistants" on a desktop holding one coherent user identity. No training experiments.
- **Setup:** 184 tasks, 17 web apps plus LibreOffice, 68% multi-app, 100-turn cap. A single Gemini judge scores natural-language rubrics.
- **The figures we had are the June paper's and are superseded.** The README (updated 2026-07-15 after a judge-error rescore) differs:

| Model | Paper: perfect / rubric % | README: perfect / rubric % |
|---|---|---|
| Claude Opus 4.6 (best) | 55.4 / 81.8 | 58.2 / 85.1 |
| GPT-5.5 | 29.3 / 54.1 | 45.1 / 83.6 |
| Qwen3.5-35B-A3B | 7.6 / 42.5 | 7.6 / 42.4 |
| Qwen3.5-9B | 2.7 / 7.0 | 6.5 / 24.1 |

- **Failure counts (all six models, failed rubric items):** premature DONE 354, skipped required app 323, surface-error abandonment 129, partial artifact 47, invented persona data 31. The authors say these are not prevalence estimates.
- **Premature DONE is mainly a GPT pattern** (235 of 354).
- **The 9B result is largely an interface failure.** It "cannot maintain the dual computer+bash tool schema", scoring zero on 164 of 184 tasks. Without bash its rubric score was 20.2, not 7.0. It therefore has no usable failure taxonomy.
- At 7+ apps, both Qwen models score 0% perfect.

## 2. The rest of the CMU page

Odysseys, iOSWorld and CUAWright confirmed. Also listed: Odysseys2, cua-speedrun, and two learning papers (Early Experience, ICAL).

| Paper | Tasks, horizon | Grading | Reported results and limits |
|---|---|---|---|
| [Odysseys](https://github.com/ljang0/Odysseys) (F, COLM 2026) | 200 live-web tasks, 100 steps | LLM judge per rubric, kappa 0.79 | Perfect: Opus 4.6 44.5%, **Qwen3.5-9B 13.5%**, 4B 10.7%, UI-TARS-1.5-7B 1.0%. On hard tasks 9B gets 4.6%. Failure modes described only for Opus and GPT |
| [Odysseys2](https://browser-use.com/posts/odysseys2-long-horizon-web-agent-benchmark) (A) | 100 live-web, 60 min | LLM judge, **not validated against humans** | Best 47/100. Same runs, two judges: Gemini 3.7 Flash 94.9 vs 5.8. No small open models |
| [iOSWorld](https://github.com/ljang0/iosworld) (F, COLM 2026) | 133 tasks, 26 apps, 50 steps | LLM judge, kappa 0.77 | Best 51.9%. Qwen3.5-35B-A3B 12.8%; **typed per-app tools raise it to 24.8%**. About half its failures with XML input are action loops |
| [CUAWright](https://arxiv.org/abs/2610.04116) (P) | Harness, not a benchmark | n/a | Terminal-only interface; +33.2% relative partial score on OSWorld 2.0 with GPT-5.5. No small-model result found |
| [cua-speedrun](https://arxiv.org/abs/2609.40284) (P) | Subsets of 4 benchmarks | Inherited | **Found Qwen3.5 harness bugs:** dropped every tool call after the first, released modifier keys before clicking |
| [TheAgentCompany](https://arxiv.org/abs/2412.14161) (P) | Simulated company | Checkpoints, some LLM | Best 30%. Anecdotal failures, including premature completion |

Windows Agent Arena, VisualWebArena and VideoWebArena (A) were not analysed. BrowserGym: not read.

## 3. Related benchmarks

| Benchmark | Tasks, horizon | Grading | Reported limitations | Small open models |
|---|---|---|---|---|
| [OS-RecoveryEval](https://arxiv.org/abs/2610.27645) (F) | 2,250 takeover states from 619 failures on **MyPCBench's 184 tasks** | Rubric | Root causes: perception 36.1%, termination 23.5%, planning 21.2%, execution 19.1%. Unprompted error awareness 19.8-37.7%. In 67% of cross-app cases the agent never returns to the root-cause app. Recovery is 0% at depth 25 | None near 8B. Qwen3.5-35B recovers 0.35% |
| [OSWorld 2.0](https://arxiv.org/abs/2606.29537) (F) | 108 tasks, about 318 tool calls | About 88% functional, 11.5% model-judged | Best 20.6%. Dropped constraints, missed mid-task updates, guessing, skipped verification. Under 7% of budget on recovery and repair. Hidden-state phenomena worst | None near 8B |
| [OSWorld](https://arxiv.org/abs/2404.07972) (P) | 369 tasks, 101 multi-app | Deterministic scripts | 2024 GPT-4: 12.2% overall, 3.0% on the Workflow (multi-app) group. Now 83.5% (Opus 4.8, OSWorld-Verified) | Qwen3.5-9B 27.0% (StructAgent paper) |
| [WebArena](https://arxiv.org/abs/2307.13854) (P) | 812 tasks | Mostly programmatic | Early stopping, partly **caused by a prompt hint** | See section 4 |
| [Workflow-GYM](https://arxiv.org/abs/2606.11042) (P) | 338 tasks, 30-110 steps | LLM judge | Best 30.7%. Incompletion falls as success rises (r = -0.97). Stage omission and drift named, not counted | None |
| [WeaveBench](https://arxiv.org/abs/2606.09426) (P) | 114 GUI+CLI tasks | Trajectory-aware LLM judge | Best 41.2%. Of 1,735 frontier failures: reward hacking 35.2%, long-horizon discipline 30.4% (premature halt 18.0%), visual under 4% | Qwen3-VL-8B 0.9% |
| [DeskCraft](https://aclanthology.org/2026.emnlp-main.602.pdf) (P) | 538 tasks, L3 over 50 steps | Execution-based | Clarification tasks score lowest. Many failures are "**not early termination**" but long runs that drift | Qwen3.5-9B 8.7%, EvoCUA-8B 7.0%, Qwen3-VL-8B 3.2% |
| [OS-Marathon](https://arxiv.org/abs/2601.20650) (P) | 100 repetitive tasks, up to 200 steps | Field, subtask and task checks | Best 11.5% vs human 82.6%. Early stopping, skipped closing steps. Small models fail earlier, at atomic operations | OpenCUA-7B and UI-TARS-7B 0% |
| [RiskWebWorld](https://arxiv.org/abs/2604.13531) (P) | 1,513 web tasks | Exact match plus LLM judge | Specialised small GUI models fail on action format and routing | Qwen3-VL-8B 20.2%, **36.4% after GRPO** |
| [CUAErrorBench](https://arxiv.org/abs/2608.02643) (P) | 204 failed OSWorld runs | Human labels | Reasoning/control 110, perception 36, grounding 25 | n/a |

## 4. Training, continual learning and scaffolds already published

- **[StructAgent](https://arxiv.org/abs/2607.11388) (P), no training.** Explicit verified state plus a DONE auditor lifts **Qwen3.5-9B from 27.0% to 46.9%** on OSWorld-Verified. On multi-app tasks 9B goes from 17.7% to 27.5% but trails another scaffold (OS-Symphony, 32.6%). This suggests state tracking and premature DONE are partly fixable at inference time.
- **ReRail (OS-RecoveryEval paper).** SFT on 8,577 recovery trajectories takes Qwen3.5-35B-A3B from 9.2% to 24.5% on MyPCBench. Success-only SFT gives 13.8% and no recovery gain.
- **[RoTS](https://arxiv.org/abs/2605.29447) (P, ICML 2026).** Recovery-data SFT at 7B and 32B. Planning and progress-perception errors are hardest to recover from.
- **[ACuRL](https://arxiv.org/abs/2602.10356) (P).** Continual curriculum RL on UI-TARS-1.5-7B and Qwen3-VL-8B; the latter averages 22.0% to 31.7% after five environments, with no forgetting claimed.
- **[Early Experience](https://proceedings.mlr.press/v306/zhang26m.html) (P, ICML 2026; Jang is a co-author).** Reward-free self-reflection SFT. Llama-3.1-8B: TravelPlanner 17.2% to 32.2%, WebArena-Lite 4.9% to 8.5%.
- **[ICAL](https://ical-learning.github.io/) (A).** Abstracted demonstrations as memory or training data.
- **[Learning from Failure](https://arxiv.org/abs/2606.31270) (A).** Code patches: OpenCUA-72B 42.3% to 48.9%.
- **OS-Marathon.** One graph demonstration raises GPT-5 agent subtask success from 25.3% to 41.2%.

## 5. Can it run on arm64 macOS, 24 GB, no KVM?

| Benchmark | Verdict |
|---|---|
| **iOSWorld** | **Best candidate.** Native macOS and Xcode simulator. The paper says a 24 GB M4 MacBook Pro supports 4 workers. Local vLLM-style endpoint supported. Default judge is paid (OpenAI) but overridable. Memory with a local model is untested. Here Xcode 27.3 is installed but `simctl` fails (CoreSimulator missing) |
| OSWorld | Documented on Apple silicon through VMware Fusion with an Ubuntu ARM guest. Not tested; tight on memory (*inference*) |
| Odysseys | Uses the OSWorld runner, so the same route may work (*inference*). Live web, LLM judge |
| MyPCBench, OS-RecoveryEval | No practical route: x86-64 QEMU with `/dev/kvm`, 8 GB RAM per VM. Image size not re-checked |
| OSWorld 2.0 | Docker or AWS plus self-hosted sites; no macOS route seen |
| WebArena | Docker sites; arm64 support unverified |

## 6. Gaps reported by several independent benchmarks

"Independent" means different author groups. OS-RecoveryEval reuses MyPCBench tasks, so the two are not independent evidence.

| Gap | Quantified support | Caution |
|---|---|---|
| Success falls with horizon or apps | MyPCBench, OSWorld 2.0, Workflow-GYM, DeskCraft, OS-Marathon | Strongest finding, but only a symptom |
| Stopping before the work is done | MyPCBench, WeaveBench, OS-RecoveryEval; examples in OS-Marathon, TheAgentCompany | Counts dominated by **frontier** models. DeskCraft reports the opposite pattern |
| Not noticing or repairing own errors | OS-RecoveryEval, OSWorld 2.0, RoTS | Already targeted by ReRail and RoTS |
| Reasoning/control outweighs clicking | CUAErrorBench, WeaveBench | Frontier-heavy. Perception is the largest class in OS-RecoveryEval; small models also fail at atomic actions |
| Loops | iOSWorld, Workflow-GYM | Small-model evidence is one 35B model |
| Tool-format and interface failures in small models | MyPCBench, RiskWebWorld, iOSWorld | May be mistaken for reasoning deficits |

## 7. Asserted more than measured

- **Constraint reasoning.** OSWorld 2.0 says agents drop constraints, but from inspected trajectories, with no rate. No benchmark here isolates constraint reasoning in a small model.
- **State tracking as a cause.** OSWorld 2.0 labels multi-item tracking "blocked" in 60-65% of task pairs for three large models. Others infer it.
- **Planning deficits in models near 8B.** Inferred from low scores. **I found no failure taxonomy for a model of about 8B on long cross-app tasks that separates interface errors from reasoning errors.** That is not proof that none exists.
- **"Fundamental capability gaps"** (Odysseys): rests on step curves.
- **Cross-app integration.** App count is confounded with task length in most of these analyses (*inference*).

## 8. Implications (*inference*)

1. Error-recovery SFT, environment-adaptation RL and state scaffolds are occupied ground.
2. Any 8B deficit must survive a clean tool interface and a StructAgent-style state and DONE check before it counts as trainable.
3. Prefer deterministic grading: changing judge moved one Odysseys2 score by 89 points.

## 9. Not verified

The live MyPCBench leaderboard (did not load; README used); OSWorld 2.1 scores; a public OS-RecoveryEval repository (the README request returned 404). Hardware needs of benchmarks missing from section 5 were not checked.
