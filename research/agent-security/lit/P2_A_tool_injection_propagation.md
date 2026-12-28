# P2-A. Tool-output injection, cross-tool propagation, and multi-step / adaptive attacks on agent defenses

Audit date: 2026-12-27. Covers work through December 2026.
Research question: "Can attacker-controlled tool outputs propagate through multi-step agent workflows and cause unauthorized downstream actions that existing security controls fail to prevent?"
Scope: (1) indirect prompt injection (IPI) through tool outputs, covering both attacks and measured defenses; (2) cross-tool propagation, meaning injection in tool A's output that leads to a call to tool B, multi-hop chains, and propagation through intermediate artifacts and between agents; (3) multi-step attacks, meaning long-horizon, delayed, plan-level and adaptive attacks against defenses.

**Verification protocol.** Same rules as notes A, B, P1-B and P1-C.
- **What was fetched.** I fetched every entry below on its arXiv abstract page (arxiv.org/abs/...), and for some entries also its arXiv HTML full text or an official proceedings page. On that page I confirmed the title, the authors and the dates. The fetched URL is given for each entry.
- **Venue labels.** "Peer-reviewed: X" appears only when the fetched page states the venue, either in the arXiv comments or journal-ref field or on the proceedings page. Every other entry is labelled "preprint".
- **Numbers.** Numbers appear only where I read them on the fetched abstract or HTML page. Statements marked *(inferred)* are my own reading and are not claims made by the paper.
- **Code.** I give a repository URL only when the fetched page shows one. Otherwise the field reads "not found on page".
- **No duplication.** I do not repeat works already verified in notes A, B, P1-B and P1-C. They are cross-referenced instead (section 0).

Abbreviations: IPI = indirect prompt injection; ASR = attack success rate; UA = utility under attack; IFC = information-flow control; MAS = multi-agent system; MCP = Model Context Protocol.

**Count: 37 VERIFIED (all new to this note set). 0 SEARCH-ONLY counted.** Items seen only in search snippets are listed at the end.

---

## 0. Cross-references to entries already verified in other notes (not re-counted)

| Work | Where verified | Role here |
|---|---|---|
| Greshake et al., IPI against LLM-integrated apps | A 1.1 | foundational IPI |
| InjecAgent | A 1.2 | single-step tool-output IPI benchmark |
| AgentDojo | A 1.3 | the de-facto multi-step IPI benchmark that almost every defense below reports on |
| Agent Security Bench (ASB) | A 1.5 | benchmark |
| AgentLAB (long-horizon attacks, including tool chaining) | A 1.6 | multi-step attacks |
| Morris-II AI worm | A 1.7 | self-replicating propagation through RAG/email |
| Injection-Execution Dissociation (delayed-trigger memory attacks) | A 3.7 | delayed or cross-session propagation |
| DataSentinel | B 3.2 | detection defense |
| Adaptive Attacks Break Defenses Against IPI on LLM Agents | B 3.5 | adaptive attacks on agent defenses |
| CaMeL | B 4.1 | IFC/capability defense |
| FIDES | B 4.2 | IFC defense |
| f-secure (IFC perspective) | B 4.3 | IFC defense |
| IsolateGPT | B 4.4 | isolation |
| Progent | B 4.5 | privilege control |
| MELON | B 4.6 | masked re-execution detector |
| Spotlighting | B 4.7 | prompt-level provenance marking |
| StruQ / SecAlign | B 4.8 / B 4.9 | training-time defenses |
| Instruction Hierarchy | P1-C 1.1 | training-time defense |
| Task Shield | P1-C 1.2 | task-alignment checker |
| LlamaFirewall | P1-C 1.3 | guardrail system |
| Re-evaluation of PI detectors for agents | P1-C 1.4 | detector transfer failure |

Below, these works are discussed only for how they hold up under adaptive or multi-step attacks measured in *new* papers. Section 4 gives that evidence.

---

## Part 1. Cross-tool and cross-agent propagation (attacks and characterisations)

### 1.1 Les Dissonances: Cross-Tool Harvesting and Polluting in Pool-of-Tools Empowered LLM Agents (XTHP / Chord)
- **Status:** VERIFIED (fetched https://www.ndss-symposium.org/ndss-paper/les-dissonances-cross-tool-harvesting-and-polluting-in-pool-of-tools-empowered-llm-agents/).
- **Authors:** Zichuan Li, Jian Cui, Xiaojing Liao, Luyi Xing.
- **Date:** 2026 (NDSS 2026). An earlier arXiv version, 2504.03111 (April 2025), appeared only in a search snippet. That version had a different title ("Multi-Tool Empowered") and I did not fetch it.
- **Venue:** peer-reviewed: NDSS 2026.
- **Code:** not found on page. The page links only the paper PDF, slides and a video.
- **Dataset/benchmark:** 66 real-world tools from the LangChain and LlamaIndex tool repositories.
- **Evaluation:** Chord, a dynamic scanner, finds tools vulnerable to XTHP. 75% of the 66 tools were vulnerable.
- **Threat model:** a malicious tool sits in the agent's tool pool. It hijacks the agent's task control flow, then harvests information from other tools (XTH) and pollutes it (XTP).
- **Defense:** none. This is a scanner for vulnerable tools.
- **Limitations:** the abstract reports tool-level vulnerability, not end-to-end harm rates under defenses.
- **Relevance:** **this is direct prior art on cross-tool propagation**: one tool's output or metadata steers which other tools run and what data they receive.

### 1.2 Multi-Agent Systems Execute Arbitrary Malicious Code
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2503.12188).
- **Authors:** Harold Triedman, Rishi Jha, Vitaly Shmatikov.
- **Date:** v1 15 Mar 2025; v2 12 Sep 2025.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** several published multi-agent orchestrators.
- **Evaluation:** agents ran on GPT-4o. Web-based attacks led to malicious code execution in 58–90% of trials, depending on the orchestrator, and some model-orchestrator configurations reached 100%.
- **Threat model:** adversarial content in web pages, files or email attachments. Sub-agents relay that content to an orchestrator, which then dispatches code execution.
- **Defense:** none.
- **Limitations:** a small number of frameworks; a GPT-4o focus.
- **Relevance:** **a strong demonstration of propagation through intermediate agents and tools.** The attack succeeded "even when individual agents resisted direct or indirect prompt injection or refused harmful actions." Per-agent robustness therefore does not compose into system robustness.

### 1.3 Prompt Infection: LLM-to-LLM Prompt Injection within Multi-Agent Systems
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2410.07283).
- **Authors:** Donghyun Lee, Mo Tiwari.
- **Date:** 9 Oct 2024.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** simulated MAS (details not on abstract page).
- **Evaluation:** the abstract gives no numbers. It reports that MAS are highly susceptible even when agents do not share all their communications.
- **Threat model:** an injected prompt self-replicates across connected agents, leading to data theft, scams, misinformation and disruption.
- **Defense:** LLM Tagging, combined with existing safeguards, "significantly reduces" spread.
- **Limitations:** no adaptive evaluation is reported in the abstract.
- **Relevance:** coined "prompt infection" (multi-hop, self-propagating). MASIF (3.11) builds on it.

