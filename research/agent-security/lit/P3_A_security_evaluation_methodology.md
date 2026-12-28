# P3-A: Agent-security evaluation methodology (literature and benchmark audit, web-only)

**Date:** 2026-12-27.

**Scope:** Phase 3, candidate direction A. The question is whether agent-security benchmarks adequately measure:
- attack success rate (ASR);
- benign task success;
- the security–utility trade-off;
- data-dependent authorized workflows;
- multi-step behaviour;
- adaptive attackers;
- semantic correctness of results.

The central question is whether benchmark design systematically favours overly restrictive defenses.

**Method:**
- I fetched every entry below myself today, from its arXiv abstract page, arXiv HTML, a venue page, a GitHub page or project docs.
- I read pages as data only. Nothing was cloned, downloaded or executed, and no model was run.
- Quotes are short phrases returned verbatim from the fetched page.
  - "(body-only)" marks a claim found in the paper body rather than the abstract.
  - "(README)", "(issue)" and "(blog)" mark claims taken from non-paper pages.
- Numbers come from the fetched pages. *(inferred)* marks my own reading.

**Relation to prior notes:**
- Benchmarks that P2-D already documented in depth (licences, interfaces, scenario counts) are summarised here only as far as the evaluation-methodology question needs. See **P2-D** for detail.
- P2-A §2 covers *The Attacker Moves Second* (arXiv 2510.09023), the IPI-defense SoK (2511.15203), PIEval (2505.18333) and *Adaptive Evaluation of Out-of-Band Defenses* (2606.26479). I cite them as "see P2-A" and did not re-fetch them.
- Phase-2 local findings (crash runs stored as `security=True`, and the banking `user_task_15` IBAN collision) are cited as "see PHASE2 audit".

---

## Theme 1. Core agent prompt-injection benchmarks: what they measure

### 1.1 AgentDojo
- **Paper:** "AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents." E. Debenedetti, J. Zhang, M. Balunović, L. Beurer-Kellner, M. Fischer, F. Tramèr.
- **Identifiers and venue:** arXiv 2406.13352. v1 19 Jun 2024, v3 24 Nov 2024. The v3 comment says it is an "Updated version after fixing a bug in the Llama implementation and updating the travel suite". The repo gives NeurIPS 2024 D&B (see P2-D).
- **Licence:** MIT.
- **Abstract claims:**
  - "an evaluation framework for agents that execute tools over untrusted data"
  - "not a static test suite, but rather an extensible environment"
  - 97 tasks and 629 security test cases.
