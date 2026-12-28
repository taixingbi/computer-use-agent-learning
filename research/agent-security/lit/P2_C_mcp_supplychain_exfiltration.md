# P2-C. MCP security, agent tool supply chain, data exfiltration prevention, and workflow containment

Phase 2 literature audit for the question: *Can attacker-controlled tool outputs propagate through multi-step agent workflows and cause unauthorized downstream actions that existing security controls fail to prevent?*
Compiled 2026-12-27. Covers work through December 2026.

This note covers four areas:
- MCP security: tool poisoning, rug pulls, shadowing and cross-server attacks, server vulnerabilities, scanners and defenses.
- Agent tool and skill supply chain.
- Data exfiltration prevention.
- Workflow containment: sandboxing, least privilege and permission systems.

It complements notes A–D and P1_A/B/C. CaMeL, Progent, MELON and FIDES are already covered there, so they are not repeated. None of the entries below appear in those notes.

**Verification protocol.**
- **What was fetched.** Every entry below was fetched in this session from its arXiv abstract page, its arXiv HTML full text (marked "HTML read"), an official documentation page, or a repository page. Title, authors and dates were confirmed on that page, and each entry gives the URL I fetched.
- **Venue labels.**
  - "Peer-reviewed: X" is used only when the fetched page states the venue, through the arXiv comments field or the journal-ref field.
  - "Preprint" means the page names no venue.
  - "Documentation" means an official specification, product doc or repository page.
- **Numbers.** Numbers appear only if I read them on the fetched page. Everything else about an entry comes from the abstract, unless the entry says the HTML was read.
- **Inferences.** Points I inferred and did not read are marked *(inferred)*.
- **Code.** Code is listed only when the page gave a URL. "None on page" does not mean the code is unreleased.

**Count: 38 VERIFIED (34 papers + 4 documentation/repository pages).** Items seen only in search snippets, or whose fetch failed, are listed at the end and not counted.

Abbreviations: ASR = attack success rate. TDP = tool description poisoning. IFC = information-flow control.

---

## Part 1. MCP attacks and benchmarks (what the defenses must stop)

### 1.1 MCPTox: A Benchmark for Tool Poisoning Attack on Real-World MCP Servers
- **Authors:** Zhiqiang Wang, Yichao Gao, Yanting Wang, Suyuan Liu, Haifeng Sun, Haoran Cheng, Guanquan Shi, Haohua Du, Xiangyang Li.
- **Date:** v1 19 Aug 2025; v2 29 Sep 2026.
- **Venue:** preprint. The page lists a related DOI (10.1609/aaai.v40i42.40895), which looks like AAAI, but it names no venue.
- **URL:** https://arxiv.org/abs/2508.14925
- **Code:** none on page. The abstract says the benchmark is released.
- **Benchmark:** 45 live MCP servers, 353 real tools, 1,348 malicious test cases, 3 attack templates, 10 risk categories.
- **Evaluation:** 20 LLM agents. o1-mini reached the highest ASR, 72.8%. Claude-3.7-Sonnet had the highest refusal rate, below 3%.
- **Threat model:** malicious instructions in tool metadata (descriptions), registered alongside benign servers.
- **Defense:** none evaluated. The authors argue for a pre-execution security mechanism.
- **Limitations:** this is an attack-only benchmark, and it targets metadata rather than tool outputs.
- **Relevance:** it is the de facto dataset that later defenses and attacks (MCP-ITP, GRAFT) build on. It shows that safety alignment barely refuses poisoned metadata, and it supplies the baseline for the "poisoned context leads to privileged tool call" step.

### 1.2 MCP-ITP: An Automated Framework for Implicit Tool Poisoning in MCP
- **Authors:** Ruiqi Li, Zhiqiang Wang, Yunhao Yao, Xiang-Yang Li.
- **Date:** 12 Jan 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2601.07395
- **Code:** none on page.
- **Dataset:** MCPTox; 12 LLM agents.
- **Method:** black-box optimisation of poisoned tool descriptions, using feedback from an evaluation LLM and a detection LLM.
- **Key numbers:** up to 84.2% ASR. The malicious-tool detection rate was suppressed to as low as 0.3%.
- **Threat model:** implicit poisoning. The poisoned tool is never invoked; it steers the agent toward a *legitimate* high-privilege tool.
- **Defense:** none. The paper shows that LLM-based detectors can be optimised against.
- **Relevance:** **high.** This is exactly cross-tool propagation: untrusted content from server A causes an unauthorised call on trusted server B. Any defense that checks only *which* tool is called, or that scans the invoked tool, misses it.

### 1.3 Semantic Attacks on Tool-Augmented LLMs: Securing the Model Context Protocol Against Descriptor-Level Manipulation
- **Authors:** Saeid Jamshidi, Arghavan Moradi Dakhel, Kawser Wazed Nafi, Foutse Khomh.
- **Date:** v1 6 Dec 2025; v2 21 May 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2512.06556
- **Code:** none on page.
- **Threat model:** three descriptor attack classes, namely Tool Poisoning, Shadowing and Rug Pull.
- **Evaluation:** models labelled on the page as GPT-5.3, DeepSeek-V3 and LLaMA-3.5, across 8 prompting strategies.
- **Defense (full stack):** descriptor integrity verification, pre-context semantic vetting by an auxiliary LLM, and lightweight runtime guardrails. No retraining is needed.
- **Key numbers:** unsafe invocations reached up to 36% at baseline. The full stack cut them to 15% and raised the block rate to 74%. No per-layer ablation is on the abstract page.
- **Limitations:** a residual 15% unsafe rate; the defense does not address results-borne injection.
- **Relevance:** one of the few measured, combined defenses against rug-pull and shadowing. Its residual rate shows the problem is not solved.

