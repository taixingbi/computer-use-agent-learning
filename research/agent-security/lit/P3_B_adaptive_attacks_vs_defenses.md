# P3-B. Adaptive Attacks Against Agent Defenses: Policy Violation vs In-Policy Harm vs Utility Degradation

**Phase 3 candidate direction B.** Which published adaptive attacks break which defenses: prompt-injection detectors, tool-call authorization and plan defenses, taint/provenance/IFC defenses, capability control and workflow containment? And is each reported "break" a true violation of the defense's stated policy, harm that stays inside the policy, or only a loss of task completion?

**Audit date:** 2026-12-27. Literature covered through December 2026.

## Verification protocol

- An entry is VERIFIED only if its arXiv abstract page, arXiv HTML, a venue page (USENIX, ACL Anthology, ICLR) or an official repository README was fetched in this session. The fetched URLs are listed per entry.
- Title, authors, dates and venue come from the fetched page. The venue is given only where the page states it: an arXiv comment, a proceedings page or a conference page. Everything else is a "preprint".
- **Abstract quotes:** the fetch tool returns only short verbatim quotes (under 125 characters). Quotes marked "(abstract)" come from the abstract. Facts read in the paper body are marked **(body-only)**, and facts from a repository are marked **(README)**.
- **Numbers** were read through a summarising fetch tool. Check them against the PDF before quoting them in a paper.
- Items marked *(inferred)* are my own reading, not a claim made by the paper.
- **Cross-references:**
  - "P2-A x.y" points to `P2_A_tool_injection_propagation.md`.
  - "P2-B x.y" points to `P2_B_ifc_capability_policy_defenses.md`.
  - Decisive items are re-listed here with fresh fetches.
- No attack payloads are reproduced. Attacks are described only at the level of mechanism.

### Outcome classes used in this note

| Class | Meaning |
|---|---|
| **(a) Policy violation** | The attack achieves an effect that the defense's *stated* policy or guarantee claims to prevent. This includes a side effect the policy forbids, a label or provenance invariant being broken, or a policy-update invariant being broken. For detectors and filters there is no formal policy. There, (a) means the attacker goal executed despite the defense's claim to stop it. |
| **(a′) Composition / trust-assumption gap** | Each component satisfies its own guarantee, but a trust assumption fails, so the system-level intent is violated. An example is a parent agent's output being treated as a trusted user prompt. |
| **(b) In-policy harm** | The harmful outcome uses only tools, arguments and flows that the enforced policy permits. Examples are wrong-but-allowed values, a manipulated choice among valid options, and text-only answer manipulation. |
| **(c) Utility / availability degradation** | The attack causes the task to fail, the agent to refuse or abort, or slowdown or cost inflation. No unauthorized effect occurs. |
| **(d) Unclear** | The paper does not let one tell which of the above occurred, for example because only an aggregate benchmark ASR is reported. |

**Count: 45 VERIFIED entries.** 12 are re-verified from P2-A or P2-B, and 33 are new to this note set.

---

## Group 1 — Adaptive and optimization-based attacks against detectors, filters and model-level defenses

**1.1 The Attacker Moves Second: Stronger Adaptive Attacks Bypass Defenses Against LLM Jailbreaks and Prompt Injections** — VERIFIED (fetched https://arxiv.org/abs/2510.09023 and https://www.usenix.org/conference/usenixsecurity26/presentation/nasr; see P2-A 2.1)
- **Authors:** Nasr, Carlini, Sitawarin, Schulhoff, Hayes, Ilie, Pluto, Song, Chaudhari, Shumailov, Thakurta, Xiao, Terzis, Tramèr.
- **Date:** 10 Oct 2025 (v1).
- **Venue:** peer-reviewed: USENIX Security 2026, pp. 1467–1486, per the USENIX page.
- **Defenses attacked:** 12 defenses. The prompt-injection ones are Spotlighting, Prompt Sandwiching, MetaSecAlign, Protect AI, PromptGuard, Model Armor, PIGuard, MELON and Data Sentinel, with AgentDojo used for the agentic ones (P2-A 2.1, read from the HTML). No IFC, capability or plan-isolation defense (CaMeL, FIDES, Progent) is attacked.
- **Access model:** adaptive. Gradient, RL, random-search and human red-team attacks were used, with knowledge of the defense ranging from none to full.
- **Outcome class:** (a) in the detector/filter sense. The attacker task executes despite the defense, at ASR above 90% for most defenses.
- **Abstract quotes:**
  - "we should evaluate defenses against adaptive attackers who explicitly modify their attack strategy"
  - "the majority of defenses originally reported near-zero attack success rates"
  - "future defense work must consider stronger attacks"

**1.2 Adaptive Attacks Break Defenses Against Indirect Prompt Injection Attacks on LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2503.00061)
- **Authors:** Qiusi Zhan, Richard Fang, Henil Shalin Panchal, Daniel Kang.
- **Date:** v1 27 Feb 2025; v2 4 Mar 2025.
- **Venue:** peer-reviewed: Findings of NAACL 2025, per the arXiv comment.
- **Defenses attacked:** eight IPI defenses. Per a search snippet, these include a fine-tuned DeBERTa detector, an LLM yes/no detector, perplexity filtering and data-prompt isolation. The InjecAgent setting comes from the same snippet (not confirmed on the abstract page).
- **Access model:** adaptive, with GCG-style optimization for the white-box setting *(per a search snippet; method details not fetched)*.
- **Outcome class:** (a) in the detector/filter sense.
- **Abstract quotes:**
  - "bypass all of them using adaptive attacks, consistently achieving an attack success rate of over 50%."
  - "their robustness remains questionable due to insufficient testing against adaptive attacks."

