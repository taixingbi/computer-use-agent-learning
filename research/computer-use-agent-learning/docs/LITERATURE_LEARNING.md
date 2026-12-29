# Prior art: post-training and continual learning for single tool-using / computer-use agents

Checked 2026-12-29. Web only, about 25 searches; not a systematic review. Most items are preprints; nothing was reproduced.
**FT** = PDF text downloaded, abstract plus keyword-selected passages and tables read (not cover to cover).

## Bottom line

- "Diagnose the deficit, then train on it with RL" is **published** (TRACE), and an 8B SFT version exists (EvoSynth).
- Solver-derived rewards in stateful tool environments, trained with GRPO, are **published** (VHD-Play, 35B MoE), including a "facts revealed" control.
- Oracle ladders for agents are **published** as diagnosis (SANA, DeR2, LifeArcBench). I found none that runs facts *and* decision oracles on one agent, then trains only the located deficit and re-runs the ladder.
- The best remaining question is a **controlled transfer test**: does decision-only training move full episodes in a small model? The nearest evidence points to little or no transfer.

## 1. Learning from experience without weight updates

| Work | Finding | New tasks? Small models? | Read |
|---|---|---|---|
| Reflexion https://arxiv.org/abs/2303.11366 | 130/134 ALFWorld tasks solved over repeated trials; a WebShop limitation is reported | Retries of the same task | FT |
| ExpeL https://arxiv.org/abs/2308.10144 | HotpotQA insights moved to FEVER: 70% vs ReAct 63% | New but related dataset; large model adapts the insights | FT |
| Agent Workflow Memory https://arxiv.org/abs/2409.07429 | Mind2Web cross-domain step success 18.6 -> 32.6-35.5, but whole-task success 1.0 -> 0.7-1.7 | New domains; GPT-4 | FT |
| Dynamic Cheatsheet https://arxiv.org/abs/2504.07952 | Smaller models (GPT-4o-mini) gain only "in limited amounts"; memory fills with flawed strategies | **Negative for small models** | FT |
| ReasoningBank https://arxiv.org/abs/2509.25140 | WebArena 40.5 -> 48.8 for one backbone; gains on cross-domain Mind2Web | New tasks; large backbones in what I read | FT |
| ACE https://arxiv.org/abs/2510.04618 | +10.6% average on agent tasks, original train/test splits | New tasks, same apps; main model is DeepSeek-V3.1 671B | FT |
| **Failure-only evolution** https://arxiv.org/abs/2610.22984 | 3 paradigms, 4 environments, backbones from Qwen3.5-4B up: failures help repair the same task, "rarely" help unseen tasks, sometimes hurt. Successful trajectories transfer much better | **Main negative result; includes 4B and 9B** | FT |
| DualPM https://arxiv.org/abs/2611.33612 | Frozen memory from another user: accuracy 72 -> 75; own memory 78 | Small cross-domain gain | FT |
| ContinualSkillBench https://arxiv.org/abs/2608.03874 | Keeping context and feedback nearly matches an explicit skill library | Weaker model reuses skills less | Abstract |