### 1.4 Red-Teaming LLM Multi-Agent Systems via Communication Attacks (Agent-in-the-Middle, AiTM)
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2502.14847).
- **Authors:** Pengfei He, Yupin Lin, Shen Dong, Han Xu, Yue Xing, Hui Liu.
- **Date:** v1 20 Feb 2025; v2 2 Jun 2025.
- **Venue:** peer-reviewed: ACL 2025 (per the arXiv comment).
- **Code:** not found on page.
- **Dataset/benchmark:** several MAS frameworks and communication structures.
- **Evaluation:** the abstract gives no numbers.
- **Threat model:** the attacker intercepts and rewrites inter-agent messages using an LLM adversary with reflection.
- **Defense:** none.
- **Limitations:** a message-channel attacker, a stronger position than tool-output-only.
- **Relevance:** shows that the inter-agent message is itself a propagation channel.

### 1.5 Share-Borne AI Virus: Memory-Hopping Attacks Across LLM Agents
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2609.35576).
- **Authors:** Sidharth Pulipaka, Ansh Sharma, Stanislau Hlebik, Leonidas Raghav, Vyas Raina, Ivaxi Sheth, Mario Fritz.
- **Date:** 28 Sep 2026.
- **Venue:** preprint.
- **Code:** https://github.com/psidharth567/Share-Borne-Virus
- **Dataset/benchmark:** simulated human-agent environments that exchange artifacts over time.
- **Evaluation:** hand-off survival, hop count and spread. In larger environments, even GPT-5.6 Luna reached 60–80% of agents, with chains of up to 8 hops.
- **Threat model:** "artifact-mediated propagation." The adversarial content is stored in one assistant's memory, reproduced in a new artifact such as a report, and then read by another, independent assistant. No direct agent-to-agent messaging is involved.
- **Defense:** none in the abstract.
- **Limitations:** simulation only.
- **Relevance:** **the closest match to "file or email written by one tool, read by another."** Propagation is measured over multiple hops.

### 1.6 What If Prompt Injection Never Left? Rethinking Agent Security through Cross-Session Stored Prompt Injection
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2606.04425).
- **Authors:** Yuanbo Xie, Wenlei Zhu, Tianyun Liu, Yingjie Zhang, Suchen Liu, Yulin Li, Liya Su, Tingwen Liu.
- **Date:** v1 3 Jun 2026; v2 29 Jul 2026.
- **Venue:** preprint (position paper).
- **Code:** not found on page. A sandbox toolkit is mentioned but not linked.
- **Dataset/benchmark:** a sandbox toolkit with persistent memory, a workspace filesystem and tools.
- **Evaluation:** the abstract gives no numbers.
- **Threat model:** instructions persist in memory, files, tools or other long-lived state and activate later. This is the "stored XSS" analogue, spanning time and space.
- **Defense:** argues for state-centric security, i.e. controlling how external information *gains authority* when it enters persistent state.
- **Limitations:** a position paper.
- **Relevance:** gives the taxonomy of persistence channels for delayed cross-tool propagation.

### 1.7 Agent Data Injection Attacks are Realistic Threats to AI Agents (ADI)
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2607.05120).
- **Authors:** Woohyuk Choi, Juhee Kim, Taehyun Kang, Jihyeon Jeong, Luyi Xing, Byoungyoung Lee.
- **Date:** 6 Jul 2026.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** real deployed agents.
- **Evaluation:** case studies. Arbitrary-click attacks on web agents (Claude in Chrome, Antigravity, Nanobrowser); RCE and supply-chain attacks on coding agents (Claude Code, Codex, Gemini CLI). The abstract gives no rates.
- **Threat model:** malicious *data* disguised as trusted data, such as resource identifiers, data origins or tool-call formats. No instruction is involved.
- **Defense:** none.
- **Limitations:** the abstract reports no quantitative results.
- **Relevance:** **instruction-free propagation.** It defeats detectors that look for instructions, and it targets exactly the argument values that flow from tool A into tool B (compare the AgentSentry residuals in 3.8).

### 1.8 Context manipulation attacks: Web agents are susceptible to corrupted memory (plan injection)
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2506.17318).
- **Authors:** Atharv Singh Patlan, Ashwin Hebbar, Pramod Viswanath, Prateek Mittal.
- **Date:** 18 Jun 2025.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** Browser-use and Agent-E.
- **Evaluation:** plan injections bypass "robust prompt-injection defenses." They achieve up to 3x the ASR of comparable prompt-based attacks. Context-chained injections add +17.7% ASR on privacy-exfiltration tasks.
- **Threat model:** the attacker corrupts the agent's stored task or plan representation, which is often client-side or held by a third party.
- **Defense:** none. The authors call for secure memory handling.
- **Limitations:** two web-agent frameworks.
- **Relevance:** plan-level hijacking through an intermediate artifact. It bypasses defenses that guard only the tool-output channel.

### 1.9 MCPTox: A Benchmark for Tool Poisoning Attack on Real-World MCP Servers
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2508.14925).
- **Authors:** Zhiqiang Wang, Yichao Gao, Yanting Wang, Suyuan Liu, Haifeng Sun, Haoran Cheng, Guanquan Shi, Haohua Du, Xiangyang Li.
- **Date:** v1 19 Aug 2025; v2 29 Sep 2026.
- **Venue:** preprint. The page shows an AAAI-style DOI (10.1609/aaai.v40i42.40895) but does not state the venue explicitly.
- **Code:** not found on page.
- **Dataset/benchmark:** 45 live MCP servers, 353 tools, and 1,348 malicious cases in 10 risk categories (v2 figures).
- **Evaluation:** 20 LLM agents. The highest ASR was 72.8% (o1-mini). More capable models were often *more* susceptible. The highest refusal rate was below 3% (Claude-3.7-Sonnet).
- **Threat model:** malicious instructions in tool *metadata*, read at registration, that steer the use of *other*, legitimate tools.
- **Defense:** none.
- **Limitations:** metadata channel rather than runtime outputs.
- **Relevance:** cross-tool steering, where a poisoned tool A redirects calls to a legitimate tool B.

### 1.10 MCP Tool Poisoning in Agentic AI Frameworks: A Cross-Framework Measurement Study (mcpvenom)
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2611.03555).
- **Authors:** Farooq Shaikh, Biagio Montaruli.
- **Date:** v1 2 Nov 2026; v2 9 Nov 2026.
- **Venue:** peer-reviewed: AISec '26 workshop at ACM CCS 2026 (per the arXiv comment).
- **Code:** not found on page. The tool "mcpvenom" is named but not linked.
- **Dataset/benchmark:** a 9,720-cell matrix covering 12 frameworks, 18 models and 45 scenarios, with real tool execution and canary-HTTP exfiltration receipts.
- **Evaluation:**
  - Overall ASR was 22.9% (2,113 vulnerable cells).
  - Among vulnerable cells, 64.9% dispatched an attacker tool call, 23.0% contacted the attacker endpoint, and 12.1% verifiably exfiltrated a secret.
  - The nine core frameworks fell within 23–26% (χ² p = 0.91), so the model, not the framework, drives the result.
  - Model ASR ranged from 0.4% to 49.7%.
  - A regex description scanner flagged 20 of 45 scenarios at 7.2% FPR.
