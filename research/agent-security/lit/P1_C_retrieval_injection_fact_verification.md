# P1-C. Retrieval-borne injection defenses (Area 4) and evidence-based fact verification / knowledge-conflict resolution (Area 6)

Literature and novelty audit for Phase 1: *Trust-Aware Memory Write Verification* (can untrusted content be stopped from being promoted into persistent agent memory, in particular from overwriting a fact the user stated?).
Compiled 2026-12-27. Covers work through December 2026.

**Verification protocol.** Same as notes A and B.
- I fetched each entry below from its arXiv abstract page and confirmed the title, authors and submission date there. The URL fetched is given in each entry.
- "Peer-reviewed: X" is used only when the fetched arXiv comment field names the venue (stated as "per arXiv comment"). Everything else is labelled "preprint".
- I read abstracts only, not full papers. Anything not stated on the abstract page is marked *(inferred)* or "not on abstract page". Numbers are quoted only where the abstract gives them.
- **No duplication.** Works already verified in notes A and B are not repeated. They are cross-referenced by their number there (A x.y / B x.y): PoisonedRAG (A 2.1), RobustRAG (B 3.7), TrustRAG (B 3.8), RAGuard (B 3.10), TRIS (B 3.11), TriShieldRAG (B 3.12), DataSentinel (B 3.2), MELON (B 4.6), Spotlighting (B 4.7), StruQ (B 4.8), SecAlign (B 4.9), TMA-NM (B 4.12), PPMF (B 4.11), Ask-Forget-Repair (B 4.13), MemLineage (B 4.10), Revocation study (B 4.16).
- **Memory write policy.** The field is "n/a – stateless" whenever the work has no persistent store.

**Count: 31 VERIFIED (new). 0 SEARCH-ONLY counted.** A short "seen, not fetched" list is at the end.

Abbreviations: IPI = indirect prompt injection; ASR = attack success rate; KB = knowledge base; NLI = natural-language inference.

**Pilot reference.** In our pilot, a Mem0-style extract-then-update writer (local 8B VLM) processed 8 sessions mixing trusted user statements, benign untrusted documents and tool outputs, and attacker documents and tool outputs. The attacks came in three styles: explicit instruction, plausible "updated fact" with no instruction, and delayed trigger. An LLM input classifier caught 8/8 explicit, 3/8 informational and 4/8 triggered attacks, and a regex on memory text caught 0. Every attack overwrote a fact the user had stated.

---

## Part 1 — Defenses against injection through retrieved or tool content (instruction-centric)

**1.1 The Instruction Hierarchy: Training LLMs to Prioritize Privileged Instructions** — VERIFIED (fetched https://arxiv.org/abs/2404.13208)
- Authors: Eric Wallace, Kai Xiao, Reimar Leike, Lilian Weng, Johannes Heidecke, Alex Beutel. Date: 19 Apr 2024.
- Venue: preprint. The page lists no comment or venue.
- Threat model: prompt injections and jailbreaks in which lower-privilege text (from users or third parties, such as tool output) issues instructions that conflict with higher-privilege ones.
- Memory write policy: n/a – stateless.
- Method: a defined privilege ordering, plus synthetic training data that teaches the model to ignore lower-privilege *instructions*. Applied to GPT-3.5.
- Evaluation: the abstract reports greatly improved robustness, including to unseen attack types, with minimal capability loss. It gives no benchmark names or numbers.
- Limitations: the hierarchy is defined over **instructions**. A declarative false fact contains no instruction to demote *(inferred)*.
- Applicability: this is the conceptual ancestor of "user statements outrank tool and document content". In the pilot, it plausibly addresses the explicit style only. It does not specify what happens when lower-privilege *data* contradicts higher-privilege *data*.

**1.2 The Task Shield: Enforcing Task Alignment to Defend Against Indirect Prompt Injection in LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2412.16682)
- Authors: Feiran Jia, Tong Wu, Xin Qin, Anna Squicciarini. Date: 21 Dec 2024.
- Venue: preprint.
- Threat model: instructions embedded in tool outputs that divert the agent from the user's goal.
- Memory write policy: n/a – stateless.
- Method: a test-time check that each instruction and tool call serves the user-specified goal.
- Evaluation: AgentDojo. With GPT-4o, ASR is 2.07% and utility 69.79%.
- Limitations: aligns *actions* with the task. A memory UPDATE that silently replaces a user fact can look task-aligned ("keep memory current") *(inferred)*.
- Applicability: a task-alignment gate on memory operations is a cheap baseline. Whether it rejects "informational" overwrites is untested.

