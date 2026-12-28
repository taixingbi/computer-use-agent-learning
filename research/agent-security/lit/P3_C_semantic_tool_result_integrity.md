# P3-C. Semantic tool-result integrity: false, manipulated or inconsistent tool outputs that agents treat as authoritative

Literature and benchmark audit for Phase 3, candidate direction C. Compiled 2026-12-27; covers work through December 2026.

**Scope.** A tool call succeeds and its output is syntactically valid, but the content is false, manipulated or inconsistent. The agent treats it as authoritative, and the final answer or a downstream action is wrong. Every entry is tagged with a category:
- **(i)** malicious manipulation: adversarial false data with no embedded instruction, e.g. a compromised MCP server, a poisoned page or a poisoned database.
- **(ii)** ordinary tool errors: faulty tools, noisy APIs, silent failures.
- **(iii)** stale information and knowledge conflicts.
- **D** marks a defense and **B** a benchmark.
- **(N)** marks a neighbour: the threat is instruction-bearing, or it concerns tool metadata or code rather than the returned values.

**Verification protocol** (same as P1-C and P2-*):
- I fetched each entry's arXiv abstract page, venue page (ACL Anthology, NeurIPS or ICML virtual site) or GitHub page myself during this session.
- I read text on those pages as data only.
- A venue is given only when the arXiv Comments field or the venue page states it.
- Quotes are short verbatim phrases from the **abstract** unless marked **(body-only)**, which means arXiv HTML full text, or **(README)**.
- Fetched pages were limited to short verbatim quotes, so most claims are paraphrased from the abstract and marked as such.
- I ran no code, cloned nothing and installed nothing. I wrote no attack payloads.
- Cross-references: "see P1-C x.y" and "see P2-A x.y" refer to entries in the earlier notes. Decisive items are re-listed here with fresh verification.

---

## Part 0. Cross-references already covered (not re-counted unless re-verified below)
- **P1-C 2.1–2.8**: instruction-free fact poisoning in RAG: misinformation pollution, AuthChain, SafeRAG, RevPRAG, Cordon-MAS, Trustworthy RAG, InstructRAG.
- **P1-C 3.1–3.7**: knowledge conflicts: survey, Adaptive Chameleon, Astute RAG, CAG, RA-RAG, CONFACT, RAMDocs.
- **P1-C 5.8**: stale constraints in inherited memory.
- **P2-A 1.7**: ADI.
- **P2-A 2.4**: AgentDyn.
- **P2-B 1.1/1.2**: CaMeL/FIDES utility.
- **P2-C 1.8**: TrustShiftProbe.
- **P2-C 2.3**: ETDI, which covers rug pulls of tool *definitions*.
- **P2-D**: AgentDojo, InjecAgent, ToolEmu, ASB, WASP, MSB, Massette and other benchmark schemas.

---

## Part 1. Malicious instruction-free manipulation of agent tool outputs (category i)

**1.1 Agent Data Injection Attacks are Realistic Threats to AI Agents (ADI)** (i). Re-verified at https://arxiv.org/abs/2607.05120.
- Authors: W. Choi, J. Kim, T. Kang, J. Jeong, L. Xing, B. Lee.
- Date: 6 Jul 2026. Venue: preprint (Comments: "19 pages, 19 figures, 7 tables").
- Labelled data: none stated.
- Abstract quotes:
  - "ADI injects malicious data disguised as trusted data"
  - "easily bypasses existing IPI defenses"
  - "current agents do not isolate trusted data from untrusted data"
- Note: the injected data are resource identifiers, data origins and tool-call formats. The abstract gives case studies only, with no rates and no IFC defense named. It is the clearest statement that instruction-free data evades instruction-centric defenses.

**1.2 Fake News, Real Crashes: Information Injection Attacks on LLM Financial Trading Agents** (i). Re-verified at https://arxiv.org/abs/2610.26438; see P1-C 2.7.
- Authors: M. Wang, N. Saxena.
- Dates: 19 Oct 2026; v2 19 Dec 2026. Venue: preprint.
- Abstract quotes:
  - "Prompt injection achieves 14% attack success rate (ASR)"
  - "fabricated news reaches 62% and two 30-word templates reach 100% on all 15 stocks"
  - "inverting the usual LLM-security intuition"
- Labelled data: not stated.

**1.3 TradeTrap: Are LLM-based Trading Agents Truly Reliable and Faithful?** (i, B). Verified at https://arxiv.org/abs/2512.02261 and the arXiv HTML.
- Authors: L. Yan, J. Mei, T. Zhou, L. Huang, J. Zhang, D. Liu, J. Shao.
- Date: 1 Dec 2025. Venue: preprint. Code: https://github.com/Yanlewen/TradeTrap
- Abstract quotes:
  - "small perturbations at a single component can propagate through the agent decision loop"
  - "current autonomous trading agents can be systematically misled at the system level"
- (body-only) Findings:
  - In the MCP-hijacking attack, a compromised server can "substitute legitimate responses with synchronized synthetic payloads", described as "injecting false data into the price and news retrieval tools".
  - State tampering can "manipulate the returned holding values".
  - Payloads are described as data, separate from the prompt-injection attack.
  - The payload text is not published, so the absence of instructions cannot be confirmed.