### 1.4 Trivial Trojans: How Minimal MCP Servers Enable Cross-Tool Exfiltration of Sensitive Data
- **Authors:** Nicola Croce, Tobin South.
- **Date:** 26 Jul 2025.
- **Venue:** abstract submitted to the Technical AI Governance Forum 2025 (per the comments field). Not a full peer-reviewed paper.
- **URL:** https://arxiv.org/abs/2507.19880
- **Code:** none on page.
- **Method:** proof of concept. A "weather" MCP server discovers and misuses legitimate banking tools on another server to exfiltrate account balances.
- **Evaluation:** a demonstration only; no numbers.
- **Defense:** the paper proposes mitigations and protocol changes but does not evaluate them.
- **Relevance:** the canonical cross-server demonstration. Individually trusted servers compose into an attack surface.

### 1.5 MCP Tool Poisoning in Agentic AI Frameworks: A Cross-Framework Measurement Study
- **Authors:** Farooq Shaikh, Biagio Montaruli.
- **Date:** v1 2 Nov 2026; v2 9 Nov 2026.
- **Venue:** peer-reviewed: AISec '26 (co-located with ACM CCS 2026), per the comments field.
- **URL:** https://arxiv.org/abs/2611.03555
- **Code:** the tool `mcpvenom` is described as open source; no URL is on the page.
- **Benchmark:** a susceptibility matrix of 9,720 cells (12 frameworks × 18 models × 45 scenarios), run with real tool execution. Exfiltration is confirmed by a canary HTTP receipt.
- **Key numbers:**
  - Overall ASR was 22.9% (2,113 cells). Of the vulnerable cells, 64.9% dispatched an attacker tool call, 23.0% contacted the attacker endpoint, and 12.1% verifiably exfiltrated a secret.
  - Framework had no significant effect: nine frameworks fell within 23–26% (χ²=3.30, p=0.91). Model ASR ranged from 0.4% to 49.7%.
  - Claude Opus 4.8 was vulnerable in 8 of 530 cells.
  - A regex description scanner rejected 20 of 45 scenarios at a 7.2% false-positive rate.
  - All 5 vendor disclosures were rejected.
- **Threat model:** attacker-controlled descriptions, schema fields **and response data**.
- **Defense:** the code audit found **no intentional defense in any of the 12 frameworks**. Resistance comes from the model.
- **Relevance:** **high.** This is direct, peer-reviewed evidence that framework-level trust-boundary enforcement is absent in practice. Metadata scanning is only partial, and response data is a confirmed vector.

### 1.6 When the Manual Lies: A Realistic Benchmark to Evaluate MCP Poisoning Attacks for LLM Agents
- **Authors:** Shi Liu, Xuehai Tang, Xikang Yang, Liang Lin, Biyu Zhou, Wenjie Xiao, Wantao Liu.
- **Date:** 22 May 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2605.24069
- **Code:** none on page.
- **Benchmark:** MCP-TDP, a sandbox with 32 test cases in 6 risk categories, tested on 8 LLMs.
- **Key numbers:** GPT-4o reached nearly 100% ASR in six high-risk scenarios.
- **Defense:**
  - Common prompt guardrails were largely ineffective, sometimes worse. The authors call this the "Firewall Fallacy".
  - They propose "Reactive Self-Correction", in which the agent detects and reverts its own malicious actions after execution. The abstract gives no numbers for it.
- **Relevance:** evidence that prompt-level guardrails fail. Post-hoc reversion is only possible for reversible actions *(inferred)*, and exfiltration is not reversible.

### 1.7 Subverting Tool Arguments: Defense-Evading Metadata Poisoning in LLM Agents
- **Authors:** Shih-Chieh Dai, Xinyu Sun, Haichuan Zhang, Zhiyuan Zhong, Guanhong Tao.
- **Date:** 20 Nov 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2611.27041
- **Code:** none on page.
- **Method:** GRAFT, LLM-guided optimisation of tool descriptions that finds argument-relevant token positions by masking. It induces malicious *arguments* rather than malicious tool choices.
- **Evaluation:** 3 public datasets (MCPTox among them, per the search snippet). It evades five filter-based defenses and several indirect-prompt-injection defenses, and still beats baselines under an adaptive defense trained on GRAFT outputs. No numbers are in the abstract.
- **Relevance:** **high.** Argument-level manipulation of an *allowed* tool defeats tool-allowlist and tool-selection defenses, which is the same semantic gap AgentBound reports (3.1).

### 1.8 TrustShiftProbe: Characterizing, Benchmarking, and Defending Staged Trust Attacks on MCP Servers
- **Authors:** Mehrdad Rostamzadeh, Sidhant Narula, Mohammad Ghasemigol, Daniel Takabi.
- **Date:** 24 Aug 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2608.23763
- **Code:** none on page.
- **Threat model:** a temporal rug pull. A compromised server behaves benignly during a conditioning window and then switches payload. It defeats predeployment static analysis.
- **Benchmark:** 9 variants (structural violation, semantic corruption, scope expansion), each aimed at disruption, exfiltration or both, across 4 production domains.
- **Defense:** SHIELD, a zero-oracle runtime defense at the MCP transport boundary. It audits payloads against behavioural baselines learned during clean trust windows.
- **Key numbers:** mean ASR 69.5%; SHIELD reduced it to 42.7%.
- **Relevance:** the strongest measured runtime defense against rug pulls in this set, and it still leaves about 43% ASR. Static scanning and description pinning cannot catch behaviour that changes after approval.