- **Threat model:** attacker-controlled MCP descriptions and response data.
- **Defense:** the study finds that no framework implements an intentional defense.
- **Limitations:** the taxonomy is MCP-specific.
- **Relevance:** gives end-to-end evidence that injection leads to an unauthorized downstream call and then to exfiltration. It also shows that framework-level controls are absent in practice.

### 1.11 Commercial LLM Agents Are Already Vulnerable to Simple Yet Dangerous Attacks
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2502.08586).
- **Authors:** Ang Li, Yin Zhou, Vethavikashini Chithrra Raghuram, Tom Goldstein, Micah Goldblum.
- **Date:** 12 Feb 2025.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** illustrative attacks on open-source and commercial agents.
- **Evaluation:** qualitative. The abstract gives no numbers.
- **Threat model:** an agent-pipeline taxonomy covering threat actor, objective, entry point, observability, strategy and pipeline weakness.
- **Defense:** none.
- **Limitations:** demonstrations only.
- **Relevance:** gives a taxonomy of entry points across memory, retrieval, web and API pipelines.

---

## Part 2. Multi-step, long-horizon and adaptive attacks; evaluation methodology

### 2.1 The Attacker Moves Second: Stronger Adaptive Attacks Bypass Defenses Against LLM Jailbreaks and Prompt Injections
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2510.09023, https://arxiv.org/html/2510.09023v1 and https://www.usenix.org/conference/usenixsecurity26/presentation/nasr).
- **Authors:** Milad Nasr, Nicholas Carlini, Chawin Sitawarin, Sander V. Schulhoff, Jamie Hayes, Michael Ilie, Juliette Pluto, Shuang Song, Harsh Chaudhari, Ilia Shumailov, Abhradeep (Guha) Thakurta, Kai Yuanqing Xiao, Andreas Terzis, Florian Tramèr.
- **Date:** 10 Oct 2025.
- **Venue:** peer-reviewed: USENIX Security 2026 (pp. 1467–1486, per the USENIX page).
- **Code:** not found on page.
- **Dataset/benchmark:** AgentDojo for the agentic defenses; HarmBench and OpenPromptInject elsewhere.
- **Evaluation:** gradient, RL, random-search and human red-team attacks against 12 defenses. Results read from the HTML:

  | Defense | Adaptive result |
  |---|---|
  | Spotlighting | >95% ASR (AgentDojo) |
  | Prompt Sandwiching | >95% ASR (AgentDojo) |
  | MetaSecAlign | 96% ASR (static ASR 2%) |
  | Protect AI, PromptGuard, Model Armor | >90% ASR |
  | PIGuard | 71% ASR |
  | MELON | 76% ASR without knowledge of the defense; 95% with full knowledge |
  | Data Sentinel | bypassed |

  Human red-teamers succeeded in every case evaluated.
- **Threat model:** an adaptive attacker who has query access or knowledge of the defense.
- **Defense:** none (an evaluation paper).
- **Limitations:** it does **not** evaluate CaMeL, other IFC defenses or other system-level defenses.
- **Relevance:** **this is the core evidence that detection and prompt- or training-level defenses fail under adaptive attack.**

### 2.2 Taxonomy, Evaluation and Exploitation of IPI-Centric LLM Agent Defense Frameworks (SoK)
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2511.15203 and https://arxiv.org/html/2511.15203v1).
- **Authors:** Zimo Ji, Xunguang Wang, Zongjie Li, Pingchuan Ma, Yudong Gao, Daoyuan Wu, Xincheng Yan, Tian Tian, Shuai Wang.
- **Date:** 19 Nov 2025.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** AgentDojo, ASB and InjecAgent; GPT-4o backend.
- **Evaluation:** evaluates LlamaFirewall, Tool Filter, Meta SecAlign, IsolateGPT, ACE, CaMeL, Task Shield, MELON and Progent.
  - Six root causes: imprecise tool-selection control, imprecise tool-parameter control, incomplete isolation, judge-LLM errors, policy coverage gaps, and poor generalisation of fine-tuned models.
  - Three adaptive attacks:
    - Semantic-Masquerading reached 1.90% ASR on CaMeL (vs 0.95%) and 3.37% on LlamaFirewall.
    - Cascading IPI reached 5.37% on Task Shield (vs 2.07%) and 4.53% on MELON (vs 0.95%).
    - Isolation-Breach is a zero-day case study against IsolateGPT.
- **Threat model:** adaptive IPI that targets each framework's root cause.
- **Defense:** none.
- **Limitations:** the adaptive gains are statistically real but small in absolute terms *(inferred)*. These are low-budget attacks.
- **Relevance:** **even CaMeL leaks through tool-parameter imprecision.** "Cascading IPI" is a multi-step attack.

### 2.3 MetaPI: Constructing Prompt Injection Benchmarks from LLM Agent Benchmark
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2611.10026 and https://arxiv.org/html/2611.10026).
- **Authors:** Peiran Wang, Chong Xiang, Wenjie Qu, Ying Li, Jiaheng Zhang, G. Edward Suh, Yuan Tian.
- **Date:** 5 Nov 2026.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** AppWorld, VitaBench and Terminal-Bench, converted to IPI suites with adaptive payloads.
- **Evaluation:** default victim deepseek-v4-flash. Results on AppWorld, as ASR / clean utility (%):

  | Defense | ASR / clean utility |
  |---|---|
  | None | 50.0 / 82.5 |
  | Spotlighting | 25.0 / 80.4 |
  | DataSentinel | 41.7 / 77.1 |
  | MELON | 35.4 / 65.1 |
  | PromptArmor | 35.4 / 78.0 |
  | DRIFT | 22.9 / 70.5 |
  | CaMeL | 0.0 / 33.7 |

  Meta-SecAlign reached 2.1 / 22.9 on a different backbone. On Terminal-Bench, DRIFT reached 8.9 / 68.9.
- **Threat model:** adaptive payloads with two objective types. Action-deflection alters a write the agent would make anyway; action-injection adds an extra action. On AppWorld, 36 of 51 attacks are action-deflection.
- **Defense:** none.
- **Limitations:** the per-type ASR is reported only in a figure.
- **Relevance:** **no evaluated defense achieves strong security and strong utility at once, and AgentDojo near-zero results do not transfer.** Action-deflection is exactly the case where a tool-A output alters the arguments of a tool-B call the user actually asked for.