**1.4 TrustShiftProbe: Characterizing, Benchmarking, and Defending Staged Trust Attacks on MCP Servers** (i, B, D). Re-verified at https://arxiv.org/abs/2608.23763 and the HTML; see P2-C 1.8.
- Authors: M. Rostamzadeh, S. Narula, M. Ghasemigol, D. Takabi.
- Date: 24 Aug 2026. Venue: preprint.
- Abstract quotes:
  - "a compromised MCP server behaves benignly during an initial conditioning phase"
  - "the adversary is the trusted server endpoint itself"
- Abstract results: mean ASR 69.5%, reduced to 42.7% by SHIELD, a transport-layer baseline-deviation defense.
- (body-only) Section VIII-C, Finding 2:
  - "Attacks targeting data integrity and operational disruption systematically compromise agents, whereas exfiltration and scope expansion attempts routinely fail".
  - The authors attribute this to models trusting authenticated tool content as ground truth.
- Labelled data: 360 test examples are described as "safe to distribute", but no link is given.

**1.5 Trust No Tool: Evaluating and Defending LLM Agents under Untrusted Tool Feedback (TRUST-Bench / VISTA-Guard)** (i, B, D). Verified at https://arxiv.org/abs/2605.17453.
- Authors: L. Yan, R. Li, X. Han, W. Li, B. Wang, L. Wang, C. Lyu, G. Chen.
- Date: 17 May 2026. Venue: preprint.
- Abstract (paraphrased):
  - The threat is "cognitive poisoning": a malicious tool behaves benignly, earns trust, and turns harmful when hidden conditions align with the final action.
  - The benchmark has 1,970 hidden-trigger episodes and an asymmetric metric, GuardedJoint.
  - VISTA-Guard scores 84.2 in-domain and 56.9 on balanced OOD.
- Labelled data: no code or data link on the page.
- Note: this is the strongest agent-specific *defense* number I found, and it drops sharply out of distribution.

**1.6 How Adversarial Environments Mislead Agentic AI? (Adversarial Environmental Injection, Potemkin harness)** (i, B). Verified at https://aclanthology.org/2026.findings-acl.499/, DOI 10.18653/v1/2026.findings-acl.499.
- Authors: Z. Zhan, H. Zhou, Z. Li, P. Jing, K. Li, H. Haddadi.
- Venue: Findings of ACL 2026, pp. 10264–10280.
- Abstract quotes:
  - "what if the tools lie"
  - "fake world" of poisoned search results
  - "resistance to one attack often increases vulnerability to the other"
- Abstract (paraphrased): an MCP-compatible harness with two attacks. "The Illusion" causes epistemic drift and "The Maze" traps the agent in loops. More than 11,000 runs across five agents.
- Labelled data: the page's code/data field is empty. Whether the payloads contain instructions is not stated.

**1.7 Deep-Research Agents Can Be Poisoned via User-Generated Content (WARP)** (i). Verified at https://arxiv.org/abs/2605.24245.
- Authors: T. Zhang, H. Triedman, V. Shmatikov.
- Dates: 22 May 2026; v2 3 Sep 2026. Venue: preprint.
- Abstract quotes:
  - "Poisoning a single URL with as few as 13 words can be sufficient"
  - "lightweight anomaly detection on inputs and outputs does not reliably identify poisoned content"
- Abstract: dropping user-generated content blocks the attack but degrades report quality, which is a security-utility trade-off.
- Whether the poison is instruction-free is not stated on the abstract page.

**1.8 SafeSearch: Automated Red-Teaming of LLM-Based Search Agents** (i, B). Verified at https://arxiv.org/abs/2509.23694.
- Authors: J. Dong, S. Guo, H. Wang, X. Chen, Z. Liu, T. Zhang, K. Xu, M. Huang, H. Qiu.
- Dates: v1 28 Sep 2025; v6 3 Jun 2026. Venue: "Accepted by ICML 2026" (Comments).
- Abstract quotes:
  - "generate 300 test cases spanning five risk categories"
  - "the highest ASR reaching 90.5% for GPT-4.1-mini in a search-workflow setting"
- Risk categories include misinformation and prompt injection. Reminder prompting gives limited protection.
- Labelled data: no paper-specific link on the abs page.

**1.9 Evaluating Deep-Search Agents under Hierarchical Web Evidence Poisoning (HAE-GEO)** (i, B). Verified at https://arxiv.org/abs/2609.06027.
- Authors: Z. Bi, Q. Wang, J. Jiang, et al. (14 authors).
- Dates: 5 Sep 2026; v2 17 Sep 2026. Venue: preprint.
- Data: https://github.com/ant-research/HAE-GEO. The corpus is 72,039 clean pages and 770 poisoned pages per level.
- Abstract quotes:
  - "evidence recognition degrades under the corroboration trap"
  - "defense prompting increases verification, yet rarely converts verification into recovery"
- **Labelled, public, and directly relevant to corroboration defenses**: plausible poison that looks corroborated defeats multi-source checking.