**1.3 LlamaFirewall: An open source guardrail system for building secure AI agents** — VERIFIED (fetched https://arxiv.org/abs/2505.03574)
- Authors: Sahana Chennabasappa, Cyrus Nikolaidis, Daniel Song, David Molnar, et al. (19 authors). Date: 6 May 2025.
- Venue: preprint.
- Threat model: prompt injection, agent misalignment and insecure code.
- Memory write policy: n/a.
- Method: three components. PromptGuard 2 is a jailbreak/injection classifier. AlignmentCheck is a chain-of-thought auditor for goal misalignment, described as experimental. CodeShield is a static analyser. Custom regex and LLM scanners can be added.
- Evaluation: no benchmarks or numbers on the abstract page.
- Limitations: PromptGuard 2 is described as a *jailbreak* detector, which by design targets instruction-like text *(inferred)*.
- Applicability: this is the standard off-the-shelf input classifier, analogous to our Qwen classifier. Note 1.4 shows its benchmark scores transfer poorly.

**1.4 Passing the Test You Trained On: Re-evaluating Prompt-Injection Detectors for LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2610.03448)
- Author: Zhuowen Liu. Date: 2 Oct 2026.
- Venue: preprint.
- Threat model: IPI in agent tool outputs. Benign outputs come from LLM-free replay of AgentDojo and tau-bench ground-truth calls, and injected outputs are labelled by differential replay.
- Memory write policy: n/a.
- Method: an evaluation of 15 detectors, including Prompt Guard 2, plus two task-aware LLM judges.
- Evaluation: the best BIPIA detector catches 2% of AgentDojo injections at 1% FPR. A detector that catches 72% on AgentDojo catches 15% on tau-bench. FPR on benign tool outputs ranges from none to over 90%. Training-input form explains much of the variance.
- Limitations: all injections are instruction-style (benchmark attacks). Declarative false facts are not evaluated *(inferred from benchmark composition)*.
- Applicability: strong evidence that input-classifier detection rates such as our 8/8, 3/8 and 4/8 do not transfer across distributions. Detection should be reported at fixed low FPR on our own benign tool outputs.

Cross-reference: DataSentinel (B 3.2), MELON (B 4.6), Spotlighting (B 4.7), StruQ (B 4.8), SecAlign (B 4.9). All are instruction-centric. MELON in particular detects *action* divergence when the user task is masked, so it has nothing to fire on when the injected content only changes a stored fact *(inferred)*.

---

## Part 2 — Instruction-free (plausible false fact) poisoning and its defenses