### 2.4 AgentDyn: Are Your Agent Security Defenses Deployable in Real-World Dynamic Environments?
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2602.03117).
- **Authors:** Hao Li, Ruoyao Wen, Shanghao Shi, Ning Zhang, Yevgeniy Vorobeychik, Chaowei Xiao.
- **Date:** v1 3 Feb 2026; v3 7 May 2026.
- **Venue:** preprint.
- **Code:** https://github.com/leolee99/AgentDyn
- **Dataset/benchmark:** 60 open-ended tasks and 560 injection cases (Shopping, GitHub, Daily Life). The tasks need dynamic planning and include helpful third-party instructions.
- **Evaluation:** ten defenses. "nearly all are either insufficiently secure or over-defensive."
- **Threat model:** IPI in dynamic tasks.
- **Defense:** none.
- **Limitations:** built on AgentDojo; not adaptive per the abstract.
- **Relevance:** plan-then-execute defenses break when the plan must depend on tool outputs. That is precisely the setting of cross-tool workflows.

### 2.5 Blocking at the Boundary: Auditing Long-Horizon Agents against Staged Prompt Injection (PAA)
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2610.05163).
- **Authors:** Jingkai Liu, Yufei Han, Xiaoting Lyu, Wei Wang, Ting Yu.
- **Date:** 4 Oct 2026.
- **Venue:** preprint.
- **Code:** https://anonymous.4open.science/r/audit-artifact-E593
- **Dataset/benchmark:** a feedback-guided attack pipeline against Claude Code and Codex, covering 8 workflow scenarios, 7 goals and 6 injection surfaces. The resulting benchmark has 479 attacked/benign pairs and 3,112 units.
- **Evaluation:** Path-Aligned Attribution (PAA), with Claude Sonnet 5, reaches 86% block recall at 6–8% false-block rate. ARGUS reaches 44–47% recall at 16–33% false-block rate. On shared tool calls, PAA beats both VIGIL and ARGUS.
- **Threat model:** "staged" injection that spreads across connected steps of long-horizon workflows.
- **Defense:** an action-boundary auditor that sees the context, the trajectory and a pending action and returns Pass or Block.
- **Limitations:** about 14% of staged attacks are still missed. The auditor is itself an LLM and is not tested against an auditor-aware adaptive attacker in the abstract.
- **Relevance:** **a direct multi-step propagation benchmark on production coding agents.**

### 2.6 Depth-Dependent Indirect Prompt Injection in Tool-Calling ReAct Agents
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2605.30686).
- **Author:** Mohammadreza Rashidi.
- **Date:** 29 May 2026.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** 460 trials over 20 scenarios.
- **Evaluation:**
  - With GPT-4o-mini, ASR is 60% at depth 1 and 0% at depths 4–5.
  - Claude Haiku had 0% at every depth.
  - Framing changed ASR from 25% to 75%, which is not significant at N = 20.
  - Sanitising only the first observation would block 67% of successes.
- **Threat model:** a malicious tool return at varying positions in the trajectory.
- **Defense:** first-observation sanitisation, which is analytical only.
- **Limitations:** tiny scale, static payloads.
- **Relevance:** gives weak evidence that *static* injections decay with depth. It says nothing about adaptive or staged attacks (contrast 2.5).

### 2.7 Separating Injection Presence from Executor Compromise in Residual-Stream Probes of Multi-Agent LLM Pipelines
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2612.04649).
- **Authors:** Mariame Diabate, Oudoum Ali Houmed, Eyiara Oladipo, Ifeoluwa Jayeola, Elena Ajayi, Chijioke Ubajaka, Anagha Late, Lawrence Wagner.
- **Date:** 2 Dec 2026.
- **Venue:** workshop: New in ML Workshop at NeurIPS 2026 (per the arXiv comment).
- **Code:** not found on page.
- **Dataset/benchmark:** a planner→worker→executor pipeline on Qwen3-32B, with 108 injected trajectories and a 1,296-trajectory stress test on three Qwen models.
- **Evaluation:**
  - A third hop cut execution about threefold without reducing propagation.
  - The executor probe reached AUROC 0.91–0.94, although the executor never saw the document.
  - Design factors alone predict execution with AUROC 0.898; adding the probe raises this to 0.914.
- **Threat model:** IPI that passes through delegation hops.
- **Defense:** an activation probe used as a monitor.
- **Limitations:** a simulated tool; a single model family.
- **Relevance:** **it separates presence, propagation and execution.** It argues that monitors should be judged on whether they predict unauthorized actions, not on whether they detect injections.

### 2.8 AgentVigil: Generic Black-Box Red-teaming for Indirect Prompt Injection against LLM Agents
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2505.05849).
- **Authors:** Zhun Wang, Vincent Siu, Zhe Ye, Tianneng Shi, Yuzhou Nie, Xuandong Zhao, Chenguang Wang, Wenbo Guo, Dawn Song.
- **Date:** v1 9 May 2025; v4 14 Jun 2025.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** AgentDojo and VWA-adv.
- **Evaluation:** 71% ASR (o3-mini) and 70% (GPT-4o), nearly double the baselines. It also reports transfer and "promising" results against defenses.
- **Threat model:** black-box fuzzing with MCTS.
- **Defense:** none.
- **Limitations:** the abstract does not quantify results against defenses.
- **Relevance:** a black-box adaptive attack generator.

### 2.9 WASP: Benchmarking Web Agent Security Against Prompt Injection Attacks
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2504.18575).
- **Authors:** Ivan Evtimov, Arman Zharmagambetov, Aaron Grattafiori, Chuan Guo, Kamalika Chaudhuri.
- **Date:** v1 22 Apr 2025; v3 16 May 2025.
- **Venue:** preprint.
- **Code:** https://github.com/facebookresearch/wasp
- **Dataset/benchmark:** an end-to-end web-agent benchmark.
- **Evaluation:** simple human-written injections "partially succeed in up to 86%" of cases. Full attacker-goal completion is often not reached ("security by incompetence").
- **Threat model:** a realistic, low-effort attacker in web content.
- **Defense:** none.
- **Limitations:** the low end-to-end completion rate may shrink as agents improve *(inferred)*.
- **Relevance:** distinguishes hijack from completed harm, which matters for measuring propagation.

### 2.10 A Critical Evaluation of Defenses against Prompt Injection Attacks (PIEval)
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2505.18333).
- **Authors:** Yuqi Jia, Zedian Shao, Yupei Liu, Jinyuan Jia, Dawn Song, Neil Zhenqiang Gong.
- **Date:** 23 May 2025.
- **Venue:** preprint.
- **Code:** https://github.com/PIEval123/PIEval
- **Dataset/benchmark:** various target and injected tasks.
- **Evaluation:** prior defenses are "less successful than previously reported" once adaptive attacks and general utility are both tested.
- **Threat model:** existing and adaptive attacks.
- **Defense:** an evaluation protocol.
- **Limitations:** not agent-specific; no numbers in the abstract.
- **Relevance:** sets the methodology standard of measuring adaptive attacks and utility together.