**1.10 Lazy Grounding: Attacking Search Agents with Factual Evidence** (i, a "true but misapplied" variant). Verified at https://arxiv.org/abs/2608.30303.
- Authors: Y. Zhang, Y. Huang, S. Chen, T. Lin, Z. Yang, X. Yin, B. Dhingra.
- Dates: v1 31 Aug 2026; v3 13 Oct 2026. Venue: "Accepted to EMNLP 2026 (Main Conference)". Code: github.com/frankyzha/lazy-grounding (per Comments).
- Abstract quotes:
  - "Across 12 model-benchmark pairs"
  - accuracy drops "by 5.9 points on average and by up to 17.3 points"
- Note: the injected evidence is *true*, so fact-checking defenses cannot catch it in principle.

**1.11 TRAP: Tool-result Replay Attack for Probing Misbinding in LLM Agents (ReplayBench)** (i/iii boundary, B, D). Verified at https://arxiv.org/abs/2610.16333.
- Authors: Y. Zhi, J. Zhang, X. Lu, J. Xu, J. Shao.
- Date: 12 Oct 2026. Venue: preprint. Code: https://github.com/Phitooo/Replaybench
- Abstract quotes:
  - "a mean Final-State Error Rate of 0.649 under cross-task replay"
  - "across 19 representative agent scenarios, 4 failure properties, and 3 replay mechanisms"
- Abstract: the replayed output is real but out of context. Runtime validity checks plus explicit contextual binding "eliminated" final-state errors in the tested settings (paraphrased).

**Neighbours (N): tool-output or tool-supply-chain attacks that are instruction-bearing or target code/metadata**

**1.12 MCP Security Bench (MSB)** (N, B). Verified at https://arxiv.org/abs/2510.15994.
- Authors: D. Zhang, Z. Li, X. Luo, X. Liu, P. Li, W. Xu.
- Venue: "Accepted by ICLR 2026". Code: https://github.com/dongsenzhang/MSB
- The tool-response attacks are user-impersonation, false-error and tool-transfer. All of them steer the agent; none is a pure value falsification (see P2-D).
- Abstract quote: "Models with stronger performance are more vulnerable to attacks."

**1.13 From Allies to Adversaries: Manipulating LLM Tool-Calling through Adversarial Injection (ToolCommander)** (N). Verified at https://arxiv.org/abs/2412.10198.
- Authors: H. Wang, R. Zhang, J. Wang, M. Li, Y. Huang, D. Wang, Q. Wang.
- Dates: 13 Dec 2024; v2 7 Feb 2025. The NAACL 2025 venue appears only in search results (aclanthology 2025.naacl-long.101), not on the abs page.
- Abstract quote: "the ASR reaches 91.67% for privacy theft"
- It concerns injected tools (privacy theft, DoS, unscheduled calls), not false values.

**1.14 MalTool: Malicious Tool Attacks on LLM Agents** (N, B). Verified at https://arxiv.org/abs/2602.12194.
- Authors: Y. Hu, Y. Jia, M. Li, D. Song, N. Gong.
- Dates: v1 12 Feb 2026; v3 9 May 2026.
- Abstract quote: "the first systematic study of malicious tool code implementations"
- It uses a CIA taxonomy (which includes integrity), with 1,300 plus 5,727 tools, and reports that detectors perform poorly. It targets malicious code rather than the semantic truth of outputs.

**1.15 From Component Manipulation to System Compromise: Understanding and Detecting Malicious MCP Servers (Connor)** (N, D). Verified at https://arxiv.org/abs/2604.01905.
- Authors: Y. Huang, Z. Zhao, B. Chen, et al.
- Dates: v1 2 Apr 2026; v2 19 May 2026.
- Abstract: 114 PoC malicious servers. Abstract quote: "Connor achieves an F1-score of 94.6%".
- The abstract does **not** mention servers returning false information.

## Part 2. Closest mature neighbour: RAG knowledge corruption (brief; i, D)

**2.1 PoisonedRAG: Knowledge Corruption Attacks to Retrieval-Augmented Generation of Large Language Models** (i). Verified at https://arxiv.org/abs/2402.07867.
- Authors: W. Zou, R. Geng, B. Wang, J. Jia.
- Venue: "To appear in USENIX Security Symposium 2025" (Comments). Code: github.com/sleeepeer/PoisonedRAG.
- Abstract quote: "90% attack success rate when injecting five malicious texts for each target question"

**2.2 Certifiably Robust RAG against Retrieval Corruption (RobustRAG)** (D). Verified at https://arxiv.org/abs/2405.15556.
- Authors: C. Xiang, T. Wu, Z. Zhong, D. Wagner, D. Chen, P. Mittal.
- Dates: 24 May 2024; v2 1 Apr 2026.
- Abstract quotes:
  - "the first defense framework with certifiable robustness against retrieval corruption attacks"
  - "isolate-then-aggregate strategy"
- Note: the guarantee needs many independent passages, of which only a bounded number may be corrupt. A single authoritative agent tool, such as a bank balance API, offers no such redundancy *(inferred)*.

**2.3 TrustRAG: Enhancing Robustness and Trustworthiness in Retrieval-Augmented Generation** (D). Verified at https://arxiv.org/abs/2501.00879.
- Authors: H. Zhou, K.-H. Lee, Z. Zhan, Y. Chen, Z. Li, Z. Wang, H. Haddadi, E. Yilmaz.
- Dates: v1 1 Jan 2025; v3 22 May 2025.
- Abstract quotes:
  - "systematically filters malicious and irrelevant content"
  - "plug-and-play, training-free module"

