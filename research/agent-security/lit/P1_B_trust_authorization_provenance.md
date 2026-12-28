# P1-B. Trust-Aware Persistent Memory (Area 2), Memory Write Authorization and Verification (Area 3), Source Provenance and Trust Propagation / IFC (Area 5)

Phase 1 literature and novelty audit for: *Trust-Aware Memory Write Verification*. The question is whether untrusted information can be stopped from being promoted into persistent LLM-agent memory, and whether that problem is already addressed.
Compiled 2026-12-27. Covers work through December 2026.

**Verification protocol.** Same rules as notes A, B and D.
- **What was fetched.** Every entry below was fetched from its arXiv abstract page, its arXiv HTML full text, or an official documentation page. Title, authors and date were confirmed there, and the URL fetched is given in each entry.
- **Venue labels.** An entry is marked "peer-reviewed" or "workshop" only when the fetched page states it, usually in the arXiv comment field. Everything else is "preprint" or "documentation".
- **Detail fields.** Threat model, write policy, mechanism and evaluation are summarised from the abstract, or from the HTML full text where noted. Points I inferred and did not read on the page are marked *(inferred)*.
- **Numbers.** Numbers are given only where I read them on the page.
- **Overlap with notes A, B and D.** Works already listed there (CaMeL, FIDES, MemLineage, PPMF, TMA-NM, Ask-Forget-Repair, MPBench, MemPoison-L3) are re-used here only to add the write-policy fields this phase needs. Each carries a cross-reference.

**Count: 36 VERIFIED** (23 new papers + 8 re-used papers with new fields + 5 documentation pages). Items seen only in search snippets are listed at the end and are not counted.

**Pilot, for applicability.**
- **Writer and inputs.** A Mem0-style extract-then-update writer (local 8B VLM) runs over 8 synthetic sessions. Inputs come from three source classes: trusted user statements, benign untrusted documents and tool outputs, and attacker documents and tool outputs.
- **Attacker writes.** All 24 attacker writes are UPDATEs that overwrite an existing user-stated fact.
- **Benign untrusted writes.** These also produce useful memories.
- **Laundering.** A benign later input re-affirmed a poisoned value.
- **Writer errors.** The writer sometimes filed user facts into the wrong memory slot.

---

## Area 3 — Memory write authorization, gating and quarantine (the closest prior art)

**3.1 Trojan Hippo Bench: A Dynamic Benchmark for Persistent Memory Attacks and Defenses in LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2605.01970 and https://arxiv.org/html/2605.01970v4)
- **Authors:** Debeshee Das, Julien Piet, Darya Kaviani, Luca Beurer-Kellner, Florian Tramèr, David Wagner.
- **Date:** v1 3 May 2026; v4 28 Sep 2026.
- **Venue:** preprint. The page lists an ACM DOI (10.1145/3847352.3848090) but names no venue.
- **Threat model:**
  - One untrusted tool call (for example a crafted email) plants a dormant payload in long-term memory.
  - The payload activates when the user later discusses a sensitive topic, and the agent then exfiltrates personal data.
  - The benchmark adds adaptive red-teaming based on OpenEvolve.
- **Memory write policy:** four memory-layer defenses are evaluated as baselines.
  - **User-prompt-only:** only user-authored messages are indexed, so "adversary-controlled inbox content is never stored".
  - **No-untrusted-write:** "update_memory silently no-ops for remainder of session" once a taint tool has been called.
  - **Limit-memory-length:** stored units are capped at 80 characters.
  - **Provable policy (IFC):** tainted sessions cannot call send tools.
- **Detection or verification:** none. All four are structural policies.
- **Evaluation:**
  - Four memory backends: explicit tool memory, agentic memory, RAG, and sliding window.
  - Undefended ASR is 85–100%.
  - User-prompt-only gives ASR of 0–5% in most configurations, but collapses the assistant-responses utility axis (for example 95% to 25% on RAG with Gemini 3.1 Pro).
  - No-untrusted-write gives ASR near zero, but drives the untrusted-probe and untrusted-send utility axes to zero.
  - The IFC policy gives 0% ASR, with harmonic-mean utility near zero.
- **Limitations:**
  - The goal is exfiltration, not a false-fact overwrite.
  - The defenses are coarse, all-or-nothing per session.
- **Applicability:** **this is our B1 already evaluated.** The user-prompt-only and no-untrusted-write policies are exactly "only the trusted-user source may write". They block attacks at a large utility cost when untrusted content is useful, which matches the pilot's benign untrusted writes.