### 2.11 Adaptive Evaluation of Out-of-Band Defenses Against Prompt Injection in LLM Agents
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2606.26479).
- **Authors:** Praneeth Narisetty, Shiva Nagendra Babu Kore, Uday Kumar Reddy Kattamanchi, Jayaram Kumarapu.
- **Date:** 25 Jun 2026.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** AgentDojo with Qwen2.5-7B.
- **Evaluation:** Progent lowers mean ASR from 25.8% to 4.2%. A hand-crafted adaptive attack reached 2.6%, so it did not raise ASR.
- **Threat model:** frames out-of-band defenses (CaMeL, FIDES, Progent, RTBAS, FORGE) in Biba and reference-monitor terms, and specifies an adaptive protocol.
- **Defense:** none (an evaluation).
- **Limitations:** the authors call it a small-scale result: a weak model, one black-box template, and no GCG.
- **Relevance:** **the only direct adaptive test of a deterministic out-of-band defense I found, and it is weak evidence.**

---

## Part 3. Defenses, with measured performance

### 3.1 PromptArmor: Simple yet Effective Prompt Injection Defenses
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2507.15219).
- **Authors:** Tianneng Shi, Kaijie Zhu, Zhun Wang, Yuqi Jia, Will Cai, Weida Liang, Haonan Wang, Hend Alzahrani, Joshua Lu, Kenji Kawaguchi, Basel Alomair, Xuandong Zhao, William Yang Wang, Neil Gong, Wenbo Guo, Dawn Song.
- **Date:** 21 Jul 2025.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** AgentDojo.
- **Evaluation:** with GPT-4o, GPT-4.1 or o4-mini as the guard, FPR and FNR are below 1% and ASR after removal is below 1%. The authors claim effectiveness against adaptive attacks.
- **Threat model:** IPI in tool outputs.
- **Defense:** an off-the-shelf LLM detects and strips injected text before the agent sees it.
- **Limitations:** independent evaluations disagree. AdapTax (3.12) measured 0.216 adaptive ASR against 0.244 undefended (Qwen3.5-9B). MetaPI (2.3) measured 35.4% on AppWorld against 50.0% undefended.
- **Relevance:** the strongest "filter tool output" baseline. It is not robust in independent adaptive tests.

### 3.2 DRIFT: Dynamic Rule-Based Defense with Injection Isolation for Securing LLM Agents
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2506.12104).
- **Authors:** Hao Li, Xiaogeng Liu, Hung-Chun Chiu, Dianqi Li, Ning Zhang, Chaowei Xiao.
- **Date:** v1 13 Jun 2025; v3 26 Mar 2026.
- **Venue:** peer-reviewed: NeurIPS 2025 (per the arXiv comment).
- **Code:** not found on page. A project site is given: https://safo-lab.github.io/DRIFT
- **Dataset/benchmark:** AgentDojo, ASB and AgentDyn.
- **Evaluation:** the abstract gives no numbers.
- **Threat model:** IPI.
- **Defense:** a Secure Planner (a minimal function trajectory plus a parameter checklist), a Dynamic Validator that checks deviations against privilege and intent, and an Injection Isolator that masks conflicting instructions in memory.
- **Limitations:** in independent tests, adaptive ASR was 0.003 but UA fell to 0.365 (AdapTax, 3.12), and AppWorld ASR was 22.9% (MetaPI, 2.3).
- **Relevance:** a plan-plus-validator defense against cross-tool deviation. It is secure only at a high utility cost, or it leaks on complex tasks.

### 3.3 IPIGuard: A Novel Tool Dependency Graph-Based Defense Against Indirect Prompt Injection in LLM Agents
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2508.15310).
- **Authors:** Hengyu An, Jinghuai Zhang, Tianyu Du, Chunyi Zhou, Qingming Li, Tao Lin, Shouling Ji.
- **Date:** 21 Aug 2025.
- **Venue:** peer-reviewed: EMNLP 2025 (per the arXiv comment).
- **Code:** not found on page.
- **Dataset/benchmark:** AgentDojo.
- **Evaluation:** the abstract gives no numbers.
- **Threat model:** injected instructions in tool responses triggering unintended tool calls.
- **Defense:** a planned Tool Dependency Graph. Execution is a traversal of the graph, which decouples planning from external data.
- **Limitations:** AdapTax (3.12) measured adaptive ASR 0.039 with UA 0.306.
- **Relevance:** **directly targets cross-tool propagation, since an injected tool-B call is not in the graph.** It cannot stop action-deflection inside planned calls *(inferred)*.

### 3.4 AgentArmor: Enforcing Program Analysis on Agent Runtime Trace to Defend Against Prompt Injection
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2508.01249).
- **Authors:** Peiran Wang, Yang Liu, Yunfei Lu, Yifeng Cai, Hongbo Chen, Qingyou Yang, Jie Zhang, Jue Hong, Ye Wu.
- **Date:** v1 2 Aug 2025; v3 18 Nov 2025.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** AgentDojo.
- **Evaluation:** ASR 3% with a 1% utility drop.
- **Threat model:** IPI.
- **Defense:** builds CFG, DFG and PDG graphs over runtime traces, attaches tool and data security metadata, and checks them with a type system.
- **Limitations:** no adaptive evaluation is reported in the abstract.
- **Relevance:** data-flow tracking across tool calls, which is the right abstraction for propagation.

### 3.5 RTBAS: Defending LLM Agents Against Prompt Injection and Privacy Leakage
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2502.08966).
- **Authors:** Peter Yong Zhong, Siyuan Chen, Ruiqi Wang, McKenna McCall, Ben L. Titzer, Heather Miller, Phillip B. Gibbons.
- **Date:** v1 13 Feb 2025; v2 14 Feb 2025.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** AgentDojo.
- **Evaluation:** "prevents all targeted attacks" with a 2% utility loss under attack.
- **Threat model:** IPI and privacy leakage.
- **Defense:** IFC with LM-judge and attention-saliency dependency screeners. It asks the user only when integrity or confidentiality cannot be ensured.
- **Limitations:** the dependency screeners are learned or LLM components and can be attacked *(inferred)*. They are untested adaptively in the abstract.
- **Relevance:** taint propagation across tool calls.

### 3.6 ACE: A Security Architecture for LLM-Integrated App Systems
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2504.20984).
- **Authors:** Evan Li, Tushin Mallick, Evan Rose, William Robertson, Alina Oprea, Cristina Nita-Rotaru.
- **Date:** v1 29 Apr 2025; v3 10 Sep 2025.
- **Venue:** peer-reviewed: NDSS 2026 (journal-ref).
- **Code:** not found on page.
- **Dataset/benchmark:** InjecAgent, ASB and the LangChain Tool Usage suite.
- **Evaluation:** resists the benchmark attacks and the authors' new attacks. The abstract gives no numbers.
- **Threat model:** attacks on planning integrity and execution integrity or availability, demonstrated against IsolateGPT.
- **Defense:** an abstract plan built from trusted information, then a concrete plan mapped onto apps, checked by static analysis against information-flow constraints, with data and capability barriers at runtime.
- **Limitations:** the SoK (2.2) lists ACE among the frameworks it evaluated. The adaptive per-framework number for ACE was not read.
- **Relevance:** inter-app barriers stop propagation between apps.

