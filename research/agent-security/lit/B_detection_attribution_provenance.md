# B. Detection / Attribution (Area 3) and Provenance / Information-Flow Tracking (Area 4)

Literature and novelty audit for: *Provenance-Aware Selective Recovery from Persistent Memory Poisoning in LLM Agents*.
Compiled 2026-12-27. Covers work through December 2026.

**Verification protocol.** I fetched every entry below from its arXiv abstract page, its proceedings page, or the paper PDF, and confirmed the title, authors and year there. The URL fetched is given in each entry.
- **Venue labels.** "Peer-reviewed" is used only when the fetched page states the venue, either as a proceedings page or as the arXiv comment field. Where the venue comes from an arXiv comment, the entry says so. Everything else is labelled "preprint".
- **Detail columns.** The threat model, mechanism and evaluation are summarised from the abstract, or from the paper's first page for the PDFs. Points I inferred and did not read on the page are marked *(inferred)*.
- **Number of entries.** The request was for roughly 12–20 entries. The 2026 agent-memory literature contains many papers that overlap directly with the proposed work, so I kept them all rather than drop the closest prior art.

**Count: 46 VERIFIED, 0 SEARCH-ONLY.** Excluded: two papers seen only in search snippets that I did not fetch (see the "Seen but not fetched" note at the end).

---

## Area 3 — Detection and attribution of prompt injection, RAG poisoning and memory poisoning

### 3A. Generic prompt-injection detectors

