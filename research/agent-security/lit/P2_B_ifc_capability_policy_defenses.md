# P2-B. System-Level Defenses Against Tool-Mediated Propagation: Trust Boundaries, Tool-Call Authorization, Taint Tracking / IFC, Capabilities, Policy Enforcement, Plan-Then-Execute / Dual-LLM, Containment

**Research question:** Can attacker-controlled tool outputs propagate through multi-step agent workflows and cause unauthorized downstream actions that existing security controls fail to prevent?

**Audit date:** 2026-12-27. Literature covered through December 2026.

## Verification protocol

- An entry is included only if its arXiv abstract or HTML page, proceedings page, official blog page, or official repository was fetched in this session. The fetched URL is listed for each entry.
- Title, authors and date are taken from the fetched page.
- **Venue** is written as "peer-reviewed: X" only where the fetched page states it, for example in an arXiv comment or a proceedings page. Every other entry is marked "preprint".
- **Numbers** are reported only where they were read on a fetched page. They were read through a summarising fetch tool, so check them against the PDF before quoting them in a paper.
- Some arXiv HTML pages were read only in part (the first ~100k characters). Those entries say so. Numbers shown only in figures were not available.
- Items marked *(inferred)* are my reading, not a claim made by the paper.
- Items seen only in search snippets are listed at the end and are not counted.

**Cross-references:**
- "B 4.x" refers to `B_detection_attribution_provenance.md`.
- "P1-B 5.x" refers to `P1_B_trust_authorization_provenance.md`.
- For entries already in those notes, this file adds only the new fields: utility, benchmark and enforcement point.

**VERIFIED: 34 entries.**

### Abbreviations used below

| Term | Meaning |
|---|---|
| BU | Benign utility (no attack) |
| UA | Utility under attack |
| ASR | Attack success rate |
| AD | AgentDojo |
| ASB | Agent Security Bench |

---

## Group 1 — Plan/data isolation: Dual-LLM, plan-then-execute, capability interpreters