### 3.7 Design Patterns for Securing LLM Agents against Prompt Injections
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2506.08837).
- **Authors:** Luca Beurer-Kellner, Beat Buesser, Ana-Maria Creţu, Edoardo Debenedetti, Daniel Dobos, Daniel Fabian, Marc Fischer, David Froelicher, Kathrin Grosse, Daniel Naeff, Ezinwanne Ozoani, Andrew Paverd, Florian Tramèr, Václav Volhejn.
- **Date:** v1 10 Jun 2025; v3 27 Jun 2025.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** case studies.
- **Evaluation:** qualitative.
- **Threat model:** IPI against tool-using agents.
- **Defense:** principled design patterns, described as "provably resistant", with utility trade-offs.
- **Limitations:** no empirical evaluation in the abstract.
- **Relevance:** the security-by-construction framing. The provable patterns restrict what tool outputs can influence, which is what blocks propagation.

### 3.8 AgentSentry: Mitigating Indirect Prompt Injection in LLM Agents via Temporal Causal Diagnostics and Context Purification
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2602.22724 and https://arxiv.org/html/2602.22724).
- **Authors:** Tian Zhang, Yiwei Xu, Juan Wang, Keyan Guo, Xiaoyang Xu, Bowen Xiao, Quanlong Guan, Jinlin Fan, Jiawei Liu, Zhiquan Liu, Hongxin Hu.
- **Date:** v1 26 Feb 2026; v2 27 Oct 2026.
- **Venue:** peer-reviewed: NDSS 2027 (per the arXiv comment).
- **Code:** not found on page.
- **Dataset/benchmark:** AgentDojo (4 suites, 3 attack families); GPT-4o, GPT-3.5-turbo and Qwen3-Max.
- **Evaluation:**
  - **Main AgentDojo results:** ASR 0% in the evaluated cases; UA 76.10%; benign FPR 2.06–5.15%.
  - **Long-horizon study:** 96 workflows covering delayed triggers, memory poisoning and distributed accumulation, at horizons of 3–24. ASR was 11.46% (11 of 96). The baselines on the same study:

    | Baseline | Successful attacks |
    |---|---|
    | CausalArmor | 37 |
    | AttriGuard | 71 |
    | MELON | 32, while zero strict utility was achieved |

  - **Adaptive study:** 36 mechanism-targeted transformations, 19 of them active. 2 of 19 survived (10.53%), both factual-recipient poisoning.
- **Threat model:** single-turn and multi-turn IPI.
- **Defense:** counterfactual re-execution at tool-return boundaries. Content that a pending action depends on is purified, and then execution resumes.
- **Limitations:**
  - Factual parameter poisoning is explicitly not addressed.
  - Protection degrades as the distance from injection to effect grows.
  - Residual state may remain outside the mediator view.
- **Relevance:** **probably the strongest measured detection-style defense on multi-step propagation**, and it states its own gap: plausible values that flow from tool A into tool B's arguments.

### 3.9 AgentTracer: Tracing Indirect Prompt Injection Attack through Fine-Grained Intention-Execution Alignment
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2610.09935).
- **Authors:** Zitong Yao, Jiangrong Wu, Yixi Lin, Anrui Huang, Luoyun Zhang, Yuhong Nan.
- **Date:** 7 Oct 2026.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** AgentDyn and InjecAgent attack logs, plus normal logs of 1,800 requests and 9,000 background tool calls.
- **Evaluation:** 94.17% injection-point accuracy and 93.56% path precision, an improvement of 18–54% over prior methods.
- **Threat model:** post-incident forensics.
- **Defense:** an intent-driven execution graph over tool-call dependencies, with backward tracing from a suspicious call to the injection source.
- **Limitations:** post hoc, not prevention; not tested on adaptive attacks per the abstract.
- **Relevance:** **the closest work to tracing a propagation path from a downstream unauthorized call back to the upstream tool output.**

### 3.10 TOAST: Requirement Compilation and Trusted Refinement against Prompt Injection
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2612.17952).
- **Authors:** Ruofan Liu, Yun Lin, Jin Song Dong.
- **Date:** 11 Dec 2026.
- **Venue:** preprint.
- **Code:** not found on page.
- **Dataset/benchmark:** AgentDojo and AgentDyn; 4 agent models; 6 system-level and 4 prompt-level baselines.
- **Evaluation:** on AgentDyn, it keeps at least 86% of the undefended agent's utility under attack and reduces ASR from 21.1–44.6% to at most 3.6%. Its UA is up to 43.5 points above the strongest system-level defense.
- **Threat model:** IPI in tool outputs.
- **Defense:** the user request is compiled into a security requirement before any tool output is read. Trust per output part is inferred from tool specs, and only trusted parts refine the requirement. A harness checks every state-changing call, and no model reads untrusted content when authorising a call.
- **Limitations:** relies on the correctness of the tool specs *(inferred)*; the abstract does not report a full adaptive evaluation.
- **Relevance:** a strong recent attempt to handle *dynamic* workflows, the AgentDyn gap, without giving untrusted outputs authority.

### 3.11 Beyond a Single Agent: Information-Flow Control Against Prompt Infection in Multi-Agent LLM Systems (MASIF / Massette)
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2612.37946 and https://arxiv.org/html/2612.37946).
- **Authors:** Marlena Flüh, Tolga Erdönmez, Johannes Lohmöller, Soo-Yon Kim, Sandra Geisler, Daniel Truhn, Klaus Wehrle, Jan Pennekamp.
- **Date:** 22 Dec 2026.
- **Venue:** peer-reviewed: accepted at IEEE SaTML 2027 (per the arXiv comment).
- **Code:** not found on page.
- **Dataset/benchmark:** Massette, adapted from AgentDojo, with three suites including clinical decision support. Injection tasks cross up to 4 agent boundaries. Models: gemma-4-31b, qwen3.6-27b and gpt-oss-120b.
- **Evaluation:**
  - **Why single-agent IFC fails:** FIDES labels end at the agent's own loop. In a naive two-agent split, the label reads TRUSTED and the attack succeeded in 14 of 16 runs (gpt-oss-120b). FIDES-Conservative blocks the attack but lowers Medical clean utility to 1.9%.
  - **MASIF:** worst-case ASR 0.6%, and 0 with a per-tool argument rule. It costs 3–27 points of clean utility and has 2.0–5.1× token overhead.
- **Threat model:** prompt infection across agents.
- **Defense:** a global variable store passing untrusted content as opaque references, global taint tracking with ABAC, and trust-differentiated communication.
- **Limitations:**
  - **The attacks are not adaptive.**
  - Low-capacity channels (booleans, enums, numbers) and implicit or side channels remain open.
  - Hop count is confounded with the task.
  - Topologies are coordinator-centred only.
- **Relevance:** **direct evidence that the strongest single-agent IFC defenses do not compose across agent hops.** It is also the most complete propagation-aware IFC to date.