**3.1 Formalizing and Benchmarking Prompt Injection Attacks and Defenses** — VERIFIED (fetched https://arxiv.org/abs/2310.12815 and https://arxiv.org/html/2310.12815v5)
- Authors: Yupei Liu, Yuqi Jia, Runpeng Geng, Jinyuan Jia, Neil Zhenqiang Gong. Year: 2023 (arXiv), 2024 (venue).
- Venue: peer-reviewed: USENIX Security 2024, per the arXiv comment.
- Threat model: an attacker controls the data given to an LLM-integrated application and injects an instruction or task.
- Attack surface: the data or prompt channel of a single LLM call.
- Defense mechanism: a benchmark of 5 attacks against 10 prevention and detection defenses, including **known-answer detection (KAD)**: "Construct an instruction with known answer to verify if the instruction is followed by the LLM."
- Evaluation: 10 LLMs and 7 tasks. KAD has a false-positive rate near 0, a low false-negative rate against the Combined Attack, but a high false-negative rate for other attacks (e.g. 0.53 and 0.76 on grammar correction).
- Limitations: KAD only detects whether the data *overrides an instruction*. A payload that is a plausible false fact and contains no instruction does not displace the known answer, so KAD is structurally blind to it *(inferred)*.
- Relevance: this is the canonical baseline for "detecting contamination". It establishes that the detection target is instruction-following, not falsehood.

**3.2 DataSentinel: A Game-Theoretic Detection of Prompt Injection Attacks** — VERIFIED (fetched https://arxiv.org/abs/2504.11358)
- Authors: Yupei Liu, Yuqi Jia, Jinyuan Jia, Dawn Song, Neil Zhenqiang Gong. Year: 2025.
- Venue: peer-reviewed: IEEE S&P 2025 (Distinguished Paper), per the arXiv comment.
- Threat model: injected instructions in inputs, including adaptive attackers who try to evade the detector.
- Attack surface: inputs to LLM applications and agents.
- Defense mechanism: an LLM fine-tuned as a detector. Training is a minimax game in which injected prompts are optimised to evade it. It generalises KAD.
- Evaluation: several benchmarks and LLMs, with known and adaptive injections.
- Limitations: it is still defined in terms of injected *tasks*. It gives a per-input verdict only, with no source attribution and no handling of downstream state.
- Relevance: a candidate write-time filter for memory writes. It does not address non-instruction falsehoods or recovery.

**3.3 Attention Tracker: Detecting Prompt Injection Attacks in LLMs** — VERIFIED (fetched https://arxiv.org/abs/2411.00348)
- Authors: Kuo-Han Hung, Ching-Yun Ko, Ambrish Rawat, I-Hsin Chung, Winston H. Hsu, Pin-Yu Chen. Year: 2024.
- Venue: preprint. The arXiv page lists no venue.
- Threat model: direct or indirect prompt injection.
- Attack surface: the prompt context.
- Defense mechanism: training-free. It monitors "important heads" whose attention shifts away from the original instruction (the "distraction effect").
- Evaluation: AUROC up to 10% better than prior detectors across models, datasets and attacks.
- Limitations: it requires white-box attention access. The signal is defined as attention moving from the instruction to an injected instruction, so it is unlikely to fire on a fact-only payload *(inferred)*.
- Relevance: an internal-signal detector that could flag at write time. It provides no provenance.

**3.4 InjecGuard: Benchmarking and Mitigating Over-defense in Prompt Injection Guardrail Models** — VERIFIED (fetched https://arxiv.org/abs/2410.22770)
- Authors: Hao Li, Xiaogeng Liu. Year: 2024.
- Venue: preprint. No venue is listed.
- Threat model: prompt injection. The paper's focus is false positives in guard classifiers of the PromptGuard type.
- Attack surface: text inputs.
- Defense mechanism: the NotInject benchmark (339 benign samples containing trigger words) plus the InjecGuard classifier trained to reduce trigger-word bias.
- Evaluation: state-of-the-art guard models fall to about 60% accuracy on NotInject. InjecGuard is reported 30.8% better than the prior best.
- Limitations: classifier guards key on lexical features of instructions and over-defend on benign text.
- Relevance: evidence that classifier guards trade precision against recall even on *instruction* content. Per-entry blocking of memory would cause high benign loss.

**3.5 Adaptive Attacks Break Defenses Against Indirect Prompt Injection Attacks on LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2503.00061)
- Authors: Qiusi Zhan, Richard Fang, Henil Shalin Panchal, Daniel Kang. Year: 2025.
- Venue: peer-reviewed: NAACL 2025 Findings, per the arXiv comment.
- Threat model: indirect prompt injection against tool-using agents, with an adaptive attacker who knows the defense.
- Defense mechanism: none; this is an evaluation paper. It breaks 8 defenses, including detectors.
- Evaluation: attack success above 50% against every defense.
- Limitations: covers instruction-style indirect prompt injection only.
- Relevance: motivates the premise that detection will miss some poisoned writes, so recovery after the fact is needed.

### 3B. RAG-poisoning detection, robustness and traceback

**3.6 Traceback of Poisoning Attacks to Retrieval-Augmented Generation (RAGForensics)** — VERIFIED (fetched https://arxiv.org/abs/2504.21668)
- Authors: Baolei Zhang, Haoran Xin, Minghong Fang, Zhuqing Liu, Biao Yi, Tong Li, Zheli Liu. Year: 2025.
- Venue: peer-reviewed: The Web Conference 2025, per the arXiv comment.
- Threat model: an attacker injects poisoned texts into a RAG knowledge base (PoisonedRAG-style), including false-fact payloads.
- Attack surface: a static knowledge corpus.
- Defense mechanism: *post-hoc traceback*. Starting from a misbehaving output, it iteratively retrieves subsets of texts and uses an LLM prompt to flag the responsible poisoned texts.
- Evaluation: several datasets and state-of-the-art poisoning attacks.
- Limitations: it assumes a static corpus of independent passages. It does not model texts *derived* from poisoned texts, or writes made by the system itself.
- Relevance: **the closest RAG-side analogue of "attribute a failure to its source".** It stops at identifying the source. Cascading to dependent memories is outside its scope.

**3.7 Certifiably Robust RAG against Retrieval Corruption (RobustRAG)** — VERIFIED (fetched https://arxiv.org/abs/2405.15556)
- Authors: Chong Xiang, Tong Wu, Zexuan Zhong, David Wagner, Danqi Chen, Prateek Mittal. Year: 2024 (v2 2026).
- Venue: preprint. No venue on the arXiv page.
- Threat model: up to k corrupted passages among those retrieved, with an adaptive attacker.
- Defense mechanism: isolate-then-aggregate. It answers from each passage group separately, then aggregates by keyword or decoding, with certified robustness for some queries.
- Evaluation: open-domain QA and long-form generation, 3 datasets, 3 LLMs.
- Limitations: inference-time masking only. Nothing is detected or removed, and the guarantee degrades as k grows, for instance when poison spreads into many derived entries *(inferred)*.
- Relevance: prevention or tolerance, not recovery. Once poison is copied into many memories, the "few corrupted passages" assumption breaks.

**3.8 TrustRAG: Enhancing Robustness and Trustworthiness in Retrieval-Augmented Generation** — VERIFIED (fetched https://arxiv.org/abs/2501.00879)
- Authors: Huichi Zhou, Kin-Hei Lee, Zhonghao Zhan, Yue Chen, et al. (8 authors). Year: 2025.
- Venue: preprint.
- Threat model: poisoned documents in the corpus.
- Defense mechanism: clustering in embedding space to flag suspicious groups, then LLM self-assessment for malicious or conflicting content.
- Evaluation: retrieval accuracy and attack resistance (qualitative in the abstract).
- Limitations: clustering assumes poisoned passages cluster together. Applies at retrieval time only.
- Relevance: the clustering and conflict signal resembles "find the group of related poisoned entries", but it is not provenance-based.

**3.9 Benchmarking Poisoning Attacks against Retrieval-Augmented Generation** — VERIFIED (fetched https://arxiv.org/abs/2505.18543)
- Authors: Baolei Zhang, Haoran Xin, Jiatong Li, Dongzhe Zhang, et al. (8 authors). Year: 2025.
- Venue: preprint.
- Scope: 5 QA datasets plus 10 expanded variants, 13 attacks, 7 defenses, and advanced RAG including agent-based systems.
- Finding: the defenses tested "fail to provide robust protection".
- Relevance: benchmark evidence that existing RAG-poisoning defenses, including detection-style ones, are weak.

**3.10 Secure Retrieval-Augmented Generation against Poisoning Attacks (RAGuard)** — VERIFIED (fetched https://arxiv.org/abs/2510.25025)
- Authors: Zirui Cheng, Jikai Sun, Anjun Gao, Yueyang Quan, et al. (7 authors). Year: 2025.
- Venue: peer-reviewed: IEEE BigData 2025, per the arXiv comment ("to appear").
- Defense mechanism: widens retrieval scope to dilute poison, then applies chunk-wise perplexity filtering and text-similarity filtering.
- Evaluation: large datasets and adaptive attacks. The abstract gives no TPR or FPR.
- Limitations: surface statistics. Entries 3.11 and 3.12 report that perplexity separates fluent LLM-written false facts poorly.
- Relevance: a detection baseline for false-fact content.

**3.11 TRIS: A Tri-Layer Retrieval Integrity Sieve Against Knowledge Poisoning** — VERIFIED (fetched https://aclanthology.org/2026.findings-emnlp.2122/)
- Authors: Muhaimin Bin Munir, Akib Jawad Ononto, Nazia Shehnaz Joynab, Bhavani Thuraisingham, Latifur Khan. Year: 2026.
- Venue: peer-reviewed: Findings of EMNLP 2026.
- Threat model: knowledge poisoning, where crafted documents steer the model to attacker-chosen answers.
- Defense mechanism: a three-layer middleware made of multi-embedding clustering with a judge model, a trigger-and-payload structure filter, and an answer-consistency check.
- Evaluation: NQ, HotpotQA and MS-MARCO.
- Limitations: an adaptive attacker who rephrases triggers succeeds more often. The consistency check adds about 16–19 s per query.
- Relevance: detection for false-fact payloads exists but is not robust to adaptive attackers.

**3.12 TriShieldRAG: 3 Rings, One Blind Spot in Layered Defenses for Retrieval-Augmented Generation** — VERIFIED (fetched https://arxiv.org/abs/2607.23838)
- Authors: Susil Kumar Mohanty, Rohit Patel, Kosuru Yuvaraj, Jeenal Chaudhary, Disha Singhania. Year: 2026.
- Venue: preprint. The v2 comment withdraws the v1 headline result.
- Defense mechanism: an ingest guard, trust-aware re-ranking, and consensus across three LLMs.
- Evaluation: attack success on full NQ falls from 79% to 1% against plain PoisonedRAG. With formatting-only adaptive attacks, the ingest guard is evaded on 500 of 500 documents and attack success is about the undefended level (62% vs 56%). Cross-model agreement reaches 0.96 while attack success approaches 99%.
- Relevance: **direct evidence that layered detectors collapse under adaptive false-fact poisoning, and that consensus signals can be inverted.** This is also the failure mode reported for A-MemGuard (3.16, 3.17).

### 3C. Context attribution (output to source)

**3.13 ContextCite: Attributing Model Generation to Context** — VERIFIED (fetched https://arxiv.org/abs/2409.00729 and https://proceedings.neurips.cc/paper_files/paper/2024/hash/adbea136219b64db96a9941e4249a857-Abstract-Conference.html)
- Authors: Benjamin Cohen-Wang, Harshay Shah, Kristian Georgiev, Aleksander Mądry. Year: 2024.
- Venue: peer-reviewed: NeurIPS 2024 (proceedings page).
- Mechanism: a surrogate model learned from context ablations. Its weights serve as attribution scores for spans of the context.
- Evaluation: claim verification, context pruning and **poisoning detection**.
- Limitations: attributes within a single generation. Ablation cost grows with context size.
- Relevance: a building block for *inferring* write-time provenance (which inputs caused a memory write) when explicit lineage is unavailable or has been laundered.

**3.14 TracLLM: A Generic Framework for Attributing Long Context LLMs** — VERIFIED (fetched https://arxiv.org/abs/2506.04202)
- Authors: Yanting Wang, Wei Zou, Runpeng Geng, Jinyuan Jia. Year: 2025.
- Venue: peer-reviewed: USENIX Security 2025, per the arXiv comment.
- Mechanism: context traceback using informed search, score ensembling and denoising. It is more efficient and accurate than Shapley-style attribution.
- Evaluation: forensic use against prompt injection and knowledge corruption, among other applications.
- Limitations: works on one output and one context. It does not chain across sessions or memory writes.
- Relevance: same as 3.13. It could label each memory write with its causal inputs; chaining those labels across writes is not done.

### 3D. Agent-memory-specific detection, auditing and repair (2025–2026)

**3.15 A-MemGuard: A Proactive Defense Framework for LLM-Based Agent Memory** — VERIFIED (fetched https://arxiv.org/abs/2510.02373 and https://proceedings.mlr.press/v306/wei26ac.html)
- Authors: Qianshan Wei, Tengchao Yang, Yaochen Wang, Xinfeng Li, et al. (10 authors). Year: 2025 (arXiv), 2026 (venue).
- Venue: peer-reviewed: ICML 2026 (PMLR vol. 306).
- Threat model: injected memory records that look benign and activate in specific contexts. Corrupted outcomes are stored as precedent, creating a self-reinforcing error cycle.
- Defense mechanism: consensus validation across reasoning paths from related memories, plus a dual "lessons" memory consulted before actions.
- Evaluation: attack success reduced by more than 95% across benchmarks, with minimal utility cost.
- Limitations: consensus is beaten by flooding with consistent forged entries (3.16). It does not remove poison already stored or trace dependants.
- Relevance: **it names the cascade problem (self-reinforcement) but answers it with prevention at action time, not provenance-based recovery.**

**3.16 Your Agent's Memories Are Not Its Own: Forged Reasoning Attacks on LLM Agent Memory and Defenses (FARMA / SENTINEL)** — VERIFIED (fetched https://arxiv.org/abs/2607.05029)
- Authors: Neeraj Karamchandani, Piyush Nagasubramaniam, Sencun Zhu, Dinghao Wu. Year: 2026.
- Venue: preprint.
- Threat model: forged reasoning traces written in evasive language, plus self-referential reinforcement.
- Defense mechanism: SENTINEL's Reasoning Guard scores candidate entries on five weighted forgery signals.
- Evaluation: FARMA reaches up to 100% attack success and beats keyword filters and A-MemGuard. SENTINEL reduces attack success to as low as 0%, with 0 false positives on 326 benign traces.
- Limitations: a small benign set. Provenance and recovery are not addressed.
- Relevance: write-time screening. It shows that consensus defenses fail against reinforcement.

**3.17 MEMSAD: Gradient-Coupled Anomaly Detection for Memory Poisoning in Retrieval-Augmented Agents** — VERIFIED (fetched https://arxiv.org/abs/2605.03482)
- Authors: Ishrith Gowda (the arXiv page lists one author; the PDF link text mentions one more). Year: 2026.
- Venue: preprint (submitted to NeurIPS 2026).
- Threat model: a Stackelberg game with three attack classes on agent memory retrieval.
- Defense mechanism: calibration-based anomaly detection with a certified detection radius.
- Evaluation: composite defenses reach TPR 1.00 and FPR 0.00 on the evaluated attacks, but **synonym substitution evades detection** (ΔASR ≈ 0). Precision is not reported.
- Relevance: high recall and precision are reported only against non-adaptive attacks. Paraphrase breaks it.

**3.18 MemSentry: A Framework for Detecting Persistent Memory Poisoning in Agentic AI** — VERIFIED (fetched https://arxiv.org/abs/2609.08747)
- Authors: Ayan Roy, Kaustuvi Basu. Year: 2026.
- Venue: preprint.
- Defense mechanism: write-time screening with Accept, Review or Quarantine decisions, based on source trust, semantic risk, reach, access risk and posture change.
- Evaluation: 1,000 GPT-4-generated scenarios. SBERT+LR reaches 91.7% accuracy and 0.908 macro-F1.
- Limitations: synthetic data and no adaptive attacker. Preventive only.
- Relevance: uses source trust at write time, but no lineage and no recovery.

**3.19 MemAudit: Post-hoc Auditing of Poisoned Agent Memory via Causal Attribution and Structural Anomaly Detection** — VERIFIED (fetched https://arxiv.org/abs/2605.23723)
- Authors: Zhewen Tan, Yilun Yao, Huiyan Jin, Wenhan Yu, et al. (12 authors). Year: 2026.
- Venue: preprint.
- Threat model: MINJA-style query-only memory injection, audited after harm has occurred.
- Defense mechanism: a counterfactual replay score (CMIS) for each memory's causal contribution to harm, fused with a structural anomaly score on a memory consistency graph. The top-ranked memories are then removed.
- Evaluation: attack success after removal falls from 70% to 0% on QA (GPT-4o) and from 83.3% to 0% on RAP agent tasks.
- Limitations: attribution is causal and replay-based, not lineage-based. Derived memories are reached only if they are themselves ranked.
- Relevance: **direct prior art for "post-hoc attribution of harm to stored memories, then removal".** It differs from the proposal in using no write-time provenance and doing no dependency cascade.

**3.20 One Bad Apple Spoils the Bunch: Tracing and Repairing Stealthily Poisoned Memory in LLM Agents (MemSurgeon)** — VERIFIED (fetched https://arxiv.org/abs/2612.13381)
- Authors: Hao Sui, Xiaojun Jia, Jiale Zhang, Bing Chen, Yang Liu. Year: 2026 (submitted 8 Dec 2026).
- Venue: preprint.
- Threat model: memory poisoned through ordinary inputs such as email and web pages. The poison spans groups of entries: **copies, fragments and derived entries**.
- Defense mechanism: starting from a single alarm, it expands to related entries, identifies those that supply what the attack needs, and chooses the repair with least benign loss. It validates on held-out queries to statistically bound the residual attack success rate.
- Evaluation: 3 testbeds and 5 attacks. Attack success goes to 0% with at most 0.3% of benign entries removed, whereas baseline repairs leave up to 31.6% attack success or remove up to 75% of benign entries.
- Limitations: the abstract does not say how relatedness is determined. Search snippets suggest it does *not* require trusted recorded lineage (unverified against the paper text).
- Relevance: **the closest prior art to "selective recovery including derived memories".** The remaining open question is whether *recorded* provenance does better than inferred relatedness, especially under laundering (4.12).

**3.21 Retrieval Observability Bounds on Provenance Detection for Agent Memory Poisoning** — VERIFIED (fetched https://arxiv.org/abs/2606.30566)
- Author: Jun Wen Leong. Year: 2026 (v3 Sep 2026).
- Venue: preprint.
- Finding: a trajectory "retrieval-before-exfiltration" provenance signature is visible only when memory access produces logged tool calls. As a standalone detector it fails, with false-positive rates of 24.7–57.6% across 13 models and precision of at most 3.85% at 1% prevalence.
- Relevance: **a negative result.** Provenance signals inferred from trajectories alone are poor detectors, which supports explicit write-time provenance.

**3.22 MemForm: Benchmarking Memory Formation Poisoning in LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2610.14431)
- Authors: Haowen Pan, Pengyang Shao, Yunshan Ma, Yanzheng Jin, et al. (7 authors). Year: 2026.
- Venue: preprint.
- Scope: poisoning at five memory-formation interfaces (Content, Evidence, Scope, Selection, Path) across 6 LLMs.
- Findings: susceptibility at all five interfaces. Defenses give only partial, interface-dependent mitigation.
- Relevance: a benchmark candidate. It shows that poison can be introduced in *how* memories are formed, including consolidation order, and not only in their content.

**3.23 MemoryDojo: Benchmarking Poisoning Through LLM Agent Memory** — VERIFIED (fetched https://arxiv.org/abs/2611.09721)
- Authors: David H. Yang, Blake Bullwinkel, Amanda Minnich, Mohammad Mohammadi Amiri, Giorgio Severi. Year: 2026.
- Venue: preprint.
- Scope: 155 multi-session trajectories, 4 domains, 5 memory systems. Every system is vulnerable, and the paper adds memory-aware poison optimisation.
- Relevance: a strong evaluation substrate for cross-session propagation.

**3.24 MemSecBench: Tracking Agent Memory Poisoning from Persistence to Consequence and Repair** — VERIFIED (fetched https://arxiv.org/abs/2607.27080)
- Authors: Xuanze Chen, Xukang Xie, Wentao Fu, Jiajun Zhou, et al. (6 authors). Year: 2026.
- Venue: preprint.
- Scope: 310 cases under a Write–Execute–Forget protocol.
- Findings: poison persists in 84.2% of cases and the full chain succeeds in 50.3%. **Selective repair succeeds in only 56.1% of poisoned cases**, with gaps of up to 41.3 points between memory stacks.
- Relevance: **an existing benchmark that already measures selective repair.** The proposal should evaluate on it or explain why not.

---

## Area 4 — Provenance and information-flow tracking for LLM agents

### 4A. IFC, taint tracking and isolation (prevention at action time)

**4.1 Defeating Prompt Injections by Design (CaMeL)** — VERIFIED (fetched https://arxiv.org/abs/2503.18813)
- Authors: Edoardo Debenedetti, Ilia Shumailov, Tianqi Fan, Jamie Hayes, et al. (10 authors). Year: 2025.
- Venue: preprint. The arXiv page lists no venue.
- Threat model: indirect prompt injection through untrusted data.
- Defense mechanism: separates control flow (from the trusted query, planned by a privileged LLM) from data flow (handled by a quarantined LLM). Values carry capabilities, and policies are enforced at tool calls.
- Evaluation: AgentDojo, where 77% of tasks are solved with provable security vs 84% undefended.
- Limitations: designed for a single task. There is no persistent cross-session memory semantics, and data can still be *wrong* without changing control flow *(inferred)*.
- Relevance: the canonical "provenance-tagged values" design. Capabilities could be persisted to memory writes, but CaMeL uses them only to gate actions.

**4.2 Securing AI Agents with Information-Flow Control (FIDES)** — VERIFIED (fetched https://arxiv.org/abs/2505.23643)
- Authors: Manuel Costa, Boris Köpf, Aashish Kolluri, Andrew Paverd, et al. (9 authors). Year: 2025.
- Venue: preprint.
- Mechanism: a formal planner model with dynamic taint tracking of confidentiality and integrity labels, deterministic policy enforcement, and selective hiding primitives.
- Evaluation: AgentDojo, plus a task taxonomy for the security–utility trade-off.
- Relevance: label propagation is exactly what memory provenance needs. Its use is prevention, not recovery.

**4.3 System-Level Defense against Indirect Prompt Injection Attacks: An Information Flow Control Perspective (f-secure)** — VERIFIED (fetched https://arxiv.org/abs/2409.19091)
- Authors: Fangzhou Wu, Ethan Cecchetti, Chaowei Xiao. Year: 2024.
- Venue: preprint.
- Mechanism: a planner–executor split with a security monitor that keeps untrusted input out of planning. Includes formal models.
- Relevance: same family as CaMeL and FIDES. No memory persistence and no recovery.

**4.4 IsolateGPT: An Execution Isolation Architecture for LLM-Based Agentic Systems** — VERIFIED (fetched https://arxiv.org/abs/2403.04960)
- Authors: Yuhao Wu, Franziska Roesner, Tadayoshi Kohno, Ning Zhang, Umar Iqbal. Year: 2024.
- Venue: peer-reviewed: NDSS 2025, per the arXiv comment.
- Mechanism: execution isolation between third-party natural-language apps. Overhead is under 30% for about 75% of queries.
- Relevance: compartmentalisation could bound the blast radius of poisoned memory. It does not track provenance.

**4.5 Progent: Securing AI Agents with Privilege Control** — VERIFIED (fetched https://arxiv.org/abs/2504.11703)
- Authors: Tianneng Shi, Jingxuan He, Zhun Wang, Hongwei Li, et al. (7 authors). Year: 2025 (v3 May 2026).
- Venue: preprint.
- Mechanism: symbolic least-privilege policies over tool calls. An LLM updates the policy, and an SMT solver classifies each update as a narrowing or an expansion.
- Evaluation: AgentDojo and ASB.
- Relevance: action gating only.

**4.6 MELON: Provable Defense Against Indirect Prompt Injection Attacks in AI Agents** — VERIFIED (fetched https://arxiv.org/abs/2502.05174)
- Authors: Kaijie Zhu, Xianjun Yang, Jindong Wang, Wenbo Guo, William Yang Wang. Year: 2025.
- Venue: peer-reviewed: ICML 2025, per the arXiv comment.
- Mechanism: re-executes with the user prompt masked. If the actions are similar, they do not depend on the user, so an attack is flagged.
- Relevance: a **counterfactual dependency test** (does this action depend on the user or on the tool output?). The same idea could test whether a memory write depends on an untrusted input. Here it is used only at action time.

**4.7 Defending Against Indirect Prompt Injection Attacks With Spotlighting** — VERIFIED (fetched https://arxiv.org/abs/2403.14720)
- Authors: Keegan Hines, Gary Lopez, Matthew Hall, Federico Zarfati, Yonatan Zunger, Emre Kiciman. Year: 2024.
- Venue: preprint.
- Mechanism: input transformations such as delimiting, datamarking and encoding, which signal provenance to the model. Attack success falls from over 50% to under 2% on GPT models.
- Relevance: a "soft provenance" signal inside the prompt. It is lost when content is consolidated into memory (see 4.11 on laundering).

**4.8 StruQ: Defending Against Prompt Injection with Structured Queries** — VERIFIED (fetched https://arxiv.org/abs/2402.06363)
- Authors: Sizhe Chen, Julien Piet, Chawin Sitawarin, David Wagner. Year: 2024.
- Venue: peer-reviewed: USENIX Security 2025, per the arXiv comment.
- Mechanism: separate prompt and data channels, with fine-tuning to ignore instructions in the data channel.
- Relevance: input separation targets *instructions*. A false fact in the data channel is still used, by design.

**4.9 SecAlign: Defending Against Prompt Injection with Preference Optimization** — VERIFIED (fetched https://arxiv.org/abs/2410.05451)
- Authors: Sizhe Chen, Arman Zharmagambetov, Saeed Mahloujifar, Kamalika Chaudhuri, et al. (6 authors). Year: 2024.
- Venue: peer-reviewed: ACM CCS 2025, per the arXiv comment.
- Mechanism: preference optimisation (secure vs insecure responses). Injection success falls below 10%.
- Relevance: same as 4.8. It does not address non-instruction poisoning.

### 4B. Provenance and lineage for agent memory (2026)

**4.10 MemLineage: Lineage-Guided Enforcement for LLM Agent Memory** — VERIFIED (fetched https://arxiv.org/abs/2605.14421)
- Authors: Ciyan Ouyang, Rui Hou. Year: 2026.
- Venue: preprint.
- Threat model: untrusted content written into persistent memory that resurfaces later and justifies sensitive actions.
- Defense mechanism: a Merkle log of signed per-principal entries and a **weighted derivation graph recording which retrieved entries influenced each new memory**. Untrusted influence propagates along strong edges, and a sensitive-action gate refuses actions whose justification descends from an external ancestor.
- Evaluation: a deterministic harness plus AgentDojo banking tasks. Attack success is zero, with negligible overhead.
- Limitations: the abstract describes **gating only, not recovery or rollback**. Results come from a deterministic harness, and the authors flag integration gaps.
- Relevance: **it already builds write-time memory lineage (which inputs caused which memory).** Using that lineage for selective recovery, rather than for gating, is the remaining delta.

**4.11 Memory Provenance Laundering in LLM Agents: A Non-Amplification Firewall for Persistent Memory (PPMF)** — VERIFIED (fetched https://arxiv.org/abs/2607.29167)
- Authors: Jinghan Xu, Yiyong Xiao, Wanru Shao, Hankai Liu, Xinjin Li. Year: 2026.
- Venue: preprint (submitted to EMNLP 2026).
- Threat model: consolidation turns an external observation into apparent user history, dropping its low-trust label ("provenance laundering").
- Defense mechanism: middleware that keeps provenance maintained by the platform and approves tool calls only when the authority of the memories involved matches the action's risk.
- Evaluation: vulnerable consolidated memories reach attack success of up to 1.0. No unauthorised high-risk action passes the gate.
- Relevance: identifies consolidation as the step where provenance is lost. Prevention only.

**4.12 Securing LLM-Agent Long-Term Memory Against Poisoning: Non-Malleable, Origin-Bound Authority with Machine-Checked Guarantees (TMA-NM)** — VERIFIED (fetched https://arxiv.org/abs/2606.24322)
- Author: Yedidel Louck. Year: 2026.
- Venue: preprint.
- Claim: content-based and **lineage-based defenses cannot be sound under laundering**, whether through self-summarisation, echoes from trusted tools or fabricated corroboration. Binding origin at write time is necessary, and with Sybil-resistant corroboration it is sufficient.
- Mechanism: non-malleable IFC for memory, with TLA+ model checking.
- Evaluation: 8 frontier models. Existing defenses are laundered in up to 68% of attacks, and TMA-NM blocks all tested attacks.
- Relevance: **a direct challenge to any lineage-based recovery design.** The proposal must show its provenance graph is non-malleable, meaning origin labels are assigned by the runtime and not inferred by the LLM.

**4.13 Ask, Forget, Repair: What Provenance-Gated Agent Memory Costs Across Six Language Models** — VERIFIED (fetched https://arxiv.org/abs/2611.36401)
- Author: Radhika Motwani. Year: 2026.
- Venue: preprint.
- Setting: a 60-session synthetic back-office workload with 150 planted items per model, under three conditions: no defense, labels shown to the model, and labels enforced by the runtime.
- Findings: labels shown to the model leave 15% and 67% wrong actions for two of the six models. Runtime enforcement blocks every planted item but caps unassisted correct completion at 86%.
- Relevance: quantifies the utility cost of provenance gating, which motivates recovery-oriented alternatives with lower friction.

**4.14 From Faulty Memories to Corrected Actions: Dependency-Guided Rollback Repair for Memory-Augmented Agents** — VERIFIED (fetched https://arxiv.org/abs/2608.10502)
- Authors: Yiqi Wang, Caili Yu, Jiaqi Zhang, Yiqun Duan, et al. (8 authors). Year: 2026 (v2 Oct 2026).
- Venue: preprint.
- Threat model: poisoned, stale or misattributed records that distort later reasoning, tool use and **future memory writes**. The task is "post-failure memory recovery", starting from memories already diagnosed as faulty.
- Defense mechanism: a **typed memory-to-action graph built from runtime provenance**. It traces downstream claims, actions and derived memories, keeps those with independent trusted support, deactivates unsupported state, and replays only the affected computation.
- Evaluation: a 150-case benchmark (3 tool domains, 4 failure types). Immediate recovery is 85.3% vs 77.3% for the best baseline, every benign memory is preserved, and it uses 41.8% fewer LLM calls. However, recurrence is 26.6% vs 12.1%. On a stress test adapted from LongMemEval-V2, recovery is 68.0%.
- Limitations: assumes the faulty memories are already diagnosed, so detection is out of scope. The provenance graph is assumed trustworthy, with no laundering adversary. Recurrence is high.
- Relevance: **this is essentially the proposed idea (provenance-aware selective recovery with dependency cascade), already published as a preprint in Aug 2026.** Any contribution must differentiate from it: an adversarial threat model, poisoning specifically rather than generic faults, combined detection plus attribution plus recovery, non-malleable provenance, recurrence guarantees, or an evaluation on MemSecBench or MemoryDojo.

**4.15 ChronoMem: Version Control and Semantic Rollback for Large Language Model Agent Memory** — VERIFIED (fetched https://arxiv.org/abs/2607.27773)
- Authors: Yongye Su, Wujiang Xu, Chaoji Zuo, Elisa Bertino. Year: 2026.
- Venue: preprint.
- Mechanism: whole-memory snapshots at each write, integrated into Google ADK. Natural-language undo requests are mapped to versions. Rollback is **global**, not selective.
- Relevance: the "checkpoint and roll back" baseline. It discards all legitimate writes made after the checkpoint, which is the cost that selective recovery avoids.

**4.16 Revoked but Still Authoritative: An Empirical Study of Revocation Enforcement in Agent-Memory Systems** — VERIFIED (fetched https://arxiv.org/abs/2609.08258)
- Authors: Yi Ting Shen, Kentaroh Toyoda, Alex Leung. Year: 2026.
- Venue: peer-reviewed (workshop): NeurIPS 2026 PALM Workshop, camera-ready per the arXiv comment.
- Findings: none of the five memory systems enforces soft revocation everywhere. Revoked facts lead to unsafe actions in about 42–44% of trials, and returning validity metadata reduces this to 1.2%.
- Relevance: **recovery must be enforced at read time.** Marking memories as invalid does not suffice unless retrieval honours the mark, which is an important engineering requirement.

**4.17 When Evidence Changes: Evaluating Memory Repair and Re-reading in Language-Model Agents** — VERIFIED (fetched https://arxiv.org/abs/2610.03902)
- Author: Wenhui Chu (the page lists one author). Year: 2026.
- Venue: preprint.
- Setting: when the source evidence of derived facts is revoked, it compares graph-local repair, rebuilding and source-filtered re-reading on ICU-record tasks.
- Findings: local repair uses far fewer revision tokens than rebuilding, but source-filtered re-reading is often cheaper overall. None of the primary confirmatory tests reached significance.
- Relevance: a non-adversarial version of "source revoked, so repair the dependants". It provides a cost baseline that recovery must beat.

**4.18 A Survey on Long-Term Memory Security in LLM Agents: Attacks, Defenses, and Governance Across the Memory Lifecycle** — VERIFIED (fetched https://arxiv.org/abs/2604.16548)
- Authors: Zehao Lin, Xixuan Hao, Renyu Fu, Shaobo Cui, et al. (8 authors). Year: 2026.
- Venue: preprint. The arXiv comment says it is an "expanded version of the EMNLP 2026 paper"; I did not check the proceedings.
- Content: a lifecycle framework and "Verifiable Memory Governance" primitives, arguing that provenance, versioning and retention policy support "prevention, containment, and recovery".
- Relevance: frames provenance-based recovery as a desired primitive.

### 4C. Classic systems provenance and intrusion recovery

**4.19 Backtracking Intrusions (BackTracker)** — VERIFIED (fetched PDF https://www.cs.rochester.edu/meetings/sosp2003/papers/p190-king.pdf; first page reads "SOSP'03, October 19-22, 2003, Bolton Landing")
- Authors: Samuel T. King, Peter M. Chen. Year: 2003.
- Venue: peer-reviewed: SOSP 2003.
- Mechanism: starting from a detection point, it builds an OS-level dependency graph of files and processes backward to the entry point. Overhead is 9% runtime and 1.2 GB of logs per day.
- Relevance: the direct template for **backward attribution** from a detected bad memory to the input that caused it. Forward tracking to dependants is the complement.

**4.20 The Taser Intrusion Recovery System** — VERIFIED (fetched PDF https://www.eecg.utoronto.ca/~ashvin/publications/sosp-2005.pdf; first page reads "SOSP'05, October 23–26, 2005, Brighton")
- Authors: Ashvin Goel, Kenneth Po, Kamran Farhadi, Zheng Li, Eyal de Lara. Year: 2005.
- Venue: peer-reviewed: SOSP 2005.
- Mechanism: reverts tainted (attack-dependent) file-system operations and preserves legitimate ones. Analysis policies estimate the taint set, and resolution policies handle legitimate operations that depend on tainted ones.
- Relevance: **"selective recovery" in the classic sense.** Its two stated difficulties, an imprecise taint set and conflicts with dependent legitimate work, map one-to-one onto agent memory.

**4.21 Intrusion Recovery Using Selective Re-execution (RETRO)** — VERIFIED (fetched https://www.usenix.org/conference/osdi10/intrusion-recovery-using-selective-re-execution)
- Authors: Taesoo Kim, Xi Wang, Nickolai Zeldovich, M. Frans Kaashoek. Year: 2010.
- Venue: peer-reviewed: OSDI 2010.
- Mechanism: an action history graph, rollback of the attacker's actions, and selective re-execution of legitimate actions that were affected, using predicates and compensating actions. Overhead is 35–127% runtime and 4–150 GB of logs per day. These details come from the paper PDF as summarised in search results; the USENIX page confirms only the title, authors and venue.
- Relevance: the 4.14 rollback-and-replay design is a re-instantiation of RETRO for LLM memory. Predicates ("was this re-executed write semantically affected?") are the analogue of "does the derived memory still hold without the poisoned parent?".

**4.22 PROV-DM: The PROV Data Model** — VERIFIED (fetched https://www.w3.org/TR/prov-dm/)
- Editors: Luc Moreau, Paolo Missier. Year: 2013.
- Venue: W3C Recommendation, 30 April 2013 (a standard, not peer-reviewed).
- Content: Entity, Activity and Agent, with the relations wasGeneratedBy, used, wasDerivedFrom and wasAttributedTo.
- Relevance: a ready-made vocabulary for a memory provenance graph. Memory items are entities, LLM write and consolidation steps are activities, and the user, tools and web are agents. None of the 2026 agent-memory papers above uses it, as far as their abstracts show.

---

## What is solved / what is open

### (a) Do detectors reach high precision AND recall on non-instruction content such as plausible false facts?

**No, not robustly.**
- **Instruction detectors are out of scope for false facts by construction.** Known-answer detection (3.1), DataSentinel (3.2), Attention Tracker (3.3) and guard classifiers (3.4) all define contamination as the data overriding or hijacking an instruction. Input-separation defenses (4.8, 4.9) deliberately *use* the content of the data channel. Even on instructions, adaptive attacks break 8 of 8 defenses (3.5), and guard models drop to about 60% on benign trigger-word text (3.4).
- **Detectors built for false facts work against static attacks but collapse under adaptive ones.**
  - TRIS (3.11): adaptive rephrasing raises attack success.
  - TriShieldRAG (3.12): formatting-only changes evade its ingest guard on 500 of 500 documents, and consensus is inverted (0.96 agreement at about 99% attack success).
  - MEMSAD (3.17): reports TPR 1.0 and FPR 0.0, but synonym substitution evades it fully.
  - RAG-poisoning benchmark (3.9): defenses fail to provide robust protection.
- **Memory-specific results are similar.**
  - A-MemGuard (3.15) is defeated by reinforcement and flooding (3.16).
  - SENTINEL (3.16) reports 0 false positives, but on only 326 benign traces.
  - MemSentry (3.18) reaches about 0.91 F1 on synthetic, non-adaptive data.
  - Trajectory-based provenance detection has precision of at most 3.85% at realistic prevalence (3.21).
- **Conclusion:** no work demonstrates high precision and recall against *adaptive* false-fact memory poisoning. This supports the proposal's premise that detection will be imperfect, so the system must recover after the fact, starting from an alarm that may be late or partial.

### (b) Does any work track provenance of memory writes and use it for recovery, rather than only for prevention at action time?

**Yes, as of 2026. This substantially narrows the novelty of the proposal.**
- **Provenance used for prevention or gating only:**
  - CaMeL (4.1), FIDES (4.2), f-secure (4.3) and Progent (4.5): within a single task, at action time.
  - MemLineage (4.10): records a write-time derivation graph and uses it only for gating.
  - PPMF (4.11) and TMA-NM (4.12): provenance and authority at write time, used for gating.
  - Ask, Forget, Repair (4.13): runtime-enforced labels and their measured utility cost.
- **Provenance used for recovery:**
  - **Dependency-Guided Rollback Repair (4.14, Aug 2026)** builds a memory-to-action dependency graph from runtime provenance and selectively deactivates and replays dependants of faulty memories. That is the core of "provenance-aware selective recovery". Its gaps:
    - detection is assumed (faulty memories are given);
    - there is no adversarial threat model, and no laundering of the provenance graph;
    - recurrence is high (26.6%);
    - it is evaluated on its own 150-case benchmark.
  - **MemSurgeon (3.20, Dec 2026)** traces copies, fragments and *derived* entries from a single alarm and repairs them with bounded benign loss and statistical residual-risk validation. It appears to infer relatedness rather than rely on recorded lineage.
  - **MemAudit (3.19)** does post-hoc causal attribution and removal without lineage.
  - **MemSecBench (3.24)** already benchmarks selective repair (56.1% success).
  - **ChronoMem (4.15)** offers only global rollback. **When Evidence Changes (4.17)** studies non-adversarial graph-local repair.
- **Classic systems precedent:** BackTracker (4.19), Taser (4.20) and RETRO (4.21) solved the operating-system and file-system version of the problem, with backward attribution, forward taint and selective revert or re-execute. The proposal is therefore a transfer of known ideas to LLM memory, and much of that transfer was made in 2026.

### What remains plausibly open (where a contribution could still be made)

1. **Combining recorded provenance with adversarial robustness.** TMA-NM (4.12) argues that lineage-based defenses are unsound under laundering, but 4.14 assumes trustworthy provenance. A recovery system whose dependency graph is non-malleable, with origins assigned by the runtime and covering LLM-mediated consolidation as in 4.10 and 4.11, and which is evaluated against laundering and flooding attackers, appears unstudied.
2. **A recorded-lineage versus inferred-relatedness head-to-head.** Compare 4.14 and 4.10-style lineage against MemSurgeon (3.20) and MemAudit (3.19) on shared benchmarks (MemSecBench 3.24, MemoryDojo 3.23, MemForm 3.22). The comparison should report recovery, benign loss and recurrence. No paper found does this.
3. **Under-approximation from imperfect provenance.** Dependency edges inferred by an LLM or by attribution (ContextCite 3.13, TracLLM 3.14, a MELON-style counterfactual 4.6) will miss some edges or add false ones. Bounds on residual attack success or benign loss, analogous to Taser's taint-analysis policies (4.20), are open. MemSurgeon's statistical validation (3.20) is the nearest work.
4. **The full pipeline from late or partial alarm to recovery.** This means an imperfect detector (a) leading into backward attribution (BackTracker-style) and then forward selective repair. 4.14 starts after diagnosis, and 3.20 starts from one alarm without recorded lineage.
5. **Read-time enforcement of recovery.** 4.16 shows that invalidation marks are often ignored at retrieval. Making recovery enforced and verifiable at read time is an engineering gap.
6. **Reducing recurrence.** 4.14 reports 26.6% recurrence. RETRO-style predicates (4.21) for deciding whether a re-derived memory is still affected are not used in the LLM work found.

### Seen but not fetched (not counted as entries)
- MemPoison (arXiv 2605.29960 and 2607.14651; two different titles appeared in search results). These are attack papers.
- "Always-On Agents" survey (arXiv 2606.30306).
- "From Agent Traces to Trust" provenance survey (arXiv 2606.04990).
- MutMem (arXiv 2608.02843).

These are SEARCH-ONLY. Verify them before citing.