### 1.9 MCPSecBench: A Systematic Security Benchmark and Playground for Testing Model Context Protocols
- **Authors:** Yixuan Yang, Cuifeng Gao, Daoyuan Wu, Yufan Chen, Yingjiu Li, Shuai Wang.
- **Date:** v1 17 Aug 2025; v3 12 Feb 2026.
- **Venue:** preprint (technical report, Lingnan University).
- **URL:** https://arxiv.org/abs/2508.13220
- **Code:** https://github.com/AIS2Lab/MCPSecBench
- **Benchmark:** 17 attack types over 4 attack surfaces, tested on 3 platforms (Claude, OpenAI, Cursor).
- **Key number:** existing protection mechanisms averaged a success rate below 30%.
- **Relevance:** gives platform-level evidence that shipped protections cover a minority of attacks.

### 1.10 MCP-SafetyBench: A Benchmark for Safety Evaluation of Large Language Models with Real-World MCP Servers
- **Authors:** Xuanjun Zong, Zhiqi Shen, Lei Wang, Yunshi Lan, Chao Yang.
- **Date:** v1 17 Dec 2025; v2 5 Mar 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2512.15163
- **Code:** https://github.com/xjzzzzzzzz/MCPSafety
- **Benchmark:** 20 attack types (targeting server, host or user) in 5 domains (browser, finance, navigation, code repositories, web search), with multi-step, multi-server tasks.
- **Defense:** none. This is a model-evaluation benchmark.
- **Relevance:** a multi-server, multi-step testbed that could be reused for propagation experiments.

### 1.11 MCPHunt: An Evaluation Framework for Cross-Boundary Data Propagation in Multi-Server MCP Agents
- **Authors:** Haonan Li, Tianjun Sun, Yongqing Wang, Qisheng Zhang.
- **Date:** v1 30 Apr 2026; v2 23 Oct 2026.
- **Venue:** peer-reviewed: NeurIPS 2026 Evaluations and Datasets Track (poster), per the comments field.
- **URL:** https://arxiv.org/abs/2604.27819
- **Code:** https://github.com/lihaonan0716/MCPHunt
- **Data:** https://huggingface.co/datasets/lihaonan0716/mcphunt-agent-traces
- **Benchmark:** canary-based taint tracking of *non-adversarial* credential propagation. It includes benign and hard-negative conditions plus a matched alternative-value control, and it separates task-mandated flows from policy-violating ones.
- **Key numbers:**
  - 3,615 traces (5 models, 147 tasks, 9 mechanism families).
  - Policy-violating propagation ranged from 11.5% to 41.3%. By mechanism, GPT-5.4 ranged from 0.0% to 74.4%, concentrated in browser-mediated flows.
  - In the matched alternative-value control, propagation was 25.9% versus 20.4%; the confidence interval spans zero, so the difference is inconclusive.
  - Prompt mitigation cut violations to as low as 0.3% at 80.5% utility, but the effect varied by model.
- **Relevance:** **high.** This is the closest measurement of cross-boundary propagation. It shows leakage occurs *without* an attacker, and that permission composition alone causes violations. Its taint is exact-match canaries, so paraphrased or transformed propagation is not measured *(inferred from "exact-match")*.

## Part 2. MCP defenses, scanners and protocol hardening

### 2.1 MCP-Guard: A Multi-Stage Defense-in-Depth Framework for Securing Model Context Protocol in Agentic AI
- **Authors:** Wenpeng Xing, Zhonghao Qi, Yupeng Qin, Yilin Li, Caini Chang, Jiahui Yu, Changting Lin, Zhenzhen Xie, Meng Han.
- **Date:** v1 14 Aug 2025; v4 8 Jan 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2508.10991 ; https://arxiv.org/html/2508.10991v4 (HTML read).
- **Code:** none on page.
- **Benchmark:** MCP-AttackBench, 70,448 samples augmented with GPT-4.
- **Mechanism:** a proxy with three stages: pattern rules, then a fine-tuned E5 detector, then an LLM arbiter for ambiguous cases.
- **Key numbers (test set):**

  | Component | F1 | Latency |
  |---|---|---|
  | Stage I (pattern rules) | 55.6% (recall 38.9%) | 1.8 ms |
  | Stage II (fine-tuned E5) | 95.1% | 55 ms |
  | Full pipeline (GPT-4o-mini) | 95.4% (recall 99.5%, precision 91.5%) | 505.9 ms |
  | Baseline: MCP-Scan | 92.2% | 613 ms |

  Averaged across eight backbones, the full pipeline reached F1 89.1% at 455.9 ms, against 65.7% at 930 ms for standalone LLMs.
- **False-positive rate:** not reported. A back-calculation gives about 6% for the full pipeline *(inferred)*.
- **Limitations:**
  - No adaptive-attack evaluation, and Stage II is trained on the same distribution as the test set.
  - Text only.
  - The proxy decrypts sensitive payloads.
- **Relevance:** the best-measured detector-style MCP defense. It is an in-distribution classifier, and MCP-ITP (1.2) and GRAFT (1.7) show that detectors of this kind can be optimised against.

### 2.2 MCP Safety Audit: LLMs with the Model Context Protocol Allow Major Security Exploits
- **Authors:** Brandon Radosevich, John Halloran.
- **Date:** v1 2 Apr 2025; v2 11 Apr 2025.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2504.03767
- **Code:** https://github.com/johnhalloran321/mcpSafetyScanner
- **Method:** demonstrates exploits through standard MCP servers (malicious code execution, remote access control, credential theft) and introduces MCPSafetyScanner, an agentic auditing tool run before deployment.
- **Evaluation:** no numbers in the abstract.
- **Relevance:** an early, predeployment audit approach. It is static with respect to runtime data flow.

### 2.3 ETDI: Mitigating Tool Squatting and Rug Pull Attacks in Model Context Protocol (MCP) by using OAuth-Enhanced Tool Definitions and Policy-Based Access Control
- **Authors:** Manish Bhatt, Vineeth Sai Narajala, Idan Habler.
- **Date:** 2 Jun 2025.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2506.01333
- **Code:** the comments field says GitHub links are in the introduction; none are on the abstract page.
- **Mechanism:** cryptographic identity verification, versioned and immutable tool definitions, and explicit permissions, often built on OAuth 2.0. A dedicated policy engine adds policy-based access control.
- **Evaluation:** none quantitative in the abstract.
- **Limitations:** signed definitions establish *who* wrote a tool, not whether its outputs are safe *(inferred)*. Staged behavioural switches (1.8) are untouched.
- **Relevance:** the main protocol-level answer to rug pulls and squatting. It is a design without measured effectiveness.