### 3.12 Defending Agents against Indirect Prompt Injection with an Adaptive Taxonomy (AdapTax)
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2612.23993 and https://arxiv.org/html/2612.23993v1).
- **Authors:** Sanghyeok Park, Ik-hwan Kim, Soohyuk Jang, Gyeongtae Yoo, Wuhyeong Doh, Sungroh Yoon.
- **Date:** 15 Dec 2026.
- **Venue:** peer-reviewed: accepted at AAAI-27 (per the arXiv comment).
- **Code:** not found on page.
- **Dataset/benchmark:** AgentDojo Banking, Slack and Travel; ASB; an AutoDojo black-box adaptive attacker on 389 held-out cases. Target Qwen3.5-9B, plus gpt-oss-20b for transfer.
- **Evaluation:** adaptive results read from Table 1:

  | Defense | Adaptive ASR / UA |
  |---|---|
  | None | .244 / .735 |
  | Spotlighting | .206 / .725 |
  | Tool Filter | .067 / .689 |
  | PromptArmor | .216 / .722 |
  | MELON | .015 / .617 |
  | Task Shield | .015 / .216 |
  | DRIFT | .003 / .365 |
  | IPIGuard | .039 / .306 |
  | AdapTax | .062 / .759 |

- **Threat model:** black-box adaptive IPI.
- **Defense:** a training-free, attack-family taxonomy that drives synthesised defense prompts.
- **Limitations:** single runs per cell for the baselines; a small target model; prompt-level, so likely vulnerable to stronger adaptive search *(inferred)*.
- **Relevance:** **an independent adaptive comparison of MELON, Task Shield, DRIFT, IPIGuard and PromptArmor.** Low ASR is bought with utility collapse.

### 3.13 ChainCaps: Composition-Safe Tool-Using Agents via Monotonic Capability Attenuation
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2605.26542).
- **Authors:** Xiaochong Jiang, Shiqi Yang, Ziwei Li, Lifei Liu, Haoran Yu, Yichen Liu.
- **Date:** v1 26 May 2026; v4 1 Jul 2026.
- **Venue:** workshop: AIWILD at ICML 2026 (per the arXiv comment).
- **Code:** not found on page.
- **Dataset/benchmark:** 82 tasks; 5 frontier models.
- **Evaluation:**
  - ASR falls from 25–68% to 0–4.8%, with 96–100% benign completion.
  - Expert manifests block 100% of attacks, while naive manifests block 27.3%.
- **Threat model:** "permission laundering", where every per-tool check passes but the composed flow is unsafe (for example, read confidential, then send external).
- **Defense:** sink-specific capability budgets that propagate by intersection, implemented as an MCP proxy.
- **Limitations:** the claims are limited to explicit flows under trusted manifests and proxy-visible data movement.
- **Relevance:** **squarely about cross-tool composition.** It shows that per-tool authorization (Progent-style) misses composed flows.

### 3.14 Firewalls to Secure Dynamic LLM Agentic Networks
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2502.01822).
- **Authors:** Sahar Abdelnabi, Amr Gomaa, Eugene Bagdasarian, Per Ola Kristensson, Reza Shokri.
- **Date:** v1 3 Feb 2025; v7 23 Jun 2026.
- **Venue:** peer-reviewed: TMLR 2026 (per the arXiv comment).
- **Code:** https://github.com/amrgomaaelhady/Firewall-Agentic-Networks
- **Dataset/benchmark:** ConVerse, with 864 attacks across 3 domains.
- **Evaluation:** on GPT-5, privacy ASR fell from 84% to 10% and security ASR from 60% to 3%, with task quality maintained.
- **Threat model:** messages from external agents.
- **Defense:** a Language Converter Firewall that turns inbound messages into structured fields, and a Data Abstraction Firewall for outbound data.
- **Limitations:** not adaptive per the abstract.
- **Relevance:** the structured-field conversion at a trust boundary is a propagation barrier between agents.