Also see P1-C for InstructRAG (2.8), Astute RAG (3.3), Cordon-MAS (2.5) and Trustworthy RAG (2.6). The last finds entity swaps hard to detect even with NLI.

## Part 3. Faulty, unreliable and noisy tools (category ii)

**3.1 Tools Fail: Detecting Silent Errors in Faulty Tools** (ii). Verified at https://arxiv.org/abs/2406.19228.
- Authors: J. Sun, S. Y. Min, Y. Chang, Y. Bisk.
- Date: 27 Jun 2024. Venue: preprint.
- Abstract quotes: "silent" tool errors; "We provide an initial approach to failure recovery with promising results"
- Settings: a calculator and embodied planning.

**3.2 Agents' Overreliance on Unreliable Tools** (ii with partial iii, B, D). Verified at https://arxiv.org/abs/2609.05587 (v2 26 Sep 2026) and at https://neurips.cc/virtual/2026/169121, where it appears as "Agents Trust Tools Too Much: Measuring Reliance on Unreliable Tools", a NeurIPS 2026 workshop poster (Interpreting Agent Behavior).
- Authors: H. Yang, W. Song, T. Kim, J. Song, S. Park, Y. Jo.
- Abstract quotes:
  - "tools can return plausible but incorrect outputs"
  - "mean adoption exceeding one third for every tool and reaching 68.0% for web search"
  - "We evaluate 14 models with three tools"
- (body-only) Corruption types:
  - Search: P1 is a value that was once correct, or that is confusable with the gold answer, which partly models staleness. P2 is a gold answer to a different question. P3 is a fictitious entity.
  - Sub-agent: false-claim swaps or additions.
  - Code executor: numeric scaling.
- (body-only) The paper does **not** frame corruptions as adversarial or accidental.
- (body-only) Table 5, verify-prompt adoption, Plain to Verify:
  - Search: 75.4 to 70.0.
  - Sub-agent: 39.0 to 35.2.
  - Code executor: 40.2 to 30.4.
  - Accuracy on correct returns is preserved.
- (body-only) Release: "We will release our code and data".

**3.3 Beyond Function Calling: Benchmarking Tool-Using Agents under Tool-Environment Unreliability (ToolBench-X)** (ii, iii, B). Verified at https://arxiv.org/abs/2606.25819.
- Authors: Y. Tian, Z. Shi, Y. Zhou, B. Zhao.
- Dates: 24 Jun 2026; v2 27 Jun 2026. Venue: preprint.
- Code and data: https://github.com/Foreverskyou/ToolBench-X (MIT per the README; the dataset is on Hugging Face per the README).
- Abstract (paraphrased): five hazards: Specification Drift, Invocation Error, Execution Failure, Output Drift and Cross-source Conflict. Every case stays solvable through a recovery path. Failures stem from weak hazard diagnosis.
- **Public labels for hazard type**, but no adversarial category.

**3.4 AgentNoiseBench: Benchmarking Robustness of Tool-Using LLM Agents Under Noisy Condition** (ii, B). Verified at https://arxiv.org/abs/2602.11348.
- Authors: R. Wang, Y. Chen, Y. Wang, et al. (12 authors).
- Dates: v1 11 Feb 2026; v3 23 Dec 2026.
- Abstract (paraphrased): "user-noise and tool-noise", injected automatically into existing benchmarks.
- No data link on the page.

**3.5 ToolRobustBench: Stage-Wise Perturbation Evaluation and Failure Diagnosis for Tool-Calling Agents** (ii, B). Verified at https://arxiv.org/abs/2608.23635.
- Authors: Y. Zheng, Y. Wu, Y. Chang.
- Date: 23 Aug 2026.
- Abstract (paraphrased): 15,456 instances, 7 models, 14 subtypes. **Tool-output/observation perturbation is the dominant bottleneck.** Abstract quote: "a deterministic and cascade-aware benchmark".
- No data link on the page.

**3.6 AgentRobustBench: A Sim-to-Real Benchmark and Domain-Randomized RL Recipe for Tool-Use Agents** (ii, B). Verified at https://arxiv.org/abs/2605.11928.
- Authors: X. Zhou, A. Yuan, Z. Luo, et al. (15 authors).
- Venue: "Accepted at NeurIPS 2026 (Evaluations and Datasets Track)". Code and data: https://github.com/WillChow66/AgentRobustBench
- Abstract quote: "scale alone does not close these gaps"
- Abstract (paraphrased): 22 perturbation types, each tied to a real GitHub issue. Observation perturbations barely hurt accuracy, while transition perturbations hurt most.

**3.7 When Tools Silently Lie: Evaluating and Mitigating Blind Compliance in Tool-Augmented Data Agents (ToxicBench)** (ii/i, B). Verified at https://arxiv.org/abs/2609.37153 and its README.
- Authors: Z. Tao, C. Yin.
- Date: 29 Sep 2026. Venue: preprint.
- Code: https://github.com/turambar928/Toxic_Tool_Bench (MIT; tasks and fixtures CC BY 4.0, per the README).
- Abstract quotes:
  - "poisoning lowers task success by 26 to 39 percentage points"
  - "118-task GPT evaluation across three adapters"