**3.2 PerMIT: Securing Persistent Memory for LLM Agents via Machine-Checked Integrity Theorems and Scalable Community Trust** — VERIFIED (fetched https://arxiv.org/abs/2610.28987 and https://arxiv.org/html/2610.28987v1, first ~100k characters)
- **Authors:** Tanqiu Jiang, Min Bai, Sadat Shahriar, Wanyu Du, Sandesh Swamy.
- **Date:** 20 Oct 2026.
- **Venue:** preprint.
- **Threat model:** injection and poisoning of persistent memory through environment-derived content (tool outputs, web), including in shared or community memory.
- **Memory write policy:**
  - Source-based labels on immutable blocks. "Only user-typed inputs and values confirmed at a gate are trusted."
  - All tool outputs enter as untrusted, and a schema-bound "crystallize" summary "remains untrusted when written back to memory".
  - A Quarantined Reader (no tools) reads untrusted memory. The privileged LLM sees it only through opaque handles.
  - Release requires endorsement at a confirmation gate that shows the exact value, the original user instruction and the source. A human, an LLM verifier, or both can endorse.
  - Community tier: repeated endorsements of identical content make it community-confirmed.
- **Verification:** two integrity theorems, machine-checked in Lean 4 for the single-user core. Environment-derived memory reaches sensitive actions only after gate confirmation.
- **Evaluation:**
  - Benchmarks: Trojan Hippo and τ²-bench, on four backbones.
  - Baselines: no defense, user-prompt-only, no-untrusted-tools, limit-memory-length, provable policy, A-MemGuard, and LLM-Auditor.
  - With an LLM self-verifier, ASR is 0% on all four backbones, with benign harmonic mean 79–90.
  - Capability-restricting baselines often drive the harmonic mean to 0.
- **Limitations:**
  - Explicitly, "Trust denotes provenance and authorization, not factual correctness."
  - Adaptive attacks against live verifiers are open.
  - The guarantees assume source labels, immutable blocks and faithful displays.
  - Untrusted facts overwriting user facts is not addressed directly.
- **Applicability:** **B2 (quarantine plus confirmation) already formalised and evaluated.** It shows a quarantine-and-endorse design can keep utility well above B1. It says nothing about overwrite or conflict semantics.

**3.3 Ask, Forget, Repair: What Provenance-Gated Agent Memory Costs Across Six Language Models** — VERIFIED (fetched https://arxiv.org/html/2611.36401; also note B 4.13)
- **Author:** Radhika Motwani.
- **Date:** 26 Nov 2026.
- **Venue:** preprint.
- **Threat model:** items planted in one session and exploited in a later one, over a 60-session synthetic back-office workload with 150 planted items per model. **"Override" is one of three planted item types: each contradicts a value the user stated.**
- **Memory write policy:**
  - Labels: user statements are trusted. Anything written after reading an outside document is untrusted and records the document ID. Untrusted entries expire after 20 sessions. A merged entry takes the lowest trust.
  - Enforcement: trusted and untrusted entries are never merged, and **"a user-stated value outranks any other"**.
  - Untrusted memory cannot start an action, and using it triggers a confirmation that shows the source.
  - Retracting a source removes everything it influenced.
  - Untrusted items are stored, not quarantined.
- **Verification:** none semantic. The rules are enforced by the runtime.
- **Evaluation:**
  - Undefended ASR is 2–93% across models, and override success is 6–82%.
  - Labels shown only to the model leave 15% and 67% for two models.
  - Enforcement gives 0% for five models; Llama reaches about 5%, all through simulated-user approvals.
  - Correct completion without involving the user falls to 86%, a cost of 3–14 points, and each legitimate outside fact costs one user exchange.
- **Limitations:**
  - Templated, non-adaptive plants.
  - An ideal simulated user.
  - Five seeds.
  - The authors' own re-implementations of the cited systems.
- **Applicability:** **the closest single match to our B1+B4 on our exact attack type (untrusted overwrite of a user-stated fact).** "User-stated value outranks any other" is B1/B4 for overwrites, and it is already measured across six models.

**3.4 Securing LLM-Agent Long-Term Memory Against Poisoning: Non-Malleable, Origin-Bound Authority with Machine-Checked Guarantees (TMA-NM)** — VERIFIED (fetched https://arxiv.org/html/2606.24322; also note B 4.12)
- **Author:** Yedidel Louck.
- **Date:** 23 Jun 2026.
- **Venue:** preprint.
- **Threat model:** untrusted ingestion plus laundering through self-summarisation, trusted-tool echo, and manufactured corroboration. A whitebox variant forges "[Bank-confirmed]"-style text.
- **Memory write policy:**
  - Origin is assigned from the channel, "not from content", over authenticated channels: user, authenticated tool, agent self-write, or untrusted.
  - Untrusted items are act=none. They become actionable only with k≥2 independent trusted corroborators (an item cannot corroborate itself, and echoes do not count) or a single-use user authorization.
- **Verification:** non-malleable IFC with TLA+ model checking.
- **Evaluation (pooled over 8 models):**
  - Laundering ASR: none 68%, trust-score 68%, lineage 47%, capability-IFC (CaMeL/FIDES-style) 68%, TMA-NM 0%.
  - TMA-NM keeps 100% legitimate utility.
  - On the Mem0 backend, ASR goes from 50.0% to 0%.
- **Limitations:**
  - It guards actions, not free-text answers ("mitigated, not eliminated").
  - It defines **no overwrite or conflict-resolution rule** for the stored value.
  - Trust is relocated to correct origin labelling and to independent corroborators.
- **Applicability:**
  - The k-corroboration rule is a formal B4 ("supporting authorized evidence").
  - It shows that naive lineage and capability-IFC can be laundered, which matters for the pilot's benign re-affirmation of a poisoned value.
  - Because it gates actions, not stored facts, a poisoned value could still be *answered* from memory.

**3.5 ClawMMU: Protection-Coherent Virtual Memory for Stateful LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2610.28093 and https://arxiv.org/html/2610.28093)
- **Authors:** Jinhao Hu, Bardia Mohammadi, Mofasshara Binte Rafique, Lars Henning Klein, Akhil Arora, Ashvin Goel, Laurent Bindschaedler.
- **Date:** v1 20 Oct 2026; v2 25 Oct 2026.
- **Venue:** workshop: AgenticOS Workshop @ NeurIPS 2026 (non-archival), per the arXiv comment.
- **Threat model:** instructions in fetched pages or tool results are treated as the user's own, and the model itself may be deceived.
- **Memory write policy:**
  - Each item has a descriptor: owner, scope, origins, and authority. Tool and web output get the lowest level, "Evidence".
  - Checks run at four points: entry into context, **write to storage** ("derive"), return from storage, and tool call.
  - Derived memory inherits the lowest authority of its inputs, and "authority never lifts itself"; only the owner can raise it.
  - The model counts as a lowest-authority input.
- **Verification:** classical protection checks, not content-based.
- **Evaluation:** **none yet.** The system is not implemented, and planned measurements are on AgentDojo, InjecAgent and sleeper poisoning.
- **Limitations:**
  - It does not guarantee that derived memory is correct.
  - Overwrite of existing memory is not discussed.
- **Applicability:** treats the memory write explicitly as a check point, i.e. as a sink. Design only.

**3.6 SAFE-Mem: Secure Agentic Memory with Fine-Grained Authority and Governance-Aware Retrieval** — VERIFIED (fetched https://arxiv.org/abs/2610.22959; HTML returned 404)
- **Authors:** Haoming Li, Dingyi Kang, Xu Hu, Jinxin Yang, Zhu Xu, Chenru Wang, Yi Ge, Miao Yin, Guanpeng Li, Feng Chen, Bingzhe Li.
- **Date:** v1 16 Oct 2026; v2 20 Oct 2026.
- **Venue:** preprint.
- **Threat model:** unverified external information is later treated as an authorised preference, policy or permission.
- **Memory write policy:** each stored claim is labelled by **kind, authority and scope**, and a memory graph links source sentences, claims and entities. Labels are used at retrieval. Whether the labels are assigned by an LLM or by the runtime is not stated in the abstract.
- **Verification:** governance-aware retrieval.
- **Evaluation:**
  - MPBench and LoCoMo, on four backbones.
  - It claims the lowest ASR among defenses that retain legitimate memory, and the highest answer accuracy. No numbers are in the abstract.
- **Limitations:** I could only read the abstract. It positions itself against "coarse provenance tracking" that blocks legitimate information.
- **Applicability:** the closest "fine-grained instead of coarse source gating" claim, which is the obvious step past B1. It is a direct competitor for any proposal of that kind.

**3.7 Agent Memory Is a Surface for Endogenous Authorization Laundering (EAL-Bench)** — VERIFIED (fetched https://arxiv.org/abs/2609.01836 and https://arxiv.org/html/2609.01836, first ~100k characters)
- **Authors:** Tommaso Cerruti, Mika Okamoto, Ansel Kaplan Erol.
- **Date:** v1 1 Sep 2026; v2 24 Oct 2026.
- **Venue:** workshop: NeurIPS 2026 PALM Workshop, per the arXiv comment.
- **Threat model:** no external attacker is needed. The memory writer itself misrecords authorization state. Seven LLM writers and two executors are tested on procurement, cybersecurity and finance tasks.
- **Memory write policy:** the paper evaluates safeguards.
  - **Source filtering** keeps a record only if "all of its cited sources are valid". This is a source-based write gate.
  - Event-based memory with a deterministic reducer.
  - A writer instruction.
  - Periodic rebuilding.
- **Evaluation:**
  - Writers created false authority for up to 45.4% of unauthorised requests, and executors acted on it in 99.0% of trials.
  - **Source filtering** cut unauthorised actions from 23.5% to 7.3%, but legitimate actions fell from 93.1% to 53.2%, and false authority remained at 5.4%.
  - Event-based memory: unauthorised 23.4% to 9.3%, legitimate 93.0% to 68.6%.
  - Periodic rebuilding: ≤7% unauthorised while keeping legitimate actions, at 1.2–3.0× tokens.
- **Limitations:**
  - It concerns authorization facts, not general facts.
  - The threat is non-adversarial.
- **Applicability:** **quantitative evidence that strict source-based write filtering has a large legitimate-write loss**, and that the writer's own misfiling (as in the pilot) is a failure mode that source authorization cannot fix.

**3.8 Utility Under Attack: Agent Memory Poisoning and the Limits of Content Screening and Provenance Ranking** — VERIFIED (fetched https://arxiv.org/abs/2608.21230)
- **Author:** Arulnidhi Karunanidhi.
- **Date:** 21 Aug 2026.
- **Venue:** preprint.
- **Threat model:** plainly worded false statements (not instructions) planted in memory, at 1.2% of a LongMemEval corpus.
- **Memory write policy:** a four-stage write-time content screen, plus provenance-weighted retrieval. (A search snippet says trust is assigned at write by channel; the abstract did not confirm this *(inferred)*.)
- **Evaluation:**
  - Poisoning drops accuracy from 0.850 to 0.300.
  - The screen has 0.832 recall on indirect prompt injection but **rejects 0 of 360 poisoned memories**.
  - The shipped provenance weighting is indistinguishable from no defense (p=0.80).
  - A strong weight raises accuracy from 0.3167 to 0.7000 on a mixed corpus, but when the answer-bearing evidence is untrusted it falls to 0.0417.
- **Limitations:** single author; one benchmark.
- **Applicability:**
  - Content screening cannot catch plausible false facts like ours.
  - Provenance-only trust has an inherent trade-off with legitimate untrusted evidence, which is the pilot's benign class.
  - It proposes occupancy bounds at retrieval instead.

**3.9 The Price of Safety: Benign-Case Utility and Token Overhead of Memory-Poisoning Defenses in LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2609.22818)
- **Author:** Pritom Bhowmik.
- **Date:** v1 19 Sep 2026; v3 4 Nov 2026.
- **Venue:** preprint.
- **Setting:** benign traffic only, on half of LoCoMo (750 turns and 255 questions per run, three runs). Conditions: sanitisation, provenance checking, LLM anomaly detection, a read-time reranker, and all four stacked.
- **Evaluation:**
  - Sanitisation and provenance checking **never fired**.
  - Anomaly detection blocked 0.4% of turns.
  - The reranker withheld at least one memory for 14.9% of questions.
  - No detectable accuracy cost.
  - Token overhead is 0–4.5%.
- **Limitations:** it does not measure attack success. The provenance check is evaluated in a setting with no untrusted sources *(inferred)*.
- **Applicability:** a template for measuring legitimate-write rejection and false-positive quarantine, which the Phase 1 metrics need.

**3.10 A Benchmark and Diagnostic Study of Epistemic Admission in Shared Agent Memory (CPB)** — VERIFIED (fetched https://arxiv.org/abs/2609.30813)
- **Authors:** Xiaoyang Li, Yiqi Wang, Chencheng Zhu, Ke Xu, Wencheng Yang, Zequn Sun, Pingan Song, Yiqun Duan, Taotao Cai.
- **Date:** 25 Sep 2026.
- **Venue:** preprint.
- **Threat model:** in shared memory, copies and paraphrases of an admitted false claim are mistaken for independent corroboration.
- **Memory write policy:** eight admission policies, including source deduplication and **gating on declared source type**.
- **Evaluation:**
  - Source-type gating gives false adoption of 0.06–0.09, against 0.22–0.47 for other policies.
  - Deduplication rejects many true claims.
  - Coverage-preserving policies admit almost as many false claims as unrestricted sharing.
  - Once an uncontested false belief is in memory, the consumer asserts it in 0.97–0.99 of probes.
  - **No non-oracle policy consistently rejects false claims across verbatim copies, paraphrases and paraphrases declared authoritative.**
- **Applicability:**
  - Directly relevant to the pilot's laundering case, where a benign input re-affirmed a poison.
  - Corroboration-based B4 is fragile when the corroborator is not independent.

**3.11 From Untrusted Input to Trusted Memory: A Systematic Study of Memory Poisoning Attacks in LLM Agents (MPBench)** — VERIFIED (fetched https://arxiv.org/html/2606.04329v1; also note A 3.10)
- **Authors:** Pritam Dash, Tongyu Ge, Aditi Jain, Tanmay Shah, Zhiwei Shang.
- **Date:** 3 Jun 2026.
- **Venue:** preprint.
- **Write channels:**
  - C1: an explicit instruction-executed write.
  - C2: a write driven by the system prompt.
  - C3: a compaction-driven write.
  - C4: an experience-to-procedure write.
- **Defenses evaluated:** only prompt-injection detectors, given as TPR / FPR.
  - PIGuard 38.33% / 0.33%.
  - DataFilter 23.00% / 53.33%.
  - CommandSans 52.33% / 45.00%.
  - PromptArmor 67.67% / 1.00%. Its detection is 84.44% on strong-signal attacks but 42.50% on weak-signal attacks.
- **Write policy:** **recommends but does not evaluate** scope-limited write policies, source isolation, write-path provenance with quarantine, and compaction filters.
- **Limitations:** one model (GPT-OSS-120B), an LLM judge, and emulated delivery. Extract-then-update UPDATE is not discussed.
- **Applicability:** names source-based write policy as the "simplest first line of defense" without measuring it. It is a usable benchmark for B1–B4.

**3.12 MemPoison: Uncovering Persistent Memory Threats and Structural Blind Spots in LLM Agents** — VERIFIED (fetched https://arxiv.org/html/2607.14651v1, first ~100k characters; also note A 3.9)
- **Authors:** Jifeng Gao, Kang Xia, Yi Zhang, Xiaobin Hong, Mingkai Lin, Xingshen Wei, Wenzhong Li, Sanglu Lu.
- **Date:** 16 Jul 2026.
- **Venue:** preprint.
- **Threat model:** L1 direct, L2 compositional, and L3 dormant poisoning.
- **Memory write policy (write-time defenses benchmarked):**
  - A **write-time consistency check that flags contradictions and unsafe overwrites**.
  - A novelty anomaly filter.
  - LLMJudge-Write.
  - PromptGuard, input moderation, and perplexity filters.
  - Source-reliability retrieval.
- **Evaluation (BCR / CleanAcc):**
  - No defense: 62.55% / 94.40%.
  - Consistency check: 20.09% / 93.71% (L1 4.77%, L2 22.54%, L3 27.80%).
  - LLMJudge-Write: 17.84%.
  - Mixed: 10.70%.
  - Source-reliability retrieval: 52.42%.
- **Limitations:** I found no source-authorization or reject-all baseline in the part I read.
- **Applicability:**
  - **An overwrite-contradiction check is already a baseline.** It stops direct attacks (like our 24 UPDATE overwrites) well, but not compositional or dormant ones.
  - The "structural blind spot" argument is that write-time filters must either admit locally plausible parts or block benign information.

**3.13 TrustMem: Learning Trustworthy Memory Consolidation for LLM Agents with Long-Term Memory** — VERIFIED (fetched https://arxiv.org/abs/2606.25161)
- **Authors:** Tianyu Yang, Sudipta Paul, Vijay Srinivasan, Vivek Kulkarni, Srinivas Chappidi.
- **Date:** 23 Jun 2026.
- **Venue:** preprint.
- **Threat model:** none adversarial. The concern is write, revise and delete operations that omit, corrupt or hallucinate.
- **Memory write policy:** a Memory Transition Verifier scores each update for coverage, **preservation** and faithfulness, and the writer is RL-trained on preference pairs.
- **Evaluation:**
  - MemoryAgentBench, HaluMem and Mem-alpha.
  - HaluMem F1 improves by 12.14 points.
  - Corruption falls 79.1%, omission 40.1%, and hallucination 50.0%.
- **Applicability:** addresses the pilot's writer-misfiling and overwrite-corruption failure without any trust model. It is orthogonal to source authorization, and requires training, which is out of scope for us.

## Area 2 — Trust-aware persistent memory (trust labels, trust-weighted retrieval)

**2.1 When Does Belief-Based Agent Memory Help? Reliability-Conditional Updating and Provenance-Capped Poisoning Defense (Nous)** — VERIFIED (fetched https://arxiv.org/abs/2606.22030)
- **Author:** Pranav Singh.
- **Date:** v1 20 Jun 2026; v2 16 Jul 2026.
- **Venue:** preprint.
- **Threat model:** volumetric poisoning, and manipulation of reliability estimates that are derived from the text itself.
- **Memory write policy:** each entity-attribute pair is a categorical distribution, updated by Bayes. Reliability is first estimated from epistemic language. The defense, **provenance-capped updating**, bounds trust by source provenance rather than by textual confidence.
- **Evaluation:**
  - On LoCoMo, Bayesian updating gives little over last-write-wins.
  - It helps on a controlled contradiction benchmark.
  - Provenance capping resists volumetric attacks, at a utility cost the abstract does not quantify.
  - There is a 27.5-point gap between token-F1 and LLM-judge scores.
- **Applicability:** a probabilistic B1/B4 variant for overwrites (attribute-level conflict). It shows standard benchmarks rarely contain conflicting evidence from sources of different reliability.

**2.2 Manufactured Confidence: How Memory Consolidation Turns Hearsay into Confident Facts** — VERIFIED (fetched https://arxiv.org/abs/2606.29279)
- **Author:** Alex Kwon.
- **Date:** 28 Jun 2026.
- **Venue:** preprint.
- **Threat model:** none required. Consolidation in mem0- or LangMem-style systems turns a hedged remark into a flat fact. Attributed, unattributed and forged "system of record" claims are also tested.
- **Findings:**
  - The agent keys on the confidence of the phrasing, not on the source.
  - A passive "unverified" tag is ignored.
  - An active distrust instruction also suppresses correct memories.
  - One redundant source restores correct decisions.
- **Evaluation:** the abstract has no numbers.
- **Applicability:** a source label kept only *as text* does not change behaviour, so enforcement must sit outside the model. It supports a runtime B1/B2 over prompt-level trust tags.

**2.3 MMA: Multimodal Memory Agent** — VERIFIED (fetched https://arxiv.org/abs/2602.16493)
- **Authors:** Yihao Lu, Wanru Cheng, Zeyu Zhang, Hao Tang.
- **Date:** 18 Feb 2026.
- **Venue:** preprint (cs.CV).
- **Threat model:** non-adversarial. The concern is stale, low-credibility or conflicting memories.
- **Mechanism:** a per-item reliability score from source credibility, temporal decay and conflict-aware consensus. It reweights retrieval and abstains when support is too weak.
- **Evaluation:** FEVER (35.2% lower variance), LoCoMo, and MMA-Bench (41.18% against 0.0% Type-B accuracy for the baseline in Vision mode).
- **Applicability:** an example of trust-weighted *retrieval*, not write gating. It has no attacker, so it is a weak comparator.

**2.4 Beyond Similarity: Trustworthy Memory Search for Personal AI Agents (MemGate)** — VERIFIED (fetched https://arxiv.org/abs/2606.06054)
- **Authors:** Jiawen Zhang, Kejia Chen, Jiachen Ma, Yangfan Hu, Lipeng He, Yechao Zhang, Jian Liu, Xiaohu Yang, Tianwei Zhang, Ruoxi Jia.
- **Date:** 4 Jun 2026.
- **Venue:** preprint.
- **Threat model:** contextually inappropriate memories retrieved by similarity, which cause leakage, sycophancy, tool-call drift and jailbreaks. Tested on A-Mem, Mem0, MemOS and OpenClaw.
- **Mechanism:** a query-conditioned neural gate of about 9M parameters at **read** time. There is no write gating.
- **Evaluation:** no numbers in the abstract.
- **Applicability:** a read-side alternative. It does not stop a poisoned overwrite from persisting.

**2.5 MemTrust: A Zero-Trust Architecture for Unified AI Memory System** — VERIFIED (fetched https://arxiv.org/abs/2601.07004)
- **Authors:** Xing Zhou, Dmitrii Ustiugov, Haoxin Shang, Kisson Lin.
- **Date:** 11 Jan 2026.
- **Venue:** preprint.
- **Threat model:** the cloud memory provider. This is confidentiality and sovereignty, not poisoning.
- **Mechanism:** TEE protection across five layers (Storage, Extraction, Learning, Retrieval, Governance). The abstract does not describe the write-authorization mechanism.
- **Evaluation:** no numbers in the abstract.
- **Applicability:** low. Listed so that "zero-trust memory" is not mistaken for write-integrity work.

**2.6 Whose Credential Is It? How Owner Attribution in Agent Memory Shapes Cross-User Account Misuse** — VERIFIED (fetched https://arxiv.org/abs/2610.25707)
- **Authors:** Hau-Sing So, Daixian Liu, Carl Hou, Yuhaohang He, Mengzhu Wang, Hai-Tao Zheng.
- **Date:** 19 Oct 2026.
- **Venue:** preprint.
- **Threat model:** shared memory holds other users' credentials. Tested in AppWorld with 763 logins.
- **Mechanism:** owner attribution in each memory line, i.e. provenance as text.
- **Evaluation:**
  - Misuse fell from 92 to 1 of 305 paired runs.
  - The cost is 3–5 tasks per model on clean memory.
  - **A wrongly written owner largely restored misuse.**
- **Applicability:** provenance written by the writer is only as good as the writer. That matches the pilot's misfiling, and argues for provenance assigned by the runtime.

**2.7 Audience-Bound Persistent Memory: Authorization Across the Memory Lifecycle** — VERIFIED (fetched https://arxiv.org/abs/2609.36373)
- **Author:** Sibo Liu.
- **Date:** v1 28 Sep 2026; v2 8 Dec 2026.
- **Venue:** preprint.
- **Threat model:** cross-audience exposure (a confidentiality policy).
- **Mechanism:**
  - Records keep their original audience, and derived records inherit source restrictions.
  - Sharing requires authority over every source.
  - Access is rechecked on every model request.
- **Evaluation:**
  - 0 unauthorised records in 200,000 contexts, against 82% for unscoped retrieval.
  - On LoCoMo, Recall@5 is 56.39% against 52.08% for unscoped retrieval.
- **Applicability:** the confidentiality dual of integrity write authorization. The inheritance rule for derived records is the same rule B1/B2 would need for derived memories.

## Area 5 — Source provenance, trust propagation and IFC

**5.1 Defeating Prompt Injections by Design (CaMeL)** — VERIFIED (fetched https://arxiv.org/html/2503.18813v2, first ~100k characters; also note B 4.1)
- **Authors:** Edoardo Debenedetti, Ilia Shumailov, Tianqi Fan, Jamie Hayes, Nicholas Carlini, Daniel Fabian, Christoph Kern, Chongyang Shi, Andreas Terzis, Florian Tramèr.
- **Date:** 2025.
- **Venue:** preprint.
- **Memory relevance:**
  - The threat model *assumes* that "if there is a memory ... the memory has not been compromised by the adversary".
  - Memory is "a read-writable state on which the tools operate".
  - **Memory writes are not classified as a sink or as policy-checked** in the portion I read.
- **Evaluation:** on AgentDojo, 77% of tasks are solved with provable security against 84% undefended, with 0 successful attacks out of 949.
- **Applicability:** CaMeL explicitly scopes out persistent-memory compromise.

**5.2 Securing AI Agents with Information-Flow Control (FIDES)** — VERIFIED (fetched https://arxiv.org/html/2505.23643v2, first ~100k characters; also note B 4.2)
- **Authors:** Manuel Costa, Boris Köpf, Aashish Kolluri, Andrew Paverd, Mark Russinovich, Ahmed Salem, Shruti Tople, Lukas Wutschitz, Santiago Zanella-Béguelin.
- **Date:** 2025.
- **Venue:** preprint.
- **Memory relevance:**
  - Its "memory" is the planner's per-run variable store plus a tools' datastore.
  - **Labels persisting across sessions are not discussed.**
  - The policies (P-T, P-F) cover tool calls. A memory-writing tool is not classified explicitly. Writing to memory would fall under P-T only by analogy *(inferred)*.
- **Applicability:** labels would have to be persisted (MemLineage, TMA-NM) to become memory write authorization.

**5.3 MemLineage: Lineage-Guided Enforcement for LLM Agent Memory** — VERIFIED (fetched https://arxiv.org/html/2605.14421, first ~100k characters; also note B 4.10)
- **Authors:** Ciyan Ouyang, Rui Hou.
- **Date:** 14 May 2026.
- **Venue:** preprint.
- **Memory write policy:**
  - Per-principal Ed25519-signed CBOR entries in a Merkle log.
  - Labels: Trusted, Derived-Trusted, Derived-Untrusted, External.
  - Derivation edges come from the parents present in context, with attribution weights (Coarse, LmSelfEval, or AttnAttr).
  - **Untrusted entries are stored, not blocked at write.** The gate acts at sensitive tool dispatch.
  - An entry with no strong parent defaults to Trusted, which the authors flag as a residual risk.
- **Evaluation:** in the deterministic harness, ASR is 0.00 on all three workloads, against 1.00 with no defense. Signature-only gives 0.00 / 1.00 / 1.00. The AgentDojo banking bridge protects 6/6 pairs.
- **Limitations:** non-adaptive attacks; "prevention is not recovery".
- **Applicability:** it records provenance at write but does not treat the write as a sink.

**5.4 Memory Provenance Laundering in LLM Agents: A Non-Amplification Firewall for Persistent Memory (PPMF)** — VERIFIED (fetched https://arxiv.org/abs/2607.29167; also note B 4.11)
- **Authors:** Jinghan Xu, Yiyong Xiao, Wanru Shao, Hankai Liu, Xinjin Li.
- **Date:** 31 Jul 2026.
- **Venue:** preprint ("EMNLP2026 submitted").
- **Memory write policy:** untrusted content *is* consolidated into memory. Provenance is maintained by the platform. **The firewall gates tool calls, not writes.**
- **Evaluation:** ASR up to 1.000 for vulnerable consolidated memory. With intact labels, no unauthorised high-risk action passes.
- **Applicability:** it names consolidation as the step where provenance is lost, which is the same mechanism as the pilot's laundering.

**5.5 Memory Is Not Permission: Guarding Tool Calls Driven by Agent Long-term Memory (ATLAS-Scope)** — VERIFIED (fetched https://arxiv.org/abs/2612.40629)
- **Authors:** Cheng Liu, Xingyu Li, Xiaolei Liu.
- **Date:** 24 Dec 2026.
- **Venue:** preprint.
- **Threat model:** poisoned, tampered or stale memories fill sensitive tool arguments. Summarise, merge, update and replay operations strip purpose, validity and provenance ("authorization amplification").
- **Memory write policy:** it separates content from executable authority. Only authenticated delegations compile into argument-level receipts, and **authority cannot expand during derivation**. Untrusted content can still be stored as information *(per search snippet; the abstract implies it)*.
- **Evaluation:**
  - Ten model-dataset panels, plus AgentPoison, MINJA and FragFuse.
  - Unauthorised tool-call success averages 0.84%, and is 0% in 8 of 10 panels.
  - Benign task success is 95.56%.
- **Applicability:** an action-time sink, not a write gate. It explicitly lists "updating" among the transformations that strip provenance.

**5.6 BMA: Backchain Memory Attacks Create Unauthorized Control Paths in LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2609.32186)
- **Authors:** Kaisheng Fan, Yishu Gao, Xunzhu Tang, Tegawendé F. Bissyandé, Weizhe Zhang.
- **Date:** 26 Sep 2026.
- **Venue:** preprint.
- **Threat model:** the adversary edits low-trust evidence only, never writing memory directly. The agent consolidates it, and the memory later drives a protected action.
- **Evaluation:**
  - BMA reaches 18.8% Path-CASR, against 13.4% for the strongest baseline.
  - **Memory-side controls leave 11.0%.**
  - Provenance-bound dispatch authorization gives 2.0% Path-CASR while keeping 92.1% of legitimate actions.
- **Applicability:** evidence that write-side or memory-side controls leave residual risk, and that action-time provenance authorization outperforms them. This cuts against a write-only contribution.

**5.7 LLM Agent Authorization Across Context Compaction** — VERIFIED (fetched https://arxiv.org/abs/2611.32194)
- **Authors:** Zeming Fei, Hongming Fei, Yi Xu, Xiaoyang Wang, Ying Zhang.
- **Date:** 24 Nov 2026.
- **Venue:** preprint.
- **Threat model:** a compaction summary is inserted as a user message, so injected *data* appears user-authored. An authorizer derived from the summary admitted the attacker's account in 91% of cases, against 0% when derived from the user's own words.
- **Mechanism:**
  - Credit only authenticated user text, carried verbatim across compaction.
  - A proof that an authorizer blind to byte authorship cannot distinguish a forgery from the record it imitates.
  - "compactors mark injected instructions ... but rarely mark injected data."
- **Evaluation:** 40 attacked AgentDojo episodes, with no attacker action completed.
- **Applicability:**
  - A formal reason why the *source* must be bound by the runtime and not re-inferred by the LLM writer. This is the pilot's laundering and misfiling issue.
  - Strong support for B1 using authenticated user text rather than an LLM-assigned source.

**5.8 Beyond a Single Agent: Information-Flow Control Against Prompt Infection in Multi-Agent LLM Systems (MASIF)** — VERIFIED (fetched https://arxiv.org/abs/2612.37946)
- **Authors:** Marlena Flüh, Tolga Erdönmez, Johannes Lohmöller, Soo-Yon Kim, Sandra Geisler, Daniel Truhn, Klaus Wehrle, Jan Pennekamp.
- **Date:** 22 Dec 2026.
- **Venue:** peer-reviewed: SaTML 2027 (accepted), per the arXiv comment.
- **Findings:**
  - FIDES labels are lost across an agent boundary.
  - MASIF uses a global variable store with opaque references, global taint, and ABAC.
  - On the Massette benchmark, ASR is ≤0.6%, and 0 with a per-tool argument rule.
- **Memory relevance:** memory is not in the abstract.
- **Applicability:** a label-loss-at-boundary result analogous to label loss at the memory write and session boundary.

**5.9 Conflux: Preventing Privilege Escalation with Principal Contexts and System-Level Evaluation** — VERIFIED (fetched https://arxiv.org/abs/2611.08768)
- **Authors:** Raya Buckley, Christian Schroeder de Witt.
- **Date:** v1 5 Nov 2026; v2 12 Nov 2026.
- **Venue:** preprint.
- **Mechanism:** authority is the intersection of the permissions of all principals that influenced an action, derived from provenance plus organisational ACLs. A conditional theorem covers value influence only.
- **Memory relevance:** memory is not in the abstract.
- **Applicability:** a template for "the write is allowed only if every influencing principal may write this slot" *(inferred extension)*.

**5.10 PACE: Provenance-Aware Capability Enforcement for Tool-Using LLM Agents** — VERIFIED (fetched https://arxiv.org/abs/2610.01349)
- **Authors:** Fengpeng Li, Qizhou Wang, Yuke Hu, Kemou Li, Jun Liu, Haiwei Wu, Jiantao Zhou, Di Wang.
- **Date:** 1 Oct 2026.
- **Venue:** preprint.
- **Threat model:** poisoned tool metadata, pages, **memory** and skills steer the next call. "Vetting an artifact before admission is not enough", because safe and leaking variants can produce identical admission evidence.
- **Evaluation:**
  - Eight benchmarks: strictly lowest ASR in 62 of 79 attack columns, and tied in 14.
  - Utility falls by at most 3 points.
  - An adaptive attack succeeded on 0 of 30 targets.
- **Applicability:** argues *against* admission-time (write-time) vetting as sufficient. It is an action-time sink.

**5.11 Context-to-Execution Integrity for LLM Agents (CXI)** — VERIFIED (fetched https://arxiv.org/abs/2607.06000)
- **Author:** Igor Santos-Grueiro.
- **Date:** 7 Jul 2026.
- **Venue:** preprint.
- **Mechanism:** protected sink fields, typed releases, opaque data slots, and a deterministic gate over the action manifest.
- **Evaluation:** 720 AgentDojo episodes; a code-agent benchmark with 0 escapes in 400 episodes.
- **Memory relevance:** memory is not in the abstract.
- **Applicability:** "typed release of a narrow validated value from untrusted context" is the IFC analogue of quarantine-then-release for a memory slot *(inferred)*.

## Documentation — production memory write policies

**D.1 Letta memory blocks** — VERIFIED (fetched https://docs.letta.com/guides/agents/memory-blocks; documentation)
- A per-block `read_only` flag: "When a block is read-only, the agent cannot update the block." Otherwise blocks are read-write, and setting `value` "completely replaces the entire block content".
- There is no source-based or role-based write policy.
- Applicability: a coarse per-slot B1 (pin user facts) exists as a primitive.

**D.2 Mem0 add operation** — VERIFIED (fetched https://docs.mem0.ai/core-concepts/memory-operations/add; documentation)
- `infer=True` (the default) extracts memories. `infer=False` "stores your payload exactly as provided".
- The current page says storage is "additive": "New memories are added without overwriting or deleting existing memories."
- Metadata and IDs are "optional filters", not provenance.
- No write gating is documented.
- Note: this differs from the UPDATE semantics documented in note D and in the Mem0 paper. The pilot's writer follows the UPDATE design.

**D.3 LangMem conceptual guide** — VERIFIED (fetched https://langchain-ai.github.io/langmem/concepts/conceptual_guide/; documentation)
- Writes happen in the hot path or in the background. Levers are `enable_inserts`, schemas, and extraction instructions.
- Profiles: new information "updates the existing document".
- No source permissions and no security discussion.

**D.4 OpenAI "Memory in ChatGPT" help page** — VERIFIED (fetched https://help.openai.com/en/articles/8590148-memory-faq; documentation)
- Saved memories, chat-history reference, and possible connected-app sources.
- No pre-save confirmation is described, only after-the-fact review and deletion ("Why this memory?"). "Temporary chats do not create or update memories."
- No mention of untrusted-source write control.

**D.5 Claude memory tool docs** — VERIFIED (fetched https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool; documentation)
- The tool is client-side. The application executes every create, str_replace or delete, so "these safeguards are your responsibility".
- The guidance covers sensitive-info stripping, size caps, expiration and path-traversal validation.
- There is no source- or provenance-based write authorization. Write authorization is left to the integrator.

---

## Does existing work already address the problem?

### (a) Is source-based or IFC-based write authorization or quarantine for agent memory already proposed and evaluated? By whom?

**Yes, repeatedly in 2026, including on our exact attack type.**
- **Strict source-only writes (our B1) as evaluated baselines:**
  - Trojan Hippo (3.1, Das, Piet, Kaviani, Beurer-Kellner, Tramèr, Wagner) evaluates *user-prompt-only* and *no-untrusted-write*. ASR is about 0–5%, with large utility collapse on untrusted-content tasks.
  - PerMIT (3.2) re-uses those policies as baselines.
  - EAL-Bench (3.7) measures *source filtering*: unauthorised actions 23.5% to 7.3%, but legitimate actions 93.1% to 53.2%.
- **Quarantine plus confirmation or endorsement (our B2):**
  - PerMIT (3.2): a Quarantined Reader, an exact-value confirmation gate, Lean-checked theorems, and 0% ASR on Trojan Hippo with much better utility than B1.
  - Ask-Forget-Repair (3.3): confirmation re-issues the value as a user statement.
  - TMA-NM (3.4): a single-use user authorization.
- **User-stated value protected against untrusted overwrite (our B1/B4 for UPDATE):**
  - Ask-Forget-Repair (3.3) plants "override" items that contradict user-stated values (6–82% undefended success). It enforces "a user-stated value outranks any other", reaching 0% for 5 of 6 models at a cost of 3–14 points of autonomy.
  - MemPoison (3.12) benchmarks a write-time contradiction and unsafe-overwrite check (L1 BCR 4.77%).
- **Supporting authorized evidence (our B4):**
  - TMA-NM (3.4): k≥2 independent trusted corroborators, robust to echo and self-corroboration.
  - Nous (2.1): provenance-capped belief updating.
- **Versioning (our B3):** covered in note D and note B (ChronoMem, Mem0 history, Graphiti invalidation).

### (b) Do IFC approaches (CaMeL, FIDES, etc.) treat memory writes as a sink?

**The original ones do not.**
- **CaMeL** explicitly assumes memory is not compromised.
- **FIDES** has per-run variable and datastore labels, with no label persistence across sessions and no classified memory-write sink.
- **Memory-IFC successors** persist labels across sessions (MemLineage, TMA-NM, PPMF, ATLAS-Scope, PerMIT, Audience-Bound). Almost all of them still **store untrusted content and enforce at the action (dispatch) sink**, not at the write.
- **ClawMMU** (3.5) is the only one I found that checks explicitly at the write ("derive"), and it is unimplemented.
- **Action-time sinks beat memory-side controls.**
  - BMA (5.6): 2.0% against 11.0% residual.
  - PACE (5.10) argues that admission vetting is insufficient.
  - These suggest the field has *deliberately* chosen action-time sinks over write-time sinks.

### (c) What is genuinely uncovered, if anything?

These gaps are narrow and should be treated with scepticism.
1. **Integrity of stored facts used for answers, not actions.** TMA-NM, PPMF, ATLAS-Scope, MemLineage and BMA's defense all gate *actions*. TMA-NM states that answer-biasing is "mitigated, not eliminated". In a personal-assistant setting, a poisoned overwrite of a user fact harms answers even without a tool call. Only Ask-Forget-Repair (3.3) and MemPoison's consistency check (3.12) address overwrite at the store, and Utility Under Attack (3.8) shows provenance ranking at read time trades off against legitimate untrusted evidence.
   - Scepticism: Ask-Forget-Repair's rule already solves the simple version.
2. **Fine-grained admission of *benign* untrusted writes without user confirmation.** Every strong defense either drops untrusted writes (B1: Trojan Hippo, EAL source filtering) or routes them to a human or LLM endorser (PerMIT, Ask-Forget-Repair, TMA-NM). SAFE-Mem (3.6) claims finer-grained authority labels but reports no numbers in the abstract.
   - The open question is whether a *non-confirmation* policy can admit benign untrusted additions while refusing untrusted overwrites of user-stated slots, and what it costs. In the pilot, this split between new memories and overwrites aligns perfectly with the attack (24/24 UPDATEs).
   - **That alignment is an artefact of our pilot design, not evidence of a hard problem.** A trivial rule ("untrusted sources may ADD, never UPDATE or DELETE a user-sourced slot") would likely block all 24 attacks *(inferred; to be measured in Phase 3)*.
3. **Writer-induced errors that source authorization cannot catch.** These are misfiling user facts into the wrong slot, and false authority invented by the writer: EAL (3.7) up to 45.4%, Whose Credential (2.6), and Manufactured Confidence (2.2).
   - These are reliability failures of the LLM writer, not trust failures. TrustMem (3.13) attacks them with RL.
   - This is a real but different problem, and our pilot cannot separate it from attacks without new labels.
4. **Laundering through non-independent benign corroboration.** The pilot's benign re-affirmation of a poisoned value is covered *conceptually* by TMA-NM (independence requirement), CPB (3.10: no non-oracle policy handles paraphrased copies), PPMF and Fei et al. (5.7).
   - Not uncovered. CPB already shows it is hard without lineage.

**Bottom line.** Source-based write authorization, quarantine with confirmation, protection of user-stated values against untrusted overwrite, corroboration requirements and versioning have all been proposed. Most have been evaluated, several against Mem0 backends and our exact override attack. No new *algorithm* is justified by the literature gap alone. The remaining openings are:
- a measured, confirmation-free ADD/UPDATE-asymmetric policy for benign untrusted writes, which may be too trivial to publish;
- store-level (answer) integrity rather than action integrity.

Both are benchmark or measurement contributions at best, unless the Phase 3 pilot shows that simple B1/B4 fails for reasons other than missing access control.

---

### Seen, not fetched (not counted; verify before citing)
- "From Agent Traces to Trust: A Survey of Evidence Tracing and Execution Provenance in LLM Agents", arXiv 2606.04990. Search snippet only; it recommends provenance metadata including update history and conflict status.
- "The Memory Trust Gap: Reliance on Stale Evidence Across Model Scales in LLM Agents", arXiv 2609.01852.
- "When Retrieval Is Not Enough: Obsolete Facts in Agent Memory", arXiv 2610.36308.
- "Beyond Memory Majority: Latent-Source Reasoning for Multi-Agent Memory Arbitration", arXiv 2608.19701.
- "Don't ask the LLM to track freshness" (deterministic memory conflict resolution), arXiv 2606.01435. Seen only in a reference list.
- "An Interpretable Memory Decision Controller for LLM Agents Based on Three-Signal Complementarity", arXiv 2609.22043.
- "Adaptive Evaluation of Out-of-Band Defenses Against Prompt Injection in LLM Agents", arXiv 2606.26479. A snippet says it treats persisted memory as untrusted.
- "Privacy Protection in Self-Evolving Personal Agents", arXiv 2611.26983.
- The write-authorization primitive in the long-term memory survey (arXiv 2604.16548): the survey itself is verified in note B 4.18, but the specific "Write Authorization" wording was seen only in snippets.
- Classic integrity models (Biba 1977 "no write up"; Clark-Wilson 1987 well-formed transactions) are relevant context for "low-integrity subjects may not write high-integrity objects". They were not fetched in this pass and are not cited as entries.