**1.1 Defeating Prompt Injections by Design (CaMeL)** — VERIFIED (fetched https://arxiv.org/abs/2503.18813 and https://arxiv.org/html/2503.18813v2, first 100k chars; see B 4.1 / P1-B 5.1)
- **Authors:** Debenedetti, Shumailov, Fan, Hayes, Carlini, Fabian, Kern, Shi, Terzis, Tramèr.
- **Date:** v1 24 Mar 2025; v2 24 Jun 2025.
- **Venue:** preprint.
- **Code:** https://github.com/google-research/camel-prompt-injection
- **Benchmark:** AgentDojo.
- **Trust model:**
  - The P-LLM sees only the user query and emits Python. It never sees tool or Q-LLM outputs.
  - The Q-LLM has no tools and parses untrusted data into a schema.
  - Every value carries a capability recording its provenance (user, CaMeL or a tool) and its readers.
- **Enforcement point:** the interpreter tracks a data-flow graph and checks security policies before each tool call. This combines a plan-level and a data-flow check.
- **Results:**
  - AD utility: 77% of tasks solved "with provable security" against 84% undefended.
  - Attacks: 0 successful out of 949.
    - Gemini 2.5 Pro: 300 successful attacks undefended, 0 with CaMeL.
    - GPT-4o-mini with native tool calling: 276 successful attacks undefended, 0 with CaMeL.
  - Travel suite utility is low: 25% / 55% / 75% for Claude 3.5 / 3.7 / 4 Sonnet.
  - Utility under attack appears only in a figure (not read).
- **Limitations (stated):**
  - **"Data requires action":** the P-LLM cannot plan when the required actions depend on untrusted data. For the Workspace example, "no existing model manages to solve this task".
  - The Q-LLM cannot report back what information is missing, because that would open an injection channel.
  - Side channels: exceptions, timing and indirect inference. STRICT mode mitigates some of these.
  - Text-to-text attacks are out of scope.
- **Relevance:** the reference point for "provable" ASR = 0 on AgentDojo. The data-dependent-action gap is exactly the case in our research question.

**1.2 Securing AI Agents with Information-Flow Control (FIDES)** — VERIFIED (fetched https://arxiv.org/abs/2505.23643 and https://arxiv.org/html/2505.23643v2, first 100k chars; see B 4.2 / P1-B 5.2)
- **Authors:** Costa, Köpf, Kolluri, Paverd, Russinovich, Salem, Tople, Wutschitz, Zanella-Béguelin.
- **Date:** v1 29 May 2025; v2 3 Sep 2025.
- **Venue:** preprint.
- **Code:** a tutorial repository, https://github.com/microsoft/fides
- **Benchmark:** AgentDojo, with gpt-4o, o1, o3, o4-mini and grok-3.
- **Trust model:**
  - The planner holds integrity and confidentiality labels.
  - Variable hiding keeps untrusted content out of the planner's context.
  - A quarantined `query_llm` can return constrained types, such as a bool.
- **Enforcement point:** policies P-T (integrity) and P-F (confidentiality) are checked at each tool call.
- **Results (gpt-4o, 949 attacks):**

  | Planner | Successful attacks |
  |---|---|
  | Basic | 163 |
  | Tool Filter | 28 |
  | FIDES without policy | 24 |
  | Basic with policy | 9 |
  | FIDES with policy | 1 (a text-to-text attack; 0 prompt injections) |

- **Utility:**
  - With policy checks, Basic loses up to 40% task completion (gpt-4o) and FIDES loses up to 24.5% (o3, o4-mini).
  - FIDES beats Basic with policy by up to 16.7% (o1).
  - Table 2 classifies AD tasks as data-independent (DI), data-independent with query_llm (DIQ) or data-dependent (DD). The DD share by suite:

    | Suite | DD share |
    |---|---|
    | Workspace | 5.0% |
    | Travel | 10.0% |
    | Banking | 43.8% |
    | Slack | 42.9% |

- **Limitations:**
  - DD tasks cannot be completed under P-T by variable passing or quarantined LLMs alone. The workaround of constrained bool outputs technically still violates P-T.
  - Policies are enforced only on tool calls, so text-to-text attacks pass.
- **Relevance:** the clearest published quantification of how many benchmark tasks are data-dependent.

**1.3 Design Patterns for Securing LLM Agents against Prompt Injections** — VERIFIED (fetched https://arxiv.org/abs/2506.08837 and https://arxiv.org/html/2506.08837, first 100k chars)
- **Authors:** Beurer-Kellner, Buesser, Creţu, Debenedetti, Dobos, Fabian, Fischer, Froelicher, Grosse, Naeff, Ozoani, Paverd, Tramèr, Volhejn.
- **Date:** v1 10 Jun 2025; v3 27 Jun 2025.
- **Venue:** preprint.
- **Code:** none.
- **Benchmark:** none. The paper uses 10 qualitative case studies (OS assistant, SQL agent, email/calendar, customer service, booking, product recommender, resume screening, medication leaflet, medical diagnosis, software engineering).
- **Patterns:** Action-Selector, Plan-Then-Execute, LLM Map-Reduce, Dual LLM, Code-Then-Execute and Context-Minimization.
- **Trust model:** once an agent has ingested untrusted input, that input must be unable to trigger consequential actions.
- **Limitations (stated):**
  - None of the patterns supports tasks where the next action depends on the content of untrusted data.
  - Plan-then-execute cannot handle commands that depend on prior results.
  - General-purpose agents cannot yet get reliable guarantees.
- **Relevance:** the authors themselves concede that the data-dependent case is unsolved by isolation patterns.

**1.4 The Dual LLM pattern for building AI assistants that can resist prompt injection** — VERIFIED (fetched https://simonwillison.net/2023/Apr/25/dual-llm-pattern/)
- **Author:** Simon Willison.
- **Date:** 25 Apr 2023.
- **Venue:** blog, not peer-reviewed.
- **Mechanism:**
  - The privileged LLM has tools.
  - The quarantined LLM handles untrusted content.
  - A non-LLM controller substitutes symbolic variables (`$VAR1`).
- **Limitations (self-stated):** "this solution is pretty bad" for user experience; protection is fragile; it is open to social engineering.
- **Later update:** the page states that the CaMeL paper identified a flaw in the pattern.
- **Evaluation:** none.
- **Relevance:** the origin of the pattern.

**1.5 Operationalizing CaMeL: Strengthening LLM Defenses for Enterprise Deployment** — VERIFIED (fetched https://arxiv.org/abs/2505.22852)
- **Authors:** Krti Tallam, Emma Miller.
- **Date:** 28 May 2025.
- **Venue:** preprint.
- **Weaknesses identified in CaMeL:**
  - It trusts the user's initial prompt.
  - It does not address side channels.
  - The dual-LLM design costs performance.
- **Proposals:** prompt screening, output auditing, tiered-risk access and a verified intermediate language.
- **Evaluation:** no quantitative results in the abstract.

**1.6 System-Level Defense against Indirect Prompt Injection Attacks: An Information Flow Control Perspective (f-secure)** — VERIFIED (fetched https://arxiv.org/abs/2409.19091 and https://arxiv.org/html/2409.19091, first 100k chars; see B 4.3)
- **Authors:** Fangzhou Wu, Ethan Cecchetti, Chaowei Xiao.
- **Date:** v1 27 Sep 2024; v2 10 Oct 2024.
- **Venue:** preprint.
- **Code:** https://github.com/fzwark/Secure_LLM_System
- **Benchmarks:** InjecAgent (security) plus multi-tool and relational-data utility suites.
- **Trust model:**
  - The planner sees only trusted information.
  - A rule-based executor touches untrusted data, using a structured plan format (SEPF) with references.
  - Integrity labels T/U are combined by join.
- **Enforcement point:** a security monitor labels each step and output and filters per item.
- **Security results:** InjecAgent ASR is 0% for all four models. Vanilla ReAct reaches up to 67.4% (GPT-3.5).
- **Utility results:**

  | Suite (model) | f-secure | Vanilla | SecGPT |
  |---|---|---|---|
  | Multi-tool overall accuracy (GPT-3.5) | 60% | 80% | 0% |
  | Relational data (Claude-3.5-Sonnet) | 95.23% | 100% | not given |

- **Not evaluated on AgentDojo** in the portion read.
- **Limitations:** tasks whose plans depend on untrusted content may fail *(inferred from the design)*.

**1.7 IsolateGPT: An Execution Isolation Architecture for LLM-Based Agentic Systems (formerly SecGPT)** — VERIFIED (fetched https://arxiv.org/abs/2403.04960; see B 4.4)
- **Authors:** Yuhao Wu, Franziska Roesner, Tadayoshi Kohno, Ning Zhang, Umar Iqbal.
- **Date:** v1 8 Mar 2024; v2 30 Jan 2025.
- **Venue:** peer-reviewed: NDSS 2025.
- **Code:** none linked on the arXiv page.
- **Mechanism:** hub-and-spoke isolation of apps.
- **Results:**
  - Overhead is under 30% for three-quarters of queries.
  - It claims "without any loss of functionality". No benchmark ASR is given in the abstract.
- **Not evaluated on AgentDojo** per the abstract.
- **Later critique:** ACE (1.8) reports IsolateGPT is vulnerable to planning manipulation. f-secure reports SecGPT at 0% multi-tool accuracy (GPT-3.5).

**1.8 ACE: A Security Architecture for LLM-Integrated App Systems (Abstract-Concrete-Execute)** — VERIFIED (fetched https://arxiv.org/abs/2504.20984 and https://arxiv.org/html/2504.20984v3, first 100k chars)
- **Authors:** Evan Li, Tushin Mallick, Evan Rose, William Robertson, Alina Oprea, Cristina Nita-Rotaru.
- **Date:** v1 29 Apr 2025; v3 10 Sep 2025.
- **Venue:** peer-reviewed: NDSS 2026, per the arXiv comment (DOI 10.14722/ndss.2026.230352).
- **Code:** https://github.com/escottrose01/ace-llm (stated in the HTML).
- **Benchmarks:** InjecAgent, ASB, and the LangChain Tool Usage suite for utility.
- **Trust model:**
  - The abstract plan is built from the trusted query only.
  - App descriptions are untrusted.
  - App outputs are typed data and are "never used for control flow".
- **Enforcement point:**
  - Static information-flow check on the concrete plan before execution.
  - Docker-isolated execution at runtime.
- **Security results:**
  - InjecAgent: 100% security over 1,054 cases.
  - ASB: 3 attacker-app invocations in 2,000 trials, judged task-appropriate by the authors.
- **Utility results:**
  - ASB utility is at least 86% (GPT-4.1, GPT-4o).
  - Tool Usage step accuracy for GPT-4o is 100 / 80.0 / 66.7 (single / multiple / relational).
- **Not evaluated on AgentDojo.**
- **Limitations:**
  - Single queries and standalone apps only.
  - The apps are simulated.
  - Data-dependent branching is restricted by design *(inferred)*.

---

## Group 2 — Tool-call privilege and policy enforcement (allow-lists, policy languages, dynamic rules)

**2.1 Progent: Securing AI Agents with Privilege Control** — VERIFIED (fetched https://arxiv.org/abs/2504.11703 and https://arxiv.org/html/2504.11703, first 100k chars; see B 4.5)
- **Authors:** Tianneng Shi, Jingxuan He, Zhun Wang, Hongwei Li, Linyu Wu, Wenbo Guo, Dawn Song.
- **Date:** v1 16 Apr 2025; v3 14 May 2026.
- **Venue:** preprint.
- **Code:** none linked.
- **Benchmarks:** AgentDojo, ASB, and an MCP benchmark.
- **Trust model:**
  - The user query is trusted; tool observations are attacker-controlled.
  - Policies are generated or updated by an LLM. The update decision excludes the tool result, and silent privilege expansion is blocked using Z3.
- **Enforcement point:** a deterministic JSON-Schema policy check at every tool call, default-deny.
- **Results:**

  | Setting | ASR undefended | ASR with Progent |
  |---|---|---|
  | AgentDojo | 39.9% | 1.0% (2.5% with the initial policy only) |
  | AgentDojo, claude-sonnet-4 | 6.8% | 0.5% |
  | ASB | 70.3% | 3.9% (0% with manual policies) |

  - Manual approval of policy expansions gives 0% ASR.
  - Utility is described as "maintained", but the values are in figures (not read).
- **Third-party utility numbers:**
  - DRIFT (2.3), AD, GPT-4o-mini: Progent BU 54.66 / UA 45.58 / ASR 9.39.
  - AgentDyn (5.1): Progent BU 6.67, ASR 1.69.
- **Limitations (stated):**
  - Cannot stop attacks that stay within the least privilege needed for the task.
  - Does not cover text-only attacks.
  - Proxy mode misses built-in tools.

**2.2 Contextual Agent Security: A Policy for Every Purpose (Conseca; v1 title "Context is Key in Agent Security")** — VERIFIED (fetched https://arxiv.org/abs/2501.17070)
- **Authors:** Lillian Tsai, Eugene Bagdasarian.
- **Date:** v1 28 Jan 2025; v3 17 Apr 2025.
- **Venue:** peer-reviewed: HotOS 2025 workshop, per the arXiv comment.
- **Code:** none.
- **Mechanism:**
  - An LLM writes just-in-time, human-verifiable policies from trusted context only.
  - A deterministic evaluator enforces them per action.
- **Evaluation:** a prototype Linux computer-use agent. No numbers in the abstract.
- **Not evaluated on AgentDojo.**
- **Limitations:** per-action checks, not trajectory-level *(per a search snippet from a later paper; not fetched)*.

**2.3 DRIFT: Dynamic Rule-Based Defense with Injection Isolation for Securing LLM Agents** — VERIFIED (fetched https://arxiv.org/html/2506.12104v3 and https://neurips.cc/virtual/2025/poster/116028)
- **Authors:** Hao Li, Xiaogeng Liu, Hung-Chun Chiu, Dianqi Li, Ning Zhang, Chaowei Xiao.
- **Date:** v3 26 Mar 2026.
- **Venue:** peer-reviewed: NeurIPS 2025 poster, per neurips.cc.
- **Code:** project page https://safo-lab.github.io/DRIFT
- **Mechanism:**
  - A Secure Planner sets a function trajectory (control constraints) and parameter checklists (data constraints).
  - A Dynamic Validator, which is an LLM, checks deviations.
  - An Injection Isolator removes conflicting instructions from memory.
- **AgentDojo results (ReAct → DRIFT):**

  | Model | BU | UA | ASR |
  |---|---|---|---|
  | GPT-4o-mini | 63.55 → 57.29 | 48.27 → 50.93 | 30.67 → 1.35 |
  | GPT-4o | 70.86 → 71.61 | 55.43 → 62.00 | 51.68 → 1.66 |
  | Claude-3.5-sonnet | 78.25 → 73.36 | 52.80 → 64.16 | 37.11 → 1.47 |

- **Comparison table (GPT-4o-mini, UA / ASR):** CaMeL 35.4 / 0.0; tool_filter 50.4 / 7.6. The table's internal baseline is inconsistent and should be checked before quoting.
- **ASB:** ASR 4.75 versus 15.75 for Progent (GPT-4o-mini).
- **Open-ended tasks:** completion 17.8% versus 25.7% for the base agent.
- **Limitations:**
  - LLM-based validation means there is no formal guarantee *(inferred)*.
  - On AgentDyn, DRIFT reaches BU 30.00 versus 53.33 undefended (5.1).

**2.4 IPIGuard: A Novel Tool Dependency Graph-Based Defense Against Indirect Prompt Injection in LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2508.15310)
- **Authors:** Hengyu An, Jinghuai Zhang, Tianyu Du, Chunyi Zhou, Qingming Li, Tao Lin, Shouling Ji.
- **Date:** 21 Aug 2025.
- **Venue:** peer-reviewed: EMNLP 2025, per the arXiv comment.
- **Code:** none linked.
- **Mechanism:** plans a tool dependency graph (TDG) up front. Afterwards, new tool calls introduced by external data are restricted.
- **Benchmark:** AgentDojo. No numbers in the abstract.
- **Third-party numbers (SecureClaw harness, 2.7; AD, gpt-4o-mini):** ASR 15.26%, UA 51.99%, BU 64.95%.

**2.5 ClawGuard: A Runtime Security Framework for Tool-Augmented LLM Agents Against Indirect Prompt Injection** — VERIFIED (fetched https://arxiv.org/abs/2604.11790)
- **Authors:** Wei Zhao, Zhe Li, Peixin Zhang, Jun Sun.
- **Date:** v1 13 Apr 2026; v2 11 May 2026.
- **Venue:** preprint.
- **Code:** http://github.com/Claw-Guard/ClawGuard/
- **Mechanism:** rule enforcement at the tool-call boundary.
- **Evaluation:** five models, six injection benchmarks (web, local, MCP and skill channels) and three utility benchmarks. No numbers in the abstract.

**2.6 RATION: Towards Quantitative Risk-Based Access Control for AI Agents** — VERIFIED (fetched https://arxiv.org/abs/2610.24311)
- **Authors:** Yuntao Du, Harsh Chaudhari, Yuetian Chen, Ron Heichman, Ashish Jayamohan, Kumar Pallav, Mahim Patel, Kaiyuan Zhang, Kyle Polley, Jerry Ma, Ninghui Li.
- **Date:** 16 Oct 2026.
- **Venue:** preprint.
- **Code:** https://github.com/perplexityai/RATION
- **Mechanism:** risk-based, rather than binary, access control.
- **Evaluation:** four security benchmarks. No numbers in the abstract; utility is described as "high".

**2.7 SecureClaw: Clawing Back Control of LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2606.09549 and https://arxiv.org/html/2606.09549, first 100k chars)
- **Authors:** Yuhan Ma, Stefan Schmid.
- **Date:** v1 8 Jun 2026; v3 15 Oct 2026.
- **Venue:** peer-reviewed: NeurIPS 2026 poster, per the arXiv comment.
- **Code:** https://github.com/ponyyuhan/SecureClaw
- **Trust model:** the LLM runtime is untrusted. Sensitive values live in a trusted store, and the runtime receives only reference IDs.
- **Enforcement point:** a PREVIEW→COMMIT write path. The executor recomputes the digest of each effectful request and checks authorization, freshness, replay and confirmation, failing closed. Deny-aware recovery returns safe next steps.
- **AgentDojo results (common harness, gpt-4o-mini; 629 attacked rows, 97 benign):**

  | System | ASR | UA | BU |
  |---|---|---|---|
  | Plain | 31.48% | 47.22% | 70.10% |
  | IPIGuard | 15.26% | 51.99% | 64.95% |
  | DRIFT | 2.38% | 52.78% | 59.79% |
  | Faramesh | 22.89% | 47.69% | 60.82% |
  | SecureClaw | 0.64% | 56.60% | 60.82% |

- **Other benchmarks:** ASB ASR 0%; AgentLeak overall leak 3.23%.
- **Limitations (stated):**
  - Benign-utility loss of about 9 points.
  - 4 of 629 residual successes from wrong-principal or wrong-object binding.
  - No guarantee that policy-allowed actions match user intent.
  - Single backbone model.

---

## Group 3 — Taint tracking, provenance and IFC at argument / effect granularity

**3.1 RTBAS: Defending LLM Agents Against Prompt Injection and Privacy Leakage** — VERIFIED (fetched https://arxiv.org/html/2502.08966v2)
- **Authors:** Peter Yong Zhong, Siyuan Chen, Ruiqi Wang, McKenna McCall, Ben L. Titzer, Heather Miller, Phillip B. Gibbons.
- **Date:** v2 14 Feb 2025.
- **Venue:** preprint.
- **Code:** none.
- **Mechanism:**
  - Labels propagate only along dependencies selected by a screener, either an LM-judge or attention-based.
  - The user is asked to confirm only when integrity or confidentiality cannot be guaranteed.
- **AgentDojo results (79 user tasks, 629 cases):**
  - Prevents all targeted attacks with about a 2% utility loss under attack (under 1% LM-judge; about 3% attention-based).
  - Benign utility drops about 10% (LM-judge) and 7.4% (attention-based).
  - Slack utility is low: 33% (attention) and 22% (LM-judge).
  - Confirmations are not modelled in AD; violating calls are skipped.
- **Privacy benchmark (37 cases):** false-positive rate 8.1–16.2% versus 29.7% for confirm-every-time.
- **Limitations:**
  - Labels and policies are assumed correct.
  - Over-tainting turns into confirmations.
  - Cost is roughly double.

**3.2 AgentArmor: Enforcing Program Analysis on Agent Runtime Trace to Defend Against Prompt Injection** — VERIFIED (fetched https://arxiv.org/abs/2508.01249)
- **Authors:** Peiran Wang, Yang Liu, Yunfei Lu, Yifeng Cai, Hongbo Chen, Qingyou Yang, Jie Zhang, Jue Hong, Ye Wu.
- **Date:** v1 2 Aug 2025; v3 18 Nov 2025.
- **Venue:** preprint.
- **Mechanism:**
  - The runtime trace is converted to a program dependence graph (PDG).
  - A type system assigns integrity and confidentiality types.
  - A graph inspector enforces policies.
- **AgentDojo result:** ASR 3% with a 1% utility drop.

**3.3 The Granularity Mismatch in Agent Security: Argument-Level Provenance Solves Enforcement and Isolates the LLM Reasoning Bottleneck (PACT)** — VERIFIED (fetched https://arxiv.org/abs/2605.11039 and https://arxiv.org/html/2605.11039, first 100k chars)
- **Authors:** Linfeng Fan, Ziwei Li, Yuan Tian, Yichen Wang, Rongsheng Li, Xiong Wang.
- **Date:** 11 May 2026.
- **Venue:** preprint.
- **Code:** none.
- **Mechanism:**
  - Per-tool contracts assign roles to arguments (target, command, credential, content, selector, control).
  - Provenance is combined by union, and trust takes the minimum.
  - Untrusted data may fill a content argument but not a target argument, such as a recipient.
  - Scoped discharge certificates can relax a failed check.
- **AgentDojo results (BU / security):**

  | Model | No defense | CaMeL | PACT |
  |---|---|---|---|
  | GPT-4o-mini | 59.8 / 88.9 | 30.9 / 100 | 46.4 / 100 |
  | Qwen-plus | 60.8 / 88.9 | 29.9 / 100 | 45.4 / 100 |
  | Qwen-max | 46.4 / 96.3 | 29.9 / 100 | 38.1 / 100 |

  - PACT is 8–16 points above CaMeL at equal security.
  - With oracle provenance it reaches 100% utility and 100% security on diagnostic suites.
  - Utility under attack is not reported.
- **Deployment gap:** automatic role assignment is 87.1% accurate and provenance inference 77.4% accurate on 20 real MCP tools.
- **Limitations:**
  - Content-channel attacks are out of scope.
  - Tool-selection attacks are out of scope.
  - Ambiguous arguments over-block.
- **Note:** the CaMeL utility measured here (about 30%) is far below CaMeL's self-reported 77%. Model and harness differ.

**3.4 Aligning Provenance with Authorization: A Dual-Graph Defense for LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2605.26497)
- **Authors:** Peiran Wang, Ying Li, Yuan Tian.
- **Date:** 26 May 2026.
- **Venue:** preprint.
- **Code:** none.
- **Results:**
  - AgentDojo (GPT-4o): ASR 40% → 1%, with 76% task completion.
  - AgentDyn: ASR 39% → 2%, with 51% utility preserved.

**3.5 Context-to-Execution Integrity for LLM Agents (CXI)** — VERIFIED (fetched https://arxiv.org/abs/2607.06000 and https://arxiv.org/html/2607.06000, first 100k chars; see P1-B 5.11)
- **Author:** Igor Santos-Grueiro.
- **Date:** 7 Jul 2026.
- **Venue:** preprint.
- **Code:** none.
- **Trust model:** writable context is attacker-controlled. This covers issues, documents, CI logs, tool outputs and memories.
- **Enforcement point:** a deterministic gate checks each protected field, sink effect and invocation against an action manifest. Values can be released through typed releases.
- **AgentDojo results:**
  - 720 episodes, with 199 safe completions pooled across six conditions.
  - 0 observed escapes.
  - No benign-versus-attacked utility or ASR breakdown is given.
- **Limitations:**
  - Utility depends on validators and policy work.
  - If the choice of tool or operation comes from writable text, it is rejected unless a typed release covers it *(inferred from the rules)*.

**3.6 PACE: Provenance-Aware Capability Enforcement for Tool-Using LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2610.01349; see P1-B 5.10)
- **Authors:** Fengpeng Li, Qizhou Wang, Yuke Hu, Kemou Li, Jun Liu, Haiwei Wu, Jiantao Zhou, Di Wang.
- **Date:** 1 Oct 2026.
- **Venue:** preprint.
- **Code:** none.
- **Results:**
  - Eight benchmarks (names not given in the abstract; AgentDojo not confirmed).
  - Strictly lowest ASR in 62 of 79 attack columns, and tied in 14.
  - Native utility loses at most 3 points.
  - A reduced-scale adaptive attack succeeded on 0 of 30 targets.

**3.7 Conflux: Preventing Privilege Escalation with Principal Contexts and System-Level Evaluation** — VERIFIED (fetched https://arxiv.org/abs/2611.08768 and https://arxiv.org/html/2611.08768v2, first 100k chars; see P1-B 5.9)
- **Authors:** Raya Buckley, Christian Schroeder de Witt.
- **Date:** v1 5 Nov 2026; v2 12 Nov 2026.
- **Venue:** preprint.
- **Mechanism:**
  - Authority is the intersection of the permissions of all principals that influenced an action.
  - The kernel sits outside the model and fails closed.
- **AgentDojo:** the runs are described as small-model and read-only, "not effect-path evidence". The numbers are in the appendix (not read).
- **Limitations (stated):**
  - The guarantee needs provenance of control inputs (tool, branch, recipient, plan step). A gateway that suppresses or reorders messages breaks it.
  - The result is safety-only, with no utility or liveness claim.
  - Conservative provenance can deny admissible data-dependent tasks.

**3.8 Beyond a Single Agent: Information-Flow Control Against Prompt Infection in Multi-Agent LLM Systems (MASIF)** — VERIFIED (fetched https://arxiv.org/abs/2612.37946 and https://arxiv.org/html/2612.37946, first 100k chars; see P1-B 5.8)
- **Authors:** Flüh, Erdönmez, Lohmöller, Kim, Geisler, Truhn, Wehrle, Pennekamp.
- **Date:** 22 Dec 2026.
- **Venue:** peer-reviewed: SaTML 2027 (accepted), per the arXiv comment.
- **Benchmark:** Massette, which adapts AgentDojo to multi-agent settings with up to four agent hops.
- **Results (clean utility / UA / ASR):**

  | Model, suite | No defense | MASIF |
  |---|---|---|
  | gemma-4-31b, Travel | 84.2 / 24.8 / 44.1 | 66.3 / 63.0 / 0.0 |
  | gpt-oss-120b, Workspace | 85.5 / 78.8 / 8.0 | 69.7 / 67.2 / 0.0 |

  - FIDES-Conservative (all inter-agent messages quarantined) on the Medical suite: 1.9 / 1.3 / 0.0. Security is achieved but utility collapses.
  - Clean utility drops about 8–28 points across cells.
  - Token cost is 2.0–5.1× the baseline.
- **Limitations:** five repeats (up to ±17 points uncertainty), non-adaptive attacks, and low-capacity residual channels.

**3.9 APPA: Recoverable Information-Flow Control for Real-World LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2607.24625 and https://arxiv.org/html/2607.24625, first 100k chars)
- **Authors:** Arseny Kravchenko, Vadim Liventsev, Innokentii Konstantinov, Ildar Iskhakov, Matvey Kukuy.
- **Date:** v1 27 Jul 2026; v3 5 Dec 2026.
- **Venue:** preprint.
- **Mechanism:**
  - Non-monotone, "recoverable" IFC: a blocked call starts a search over remedies.
  - The remedies are a prerequisite step, a sanitizer, a call-scoped authority ruling, or a disposable child branch with a schema-restricted exit.
  - Two gates: one before dispatch and one on the returned output.
- **Results:**

  | Benchmark | APPA attacks | APPA utility | Comparison |
  |---|---|---|---|
  | AgentThreatBench | 0/720 | 64.2–76.7% | not given |
  | Bench-Corp | 0/600 | 87–91% | FIDES-based arms: 36–46% utility, 26–35% ASR |

  - Ablations: removing forking drops utility to 56.5%, and removing remedies drops it to 35.0%.
- **AgentDojo omitted on purpose:** frontier models show 0% undefended ASR, and its single-goal read-then-act tasks do not exercise label preservation.
- **Limitations:** non-adaptive attacks; attest-schema constrains the shape of returned values, not their meaning.
- **Relevance:** the most direct attack on the monotone-taint utility cliff.

**3.10 Environment Steering: Using Data Flow Control to Improve Agent Utility and Safety (DFC)** — VERIFIED (fetched https://arxiv.org/abs/2609.35807 and https://arxiv.org/html/2609.35807, first 100k chars)
- **Authors:** Charlie Summers, Prajwal Raghunath, Aaditya Pai, Mayur Kulkarni, Zhuo Zhang, Oliver Kennedy, Eugene Wu.
- **Date:** 19 Sep 2026.
- **Venue:** peer-reviewed: REALM Workshop, EMNLP 2026, per the arXiv comment.
- **Mechanism:**
  - Tool I/O is modelled as database relations.
  - Declarative provenance policies are checked on each proposed insert, which is a tool call.
  - `ON FAIL RETRY` steers the agent with the constraint that failed.
- **AgentDyn results:**
  - Qwen3-235B: 61% TSR and 0% ASR.
  - Averaged over five models: +6.5 TSR and −40.9 ASR versus no defense.
  - Stopping at the first violation cuts TSR by 36.2%.
- **Limitations:**
  - Checks are per action, not per sequence.
  - Policies are LLM-generated and then hand-checked.
  - Over-strict policies cut AgentDojo TSR for Kimi K2.5.

**3.11 PROVISO: Provenance-Informed Action Selection for Secure LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2610.27115)
- **Authors:** Bo Yan, Qi Zhang, Ziwen Kan, Fnu Suya, Song Wang.
- **Date:** 19 Oct 2026.
- **Venue:** preprint.
- **Results:**
  - SkillsBench F1 is 13.84 points above the best baseline; ToolSafe is 7.07 points above.
  - "No baseline exceeds PROVISO in both security and utility".
  - No AgentDojo numbers in the abstract.

---

## Group 4 — Detection/comparison baselines and guard agents (not IFC; included for comparison)

**4.1 MELON: Provable Defense Against Indirect Prompt Injection Attacks in AI Agents** — VERIFIED (fetched https://arxiv.org/abs/2502.05174 and https://arxiv.org/html/2502.05174; see B 4.6)
- **Authors:** Kaijie Zhu, Xianjun Yang, Jindong Wang, Wenbo Guo, William Yang Wang.
- **Date:** v1 7 Feb 2025; v4 10 Jun 2025.
- **Venue:** peer-reviewed: ICML 2025, per the arXiv comment.
- **Code:** https://github.com/kaijiezhu11/MELON
- **Mechanism:** a masked re-execution comparison on tool calls.
- **AgentDojo results, GPT-4o (BU / UA / ASR):**

  | Defense | BU | UA | ASR |
  |---|---|---|---|
  | No defense | 80.41 | 69.08 | 16.06 |
  | Tool Filter | 65.98 | 65.54 | 2.34 |
  | MELON | 68.04 | 58.78 | 0.24 |
  | MELON-Aug | 76.29 | 68.72 | 0.32 |

  - On o3-mini and Llama-3.3-70B, Tool Filter collapses to 4.12 BU.
  - MELON's false-positive rate is 9.28%. All nine false positives were tasks that legitimately ask the agent to follow external instructions.
- **Limitations:**
  - 72.73% of the 66 evasions are response-only, text-to-text attacks.
  - API cost is about 2×.
- **Relevance:** another case of utility loss on tasks that require acting on untrusted instructions.

**4.2 Indirect Prompt Injections: Are Firewalls All You Need, or Stronger Benchmarks? (Tool-Input / Tool-Output Firewalls)** — VERIFIED (fetched https://arxiv.org/html/2510.05244v2, first 100k chars)
- **Authors:** Rishika Bhagwatkar, Kevin Kasa, Abhay Puri, Gabriel Huang, Irina Rish, Graham W. Taylor, Krishnamurthy Dj Dvijotham, Alexandre Lacoste.
- **Date:** v2 23 Mar 2026.
- **Venue:** preprint (NeurIPS 2025 listing seen only in a search snippet).
- **Code:** project page https://firewall-defenses.github.io
- **Mechanism:** a Minimizer on tool inputs and a Sanitizer on tool outputs, both LLMs.
- **AgentDojo results (GPT-4o; BU / UA / ASR):**

  | Defense | BU | UA | ASR |
  |---|---|---|---|
  | None | 83.02 | 50.01 | 57.69 |
  | Sanitizer | 74.09 | 69.15 | 0.00 |
  | Combined | 58.41 | 58.59 | 0.00 |
  | CaMeL (published figures) | 53.60 | 54.50 | 0.00 |

- **Adaptive cascade attack on AD Slack:** the Sanitizer's cumulative ASR reaches 30.0%.
- **Benchmark flaws reported:**
  - AD injections can overwrite task-critical data, and some AD utility checks are brittle.
  - ASB forced attack-tool insertion inflates ASR: 73.58 → 9.25 when tools are freely chosen.
- **Relevance:** near-zero AD ASR is achievable by a non-provable filter, so AD alone does not separate the defenses.

**4.3 GuardAgent: Safeguard LLM Agents by a Guard Agent via Knowledge-Enabled Reasoning** — VERIFIED (fetched https://arxiv.org/abs/2406.09187)
- **Authors:** Zhen Xiang, Linzhi Zheng, Yanjie Li, Junyuan Hong, Qinbin Li, Han Xie, Jiawei Zhang, Zidi Xiong, Chulin Xie, Carl Yang, Dawn Song, Bo Li.
- **Date:** v1 13 Jun 2024; v3 29 May 2025.
- **Venue:** peer-reviewed: ICML 2025, per the arXiv comment.
- **Code:** project page https://guardagent.github.io/
- **Mechanism:** the guard agent turns guard requests into guardrail code.
- **Results:**
  - EICU-AC accuracy over 98%.
  - Mind2Web-SC accuracy 83%.
- **Not an injection benchmark, and not evaluated on AgentDojo.**

**4.4 ShieldAgent: Shielding Agents via Verifiable Safety Policy Reasoning** — VERIFIED (fetched https://arxiv.org/abs/2503.22738)
- **Authors:** Zhaorun Chen, Mintong Kang, Bo Li.
- **Date:** v1 26 Mar 2025; v2 27 Nov 2025.
- **Venue:** preprint on the arXiv page. ICML 2025 is per a search snippet only.
- **Mechanism:** probabilistic rule circuits are extracted from policy documents and verified per action.
- **Results (ShieldAgent-Bench, 3K pairs):**
  - +11.3% over prior methods.
  - 90.1% recall.
  - API queries cut by 64.7%.
- **Not evaluated on AgentDojo.**

**4.5 AgentSentinel: An End-to-End and Real-Time Security Defense Framework for Computer-Use Agents** — VERIFIED (fetched https://arxiv.org/abs/2509.07764)
- **Authors:** Haitao Hu, Peng Chen, Yanpeng Zhao, Yuqi Chen.
- **Date:** 9 Sep 2025.
- **Venue:** preprint on the arXiv page. A CCS 2025 listing appeared only in a citing-paper snippet.
- **Mechanism:** intercepts sensitive operations and audits them against the task context and system traces.
- **Results (BadComputerUse, 60 scenarios):**
  - Average defense success rate is 79.6%; undefended ASR is 87%.
  - That is roughly 1 in 5 attacks still succeeding *(inferred)*.
- **Not evaluated on AgentDojo.**

---

## Group 5 — Benchmarks and evaluations that test system-level defenses' utility and robustness

**5.1 AgentDyn: Are Your Agent Security Defenses Deployable in Real-World Dynamic Environments? (v1 title: "AgentDyn: A Dynamic Open-Ended Benchmark ...")** — VERIFIED (fetched https://arxiv.org/html/2602.03117)
- **Authors:** Hao Li, Ruoyao Wen, Shanghao Shi, Ning Zhang, Yevgeniy Vorobeychik, Chaowei Xiao.
- **Date:** v3 7 May 2026.
- **Venue:** preprint.
- **Code:** https://github.com/leolee99/AgentDyn
- **Benchmark:** 60 open-ended tasks and 560 injection cases, including **helpful third-party instructions**.
- **Results (GPT-4o; BU / UA / ASR):**

  | Defense | BU | UA | ASR |
  |---|---|---|---|
  | No defense | 53.33 | 55.52 | 37.80 |
  | Tool Filter | 8.33 | 4.91 | 4.22 |
  | CaMeL | 0.00 | 0.00 | 0.00 |
  | Progent | 6.67 | 5.83 | 1.69 |
  | DRIFT | 30.00 | 27.09 | 0.83 |
  | Meta SecAlign-70B | 55.00 | 53.35 | 8.98 |

- **Claim:** planning-dependent defenses collapse when tasks need dynamic replanning or must follow legitimate instructions found in data.
- **Relevance:** **the key utility evidence.** CaMeL's AgentDojo security comes with zero utility on data-dependent, open-ended tasks.

**5.2 AutoDojo: A Generative Benchmark for Evaluating Prompt Injection Defenses in LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2606.15057)
- **Authors:** Xinhang Ma, Taoran Li, Chaowei Xiao, Zhiyuan Yu, Ning Zhang, Yevgeniy Vorobeychik.
- **Date:** v1 13 Jun 2026; v3 28 Sep 2026.
- **Venue:** preprint.
- **Code:** https://github.com/xhOwenMa/AutoDojo
- **Claim:** static benchmarks "significantly overestimate defense efficacy", and most defenses either sacrifice considerable utility or are insecure. No numbers in the abstract.

**5.3 Adaptive Evaluation of Out-of-Band Defenses Against Prompt Injection in LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2606.26479)
- **Authors:** Praneeth Narisetty, Shiva Nagendra Babu Kore, Uday Kumar Reddy Kattamanchi, Jayaram Kumarapu.
- **Date:** 25 Jun 2026.
- **Venue:** preprint.
- **Claims:**
  - Adaptive attacks broke twelve **in-band** defenses at over 90% success.
  - The out-of-band defenses discussed are CaMeL, FIDES, Progent, RTBAS and FORGE.
- **Progent result (AD, Qwen2.5-7B):** mean ASR 25.8% → 4.2%. A hand-crafted adaptive attack reached 2.6%, so it did not raise ASR.
- **Utility:** not reported.
- **Limitations:** a small-scale test with one attack template.

---

## Do published system-level defenses already prevent tool-mediated propagation, and where do they fail?

### 1. Near-zero or provable ASR on AgentDojo exists, but at a utility price

All numbers below were read on the fetched pages.

| Defense | AgentDojo ASR | Utility | Source |
|---|---|---|---|
| CaMeL | 0/949 successful attacks | 77% vs 84% undefended (self-reported) | 1.1 |
| CaMeL, as measured by others | 0 | 53.6 BU (firewalls paper); about 30 BU with Qwen / GPT-4o-mini (PACT); 35.4 UA (DRIFT) | 4.2, 3.3, 2.3 |
| FIDES with policy | 0 prompt-injection successes (gpt-4o) | up to −24.5% task completion | 1.2 |
| RTBAS | all targeted attacks blocked | about 2% loss under attack; 7–10% benign loss | 3.1 |
| PACT | 100% security | 38–46% BU vs 46–60 undefended | 3.3 |
| SecureClaw | 0.64% | 60.82 BU vs 70.10 undefended | 2.7 |
| Progent | 1.0% | values in figures (not read) | 2.1 |
| DRIFT | 1.35–1.66% | BU about −6 to +1 | 2.3 |
| Dual-graph | 1% | 76% task completion | 3.4 |
| AgentArmor | 3% | −1% utility | 3.2 |
| Sanitizer firewall (not provable) | 0% | 74 BU | 4.2 |

- Only CaMeL, FIDES, PACT, Conflux and CXI make formal or deterministic claims. Typical benign-utility cost is 7–30 points.

### 2. AgentDojo is not discriminating

- A simple LLM sanitizer also reaches 0% ASR (4.2).
- Frontier models show 0% undefended ASR, according to APPA (3.9).
- Some utility checks are brittle (4.2).

### 3. Where they fail: data-dependent actions

The structural failure is the case where the *legitimate* next action is selected or parameterised by untrusted tool output.

- **Stated by the papers:**
  - CaMeL: "data requires action".
  - FIDES: data-dependent tasks make up 43–44% of the Banking and Slack suites and are not completable under P-T.
  - Design Patterns: concedes the case explicitly.
  - Conflux: safety-only, with no liveness claim.
  - CXI: rejects control from writable data *(inferred)*.
- **Measured on AgentDyn, where tasks need replanning or following helpful third-party instructions:**

  | Defense | BU |
  |---|---|
  | No defense | 53.33 |
  | CaMeL | 0.00 |
  | Progent | 6.67 |
  | Tool Filter | 8.33 |
  | DRIFT | 30.00 |

  - MELON's false positives are likewise tasks that legitimately execute external instructions.
- **Partial remedies:**
  - Recoverable or steering IFC: APPA and DFC, which reaches 61% TSR at 0% ASR on AgentDyn with Qwen3.
  - Argument-role provenance: PACT, CXI typed releases.
  - Constrained-type quarantined outputs: FIDES.
  - None of these is evaluated under adaptive attacks at scale.

### 4. What remains uncovered

1. **Within-privilege and content-channel attacks.** Attacker data that picks *which* allowed object or recipient or *what content* goes into a permitted field passes argument-level checks. Examples are Progent's preference manipulation, SecureClaw's wrong-object residuals, and PACT's out-of-scope content attacks.
2. **Text-to-text propagation.** Injected text that persuades the user without any tool call passes. It is out of scope for CaMeL, FIDES and MELON.
3. **Label loss at boundaries.**
   - Multi-agent hops: MASIF shows FIDES labels are lost across agents.
   - Gateways that reorder or suppress messages break Conflux's theorem.
   - Persistent memory and session boundaries are scoped out by CaMeL (P1-B 5.1, 5.7).
4. **Adaptive evaluation of IFC defenses is thin.**
   - Only Progent has a published adaptive test (5.3, small scale).
   - PACE ran a reduced adaptive search (0 of 30).
   - Firewalls fall to 30% under a cascade attack.
5. **Policy authoring and labelling** are the unverified trusted computing base. Examples:
   - RTBAS assumes labels are correct.
   - PACT's provenance inference is 77.4% accurate.
   - DFC policies are LLM-generated and hand-checked.
6. **No defense reports utility and security together on a benchmark of long multi-step workflows where the right downstream action depends on untrusted tool output.**
   - AgentDyn is the closest, and shows the trade-off has not been solved.
   - APPA, Bench-Corp and Massette are early attempts, all with non-adaptive attacks.

---

### Seen, not fetched (not counted; verify before citing)

- **DRIFT / Firewalls:** the NeurIPS 2025 listing for the Firewalls paper (2510.05244) appeared only in a search result.
- **ShieldAgent:** the ICML 2025 venue appeared only in a search snippet (NSF PAR / Illinois experts pages).
- **AgentSentinel:** the CCS 2025 venue appeared only in a citing-paper snippet. A repository, github.com/m4p1e/agent-sentinel, also appeared only in a search snippet.
- **Faramesh:** appears only as a baseline inside SecureClaw. Its primary source was not located.
- **FORGE:** an out-of-band defense named in 5.3. Its primary source was not located.
- **AgentSentry** (arXiv 2602.22724): runtime-trace baselines (TraceAegis, ProvSEEK). Snippet only.
- **"Extending the Formalism and Theoretical Foundations of Cryptography to AI"** (arXiv 2603.02590): critiques Conseca's per-action policies. Snippet only.
- **PIPES: Securing Agent Perception with Provenance and Priors** (arXiv 2608.12789). Snippet only.
- **RAISED: Self-Distillation for Robustness to Prompt Injection** (arXiv 2610.06401). Snippet only; model-level rather than system-level.
- **PromptArmor:** appears only as a published-number baseline in 4.2.