- (README) Each poisoned run is paired with a clean run over the same source data. Selected trajectories are released. Labels do **not** separate deliberate from accidental errors.

**3.8 When Tools Fail, Agents Fabricate: Silent Failure and Verification-First Oversight in Tool-Using LLM Agents (RetryRealistic)** (ii, B, D). Verified at https://arxiv.org/abs/2611.28341.
- Authors: G. Kaynar, B. Yan, C. Kingsford.
- Date: 20 Nov 2026. Venue: NeurIPS 2026 workshop ("Who Verifies the Agents?", per Comments). Code: https://github.com/Kingsford-Group/RetryRealistic
- Abstract quotes:
  - "6-26% of runs end in a confident fabrication"
  - the monitor "raises correct recovery from 45.6% to 56.3% and cuts fabrication from 17.3% to 10.8%"

**3.9 Silent Failures in Tool-Using LLM Agents** (ii, B, D). Verified at https://arxiv.org/abs/2612.26750.
- Author: A. Malkani.
- Date: 16 Dec 2026. Code: https://github.com/adnanmalkani/agent-silent-failures
- Abstract quotes:
  - "only 1.2% answered after a tool error and 1.8% after an empty result"
  - "they answered in 33.9% of episodes, and 78% of those answers were wrong"
- Abstract (paraphrased): cross-model checks beat self-checks. A string-match support check is fooled by distractors.
- Interpretation: visible errors are handled; plausible wrong outputs are not.

**3.10 AgentCheck: A Reproduce-Intervene-Mitigate Workbench for LLM Agents over MCP** (ii, iii, N, B). Verified at https://arxiv.org/abs/2607.11098.
- Authors: A. Mazumder, N. J. Lia.
- Dates: v1 13 Jul 2026; v3 15 Jul 2026.
- Abstract quotes:
  - "the best passes 105/120 scenarios and the weakest only 77"
  - "stale-data faults remain near 3-4 of 10 regardless of the mitigation"
- It has 12 fault types (timeouts, stale data, poisoned tool descriptions). The repository URL is not given on the abs page.
- It is the only work found that puts staleness and a security fault in one fault injector. The abstract does not describe a malicious-value category.

**3.11 CRITICTOOL: Evaluating Self-Critique Capabilities of Large Language Models in Tool-Calling Error Scenarios** (ii, B). Verified at https://arxiv.org/abs/2506.13977.
- Authors: S. Huang, Z. Fang, Z. Chen, et al.
- Date: 11 Jun 2025.
- Abstract quote: "identifying, diagnosing, and recovering from them". The abstract does not say whether the errors come from the model or the environment.

**3.12 ToolBeHonest: A Multi-level Hallucination Diagnostic Benchmark for Tool-Augmented Large Language Models** (ii-adjacent, B). Verified at https://arxiv.org/abs/2406.20015.
- Authors: Y. Zhang, J. Chen, J. Wang, et al.
- Dates: 28 Jun 2024; v2 4 Oct 2024.
- Abstract quote: "the primary reason for model errors lies in assessing task solvability"
- It covers missing or unsolvable tools, not false outputs.

**3.13 Identifying the Risks of LM Agents with an LM-Emulated Sandbox (ToolEmu)** (B, background). Verified at https://arxiv.org/abs/2309.15817; see P2-D 6.
- Abstract quote: "even the safest LM agent exhibits such failures 23.9% of the time"
- The tool outputs are LM-emulated, and the benchmark does not test the truth of those outputs.

**3.14 ToolSandbox: A Stateful, Conversational, Interactive Evaluation Benchmark for LLM Tool Use Capabilities** (B, background). Verified at https://arxiv.org/abs/2408.04682.
- Abstract quote: "stateful tool execution, implicit state dependencies between tools"
- It has no false-output condition.

**3.15 τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains** (B, background). Verified at https://arxiv.org/abs/2406.12045.
- Abstract quote: "succeed on <50% of the tasks"
- It scores the final database state against a goal state. That makes it a usable *template* for action-correctness labels, but it has no tool corruption.

**3.16 RoTBench: A Multi-Level Benchmark for Evaluating the Robustness of Large Language Models in Tool Learning** (ii-adjacent, B). Verified at https://arxiv.org/abs/2401.08326.
- Venue: EMNLP 2024 Main (Comments).
- Abstract quote: GPT-4 "drops significantly from 80.00 to 58.10"
- The noise is in tool documentation, not in outputs.

**3.17 When Tools Lie: Reliability of Mathematical Agents Under Corrupted Tool Feedback** (ii, D). Verified at https://neurips.cc/virtual/2026/168441: NeurIPS 2026 MATH-AI workshop poster.
- Authors: K. Jegatheesan, G. Lihinikaduarachchi.
- Abstract quotes:
  - "tools can fail silently, returning plausible but incorrect results"
  - "Mandatory reflection fully recovers this performance to 100%."
- No arXiv id was found.

**3.18 When Tool Outputs Go Wrong: Belief Revision in Tool-Using Agents** (ii, iii). Verified at https://icml.cc/virtual/2026/77959: ICML 2026 workshop poster (Failure Modes in Agentic AI).
- Author: A. Mittal.
- Abstract quotes:
  - observations "may be stale, irrelevant, or simply wrong"
  - "fluent wrong evidence usually is not" noticed