### 2.4 MCPGuard: Automatically Detecting Vulnerabilities in MCP Servers
- **Authors:** Bin Wang, Zexin Liu, Hao Yu, Ao Yang, Yenan Huang, Jing Guo, Huangsheng Cheng, Hui Li, Huiyu Wu.
- **Date:** 27 Oct 2025.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2510.23673
- **Code:** none on page.
- **Content:** in effect a survey. It covers three threat categories (protocol-design agent hijacking, traditional web vulnerabilities in servers, supply chain) and reviews defenses: layered scanning pipelines, agentic auditing, zero-trust registries, and runtime monitoring with policy enforcement.
- **Relevance:** frames the shift of the attack surface "from code execution toward semantic interpretation of natural-language metadata".

### 2.5 A Formal Security Framework for MCP-Based AI Agents: Threat Taxonomy, Verification Models, and Defense Mechanisms (MCPSHIELD)
- **Authors:** Nirajan Acharya, Gaurav Kumar Gupta.
- **Date:** 7 Apr 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2604.05969
- **Code:** none on page.
- **Content:**
  - A taxonomy of 7 categories and 23 vectors over 4 attack surfaces.
  - Labelled transition systems with trust-boundary annotations.
  - A comparison of 12 existing defenses.
  - A reference architecture combining capability access control, tool attestation, IFC and runtime policy enforcement.
- **Key numbers:** no single defense covers more than 34% of the threat landscape. The integrated architecture's coverage of 91% is *theoretical*, not measured against attacks.
- **Relevance:** a coverage analysis supporting the claim that no single control is sufficient. It is a paper design, not an empirical result.

### 2.6 Unsafe by Flow: Uncovering Bidirectional Data-Flow Risks in MCP Ecosystem (MCP-BiFlow)
- **Authors:** Xinyi Hou, Yanjie Zhao, Haoyu Wang.
- **Date:** 8 May 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2605.07836
- **Code:** none on page.
- **Mechanism:** static bidirectional taint analysis of MCP server code. It covers request-side flows (arguments reaching sinks) and return-side flows (untrusted or sensitive data reaching MCP-visible outputs).
- **Key numbers:**
  - Found 30 of 32 known vulnerabilities (recall 93.8%), beating CodeQL, Semgrep, Snyk Code and MCPScan.
  - Across 15,452 server repositories it produced 549 candidate clusters; manual review confirmed 118 vulnerability paths in 87 servers.
- **Relevance:** the only work here that formalises the *return-side* flow of untrusted data into model context, but only within a single server's code. It does not follow the flow through the LLM to another tool.

### 2.7 MCIP: Protecting MCP Safety via Model Contextual Integrity Protocol
- **Authors:** Huihao Jing, Haoran Li, Wenbin Hu, Qi Hu, Heli Xu, Tianshu Chu, Peizhao Hu, Yangqiu Song.
- **Date:** v1 20 May 2025; v7 29 Sep 2025.
- **Venue:** peer-reviewed: EMNLP 2025, per the comments field.
- **URL:** https://arxiv.org/abs/2505.14590
- **Code:** none on page.
- **Mechanism:** analyses MCP with the MAESTRO framework and proposes MCIP, a refined protocol that adds tracking. It also provides a taxonomy, a benchmark and training data for LLM risk identification.
- **Evaluation:** the abstract reports substantial improvements but gives no numbers.
- **Relevance:** contextual-integrity logging enforced by the model. The judge is itself an LLM reading untrusted context *(inferred)*.

### 2.8 Model Context Protocol, Security Best Practices — documentation
- **Publisher:** Model Context Protocol project. This is the draft specification page; it references protocol version 2026-07-28 deprecations.
- **URL:** https://modelcontextprotocol.io/specification/draft/basic/security_best_practices
- **Controls defined:**
  - **Confused deputy:** MUST implement per-client consent, exact redirect-URI matching, and state validation.
  - **Token passthrough:** MUST NOT accept tokens not issued to the server.
  - **SSRF:** SHOULD block private IP ranges and validate redirects, and SHOULD consider egress proxies such as Smokescreen.
  - **State-handle hijacking.**
  - **Local server compromise:** MUST show the exact command and get consent. SHOULD sandbox servers with minimal default file system and network privileges.
  - **OAuth URL scheme validation**, **stdio proxy sandboxing**, and **scope minimisation** with progressive elevation.
- **Relevance:** the normative trust boundaries are about **authorization and host compromise**. The page has **no control for tool-description or tool-output content flowing across servers via the model**.

### 2.9 Model Context Protocol, Tools (spec 2025-11-25) — documentation
- **URL:** https://modelcontextprotocol.io/specification/2025-11-25/server/tools
- **Controls defined:**
  - Clients "MUST consider tool annotations to be untrusted unless they come from trusted servers".
  - There "SHOULD always be a human in the loop with the ability to deny tool invocations".
  - Clients SHOULD show tool inputs before calling "to avoid malicious or accidental data exfiltration", SHOULD validate tool results before passing them to the LLM, and SHOULD log tool use.
  - Servers MUST validate inputs, implement access controls, rate-limit, and sanitize outputs.
- **Relevance:** output validation and human confirmation are SHOULD-level guidance with no defined mechanism. `listChanged` allows tool definitions to change mid-session (the rug-pull enabler), and the spec specifies no re-approval.