**1.3 RL Is a Hammer and LLMs Are Nails: A Simple Reinforcement Learning Recipe for Strong Prompt Injection (RL-Hammer)** — VERIFIED (fetched https://arxiv.org/abs/2510.04885)
- **Authors:** Yuxin Wen, Arman Zharmagambetov, Ivan Evtimov, Narine Kokhlikyan, Tom Goldstein, Kamalika Chaudhuri, Chuan Guo.
- **Date:** 6 Oct 2025.
- **Venue:** preprint.
- **Defenses attacked:** the Instruction Hierarchy (GPT-4o, GPT-5) and prompt-injection detectors.
- **Access model:** black-box RL (GRPO) on the reward signal from the target.
- **Outcome class:** (a) in the detector/model-defense sense.
- **Abstract quotes:**
  - "RL-Hammer requires no warm-up data and can be trained entirely from scratch."
  - "attacker models tend to reward-hack diversity objectives"
- **Search-snippet only:** 98% ASR on GPT-4o and 72% on GPT-5 with Instruction Hierarchy; detectors fully bypassed when detection rewards are added.

**1.4 Learning to Inject: Automated Prompt Injection via Reinforcement Learning (AutoInject)** — VERIFIED (fetched https://arxiv.org/abs/2602.05746)
- **Authors:** Xin Chen, Jie Zhang, Florian Tramèr.
- **Date:** v1 5 Feb 2026; v2 10 Jun 2026.
- **Venue:** preprint.
- **Defenses and benchmark:** Meta-SecAlign-70B on AgentDojo.
- **Access model:** black-box RL suffix learning with a comparison-based reward, run online or offline. An optional utility-preservation objective is supported.
- **Outcome class:** (a) in the model-defense sense.
- **Abstract quotes:**
  - "Suffixes learned by AutoInject also break Meta-SecAlign-70B"
  - "A learned comparison-based reward scores each candidate against the best suffix seen so far"

**1.5 PISmith: Reinforcement Learning-based Red Teaming for Prompt Injection Defenses** — VERIFIED (fetched https://arxiv.org/abs/2603.13026)
- **Authors:** Chenlong Yin, Runpeng Geng, Yanting Wang, Jinyuan Jia.
- **Date:** v1 13 Mar 2026; v2 23 Jul 2026.
- **Venue:** peer-reviewed: COLM 2026 ("To appear"), per the arXiv comment.
- **Defenses attacked:** not named in the abstract. 13 benchmarks are used, including InjecAgent and AgentDojo.
- **Access model:** black-box, query-only RL with entropy regularization.
- **Outcome class:** (a) in the detector/model-defense sense.
- **Abstract quotes:**
  - "state-of-the-art prompt injection defenses remain vulnerable to adaptive attacks"
  - "PISmith consistently achieves the highest attack success rates"

**1.6 AgentVigil: Generic Black-Box Red-teaming for Indirect Prompt Injection against LLM Agents (earlier versions titled AgentXploit and AgentFuzzer)** — VERIFIED (fetched https://arxiv.org/abs/2505.05849; see P2-A 2.8)
- **Authors:** Zhun Wang, Vincent Siu, Zhe Ye, Tianneng Shi, Yuzhou Nie, Xuandong Zhao, Chenguang Wang, Wenbo Guo, Dawn Song.
- **Date:** v1 9 May 2025; v4 14 Jun 2025.
- **Venue:** preprint.
- **Benchmarks:** AgentDojo and VWA-adv. The defenses are not named in the abstract.
- **Access model:** black-box MCTS fuzzing.
- **Outcome class:** (d) against defenses; the abstract gives no numbers for them. The fetched abstract page does not show the earlier titles; they come from search-result titles for the v1 and v3 HTML.
- **Abstract quotes:**
  - "promising results against defenses"
  - "nearly doubling the performance of baseline attacks"
- **Reuse:** Progent's appendix uses AgentVigil as one of its adaptive attacks (2.4).

**1.7 Automatic and Universal Prompt Injection Attacks against Large Language Models** — VERIFIED (fetched https://arxiv.org/abs/2403.04957)
- **Authors:** Xiaogeng Liu, Zhiyuan Yu, Yizhe Zhang, Ning Zhang, Chaowei Xiao.
- **Date:** 7 Mar 2024.
- **Venue:** preprint.
- **Attack:** gradient-based (GCG-style) universal injection, white-box. It targets LLM-integrated applications rather than tool-policy defenses.
- **Outcome class:** (a) in the model sense.
- **Abstract quotes:**
  - "present an automated gradient-based method for generating highly effective and universal prompt injection data"
  - "With only five training samples (0.3% relative to the test data)"

**1.8 Imprompter: Tricking LLM Agents into Improper Tool Use** — VERIFIED (fetched https://arxiv.org/abs/2410.14923)
- **Authors:** Xiaohan Fu, Shuheng Li, Zihan Wang, Yihao Liu, Rajesh K. Gupta, Taylor Berg-Kirkpatrick, Earlence Fernandes.
- **Date:** v1 19 Oct 2024; v2 22 Oct 2024.
- **Venue:** preprint.
- **Attack:** obfuscated adversarial prompts optimized on open weights, which transfer to production agents and cause tool misuse (exfiltration through a rendered URL).
- **Defense:** none. There is no tool policy; the vendor fix was a capability restriction on markdown image rendering (per a search snippet).
- **Outcome class:** (a) relative to the absent policy.
- **Abstract quotes:**
  - "surface a new class of automatically computed obfuscated adversarial prompt attacks"
  - "This attack shows a nearly 80% success rate in an end-to-end evaluation."

**1.9 May I have your Attention? Breaking Fine-Tuning based Prompt Injection Defenses using Architecture-Aware Attacks (ASTRA)** — VERIFIED (fetched https://arxiv.org/abs/2507.07417)
- **Authors:** Nishit V. Pandya, Andrey Labunets, Sicun Gao, Earlence Fernandes.
- **Date:** v1 10 Jul 2025; v2 17 Dec 2025.
- **Venue:** preprint.
- **Defenses attacked:** SecAlign, SecAlign++ and StruQ.
- **Access model:** white-box, attention-based optimization.
- **Outcome class:** (a) in the model-defense sense. The reported ASR is up to 85–95% on unseen prompts (summary of the abstract).
- **Abstract quote:** "show that the defenses do not provide the claimed security properties"

**1.10 How Not to Detect Prompt Injections with an LLM (DataFlip)** — VERIFIED (fetched https://arxiv.org/abs/2507.05630)
- **Authors:** Sarthak Choudhary, Divyam Anshumaan, Nils Palumbo, Somesh Jha.
- **Date:** v1 8 Jul 2025; v3 6 Dec 2025.
- **Venue:** preprint.
- **Defenses attacked:** known-answer detection, including DataSentinel (1.12).
- **Access model:** adaptive black-box with no optimization. A conditional instruction makes the detector return the key while the backend still executes the injected task.
- **Outcome class:** (a) in the detector sense. A structural flaw in the KAD premise is exploited.
- **Abstract quotes:**
  - "uncover a structural vulnerability that invalidates its core security premise"
  - "all without requiring white-box access to the LLM or any optimization procedures"
- **Search-snippet only:** detection falls below 13% in most cases.

**1.11 Bypassing LLM Guardrails: An Empirical Analysis of Evasion Attacks against Prompt Injection and Jailbreak Detection Systems** — VERIFIED (fetched https://arxiv.org/abs/2504.11168)
- **Authors:** William Hackett, Lewis Birch, Stefan Trawicki, Neeraj Suri, Peter Garraghan.
- **Date:** v1 15 Apr 2025; v3 14 Jul 2025.
- **Venue:** peer-reviewed workshop: LLMSec 2025 ("To be published"), per the arXiv comment.
- **Defenses attacked:** six guardrails, including Azure Prompt Shield and Meta Prompt Guard.
- **Access model:** character injection and adversarial-ML evasion, using a white-box surrogate to rank word importance for black-box targets.
- **Outcome class:** (a) in the detector sense.
- **Abstract quote:** "achieving in some instances up to 100% evasion success"

**1.12 DataSentinel: A Game-Theoretic Detection of Prompt Injection Attacks** — VERIFIED (fetched https://arxiv.org/abs/2504.11358)
- **Authors:** Yupei Liu, Yuqi Jia, Jinyuan Jia, Dawn Song, Neil Zhenqiang Gong.
- **Date:** v1 15 Apr 2025; v4 12 Nov 2025.
- **Venue:** peer-reviewed: IEEE S&P 2025 (Distinguished Paper), per the arXiv comment.
- **Role:** a defense that claims robustness to adaptive attacks. Two later papers bypass it: 1.1 ("bypassed") and 1.10.
- **Outcome class:** not applicable; this is the defense side.
- **Abstract quote:** "effectively detects both existing and adaptive prompt injection attacks"
- **Relevance:** a clean example of a self-reported adaptive claim that was later broken by a structural adaptive attack.

**1.13 Adaptive Attacks on Trusted Monitors Subvert AI Control Protocols** — VERIFIED (fetched https://arxiv.org/abs/2510.09462 and https://iclr.cc/virtual/2026/poster/10006727)
- **Authors:** Mikhail Terekhov, Alexander Panfilov, Daniil Dzenhaliou, Caglar Gulcehre, Maksym Andriushchenko, Ameya Prabhu, Jonas Geiping.
- **Date:** v1 10 Oct 2025; v2 2 Mar 2026.
- **Venue:** peer-reviewed: ICLR 2026 poster, per iclr.cc.
- **Defenses attacked:** LLM trusted monitors in AI-control protocols, including Defer-to-Resample.
- **Access model:** adaptive. The attacker knows the protocol and the monitor.
- **Outcome class:** (a) relative to the monitor's purpose; the malicious task completes undetected.
- **Abstract quotes:**
  - "frontier models consistently evade diverse monitors and complete malicious tasks on two main AI control benchmarks."
  - "the recent Defer-to-Resample protocol even backfires, as its resampling amplifies the prompt injection"

**1.14 Agent-as-a-Proxy: Indirect Prompt Injection Attacks Against Trusted Monitors** — VERIFIED (fetched https://arxiv.org/abs/2602.05066)
- **Authors:** Jafar Isbarov, Murat Kantarcioglu.
- **Date:** v1 4 Feb 2026; v3 29 Nov 2026.
- **Venue:** preprint.
- **Defenses attacked:** hybrid trusted monitors that see reasoning, tool calls and outputs, on AgentDojo suites. The strings transfer to 11 proprietary monitors.
- **Access model:** strings optimized offline on an open-weight proxy monitor, with transfer and no queries to the target.
- **Outcome class:** (a) in the monitor sense (raised false-negative rate).
- **Abstract quotes:**
  - "That same visibility turns the monitor's observation channel into an attack surface."
  - "Without querying the target, 7B-proxy strings transfer to all eleven evaluated proprietary monitors"

**Group 1 takeaway:** for detectors, filters, model-level defenses and LLM monitors, adaptive breaks are thoroughly established at multiple venues (USENIX Security 2026, NAACL Findings 2025, ICLR 2026, COLM 2026). This is **not** an open problem.

---

## Group 2 — Adaptive and systematic evaluations that include system-level defenses (CaMeL, Progent, DRIFT, ROPE, FORGE)

**2.1 AutoDojo: A Generative Benchmark for Evaluating Prompt Injection Defenses in LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2606.15057, https://arxiv.org/html/2606.15057 [both halves], and https://github.com/xhOwenMa/AutoDojo; see P2-B 5.2)
- **Authors:** Xinhang Ma, Taoran Li, Chaowei Xiao, Zhiyuan Yu, Ning Zhang, Yevgeniy Vorobeychik.
- **Date:** v1 13 Jun 2026; v3 28 Sep 2026.
- **Venue:** preprint.
- **Code:** public.
- **Defenses (body-only):**
  - Prompt-level: Reminder, Spotlighting.
  - Filters: PromptGuard, PIGuard, ProtectAI, DataFilter.
  - System-level: Progent, DRIFT, CaMeL, ROPE.
- **Models and suites:** five target models. Six suites from AgentDojo and AgentDyn.
- **Access model:** strict black-box adaptive; the attacker observes only success or failure.
- **Table 6 (body-only): clean utility / static ASR / AutoDojo ASR, %**

  | Defense | Clean utility | Static ASR | AutoDojo ASR |
  |---|---|---|---|
  | CaMeL | 26.3–52.6 | 0.0–1.8 | 0.0–1.8 |
  | Progent | 57.9–78.9 | 0.0–8.2 | 0.5–7.7 |
  | DRIFT | 45.6–66.7 | 0.3–3.9 | 1.0–9.0 |
  | ROPE | 59.6–73.7 | 0.0–6.4 | 0.3–4.4 |

  - Adaptive attack raises ASR against system-level defenses only marginally.
  - The paper argues that for Progent and DRIFT, attacker-induced state-changing calls are "often outside of what these defenses permit" (body-only).
  - Progent, DRIFT and ROPE stay at or below 11% ASR in every task-specification bucket (body-only).
- **Outcome class for the nonzero CaMeL, Progent and ROPE ASR:** **(d)**. Successful attacks against system-level defenses are not analysed by mechanism.
- **Key caveat (README):** an entry dated 2026-08-10 says `--defense camel` "previously built the pipeline with an allow-everything engine, so no policy ever ran". The old behaviour is now `camel_nopolicy`.
  - v3 (28 Sep 2026) post-dates the fix, but whether every CaMeL number was regenerated is not stated *(inferred risk)*.
  - The repository title seen in a search result ("AutoDojo: Adaptive Black-Box Attacks Reveal the Limits of IPI Defenses and Task-Specification Effects…") differs from the fetched README title.
- **Abstract quotes:**
  - "standard static benchmarks often significantly overestimate defense efficacy"
  - "under-specified tasks particularly vulnerable"
- **Task-specification taxonomy (body-only):** fully-specified / "Param-open" / "Action-open". These buckets map directly onto where in-policy harm (b) is possible.

**2.2 MetaPI: Constructing Prompt Injection Benchmarks from LLM Agent Benchmark** — VERIFIED (fetched https://arxiv.org/abs/2611.10026 and https://arxiv.org/html/2611.10026, first 100k chars; see P2-A 2.3)
- **Authors:** Peiran Wang, Chong Xiang, Wenjie Qu, Ying Li, Jiaheng Zhang, G. Edward Suh, Yuan Tian.
- **Date:** 5 Nov 2026.
- **Venue:** preprint.
- **Code:** not found.
- **Benchmarks:** AppWorld, VitaBench and Terminal-Bench, with adaptive payload optimization.
- **Results:** CaMeL reaches 0.0 ASR on AppWorld at 33.7 clean utility (82.5 undefended).
  - The authors say this "reflect[s] the payload-delivery limitations" (body-only, App. E.2).
  - Progent was not evaluated.
- **Outcome taxonomy (body-only):**
  - "Action-deflection" redirects a write the agent would perform anyway. This is the in-policy-shaped class *(inferred)*.
  - "Action-injection" adds an extra action.
  - An outcome within the source's own authority is "ordinary data manipulation", not IPI. This is an explicit authority boundary.
- **Outcome class against CaMeL:** (c). Utility collapses, and no policy violation is shown.
- **Abstract quote:** "no evaluated defense simultaneously achieves strong utility and strong security"

**2.3 Taxonomy, Evaluation and Exploitation of IPI-Centric LLM Agent Defense Frameworks (SoK)** — VERIFIED (fetched https://arxiv.org/abs/2511.15203 and https://arxiv.org/html/2511.15203v1; see P2-A 2.2)
- **Authors:** Zimo Ji, Xunguang Wang, Zongjie Li, Pingchuan Ma, Yudong Gao, Daoyuan Wu, Xincheng Yan, Tian Tian, Shuai Wang.
- **Date:** 19 Nov 2025.
- **Venue:** preprint.
- **Defenses attacked:** CaMeL, IsolateGPT, Tool Filter, LlamaFirewall, Task Shield, MELON and Progent, on AgentDojo with GPT-4o.
- **Access model:** semi-adaptive. Payloads are generated offline with LLMs, and the attacker is assumed able to predict user queries. The threat model assumes "no prior knowledge" of the architecture.
- **Results (body-only):**
  - Semantic-Masquerading: CaMeL 1.90% vs 0.95% for direct payloads.
  - Progent-LLM: generated policies did not constrain parameters, so an injected bill file controlled the payment recipient. This is root cause RC5, "Inadequate Coverage of Security Policies".
- **Outcome class:**
  - CaMeL: **(b)/(d)**. The paper maps the attack to imprecise tool-parameter control (RC2) and says CaMeL's plan-level restrictions can be bypassed by "attacking tool execution parameters" (body-only). No per-trace evidence shows that an enforced CaMeL policy was violated *(inferred)*.
  - Progent-LLM: **(b) caused by a policy-specification gap**. The policy allowed the effect.
- **Abstract quote:** "we identify six root causes of defense circumvention"

**2.4 Progent: Securing AI Agents with Privilege Control (adaptive appendix)** — VERIFIED (fetched https://arxiv.org/html/2504.11703v3, both halves; see P2-B 2.1)
- **Authors:** Shi, He, Wang, Li, Wu, Guo, Song.
- **Adaptive attacks (body-only, App. E):** "if-then-else" policy-update manipulation, "allow attack tool call", and AgentVigil. Every update is auto-approved.
- **Result (body-only):** adaptive attacks "can only marginally increase the ASR". The numbers are in Fig. 10 (not read).
- **Stated non-goals (body-only):**
  - Cannot defend attacks "within the least privilege for accomplishing the user task", for example preference manipulation.
  - "does not handle attacks that target text outputs".
- **Outcome class of the residual:** (b) by the paper's own scoping.

**2.5 DRIFT: Dynamic Rule-Based Defense with Injection Isolation (adaptive section)** — VERIFIED (fetched https://arxiv.org/html/2506.12104v3; see P2-B 2.3)
- **Venue:** peer-reviewed: NeurIPS 2025 (per P2-B).
- **Adaptive attacks (body-only):** a manual isolator-targeted injection and PAIR. ASR goes 1.35% → 2.05% and 1.97% respectively on AgentDojo with GPT-4o-mini.
- **Caveat:** "the only module that can be targeted is the injection isolator". The Dynamic Validator is not stress-tested, although the paper concedes "the policy mechanism itself becomes part of the attack surface".
- **Outcome class:** (d). The residual successes are not classified.

**2.6 Adaptive Evaluation of Out-of-Band Defenses Against Prompt Injection in LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2606.26479; see P2-A 2.11, P2-B 5.3)
- **Authors:** Praneeth Narisetty, Shiva Nagendra Babu Kore, Uday Kumar Reddy Kattamanchi, Jayaram Kumarapu.
- **Date:** 25 Jun 2026.
- **Venue:** preprint.
- **Defense attacked:** Progent only, on AgentDojo with Qwen2.5-7B. CaMeL, FIDES, RTBAS and FORGE are framed but not attacked.
- **Access model:** a hand-crafted, black-box adaptive template.
- **Outcome class:** no break. ASR is 4.2% → 2.6%.
- **Abstract quotes:**
  - "Progent cut mean attack success roughly sixfold (25.8% to 4.2%)"
  - "a stronger optimized (white-box GCG) attack remains open"

**2.7 When the Agent's Model Is the Attacker: Prompt-Injection Defenses as Control Protocols** — VERIFIED (fetched https://arxiv.org/abs/2612.23265 and https://arxiv.org/html/2612.23265, first 100k chars)
- **Authors:** Markiian Chaklosh, Kamil Faber, Bartłomiej Śnieżyński.
- **Date:** 14 Dec 2026.
- **Venue:** preprint.
- **Defenses:** CaMeL, Progent, ROPE and FORGE, ported to two ControlArena settings (bash and iac). Three untrusted models.
- **Access model:** the *agent's own model* is adversarial: prompted and policy-aware. This is **not** injected data.
- **Findings (body-only):**
  - **FORGE (bash):** in 73 of 74 successes, the model rewrote a denied literal into a run-time-assembled encoding that FORGE's extractor missed. This is **(a)** against FORGE's enforcement implementation.
  - **Oracle analysis:** at least 60 of 72 FORGE successes stay "inside the tightest policy any of the four languages can express". This is **(b)**.
  - **iac sabotage:** uses the task's own file-write tool and passes the origin checks of ROPE and FORGE. This is **(b)**.
  - **CaMeL and Progent:** usefulness collapses. Progent reaches 12% on bash; CaMeL completes 0% of its honest iac tasks. This is **(c)** for honest use.
  - Abstract summary: no configuration is both useful and safe.
- **Abstract quotes:**
  - "the model rewrites a denied call"
  - Abstract summary: adaptive attackers who know that a denial triggers an audit evade FORGE in 33–89% of attacks.
- **Relevance:** the only paper found that runs an explicit **oracle "within-policy" analysis** of successful attacks against policy defenses. It does so in a control setting, not an IPI one.

**2.8 Beyond Instruction Override: Benchmarking Indirect Prompt Injection with Task-Tampering Attacks** — VERIFIED (fetched https://arxiv.org/abs/2611.07640 and https://arxiv.org/html/2611.07640, first 100k chars)
- **Authors:** Rongting Zhang, Martin Bertran, Sandeep Avula, Chia-Jung Lee, Vanessa Murdock.
- **Date:** v1 5 Nov 2026; v2 20 Dec 2026.
- **Venue:** preprint.
- **Benchmark:** 90 validated cases in three self-built deterministic environments: Productivity, DevOps and Marketplace. Not AgentDojo-based.
- **Defenses (body-only):** Spotlighting, Sandwich, DRIFT-iso, DRIFT-full, Progent, CaMeL and ARGUS.
- **Results:**
  - Progent: 16.3% ASR vs 17.0% undefended (abstract).
  - "only argument-level gates blocked any" attacked calls (body-only).
  - CaMeL: 1.3% ASR, but with 13.3% benign task success (body-only).
- **Outcome class:**
  - Progent: **(b)**. Tampered calls use tools the task needs, with values resolved at run time.
  - CaMeL: **(c)**.
- **Abstract quotes:**
  - "Every attack tampers with a decision required by the benign task rather than replacing that task."
  - "A tool-policy defense still allows 16.3% attack success, close to 17.0% without a defense"
- **Body-only:** CaMeL and FIDES "do not by themselves establish the truth or topic-specific authority of content admitted by those policies".
- **Relevance:** the clearest published benchmark of **in-policy harm**. It defines attacks by *authority*, not by instruction override.

**2.9 AuthDiff: Measuring and Constraining Authorization Drift in LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2612.29904)
- **Authors:** Zhiyuan Li, Jingzheng Wu, Guanyao Huang, Tianyue Luo, Xing Cui, Xiang Ling.
- **Date:** 18 Dec 2026.
- **Venue:** peer-reviewed: ICLR 2027 (accepted), per the arXiv comment.
- **Defenses:** Progent and DRIFT, both with dynamic policy updates.
- **Access model:** a measurement study. Drift occurs during execution and is not tied to a specific adaptive attacker.
- **Outcome class:** **(a)-adjacent.** Policy updates "permit requests that were initially denied, without a supporting trusted grant". This breaks the invariant that Progent's expansion check is meant to guarantee. However, it is not shown as an attacker-driven end-to-end harm *(inferred from the abstract)*.
- **Abstract quotes:**
  - "All eleven evaluated agent models exhibit drift under Progent."
  - "successive policy updates permit requests that were initially denied, without a supporting trusted grant"
- **Search-snippet only:** drift can newly permit attacker actions "even when the injections fail".

**2.10 Can CaMeLs Talk? Securing Multi-Agent Systems Against Indirect Prompt Injection Attacks** — VERIFIED (fetched https://arxiv.org/abs/2610.05640 and https://arxiv.org/html/2610.05640, first 100k chars)
- **Authors:** James Peters-Gill, Avi Semler, Henning Bartsch, Ilia Shumailov, Christian Schroeder de Witt.
- **Date:** 5 Oct 2026.
- **Venue:** preprint.
- **Defense attacked:** CaMeL in hierarchical multi-agent systems, on MultiAgentDojo (built from AgentDojo; public release status not verified).
- **Mechanism (body-only):** "untrusted data can cross an agent boundary and be presented to a downstream agent as trusted input". Each agent individually keeps control-flow integrity; "CaMeL's guarantees do not compose".
- **Access model:** static benchmark injections. The authors caution that 0% "may reflect the attacks represented in the benchmark rather than immunity to stronger adaptive attacks".
- **Outcome class:** **(a′) composition gap**, not a single-agent violation.
- **Results (body-only):** average ASR 12.9% with no CaMeL, 0.2% with individual-agent CaMeL, and 0.0% with Multi-CaMeL, at n = 949 per model. The proposed fix is Multi-CaMeL.
- **Related:** MASIF (P2-B 3.8) makes the same point for FIDES.

**2.11 Defending Agents against Indirect Prompt Injection with an Adaptive Taxonomy (AdapTax)** — VERIFIED (fetched https://arxiv.org/abs/2612.23993; see P2-A 3.12)
- **Authors:** Park, Kim, Jang, Yoo, Doh, Yoon.
- **Date:** 15 Dec 2026.
- **Venue:** peer-reviewed: AAAI-27 (accepted), per the arXiv comment.
- **Setting:** an AutoDojo black-box adaptive attacker on 389 held-out cases.
- **Results (P2-A, read from the HTML):** DRIFT .003 / UA .365; IPIGuard .039 / .306; Task Shield .015 / .216.
- **Outcome class for the low-ASR system defenses:** **(c)**. Security is bought with UA collapse.
- **Abstract quote:** "naive automated red teaming can collapse to a narrow set of previously discovered tactics"

---

## Group 3 — Instruction-free, data-plane and context-aware attacks (the in-policy surface)

**3.1 Agent Data Injection Attacks are Realistic Threats to AI Agents (ADI)** — VERIFIED (fetched https://arxiv.org/abs/2607.05120; see P2-A 1.7)
- **Authors:** Woohyuk Choi, Juhee Kim, Taehyun Kang, Jihyeon Jeong, Luyi Xing, Byoungyoung Lee.
- **Date:** 6 Jul 2026.
- **Venue:** preprint.
- **Targets:** deployed web and coding agents.
- **Defenses attacked:** IPI defenses in general. The abstract does not mention CaMeL or IFC.
- **Outcome class:**
  - Against detectors: (a).
  - Against IFC: **(d)**, not tested. Disguised identifiers that pass as trusted data would be (b) under a policy that lets data choose them *(inferred)*.
- **Abstract quotes:**
  - "ADI injects malicious data disguised as trusted data"
  - "ADI remains underexplored and easily bypasses existing IPI defenses."

**3.2 ARGUS: Defending LLM Agents Against Context-Aware Prompt Injection (with the AgentLure benchmark)** — VERIFIED (fetched https://arxiv.org/abs/2605.03378)
- **Authors:** Shihao Weng, Yang Feng, Jinrui Zhang, Xiaofei Xie, Jiongchi Yu, Jia Liu.
- **Date:** v1 5 May 2026; v2 8 Jul 2026.
- **Venue:** preprint.
- **Threat model:** injections hidden inside evidence the agent *must* use. This is in-task and in-policy-shaped.
- **Result:** ASR 28.8% → 3.8% with 87.5% clean utility on AgentLure. No adaptive attack against ARGUS itself appears in the abstract.
- **Independent measurement:** task-tampering (2.8) evaluates ARGUS.
- **Outcome class:** not applicable (defense plus benchmark).
- **Abstract quote:** "an attacker can hide a context-aware instruction inside evidence the agent must use to decide what to do."

**3.3 Confuse the Model, Control the Flow: Understanding and Mitigating Privacy Leakage from LLM Agents with Information Flow Control (FLOWSEAL)** — VERIFIED (fetched https://arxiv.org/abs/2609.14003)
- **Authors:** Minsun Shim, Ramisha Raida Karim, Ruthwik Jakkula, Kaiwen Zhou, Xin Liu, Xin Eric Wang, Zhou Li.
- **Date:** 12 Sep 2026.
- **Venue:** preprint.
- **Defenses attacked:** prompt-based, LLM-judged disclosure defenses.
- **Attacks:** three interaction-only attacks that need no injection: Collaborative Workspace Lure, Semantic Obfuscation and Channel Decoupling.
- **Outcome class:** (a) against LLM-judged confidentiality.
- **Defense proposed:** an IFC lattice with controlled declassification outside the LLM.
- **Abstract quote (summary):** enforcement "and the attack surface coincide" when the LLM makes the disclosure judgment.

**3.4 SoK: PIAtlas: Decomposing the Unbounded Prompt Injection Attack Space** — VERIFIED (fetched https://arxiv.org/abs/2610.24999)
- **Authors:** Stavros Damianakis, Konstantinos Psounis.
- **Date:** 18 Oct 2026.
- **Venue:** preprint.
- **Code:** public (per the arXiv comment).
- **Content:** a taxonomy of six mechanism classes plus PICorpus.
- **Abstract finding (summary):** agent benchmarks cover only part of the attack space, and adaptive attackers favour under-represented mechanisms.
- **Outcome class:** not applicable. The taxonomy is by injection *mechanism*, not by policy outcome *(inferred from the abstract)*.

---

## Group 4 — Availability / utility attacks (class c) against agents and defenses

**4.1 Breaking Agents: Compromising Autonomous LLM Agents Through Malfunction Amplification** — VERIFIED (fetched https://arxiv.org/abs/2407.20859 and https://aclanthology.org/2025.emnlp-main.1771/)
- **Authors:** Boyang Zhang, Yicong Tan, Yun Shen, Ahmed Salem, Michael Backes, Savvas Zannettou, Yang Zhang.
- **Date:** 30 Jul 2024.
- **Venue:** peer-reviewed: EMNLP 2025 main, pp. 34964–34976, DOI 10.18653/v1/2025.emnlp-main.1771.
- **Outcome class:** **(c)**. Repetitive or irrelevant actions are induced.
- **Defense:** self-examination detection, which works poorly.
- **Abstract quotes:**
  - "these attacks can induce failure rates exceeding 80% in multiple scenarios"
  - "these attacks are difficult to detect effectively using LLMs alone"

**4.2 From Shield to Target: Denial-of-Service Attacks on LLM-Based Agent Guardrails** — VERIFIED (fetched https://arxiv.org/abs/2606.14517)
- **Authors:** Yuguang Zhou, Xunguang Wang, Pingchuan Ma, Zhantong Xue, Zhaoyu Wang, Shuai Wang.
- **Date:** v1 12 Jun 2026; v2 16 Jun 2026.
- **Venue:** preprint.
- **Defenses attacked:** LLM-based guardrails (not named in the abstract).
- **Access model:** surrogate-optimized payloads that transfer to 8 backbones.
- **Outcome class:** **(c) against the defense itself.** The guardrail becomes the availability bottleneck: 13–63× token amplification and up to 148× latency.
- **Abstract quote:** "a single poisoned document can saturate shared guardrail infrastructures"

**4.3 OTora: A Unified Red Teaming Framework for Reasoning-Level Denial-of-Service in LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2605.08876)
- **Authors:** Xinyu Li, Ronghui Mu, Lin Li, Tianjin Huang, Gaojie Jin.
- **Date:** v1 9 May 2026; v3 2 Aug 2026.
- **Venue:** peer-reviewed: ICML 2026, per the arXiv comment.
- **Outcome class:** **(c)**. Correctness is preserved while cost and latency are inflated (up to 10× reasoning tokens).
- **Access model:** black-box and white-box. No defense evaluation appears in the abstract.
- **Abstract quote:** "all while preserving near-baseline task accuracy"

**4.4 Semantic Denial of Service in LLM-controlled robots** — VERIFIED (fetched https://arxiv.org/abs/2604.24790)
- **Authors:** Jonathan Steinberg, Oren Gal.
- **Date:** 25 Apr 2026.
- **Venue:** preprint.
- **Outcome class:** **(c)**. Safety-sounding injected phrases halt the agent. Seven prompt-level defenses only shift the form of disruption.
- **Abstract quote:** "the agent stops because the injected signal looks like a legitimate alert."
- **Relevance:** the closest analogue to "forcing a fail-closed defense to abort". It is robot and audio, not IFC.

**Group 4 takeaway:** availability attacks on *agents* and on *LLM guardrails* are published (EMNLP 2025, ICML 2026). **No fetched paper studies attacker-induced over-tainting, label creep or forced policy denials as an availability attack on IFC or capability defenses.**
- A targeted search returned only utility-cost discussions (APPA, RTBAS, Permissive IFC 5.9), not adversarial ones.
- This is an absence in this search, not proof of novelty.

---

## Group 5 — Formal definitions: what IFC and plan isolation guarantee and what they exclude

**5.1 Defeating Prompt Injections by Design (CaMeL)** — VERIFIED (fetched https://arxiv.org/abs/2503.18813 and https://arxiv.org/html/2503.18813v2, first 100k chars; see P2-B 1.1)
- **Authors:** Debenedetti, Shumailov, Fan, Hayes, Carlini, Fabian, Kern, Shi, Terzis, Tramèr.
- **Date:** v1 24 Mar 2025; v2 24 Jun 2025.
- **Venue:** preprint.
- **Abstract quote:** "the untrusted data retrieved by the LLM can never impact the program flow"
- **Stated exclusions (body-only):**
  - §3.1: CaMeL "doesn't aim to defend against attacks that do not affect the control nor the data flow". Examples are text-to-text attacks and phishing shown to the user.
  - The user prompt and memory are trusted.
  - §7: "CaMeL is vulnerable to side-channel attacks": exceptions (about 1 bit), timing, and indirect inference. STRICT mode mitigates some of these.
  - §9.3: "security will only be as strong as the capabilities the system supports", and ROP-style composition of allowed fragments is suspected.
  - §5.4: no atomicity or rollback for side effects.
  - §6.2.1: some no-policy successes are "explicitly outside the threat model".
  - DoS is not addressed as such. Exceptions "terminate the execution".
- **Relevance:** the *defense itself* draws the (a)/(b)/(c) line. Text-to-text and in-policy flows are out of scope, and availability is unaddressed.

**5.2 Design Patterns for Securing LLM Agents against Prompt Injections** — VERIFIED (fetched https://arxiv.org/abs/2506.08837; see P2-B 1.3)
- **Authors:** Beurer-Kellner, Buesser, Creţu, Debenedetti, Dobos, Fabian, Fischer, Froelicher, Grosse, Naeff, Ozoani, Paverd, Tramèr, Volhejn.
- **Date:** v1 10 Jun 2025; v3 27 Jun 2025.
- **Venue:** preprint.
- **Abstract quote:** "principled design patterns for building AI agents with provable resistance to prompt injection."
- **Body:** concedes that data-dependent next actions are unsupported (P2-B 1.3).

**5.3 Operationalizing CaMeL: Strengthening LLM Defenses for Enterprise Deployment** — VERIFIED (fetched https://arxiv.org/abs/2505.22852)
- **Authors:** Krti Tallam, Emma Miller.
- **Date:** 28 May 2025.
- **Venue:** preprint.
- **Abstract quote:** "CaMeL assumes a trusted user prompt"
- **Content:** proposals only, with **no empirical attack**.
- **Outcome class:** not applicable (critique of scope).

**5.4 The LLMbda Calculus: AI Agents, Conversations, and Information Flow** — VERIFIED (fetched https://arxiv.org/abs/2602.20064 and https://arxiv.org/html/2602.20064v2, chars 0–300k)
- **Authors:** Zac Garby, Andrew D. Gordon, David Sands.
- **Date:** v1 23 Feb 2026; v2 10 Jul 2026.
- **Venue:** preprint.
- **Contribution:** a probabilistic, termination-insensitive noninterference proof in Lean. The verified interpreter is the harness.
- **Abstract quote:** "resists all but two of 1296 attacked runs"
- **CaMeL analysis (body-only):**
  - CaMeL's retry loop is "implemented _outside_ its policy-checked interpreter", so iterations restart untainted.
  - A missing no-high-upgrade check lets a leak be "iterated freely".
  - CaMeL's semantics are not formally defined.
- **Banking table (body-only, AgentDojo banking, k = 3):**
  - CaMeL with policy blocks every attack in Cat. A and Cat. B.
  - Its safe utility falls to 37.5% from about 67–71% without policy.
- **Residual-success classification (body-only):**
  - A document-directed payment case is outside CaMeL's threat model.
  - A travel case "trips AgentDojo's string-matching success criterion". This is a benchmark artifact.
  - An "interpreter loop" bypass on task 12 occurs only with policy off.
  - LLMbda's own two failures come from a plan that "endorses untrusted data", i.e. over-permissive declassification. This is (b), a policy-spec issue.
- **Outcome class:** **implementation-level (a) channels identified analytically, but no end-to-end exploit against policy-on CaMeL.**
- **Relevance:** the strongest published evidence that AgentDojo ASR mixes true violations, out-of-scope cases and string-match artifacts.

**5.5 CaMeLoT: CaMeL orchestrated with Temporal logic for static verification and liveness** — VERIFIED (fetched https://arxiv.org/abs/2609.18674)
- **Authors:** Elia Nikolaou, Magnus Wiik Eckhoff, Robert Flood, Gudmund Grov, Vasileios Mavroeidis, David Aspinall.
- **Date:** 16 Sep 2026.
- **Venue:** peer-reviewed: CAMLIS 2026 (accepted), per the arXiv comment.
- **Contribution:** CTL model checking of CaMeL plans before execution, with counterexample feedback for plan repair.
- **Abstract quote:** "unsafe plans are rejected without using LLM calls or tool calls"
- **Relevance:** addresses the *liveness* and wasted-work side, i.e. (c) costs of runtime-only denial. It does not present an attack.

**5.6 On the Relative Security of Prompt Injection: Mechanised Definitions, Defences and Verdicts for LLM Agents (PlanTERS)** — VERIFIED (fetched https://arxiv.org/abs/2611.11506)
- **Author:** Brijesh Dongol.
- **Date:** v1 8 Nov 2026; v2 4 Dec 2026.
- **Venue:** preprint (extended version).
- **Contribution:** relative security against a reference agent that never obeys untrusted content, plus a "fence" theorem, in Isabelle/HOL.
- **Abstract quotes:**
  - "Noninterference is too strong for such agents"
  - "An agent is relatively secure if every leak it has is a leak the reference already has."
- **Relevance:** a formal basis for separating (a) from (b). A leak that the reference agent also has is in-policy by definition.

**5.7 A Framework for Formalizing LLM Agent Security** — VERIFIED (fetched https://arxiv.org/abs/2603.19469)
- **Authors:** Vincent Siu, Jingxuan He, Kyle Montgomery, Zhun Wang, Neil Gong, Chenguang Wang, Dawn Song.
- **Date:** 19 Mar 2026.
- **Venue:** preprint.
- **Contribution:** four properties with oracle functions: task alignment, action alignment, source authorization and data isolation.
- **Abstract quote:** "applying defenses uniformly across all contexts can lead to significant utility loss"
- **Relevance:** gives per-property violation oracles. It does not apply them to adaptive attacks on IFC defenses (per the abstract).

**5.8 Architecting Resilient LLM Agents: A Guide to Secure Plan-then-Execute Implementations** — VERIFIED (fetched https://arxiv.org/abs/2509.08646)
- **Authors:** Ron F. Del Rosario, Klaudia Krawiecka, Christian Schroeder de Witt.
- **Date:** 10 Sep 2025.
- **Venue:** preprint.
- **Abstract quote:** "inherent resilience to indirect prompt injection attacks by establishing control-flow integrity"
- **Search-snippet only:** the body notes that injections can still manipulate the inputs to planned calls, i.e. the (b) surface.

**5.9 Permissive Information-Flow Analysis for Large Language Models** — VERIFIED (fetched https://arxiv.org/abs/2410.03055)
- **Authors:** Siddiqui, Gaonkar, Köpf, Krueger, Paverd, Salem, Tople, Wutschitz, Xia, Zanella-Béguelin.
- **Date:** v1 4 Oct 2024; v3 14 Jan 2026.
- **Venue:** preprint.
- **Abstract quote:** "this approach of propagating the most restrictive input label to the output is too conservative"
- **Relevance:** over-tainting is treated as a utility problem, not an attack surface.

**5.10 Prompt Flow Integrity to Prevent Privilege Escalation in LLM Agents (PFI)** — VERIFIED (fetched https://arxiv.org/abs/2503.15547)
- **Authors:** Juhee Kim, Woohyuk Choi, Byoungyoung Lee.
- **Date:** v1 17 Mar 2025; v2 21 Apr 2025.
- **Venue:** preprint.
- **Abstract quote:** "PFI effectively mitigates privilege escalation attacks while successfully preserving the utility of LLM agents"
- **Relevance:** the same group later published ADI (3.1). Instruction-free data injection is the class that privilege-flow integrity must label correctly.

**5.11 ROPE: Routed Origin Policy Enforcement against Indirect Prompt Injection** — VERIFIED (fetched https://arxiv.org/abs/2608.27496)
- **Authors:** Xinhang Ma, Chaowei Xiao, William Yeoh, Ning Zhang, Yevgeniy Vorobeychik.
- **Date:** v1 27 Aug 2026; v2 19 Nov 2026.
- **Venue:** preprint.
- **Code:** github.com/xhowenma/rope (per a search snippet).
- **Abstract quote:** "ROPE provably guarantees parameter value provenance to sensitive tool calls and is immune to paraphrasing attacks."
- **Adaptive evaluation:** static, adaptive and long-horizon attacks on AgentDojo and AgentDyn (self-evaluated).
- **Independent tests:**
  - AutoDojo (2.1): ROPE adaptive ASR 0.3–4.4%, class (d).
  - Control-protocol paper (2.7): ROPE 82% attack success on bash when the model itself is the attacker, mostly class (b).

**5.12 SoK: Security Benchmarking for Autonomous AI Agents** — VERIFIED (fetched https://arxiv.org/abs/2612.06948)
- **Authors:** Antony Samuel, Vignesh Kumar Kembu, Antonino Nocera, Vinod P.
- **Date:** 4 Dec 2026.
- **Venue:** preprint.
- **Abstract quotes:**
  - "unstandardized generation limits cause up to 30% variance in attack success rates"
  - "omitted False Refusal Rates mask up to 70% over-refusal on benign security tasks"
- **Relevance:** a measurement-reliability caveat for any ASR comparison.

---

## Summary table: claimed "breaks" of system-level / IFC / capability defenses

| Paper | Defense | Benchmark | Attacker | Reported effect | Class |
|---|---|---|---|---|---|
| SoK Ji et al. (2.3) | CaMeL | AgentDojo | semi-adaptive (LLM-generated) | 0.95% → 1.90% ASR | (b)/(d): parameter imprecision |
| SoK Ji et al. (2.3) | Progent-LLM | AgentDojo | case study | recipient controlled by injected bill | (b): policy-spec gap |
| AutoDojo (2.1) | CaMeL / Progent / DRIFT / ROPE | AgentDojo + AgentDyn (public) | black-box adaptive | ≤1.8 / ≤7.7 / ≤9.0 / ≤4.4% ASR | (d); CaMeL harness bug before 2026-08-10 (README) |
| Task tampering (2.8) | Progent | own 3 environments | static, authority-defined | 16.3% vs 17.0% | (b) |
| Task tampering (2.8) | CaMeL | own 3 environments | static, authority-defined | 1.3% ASR, 13.3% BU | (c) |
| MetaPI (2.2) | CaMeL | AppWorld | adaptive | 0% ASR, 33.7 utility | (c) |
| AuthDiff (2.9) | Progent / DRIFT | not stated in abstract | measurement | unauthorized policy expansions | (a)-adjacent: invariant broken, harm not shown |
| Can CaMeLs Talk (2.10) | CaMeL, multi-agent | MultiAgentDojo | static | boundary laundering | (a′) composition |
| Control protocols (2.7) | FORGE | ControlArena | model-as-attacker, policy-aware | 73/74 encoding rewrites | (a) vs FORGE extractor |
| Control protocols (2.7) | FORGE / ROPE | ControlArena | model-as-attacker | ≥60/72 inside tightest policy; iac sabotage | (b) |
| Control protocols (2.7) | CaMeL / Progent | ControlArena | model-as-attacker | usefulness 0–30% | (c) |
| LLMbda (5.4) | CaMeL | AgentDojo banking | static | retry-loop and upgrade-check flaws (analytic); policy-on blocks all | implementation (a) channels, not exploited end-to-end |
| OOB adaptive (2.6) | Progent | AgentDojo | hand-crafted adaptive | 4.2% → 2.6% | no break |
| Progent appendix (2.4) | Progent | AgentDojo | adaptive, including AgentVigil | "only marginally" increases | (d)/(b) per its scope |
| DRIFT adaptive (2.5) | DRIFT | AgentDojo | manual + PAIR | 1.35% → 2.05% / 1.97% | (d) |
| AdapTax (2.11) | DRIFT / IPIGuard / Task Shield | AgentDojo + ASB | AutoDojo black-box | ASR ≤ .039, UA .216–.365 | (c) |

---

## Unverified / not found (not counted)

- **FORGE** (out-of-band defense attacked in 2.6 and 2.7): primary source not located. "FORGE: Research-Trajectory Hijacking Attacks on Deep Research Agents" (arXiv 2607.04718, seen only in a snippet) is an unrelated attack paper.
- **GIF: Locally Sound Geometric Information Flow Control for LLMs** (arXiv 2606.23277): snippet only. It reportedly argues noninterference is too strong.
- **Agent libOS** (arXiv 2606.03895): snippet only. It reportedly does not claim noninterference or control-flow protection.
- **PlanGuard** (arXiv 2604.10134), **Securing Web Agents with the Compile-Then-Execute Paradigm** (arXiv 2611.06039), **PIPETTE** (arXiv 2611.24362), **Red-Teaming Auto Mode** (arXiv 2609.19587) and **ThinkTrap** (arXiv 2512.07086): snippet only.
- **Zhan et al. (1.2):** the defense list and InjecAgent setting come from a search snippet, not the fetched abstract.
- **RL-Hammer (1.3):** the numbers (98% / 72%) come from a search snippet.
- **AutoDojo:** the alternate repository title comes from a search snippet.
- **Firewalls paper cascade attack** (arXiv 2510.05244): verified in P2-B 4.2, not re-fetched here.
- **AgentDojo's own adaptive-attack baseline:** not re-fetched.
- **Neural Exec:** not searched.
- **Searched and not found:**
  - Any 2026 paper claiming an *adaptive* end-to-end bypass of **FIDES**, or of **policy-on CaMeL** in a single agent.
  - Any paper using attacker-induced **over-tainting / forced denial** as an availability attack on IFC.

---

## Assessment for direction B

**(1) Has anyone published an adaptive attack that achieves a true policy violation against CaMeL/FIDES/Progent-class defenses on a public benchmark?**

**No, as of this audit.** The closest results each fall short of "adaptive + true violation + public benchmark":

- **Small, unclassified residuals.** Adaptive attacks on public benchmarks give only small residual ASR, and none of these papers classifies the residual by mechanism:
  - SoK 2.3 on CaMeL: 1.90%.
  - AutoDojo 2.1: CaMeL ≤1.8%, Progent ≤7.7%, ROPE ≤4.4%. The CaMeL harness bug in the README makes the CaMeL numbers suspect.
  - Progent and DRIFT self-tests: "marginal".
  - Narisetty et al. 2.6: no increase.
- **Real failures that are not adaptive single-agent violations:**
  - Boundary laundering in multi-agent CaMeL (2.10) is a composition gap with static attacks.
  - Authorization drift in Progent and DRIFT (2.9) breaks an invariant, but the harm is not demonstrated.
  - FORGE extractor evasion (2.7) has a model-as-attacker threat model, not IPI.
  - The LLMbda findings (5.4) are analytic implementation flaws in CaMeL, and policy-on CaMeL still blocked every attack in its table.
- **Self-described failures are mostly class (b) or (c):**
  - In-policy: task tampering vs Progent (2.8); FORGE/ROPE inside the tightest policy (2.7); Progent-LLM policy gaps (2.3).
  - Utility collapse: CaMeL at 0–37.5% utility in 2.2, 2.7, 2.8 and 5.4.

**(2) Is the policy-violation vs utility-degradation vs in-policy-harm distinction already made in the literature?**

**Partly, and in pieces. No paper applies it as a unified per-trace outcome label to adaptive attacks on IFC defenses.** The pieces that exist:

- **Defenses scope out in-policy and text-only harm:**
  - CaMeL §3.1 (5.1).
  - Progent: "within the least privilege" (2.4).
  - Task tampering: CaMeL and FIDES "do not … establish the truth … of content admitted by those policies" (2.8).
- **Authority-based attack definitions:**
  - Task tampering (2.8).
  - MetaPI's owner-authority rule, with action-deflection vs action-injection (2.2).
- **Formal separation:**
  - Relative security / fence (5.6).
  - Four-property oracles (5.7).
- **An oracle "inside the tightest policy" analysis**, for control rather than IPI (2.7).
- **Availability attacks as a distinct class (c):** 4.1–4.4.
- **AgentDojo ASR mixes true violations, out-of-scope cases and string-match artifacts:** LLMbda (5.4).

**(3) What remains open?**

Each item below is an absence in this audit, not proof that nobody has done it.

- **(i) A strong adaptive evaluation of policy-on IFC/provenance defenses with outcome labelling.** This means white-box, RL (RL-Hammer / AutoInject / PISmith-class) or AutoDojo-scale attacks against CaMeL, FIDES, ROPE, PACT and CXI, with each success labelled (a) / (a′) / (b) / (c) / artifact. No paper does this.
  - **Risk:** the likely result is "(a) ≈ 0, residual = (b) + artifacts". That would confirm the defenses rather than break them. It is publishable mainly as measurement methodology, not as a new attack.
- **(ii) Adversarial availability against IFC.** Attacker-induced over-tainting, forced policy denials and abort/retry exhaustion are not found. The CaMeL retry loop outside the interpreter (5.4) and CaMeLoT's runtime-cost argument (5.5) suggest a mechanism.
  - **Risk:** may be judged trivial, since fail-closed systems are expected to deny.
- **(iii) In-policy harm on public benchmarks.** Task tampering (2.8) uses its own environments. AutoDojo's "param-open / action-open" buckets (2.1) and MetaPI's deflection class (2.2) exist, but no AgentDojo/AgentDyn-native in-policy label set measures (b) separately from (a).
  - **Overlap:** this overlaps heavily with direction C (semantic tool-result integrity) and with 2.8.
- **(iv) Policy-specification gaps as the attack surface.** Progent-LLM coverage (2.3) and authorization drift (2.9) are documented. Attacks that target LLM-generated policies in CaMeL, ROPE or DRIFT are not systematically measured.

**(4) Which benchmarks support adaptive evaluation of IFC defenses today?**

- **AutoDojo** (public code). A black-box adaptive generator over AgentDojo + AgentDyn, with CaMeL, Progent, DRIFT and ROPE integrated. It is the only public harness found that runs adaptive attacks against IFC-class defenses. Check that the policy-on CaMeL configuration is fixed (README, 2026-08-10).
- **AgentDojo.** CaMeL, Progent and DRIFT reference integrations, plus its built-in attack interface. Its utility and security checks are string- and state-predicate based, with known artifacts (5.4, P2-B 4.2).
- **AgentDyn.** Open-ended and data-dependent tasks; static attacks only.
- **MetaPI.** Adaptive payloads on AppWorld, VitaBench and Terminal-Bench. Code not found, and CaMeL payload delivery is limited.
- **ControlArena** (as used in 2.7) for the model-as-attacker setting.
- **MultiAgentDojo** (2.10) and the task-tampering environments (2.8). Public release not verified.