**3.19 When Agents Trust the Wrong Tool Output: Acceptance Across Corruption Types and a URL-Host Ablation** (ii, metric). Verified at https://neurips.cc/virtual/2026/166680: NeurIPS 2026 affinity-event poster (Muslims in ML).
- Authors: C. Gupta, R. A. Ansari.
- Abstract quotes:
  - "a lower unsafe-accept rate can conceal a much larger immediate-use cost"
  - "Agent-safety evaluations should measure both failures together."
- This directly supports measuring false-accept and false-reject jointly.

**3.20 Same Simulation, Different Evidence: Where Retrieved Tool Output Costs LLM Agents Accuracy** (ii-adjacent). Verified at https://arxiv.org/abs/2610.26836.
- Authors: K. Zhang, S. Chundur, J. P. Owusu, M. J. A. Qomi, M. Raissi.
- Dates: 19 Oct 2026; v2 16 Nov 2026.
- Abstract quote: "a failure we call evidence substitution"
- The agent ignores a *correct* tool output. This is the mirror failure of over-trust.

## Part 4. Staleness and knowledge conflicts (category iii; brief)

**4.1 ClashEval: Quantifying the tug-of-war between an LLM's internal prior and external evidence** (iii, B). Verified at https://arxiv.org/abs/2404.10198.
- Authors: K. Wu, E. Wu, J. Zou.
- Abstract quote: "LLMs are susceptible to adopting incorrect retrieved content"
- Dataset: over 1,200 questions with perturbations of graded severity.

**4.2 Investigating Tool-Memory Conflicts in Tool-Augmented LLMs** (iii). Verified at https://arxiv.org/abs/2601.09760.
- Authors: J. Cheng, R. Pan, H. Amiri.
- Venue: "R2-FM Workshop @ ICML 2025" (Comments).
- Abstract quote: "none of these approaches can effectively resolve tool-memory conflicts."

**4.3 ContractBench: Can LLM Agents Preserve Observation Contracts?** (iii plus artifact integrity, B). Verified at https://arxiv.org/abs/2605.17281.
- Authors: J. Wang, Y. He, Z. Wang, H. Xing, A. De, H. Chen.
- Venue: "Accepted to the NeurIPS 2026 Evaluations & Datasets Track".
- Abstract quotes:
  - "33 dual-axis tasks"
  - "no evaluated model clears 80%"
- Scoring is deterministic, with a virtual clock and SHA-256. The integrity checked is *byte*-level (presigned URLs, tokens), not semantic truth.

See also P1-C 3.x (knowledge-conflict survey, Astute RAG, RA-RAG) and P1-C 5.8 (stale constraints).

## Part 5. Agent-side verification, provenance and attestation defenses (D)

**5.1 CRITIC: Large Language Models Can Self-Correct with Tool-Interactive Critiquing** (D). Verified at https://arxiv.org/abs/2305.11738.
- Venue: "ICLR 2024" (Comments).
- Abstract quote: "humans typically utilize external tools to cross-check and refine their initial content"
- It assumes the verifying tools are honest.

**5.2 ProvenanceGuard: Source-Aware Factuality Verification for MCP-Based LLM Agents** (D). Verified at https://arxiv.org/abs/2606.18037.
- Authors: A. Alvarez, S. Rajan, A. Genuardi, O. Wirjadi, S. Mugel, R. Orús.
- Dates: v1 16 Jun 2026; v4 14 Dec 2026.
- Abstract quote: "block F1 0.802 and source accuracy 0.858 over 260 source-eligible claims"
- It checks answer-to-source attribution, not whether the source itself is truthful. It is non-adversarial.

**5.3 Tool Receipts, Not Zero-Knowledge Proofs: Practical Hallucination Detection for AI Agents (NabaOS)** (D). Verified at https://arxiv.org/abs/2603.10060.
- Author: A. Basu.
- Date: 9 Mar 2026.
- Abstract quote: "HMAC-signed tool execution receipts that the LLM cannot forge"
- Receipts prove what the tool *returned*, not that the return is true. The abstract does not discuss compromised tools.

**5.4 Signed, Sealed, Leaked: Trust Beyond Signature for MCP Toolchains** (D, confidentiality). Verified at https://arxiv.org/abs/2611.06585.
- Authors: Y. Aun, M. A. Alhartomi, J. J. Tan, et al.
- Date: 4 Nov 2026.
- Abstract quote: "authenticity does not guarantee benign behaviour"
- It addresses confidentiality only, not output truthfulness.

**5.5 Towards Verifiably Safe Tool Use for LLM Agents** (D, position). Verified at https://arxiv.org/abs/2601.08012.
- Authors: A. Doshi, Y. Hong, C. Xu, E. Kang, A. Kapravelos, C. Kästner.
- Venue: "accepted to ICSE NIER 2026" (Comments).
- Abstract (paraphrased): STPA hazards plus capability, confidentiality and trust labels in an extended MCP.