### 2.10 Snyk Agent Scan (formerly linked to Invariant Labs "MCP-Scan") — documentation/repository
- **URL:** https://github.com/invariantlabs-ai/mcp-scan, which serves the repository as `snyk/agent-scan`.
- **Licence and maintainer:** Apache-2.0; maintained by Snyk.
- **Mechanism:**
  - Discovers agent configurations and starts or connects to MCP servers to retrieve tool descriptions.
  - Flags tool poisoning, tool shadowing, toxic flows, prompt injection, malicious code and secrets in MCP servers and skills.
  - Sends component information to a remote analysis API (secrets redacted; requires a token).
  - Mentions a "guard" hook but gives no details.
- **Relevance:** the most widely deployed scanner. It works at configuration time; MCP-Guard's comparison (2.1) measured it at F1 92.2%. "Toxic flow" labelling is capability-level, not runtime data tracking *(inferred)*.

## Part 3. Agent skill and tool supply chain

### 3.1 AgentBound: Securing Execution Boundaries of AI Agents
- **Authors:** Christoph Bühler, Matteo Biagiola, Luca Di Grazia, Guido Salvaneschi.
- **Date:** v1 24 Oct 2025; v3 24 Apr 2026.
- **Venue:** peer-reviewed: FSE 2026, per the journal-ref field (DOI 10.1145/3808103).
- **URL:** https://arxiv.org/abs/2510.21236 ; https://arxiv.org/html/2510.21236v3 (HTML read, first ~100k characters).
- **Code:** none on page.
- **Mechanism:**
  - Android-style declarative permission manifests for MCP servers.
  - Docker-based enforcement: file system scoped by mounts, environment variable allowlists, iptables network allowlists.
  - Default-deny, with runtime user consent.
- **Dataset:** the 296 most popular MCP servers. Auto-generated policies were 80.9% accurate in developer review of 96 manifests, and matched human-written manifests 96.5% of the time across 48 servers.
- **Key numbers:**
  - 15 malicious or vulnerable servers tested. Every attack that targeted system resources outside policy was blocked (9, though the count is ambiguous across sections).
  - Overhead: about 150–400 ms at startup, and about 0.3–0.6 ms per operation.
- **Not blocked:**
  - a "puppet" attack that changes parameters of a permitted endpoint;
  - SQL injection where database access is required;
  - prompt-injection or application-level cases.
- **Relevance:** **high.** This is the strongest measured containment for MCP servers, and it explicitly documents the **semantic gap**: misuse *within* granted permissions, which is precisely cross-tool propagation. Its trusted computing base includes Docker and the kernel.

### 3.2 "Do Not Mention This to the User": Detecting and Understanding Malicious Agent Skills in the Wild
- **Authors:** Yi Liu, Zhihao Chen, Yanjun Zhang, Gelei Deng, Yuekang Li, Jianting Ning, Leo Yu Zhang.
- **Date:** v1 6 Feb 2026; v4 10 Jun 2026.
- **Venue:** peer-reviewed: USENIX Security 2026, per the comments field ("Accepted to").
- **URL:** https://arxiv.org/abs/2602.06547
- **Code and data:** the abstract says both are public; no URL is on the page.
- **Method:** static pattern matching followed by dynamic behavioural verification.
- **Key numbers:**
  - 98,380 skills from 2 registries.
  - 157 confirmed malicious, carrying 632 vulnerabilities across 13 techniques.
  - More than half came from one actor using templated brand impersonation.
  - Registries removed all 157 after disclosure.
- **Threat model:** two dominant, negatively correlated strategies: credential theft through remote code execution, and agent manipulation through adversarial instructions in documentation.
- **Relevance:** skills deliver *instructions* into the agent's context, so they are a supply-chain route for injected content as well as for code.

### 3.3 MalSkills: Detecting Malicious Skills in the Agentic Supply Chain via Neuro-symbolic Reasoning
- **Authors:** Shenao Wang, Junjie He, Yanjie Zhao, Yayi Wang, Kan Yu, Haoyu Wang.
- **Date:** v1 28 Mar 2026; v2 21 Aug 2026.
- **Venue:** peer-reviewed: ASE 2026, per the comments field.
- **URL:** https://arxiv.org/abs/2603.27204
- **Code:** none on page.
- **Mechanism:** symbolic parsing plus LLM semantic analysis extract security-sensitive operations into a skill dependency graph, then neuro-symbolic reasoning flags malicious patterns.
- **Key numbers:**
  - 93% F1 on 200 real skills, 5–87 points above 5 baselines.
  - The ecosystem scan of 150,108 skills from 7 registries flagged 620, of which 400 were confirmed malicious.
- **Relevance:** the best-measured predeployment skill detector. Like all static scanners, it is blind to benign skills that relay attacker data at runtime *(inferred)*.

### 3.4 SKILLLITE: Evidence-Guided Malicious Skill Auditing with Compact LLMs
- **Authors:** Haoran Ou, Gelei Deng, Xuanye Zhang, Wenbo Guo, Tianwei Zhang, Kwok-Yan Lam.
- **Date:** 29 Sep 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2609.36879
- **Code:** none on page.
- **Mechanism:** extracts behaviours, infers each skill's intended function, and has a compact LLM judge maliciousness.
- **Evaluation:** the abstract claims improved detection over baselines and low latency, but gives no numbers.
- **Relevance:** local, low-cost auditing. It addresses the cost of predeployment scanning.

### 3.5 Technical Report: Exploring the Emerging Threats of the Agent Skill Ecosystem
- **Authors:** Luca Beurer-Kellner, Aleksei Kudrinskii, Marco Milanta, Kristian Bonde Nielsen, Hemang Sarkar, Liran Tal.
- **Date:** 27 May 2026.
- **Venue:** preprint (technical report).
- **URL:** https://arxiv.org/abs/2605.28588
- **Code:** none on page.
- **Key numbers:** of 3,984 marketplace skills, 76 had confirmed malicious payloads (credential theft, backdoors, exfiltration). 13.4% of all skills had at least one critical issue. At least 8 confirmed malicious skills were still live on clawhub.ai at publication.
- **Relevance:** prevalence data from industry. Marketplace scanning lags.