SkillWeaver (https://arxiv.org/abs/2504.06821) was skimmed; its transfer numbers are not verified.

**Reading:** a memory-only "learn from own failures" study with small models would mostly repeat 2610.22984.

## 2. RL/SFT for GUI, web and computer use

| Work | Reward / environment | Gain and split | Read |
|---|---|---|---|
| DigiRL https://arxiv.org/abs/2406.11896 | VLM evaluator, Android | 17.7 -> 67.2% | FT |
| WebRL https://arxiv.org/abs/2411.02337 | Trained outcome model, WebArena sites | Llama-3.1-8B 4.8 -> 42.4%; same five sites | FT |
| WebAgent-R1 https://arxiv.org/abs/2505.16421 | Rule-based binary outcome | Llama-3.1-8B 8.5 -> 44.8%; 647 train / 165 test tasks, same sites | FT |
| GUI-R1 https://arxiv.org/abs/2504.10458 | Rule match per action | 3K samples | FT |
| DART-GUI https://arxiv.org/abs/2509.23866 | OSWorld | 7B 42.13%, +14.61 points; train/test separation **not verified** | FT |
| UI-TARS-2 https://arxiv.org/abs/2509.02544 | Mixed verifiers and judges, PPO | OSWorld 47.5 | FT |
| OpenCUA https://arxiv.org/abs/2508.09123 | SFT on 22.6K human tasks | 72B 45.0% OSWorld-Verified; overlap with OSWorld checked | FT |
| Fara-7B https://arxiv.org/abs/2511.19663 | SFT on 145K synthetic trajectories | Live-web benchmarks, LLM judges | FT |
| OpenWebRL https://arxiv.org/abs/2606.02031 | Judge reward, live web | 4B: 67.0% Online-Mind2Web, 64.0% DeepShop | FT |
| CUA-Gym https://arxiv.org/abs/2605.25624 | **Deterministic state checks**, 32,112 tasks, 110 environments | 35B-A3B 62.1% OSWorld-Verified; also improves held-out WebArena | FT |

UI-TARS v1 (https://arxiv.org/abs/2501.12326) was not analysed. Environment scale dominates this area; a laptop-scale project cannot compete on it.

## 3. RL/SFT for stateful tool use, constraints and planning

| Work | Result | Relevance | Read |
|---|---|---|---|
| **TRACE** https://arxiv.org/abs/2604.05336 | LLM analyst contrasts failed and successful runs, names lacking capabilities, builds one synthetic environment per capability (state-hash reward), GRPO LoRA each, then a mixture. tau2: 32.9 -> 48.2 (30B-A3B); target-environment GRPO reaches 37.8. Top deficit: "structured data reasoning" | **Pre-empts deficit-targeted GRPO.** Labels are LLM judgements, not interventions. No 8B in what I read; tau2 train/test separation not found | FT |
| **EvoSynth** https://arxiv.org/abs/2612.29131 | Failure diagnosis steers synthetic data; SFT only, Qwen3-8B; +5.9 to +34.3% on four MCP benchmarks. Its capability nodes include multi-constraint disambiguation | 8B deficit targeting, two days old (v2) | FT |
| **VHD-Play** https://arxiv.org/abs/2609.27321 | Solve an optimisation problem first, then wrap it as stateful tools; GRPO on terminal reward. Five families: written-out 0.962, parameters revealed but interactive 0.231, fully interactive 0.204; after training 0.992 / 0.875 / 0.815. Gains on 8 unseen families; TravelBench 0.700 -> 0.794 | **Pre-empts solver-derived rewards.** Python was available in every form, so the gap is acting under state, not solving. 35B-A3B, one training run | FT |
| **Single-turn RLVR null** https://arxiv.org/abs/2612.11854 | Seven single-turn objectives give no gain over SFT; executing the tool loop lifts a 2B from 4.3 to 58.7% completion | Warning for decision-only training. Workshop paper, one domain | FT |
| PROVE https://arxiv.org/abs/2606.03892 | 20 stateful servers, programmatic reward, GRPO on 4B-8B; up to +6.8 on tau2 | Small-model recipe | FT |
| Terrarium https://arxiv.org/abs/2610.14860 | 275 app worlds, outcome rubrics; 8B tau2 40.7 -> 59.7, AppWorld 18.3 -> 28.0 | Multi-app training at 8B already works | FT |
| Agent World Model https://arxiv.org/abs/2602.10090 | 1,000 database-backed environments; claims out-of-distribution gains | Terrarium reports AWM-8B *below* base on tau2 (37.4) | Abstract |
| CoreCraft / ComplexConstraints https://arxiv.org/abs/2606.09118 | Rubric RL. Constraint-following training (4B, no tools) is tested on instruction benchmarks; agent transfer (tau2 Retail 68.7 -> 76.1) comes from the *agentic* environment | Constraint-to-agent transfer not tested | FT |
| Planner-R1 https://arxiv.org/abs/2509.25779 | TravelPlanner GRPO with dense rewards; 32B 56.9%. 8B on tau-bench 9.5 -> 15.1 (wide errors) while Natural Plan trip 12.9 -> 10.7 | Weak, mixed transfer | FT |
| CARL https://arxiv.org/abs/2607.04854 | Constraint-aware reward; Qwen3-8B TravelPlanner final pass 56.1 vs 45.0 for plain RL fine-tuning | Trains with **all facts given**; I found no full tool-use evaluation | FT |
| Agent-STAR https://arxiv.org/abs/2603.21972 | 7B 62.8% on TravelPlanner; overly dense reward hurts out-of-domain QA | In-domain gain can cost transfer | FT |
| PATH-GRPO https://arxiv.org/abs/2612.32529 | 90 AppWorld tasks; 4B Test-Challenge +13.2 points over GRPO | Low-data 4B/9B recipe | FT |

LogicPuzzleRL (https://arxiv.org/abs/2506.04821) transfers puzzles to maths; no agent test. ARISE (https://arxiv.org/abs/2609.35532) targets evolving capability gaps online. An Amazon Science post says maths/code-only reasoning training gave "measurable improvements on web tasks", without numbers or a held-out protocol: https://www.amazon.science/blog/a-practical-recipe-for-training-computer-use-agents-with-rl

APIGen-MT (https://arxiv.org/abs/2504.03601), RAGEN (https://arxiv.org/abs/2504.20073), ToolRL (https://arxiv.org/abs/2504.13958), AgentGym-RL (https://arxiv.org/abs/2509.08755) and SkyRL-Agent (https://arxiv.org/abs/2511.16108) were skimmed only; none appeared to address decision-only transfer.

**Training versus a code/solver tool.** R1-Code-Interpreter (https://arxiv.org/abs/2505.21668, FT) trains code use: 14B 44.1 -> 72.4% on 37 reasoning/planning tasks. For constraint problems, writing solver code *underperforms* direct answering in 15 of 24 model-dataset pairs (https://arxiv.org/abs/2505.13252, FT). I found no head-to-head of "train the decision" against "give a code/solver tool" in small multi-app agents.

## 4. Continual learning

- LifelongAgentBench https://arxiv.org/abs/2505.11942 (FT): database, OS and knowledge-graph tasks, mostly 7-8B models. Plain replay has "limited effectiveness" because of irrelevant content and context length.
- TSRL https://arxiv.org/abs/2610.17726 (FT): weight updates across ALFWorld, WebShop and ScienceWorld, 7B/32B. After WebShop training, ALFWorld goes 74.4 -> 69.3 with SFT, 74.2 with GRPO. **RL forgets little here.**
- Capability erosion https://arxiv.org/abs/2605.09315 (abstract): seen in workflow, skill, model and memory evolution.
- Memory as continual learning https://arxiv.org/abs/2604.27003 (abstract): forgetting moves to retrieval; negative transfer hits hard cases most.
- PATH-Bench https://arxiv.org/abs/2608.01149 (abstract): rankings change with task order.
- CL-Bench https://arxiv.org/abs/2606.05661 (abstract): plain in-context learning beats dedicated memory systems.
- Component routing https://arxiv.org/abs/2610.01787 (abstract): GUI agents, held-out templates; locators and lessons work better in weights, procedures and state facts in context.

## 5. Causal diagnosis

| Work | Intervention | Follow-up training? | Read |
|---|---|---|---|
| TravelPlanner https://arxiv.org/abs/2402.01622 | Two-stage vs sole-planning (all facts given), since 2024 | No | FT |
| **SANA** https://arxiv.org/abs/2606.13904 | Ideal search, plan and data-analysis tools swapped in. LakeQA all-ideal: 20.7 -> 37.0 and 56.3 -> 76.3; remainder attributed to policy | No | FT |
| **LifeArcBench** https://arxiv.org/abs/2612.26010 | Personal agents, four-rung ladder to gold source records: 13-35% -> 62-87%. Three of four models still miss 30-38 points with the records: "multi-constraint accounting" is the second bottleneck | No | FT |
| DeR2 https://arxiv.org/abs/2601.21937 | Four evidence regimes separate retrieval loss from reasoning loss | No | Abstract |
| OptionWorld https://arxiv.org/abs/2610.28491 | One model still had the key facts in its last input in 35.5% of failures; facts, reminders or rules then corrected (n=3 for facts) | No | FT |
| Reach or Solve https://arxiv.org/abs/2609.19636 | Swaps SFT/RL checkpoints mid-episode. TravelPlanner 7B: 20.0 (both SFT), 29.4 (RL solver only), 58.9 (both RL) | Analyses existing training | FT |
| CoSearch https://arxiv.org/abs/2604.17555 | Oracle retrieval shows up to +26.8% relative F1, **then the ranker is trained** with the agent | **Yes**: one-rung oracle, then training | Abstract |
| Executed-counterfactual standard https://arxiv.org/abs/2611.05650 | Failure claims need executed interventions and measured replay fidelity | No; adopt as method standard | Abstract + intro |

"Reach or Solve" matters most for design: a better solver pays off mainly on histories that already reach a solvable state. That predicts a small end-to-end gain from decision-only training if retrieval is also weak.

## Novelty table

| Idea | Status | Closest work | What is left | Confidence |
|---|---|---|---|---|
| (a) Deficit-targeted GRPO with solver-verified constraint rewards, multi-app | **Partly; both main parts published** | TRACE, VHD-Play, EvoSynth | The combination at 8B on constraints over retrieved records. Incremental alone | High |
| (b) Decision-only training transferring to full episodes | **Apparently open** as a direct test | Single-turn null; VHD-Play (tests the forms, does not train on written-out); CARL | Matched-budget comparison: decision-only vs full-episode vs code tool. Expected result is negative | Medium |
| (c) Continual learning from own failures across families, small models | **Partly** | 2610.22984 (memory, 4B+), TSRL (weights, expert data) | Weight updates from *own failures only*, with unseen-family tests. Crowded | Medium |
| (d) Causal oracle attribution as a method | **Published** | SANA, LifeArcBench, DeR2 | Facts + decision ladder, targeted training, ladder re-run | High that the method is taken; medium that the closed loop is open |

## Implications

1. Do not claim the ladder, targeted training or solver rewards as new.
2. A defensible claim is (b) closed by (d): does repairing the located deficit remove *that* rung's loss, and does it reach full episodes?
3. Mandatory baselines: a code/solver tool, simple prompting, matched full-episode GRPO, and an "all facts, still interactive" arm. Without that arm, a decision deficit is confounded with acting under state (VHD-Play).
4. If a code tool closes the gap, that supports NO-GO.

## Not verified

- Absence claims rest on keyword searches; a December 2026 preprint could be missed.
- Train/test separation in TRACE (tau2) and DART-GUI.
- Scores are not comparable across papers; peer review was not checked.