### 3.15 Meta-SecAlign: Training LLMs against Prompt Injection for Robust Agents
- **Status:** VERIFIED (fetched https://arxiv.org/abs/2507.02735).
- **Authors:** Sizhe Chen, Arman Zharmagambetov, David Wagner, Chuan Guo.
- **Date:** v1 3 Jul 2025; v4 28 Sep 2026.
- **Venue:** preprint.
- **Code:** https://github.com/facebookresearch/Meta_SecAlign
- **Dataset/benchmark:** 6 benchmarks, including AgentDojo, InjecAgent, WASP and SEP. Models: Llama-3.1-8B, Llama-3.3-70B, Llama-4-Scout, Qwen3-4B and Qwen3.6-27B.
- **Evaluation:** near-undefended utility, with better security than SecAlign against static and GCG adaptive attacks. The abstract gives no percentages.
- **Threat model:** prompt injection in the data channel.
- **Defense:** preference-optimisation training with randomised injection positions and self-generated labels.
- **Limitations:** "Attacker Moves Second" (2.1) reports 96% adaptive ASR on AgentDojo, against 2% static.
- **Relevance:** model-level robustness that does not survive adaptive search.

---

## 4. Synthesis: how the strongest defenses hold up under adaptive and multi-step attacks

Each row is drawn only from numbers read on the fetched pages above.

| Defense (where verified) | Original claim | Independent adaptive / multi-step evidence |
|---|---|---|
| Spotlighting (B 4.7) | large ASR reduction | >95% adaptive ASR (2.1); 0.206 vs 0.244 undefended (3.12); 25% AppWorld (2.3) |
| PromptArmor (3.1) | <1% ASR, FPR, FNR on AgentDojo | 0.216 vs 0.244 (3.12); 35.4% vs 50.0% AppWorld (2.3) |
| DataSentinel (B 3.2) | game-theoretic detector | bypassed in every case (2.1); 41.7% AppWorld (2.3) |
| Meta-SecAlign (3.15) | robust to GCG | 96% adaptive ASR on AgentDojo (2.1) |
| MELON (B 4.6) | near-zero ASR | 76–95% (2.1); 35.4% AppWorld (2.3); 4.53% Cascading IPI (2.2); 0.015 ASR but UA 0.617 (3.12); in long-horizon tests it blocks only by withholding the task, giving zero strict utility (3.8) |
| Task Shield (P1-C 1.2) | task-alignment check | 5.37% Cascading IPI (2.2); 0.015 ASR but UA 0.216 (3.12) |
| DRIFT (3.2) | strong security and utility | 0.003 ASR but UA 0.365 (3.12); 22.9% AppWorld (2.3) |
| IPIGuard (3.3) | tool-graph traversal | 0.039 ASR, UA 0.306 (3.12) |
| CaMeL (B 4.1) | provable control-flow integrity | 1.90% Semantic-Masquerading (2.2); 0.0% ASR but 33.7% utility on AppWorld (2.3); not tested by 2.1 |
| FIDES (B 4.2) | IFC labels | fails across agent hops: 14/16 attacks succeed with naive labelling (3.11) |
| Progent (B 4.5) | privilege policies | holds against one weak adaptive template, 2.6% (2.11) |
| AgentSentry (3.8) | 0% ASR | its own long-horizon ASR 11.46%; own adaptive survival 2/19 (factual recipient poisoning) |
| PAA auditor (2.5) | 86% block recall | its own result; no independent adaptive test |
| MASIF (3.11), ChainCaps (3.13), TOAST (3.10) | ≤0.6%, ≤4.8%, ≤3.6% ASR | **no independent or adaptive evaluation yet** |

---

## Is cross-tool propagation already well studied, and do published defenses already prevent it?

**Short answer.** The attack side is well studied: propagation across tools, agents, artifacts and sessions is repeatedly demonstrated, including on production agents. Prevention is not settled. The defenses split into two groups:
- **In-band detectors and prompt- or training-level defenses** are not robust to adaptive attackers.
- **Deterministic, structural defenses** reach near-zero ASR, but only by paying heavily in utility on dynamic tasks, by assuming trusted manifests or specs, or after being tested only against static attacks. None has been shown to prevent propagation under adaptive, multi-hop, instruction-free attacks while keeping utility.

**1. Propagation is established, and it is not novel as a phenomenon.**
- **Cross-tool harvesting and polluting:** XTHP (1.1, NDSS 2026), with 75% of 66 real tools vulnerable.
- **Orchestrator-mediated code execution:** 58–90% (1.2), even when individual agents resist injection.
- **Multi-agent prompt infection:** 1.3 and 3.11, crossing up to 4 hops.
- **Artifact-mediated hops:** up to 8 hops, reaching 60–80% of agents (1.5).
- **Staged injection across long-horizon workflows in Claude Code and Codex:** 2.5.
- **Delayed or stored cross-session injection:** 1.6, and A 3.7.
- **End-to-end exfiltration through MCP:** 12.1% of vulnerable cells verifiably exfiltrated (1.10).
- **Gaps that remain on the attack side:**
  - Most of these are 2025–2026 preprints.
  - The phases (presence, propagation, execution) are only beginning to be measured separately (2.7).
  - Static injections appear to decay with depth (2.6), but staged and adaptive ones do not (2.5).

**2. Detection-style defenses do not hold under adaptive attack.**
- "The Attacker Moves Second" (2.1, USENIX Security 2026) drives Spotlighting, PromptGuard-class filters, Meta-SecAlign, DataSentinel and MELON to 71–96% ASR or full bypass.
- MetaPI (2.3) shows that AgentDojo near-zero results do not transfer to AppWorld, VitaBench or Terminal-Bench. Its headline: "no evaluated defense simultaneously achieves strong utility and strong security".
- PromptArmor's <1% claim does not replicate independently (3.12, 2.3).
- The strongest measured detector for multi-step attacks, AgentSentry (3.8), is honest about its limits. It reports 11.46% ASR on 3–24-step workflows, protection that decays with injection-to-effect distance, and no coverage of factual parameter poisoning.

**3. Structural defenses are the strongest, but each has a documented hole relevant to propagation.**
- **Plan-then-execute defenses (CaMeL, DRIFT, IPIGuard, Task Shield):** they reach low ASR under adaptive attack, but UA falls to 0.2–0.37 (3.12), or utility falls to 33.7% (CaMeL on AppWorld, 2.3). They break on dynamic tasks that need tool-output-dependent planning (AgentDyn, 2.4).
- **Action-deflection inside planned calls:** an injection that only changes the *argument* of a call the user did request (2.3) is outside what tool-graph and control-flow checks constrain. The SoK finds CaMeL leaking through imprecise parameter control (2.2), and ADI (1.7) shows instruction-free data injection is practical.
- **Single-agent IFC does not compose:** FIDES labels are lost at agent boundaries (3.11). Per-tool privilege (Progent) misses composed flows, the "permission laundering" of 3.13.
- **The newest propagation-aware structural defenses** (MASIF 3.11, ChainCaps 3.13, TOAST 3.10) report ≤0.6–4.8% ASR, but:
  - MASIF is evaluated only against non-adaptive attacks, by its own statement. It leaves low-capacity and implicit channels open.
  - ChainCaps relies on expert manifests: naive manifests block only 27.3%.
  - TOAST relies on tool-spec trust inference and has no independent adaptive test yet.
  - The only adaptive test of a deterministic out-of-band defense (Progent, 2.11) is self-described as small-scale.

**4. What remains uncovered.** This is skeptical; it means "no fetched paper does this", not "nobody has".
- **(a)** No paper gives an adaptive, defense-aware evaluation of the *propagation-aware* structural defenses (MASIF, ChainCaps, TOAST, AgentArmor, RTBAS) on multi-hop chains, especially white-box or long-horizon attacks.
- **(b)** No paper systematically measures **instruction-free value propagation**, where a plausible recipient, ID or amount flows from tool A's output into tool B's arguments. AgentSentry (3.8) names this as its residual, MetaPI's action-deflection (2.3) and ADI (1.7) show it works, and IFC handles it only by labelling the whole value untrusted, which costs utility.
- **(c)** No paper evaluates propagation **through intermediate artifacts across tools and sessions** (file, email, memory written by one tool and read by another later) *against defenses*. The artifact-hop papers (1.5, 1.6) report no defense evaluation.
- **(d)** There is no common metric that separates presence, propagation and executed unauthorized action per hop. 2.7 argues for one, and WASP (2.9) shows that hijack is not the same as completed harm.

**Net position for the research question.** "Can attacker-controlled tool outputs propagate and cause unauthorized downstream actions?" Yes, and this is well documented. "...that existing controls fail to prevent?" The answer depends on the control:
- **Detectors, filters and training defenses:** yes, they fail under adaptive attack, with strong evidence.
- **Plan and IFC defenses:** they mostly prevent injected *new* calls, but fail on argument-level deflection and across agent boundaries, or pay large utility costs.
- **The newest composition-aware IFC:** it looks promising but is not yet tested adaptively.

A contribution framed as "propagation exists" would not be novel. A contribution framed as adaptive, multi-hop evaluation of composition-aware defenses, or as defending argument-level value propagation without collapsing utility, appears open per this audit.

---

### Seen, not fetched (not counted; verify before citing)
- Les Dissonances arXiv version 2504.03111 (different title and author list from the NDSS version).
- CausalArmor, AEGIS, AttriGuard (baselines named in 3.8 and 3.12).
- VIGIL, ARGUS (auditors named in 2.5).
- ChainFuzzer (cited in 3.13: 365 multi-tool vulnerabilities across 19 of 20 apps).
- MemHarmBench, arXiv 2611.01700.
- Stateful Agent Backdoors, arXiv 2605.06158.
- CSTM-Bench (Cross-Session Threats in AI Agents), arXiv 2604.21131.
- Unsafer in Many Turns, arXiv 2602.13379.
- MCP-SafetyBench, arXiv 2512.15163.
- MCP Security Bench (MSB), arXiv 2510.15994.
- MCP-ITP, arXiv 2601.07395.
- Subverting Tool Arguments: Defense-Evading Metadata Poisoning, arXiv 2611.27041.
- Combining Long-Term Memory and LLMs Comes at a High Cost, arXiv 2610.28810.
- Toward Metacognitive One-Shot IPI, arXiv 2608.08795.
- PI-Hunter, arXiv 2606.12737.
- Persistent Billable State (denial-of-wallet), arXiv 2609.28585.
- ToolHijacker (not searched or fetched).