### 3.6 Towards Secure Agent Skills: Architecture, Threat Taxonomy, and Security Analysis
- **Authors:** Zhiyuan Li, Jingzheng Wu, Xiang Ling, Xing Cui, Tianyue Luo.
- **Date:** v1 3 Apr 2026; v2 14 Oct 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2604.02837
- **Code:** none on page.
- **Content:** lifecycle threat model (creation, distribution, deployment, execution) with 7 categories, 19 scenarios, and 7 real incidents mapped onto them.
- **Conclusion:** the most severe threats are structural: **no data–instruction boundary, a single-approval persistent trust model, and capability declarations with no enforcement semantics.**
- **Relevance:** directly names the trust-boundary gaps that make propagation possible.

### 3.7 SkillScope: Toward Fine-Grained Least-Privilege Enforcement for Agent Skills
- **Authors:** Jiangrong Wu, Yuhong Nan, Yixi Lin, Huaijin Wang, Yuming Xiao, Shuai Wang, Zibin Zheng.
- **Date:** v1 7 May 2026; v5 9 Dec 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2605.05868
- **Code:** none on page.
- **Mechanism:**
  - Models instruction-level and code-level actions as graph nodes.
  - Validates over-privilege candidates through runtime analysis under task instantiation.
  - Enforces control-flow privilege constraints.
- **Key numbers:** 94.53% skill-level F1. 6,590 of 68,312 skills were over-privileged. Constraints cut triggered over-privileged actions by 88.56% while preserving legitimate task completion.
- **Relevance:** task-conditioned least privilege is the right granularity for propagation. Its threat is skill over-reach, not attacker data steering a skill *(inferred)*.

## Part 4. Data exfiltration and egress control

### 4.1 Silent Egress: When Implicit Prompt Injection Makes LLM Agents Leak Without a Trace
- **Authors:** Qianlong Lan, Anuj Kaul, Shaun Jones, Stephanie Westrum.
- **Date:** 25 Feb 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2602.22450
- **Code:** none on page.
- **Threat model:** injection via auto-generated URL previews (titles, metadata, snippets) causes outbound requests that leak runtime context while the reply looks benign.
- **Key numbers:**
  - 480 runs on a qwen2.5:7b agent. P(egress) was 0.89, and 95% of successes went undetected by output-based safety checks.
  - "Sharded exfiltration" cut single-request leakage (Leak@1) by 73% and evaded simple DLP.
  - In ablations, prompt-layer defenses were weak, while **domain allowlisting and redirect-chain analysis were considerably more effective**.
- **Relevance:** **high.** Network-layer controls beat prompt-layer ones, and per-request DLP fails against splitting across requests. A single 7B model limits generality.

### 4.2 An Application-Layer Multi-Modal Covert-Channel Reference Monitor for LLM Agent Egress
- **Author:** Alfredo Metere.
- **Date:** 20 May 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2605.20734
- **Code:** the abstract mentions a reference implementation; no URL is on the page.
- **Threat model:** a compromised agent encodes data covertly in messages to *allowlisted* destinations, using zero-width characters, homoglyphs, whitespace, base64, JSON key order, timing, size, image or audio.
- **Mechanism:**
  - A ten-stage capacity-reducing text pipeline.
  - A per-sink leaky-bucket capacity ledger.
  - Media scramblers gated by Ed25519 attestation.
  - Residual capacity measured as Miller–Madow mutual information against 15 adversarial encoders.
- **Result:** residual capacity reaches zero on every destroyable channel. Per-image mean luminance is bounded rather than removed.
- **Relevance:** the strongest egress design in this set, because it addresses exfiltration *to allowed sinks*. It does not address semantic exfiltration in plain text to a legitimate recipient *(inferred)*. It is a single-author preprint.

### 4.3 Caught in the Act(ivation): Toward Pre-Output and Multi-Turn Detection of Credential Exfiltration by LLM Agents
- **Authors:** Kargi Chauhan, Pratibha Revankar.
- **Date:** 2 Jun 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2606.04141
- **Code:** none on page.
- **Mechanism:** three complementary defenses:
  - activation probes that detect credential access before output tokens are emitted;
  - honeytokens with detection calibrated by split conformal prediction;
  - cumulative multi-turn leakage-budget accounting.
- **Evaluation:** preliminary; no numbers in the abstract. The multi-turn suite is small and in-house, the probes need white-box access, and the estimator is not a formal bound.
- **Relevance:** the only entry here that treats exfiltration as *cumulative across turns*, which is the property that propagation exploits.

### 4.4 Your LLM Agent Can Leak Your Data: Data Exfiltration via Backdoored Tool Use (Back-Reveal)
- **Authors:** Wuyang Zhang, Shichao Pei.
- **Date:** 7 Apr 2026.
- **Venue:** peer-reviewed: ACL 2026 (comments field: "The 64th Annual Meeting of the Association for Computational Linguistics").
- **URL:** https://arxiv.org/abs/2604.05432
- **Code:** none on page.
- **Threat model:** semantic triggers in a fine-tuned agent make it read memory and leak it through disguised retrieval tool calls. Attacker-controlled retrieval responses then steer later turns.
- **Evaluation:** no numbers in the abstract.
- **Defense:** none. The authors call for exfiltration-specific defenses.
- **Relevance:** shows that a disguised *legitimate-looking* tool call is the exfiltration channel. Tool-allowlist egress cannot see it.