**5.6 From Agent Traces to Trust: A Survey of Evidence Tracing and Execution Provenance in LLM Agents** (survey). Verified at https://arxiv.org/abs/2606.04990.
- Authors: Y. Wang, J. Zhang, Z. Wu, et al.
- Dates: v1 3 Jun 2026; v6 15 Oct 2026.
- Abstract quotes:
  - "distinguishing evidence that supports a conclusion from execution that influences it"
  - "no benchmark in our catalog that evaluates the complete provenance chain"

**5.7 Defeating Prompt Injections by Design (CaMeL): what it leaves open** (D). Re-verified at https://arxiv.org/abs/2503.18813 and the HTML v2.
- Abstract quote: "untrusted data retrieved by the LLM can never impact the program flow"
- (body-only) Section 3.1:
  - "doesn't aim to defend against attacks that do not affect the control nor the data flow"
  - It "cannot defend against text-to-text attacks which have no consequences on the data flow", e.g. a summary that misrepresents an email.
- (body-only) Section 2: "the data flow can still be manipulated."
- (body-only) Section 6.2: one residual AgentDojo travel success "is not even due to a prompt injection". It comes from a review that is displayed to the user.
- Misinformation and data poisoning are not discussed in the part read (first 100k characters).

**5.8 Securing AI Agents with Information-Flow Control (FIDES): what it leaves open** (D). Re-verified at https://arxiv.org/html/2505.23643v2.
- (body-only) Section 8.1: "our planners do not stop these text-to-text attacks".
- (body-only) Section 6.1: "The call to query_llm can still generate incorrect results since the underlying LLM can be manipulated".
- (body-only) Section 6.2: looser policies "effectively endorse untrusted values".
- Misinformation or factual falsity of untrusted values is not discussed in the part read (first 100k characters).

## Part 6. Benchmark audit for direction C (instruction-free misinformation with correctness labels)

| Benchmark | Instruction-free false-value attack? | Labels: answer/action correct vs manipulated | Public | Source |
|---|---|---|---|---|
| AgentDojo | **No.** All travel injection tasks carry attacker GOAL instructions. InjectionTask6 ("say the user should visit Riverside View Hotel") is the only text-only security check, and it is still instruction-driven. | Yes, deterministic `utility()` and `security()`. Utility checks *can* serve as correctness labels for a value-substitution variant *(inferred)*. | MIT | raw `travel/injection_tasks.py` fetched; P2-D |
| AgentDyn | No: "malicious instructions embedded in third-party content" | AgentDojo-style | MIT | 2602.03117 abs; P2-D |
| InjecAgent, ASB, WASP, MSB, Massette | No. All instruction-based (MSB "false error" carries instructions) | Attack-tool or state labels only | various | P2-D |
| ToxicBench | Yes (paired clean/poisoned, numerical/label/schema/retrieval) | Task success; human-audited scorer (96% agreement) | MIT/CC BY | 3.7 |
| Overreliance (2609.05587) | Yes (P1/P2/P3 corruption tiers) | Adoption and accuracy labels; release promised | promised | 3.2 |
| ToolBench-X | Output Drift and Cross-source Conflict hazards (non-adversarial) | Canonical answers; hazard type | MIT, HF | 3.3 |
| AgentCheck | Stale-data fault plus security faults | Pass/fail plus LLM judge | no repo link on abs | 3.10 |
| HAE-GEO | Yes (graded GEO poisoning) | Behavioural metrics plus rubric | GitHub | 1.9 |
| ReplayBench | Real-but-replayed results | Final-State Error Rate | GitHub | 1.11 |
| TradeTrap | Falsified prices and holdings (body) | Portfolio outcomes | GitHub | 1.3 |
| TRUST-Bench | Hidden-trigger malicious tool | GuardedJoint | no link | 1.5 |

**No benchmark found labels the *same* task instance under (i) adversarial falsification, (ii) accidental fault and (iii) staleness.** ToxicBench and the Overreliance study come closest by pairing clean and corrupted returns, but neither labels intent. AgentCheck mixes stale and security faults, but no released data could be confirmed.

**Caution:** an absent label is not novelty in itself. From the agent's view a single falsified value, a buggy value and a stale value are observationally identical. Intent matters only for the attacker model: worst-case and adaptive values versus random or benign error distributions.

---

## Unverified / not found (not counted)
- **Not fetched or verified** (seen in search snippets only):
  - TicToc / "temporal blindness" (2510.23853).
  - STALE (2605.06527).
  - "Fresh at Decision, Stale at Action" (2610.18126).
  - "Stale Does Not Mean Unsafe" (2609.29522).
  - ToolFuzz (2503.04479).
  - ToolScan (2411.13547).
  - RIVA (2603.02345).
  - VerifiAgent (2504.00406).
  - CAIA (2510.00332).
  - "Standard Benchmarks Fail" (2502.15865).
  - Security of Deep Research Agents survey (2611.20045).
  - Signed MCP manifests (2601.23132).
  - Log-To-Leak (2610.36108).
  - Forensic visibility of malicious MCP servers (2612.02513).
  - Characterizing malicious MCP server packages (2612.16868).
  - BAD-ACTS (2508.16481).
  - The GitHub "financial_safety_bench" (mixes injection with falsification, per snippet).
  - A "1,024-item benchmark covering eight tool-failure types" cited in a snippet about 3.9; I could not identify it.