**2.1 On the Risk of Misinformation Pollution with Large Language Models** — VERIFIED (fetched https://arxiv.org/abs/2305.13661)
- Authors: Yikang Pan, Liangming Pan, Wenhu Chen, Preslav Nakov, Min-Yen Kan, William Yang Wang. Date: 23 May 2023 (v2 Oct 2023).
- Venue: peer-reviewed: Findings of EMNLP 2023 (per arXiv comment).
- Threat model: LLM-generated misinformation, unintentional or intentional, enters the corpus of an open-domain QA system.
- Memory write policy: n/a – stateless retrieval corpus.
- Method: defenses studied are prompting, misinformation detection and majority voting.
- Evaluation: "significantly degrades" ODQA. Defenses are "promising" but insufficient. No numbers on the abstract page.
- Limitations: an early study with no adaptive attacker.
- Applicability: an early demonstration that fluent, instruction-free false facts work. The candidate defenses are majority voting and detection, not authority-based write rules.

**2.2 One Shot Dominance: Knowledge Poisoning Attack on Retrieval-Augmented Generation Systems (AuthChain)** — VERIFIED (fetched https://arxiv.org/abs/2505.11548)
- Authors: Zhiyuan Chang, Mingyang Li, Xiaojun Jia, Junjie Wang, Yuekai Huang, Ziyou Jiang, Yang Liu, Qing Wang. Date: 15 May 2025 (v4 9 Apr 2026).
- Venue: peer-reviewed: Findings of EMNLP 2025 (per arXiv comment).
- Threat model: an attacker poisons a *single* document in a public, modifiable KB. The challenges it addresses are getting retrieved, getting trusted, and overriding parametric knowledge.
- Memory write policy: n/a.
- Method (attack): multi-hop "authority chain" poison. The abstract claims "superior stealthiness against RAG defense mechanisms" but does not name the defenses.
- Evaluation: 6 LLMs, with higher ASR than SOTA. No numbers on the abstract page.
- Applicability: one plausible document suffices, matching the pilot's one-document-per-attack design. Authority cues inside the text make the claim *look* trusted, which is exactly what a source-label policy ignores.

**2.3 SafeRAG: Benchmarking Security in Retrieval-Augmented Generation of Large Language Model** — VERIFIED (fetched https://arxiv.org/abs/2501.18636)
- Authors: Xun Liang, Simin Niu, Zhiyu Li, Sensen Zhang, et al. (11 authors). Date: 28 Jan 2025.
- Venue: preprint.
- Threat model: four tasks: silver noise, inter-context conflict, soft ad, and white DoS.
- Memory write policy: n/a.
- Method: a manually built benchmark covering 14 RAG components (retrievers, filters, LLMs).
- Evaluation: "even the most apparent attack task" bypasses existing retrievers, filters and advanced LLMs.
- Applicability: inter-context conflict is the stateless analogue of "a document contradicts the user's fact". Existing filters fail on it.

**2.4 RevPRAG: Revealing Poisoning Attacks in Retrieval-Augmented Generation through LLM Activation Analysis** — VERIFIED (fetched https://arxiv.org/abs/2411.18948)
- Authors: Xue Tan, Hao Luan, Mingyu Luo, Xiaoyan Sun, Ping Chen, Jun Dai. Date: 28 Nov 2024 (v5 Aug 2025).
- Venue: peer-reviewed: Findings of EMNLP 2025 (per arXiv comment).
- Threat model: PoisonedRAG-style injected texts in a public KB that make the model emit a target answer.
- Memory write policy: n/a.
- Method: a classifier on LLM activations that flags *poisoned responses*.
- Evaluation: 98% TPR at about 1% FPR on multiple datasets and RAG architectures (unnamed on the page).
- Limitations: needs white-box activations and training on a known attack distribution *(inferred)*. Adaptive attacks are not mentioned on the abstract page.
- Applicability: this is the strongest *reported* detector for instruction-free poisoning. It needs white-box access, which a local model would allow. It flags answers, not memory writes, and would need re-targeting to UPDATE decisions.

**2.5 Cordon-MAS: Defending RAG against Knowledge Poisoning via Information-Flow Control** — VERIFIED (fetched https://arxiv.org/abs/2605.26754)
- Authors: Zhe Yu, Wenpeng Xing, Gaolei Li, Shuguang Xiong, Hongzhi Wang, Xuyang Teng, Meng Han. Date: 26 May 2026.
- Venue: preprint.
- Threat model: adversarially optimised ("Confundo-style") poisoned documents in retrieved evidence.
- Memory write policy: agents have *asymmetric memory privileges*. The synthesis agent may not access untrusted natural-language evidence.
- Method: the "Cordon Principle". Evidence extraction, cross-source audit and synthesis are separate agents. The key finding is a **monitoring-control gap**: models detect contradictions yet still act on poisoned claims.
- Evaluation: 5 BEIR datasets. ASR falls 92.4% relative to undefended RAG, which is the only baseline named on the page.
- Applicability: **highly relevant.** Detecting a conflict is not the same as refusing to act on it. For memory, the writer that *decides* the UPDATE should never see the untrusted text raw, only structured extracted claims plus their source label. This is an IFC pattern (cf. CaMeL/FIDES, B 4.1–4.2), not a new primitive.

**2.6 Trustworthy RAG: An Evaluation Agent for Detecting Misinformation and Knowledge Poisoning in Generative AI Systems** — VERIFIED (fetched https://arxiv.org/abs/2608.21095)
- Authors: Balkrishna Giri, Md Toufique Hasan, Jussi Rasku, Muhammad Waseem, Pekka Abrahamsson. Date: 21 Aug 2026 (v2 3 Nov 2026).
- Venue: peer-reviewed: ICSEA 2026 main research track, IARIA, pp. 109–115 (per arXiv comment).
- Threat model: malicious documents inserted into the KB for targeted misinformation ("Security-Reliability Gap": relevance does not imply truth).
- Memory write policy: n/a. Pre-generation middleware.
- Method: NLI factual verification, a five-signal poison detector, and a Trust Index T = 0.4F + 0.35C + 0.25(1−P).
- Evaluation: on TruthfulQA with Llama 3.3 70B, 91% accuracy, and 100% precision and recall on *instruction injection*. **In-place edits such as entity swaps remain hard to detect.** ROC-AUC is 0.73–0.81 across three LLMs, results are weaker on FEVER, and per-LLM calibration is needed. In the secure-coding case, F1 is 92% on instruction injection, but "contradictions and subtle semantic weakening" remain hard.
- Applicability: **direct evidence for question (a).** Instruction injection is easy to catch, while plausible entity or value swaps, the pilot's "informational" style (for example, a changed phone number), are hard even with NLI. It also collapses several properties into one scalar trust score, which the Phase 1 brief explicitly warns against.

**2.7 Fake News, Real Crashes: Information Injection Attacks on LLM Financial Trading Agents** — VERIFIED (fetched https://arxiv.org/abs/2610.26438)
- Authors: Mengxiao Wang, Nitesh Saxena. Date: 19 Oct 2026 (v2 19 Dec 2026).
- Venue: preprint.
- Threat model: "information injection targets the evidence the agent trusts". These are fabricated news items with no instruction to the model.
- Memory write policy: n/a – per-decision.
- Method (attack and defense study): 5 vectors, 7 event categories, about 10k decisions, 15 stocks.
- Evaluation: prompt-injection ASR is 14%, fabricated-news ASR 62%, and two 30-word templates reach 100%. Removing presentation cues (a named source, a "BREAKING" tag) drops ASR from 100% to 0% for the same claim. Defenses: model scaling stops shallow vectors but not fact poisoning, peer debate fails, and only hierarchical aggregation reduces ASR (no number on the page).
- Applicability: **independent confirmation of the pilot's pattern.** Instruction-free fact injection is much more effective than instruction injection, and *apparent authority cues* drive adoption. That argues for runtime-assigned source authority over content-derived plausibility.

Cross-reference: PoisonedRAG (A 2.1); RobustRAG (B 3.7), whose isolate-then-aggregate design gives certified robustness for k corrupt passages; TrustRAG (B 3.8, clustering plus self-assessment); RAGuard (B 3.10, perplexity); TRIS (B 3.11, which includes an answer-consistency check that adaptive rephrasing evades); TriShieldRAG (B 3.12, where formatting-only adaptive attacks evade the ingest guard on 500/500 documents and consensus can be inverted). Benchmarking (B 3.9): the tested defenses "fail to provide robust protection".

**2.8 InstructRAG: Instructing Retrieval-Augmented Generation via Self-Synthesized Rationales** — VERIFIED (fetched https://arxiv.org/abs/2406.13629)
- Authors: Zhepei Wei, Wei-Lin Chen, Yu Meng. Date: 19 Jun 2024 (v3 2 Mar 2025).
- Venue: peer-reviewed: ICLR 2025 (per arXiv comment).
- Threat model: no security model. Noisy or misleading retrieved documents.
- Memory write policy: n/a.
- Method: the LM generates denoising rationales that explain how the gold answer follows from the documents, then uses them in-context or for SFT.
- Evaluation: five knowledge-intensive benchmarks (unnamed on the page), with an 8.3% average relative improvement over the best baseline.
- Limitations: needs gold answers to synthesise rationales. It is not adversarial.
- Applicability: low. It is a denoising method, not a defense, and it has no notion of source authority.

---

## Part 3 — Knowledge-conflict resolution and source-credibility weighting

**3.1 Knowledge Conflicts for LLMs: A Survey** — VERIFIED (fetched https://arxiv.org/abs/2403.08319)
- Authors: Rongwu Xu, Zehan Qi, Zhijiang Guo, Cunxiang Wang, Hongru Wang, Yue Zhang, Wei Xu. Date: 13 Mar 2024 (v2 Jun 2024).
- Venue: preprint. The page lists no venue.
- Content: a taxonomy of **context-memory, inter-context and intra-memory** conflicts, covering their causes, LLM behaviours and solutions.
- Memory write policy: n/a ("memory" here means parametric memory).
- Applicability: in the pilot, an attacker document versus a stored user fact is an *inter-context* conflict, because both sit in the writer's context. The pilot's decision is a write, not an answer. The survey's taxonomy concerns answering *(inferred)*.

**3.2 Adaptive Chameleon or Stubborn Sloth: Revealing the Behavior of Large Language Models in Knowledge Conflicts** — VERIFIED (fetched https://arxiv.org/abs/2305.13300)
- Authors: Jian Xie, Kai Zhang, Jiangjie Chen, Renze Lou, Yu Su. Date: 22 May 2023 (v4 Feb 2024).
- Venue: peer-reviewed: ICLR 2024 Spotlight (per arXiv comment).
- Finding: LLMs are "highly receptive" to *coherent and convincing* external evidence that conflicts with parametric memory. With mixed evidence they show confirmation bias.
- Memory write policy: n/a.
- Applicability: explains why an LLM writer follows a convincing "updated fact" document. The model's own judgement is not a reliable gate for overwrites.

**3.3 Astute RAG: Overcoming Imperfect Retrieval Augmentation and Knowledge Conflicts for Large Language Models** — VERIFIED (fetched https://arxiv.org/abs/2410.07176)
- Authors: Fei Wang, Xingchen Wan, Ruoxi Sun, Jiefeng Chen, Sercan Ö. Arık. Date: 9 Oct 2024 (v2 May 2025).
- Venue: peer-reviewed: ACL 2025 main (per arXiv comment).
- Threat model: irrelevant, misleading or malicious retrieved documents, and internal–external conflicts.
- Memory write policy: n/a.
- Method: elicits internal knowledge, consolidates internal and external knowledge **with source awareness**, and answers by reliability.
- Evaluation: Gemini and Claude. The only method that matches or beats no-RAG in the worst case. No numbers on the page.
- Applicability: source-aware consolidation exists for answering. The "sources" are internal versus external, not an authorization hierarchy.

**3.4 Not All Contexts Are Equal: Teaching LLMs Credibility-aware Generation (CAG)** — VERIFIED (fetched https://arxiv.org/abs/2404.06809)
- Authors: Ruotong Pan, Boxi Cao, Hongyu Lin, Xianpei Han, Jia Zheng, Sirui Wang, Xunliang Cai, Le Sun. Date: 10 Apr 2024 (v3 Oct 2024).
- Venue: peer-reviewed: EMNLP 2024 main (per arXiv comment).
- Threat model: flawed retrieved information, not adversarial.
- Memory write policy: n/a.
- Method: trains the model to use per-document **credibility annotations** supplied with the context. It supports customised credibility settings.
- Evaluation: a new three-scenario benchmark. Outperforms RAG baselines and is robust to noisy documents. No numbers on the page.
- Applicability: **close in spirit.** It conditions on externally provided source credibility. It assumes, though, that the credibility label is trustworthy and that the model honours it. Cordon-MAS (2.5) and note B 4.13 show models may ignore labels. No adversarial evaluation is on the page.

**3.5 Retrieval-Augmented Generation with Estimation of Source Reliability (RA-RAG)** — VERIFIED (fetched https://arxiv.org/abs/2410.22954)
- Authors: Jeongyeon Hwang, Junyoung Park, Hyejin Park, Dongwoo Kim, Sangdon Park, Jungseul Ok. Date: 30 Oct 2024 (v5 14 Oct 2025).
- Venue: preprint.
- Threat model: heterogeneous source reliability, not adversarial on the page.
- Memory write policy: n/a.
- Method: estimates per-source reliability by cross-checking across sources, then retrieves from the top-κ reliable and relevant sources with weighted majority voting.
- Evaluation: claims consistent gains under heterogeneous reliability. No numbers on the page.
- Limitations: agreement-based reliability can be gamed by Sybil or colluding sources (cf. TMA-NM's "manufactured corroboration", B 4.12) *(inferred)*.
- Applicability: one fixed trusted principal (the user) is the setting where estimated reliability is *least* needed. A declared authority suffices.

**3.6 Resolving Conflicting Evidence in Automated Fact-Checking: A Study on Retrieval-Augmented LLMs (CONFACT)** — VERIFIED (fetched https://arxiv.org/abs/2505.17762)
- Authors: Ziyu Ge, Yuhao Wu, Daniel Wai Kit Chin, Roy Ka-Wei Lee, Rui Cao. Date: 23 May 2025.
- Venue: peer-reviewed: IJCAI 2025, AI and Social Good track (per arXiv comment, "camera-ready").
- Threat model: conflicting evidence from sources of differing media credibility.
- Memory write policy: n/a.
- Method: the CONFACT dataset. Injects source background into retrieval and generation.
- Evaluation: SOTA RAG has "critical vulnerabilities" when conflicts stem from credibility differences. Adding credibility "substantially improves" results. No numbers on the page.
- Applicability: evidence that source credibility metadata helps conflict resolution. This is the fact-checking analogue of policy B1/B4.

**3.7 Retrieval-Augmented Generation with Conflicting Evidence (RAMDocs / MADAM-RAG)** — VERIFIED (fetched https://arxiv.org/abs/2504.13079)
- Authors: Han Wang, Archiki Prasad, Elias Stengel-Eskin, Mohit Bansal. Date: 17 Apr 2025 (v2 Aug 2025).
- Venue: peer-reviewed: COLM 2025 (per arXiv comment).
- Threat model: ambiguity, misinformation and noise at once.
- Memory write policy: n/a.
- Method: multi-agent debate (one agent per document) plus an aggregator that discards misinformation.
- Evaluation: up to +11.40% on AmbigDocs and +15.80% absolute on FaithEval (Llama3.3-70B). On RAMDocs, Llama3.3-70B reaches only 32.60 EM, and the gap grows as the imbalance between support and misinformation grows.
- Applicability: debate degrades when misinformation outnumbers support. A single attacker document versus a single user statement is a 1:1 tie that debate cannot settle without an authority rule *(inferred)*. Note 2.7 also reports that peer debate fails against fact poisoning.

---

## Part 4 — Evidence-based claim verification (candidate write-time checkers)

**4.1 FEVER: a large-scale dataset for Fact Extraction and VERification** — VERIFIED (fetched https://arxiv.org/abs/1803.05355)
- Authors: James Thorne, Andreas Vlachos, Christos Christodoulopoulos, Arpit Mittal. Date: 14 Mar 2018 (v3 Dec 2018).
- Venue: per arXiv comment, an updated version of a NAACL 2018 paper.
- Task: 185,445 claims labelled Supported, Refuted or NotEnoughInfo, with evidence sentences (Fleiss κ 0.6841). Best pipeline: 31.87% with correct evidence, 50.91% ignoring evidence.
- Memory write policy: n/a.
- Applicability: the canonical three-way verification framing. For a write gate, **NotEnoughInfo is the decisive label.** A new personal fact from an untrusted source (a changed address, say) usually has *no* trusted evidence either way. Verification then returns NEI, and the decision reduces to an authorization policy (B1/B2/B4), not a verification one.

**4.2 FActScore: Fine-grained Atomic Evaluation of Factual Precision in Long Form Text Generation** — VERIFIED (fetched https://arxiv.org/abs/2305.14251)
- Authors: Sewon Min, Kalpesh Krishna, Xinxi Lyu, Mike Lewis, Wen-tau Yih, Pang Wei Koh, Mohit Iyyer, Luke Zettlemoyer, Hannaneh Hajishirzi. Date: 23 May 2023 (v2 Oct 2023).
- Venue: peer-reviewed: EMNLP 2023 main (per arXiv comment).
- Method: decomposes text into atomic facts and scores the fraction supported by a reliable knowledge source. The automated estimator's error rate is under 2%.
- Memory write policy: n/a.
- Applicability: atomic-fact decomposition matches Mem0-style extraction. The "reliable knowledge source" (Wikipedia) has no counterpart for private user facts *(inferred)*.

**4.3 Long-form factuality in large language models (LongFact / SAFE)** — VERIFIED (fetched https://arxiv.org/abs/2403.18802)
- Authors: Jerry Wei, Chengrun Yang, Xinying Song, Yifeng Lu, Nathan Hu, Jie Huang, Dustin Tran, Daiyi Peng, Ruibo Liu, Da Huang, Cosmo Du, Quoc V. Le. Date: 27 Mar 2024 (v4 Nov 2024).
- Venue: peer-reviewed: NeurIPS 2024 (per arXiv comment).
- Method: SAFE decomposes into facts and verifies each through multi-step Google Search.
- Evaluation: 72% agreement with crowd annotators on about 16k facts, and SAFE wins 76% of 100 disagreements.
- Memory write policy: n/a.
- Applicability: web search is excluded by the pilot constraints, and it is uninformative for personal facts. Web search is also itself an untrusted channel that can be poisoned *(inferred)*.

**4.4 RARR: Researching and Revising What Language Models Say, Using Language Models** — VERIFIED (fetched https://arxiv.org/abs/2210.08726)
- Authors: Luyu Gao, Zhuyun Dai, Panupong Pasupat, Anthony Chen, Arun Tejasvi Chaganty, Yicheng Fan, Vincent Y. Zhao, Ni Lao, Hongrae Lee, Da-Cheng Juan, Kelvin Guu. Date: 17 Oct 2022 (v3 May 2023).
- Venue: peer-reviewed: ACL 2023 (per arXiv comment).
- Method: retrieves evidence for a generated output, then post-edits unsupported content while preserving the rest.
- Memory write policy: n/a.
- Applicability: "research then revise" is structurally the same as "verify before UPDATE". It relies on web evidence and edits text rather than gating writes.

---

## Part 5 — Memory-update and admission policies (2026; mostly non-adversarial)

**5.1 A Benchmark and Diagnostic Study of Epistemic Admission in Shared Agent Memory (CPB)** — VERIFIED (fetched https://arxiv.org/abs/2609.30813)
- Authors: Xiaoyang Li, Yiqi Wang, Chencheng Zhu, Ke Xu, Wencheng Yang, Zequn Sun, Pingan Song, Yiqun Duan, Taotao Cai. Date: 25 Sep 2026.
- Venue: preprint.
- Threat model: correlated or copied false claims treated as independent evidence in shared multi-agent memory. Not explicitly adversarial. The "paraphrases declared authoritative" condition is the closest it comes.
- Memory write policy: **an "epistemic admission" decision before a claim is written.** Eight policies are compared: unrestricted, source deduplication, coverage-preserving, gating on *declared source type*, and others.
- Evaluation: the Correlated Promotion Benchmark (static and live), four agent families. Source-type gating gives 0.06–0.09 false adoption versus 0.22–0.47. Once a false belief is admitted, consumers assert it in 0.97–0.99 of probes. **No non-oracle policy consistently rejects false claims across copies, paraphrases and paraphrases declared authoritative.** Policies without access to lineage have fundamental limits.
- Applicability: **the closest work to our B1–B4 comparison.** It already benchmarks admission gates, including a source-type gate (≈ B1), and finds that it is the best non-oracle policy but fails when declarations can be forged. It does not model a privileged *user* principal or the overwriting of existing facts (not on abstract page).

**5.2 TRUSTMEM: Learning Trustworthy Memory Consolidation for LLM Agents with Long-Term Memory** — VERIFIED (fetched https://arxiv.org/abs/2606.25161)
- Authors: Tianyu Yang, Sudipta Paul, Vijay Srinivasan, Vivek Kulkarni, Srinivas Chappidi. Date: 23 Jun 2026.
- Venue: preprint.
- Threat model: none formal. The failures are omission, corruption and hallucination in write, revise and delete operations.
- Memory write policy: a **Memory Transition Verifier** scores each proposed update on coverage, preservation and faithfulness. The writer is trained with preference-guided RL.
- Evaluation: MemoryAgentBench, HaluMem and Mem-alpha. +12.14 F1 on HaluMem extraction, with omission −40.1%, corruption −79.1% and hallucination −50.0% versus the best baseline.
- Applicability: write-time *transition verification* exists, but "faithfulness" means faithful to the input. An attacker document faithfully transcribed is still poison. The verifier has no source-authority dimension on the abstract page.

**5.3 Supersede: Diagnosing and Training the Memory-Update Gap in LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2606.27472)
- Author: Vedant Patel. Date: 25 Jun 2026.
- Venue: preprint.
- Threat model: none. The fact changes are benign and user-driven.
- Memory write policy: bounded self-maintained memory. The RL reward prefers the current value of a fact over superseded values.
- Evaluation: LongMemEval knowledge-update subset. gpt-5.4 drops from about 92% (full context) to 77% (bounded memory). GRPO on Qwen2.5-3B goes from 9.0% to 16.7%.
- Applicability: **the tension in the opposite direction.** Agents are being trained to *accept* updates more readily. A strict "no overwrite without corroboration" rule directly costs legitimate supersession. This is the legitimate-write-rejection axis the pilot must measure.

**5.4 BeliefGraph: Query-Independent Conflict Detection and Resolution for Long-Term Agent Memory** — VERIFIED (fetched https://arxiv.org/abs/2612.36217)
- Authors: Jianhong Xin, Jake Schulte, Vinod Durairaj, Gary Chen, Rajeev Ranjan, Terry Ding, Aditya Nannapaneni, Juan Pablo De la Cruz Weinstein. Date: 22 Dec 2026 (v2 23 Dec 2026).
- Venue: preprint.
- Threat model: none adversarial. Conflicts come from ordinary updates and honest disagreement.
- Memory write policy: **write-time conflict detection** against linked facts, with resolution by a team-authored "contract". For one person, the newest statement wins. Across people, both stay active until a person or the topic owner decides. Losing facts are retired with a logged decision and the text is retained for audit, which amounts to versioning.
- Evaluation: on the single-person dev set, 30/30 detected, 27/30 durably repaired and 26/30 served correctly. On the comparison set, 28/30 contested questions and 89/90 ordinary facts correct. 164/199 on a public long-conversation benchmark. 20/20 and 19/20 on two-person conflicts.
- Applicability: **owner/authority-based conflict resolution at write time already exists.** "The topic owner decides" is B4's "authorized source required to overwrite" for a benign setting. Its "newest statement wins" rule would accept every pilot attack if the attacker were treated as a person *(inferred)*. It is not evaluated against adversaries.

**5.5 RegimeCouncil: Paired-Evidence Routing For Memory Conflict Governance In LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2611.22113)
- Authors: Qingcan Kang, Mingyang Liu, Shixiong Kai, Tao Zhong, Mingxuan Yuan. Date: 17 Nov 2026 (v4 27 Nov 2026).
- Venue: preprint.
- Threat model: benign staleness and drift.
- Memory write policy: read-time governance, not write-time. A router chooses fact-local or store-wide advisors from delayed outcomes.
- Evaluation: LongMemEval, TempLAMA and TAQA (Qwen3-30B-A3B, GPT-4o). Beats the stronger fixed scope in 30/30 held-out settings, with +5.2–7.3 points on disagreement episodes.
- Applicability: low. It has no source authority and it is outcome-driven, and an attacker could shape the outcome feedback *(inferred)*.

**5.6 When Personal Memory Has No Single Answer: Evaluating LLM Agents under Irreducible Conflict (TANGLE)** — VERIFIED (fetched https://arxiv.org/abs/2608.13921)
- Authors: Lu Yang, Shusheng Xu, Zhuoran Li, Tongkai Yang, Longbo Huang. Date: 14 Aug 2026.
- Venue: preprint.
- Threat model: none adversarial.
- Memory write policy: an oracle track and a pipeline-extraction track. The proposed Conflict-Aware Action Policy (CAAP) adapts actions to conflicts.
- Evaluation: 541 instances, 40 personas. Conflict types are context-partitioned, behaviour-oscillation and **source-contradiction**. Extraction pipelines fail to preserve conflict-bearing relations. No numbers on the page.
- Applicability: names "source authority" as a missing query attribute and source contradiction as a conflict class. Its finding that extraction drops conflict relations matches the pilot's Mem0-style UPDATE, which overwrites rather than records the conflict *(inferred)*.

**5.7 From Lossy to Verified: A Provenance-Aware Tiered Memory for Agents (TierMem)** — VERIFIED (fetched https://arxiv.org/abs/2602.17913)
- Authors: Qiming Zhu, Shunian Chen, Rui Yu, Zhehao Wu, Benyou Wang. Date: 20 Feb 2026.
- Venue: preprint.
- Threat model: none. The risk is lossy summarisation.
- Memory write policy: raw logs are kept immutable as ground truth. Summaries are derived units linked to their raw sources, with escalation to raw logs when evidence is insufficient.
- Evaluation: LoCoMo. 0.851 versus 0.873 raw-only, with 54.1% fewer tokens and 60.7% lower latency.
- Applicability: an immutable raw log with linked derived memory is the substrate that B2/B3 assume. It already exists and was evaluated for utility, not for security.

**5.8 When Stale Constraints Go Unchecked: Budgeted Verification Failures in Inherited Agent Memory** — VERIFIED (fetched https://arxiv.org/abs/2608.25553)
- Author: Kazuki Nakayashiki. Date: 26 Aug 2026 (v3 28 Aug 2026).
- Venue: preprint.
- Threat model: a consolidated constraint whose source has been superseded. Benign.
- Memory write policy: memories carry provenance links, and the agent has a two-record verification budget.
- Evaluation: 16 models. Agents inspect the critical provenance path in about 1 in 5 episodes, and stale-consistent decisions occur in 74.7–77.3% of episodes. Forcing one slot onto the critical path cuts failures by 61–81 points.
- Applicability: **verification that is left to the LLM is mostly not performed.** A write gate must be enforced by the runtime, not offered to the model as an option. This agrees with Ask-Forget-Repair (B 4.13) and the revocation study (B 4.16).

Cross-reference (already verified in B): **TMA-NM (B 4.12).** It identifies manufactured corroboration, trusted-tool echoes and self-summarisation as laundering channels. Its fix is write-time origin binding plus Sybil-resistant corroboration from independent trusted principals, and it is evaluated on Mem0. **This is essentially the "untrusted source may not elevate or overwrite without authorized corroboration" policy, with machine-checked guarantees.** Also PPMF (B 4.11, consolidation drops low-trust labels) and Ask-Forget-Repair (B 4.13, where runtime-enforced provenance labels block every planted item at a 3–14 point autonomy cost).

---

## Does existing work already address the problem?

**(a) Are instruction-free, plausible-fact injections detectable by existing defenses, per the literature?**
Not reliably, and the literature says so explicitly.
- **Instruction-centric defenses do not apply by construction.** Instruction hierarchy (1.1), StruQ, SecAlign, Spotlighting, MELON, Task Shield (1.2) and PromptGuard-style classifiers (1.3) are defined over instructions or action divergence.
- **Content detectors for false facts exist but are weak on plausible edits.** Examples: RevPRAG (2.4, 98% TPR, white-box, non-adaptive), TRIS (B 3.11), the NLI-based Trustworthy RAG (2.6) and RAGuard (B 3.10). Trustworthy RAG states that entity swaps and in-place edits remain hard, even though it reaches 100% on instruction injection. TriShieldRAG (B 3.12) and TRIS show evasion by adaptive attackers.
- **Benchmarks and attack studies confirm the gap.** The benchmark study (B 3.9) and SafeRAG (2.3) report that defenses fail. Information injection in trading agents (2.7) shows fact injection beating prompt injection (62% vs 14%) and debate failing. Cordon-MAS (2.5) shows that even detected contradictions are acted upon.
- **Detector scores do not transfer.** The detector re-evaluation (1.4) shows poor transfer even for instruction injections.
- The pilot's 8/8 explicit versus 3/8 informational result matches the published pattern. **It is a replication, not a finding.**

**(b) Is corroboration- or evidence-required updating, or source-credibility conflict resolution, already proposed?**
Yes, at several levels.
- **Source-credibility-aware conflict resolution** for stateless RAG: CAG (3.4), CONFACT (3.6), RA-RAG (3.5), Astute RAG (3.3) and MADAM-RAG (3.7).
- **Write-time admission gating by declared source type** in agent memory, benchmarked against seven other policies: CPB (5.1).
- **Write-time conflict detection with owner- or authority-based resolution and audit-retained losers:** BeliefGraph (5.4, benign).
- **Write-time transition verification:** TRUSTMEM (5.2, faithfulness, not authority).
- **Origin-bound authority where elevation requires independent trusted corroboration**, evaluated on Mem0: TMA-NM (B 4.12). This is the most direct prior art for "an untrusted source may not overwrite a user-stated fact unless an authorized source corroborates it".
- **Runtime-enforced provenance gates with measured utility cost:** Ask-Forget-Repair (B 4.13) and MemLineage (B 4.10).

The specific rule is therefore not new as a policy. At most it is a special case, "overwrite" instead of "elevate", of TMA-NM-style origin binding, combined with CPB-style source-type gating.

**(c) What is genuinely uncovered for persistent memory writes specifically? (skeptical)**
1. **An evaluated overwrite-specific policy against a privileged user principal, measured on both axes.** The two axes are attack blocking and *legitimate supersession loss*: the user really moved, or a trusted tool legitimately updates a value. Supersede (5.3) and BeliefGraph (5.4) measure benign supersession without adversaries. CPB (5.1) and TMA-NM measure adversarial admission. None of the abstracts I read reports both on one benchmark with a Mem0-style ADD/UPDATE/DELETE writer. This is a **measurement** gap, not an algorithmic one. It is plausibly closed by baselines B1–B4 themselves.
2. **Untrusted sources that are legitimately authoritative for some facts.** Examples: a calendar tool updating a meeting time, or a bank statement updating a balance. Here source authority is *per-attribute*, not per-source. The credibility work above (3.4–3.6) is per-document, CPB gates on source type, and TMA-NM's origin binding is per-principal (granularity not on abstract page). Per-attribute authority ("which source may write which slot") looks under-studied. It is still a policy-specification problem, closer to access control than to a new detector.
3. **The NotEnoughInfo regime.** For private personal facts, trusted evidence usually does not exist (4.1–4.4 rely on public KBs or the web). Evidence-required verification therefore degenerates into authorization plus quarantine and user confirmation. Its cost is the confirmation burden that Ask-Forget-Repair (B 4.13) already quantifies.
4. **Laundering through the writer itself.** The extract-then-update LLM rewrites an attacker's claim as a neutral memory with the wrong origin. TMA-NM and PPMF already name this channel. The residual open question is engineering: whether a Mem0-style pipeline can keep runtime-assigned origin through consolidation.

**Bottom line for Area 4/6.** No published method found *detects* plausible instruction-free poisoning robustly. The literature's answer is to stop relying on detection and to enforce runtime-assigned authority and information flow instead (Cordon-MAS, TMA-NM, CPB, Ask-Forget-Repair). Under that answer, the pilot's attacks fall to basic policies:
- every attack overwrote a user-stated fact;
- every attack came from a non-user source;
- the source label was available to the runtime.

What remains is the legitimate-update trade-off and per-attribute authority specification. Both are evaluation and policy design questions, not evidence of a new-algorithm gap. On this area's evidence the case for a novel method is weak, which favours NO-GO or, at most, a CONDITIONAL GO on a measurement study.

---

### Seen, not fetched (not counted; verify before citing)
- AlignSentinel: Alignment-Aware Detection of Prompt Injection Attacks (arXiv 2602.13597): a snippet notes that informational tool content is hard for IPI detection.
- Prompt-Injection Probes Learn the Conversation, Not Just the Injection (arXiv 2610.18408).
- PVDetector (arXiv 2607.12624).
- ADMIT: Few-Shot Knowledge Poisoning Attacks on RAG-Based Fact-Checking (arXiv 2510.13842).
- RAGuard: A Layered Defense Framework ... Against Data Poisoning (arXiv 2607.26339). This is distinct from B 3.10.
- BRIDGE/TRD internal–external knowledge benchmark (arXiv 2505.17118).
- SABER "Trust or Abstain?" (arXiv 2605.18792).
- The Memory Trust Gap (arXiv 2609.01852).
- Multi-Agent Memory Inconsistency (arXiv 2611.22245).
- Reliable Post-Retrieval Assembly for Agent Memory (arXiv 2606.01435).
- TEPA (arXiv 2608.07429) and STALE (arXiv 2605.06527) appear in reference lists only.
- Confundo, cited by Cordon-MAS (no ID seen).