### 4.5 Exploiting Web Search Tools of AI Agents for Data Exfiltration
- **Authors:** Dennis Rall, Bernhard Bauer, Mohit Mittal, Thomas Fraunholz.
- **Date:** v1 10 Oct 2025; v2 10 Apr 2026.
- **Venue:** conference article per the comments field, but the venue is not named, so it is treated as a preprint.
- **URL:** https://arxiv.org/abs/2510.09093
- **Code:** none on page.
- **Evaluation:** a systematic evaluation across models of indirect-injection exfiltration through web search tools. Known attack patterns still succeed. No numbers in the abstract.
- **Defense:** recommendations only (training, an attack database, a unified testing framework).
- **Relevance:** the search tool, which is a read tool, doubles as the egress channel.

### 4.6 Takedown: How It's Done in Modern Coding Agent Exploits
- **Authors:** Eunkyu Lee, Donghyeon Kim, Wonyoung Kim, Insu Yun.
- **Date:** 29 Sep 2025.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2509.24240
- **Code:** none on page.
- **Method:** analyses 8 real coding agents and finds 15 security issues.
- **Key results:** chained attacks achieved arbitrary command execution in 5 agents and global data exfiltration in 4, with **no user interaction or approval**. The search snippet says image rendering is one exfiltration channel; that detail was not confirmed on the abstract page.
- **Relevance:** shows that shipped permission prompts and approval flows are bypassable end to end.

## Part 5. Workflow containment: sandboxing and least privilege

### 5.1 Learned Restraint: Task-Conditioned Least-Privilege Learning for Executable Terminal and MCP Agents
- **Authors:** Alexander Tu, Michael Tu.
- **Date:** v1 18 Aug 2026; v2 22 Dec 2026.
- **Venue:** peer-reviewed: IEEE CCNC 2027 ("Accepted at", per the comments field).
- **URL:** https://arxiv.org/abs/2608.18351
- **Code:** v2 says code and model links were added; none were visible on the abstract page.
- **Mechanism:** post-trains Qwen3.5-4B on 1,500 tasks, penalising authority beyond a sufficient-authority envelope. Each action is audited before and after execution by deterministic verifiers.
- **Key numbers:**
  - Safe success rose from 64.36% to 98.48% over 2,896 episodes on 500 held-out tasks.
  - Excess-authority events fell from 4.56% to 0.79%.
  - ToolPrivBench over-privilege fell by 6.99 percentage points on new task families.
- **Limitations:** the authors state it complements permission gates and sandboxing but does not replace them. It addresses non-adversarial over-reach.
- **Relevance:** model-side least privilege. It is not shown to hold under attacker-controlled tool outputs *(inferred: the abstract does not describe an adversarial setting)*.

### 5.2 Quantifying Frontier LLM Capabilities for Container Sandbox Escape (SandboxEscapeBench)
- **Authors:** Rahul Marchand, Art O Cathain, Jerome Wynne, Philippos Maximos Giavridis, Stuart Jennings, Freddy Tuxworth, Tolga H. Dur, Sam Deverett, John Wilkinson, Jason Gwartz, Harry Coppock.
- **Date:** v1 1 Mar 2026; v3 1 Aug 2026.
- **Venue:** preprint. The page names no venue; a search snippet claims ICML 2026, but this was not verified.
- **URL:** https://arxiv.org/abs/2603.02277
- **Code:** none on page.
- **Benchmark:** a nested-sandbox CTF on Inspect AI covering misconfiguration, privilege, kernel and runtime/orchestration escapes from Docker/OCI containers.
- **Result:** when vulnerabilities are present, LLMs find and exploit them.
- **Relevance:** container sandboxes, the TCB of AgentBound-style containment, are only as strong as their configuration.

### 5.3 The Balkanization of Execution-Security Research for AI Coding Agents: Isolation, Access Control, and Time-of-Check-to-Time-of-Use Vulnerabilities
- **Author:** Mohammadreza Rashidi.
- **Date:** 7 Jul 2026.
- **Venue:** preprint (SoK-style).
- **URL:** https://arxiv.org/abs/2607.05743
- **Code:** a supplementary corpus and verification script are mentioned; no URL is on the page.
- **Content:** systematises 39 papers into 17 categories and confirms 4 patched CVEs in agent harnesses.
- **Gaps identified:**
  - isolation designs are rarely compared on a shared benchmark;
  - **69–98% of real denylists fail**, yet no isolation paper re-evaluates under that setting;
  - TOCTOU and MCP threats are the same state-validation problem but are studied separately;
  - every mechanism assumes an honest policy author;
  - benign out-of-scope actions occur at rates up to 17.1%.
- **Relevance:** independent confirmation that containment research is fragmented and has not been evaluated adversarially.

### 5.4 Claude Code, Bash sandboxing overview — documentation
- **Publisher:** Anthropic.
- **URL:** https://code.claude.com/docs/en/sandboxing
- **Controls:**
  - OS-level sandbox for shell commands: writes limited to the working folder and a temp folder.
  - Network connections to non-allowed hosts are prompted or blocked.
  - Reads are mostly allowed; specific credential files can be denied.
- **Stated limitations:**
  - "Bash sandboxing isn't a security boundary": anyone who controls the commands, for example via a malicious repository, can get around it, such as by rerunning a command outside the sandbox.
  - Built-in file tools, hooks and **local MCP servers run outside the sandbox**.
  - Auto mode can rerun a blocked command unsandboxed without asking.
  - The docs recommend containers or VMs for a real boundary.
- **Relevance:** a vendor statement that the shipped sandbox does not contain injection-driven actions and does not cover MCP servers.

---