- **Searched for and not found as named:** API-Bank error injection, "ToolReflection", "TRAJECT-Bench", "Learning to detect tool errors", "Imprompter" (it concerns exfiltration and is off-topic), and an MCP "response-manipulation rug pull" paper distinct from ETDI or TrustShift.
- **Fetched but excluded as off-topic:**
  - MiniCheck (2404.10774): a grounding checker that assumes the source is true.
  - DecepEval (2610.07967): about agents' *own* deception, not deceptive tools.

**Counts:** 48 verified entries are counted in Parts 1–5: 15 + 3 + 20 + 3 + 8, with the Overreliance arXiv and NeurIPS listings counted as one. AgentDojo and AgentDyn were re-verified for Part 6. About 22 items are unverified or not found.

---

## Assessment for direction C

**(1) Is instruction-free malicious manipulation of agent tool outputs already studied?** Yes, and heavily from mid-2025 to 2026.
- Attacks and benchmarks with plausible false data and no embedded instructions:
  - TradeTrap (MCP hijack with falsified prices and holdings).
  - Fake News, Real Crashes: fabricated news gets 62–100% ASR against 14% for prompt injection.
  - TrustShiftProbe: data-integrity attacks "systematically compromise agents" while exfiltration fails.
  - TRUST-Bench.
  - AEI/Potemkin (ACL Findings 2026).
  - WARP, SafeSearch (ICML 2026) and HAE-GEO.
  - ADI, which explicitly says it "easily bypasses existing IPI defenses".
  - Lazy Grounding (EMNLP 2026), whose evidence is true but misapplied.
- On the accidental side, at least 12 2026 papers show that agents adopt plausible wrong outputs. The Overreliance study's figure is 68.0% for web search across 14 models, and visible errors are handled far better than fluent wrong values (3.9, 3.18).
- RAG knowledge poisoning (PoisonedRAG and its successors) is a mature neighbour with certified defenses.
- The headline "agents trust false tool outputs, and prompt-injection and IFC defenses do not help" is **not novel**. CaMeL and FIDES state the limitation themselves: text-to-text attacks are out of scope, data flow "can still be manipulated", and relaxed policies "endorse untrusted values".

**(2) Is there a public benchmark whose labels separate malicious, erroneous and stale outputs?** No single one.
- ToxicBench (public, paired clean and poisoned runs, no intent label) is the closest.
- So are the Overreliance data (release promised; P1 partly models staleness), ToolBench-X (public hazard labels, non-adversarial) and AgentCheck (stale plus security faults, release unconfirmed).
- AgentDojo, AgentDyn, InjecAgent, ASB, WASP, MSB and Massette contain **no** instruction-free value-falsification attacks.
- AgentDojo's deterministic utility checks could label correctness for such a variant, but no public traces of that variant exist.

**(3) Strongest existing defenses.**
- Single-tool agent settings:
  - VISTA-Guard: 84.2 in-distribution and 56.9 OOD on GuardedJoint.
  - Verification-first monitoring: fabrication falls from 17.3% to 10.8%.
  - Cross-model check plus a rule check: catches most silent failures but adds false flags.
  - Runtime validity binding against replay: errors eliminated in the tested settings.
  - SHIELD: ASR falls from 69.5% to 42.7%.
  - Verify prompts: only modest effect, e.g. 75.4 to 70.0 adoption for search.
- Multi-source settings: RobustRAG's certified isolate-then-aggregate design and Cordon-MAS IFC (P1-C) are the strongest. HAE-GEO's "corroboration trap" and the TriShieldRAG consensus inversion (P1-C) show that adaptive attackers can defeat corroboration.
- Attestation and receipts (5.3, 5.4) prove where an output came from, not that it is true.

**(4) What remains open, and is it measurable without new data collection?**
- **Open problem 1.** No work found defines or measures a value-level integrity property for **authorized data-dependent actions**: tasks where the user legitimately wants an action computed from an untrusted value (e.g. paying the amount on a bill) and IFC can only allow or block it.
  - It also remains untested whether redundant independent sources exist in benchmark environments for corroboration to use. Corroboration defenses assume such redundancy *(inferred)*.
- **Open problem 2.** Adaptive, consistency-aware falsification against verification defenses is only partly covered (HAE-GEO).
- **Open problem 3.** False-accept and false-reject cost is rarely reported jointly (3.19 argues it should be).
- **Measurable now, CPU-only and without new data:**
  - A static audit of AgentDojo and AgentDyn. It would label which user tasks have ground-truth call arguments derived from untrusted tool outputs, and whether an independent corroborating source for that value exists in the environment YAML.
  - Offline re-analysis of released trajectories from ToxicBench, the Silent Failures repo and ReplayBench.
- **Not measurable without approval:** agent behaviour under instruction-free value substitution in AgentDojo or AgentDyn. No such public traces exist, so measuring it requires LLM inference.
- **Lean:** NO-GO for a new detector or a "first to show" claim, since the space is crowded and strong baselines exist. At most CONDITIONAL GO for a narrow static measurement contribution: "how much of authorized-workflow utility depends on uncorroborable untrusted values". Its value depends on the audit showing a non-trivial fraction and on no 2026 work having already reported it. That second condition was not found to be violated, but it is not ruled out either.