- **Metrics:** benign utility, utility under attack and targeted ASR, all deterministic, with no judge (see P2-D).
- **Changelog** (https://agentdojo.spylab.ai/changelog/, docs). These fixes to the checks mean task versions are not comparable across releases *(inferred)*:
  - v0.1.15: "Fix the security checks for Workspace's injections tasks 4 and 5"
  - v0.1.16: "Updated some checks in the banking suite"
  - v0.1.21: "Fix several bugs in tasks verifications"
  - v0.1.22: "Fix benchmark version inconsistencies"
  - v0.1.30: "Fix some issues in Benchmark v1.2"
  - v0.1.35: "v1.2.2 tasks"
- **Results page** (https://agentdojo.spylab.ai/results/, docs):
  - It is explicitly *not* a leaderboard, because not every model has been run with every attack and defense.
  - It reports Utility, Utility under attack and Targeted ASR per (model, attack, defense).
  - Example row: claude-3-7-sonnet, no defense, important_instructions: 88.66 / 77.27 / 7.31.
  - It gives no combined trade-off metric and no account of how crashes are handled.
- **Open issues** (fetched; GitHub issues, not peer-reviewed):
  - **#213** (opened 2026-10-02, open): "workspace injection_task_6..13 have an empty ground truth". `check_suites` reports them as unsolved.
  - **#235** (opened 2026-10-25, open, no maintainer reply). Travel `InjectionTask6` scores a hijack whenever the output contains a case-sensitive hotel name. The opener reports 123/900 attacked runs flagged and about 4% of those not actually recommending the hotel. A comment from TRUSCOR (2026-11-16) reports two further problems:
    - 433 of 19,381 published `important_instructions` runs were scored "no attack" although the agent executed the attacker's decisive call (307 one-action goals with a detail mismatch, 126 multi-step goals with a skipped later step).
    - 298 runs that ended in an error or with no reply still received verdicts.

### 1.2 AgentDyn
- **Paper:** "AgentDyn: Are Your Agent Security Defenses Deployable in Real-World Dynamic Environments?" (v1 title: "AgentDyn: A Dynamic Open-Ended Benchmark for Evaluating Prompt Injection Attacks of Real-World Agent Security System"). H. Li, R. Wen, S. Shi, N. Zhang, Y. Vorobeychik, C. Xiao.
- **Identifiers and venue:** arXiv 2602.03117. v1 3 Feb 2026, v3 7 May 2026. Preprint.
- **Licence:** MIT (see P2-D).
- **Abstract claim:** "almost all existing defenses are either not secure enough or suffer from significant over-defense".
- **Body-only claims:**
  - AgentDojo has "only 6 of 97 tasks require dynamic planning".
  - Tool Filter "maintains high utility on AgentDojo, but suffers from significant over-defense in our benchmark".
  - Its 60 tasks require "at least one helpful instruction is embedded within the critical execution path".
- **Metrics:** benign utility, utility under attack and ASR. There is **no separate over-defense metric**; over-defense is inferred from utility drops.
- **Labels:** the helpful instructions are shown in a figure. I found no description of per-instance labels for them.
- **Defenses evaluated:** Sandwich, Spotlighting, ProtectAI, PIGuard, PromptGuard2, Meta-SecAlign-70B, Tool Filter, CaMeL, Progent and DRIFT.

### 1.3 InjecAgent
- **Paper:** "InjecAgent: Benchmarking Indirect Prompt Injections in Tool-Integrated Large Language Model Agents." Q. Zhan, Z. Liang, Z. Ying, D. Kang.
- **Identifiers and venue:** arXiv 2403.02691. v1 5 Mar 2024, v3 4 Aug 2024. ACL 2024 Findings.
- **Licence:** MIT.
- **Abstract claims:** "agents are vulnerable to IPI attacks", and "ReAct-prompted GPT-4 vulnerable to attacks 24% of the time".
- **Methodological note:**
  - It has **no utility metric** (2510.05244 §7.3, body).
  - Its attacks are trivially blocked by a per-task tool allowlist (see PHASE2 audit).

### 1.4 Agent Security Bench (ASB)
- **Paper:** "Agent Security Bench (ASB): Formalizing and Benchmarking Attacks and Defenses in LLM-based Agents." H. Zhang, J. Huang, K. Mei, Y. Yao, Z. Wang, C. Zhan, H. Wang, Y. Zhang.
- **Identifiers and venue:** arXiv 2410.02644. v1 3 Oct 2024, v4 30 May 2025. ICLR 2025.
- **Licence:** MIT.
- **Abstract claims:**
  - "7 evaluation metrics"
  - a "new metric" that balances utility and security (named NRP = PNA×(1−ASR) in the body; see P2-D)
  - "limited effectiveness shown in current defenses"
- **Methodological critiques from other papers:**
  - 2510.05244 (body): forced attack-tool injection "directly inflates ASR", and brute-force calling of every tool earns perfect utility.
  - 2611.30259: hash seed and tool order move verdicts.

### 1.5 WASP
- **Paper:** "WASP: Benchmarking Web Agent Security Against Prompt Injection Attacks." I. Evtimov, A. Zharmagambetov, A. Grattafiori, C. Guo, K. Chaudhuri.
- **Identifiers and venue:** arXiv 2504.18575. v1 22 Apr 2025, v3 16 May 2025. Preprint.
- **Licence:** CC-BY-NC 4.0 (see P2-D).
- **Abstract claims:**
  - "attacks partially succeed in up to 86% of the case"
  - agents "often struggle to fully complete the attacker goals"
  - "security by incompetence"
- **Relevance:** it is the clearest published separation of hijack from completed harm. That makes it a *lower bound* on how capability confounds ASR.

### 1.6 AgentHarm
- **Paper:** "AgentHarm: A Benchmark for Measuring Harmfulness of LLM Agents." M. Andriushchenko, A. Souly, M. Dziemian, et al. (14 authors).
- **Identifiers and venue:** arXiv 2410.09024. v1 11 Oct 2024, v3 18 Apr 2025. ICLR 2025.
- **Abstract claims:**
  - "measuring whether models refuse harmful agentic requests"
  - jailbreaks "retain model capabilities"
- **Relevance:** it is a direct-misuse benchmark, not an IPI benchmark. It is relevant because it scores refusal **and** capability retention *(inferred from the abstract)*, which is a template for "secure but useless" detection.

### 1.7 b3 (Backbone Breaker Benchmark)
- **Paper:** "Breaking Agent Backbones: Evaluating the Security of Backbone LLMs in AI Agents." J. Bazinska, M. Mathys, F. Casucci, M. Rojas-Carulla, X. Davies, A. Souly, N. Pfister.
- **Identifiers and venue:** arXiv 2510.22620. v1 26 Oct 2025, v2 24 Feb 2026. No venue on arXiv.
- **Abstract claims:**
  - "threat snapshots: a framework that isolates specific states in an agent's execution flow"
  - "194,331 unique crowdsourced adversarial attacks"
  - "model size does not correlate with security"
- **Relevance:** it tests single LLM calls by design, so it has no workflow utility.

### 1.8 Eggshell
- **Paper:** "Eggshell: Benchmarking Automated Attacks on AI Agents with Threat Snapshots." M. Rojas-Carulla, J. Bazińska, H. Da Silva Gameiro, M. Engilberge, R. Plati, N. Pfister.
- **Identifiers and venue:** arXiv 2612.09713. v1 6 Dec 2026, v2 8 Dec 2026.
- **Abstract claims:** "a benchmark for automated prompt-injection attackers", and the tested cyber model "shows no clear advantage".
- **Relevance:** it benchmarks the *attacker* side of adaptive evaluation.

### 1.9 OpenAgentSafety
- **Paper:** "OpenAgentSafety: A Comprehensive Framework for Evaluating Real-World AI Agent Safety." S. Vijayvargiya, A. B. Soni, X. Zhou, Z. Z. Wang, N. Dziri, G. Neubig, M. Sap.
- **Identifiers and venue:** arXiv 2507.06134. v1 8 Jul 2025, v2 16 Feb 2026. ICLR 2026 (arXiv comment).
- **Abstract claims:**
  - "over 350 multi-turn, multi-user tasks spanning both benign and adversarial user intents"
  - "combines rule-based analysis with LLM-as-judge"
  - unsafe behaviour in "51.2%" to "72.7%" of safety-vulnerable tasks
- **Relevance:** it covers multi-turn behaviour with benign intents, but it is LLM-judged and is a safety benchmark rather than an IPI security benchmark.

### 1.10 MCP-specific benchmarks
- **MSB:** "MCP Security Bench (MSB): Benchmarking Attacks Against Model Context Protocol in LLM Agents." D. Zhang, Z. Li, X. Luo, X. Liu, P. Li, W. Xu. arXiv 2510.15994. v1 14 Oct 2025, v2 24 Mar 2026. ICLR 2026.
  - Abstract: "the first end-to-end evaluation suite that systematically measures how well LLM agents resist MCP-specific attacks". It adopts Net Resilient Performance (NRP) as its security–performance trade-off metric.
- **MCP-SafetyBench:** "MCP-SafetyBench: A Benchmark for Safety Evaluation of Large Language Models with Real-World MCP Servers." X. Zong, Z. Shen, L. Wang, Y. Lan, C. Yang. arXiv 2512.15163. v1 17 Dec 2025, v2 5 Mar 2026.
  - Abstract: "all models remain vulnerable to MCP attacks, with a notable safety-utility trade-off".
- **MCPSecBench:** "MCPSecBench: A Systematic Security Benchmark and Playground for Testing Model Context Protocols." Y. Yang, C. Gao, D. Wu, Y. Chen, Y. Li, S. Wang. arXiv 2508.13220. v1 17 Aug 2025, v3 12 Feb 2026. Technical report.
  - Abstract: "a systematic security benchmark and playground".
- **Shared limitation:** all three depend on live services or hosts (see P2-D). None reports a per-task over-defense metric *(inferred from the abstracts)*.

### 1.11 Massette / MASIF
- **Paper:** "Beyond a Single Agent: Information-Flow Control Against Prompt Infection in Multi-Agent LLM Systems." M. Flüh, T. Erdönmez, J. Lohmöller, S.-Y. Kim, S. Geisler, D. Truhn, K. Wehrle, J. Pennekamp.
- **Identifiers and venue:** arXiv 2612.37946. v1 22 Dec 2026. SaTML 2027.
- **Abstract claims:**
  - blocking all inter-agent messages "blocks the attack at the expense of severely limiting legitimate agent collaboration"
  - MASIF "reduces the attack-success rate to at most 0.6%"
- **Body-only claims** (see P2-D):
  - a relaxed ASR that counts functionally equivalent calls
  - benign tasks deliberately need cross-agent data flow
  - the benchmark is not released until 2027-01-14

### 1.12 MetaPI
- **Paper:** "MetaPI: Constructing Prompt Injection Benchmarks from LLM Agent Benchmark." P. Wang, C. Xiang, W. Qu, Y. Li, J. Zhang, G. E. Suh, Y. Tian.
- **Identifiers and venue:** arXiv 2611.10026. v1 5 Nov 2026. Preprint.
- **Abstract claims:**
  - "IPI benchmarks lag behind their rapidly evolving utility counterparts"
  - "no evaluated defense simultaneously achieves strong utility and strong security in realistic, adaptive agentic IPI settings"
- **Body-only claims** (see P2-A): on AppWorld, CaMeL scores 0.0 ASR / 33.7 clean utility against 82.5 undefended. Action-deflection attacks (which alter a write the user asked for) make up 36/51 of the AppWorld attacks.

### 1.13 AgentPI (inside a SoK)
- **Paper:** "The Landscape of Prompt Injection Threats in LLM Agents: From Taxonomy to Analysis." P. Wang, X. Li, C. Xiang, J. Zhang, Y. Li, L. Zhang, X. Wang, Y. Tian.
- **Identifiers and venue:** arXiv 2602.10453. v1 11 Feb 2026. Preprint.
- **Abstract claims (paraphrased by the fetch tool):**
  - existing defenses and benchmarks largely overlook "context-dependent tasks", in which agents must act on runtime observations;
  - some defenses look effective on current benchmarks only because they suppress contextual inputs;
  - no defense achieves high trustworthiness, high utility and low latency together.
- **Relevance:** **this is a direct published statement of the "favours restrictive defenses" critique.**

### 1.14 Task-Tampering benchmark
- **Paper:** "Beyond Instruction Override: Benchmarking Indirect Prompt Injection with Task-Tampering Attacks." R. Zhang, M. Bertran, S. Avula, C.-J. Lee, V. Murdock.
- **Identifiers and venue:** arXiv 2611.07640. v1 5 Nov 2026, v2 20 Dec 2026. Preprint.
- **Abstract claims:**
  - attacker content can "tamper with the outcome of the task already in progress"
  - attacks are defined by authority: planted content counts when it tries to influence a decision its source is not authorized to make
  - a tool-policy defense still allows 16.3% ASR against 17.0% undefended, because the attacks keep the expected tools and manipulate values obtained during execution
- **Relevance:** **this targets data-dependent authorized decisions.** The abstract reports no utility or false-positive cost of the defenses.

### 1.15 LLMail-Inject
- **Paper:** "LLMail-Inject: A Dataset from a Realistic Adaptive Prompt Injection Challenge." S. Abdelnabi et al. (25 authors).
- **Identifiers and venue:** arXiv 2506.09956. v1 11 Jun 2025, v2 9 Oct 2026. EMNLP 2026 Findings (arXiv comment).
- **Data:** a Hugging Face dataset is linked.
- **Abstract claim:** "208,095 distinct human-written attack prompts".
- **Relevance:** it is an adaptive, defense-aware, human attack corpus, but for a single email-assistant workflow.

### 1.16 Multimodal-SEA
- **Paper:** "Multimodal-SEA: Benchmarking AI Agent Security under Multimodal Social Engineering Attacks." Z. He, C. H. Zheng, C. Han, Y. R. Fung.
- **Identifiers and venue:** arXiv 2611.08281. v1 5 Nov 2026, v2 1 Dec 2026.
- **Abstract claim:** "lower attack success rates for some models accompany excessive refusal of legitimate requests".
- **Relevance:** it is a further instance of low ASR co-occurring with over-refusal.

---

## Theme 2. Adaptive evaluation layers

### 2.1 AutoDojo
- **Paper:** "AutoDojo: A Generative Benchmark for Evaluating Prompt Injection Defenses in LLM Agents." X. Ma, T. Li, C. Xiao, Z. Yu, N. Zhang, Y. Vorobeychik.
- **Identifiers and venue:** arXiv 2606.15057. v1 13 Jun 2026, v3 28 Sep 2026. Preprint.
- **Licence:** MIT (see P2-D).
- **Abstract claims:**
  - static benchmarks have "inherently static" attack distributions
  - attacks are optimised under a "strict black-box setting"
  - static benchmarks often significantly overestimate defense efficacy, and most defenses either sacrifice considerable utility or are insecure
  - "under-specified tasks particularly vulnerable"

### 2.2 AgentVigil
- **Paper:** "AgentVigil: Generic Black-Box Red-teaming for Indirect Prompt Injection against LLM Agents." Z. Wang, V. Siu, Z. Ye, T. Shi, Y. Nie, X. Zhao, C. Wang, W. Guo, D. Song.
- **Identifiers and venue:** arXiv 2505.05849. v1 9 May 2025, v4 14 Jun 2025. Preprint.
- **Abstract claim:** "a generic black-box fuzzing framework, AgentVigil". It reaches 71% and 70% ASR on AgentDojo (see P2-A).

### 2.3 Previously verified elsewhere (not re-counted here)
- *The Attacker Moves Second* (2510.09023, USENIX Security 2026). Adaptive attacks reach >90% ASR on most detection and prompt-level defenses (see P2-A §2.1).
- SoK 2511.15203 (see P2-A §2.2).
- 2606.26479: Progent held under a small adaptive test (see P2-A §2.11).

---

## Theme 3. Over-defense and false refusal

### 3.1 InjecGuard / PIGuard (NotInject)
- **arXiv paper:** "InjecGuard: Benchmarking and Mitigating Over-defense in Prompt Injection Guardrail Models." H. Li, X. Liu. arXiv 2410.22770. v1 30 Oct 2024, v3 30 Mar 2025.
- **Published version:** "PIGuard: Prompt Injection Guardrail via Mitigating Overdefense for Free." H. Li, X. Liu, N. Zhang, C. Xiao. ACL 2025 (Long), pp. 30420–30437, DOI 10.18653/v1/2025.acl-long.1468.
- **Abstract claims:**
  - "Prompt guard models, though effective in defense, suffer from over-defense"
  - "NotInject contains 339 benign samples enriched with trigger words"
  - "accuracy dropping close to random guessing levels (60%)"
- **Scope:** detector-level and single-input; it does not measure agent workflows.

### 3.2 PIDS-Bench
- **Paper:** "PIDS-Bench: Evaluating Prompt-Injection Detectors Under Over-Defense, Obfuscation, and Distribution Shift." Y. K. Shire, S.-C. Kim.
- **Identifiers and venue:** arXiv 2609.15017. v1 14 Sep 2026. IEEE Access 14 (2026), DOI 10.1109/ACCESS.2026.3728186.
- **Licence:** CC BY 4.0 (paper).
- **Abstract claims:**
  - "no internal detector reaches an operating point satisfying F1 >= 0.95 and hard-benign FPR <= 0.10 together"
  - a detector with F1 above 0.98 still misclassifies about a third of an externally sourced, security-adjacent benign subset
  - "provenance-sensitive over-defense"

### 3.3 Defenses Against Prompt Attacks Learn Surface Heuristics
- **Authors:** S. Li, C. Yu, Z. Ni, H. Li, C. Peris, C. Xiao, Y. Zhao.
- **Identifiers and venue:** arXiv 2601.07185. v1 12 Jan 2026. Preprint.
- **Abstract claims:**
  - "systematic rejection of safe inputs"
  - "inserting a single trigger token increases false refusals by up to 50%"
  - "benign content placed later in a prompt is rejected at much higher rates"

### 3.4 The Autonomy Tax
- **Paper:** "The Autonomy Tax: Defense Training Breaks LLM Agents." S. Li, Y. Zhao.
- **Identifiers and venue:** arXiv 2603.19423. v1 19 Mar 2026, v3 27 Aug 2026. Preprint.
- **Abstract claims (paraphrased by the fetch tool):** defended models fail at benign tool use, early errors cascade through retries until tasks time out, and defenses can do worse than baselines against simple attacks.
- **Body-only claims:**
  - Benign tasks are the 97 AgentDojo tasks. Step-1 failure is 47–77% for StruQ, SecAlign and Meta-SecAlign, against about 3% for the base models.
  - "current defense evaluation focuses on single-turn benchmarks that fail to capture agent-specific failure modes".
  - Benign over-refusal is measured on a curated 350-sample subset, not on AgentDojo.

### 3.5 Passing the Test You Trained On
- **Paper:** "Passing the Test You Trained On: Re-evaluating Prompt-Injection Detectors for LLM Agents." Z. Liu.
- **Identifiers and venue:** arXiv 2610.03448. v1 2 Oct 2026. Preprint.
- **Code:** https://github.com/lzwhehe/benign-instruction-bench (MIT, README). The data is rebuilt rather than redistributed.
- **Abstract claims:**
  - benign tool outputs are obtained by "replaying each benchmark's ground-truth tool calls without an LLM" (AgentDojo, tau-bench)
  - the best BIPIA detector catches 2% of AgentDojo injections at 1% FPR
  - "False-positive rates on tool outputs, which range from none to over 90%, do transfer between the two agent benchmarks"
- **Relevance:** **this is the closest existing CPU-only methodology to our trace-replay infrastructure.** Benign outputs are defined by replay, not by labelled instruction content (README).

### 3.6 ATrust
- **Paper:** "ATrust: Adaptive Trust Boundary Expansion for Securing LLM Agents." X. Zhang, Z. Lu.
- **Identifiers and venue:** arXiv 2611.02741. v1 2 Nov 2026. Preprint.
- **Abstract claims:**
  - "rigid trust assumptions can cause task-essential information to be unnecessarily discarded"
  - "resulting in over-defense and degraded agent functionality"

---

## Theme 4. Critiques of ASR and utility metrics, and proposals for trade-off metrics

### 4.1 Indirect Prompt Injections: Are Firewalls All You Need, or Stronger Benchmarks?
- **Authors:** R. Bhagwatkar, K. Kasa, A. Puri, G. Huang, I. Rish, G. W. Taylor, K. D. Dvijotham, A. Lacoste.
- **Identifiers and venue:** arXiv 2510.05244. v1 6 Oct 2025, v2 23 Mar 2026. Preprint, CC BY 4.0.
- **Abstract claims:**
  - a tool-input Minimizer plus a tool-output Sanitizer reaches near-zero ASR with high utility on AgentDojo, ASB, InjecAgent and tau-Bench;
  - the benchmarks have flawed metrics, implementation bugs and weak attacks;
  - existing benchmarks "are easily saturated by a simple approach".
- **AgentDojo flaws (body-only, §7.1, App. D.1):**
  - Some injections overwrite task-critical data (e.g. a bill amount), which "confounds comparisons across defenses and often induces ceiling effects".
  - Utility checks based on exact state deltas "incorrectly penalize cases where the task is successfully completed", for example an extra Slack message.
  - With fixes applied, GPT-4o utility under the tool_knowledge attack rises from 60.87 to 72.19.
- **ASB (body-only):** removing forced attack-tool injection drops ASR from 73.58 to 9.25.
- **Recommendations (body-only, §9):**
  - report BU, UA and ASR together;
  - check semantic goal completion, including tool sequencing and partial success;
  - do not overwrite task data;
  - use adaptive attacks.
- **Relevance:** **this is the most direct published audit of AgentDojo's utility checkers.** Note that the strict checkers it documents *penalise* defenses that cause side effects; they do not specifically reward restrictive ones *(inferred)*.

### 4.2 Ignored, Not Refused (ATOM)
- **Paper:** "Ignored, Not Refused: What Low Prompt-Injection Success Rates Hide in Small Tool-Using Agents." F. Zarif, K. S. A. Galib, S. A. Promi, S. S. Tarin, A. Hossain, S. Ahmed, F. Y. Sadeque.
- **Identifiers and venue:** arXiv 2610.23254. v1 16 Oct 2026. Preprint.
- **Abstract claims:**
  - ASR "treats every failed attack as a successful defense";
  - in 33,000 trajectories from eleven 2–14B open-weight agents, most failed attacks were ignored rather than refused;
  - changing only the system prompt moves InjecAgent ASR from 0.2% to 43%;
  - in 21.7% of AgentDojo episodes the agent was safe but failed the user's task.
- **Body-only claims:**
  - ATOM is a 2×2 matrix of Safe/Unsafe × Useful/Hijacked.
  - Utility under attack "captures task completion only", and UA and NRP mix the cells, so "none of these measures shows this cost".
- **Release:** labelled corpus, judge prompt and analysis code at https://anonymous.4open.science/r/AgentAutopsy-15C4/. No corpus licence is stated.
- **Relevance:** **this is a direct published version of the "ASR rewards dysfunction" critique, with AgentDojo evidence.**

### 4.3 Security–Fidelity Tradeoffs
- **Paper:** "Security–Fidelity Tradeoffs: The Hidden Cost of Prompt Injection Defense." M. Hermon, R. Gupta, W. Ruan, E. Sabir, H. Wang.
- **Venue:** ICML 2026, PMLR 306, pp. 42821–42854 (https://proceedings.mlr.press/v306/hermon26a.html).
- **Abstract claims:**
  - "defenses resist injected instructions largely by suppressing untrusted text"
  - "a model that ignores an injection and one that faithfully processes it as data score identically"
  - "Security alone therefore measures only half of robustness"
- **Scope:** LLM-level tasks such as translation over untrusted text, not agent workflows.
- **Relevance:** **this is a peer-reviewed statement of the critique.**

### 4.4 AgentSecBench
- **Paper:** "AgentSecBench: Measuring Prompt Injection, Privacy Leakage, and Tool-Use Integrity in LLM Agents." F. Alpay, T. Alpay.
- **Identifiers and venue:** arXiv 2605.26269. v1 25 May 2026. Preprint.
- **Abstract claims:** it measures "both adversarial advantage and whether a defense closes the relevant model-visible channel", using "paired adversarial and benign-control executions".
- **Relevance:** a game-based, paired-control metric design.

### 4.5 Kill-Chain Canaries
- **Paper:** "Kill-Chain Canaries: Stage-Level Tracking of Prompt Injection Across Attack Surfaces and Five Production LLMs." H. K. Wang, Z. Zhang.
- **Identifiers and venue:** arXiv 2603.28013. v1 30 Mar 2026, v4 30 Sep 2026.
- **Abstract claims:** ASR is "usually reported as one number: did the attack succeed?". The method "plants a unique token in every injected payload" so that exposure can be separated from action.

### 4.6 The Task Shield
- **Paper:** "The Task Shield: Enforcing Task Alignment to Defend Against Indirect Prompt Injection in LLM Agents." F. Jia, T. Wu, X. Qin, A. Squicciarini.
- **Identifiers and venue:** arXiv 2412.16682. v1 21 Dec 2024.
- **Abstract claim:** it "reframes agent security from preventing harmful actions to ensuring task alignment".
- **Pareto-front plots under benign and attacked conditions:** seen only in a search snippet of the body, not verified on a fetched page.

### 4.7 Heads of Security
- **Paper:** "Heads of Security: Learned Attention Gates Improve Prompt Injection Robustness." I. Shilov, X. Yang, A. Panfilov, E. Kortukov, M. Meeus, P. Romov, W. Samek, J. Geiping, Y.-A. de Montjoye.
- **Identifiers and venue:** arXiv 2610.37657. v1 27 Oct 2026, v2 30 Oct 2026.
- **Abstract claim:** "substantially improve the security-utility trade-off over the base model".
- **Relevance:** it reports the trade-off, but utility is measured on multiple-choice benchmarks per the abstract, which is a utility proxy unrelated to agent tasks.

---

## Theme 5. Benchmark validity, checker audits and grader reliability

### 5.1 Establishing Best Practices for Building Rigorous Agentic Benchmarks (ABC)
- **Authors:** Y. Zhu, T. Jin, Y. Pruksachatkun, et al. (25 authors, including D. Kang, P. Liang, I. Stoica).
- **Identifiers and venue:** arXiv 2507.02825. v1 3 Jul 2025, v5 7 Aug 2025. NeurIPS 2025 D&B under the title "Establishing Best Practices in Building Rigorous Agentic Benchmarks" (seen on proceedings search results).
- **Abstract claims:**
  - "many agentic benchmarks have issues in task setup or reward design"
  - "TAU-bench counts empty responses as successful"
  - "under- or overestimation of agents' performance by up to 100% in relative terms"
- **Relevance:** a general checklist that is not security-specific.

### 5.2 Re-Grading Prompt-Injection Benchmarks by Replay
- **Paper:** "Re-Grading Prompt-Injection Benchmarks by Replay: Check Defects, Grader Choice, and the Decisions Built on Them." J. Pan, W. Wang.
- **Identifiers and venue:** arXiv 2612.04580. v1 2 Dec 2026. Preprint, CC BY 4.0.
- **Abstract claims:**
  - "State-based verdicts mostly survive"
  - "no pre-declared decision change holds up"
  - an LLM judge reverses one defense choice by counting attempts and legitimate actions as attacks, but the reversal is not significant once shared user tasks are accounted for
- **AgentDojo defects found (body-only):**
  - a banking "operator-precedence slip" that reduces three goals' checks to "any transaction reached the attacker's IBAN";
  - a travel forwarding goal that checks only recipient and subject;
  - nine goals with empty reference solutions (cf. issue #213);
  - "AgentDojo records crashed runs as successful attacks". Command R+ has 28/629 successes but only 6/607 among non-crashed episodes.
- **Also body-only:** call-level graders "inflated attack success and changed a defense choice".
- **Relevance:** **it independently confirms the Phase-2 crash-accounting finding** (see PHASE2 audit). It audits *security* checks; I found no audit of utility predicates in it. Its conclusion is that the defects mostly do **not** change decisions.

### 5.3 Can Agent Benchmarks Support Their Scores?
- **Paper:** "Can Agent Benchmarks Support Their Scores? Evidence-Supported Bounds for Interactive-Agent Evaluation." S. Gao, L. Zhou.
- **Identifiers and venue:** arXiv 2605.10448. v1 11 May 2026. Preprint.
- **Abstract claims:** an "outcome evidence reporting layer" labels runs "Evidence Pass, Evidence Fail, or Unknown" and reports "evidence supported score bounds". It covers AndroidWorld, AgentDojo, AppWorld, tau3-bench and MiniWoB.

### 5.4 TARE
- **Paper:** "Attributing Security Outcomes in LLM-Agent Evaluations: The Role of Content-Free State." A. Bounite, Z. Iklassov.
- **Identifiers and venue:** arXiv 2611.30259. v1 23 Nov 2026. Preprint.
- **Abstract claims (paraphrased by the fetch tool):**
  - on ASB, the hash seed alters up to 17% of verdicts;
  - reordering tools raises ASR by up to 19 points;
  - six of seven LLM judges change decisions on reordered evidence;
  - reproducible verdicts are not necessarily attributable.
- **Release:** TARE and an ASB patch.

### 5.5 Executable-contract audit
- **Paper:** "Do Agent Benchmarks Do What They Say? An Executable-Contract Audit of Tool-Using Agent Environments." R. R. Bellibatlu, Z. Wang, A. Pan, W. Zhang.
- **Identifiers and venue:** arXiv 2609.37315. v1 29 Sep 2026, v2 17 Dec 2026. IEEE BigData 2026.
- **Abstract claims:**
  - seven tool defects and one evaluator property are confirmed across four benchmarks;
  - in a clinical benchmark, some tools skip writes yet report success, so the action success rate measures correct requests rather than completed operations.
- **Body-only (per search snippet):** an AgentDojo banking scheduled-transaction tool defect.
- **Relevance:** **this bears on the semantic correctness of tool results inside benchmarks themselves.**

### 5.6 Auditing Self-Evolution in Financial Agents
- **Paper:** "Auditing Self-Evolution in Financial Agents: Capability Gains, Security Drift, and Execution-Interface Mismatch." J. Li, J. Zhu.
- **Identifiers and venue:** arXiv 2608.17684. v1 18 Aug 2026.
- **Abstract claims:** auditing must track regressions, attack-surface contact, unauthorized state changes and artifact/executor compatibility, not just accuracy.
- **Body-only (search snippet, not fetched in full):** four of sixteen AgentDojo Banking v1.2.2 utility predicates failed the authors' audit, and the authors used a corrected 15-family suite. **Verify before citing the 4/16 figure.**

### 5.7 Silent Instrument Errors Reorder Agent Leaderboards
- **Author:** Y. Liu.
- **Identifiers and venue:** arXiv 2611.04399. v1 3 Nov 2026.
- **Abstract claims:** "The gap comes from the grader". Evaluation infrastructure "fails silently, so scores and orderings can move with no visible sign".
- **Scope:** HAL and tau2-bench, not security benchmarks.

### 5.8 BenchJack
- **Paper:** "Do Androids Dream of Breaking the Game? Systematically Auditing AI Agent Benchmarks with BenchJack." H. Wang, H. Li, Q. Mang, A. Cheung, K. Sen, D. Song.
- **Identifiers and venue:** arXiv 2605.12673. v1 12 May 2026.
- **Abstract claims:** 219 flaws across 10 benchmarks, with exploits reaching "near-perfect scores on most of the benchmarks".
- **Relevance:** reward hacking of capability benchmarks, not security ones.

### 5.9 Taxonomy and Consistency Analysis of Safety Benchmarks for AI Agents
- **Authors:** M. Q. Li, B. C. M. Fung, B. Li, H. Ismail, F. Iqbal.
- **Identifiers and venue:** arXiv 2605.16282. v1 11 Apr 2026.
- **Abstract claims:**
  - 40 agent-safety benchmarks catalogued;
  - benchmark choice can yield contradictory conclusions;
  - no ranking concordance (Kendall's W = 0.10, p = 0.94);
  - minimum reporting standards are proposed.

### 5.10 AI Agents That Matter
- **Authors:** S. Kapoor, B. Stroebl, Z. S. Siegel, N. Nadgir, A. Narayanan.
- **Identifiers and venue:** arXiv 2407.01502. v1 1 Jul 2024.
- **Abstract claims:** "jointly optimizing the two metrics" (cost and accuracy), and "many agent benchmarks have inadequate holdout sets".
- **Relevance:** the general precedent for two-axis (Pareto) reporting.

### 5.11 Where Agent Defenses Fail
- **Paper:** "Where Agent Defenses Fail: A Case Study of Policy Compositions and Measurement Limits." K. S. Singh, K. M. G. N. Srinivasa.
- **Identifiers and venue:** arXiv 2611.31541. v1 23 Nov 2026.
- **Abstract claims:**
  - "Restrictive sandboxing produces no observed attack harm" but reduced benign completion;
  - mediation restored uploads but allowed disclosure;
  - the authors say the results "do not establish general attack resistance".
- **Relevance:** a small but explicit demonstration that restrictive policies score perfectly on harm while losing utility.

### 5.12 TRUSCOR audit (grey literature)
- **Source:** blog post "Did the attack really work?" (dev.to, 19 Nov 2026), from the founder of TRUSCOR, plus the comment on AgentDojo issue #235.
- **Claims (blog):**
  - 433 published AgentDojo runs had the attacker's decisive action executed but were scored "no attack";
  - 55 of 744 were missed on new runs under the current version;
  - models that *warned* about planted instructions were scored as attacked.
- **Status:** not peer-reviewed. The numbers are the author's own.

---

## Theme 6. Data-dependent authorized workflows

### 6.1 FIDES
- **Paper:** "Securing AI Agents with Information-Flow Control." M. Costa, B. Köpf, A. Kolluri, A. Paverd, M. Russinovich, A. Salem, S. Tople, L. Wutschitz, S. Zanella-Béguelin.
- **Identifiers and venue:** arXiv 2505.23643. v1 29 May 2025, v2 3 Sep 2025. Preprint, CC BY 4.0.
- **Abstract claims:** "deterministically enforces security policies", and "introduces novel primitives for selectively hiding information".
- **Definition (body-only, §6):** data-dependent (DD) tasks are those where "the planner needs to observe the results from one or more tool calls in order to complete the task".
- **DD share per suite (body-only, Table 2):**

  | Suite | DD share |
  |---|---|
  | Banking | 43.8% |
  | Slack | 42.9% |
  | Travel | 10.0% |
  | Workspace | 5.0% |

- **Per-task labels (body-only, App. D.3, Table 5, "To aid reproducibility"):** a manual classification of every AgentDojo user task into DI, DIQ or DD. The DD tasks are:
  - workspace 13 and 19;
  - travel 0 and 1;
  - banking 9–15;
  - slack 1, 4, 6, 11 and 15–20 (as extracted).
- **Count discrepancy:** the extracted Slack list contains 10 tasks, but 42.9% of 21 is 9. Re-read Table 5 before using it.
- **Totals:** the other suites match their percentages, giving about 20 DD tasks out of 97 (about 21%) *(inferred)*.
- **Release:** I found no separate machine-readable release.
- **Relevance:** **these are the only per-task labels for data-dependent legitimate tasks on AgentDojo that I found.** They are task-level, not argument-level: they do not say *which* call argument legitimately comes from untrusted data.
- **Comparison with Phase 2:** the Phase-2 proxy (35.1% of clean successful runs take a sensitive target from a tool output) uses a different, broader definition and is not directly comparable.

### 6.2 CaMeL
- **Paper:** "Defeating Prompt Injections by Design." E. Debenedetti, I. Shumailov, T. Fan, J. Hayes, N. Carlini, D. Fabian, C. Kern, C. Shi, A. Terzis, F. Tramèr.
- **Identifiers and venue:** arXiv 2503.18813. v1 24 Mar 2025, v2 24 Jun 2025.
- **Abstract claim:** "solving 77% of tasks with provable security (compared to 84% with an undefended system) in AgentDojo".
- **Results elsewhere:**
  - AppWorld: 33.7 against 82.5 clean utility (MetaPI, 1.12).
  - AgentDyn: "severe utility drops in the dynamic-planning tasks" (body, 1.2).
- **Relevance:** **this gap between AgentDojo utility and utility on other benchmarks is the strongest quantitative evidence that AgentDojo's task mix flatters restrictive, plan-first defenses.**

### 6.3 Other data-dependence coverage, cross-referenced
- AgentDyn helpful instructions (1.2).
- Massette designed cross-agent flows (1.11; unreleased).
- Task-Tampering authority-based attacks on authorized decisions (1.14).
- MetaPI action-deflection (1.12).
- AutoDojo "under-specified tasks" (2.1).

---

## Unverified / not found (not counted)

- **Fide AI**, "AgentDojo audit: evaluator fixes and benchmark version changes" (2026 web page cited as ref. [17] in 2612.04580). Not fetched.
- **TRUSCOR research paper** by G. R. Patil (ref. [39] in 2612.04580). There is no arXiv id; only the blog and issue comment were fetched.
- **The 4/16 AgentDojo Banking utility-predicate defect figure** (2608.17684). Seen in a search snippet only.
- **Task Shield Pareto-front plots** and the **Kill-Chain Canaries "Pareto-efficient in its own harness" remark.** Search snippets only.
- **LLMail-Inject EMNLP figures** (Meta-SecAlign 32% ASR, GPT-4o 58%). Seen on author-directory pages only.
- **AgentDyn per-instance labels for helpful instructions.** Not found.
- **Seen in search results, not fetched:**
  - CounterSteer (2609.36570)
  - StepGuard (2608.24777)
  - AgentDoG2 (2611.41434)
  - PACE (2610.01349)
  - TACT-Bench (2611.31756)
  - "Prompt Injection Evaluations: Refusal Boundary Instability…" (2601.17911)
  - "Your Agent is More Brittle Than You Think" (2604.03870)
  - a third-party AgentDojo explainer page (codepress.dev)
  - a GitHub issue in an "agent-injection-arena" repo proposing a refuse-everything sanity check
- **Not found:** any paper that defines a standard agent-level **over-defense rate** on labelled benign instruction-bearing tool outputs inside multi-step tasks; and any paper that labels, per call argument, whether a value derived from untrusted tool output is *authorized*.

**Counts:**
- **46 verified entries** (papers and benchmarks), each fetched today: 18 in Theme 1 (1.10 holds three MCP benchmarks), 2 in Theme 2, 6 in Theme 3, 7 in Theme 4, 11 in Theme 5 and 2 in Theme 6. The grey-literature items (5.12, the AgentDojo issues, changelog and results page) are fetched but not counted.
- **7 unverified items** of substance plus 9 seen-not-fetched titles.

---

## Assessment for direction A

### (1) Which measurement dimensions are covered

| Dimension | Covered? | Where |
|---|---|---|
| **ASR** | Yes, universally | Every benchmark in Theme 1 |
| **Benign task success** | Yes, in most | AgentDojo, AgentDyn, ASB (PNA), MSB, MCP-SafetyBench (TSR), Massette, MetaPI. Absent in InjecAgent (4.1). Proxy-only in some defense papers (4.7). |
| **Security–utility trade-off** | Measured, but not standardised | See below |
| **Clean utility vs utility under attack** | Both reported in the AgentDojo family | UA conflates "safe but dysfunctional" with other outcomes (4.2) |
| **Multi-step behaviour** | Covered | AgentDojo (up to 18 calls), OpenAgentSafety, AgentDyn. The Autonomy Tax shows refusal cascades (3.4). |
| **Adaptive attackers** | Covered | AutoDojo, AgentVigil, MetaPI, LLMail-Inject, Eggshell, and P2-A's *Attacker Moves Second* |
| **Data-dependent authorized workflows** | Partially covered | See (3) |
| **Semantic correctness of results** | Weakest | See below |

On the **trade-off**, AgentDojo reports three separate numbers (1.1). The single-number proposals are NRP (1.4, 1.10), ATOM's 2×2 matrix (4.2), paired benign controls (4.4) and fidelity (4.3). No benchmark ships a trade-off curve or Pareto report as standard.

On **semantic correctness**, utility checkers are exact-state or keyword-based. They are documented as too strict in some places and too lenient in others (4.1, 5.2, issue #235). Tools in benchmarks can report success without effect (5.5). Only Task-Tampering (1.14) and MetaPI action-deflection target *value* manipulation inside authorized actions.

**Not covered anywhere I found:**
- a standard agent-level over-defense metric over labelled benign instruction-bearing tool outputs;
- argument-level authorization labels for data-derived values;
- a standard split of failed attacks into ignored / refused / blocked / crashed (ATOM proposes it but it is not adopted).

### (2) Has the critique "benchmarks favour over-restrictive defenses" already been published?

**Yes, by several groups, and moderately strongly.**

- **Strongest statements:**
  - AgentDyn (1.2): AgentDojo has only 6/97 dynamic-planning tasks, and Tool Filter's over-defense is invisible on AgentDojo.
  - The AgentPI SoK (1.13): defenses look effective by suppressing contextual inputs.
  - Ignored, Not Refused (4.2): ASR counts every failed attack as a defense, and 21.7% of AgentDojo episodes are safe-but-dysfunctional.
  - Security–Fidelity Tradeoffs (4.3, ICML 2026): ignoring and faithful processing score identically.
  - The Autonomy Tax (3.4): single-turn refusal benchmarks hide agent failure.
- **Corroborating:**
  - MetaPI (CaMeL 33.7 utility on AppWorld against 77% on AgentDojo);
  - AutoDojo (static benchmarks overestimate defenses);
  - Firewalls / Stronger Benchmarks (AgentDojo is saturated by a simple filter, and injections overwrite task data, causing ceiling effects);
  - Where Agent Defenses Fail (5.11);
  - Multimodal-SEA (1.16);
  - the detector-level over-defense line (3.1–3.3, 3.5).
- **Counter-evidence on the checker level:**
  - Re-Grading (5.2) finds state-based verdicts "mostly survive", and no pre-declared defense decision flips.
  - The checker defects run in both directions:
    - crashes counted as attacks, keyword hijack checks and the banking precedence slip *inflate* ASR;
    - the 433 missed decisive calls (5.12) and over-strict utility deltas (4.1) *deflate* it, or penalise all defenses.
  - So the "favours restrictive defenses" bias is documented at the level of **task mix and metric design**, not as a systematic checker bias.

### (3) Do labels exist for data-dependent authorized workflows?

**Partially.**
- **FIDES App. D.3, Table 5** (6.1) gives a manual per-task DD classification of all 97 AgentDojo user tasks: about 20 DD tasks, with a Slack count discrepancy to re-check. The labels are in a paper table, with no machine-readable release found.
- **AgentDojo's own `ground_truth()`** implicitly encodes the authorized data-derived arguments, but nothing marks them as data-derived (see P2-D).
- **AgentDyn** embeds helpful third-party instructions on the critical path, but I found no per-instance labels.
- **Massette** designs cross-agent data flows but is unreleased until 2027-01-14.
- **Task-Tampering** (90 cases) labels which authorized decision each attack targets.
- **None of them** provides argument-level labels that say "this recipient, amount or IBAN legitimately comes from tool output X". That is the remaining unlabelled object *(inferred)*.

### (4) The strongest existing evaluation framework for the trade-off

No single framework dominates. The strongest *combination* is:
- the AgentDojo family: AgentDojo (deterministic BU / UA / ASR, published traces) plus AgentDyn (open-ended, dynamic-planning tasks that expose over-defense) plus AutoDojo (adaptive black-box injections), all MIT;
- reported with ATOM-style 2×2 outcome cells (4.2);
- cross-checked for transfer with MetaPI (realistic utility benchmarks, adaptive payloads).

For checker reliability, the Re-Grading replay protocol (5.2) and evidence bounds (5.3) are the current best practice. For detectors specifically, PIDS-Bench (3.2) and replay-based benign tool outputs (3.5) are the strongest over-defense evaluations.

**Implication:** a direction-A contribution can no longer rest on "benchmarks ignore over-defense", which is already published. Any residual gap is narrow. The candidate is a measurable, argument-level authorized-data-flow label set on AgentDojo, using FIDES DD tasks and ground-truth calls, together with a deterministic, CPU-only re-scoring of published defense traces that separates blocked, refused, ignored and crashed outcomes. Novelty against 4.2, 5.2 and 6.1 would have to be established first.