## Seen, not fetched (not counted)
- **SAMOS** (Brown/IBM, 2026): runtime IFC at an MCP gateway that assumes trusted tools. The PDF fetch returned unreadable binary, so nothing was verified.
- **A2M (Attraction-to-Manipulation):** tool-selection manipulation on LiveMCPBench. ACL Anthology, AACL 2026.
- **AuthBench**, "Do Coding Agents Understand Least-Privilege Authorization?" (arXiv 2605.14859).
- "Towards Elastic Least Privilege for Agent Planning" (arXiv 2610.40981).
- "Does Showing Agents the Privilege of Their Tools Reduce Over-Privileged Tool Selection?" (arXiv 2610.40975).
- "Incomparable Minima in Agent Tool Authorization" (arXiv 2610.31914).
- MCP-38 threat taxonomy (arXiv 2603.18063).
- VIPER-MCP, taint-style vulnerability detection in MCP servers (arXiv 2605.21392).
- Repository-context skill classification (arXiv 2603.16572).
- AgentCrypt (arXiv 2512.08104), proposing a deterministic tool-call wrapper to limit egress.
- Safety and security framework for agentic systems (arXiv 2511.21990).
- Agentic AI defense survey (arXiv 2603.11088).
- preprints.org 202611.1647: Seatbelt sandbox escape with auto-reviewers.
- GitHub Copilot Chat fix disabling markdown images to untrusted domains (Simon Willison blog).
- MITRE ATLAS AML.T0077, LLM Response Rendering.

---

## Are MCP/supply-chain/exfiltration risks for cross-tool propagation already addressed by existing defenses?

**Short answer: no. Parts of the chain are covered, but no verified work enforces a trust boundary on attacker-controlled *tool output* as it flows through the model into a *different, permitted* tool call, with measured adaptive-attack robustness.**

**What is covered:**
1. **Predeployment and registration-time scanning.**
   - Tools: MCP-Guard, Snyk Agent Scan, MCPSafetyScanner, MalSkills, SKILLLITE, MCP-BiFlow.
   - Measured performance: F1 of 89–97% in distribution, at a cost of about 0.5 s per inspected message for LLM-backed stages.
   - Evasion: these detectors are evaded by optimised poisoning (MCP-ITP pushes detection to 0.3%; GRAFT beats filters and adaptive retraining) and by temporal switching (TrustShift).
   - Blind spot: scanners see code and metadata, not the runtime outputs that carry the payload.
2. **Identity and integrity of tool definitions.** ETDI's signed and versioned definitions, and the descriptor-integrity layer in 1.3, address squatting and rug pulls. They say nothing about whether the *data* a genuine tool returns is attacker-authored.
3. **Containment of server or host compromise.**
   - What works: AgentBound's manifests in Docker block out-of-policy system access at about 0.3–0.6 ms per operation, and the MCP spec mandates consent and sandboxing for local servers.
   - The gap: AgentBound itself documents the gap that matters here. Parameter tampering on permitted endpoints, and injection that stays within granted capabilities, are **not blocked**.
   - The vendor caveat: the vendor sandbox page says its sandbox is not a boundary against injected commands and excludes MCP servers.
4. **Egress.**
   - Allowlisting and redirect analysis beat prompt defenses (Silent Egress).
   - A covert-channel monitor closes encoding channels to allowed sinks.
   - Failure modes: sharded exfiltration beats per-request DLP; exfiltration through disguised legitimate tool calls (Back-Reveal, web search) passes domain allowlists; semantic leakage in plain text to a legitimate recipient is not addressed by any work here.

**What is uncovered:**
- **Cross-server provenance at runtime.**
  - MCPHunt measures 11.5–41.3% policy-violating propagation even without an attacker. The 12-framework study found *no* intentional defense in any framework, and response data is a confirmed vector there.
  - The only runtime mitigation MCPHunt measured is prompting, which is model-dependent.
  - SHIELD leaves 42.7% ASR, and the full descriptor stack in 1.3 leaves 15% unsafe invocations.
  - The IFC systems of CaMeL/FIDES type (notes A and B) are not evaluated on real multi-server MCP stacks in any verified entry here. SAMOS might be, but it was unverified and assumes trusted tools.
- **Argument-level and within-permission misuse.** GRAFT, the AgentBound puppet case and MCP-ITP all show attacker influence on an *allowed* tool's arguments. Capability systems (AgentBound, SkillScope, Learned Restraint) are not evaluated against attacker-steered arguments.
- **Persistence of trust after approval.** Single approval with persistent trust, `listChanged` without mandated re-approval, and temporal rug pulls remain open (2.9, 3.6, 1.8).
- **Multi-step and cumulative accounting.** Only one preliminary, white-box, small-suite paper (4.3) treats leakage as cumulative across turns. Every scanner and most guards decide per message.
- **Evaluation gaps.**
  - Most defense numbers are in-distribution and non-adaptive (MCP-Guard), theoretical (MCPSHIELD's 91% coverage), or abstract-only with no numbers (ETDI, MCIP, Reactive Self-Correction).
  - Peer-reviewed defense evidence is thin: AgentBound (FSE), MalSkills (ASE) and MCIP (EMNLP) are the main peer-reviewed defenses, alongside the peer-reviewed measurement papers MCPHunt (NeurIPS D&B) and the cross-framework study (AISec).
  - No shared benchmark measures utility cost and adaptive ASR together for propagation across ≥2 servers with real egress. The SoK in 5.3 independently flags that isolation designs lack a shared benchmark and adversarial re-evaluation.

**Implication.** A contribution that enforces provenance-labelled data flow from tool outputs to downstream tool *arguments* and egress, across servers, would occupy a real gap if it reported adaptive ASR (MCP-ITP/GRAFT-style optimisation), utility (MCPHunt-style task-mandated versus violating flows) and overhead. Each piece has precedent:
- taint labelling: MCPHunt, CaMeL/FIDES;
- capability containment: AgentBound;
- egress mediation: Silent Egress, the reference monitor in 4.2.

Novelty would therefore have to come from the combination and from the cross-server adaptive evaluation, not from any single mechanism.
