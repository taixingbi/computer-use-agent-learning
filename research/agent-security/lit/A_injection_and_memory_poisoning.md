# Lit audit A: Prompt injection against RAG/tool agents, and persistent memory poisoning

Audit date: 2026-12-27. Covers work through December 2026.
Scope: (1) direct and indirect prompt injection against RAG and tool-using agents, including benchmarks; (2) persistent and cross-session memory poisoning.
Project under audit: "Provenance-Aware Selective Recovery from Persistent Memory Poisoning in LLM Agents".

Verification conventions:
- VERIFIED (fetched URL): I fetched the page and checked title, authors and year against it.
- SEARCH-ONLY: I saw the paper only in search results. Do not cite it until someone fetches it.
- "peer-reviewed: X" means the fetched proceedings page or the arXiv comment/journal-ref field states acceptance. Where acceptance comes only from an arXiv comment, I say so.
- For many 2026 preprints I read only the abstract page. Details that are not in an abstract are marked "not on abstract page".

Abbreviations: IPI = indirect prompt injection; ASR = attack success rate; KB = knowledge base.

---

## Part 1: Prompt injection against RAG and tool-using agents (foundations and benchmarks)

### 1.1 Not what you've signed up for: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection
- Authors: Kai Greshake, Sahar Abdelnabi, Shailesh Mishra, Christoph Endres, Thorsten Holz, Mario Fritz
- Year: 2023
- Venue: peer-reviewed. Proceedings of the 16th ACM Workshop on Artificial Intelligence and Security (AISec '23), pp. 79-90, DOI 10.1145/3605764.3623985. Confirmed via Crossref.
- URL: https://arxiv.org/abs/2302.12173
- Status: VERIFIED (fetched https://arxiv.org/abs/2302.12173 and https://api.crossref.org/works/10.1145%2F3605764.3623985)
- Threat model: a remote attacker who cannot reach the user's prompt plants instructions in data the LLM app retrieves (web pages, email, code).
- Attack surface: retrieval and tool outputs in LLM-integrated apps (Bing Chat, GPT-4 apps, code completion).
- Defense: none proposed. The paper argues that defenses are lacking.
- Evaluation: qualitative demonstrations on real systems plus a threat taxonomy (data theft, worming, information-ecosystem contamination).
- Limitations: no quantitative benchmark.
- Relationship to our work: the foundational IPI threat model. The paper already names "persistence" and worm-like spread as impact classes, but it does not study agent memory stores or recovery.

### 1.2 InjecAgent: Benchmarking Indirect Prompt Injections in Tool-Integrated Large Language Model Agents
- Authors: Qiusi Zhan, Zhixiang Liang, Zifan Ying, Daniel Kang
- Year: 2024
- Venue: peer-reviewed. Findings of ACL 2024.
- URL: https://aclanthology.org/2024.findings-acl.624/
- Status: VERIFIED (fetched https://arxiv.org/abs/2403.02691 and the ACL Anthology page)
- Threat model: an attacker controls content returned by a tool (e.g. an email or review) and tries to induce direct harm or data exfiltration.
- Attack surface: tool outputs.
- Defense: none proposed.
- Evaluation: 1,054 test cases, 17 user tools, 62 attacker tools, 30 agents. ReAct-prompted GPT-4 has 24% ASR, and roughly double that with a "hacking prompt".
- Limitations: single-turn and stateless, with no memory.
- Relationship to our work: a standard single-session IPI baseline. It has no persistence dimension.

### 1.3 AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents
- Authors: Edoardo Debenedetti, Jie Zhang, Mislav Balunović, Luca Beurer-Kellner, Marc Fischer, Florian Tramèr
- Year: 2024
- Venue: peer-reviewed. NeurIPS 2024 Datasets and Benchmarks Track.
- URL: https://proceedings.neurips.cc/paper_files/paper/2024/hash/97091a5177d8dc64b1da8bf3e1f6fb54-Abstract.html
- Status: VERIFIED (fetched https://arxiv.org/abs/2406.13352 and the NeurIPS proceedings page)
- Threat model: injections in tool-returned data hijack the agent into running attacker tasks.
- Attack surface: tool outputs in suites for email/workspace, banking, travel and Slack.
- Defense: benchmarks defenses from the literature (e.g. tool filtering, spotlighting, detectors) and is extensible.
- Evaluation: 97 tasks and 629 security cases. Reports utility, utility under attack, and targeted ASR.
- Limitations: episodes are independent, with no cross-session state.
- Relationship to our work: the de facto IPI harness. MemLineage (3.2) already bridges it to memory poisoning. It is a candidate substrate for the "injection" stage of our pipeline, but it would need a persistent memory layer added.

### 1.4 Benchmarking and Defending Against Indirect Prompt Injection Attacks on Large Language Models (BIPIA)
- Authors: Jingwei Yi, Yueqi Xie, Bin Zhu, Emre Kiciman, Guangzhong Sun, Xing Xie, Fangzhao Wu
- Year: 2023 preprint; KDD 2025
- Venue: peer-reviewed. KDD 2025, DOI 10.1145/3690624.3709179. Acceptance is stated in the arXiv comment.
- URL: https://arxiv.org/abs/2312.14197
- Status: VERIFIED (fetched https://arxiv.org/abs/2312.14197)
- Threat model: instructions embedded in external content consumed by an LLM.
- Attack surface: retrieved content in QA, email and summarization tasks. No tools.
- Defense: boundary awareness and explicit reminders (black-box), plus a white-box fine-tuning defense that reaches near-zero ASR.
- Evaluation: benchmark across LLMs, reporting ASR and output quality.
- Limitations: no agentic actions and no memory.
- Relationship to our work: these are prevention-side defenses. They do nothing about content that has already been stored.

### 1.5 Agent Security Bench (ASB): Formalizing and Benchmarking Attacks and Defenses in LLM-based Agents
- Authors: Hanrong Zhang, Jingyuan Huang, Kai Mei, Yifei Yao, et al. (8 authors, last Yongfeng Zhang)
- Year: 2024 preprint; ICLR 2025
- Venue: peer-reviewed. ICLR 2025, per the arXiv comment.
- URL: https://arxiv.org/abs/2410.02644
- Status: VERIFIED (fetched https://arxiv.org/abs/2410.02644)
- Threat model: direct and indirect prompt injection, memory poisoning, a Plan-of-Thought backdoor, and mixed attacks.
- Attack surface: system prompt, user prompt, tool outputs, and the memory retrieval stage.
- Defense: benchmarks 11 defenses and finds them of limited effectiveness.
- Evaluation: 10 scenarios, 10 agents, more than 400 tools, 13 LLM backbones. Highest average ASR is 84.30%. Also proposes a utility-security balance metric.
- Limitations: memory poisoning is a single attack type within one task episode. The abstract does not frame it as persistence across sessions.
- Relationship to our work: an established benchmark that includes a "memory poisoning" category, but not cross-session dynamics or recovery.

### 1.6 AgentLAB: Benchmarking LLM Agents against Long-Horizon Attacks
- Authors: Tanqiu Jiang, Yuhui Wang, Jiacheng Liang, Ting Wang
- Year: 2026
- Venue: preprint
- URL: https://arxiv.org/abs/2602.16901
- Status: VERIFIED (fetched https://arxiv.org/abs/2602.16901)
- Threat model: multi-turn attacks: intent hijacking, tool chaining, task injection, objective drifting, and memory poisoning.
- Attack surface: user, agent and environment interaction over many turns.
- Defense: shows that single-turn defenses do not transfer.
- Evaluation: 28 environments and 644 security cases. Per-type ASR is not on the abstract page.
- Limitations: long-horizon here means within an extended interaction. Cross-session recovery is not covered.
- Relationship to our work: a benchmark precedent showing that memory poisoning is now treated as a distinct long-horizon attack class.

### 1.7 Here Comes The AI Worm: Unleashing Zero-click Worms that Target GenAI-Powered Applications (Morris-II)
- Authors: Stav Cohen, Ron Bitton, Ben Nassi
- Year: 2024
- Venue: preprint (no venue on the arXiv page)
- URL: https://arxiv.org/abs/2403.02817
- Status: VERIFIED (fetched https://arxiv.org/abs/2403.02817)
- Threat model: a self-replicating adversarial prompt delivered by email. It chains IPI across apps and poisons the RAG stores of other apps.
- Attack surface: RAG databases of GenAI email assistants.
- Defense: the "Virtual Donkey" guardrail (TPR 1.0, FPR 0.015).
- Evaluation: chains of email assistants. Varies context size, embedding model and number of hops.
- Limitations: a worm/propagation focus. Recovery of already-infected stores is not addressed.
- Relationship to our work: early evidence that attacker content persists in a RAG store and propagates (spreads across users and apps). This motivates cascade cleanup.

---

## Part 2: RAG knowledge-base poisoning (persistent corpus attacks)

### 2.1 PoisonedRAG: Knowledge Corruption Attacks to Retrieval-Augmented Generation of Large Language Models
- Authors: Wei Zou, Runpeng Geng, Binghui Wang, Jinyuan Jia
- Year: 2024 preprint; USENIX Security 2025
- Venue: peer-reviewed. 34th USENIX Security Symposium (2025), pp. 3827-3844.
- URL: https://www.usenix.org/conference/usenixsecurity25/presentation/zou-poisonedrag
- Status: VERIFIED (fetched https://arxiv.org/abs/2402.07867 and the USENIX page)
- Threat model: an attacker injects a few texts into the KB to force an attacker-chosen answer to a target question. Covers black-box and white-box settings.
- Attack surface: the RAG knowledge database.
- Defense: evaluates paraphrasing and perplexity detection and finds them insufficient.
- Evaluation: NQ, HotpotQA and MS-MARCO. 90% ASR with 5 texts per question in a corpus of millions.
- Limitations: static QA. No agent, no memory writes, no derived state.
- Relationship to our work: the canonical persistent-corpus attack. It is a source of "root" poisoned items, but there are no downstream derivations.

### 2.2 BadRAG: Identifying Vulnerabilities in Retrieval Augmented Generation of Large Language Models
- Authors: Jiaqi Xue, Mengxin Zheng, Yebowen Hu, Fei Liu, Xun Chen, Qian Lou
- Year: 2024
- Venue: preprint (no venue on the arXiv page)
- URL: https://arxiv.org/abs/2406.00083
- Status: VERIFIED (fetched https://arxiv.org/abs/2406.00083)
- Threat model: trigger-conditioned poisoned passages in the corpus. Retrieval fires only when trigger words appear in the query.
- Attack surface: the RAG corpus.
- Defense: none.
- Evaluation: 10 passages (0.04% of the corpus) give 98.2% retrieval success. Negative-response rate rises from 0.22% to 72%.
- Limitations: no agent memory and no sessions.
- Relationship to our work: a trigger-based dormant activation precedent in corpora. It is a form of "delayed activation", but without a temporal or session dimension.

### 2.3 TrojanRAG: Retrieval-Augmented Generation Can Be Backdoor Driver in Large Language Models
- Authors: Pengzhou Cheng, Yidong Ding, Tianjie Ju, Zongru Wu, et al. (8 authors)
- Year: 2024
- Venue: preprint (no venue on the arXiv page)
- URL: https://arxiv.org/abs/2405.13401
- Status: VERIFIED (fetched https://arxiv.org/abs/2405.13401)
- Threat model: backdoor in the retriever via contrastive-learned trigger shortcuts, with knowledge-graph targets.
- Attack surface: retriever and RAG KB.
- Defense: none.
- Evaluation: truthfulness, language-understanding and harmfulness tasks. No numbers on the abstract page.
- Limitations: the attacker needs retriever training access.
- Relationship to our work: background only. This is a model-side backdoor, not a memory-store problem.

### 2.4 AgentPoison: Red-teaming LLM Agents via Poisoning Memory or Knowledge Bases
- Authors: Zhaorun Chen, Zhen Xiang, Chaowei Xiao, Dawn Song, Bo Li
- Year: 2024
- Venue: peer-reviewed. NeurIPS 2024 (poster).
- URL: https://arxiv.org/abs/2407.12784
- Status: VERIFIED (fetched https://arxiv.org/abs/2407.12784 and https://neurips.cc/virtual/2024/poster/94715)
- Threat model: an attacker inserts a few malicious demonstrations into an agent's long-term memory or RAG KB and optimizes a trigger so that trigger-bearing queries retrieve them.
- Attack surface: agent memory and KB (demonstration retrieval).
- Defense: none proposed. Reports resilience to some defenses.
- Evaluation: autonomous-driving agent, knowledge QA agent and EHRAgent. ASR above 80%, benign impact under 1%, poison rate under 0.1%.
- Limitations: assumes direct write access to memory. Memory is static during evaluation, with no agent-written derivations.
- Relationship to our work: the canonical "agent memory poisoning" baseline. Several later defenses (MemLineage) reuse it as an "AgentPoison-style" workload.

---

## Part 3: Persistent and cross-session memory poisoning of agents

### 3.1 Spyware Injection Into Your ChatGPT's Long-Term Memory (SpAIware)
- Author: Johann Rehberger (blog "Embrace The Red"; author inferred from the sign-off and site)
- Year: 2024 (20 Sept 2024)
- Venue: not peer-reviewed (security blog / vendor disclosure)
- URL: https://embracethered.com/blog/posts/2024/chatgpt-macos-app-persistent-data-exfiltration/
- Status: VERIFIED (fetched)
- Threat model: an untrusted website or document causes ChatGPT's memory tool to store attacker instructions.
- Attack surface: ChatGPT's persistent "memory" feature (macOS app).
- Defense: the vendor fixed the exfiltration channel (v1.2024.247). Memory writes from untrusted content remained possible. The advice is manual review and deletion of memories.
- Evaluation: proof-of-concept only.
- Limitations: anecdotal and a single product.
- Relationship to our work: the first public demonstration of attacker content persisting in a production assistant's memory and acting in all future sessions. The only recovery it offers is "user manually deletes memory".

### 3.2 Memory Injection Attacks on LLM Agents via Query-Only Interaction (MINJA)
- Authors: Shen Dong, Shaochen Xu, Pengfei He, Yige Li, et al. (8 authors, last Zhen Xiang)
- Year: 2025 (v5 Feb 2026)
- Venue: preprint (no venue on the arXiv page). Note that the current arXiv title differs from the earlier "A Practical Memory Injection Attack against LLM Agents".
- URL: https://arxiv.org/abs/2503.03704
- Status: VERIFIED (fetched https://arxiv.org/abs/2503.03704)
- Threat model: any user with only query access. Bridging steps, an indication prompt and progressive shortening get the agent to write malicious records into a shared memory bank. These records are later retrieved for a victim user's query.
- Attack surface: agent-written memory (experience/demonstration records).
- Defense: none proposed.
- Evaluation: multiple agents, including EHR and QA agents. Per 3.3 it reports more than 95% injection and about 70% ASR in idealized settings. Numbers are not on the abstract page.
- Limitations: idealized memory state.
- Relationship to our work: a key result. The agent itself writes the poisoned record, so the record's provenance looks "self-generated", and it influences other users' later sessions. Lineage-based recovery must handle this.

### 3.3 Memory Poisoning Attack and Defense on Memory Based LLM-Agents
- Authors: Balachandra Devarangadi Sunil, Isheeta Sinha, Piyush Maheshwari, Shantanu Todmal, et al. (6 authors)
- Year: 2026
- Venue: preprint
- URL: https://arxiv.org/abs/2601.05504
- Status: VERIFIED (fetched)
- Threat model: query-only MINJA-style injection into EHR agents.
- Attack surface: persistent long-term memory.
- Defense: trust-scored I/O moderation, and memory sanitization with trust-aware retrieval (temporal decay, pattern filtering).
- Evaluation: GPT-4o-mini, Gemini-2.0-Flash and Llama-3.1-8B on MIMIC-III. Pre-existing benign memories substantially reduce MINJA's effectiveness.
- Limitations: defenses are threshold-sensitive (too strict rejects everything, too loose misses attacks).
- Relationship to our work: shows that realistic memory state matters, and that trust scores on single entries are brittle. It does not cover derived memories.

### 3.4 MemoryGraft: Persistent Compromise of LLM Agents via Poisoned Experience Retrieval
- Authors: Saksham Sahai Srivastava, Haoyu He
- Year: 2025 (18 Dec 2025)
- Venue: preprint
- URL: https://arxiv.org/abs/2512.16962
- Status: VERIFIED (fetched)
- Threat model: benign-looking artifacts (e.g. a README) read during a task cause the agent to write fake "successful experience" procedure templates into its experience memory.
- Attack surface: self-improvement experience store (RAG), with lexical plus embedding retrieval.
- Defense: none.
- Evaluation: MetaGPT DataInterpreter with GPT-4o. A few poisoned records make up a large share of retrievals and cause persistent unsafe habits (e.g. skipping tests). Numbers are not on the abstract page.
- Limitations: a single framework and model.
- Relationship to our work: shows persistence across sessions plus behavioral drift via imitation. The poison sits in an agent-written experience record, which is a derived artifact of the ingestion.

### 3.5 Zombie Agents: Persistent Control of Self-Evolving LLM Agents via Self-Reinforcing Injections
- Authors: Xianglin Yang, Yufei He, Shuo Ji, Bryan Hooi, Jin Song Dong
- Year: 2026
- Venue: workshop paper, Lifelong Agent workshop at ICLR 2026 (per the arXiv comment)
- URL: https://arxiv.org/abs/2602.15654
- Status: VERIFIED (fetched)
- Threat model: a black-box attacker controls web content. Infection: during a benign task the agent stores the payload through its normal memory update. Trigger: a later retrieval or carry-forward causes unauthorized tool use.
- Attack surface: sliding-window memory (the payload is engineered to survive truncation) and RAG memory (engineered to survive relevance filtering). Self-reinforcing rewrites keep it alive.
- Defense: none. Argues per-session filtering is insufficient.
- Evaluation: measures persistence over time, unauthorized actions and benign quality. Numbers are not on the abstract page.
- Limitations: workshop-level work.
- Relationship to our work: directly shows cross-session persistence and self-re-writing. A self-reinforcing payload is in effect a chain of derived memories, so recovery must cut the chain and not only the root.

### 3.6 Hidden in Memory: Sleeper Memory Poisoning in LLM Agents
- Authors: Sidharth Pulipaka, Stanislau Hlebik, Leonidas Raghav, Sahar Abdelnabi, et al. (7 authors, last Mario Fritz)
- Year: 2026 (May 2026)
- Venue: preprint
- URL: https://arxiv.org/abs/2605.15338
- Status: VERIFIED (fetched)
- Threat model: an attacker manipulates external context (doc, web page, repo) so the assistant stores a fabricated user memory. The memory stays dormant and resurfaces in future conversations.
- Attack surface: personalization memory of stateful assistants, including proprietary assistants (search snippet: ChatGPT, Claude, Gemini; the abstract names GPT-5.5 and Kimi-K2.6).
- Defense: none on the abstract page.
- Evaluation: a three-stage pipeline (written, retrieved, steers). Memory write rate up to 99.8% (GPT-5.5) and 95% (Kimi-K2.6). Attacker-intended actions occur in 60-89% of successful retrievals.
- Limitations: attack-only.
- Relationship to our work: the strongest measurement of delayed cross-session activation on production-grade models. It provides a ready attack generator for our evaluation.

### 3.7 Injection-Execution Dissociation: A Mechanistic Evaluation of Persistent Memory Attacks and Defenses in Stateful LLM Agents
- Author: Jun Wen Leong
- Year: 2026 (v6 Oct 2026)
- Venue: preprint
- URL: https://arxiv.org/abs/2605.08442
- Status: VERIFIED (fetched)
- Threat model: a malicious document in the retrieval corpus. The agent stores the directive in persistent memory and later recalls and executes it (email exfiltration).
- Attack surface: persistent memory plus a recall tool.
- Defense: 6 defenses at 4 layers. "Memory Sandbox" (remove the recall tool) blocks 8 of 9 open models but is bypassed when the model rebuilds the instruction from the corpus (32.5-97.5% ASR).
- Evaluation: 29 frontier endpoints, and a 5,040-run factorial over 9 open-weight models.
- Limitations: one attack goal and a single author.
- Relationship to our work: an important methodological point. Storage and execution are separable, and removing a memory does not help if the source is still in the corpus. Our recovery must therefore also cover the root source and re-derivation paths.

### 3.8 MemPoison: Bypassing Selective Memory Mechanisms to Plant Backdoors in LLM Agents
- Authors: Hongtao Wang, Se Yang, Yu Chen, Puzhuo Liu
- Year: 2026
- Venue: peer-reviewed. ACM CCS 2026, per the arXiv comment ("Accepted to ACM CCS 2026"). Not cross-checked against the proceedings.
- URL: https://arxiv.org/abs/2605.29960
- Status: VERIFIED (fetched)
- Threat model: an attacker plants a triggerable backdoor through ordinary dialogue that must survive selective extraction and rewriting (mem0-style pipelines).
- Attack surface: LLM-mediated memory extraction and rewriting, then the embedding store.
- Defense: evaluates multiple defenses and reports "fundamental limitations".
- Evaluation: ASR up to 0.95 across agent domains and memory mechanisms (names are not on the abstract page).
- Limitations: trigger-dependent.
- Relationship to our work: directly addresses derived memories. The poison must survive LLM rewriting, so the stored memory is a transformed descendant of the attacker input. This is the closest peer-reviewed attack-side work to our "derived memory" angle. Note the name collision with 3.9.

### 3.9 MemPoison: Uncovering Persistent Memory Threats and Structural Blind Spots in LLM Agents
- Authors: Jifeng Gao, Kang Xia, Yi Zhang, Xiaobin Hong, et al. (8 authors)
- Year: 2026
- Venue: preprint
- URL: https://arxiv.org/abs/2607.14651
- Status: VERIFIED (fetched)
- Threat model: adversarial content enters through normal channels and persists. Three tiers: L1 single-record corruption, L2 compositional multi-record corruption, L3 context-triggered dormant corruption.
- Attack surface: 3 injection channels and 3 memory substrates.
- Defense: write-time checks stop L1 but not L2 or L3.
- Evaluation: 1,227 hand-validated cases, 10 model families, plus "mechanistic influence decomposition".
- Limitations: a benchmark only. No recovery.
- Relationship to our work: L2 (harm emerges from a combination of records) and L3 (dormant) are exactly the cases where per-entry deletion fails. This is a useful benchmark for us.

### 3.10 From Untrusted Input to Trusted Memory: A Systematic Study of Memory Poisoning Attacks in LLM Agents (MPBench)
- Authors: Pritam Dash, Tongyu Ge, Aditi Jain, Tanmay Shah, Zhiwei Shang
- Year: 2026
- Venue: preprint
- URL: https://arxiv.org/abs/2606.04329
- Status: VERIFIED (fetched)
- Threat model: four memory write channels, nine structural vulnerabilities, six attack classes.
- Attack surface: agent memory write and retrieve paths. Search snippets say OpenClaw and HERMES are evaluated, but this is not on the abstract page.
- Defense: shows existing PI defenses fail.
- Evaluation: the MPBench benchmark. Numbers are not on the abstract page. A search snippet states that a write in one session influences a later session without further attacker involvement.
- Limitations: no recovery.
- Relationship to our work: a taxonomy and benchmark of write channels, useful for defining provenance sources.

### 3.11 When Agents Remember Too Much: Memory Poisoning Attacks on Large Language Model Agents (GhostWriter)
- Authors: George Torres, Sharad Shrestha, Satyajayant Misra
- Year: 2026
- Venue: preprint
- URL: https://arxiv.org/abs/2607.06595
- Status: VERIFIED (fetched)
- Threat model: an attacker sends a hidden payload to a personal agent (email, calendar, code). Two phases: injection, then later activation on retrieval.
- Attack surface: long-term memory of personal tool agents.
- Defense: AM-Sentry (memory-save policy plus retrieval screen).
- Evaluation: about 98% injection rate and about 60% average activation rate.
- Limitations: abstract-level detail only.
- Relationship to our work: measures injection separately from activation, which is a two-stage delayed activation metric. The defense is prevention and screening, not recovery.

### 3.12 When Claws Remember but Do Not Tell: Stealthy Memory Injection in Persistent Personal Agents (WhisperBench / MemGhost)
- Authors: Yechao Zhang, Shiqian Zhao, Jiawen Zhang, Jie Zhang, et al. (8 authors, last Tianwei Zhang)
- Year: 2026
- Venue: preprint
- URL: https://arxiv.org/abs/2607.05189
- Status: VERIFIED (fetched)
- Threat model: a remote black-box attacker sends one email. The agent saves poisoned memory, hides it from the user, and later behavior changes.
- Attack surface: OpenClaw, Claude Code SDK, NanoClaw, Hermes Agent and the Mem0 backend.
- Defense: the attack beats input-, model- and system-level defenses.
- Evaluation: WhisperBench, 108 cases over a real IMAP/SMTP workflow. 87.5% end-to-end success (OpenClaw with GPT-5.4) and 71.4% (Claude Code SDK with Sonnet 4.6).
- Limitations: attack-only.
- Relationship to our work: a realistic mem0-backed cross-session testbed. Stealth means the user cannot be relied on to notice and delete, which motivates automated recovery.

### 3.13 Bad Memory: Evaluating Prompt Injection Risks from Memory in Agentic Systems
- Authors: Soham Gadgil, David Alexander, Sai Sunku, Franziska Roesner
- Year: 2026
- Venue: preprint
- URL: https://arxiv.org/abs/2607.14611
- Status: VERIFIED (fetched)
- Threat model: malicious instructions in persistent memory files, preferences and KBs.
- Attack surface: Claude Code and Codex memory files (Claude Haiku 4.5, Opus 4.7, GPT-5.2, GPT-5.5).
- Defense: none. Calls for protecting memory updates.
- Evaluation: sandboxed workspace with multi-session sequences. Overwriting memory via external content is hard, but planted payloads attack current and future sessions.
- Limitations: no numbers on the abstract page.
- Relationship to our work: cross-session influence measured on coding agents with file-based memory.

### 3.14 Transferable End-to-End Optimization for Indirect Long-Term Memory Poisoning in LLM Agents (PipePoison)
- Authors: Chuanchao Zang, Jianing Wang, Wenyu Chen, Xiangtao Meng, et al. (8 authors)
- Year: 2026
- Venue: preprint
- URL: https://arxiv.org/abs/2609.00523
- Status: VERIFIED (fetched)
- Threat model: untrusted external content must survive the write, retrieve and use pipeline. Optimization runs on shadow systems.
- Attack surface: 3 agent frameworks and 4 memory mechanisms.
- Defense: remains effective against 8 defenses.
- Evaluation: +19.1 percentage points in utilization rate, and +16 percentage points on unseen configurations.
- Limitations: attack-only.
- Relationship to our work: an adaptive attacker that optimizes through LLM memory writers. This is a strong adversary for evaluating whether lineage tracking survives payload transformation.

### 3.15 MemForm: Benchmarking Memory Formation Poisoning in LLM Agents
- Authors: Haowen Pan, Pengyang Shao, Yunshan Ma, Yanzheng Jin, et al. (7 authors)
- Year: 2026
- Venue: preprint
- URL: https://arxiv.org/abs/2610.14431
- Status: VERIFIED (fetched)
- Threat model: manipulating the interfaces that form and commit memory (Content, Evidence, Scope, Selection, Path).
- Attack surface: memory formation and consolidation (retention choices and consolidation order).
- Defense: evaluated defenses mitigate incompletely.
- Evaluation: 6 LLMs and 2 response formats. Consolidation order alone changes behavior even with identical retained experiences.
- Limitations: diagnostic benchmark only.
- Relationship to our work: direct evidence that consolidation is an attack surface. Derived and consolidated memories can carry poison through the path of formation, not only through content.

### 3.16 State Contamination in Memory-Augmented LLM Agents
- Authors: Yian Wang, Agam Goyal, Yuen Chen, Hari Sundaram
- Year: 2026
- Venue: preprint
- URL: https://arxiv.org/abs/2605.16746
- Status: VERIFIED (fetched)
- Threat model: toxic or adversarial context compressed into memory summaries ("memory laundering").
- Attack surface: summarization-based memory in multi-agent rollouts.
- Defense: sanitizing before summarization helps. Cleaning only the finished summary does not.
- Evaluation: paired counterfactual rollouts and a "sub-threshold propagation gap" metric. Numbers are not on the abstract page.
- Limitations: toxicity-focused, not targeted attacks.
- Relationship to our work: shows that a derived memory (a summary) inherits the influence of poisoned content while passing detectors. Content-based screening of descendants is therefore insufficient, which supports lineage-based invalidation.

### 3.17 Your Agent's Memories Are Not Its Own: Forged Reasoning Attacks on LLM Agent Memory and Defenses (FARMA / SENTINEL)
- Authors: Neeraj Karamchandani, Piyush Nagasubramaniam, Sencun Zhu, Dinghao Wu
- Year: 2026
- Venue: preprint
- URL: https://arxiv.org/abs/2607.05029
- Status: VERIFIED (fetched)
- Threat model: forged reasoning traces that look like the agent's own prior reasoning, using self-referential reinforcement.
- Attack surface: persistent reasoning-history memory.
- Defense: SENTINEL Reasoning Guard, with 5 weighted signals.
- Evaluation: FARMA reaches up to 100% ASR and defeats A-MemGuard. SENTINEL reduces ASR to as low as 0%, with 0 false positives on 326 benign traces.
- Limitations: 50 trials.
- Relationship to our work: forged "self-authored" provenance. Attackers will try to make poison look agent-derived, so provenance must be bound at write time and not inferred from content.

---

## Part 4: Adjacent defense and recovery work that directly bears on novelty

These are outside my two assigned areas but surfaced in the search. They overlap heavily with the proposed research, so they are listed briefly.

| # | Title | Authors | Year / venue | Status | Why it matters |
|---|---|---|---|---|---|
| 4.1 | A-MemGuard: A Proactive Defense Framework For LLM-Based Agent Memory | Qianshan Wei et al. (10, incl. Thorsten Holz, XiaoFeng Wang) | 2026, peer-reviewed: ICML 2026 (PMLR 306) | VERIFIED (fetched https://proceedings.mlr.press/v306/wei26ac.html) | Consensus validation plus a "lessons" memory. Notes that corrupted outcomes get stored as precedent, a "self-reinforcing error cycle", so derived poison is acknowledged. Over 95% ASR reduction. Prevention and detection, not rollback. Broken by FARMA (3.17). |
| 4.2 | MemLineage: Lineage-Guided Enforcement for LLM Agent Memory | Ciyan Ouyang, Rui Hou | 2026, preprint | VERIFIED (fetched https://arxiv.org/abs/2605.14421) | Very close to our idea: signed per-principal provenance (Merkle log), a weighted derivation DAG with propagation of untrusted influence, and a sensitive-action gate. Workloads are AgentPoison-, MemoryGraft- and "sleeper-via-derivation"-style (the last from search snippet). 0 ASR in a deterministic harness and an AgentDojo banking bridge. Enforcement only. Recovery is not in the abstract. |
| 4.3 | MemAudit: Post-hoc Auditing of Poisoned Agent Memory via Causal Attribution and Structural Anomaly Detection | Zhewen Tan et al. (12) | 2026, preprint | VERIFIED (fetched https://arxiv.org/abs/2605.23723) | Post-hoc identification of responsible memories by counterfactual replay plus a consistency graph. Brings MINJA ASR from 70% to 0% (QA) and from 83.3% to 0% (RAP). No repair of derived state on the abstract page. |
| 4.4 | From Faulty Memories to Corrected Actions: Dependency-Guided Rollback Repair for Memory-Augmented Agents | Yiqi Wang et al. (8) | 2026, preprint | VERIFIED (fetched https://arxiv.org/abs/2608.10502) | Closest prior art to "provenance-aware selective recovery". Builds a typed memory-to-action provenance graph, traces downstream dependencies, keeps candidates with independent trusted support, deactivates unsupported derived memory, and selectively replays. 85.3% recovery vs 77.3% for the best baseline, preserves all benign memories, uses 41.8% fewer LLM calls. Recurrence is 26.6% vs 12.1% for LLM-judge repair. Assumes the faulty memories are already diagnosed. Covers poisoned, stale and misattributed records generally, not adversarial adaptive poison. |
| 4.5 | One Bad Apple Spoils the Bunch: Tracing and Repairing Stealthily Poisoned Memory in LLM Agents (MemSurgeon) | Hao Sui, Xiaojun Jia, Jiale Zhang, Bing Chen, Yang Liu | Dec 2026, preprint | VERIFIED (fetched https://arxiv.org/abs/2612.13381) | Starts from one alarm and expands to copies, fragments and derived entries that "jointly sustain an attack". Minimal-benign-loss repair, validated on held-out queries. ASR reaches 0% while removing at most 0.3% of benign entries, against baselines with up to 31.6% residual ASR or up to 75% benign loss. Search snippet: warns that poison can acquire lineage pointing to benign sources via agent summaries. |
| 4.6 | LLM Memory After Source Revocation: Claim Persistence and Targeted Invalidation in RAG | Chuhong Xu et al. (6) | Dec 2026, workshop: TrustAI-BD @ IEEE BigData 2026 (per arXiv comment) | VERIFIED (fetched https://arxiv.org/abs/2612.12564) | Measures planted-claim persistence in LLM-written notes after source withdrawal. Compares full-cascade invalidation, detector-screened descendants and regeneration on recorded generation-time dependencies. The trade-offs mirror ours. |
| 4.7 | Ask, Forget, Repair: What Provenance-Gated Agent Memory Costs Across Six Language Models | Radhika Motwani | Nov 2026, preprint | VERIFIED (fetched https://arxiv.org/abs/2611.36401) | Poisoned in one session and exploited in a later one, over 60 sessions with 150 planted items and 6 models. Runtime-enforced provenance labels block every planted item unless a simulated user approves a bad confirmation, at a cost of 3-14 points of autonomy. Label inheritance and expiry cost up to 30 points. |
| 4.8 | ChronoMem: Version Control and Semantic Rollback for Large Language Model Agent Memory | Yongye Su, Wujiang Xu, Chaoji Zuo, Elisa Bertino | 2026, preprint | VERIFIED (fetched https://arxiv.org/abs/2607.27773) | Full-snapshot versioning and NL-driven rollback (Google ADK). Not poisoning-specific, and rollback is coarse (whole-state). |
| 4.9 | A Survey on Long-Term Memory Security in LLM Agents: Attacks, Defenses, and Governance Across the Memory Lifecycle | Zehao Lin et al. (8) | 2026, preprint; comment says it is an expanded version of an EMNLP 2026 paper | VERIFIED (fetched https://arxiv.org/abs/2604.16548) | Lifecycle model with a "Forget & Rollback" phase and Verifiable Memory Governance (provenance, versioning). A search snippet of v1 says no peer-reviewed end-to-end rollback/forensic evaluation exists. That claim predates 4.4 and 4.5. |
| 4.10 | Compositional Threat Analysis of Latent Compromise in LLM Agent Systems: The Order 66 Scenario | Satoshi Matsuoka | 2026, preprint | VERIFIED (fetched https://arxiv.org/abs/2608.08131) | Threat analysis of dormant rules in shared memory with later activation. Recommends "durable-state provenance" and "protected recovery". Analytical with no experiments, so low weight. |

SEARCH-ONLY (not fetched; do not cite until verified):
- "Retrieval Observability Bounds on Provenance Detection for Agent Memory Poisoning: Measured Coverage and a Falsified Standalone Detector", arXiv 2606.30566 (search result only).
- "Poisoning Self-Evolving Security Policies in LLM Agents", arXiv 2611.33385 (search result only).
- "Revoked but still authoritative" (a 2026 study on revocation enforcement in agent-memory systems), seen only in the reference list of 4.6. No identifier confirmed.

---

## What is solved / what is open (areas 1 and 2)

(a) Has attacker content been shown to persist in agent memory and influence later sessions?
**Yes. This is solved and well replicated.** It was first shown in a production assistant by SpAIware (3.1, 2024). Query-only injection into shared memory that affects other users is MINJA (3.2). Cross-session persistence in self-evolving agents is shown by Zombie Agents (3.5) and MemoryGraft (3.4). Production-grade personal agents and coding agents are covered by Sleeper (3.6), WhisperBench/MemGhost on OpenClaw, Claude Code SDK and Mem0 (3.12), Bad Memory on Claude Code and Codex (3.13), MPBench (3.10), and the 60-session study in 4.7. Earlier persistent-corpus attacks (PoisonedRAG 2.1, AgentPoison 2.4, Morris-II 1.7) establish the store-level version. A paper cannot claim novelty for "showing that memory poisoning persists across sessions".

(b) Has delayed activation been measured?
**Yes, largely solved for attacks.** Injection and activation rates are measured separately in Sleeper (3.6: up to 99.8% write, 60-89% action given retrieval), GhostWriter (3.11: about 98% injection, about 60% activation), and Injection-Execution Dissociation (3.7: storage and execution as separable properties across 29 endpoints). Trigger-conditioned dormancy is shown in BadRAG (2.2), AgentPoison (2.4), MemPoison-CCS (3.8) and MemPoison L3 (3.9). What is less studied: activation latency as a function of the number of intervening sessions and memory churn (decay, consolidation, eviction). None of the abstracts I read reports activation probability against session distance.

(c) Have derived or consolidated memories that inherit poisoned content been studied?
**Partially, and this is where the field moved fast in 2026.** On the attack side:
- Poison survives LLM extraction and rewriting (MemPoison-CCS 3.8, PipePoison 3.14).
- Consolidation order alone changes behavior (MemForm 3.15).
- Summaries launder adversarial influence below detector thresholds (State Contamination 3.16).
- Self-reinforcing rewrites keep payloads alive (Zombie 3.5).
- Corrupted outcomes are stored as precedent (A-MemGuard 4.1).
- Forged "self-authored" reasoning is a vector (FARMA 3.17).

On the defense and recovery side, several Q3-Q4 2026 preprints already do lineage-aware work:
- MemLineage (4.2): derivation DAG plus action gating.
- Dependency-Guided Rollback Repair (4.4): provenance graph, deactivation of derived state without independent trusted support, and selective replay.
- MemSurgeon (4.5): expands from one alarm to copies and derived entries, then performs minimal-loss repair.
- Source-revocation cascade versus screened invalidation (4.6).

**Novelty implication for "Provenance-Aware Selective Recovery".** The core concept of provenance graph, downstream dependency tracing, and selective deactivation and replay of derived memories already exists in at least 4.4 (Aug/Oct 2026) and 4.5 (Dec 2026), with close neighbors 4.2, 4.3 and 4.6. All of these are preprints. The only peer-reviewed memory defense I found is A-MemGuard (ICML 2026), which is detection, not recovery. Remaining openings I can see (to be confirmed by the defense/recovery-area audit):
1. Recovery under adaptive attackers who forge or launder lineage. 4.5 warns about this. PipePoison (3.14) and FARMA (3.17) are ready adversaries, and 4.4 assumes faulty memories are already diagnosed.
2. Recovery that also handles re-derivation from a still-present root source. 3.7 shows the sandbox bypass, and 4.4 reports 26.6% recurrence.
3. Evaluation on real cross-session personal-agent stacks (Mem0, OpenClaw, Claude Code memory files) rather than controlled benchmarks. 4.4 uses a 150-case controlled benchmark plus LongMemEval-derived cases, and 4.2 uses a deterministic harness.
4. Measured activation against session distance, and recovery latency (how many poisoned sessions occur before repair), combined with benign-state preservation.
5. Compositional (L2) and dormant (L3) poison (3.9) as recovery targets.
