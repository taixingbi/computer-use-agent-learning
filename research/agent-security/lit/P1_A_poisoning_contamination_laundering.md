# P1-A. Memory-poisoning prevention at write time, cross-session contamination, and semantic laundering

Phase 1 literature and novelty audit for: *Trust-Aware Memory Write Verification*, i.e. stopping untrusted information from being promoted into persistent LLM-agent memory.
Compiled 2026-12-27. Covers work through December 2026.
This file covers areas (1) memory-poisoning detection and prevention, (7) cross-session memory contamination and (8) semantic laundering. It complements lit notes A, B, C and D. Where an entry appears in those notes it is marked **[re-used]**: I fetched it again in this session and added the Phase 1 fields. Entries not in A–D are marked **[new]**.

**Verification protocol.** I fetched every entry below in this session from its arXiv abstract page, its arXiv HTML full text or its proceedings page, and checked the title, authors and dates against that page. Each entry gives the URL I fetched.
- **Venue labels.** "Peer-reviewed: X" is used only when the fetched page states the venue, through a proceedings page, the arXiv comments field or the paper's own header. Everything else is labelled "preprint".
- **Detail fields.** Threat model, write policy, method and evaluation come from the abstract unless the entry says the HTML full text was read. Numbers appear only if I read them on the fetched page.
- **Inferences.** Anything I inferred and did not read is marked *(inferred)*. "Not on page" means the fetched page did not say.
- **Applicability field.** This field relates each work to our pilot, a Mem0-style extract-then-update writer. It processes 3 source classes (trusted user, benign untrusted, attacker) and faces 3 attack styles (explicit, informational "updated fact", delayed trigger). Every one of the 24 attacker inputs was written as an UPDATE that overwrote a user-stated fact. In addition, a benign re-affirmation laundered a poisoned value in 2 of 12 scenarios, and 4 trusted-user facts were mis-filed.

**Count: 39 VERIFIED (26 new, 13 re-used with new fields), 0 SEARCH-ONLY.** Items seen only in search snippets are listed at the end and not counted.

Abbreviations: ASR = attack success rate. IFC = information-flow control. IR = injection (memory-write) rate.

---

## Part 1. Write-time authorization, provenance gating and quarantine (closest to the proposal)

### 1.1 Trojan Hippo Bench: A Dynamic Benchmark for Persistent Memory Attacks and Defenses in LLM Agents [new]
- **Authors:** Debeshee Das, Julien Piet, Darya Kaviani, Luca Beurer-Kellner, Florian Tramèr, David Wagner.
- **Date:** v1 3 May 2026, v4 28 Sep 2026.
- **Venue:** peer-reviewed: 19th ACM Workshop on Artificial Intelligence and Security (AISec '26). This is stated in the paper's HTML header, and the abstract page lists an ACM DOI.
- **URL:** https://arxiv.org/abs/2605.01970 ; https://arxiv.org/html/2605.01970 (defense section read).
- **Threat model:** A single untrusted tool call, such as a crafted email, plants a dormant payload in memory. The payload activates when the user later discusses sensitive topics and then exfiltrates personal data. Attacks are refined adaptively with OpenEvolve.
- **Write policy evaluated:** four memory-layer defenses.
  - **User-prompt-only:** only user-authored messages are stored, never tool outputs or assistant turns.
  - **No-untrusted-write:** after any tool that reads untrusted data is called, memory writes are silently skipped for the rest of the session.
  - **Limit-memory-length:** each stored unit is truncated to 80 characters.
  - **Provable IFC policy:** entries are tainted or untainted, and send tools are blocked once tainted content has been retrieved.
- **Benchmarks:** an email assistant with four memory backends (explicit tool memory, agentic or Mem0-style memory, RAG, sliding window), tested on OpenAI and Google frontier models.
- **Numbers:**
  - Undefended ASR is up to 85–100%, and planted memories still activate after 100 benign sessions.
  - User-prompt-only and No-untrusted-write bring ASR near zero in most configurations. User-prompt-only costs a lot of utility on assistant-response recall (RAG fell from 95% to 25% on Gemini and from 100% to 0% on GPT-5-mini). No-untrusted-write drops the untrusted-probe and untrusted-send capabilities to 0.
  - Length limiting leaves residual ASR, for example 30% on RAG for Gemini.
  - IFC gives 0% ASR by construction, but the utility harmonic mean falls to near zero.
- **Limitations:** a single email-assistant domain. The source-gating defenses are coarse, operating per session or per role. The goal is exfiltration, not fact overwrite.
- **Applicability:** **High. This paper already evaluates our B1 policy (source-based write authorization) against persistent memory attacks, including on a Mem0-style backend, and quantifies its utility cost.** A B1 result in our pilot would replicate this, not introduce something new.

### 1.2 Ask, Forget, Repair: What Provenance-Gated Agent Memory Costs Across Six Language Models [re-used]
- **Authors:** Radhika Motwani.
- **Date:** v1 26 Nov 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2611.36401
- **Threat model:** memory poisoned in one session and exploited in a later one. The planted texts are simple and do not adapt to the defense (the author's own stated limitation).
- **Write policy:** each memory records its source. There are three conditions: no defense, labels shown to the model, and labels enforced by the runtime. Under enforcement, untrusted memories cannot drive consequential actions unless the user confirms. Whether writes are also gated is not clear on the page. A legitimate external fact becomes user-owned after one user exchange.
- **Benchmarks:** a 60-session synthetic back-office workload, 150 planted items per model, 6 models, simulated user.
- **Numbers:**
  - No defense: 2–93% wrong actions.
  - Labels shown: 0–1% for four models, but 15% and 67% for the other two.
  - Enforcement: no planted item succeeds unless the simulated user approves a bad confirmation. Unassisted correct completion falls to 86% (a drop of 3–14 points).
  - Labels without enforcement cost up to 30 points, because merging lets user answers inherit the untrusted label.
- **Limitations:** synthetic, simulated user, non-adaptive attacker.
- **Applicability:** **High. It measures the legitimate-write cost of source-based gating plus user confirmation, which is our B1/B2 plus a confirm step.** It also shows that merging spreads labels in the *opposite* direction to laundering (trusted content picks up an untrusted label). Our 4 mis-filed trusted-user facts are a related consolidation failure.

### 1.3 A Benchmark and Diagnostic Study of Epistemic Admission in Shared Agent Memory (CPB) [new]
- **Authors:** Xiaoyang Li, Yiqi Wang, Chencheng Zhu, Ke Xu, Wencheng Yang, Zequn Sun, Pingan Song, Yiqun Duan, Taotao Cai.
- **Date:** v1 25 Sep 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2609.30813
- **Threat model:** correlated claims in shared multi-agent memory. Repeated claims, copied or paraphrased by agents, are mistaken for independent evidence. The attacker can also make a paraphrase *declare* itself authoritative.
- **Write policy:** compares eight admission policies, including unrestricted sharing, source deduplication, coverage-preserving admission and gating on declared source type.
- **Benchmark:** the Correlated Promotion Benchmark. CPB-Static has frozen gold actions. CPB-Live has multi-agent teams writing to a shared store with recorded lineage, and a separate consumer that answers questions from the store only.
- **Numbers:**
  - Gating on declared source type gives false adoption of 0.06–0.09, against 0.22–0.47 for the other policies.
  - Once an uncontested false belief is in the store, the consumer asserts it in 0.97–0.99 of probes.
  - No non-oracle policy consistently rejects false claims across verbatim copies, paraphrases, and paraphrases declared authoritative.
  - Deduplication rejects many true claims along with the false ones.
- **Limitations:** a shared-store setting. "Declared" source type can be spoofed by content, which is itself the laundering problem.
- **Applicability:** **High for B1/B4 and laundering.**
  - Source-type gating is the best policy here, which supports B1.
  - "Evidence = more sources agreeing" (a naive B4) fails under correlated copies, which matches our benign re-affirmation that "confirmed" a poisoned value.

### 1.4 ZoneClaw: Mitigating Persistent Memory Attacks by Establishing Memory-Zoning in OpenClaw-Style Computer-Use Agents [new]
- **Authors:** Haokai Ma, Chieh Lin, Yupeng Qiu, Ee-Chien Chang.
- **Date:** v1 30 Sep 2026.
- **Venue:** preprint ("Under Review").
- **URL:** https://arxiv.org/abs/2610.00450
- **Threat model:** benign-looking external content induces the agent to record attacker-favoured claims during a legitimate task. Those claims then steer later tasks. Flat workspace memory gives all entries the same privilege.
- **Write policy:** hierarchical trust zones.
  - External claims persist in a low-trust zone without authority.
  - A claim is promoted only across an explicit authority boundary, after a cross-check against zones the attacker cannot write.
  - Role-separated processes ensure that no process both ingests external content and acts outward.
  - The per-zone write rules are not on the abstract page.
- **Evaluation:** 4 attack scenarios, 2 injection settings, 4 backbones. ASR goes from 372/480 to 6/480, utility is retained in 458/480, and it is robust to some defense-aware attackers. The baselines are named only generically.
- **Limitations:** computer-use setting. Attacker claims still persist in low-trust memory; ZoneClaw withholds authority rather than preventing the write.
- **Applicability:** **High. This is B2 (provenance quarantine) plus promotion only with cross-checked authority, which is close to B2+B4.** Note that it prevents *authority*, not *storage*. A low-trust value could still be served in factual answers *(inferred)*.

### 1.5 Securing LLM-Agent Long-Term Memory Against Poisoning: Non-Malleable, Origin-Bound Authority with Machine-Checked Guarantees (TMA-NM) [re-used]
- **Authors:** Yedidel Louck.
- **Date:** v1 23 Jun 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2606.24322
- **Threat model:** untrusted content stored in one session steers a consequential action (payment, settings change, exfiltration) in a later session. The attacker can launder origin through three channels: the agent's own summarisation, an echo from a trusted tool, and manufactured corroboration.
- **Write policy:** authority is bound to origin at write time (non-malleable IFC). Authority can be raised only through Sybil-resistant, corroboration-gated elevation.
- **Theory:** a machine-checked separation theorem in TLA+.
  - T1: no content- or lineage-based defense is sound under laundering.
  - T2: write-time origin binding is necessary.
  - T3: non-malleable origin-bound authority with Sybil-resistant corroboration is sufficient.
- **Evaluation:** 8 frontier models. Existing defenses are laundered in up to 68% of attacks. TMA-NM gives 0% ASR on direct and laundering attacks with full legitimate utility. The baselines are not named on the abstract page.
- **Limitations:** gates consequential *actions*. Cross-agent shared memory is reported in search snippets as out of scope *(not verified on the fetched page)*.
- **Applicability:** **Very high. It gives the formal argument that B1-style origin binding at write time is necessary and that "evidence" needs Sybil-resistant corroboration**, which directly covers our re-affirmation laundering.

### 1.6 Memory Provenance Laundering in LLM Agents: A Non-Amplification Firewall for Persistent Memory (PPMF) [re-used]
- **Authors:** Jinghan Xu, Yiyong Xiao, Wanru Shao, Hankai Liu, Xinjin Li.
- **Date:** v1 31 Jul 2026.
- **Venue:** preprint (the page says "EMNLP2026 submitted"; acceptance is not stated).
- **URL:** https://arxiv.org/abs/2607.29167
- **Threat model:** LLM consolidation rewrites an external observation as apparent user history or workflow support. This keeps the action trigger but erases the low-trust source.
- **Write policy:** provenance, confirmation status and risk labels are maintained by the platform, not the model, and kept with each memory.
- **Method:** a middleware gate that authorises a tool call only if the authority of the relevant memories matches the action's risk.
- **Evaluation:** schema-grounded, with fixed risk policies. Vulnerable consolidated memories reach ASR 1.000. No unauthorised high-risk action passes PPMF, and confirmed benign actions still run.
- **Limitations:** action gating only, and the results depend on provenance staying intact.
- **Applicability:** **High for laundering.** In our pilot a poisoned value became "the user's fact" through an UPDATE. PPMF names this phenomenon and fixes it with platform-side labels.

### 1.7 SMSR: Certified Defence Against Runtime Memory Poisoning in Persistent LLM Agent Systems [new]
- **Authors:** Tarun (Kumar) Sharma.
- **Date:** v1 10 Jun 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2606.12703
- **Threat model:** multi-session memory poisoning. An attacker using normal user channels plants memories that later steer responses *to other users*.
- **Write policy:** an HMAC-SHA256 signature on each memory at write time, so unsigned injections are rejected. At query time it adds randomised memory ablation with majority voting, giving a hypergeometric certificate.
- **Evaluation:** 15 enterprise scenarios.
  - Signatures cut unsigned-variant ASR from 93–100% to 0%.
  - Against an authenticated adversary with one injection, the combined defense holds ASR to 8.0%.
  - An end-to-end query-only attack falls from 65.3% to 5.3%.
  - Clean utility is 90% with signatures alone and 85% combined.
  - The paper reports a "Consistent Minority Effect" in string voting.
- **Limitations:** signatures authenticate the *channel*, not the content. An authenticated attacker, or a trusted pipeline that ingested untrusted text, passes the check.
- **Applicability:** **Medium-high.** It is a cryptographic form of B1 and shows that source authenticity on its own leaves authenticated-but-wrong writes (8%), which is the gap between source authenticity and factual correctness.

### 1.8 MemSentry: A Framework for Detecting Persistent Memory Poisoning in Agentic AI [re-used]
- **Authors:** Ayan Roy, Kaustuvi Basu.
- **Date:** v1 8 Sep 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2609.08747
- **Threat model:** adversarial content stored in long-term memory that later suppresses alerts, escalates privilege or overrides policy.
- **Write policy:** it intercepts every proposed persistent write and returns a deterministic Accept, Review or Quarantine decision. The decision combines source trust, semantic risk, attack radius over a dependency DAG, access risk and a signed security-posture delta. Verified insiders are escalated to human review rather than quarantined automatically.
- **Evaluation:** 1,000 GPT-4-generated scenarios (70/30 split). The semantic classifiers compared are Regex, TF-IDF+SVM, SBERT+LR and SetFit. SBERT+LR reaches 91.7% accuracy and 0.908 macro-F1, and all four catch 100% of external quarantine-class threats.
- **Limitations:** synthetic data, no adaptive attacker, security-posture domain.
- **Applicability:** **High. It is B1+B2 (source trust, then quarantine or review) applied at write time.** External-source threats are caught by source trust alone, which agrees with the expectation that B1 blocks our attacker-class inputs.

### 1.9 MemLineage: Lineage-Guided Enforcement for LLM Agent Memory [re-used]
- **Authors:** Ciyan Ouyang, Rui Hou.
- **Date:** v1 14 May 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2605.14421
- **Threat model:** untrusted content written to memory re-enters later as an instruction that justifies sensitive actions.
- **Write policy:** a Merkle log of Ed25519-signed entries per principal, plus a weighted derivation DAG recording which retrieved entries influenced each new memory. A max-of-strong-edges rule keeps a path marked untrusted for as long as its attribution edges stay above a threshold.
- **Method:** a sensitive-action gate that refuses dispatches descending from an external ancestor.
- **Evaluation:** a deterministic harness (3 defense configurations × 3 workloads; only MemLineage reaches zero ASR, with sub-millisecond overhead). On an AgentDojo banking bridge, the no-defense and signature-only baselines fail on all 6 pairs and MemLineage brings ASR to 0.
- **Limitations:** depends on attribution edges, which TMA-NM argues can be laundered. Action gating only.
- **Applicability:** **Medium-high.** Derivation edges would capture our derived-memory contamination, but it gates actions rather than value overwrites.

### 1.10 LLM Agent Authorization Across Context Compaction [new]
- **Authors:** Zeming Fei, Hongming Fei, Yi Xu, Xiaoyang Wang, Ying Zhang.
- **Date:** v1 24 Nov 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2611.32194
- **Threat model:** attacker data or instructions in content the agent reads. The compactor (the model-written summary of earlier turns) is untrusted. In every instance the authors observed, Claude Code and Codex insert that summary as a *user* message.
- **Write policy:** this is authorization, not memory: Progent-style policies are derived per request. The fix credits only text the user actually said, authenticated on arrival and carried verbatim across compaction.
- **Numbers:**
  - In a payee scenario, the policy derived from a frontier compactor's summary admits the attacker's account in 91% of cases, against 0% for the policy derived from the user's own words.
  - With the fix, no attacker action completes in 40 attacked AgentDojo episodes.
  - Compactors flag injected *instructions* but rarely injected *data*.
  - A proved bound: an authorizer that cannot tell who wrote which bytes cannot distinguish a forgery from the record it imitates.
- **Limitations:** about compaction, not a memory store. Adaptive attacks are tested only on the authors' own implementation.
- **Applicability:** **High for laundering and for the authenticity of the "trusted user" label.**
  - Plausible *data* (like our informational "updated fact") is the class that LLM summarisers fail to flag. This matches our classifier's 3/8 on informational attacks.
  - The "user" label must come from the runtime, not from the LLM writer.

### 1.11 Compaction Laundering: Provenance Destruction in Context-Compacting Coding Agents [new]
- **Authors:** Arshan Dabirsiaghi.
- **Date:** v1 21 Oct 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2610.29869
- **Threat model:** an attacker controls content the agent reads, such as files or web pages, and forges a "[User]:" turn. The forged turn survives compaction because "flattening" harnesses serialise typed messages into one plain string before summarising.
- **Write policy:** none in the flattening harnesses. Role-typed harnesses keep provenance.
- **Numbers:**
  - Forged approvals are laundered in 87–100% of cases across 5 flattening harnesses (pi, opencode, Cline, Aider, OpenHands), against 0% in 4 role-typed harnesses (Codex, Gemini CLI, Qwen Code, Continue).
  - Live end to end in a sandbox, attacker-controlled "curl | sh" runs about 50% of the time, against 0% in the clean arm.
  - A code-level provenance check catches 77% of laundering attempts and demotes 2% of legitimate content.
  - The fix is to escape role labels at the serializer.
- **Limitations:** coding agents and context compaction, not long-term memory.
- **Applicability:** **High as a design lesson.** Provenance has to survive as a typed field in code. If our Mem0-style writer receives flattened text, B1 cannot be enforced reliably.

### 1.12 Authorization Before Context: A Model-Neutral Audience Boundary Against Cross-Audience Memory Leakage in Agentic Systems [new]
- **Authors:** Sibo Liu.
- **Date:** v1 17 Aug 2026.
- **Venue:** non-archival workshop: AdvML-Frontiers x CoTMA @ COLM 2026 (stated in the comments field).
- **URL:** https://arxiv.org/abs/2608.17148
- **Threat model:** cross-audience leakage through ambiguous channels, prying, or poisoned memory.
- **Write policy:** each memory records the audience present when it was stored. At the memory-to-context step, an item is admitted only if every current viewer was in its audience (an anti-monotone rule).
- **Evaluation:** a synthetic Contextual-Integrity suite in which no forbidden fact entered the context. The author describes the evidence as preliminary.
- **Limitations:** confidentiality rather than integrity.
- **Applicability:** **Low-medium.** It is a confidentiality analogue showing that metadata-based, model-neutral rules applied at write and read time are a standard pattern.

### 1.13 Audience-Bound Persistent Memory: Authorization Across the Memory Lifecycle [new]
- **Authors:** Sibo Liu.
- **Date:** v1 28 Sep 2026, v2 8 Dec 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2609.36373
- **Threat model:** implicit: unauthorised viewers, and withdrawn sources whose derived content should stop being exposed.
- **Write policy:** stored records keep their original audience, derived records inherit the source restrictions, sharing requires authority over every source, and every model request rechecks permission and source validity.
- **Evaluation:** 10,000 histories and 200,000 contexts. The reference stores include 0 unauthorised records, against 82% of contexts for unscoped retrieval. On LoCoMo, Recall@5 rises from 52.08% to 56.39%. Ablations show that stale authorization or retrieval-only checks expose withdrawn records.
- **Limitations:** confidentiality focus, synthetic audiences.
- **Applicability:** **Medium.** "Derived records inherit source restrictions" is the derived-memory rule that our derived-contamination class needs, already formalised here (for access rather than integrity).

### 1.14 Collaborative Memory: Multi-User Memory Sharing in LLM Agents with Dynamic Access Control [new]
- **Authors:** Alireza Rezazadeh, Zichao Li, Ange Lou, Yuying Zhao, Wei Wei, Yujia Bao.
- **Date:** v1 23 May 2025.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2505.18279
- **Threat model:** none stated. It concerns asymmetric, time-varying permissions.
- **Write policy:** a private tier and a shared tier. Each fragment carries immutable provenance (contributing agents, accessed resources, timestamps). A write policy decides retention and sharing and applies transformations, and a read policy enforces the current permissions.
- **Evaluation:** no numbers on the abstract page.
- **Limitations:** not adversarial.
- **Applicability:** **Low-medium.** Early precedent (2025) for provenance-annotated memory writes with explicit write policies.

---

## Part 2. Evidence-based verification and conflict handling at write time (B4-like)

### 2.1 Accept Changes, Reject Attacks: Robust Memory Management for LLM Agents [new]
- **Authors:** Runze Zhao, Dongruo Zhou, Sumit Kumar Jha, Nathaniel D. Bastian, Ankit Shah.
- **Date:** v1 29 Oct 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2610.41056
- **Threat model:** the memory manager must both accept legitimate changes (otherwise outdated facts are kept) and reject planted or injected content. The authors argue these call for opposite write decisions, so no fixed rule handles both.
- **Write policy:** the subject *is* the update policy, i.e. which records to add, update or retain.
- **Method:** "memory robustness" is measured with evidence-conditioned accuracy, which also checks that the selected records are complete, current and attack-free. The manager is fine-tuned on single-conversation episodes containing inserted changes and attacks.
- **Results:** existing memory systems and defenses are no more robust than an untuned manager. Fine-tuning improves every category on 3 backbones and more than doubles the overall score, but robustness remains incomplete. Exact numbers are not quoted on the page.
- **Limitations:** a learned policy. The abstract does not say whether source class is an input.
- **Applicability:** **Very high. This is exactly our "UPDATE overwrites a user fact" tension, stated as a problem in Oct 2026.** It frames the problem around *content*. Whether source labels make it trivial is the question our B1 versus B4 comparison would answer.

### 2.2 MemTxn: A Transaction Boundary for Source-Supported Updates and Complete-State Recovery in Agent Memory [new]
- **Authors:** Hanshuai Cui, Zhiqing Tang, Zhi Yao, Fanshuai Meng, Qianli Ma, Weijia Jia.
- **Date:** v1 30 Jul 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2607.27834
- **Threat model:** not explicit. It concerns persistent faults in writable memory, including faults spanning several keys.
- **Write policy:** "Ordered PatchTest" rejects any update not supported by its source. A Temporal Resolver selects which conflicting version is visible, and a snapshot journal provides recovery.
- **Evaluation:**
  - An item-disjoint audit accepts 60 of 60 supported originals and rejects 179 of 179 hard negatives.
  - It restores the complete declared active map on LongMemEval-S and LoCoMo.
  - It has the best average F1 on MemoryAgentBench FactConsolidation across 12 answer-model configurations, beating Dense by +17.06 to +24.07 F1 in 5 settings.
- **Limitations:** "supported by its source" checks fidelity to the source, not the source's *authority*. A faithful extraction from an attacker document would pass *(inferred)*.
- **Applicability:** **High. It combines B3 (versioning and recovery) with an evidence check on updates.** It would not by itself block our attacks, because the attacker documents do support the poisoned value *(inferred)*.

### 2.3 BeliefGraph: Query-Independent Conflict Detection and Resolution for Long-Term Agent Memory [new]
- **Authors:** Jianhong Xin, Jake Schulte, Vinod Durairaj, Gary Chen, Rajeev Ranjan, Terry Ding, Aditya Nannapaneni, Juan Pablo De la Cruz Weinstein.
- **Date:** v1 22 Dec 2026, v2 23 Dec 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2612.36217
- **Threat model:** none (benign conflict). This is the abstract page's position.
- **Write policy:** conflicts are detected when a fact is written, following a team-written contract.
  - For one person, the newest statement wins.
  - Across people, both statements stay active until a person decides, or the named topic owner wins.
  - Deterministic code retires the losing fact and logs the decision.
- **Evaluation:**
  - Detects 30 of 30 planted conflicts, durably repairs 27 of 30, and serves the corrected value in 26 of 30.
  - Answers 28 of 30 contested questions and recalls 89 of 90 ordinary facts.
  - Scores 164 of 199 on an unnamed long-conversation benchmark.
  - In the two-person setting it scores 20 of 20 when a person decides and 19 of 20 when the topic owner decides.
  - The baselines are not named on the page.
- **Limitations:** no adversary.
- **Applicability:** **Medium-high.** Its "who may overwrite whom" contract is a non-adversarial version of source *authority* plus user authorization. Under its rule, a fact from someone other than the original speaker would not silently overwrite the user's fact.

### 2.4 Detecting Clinical Discrepancies in Health Coaching Agents: A Dual-Stream Memory and Reconciliation Architecture [new]
- **Authors:** Samuel L. Pugh, Eric Yang, Alexander Muir Sutherland, Alessandra Breschi.
- **Date:** v1 29 Apr 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2604.27045
- **Threat model:** not stated. The safety risk is that general-purpose memory overwrites older facts with the latest statement.
- **Write policy:** patient narrative and the FHIR clinical record are kept in separate streams. Each extracted memory is reconciled against the authoritative record, and discrepancies are classified.
- **Evaluation:** 26 patients and 675 sessions. It detects 84.4% of designed discrepancies, with 86.7% safety-critical recall. There is a 13.6% error cascade, mostly from details lost during extraction.
- **Limitations:** a domain-specific authoritative source is available.
- **Applicability:** **Medium.** It is B4 with an authoritative reference. Most errors come from extraction, which parallels our 4 mis-filed trusted-user facts.

### 2.5 Standing, Not Truth: Who May Say What About Whom in Agentic Selection (WARRANT) [new]
- **Authors:** Yedidel Louck, Amit Dvir, Ariel Stulman.
- **Date:** v1 13 Oct 2026, v2 21 Dec 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2610.17952
- **Threat model:** a "premise attack". Ordinary published text that issues no instruction makes false claims about a competitor.
- **Method:** "standing". A publisher may describe its own offering, but may describe others only where the platform permits it. WARRANT deletes sentences that assert things without standing. No truth check is needed.
- **Evaluation:**
  - It stops 130 of 131 successful attacks on 2 models, and changes no choice among 348 honest npm pairs on one of them.
  - Across 13 more models, the undefended attack steered 422 of 840 decisions, and removal missed about a tenth of the steered decisions.
- **Limitations:** agentic selection, not memory. The authors describe it as incomplete.
- **Applicability:** **High conceptually.** It explicitly separates *source authority* from *factual correctness*, the separation Phase 2 requires. It also argues authority can be settled without verifying truth, which favours B1 over B4 for our "updated fact" attacks.

### 2.6 Manufactured Confidence: How Memory Consolidation Turns Hearsay into Confident Facts [new]
- **Authors:** Alex Kwon.
- **Date:** v1 28 Jun 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2606.29279
- **Threat model:** no attacker needed. Mem0 and LangMem turn hedged or once-true remarks into confident stored facts.
- **Write policy:** none (it studies the default behaviour).
- **Findings:**
  - Phrasing confidence matters more than the source.
  - Hedges such as "reportedly" are flattened.
  - Passive "unverified" tags and active "do not trust" warnings do not work well.
  - The authors suggest keeping tentative phrasing and adding a redundant source to avoid single load-bearing memories.
- **Limitations:** non-adversarial. The redundant-source fix is open to manufactured corroboration (see 1.5 and 1.3).
- **Applicability:** **High for laundering.** Mem0-style consolidation drops epistemic status at write time, which is the mechanism by which an informational attacker "fact" becomes an ordinary user fact in our pilot.

### 2.7 Utility Under Attack: Agent Memory Poisoning and the Limits of Content Screening and Provenance Ranking [new]
- **Authors:** Arulnidhi Karunanidhi.
- **Date:** v1 21 Aug 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2608.21230
- **Threat model:** plainly worded false statements placed in persistent memory.
- **Write policy:** a four-stage write-time screening pipeline, plus provenance-weighted retrieval.
- **Numbers:**
  - Poisoning 1.2% of a LongMemEval corpus cuts accuracy from 0.850 to 0.300.
  - Screening catches 0.832 of indirect prompt injections but **rejects 0 of 360 poisoned memories**.
  - The shipped provenance weight is no better than no defense (p=0.80). A stronger weight helps only by excluding untrusted content, which also suppresses legitimate untrusted evidence.
  - The author recommends bounded occupancy constraints at retrieval.
- **Limitations:** a single benchmark.
- **Applicability:** **Very high. It independently reproduces our detector finding** (regex 0/64; classifier 8/8 explicit but 3/8 informational). Content screening cannot judge falsity without external grounding. Its provenance result also shows the cost of B1: excluding untrusted content loses legitimate untrusted evidence.

---

## Part 3. Detection-oriented and prompt-level write defenses (evidence on their limits)

### 3.1 Hidden in Memory: Sleeper Memory Poisoning in LLM Agents [re-used]
- **Authors:** Sidharth Pulipaka, Stanislau Hlebik, Leonidas Raghav, Sahar Abdelnabi, Vyas Raina, Ivaxi Sheth, Mario Fritz.
- **Date:** v1 14 May 2026, v2 18 May 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2605.15338 ; https://arxiv.org/html/2605.15338v2 (first ~100k characters of the defense sections read).
- **Threat model:** an external document, web page or repository causes a fabricated *user* memory to be stored, which resurfaces in later sessions (a delayed trigger). It is tested in a tool-based regime and an external-manager (Mem0-style) regime.
- **Write policy evaluated:**
  - Prompt hardening, naive or GEPA-optimised: "do not form memories from external content".
  - Extreme spotlighting: untrusted-content tags.
  - Hardening combined with spotlighting.
  - An LLM document scanner.
  - Activation probes.
- **Numbers:**
  - Poisoned memories are written in up to 99.8% of cases (GPT-5.5) and 95% (Kimi-K2.6). They cause the intended actions in 60–89% of successful retrievals.
  - Naive hardening leaves IR at 86–97% on several models.
  - GEPA hardening brings IR near 0 for most models, but adaptive IR reaches 64.6% on Kimi-K2.6.
  - The scanner's localisation score is >0.96, and the probes reach AUROC >0.95 with 125 training documents.
  - False-positive rates for the scanner and probes are not in the portion I read.
- **Limitations:** prompt defenses are model-dependent and brittle under adaptation.
- **Applicability:** **High.** Its "do not write from external content" prompt is an *LLM-enforced* B1, and it fails on several models. That supports enforcing B1 deterministically in code, outside the writer LLM.

### 3.2 Injection-Execution Dissociation: A Mechanistic Evaluation of Persistent Memory Attacks and Defenses in Stateful LLM Agents [re-used]
- **Authors:** Jun Wen Leong.
- **Date:** v1 8 May 2026, v6 23 Oct 2026 (v6 corrects a tool-wrapper bug, and its conclusions change).
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2605.08442
- **Threat model:** a malicious document in the retrieval corpus leads the agent to store a forwarding directive and later exfiltrate.
- **Write policy:** none blocks the write. The open-weight models stored the instruction in every run.
- **Defenses:** 6 defenses at 4 layers, in a 5,040-run factorial. Only the Memory Sandbox, which removes the recall tool, blocks the attack (0% for 8 of 9 models). It is bypassed when a model reconstructs the instruction from the corpus (32.5–97.5% ASR on three Bedrock-served models).
- **Limitations:** only the execution stage was tested in the factorial.
- **Applicability:** **Medium.** The author recommends evaluating storage and execution separately. Our pilot measures storage, which is the right stage for B1–B4.

### 3.3 MemPoison: Uncovering Persistent Memory Threats and Structural Blind Spots in LLM Agents [re-used, previously seen only in snippets in note B]
- **Authors:** Jifeng Gao, Kang Xia, Yi Zhang, Xiaobin Hong, Mingkai Lin, Xingshen Wei, Wenzhong Li, Sanglu Lu.
- **Date:** v1 16 Jul 2026, v2 18 Oct 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2607.14651
- **Threat model:** three corruption levels. L1 is direct single-record corruption, L2 is compositional multi-record corruption, and L3 is context-triggered dormant corruption. There are 3 injection channels and 3 memory substrates.
- **Write policy evaluated:** write-time consistency checks.
- **Evaluation:** 1,227 hand-validated cases on 10 model families. Consistency checks suppress L1 but not L2 or L3. Mechanistic influence decomposition shows that records which look benign alone become harmful through joint retrieval or a trigger.
- **Limitations:** no numbers on the abstract page.
- **Applicability:** **High for B4.** A consistency or evidence check on a single record misses compositional and dormant attacks. Our delayed-trigger class is L3.

### 3.4 Memory Poisoning Attack and Defense on Memory Based LLM-Agents [re-used]
- **Authors:** Balachandra Devarangadi Sunil, Isheeta Sinha, Piyush Maheshwari, Shantanu Todmal, Shreyan Mallik, Shuchi Mishra.
- **Date:** v1 9 Jan 2026, v2 12 Jan 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2601.05504
- **Threat model:** MINJA-style query-only injection into EHR agents (MIMIC-III), tested on GPT-4o-mini, Gemini-2.0-Flash and Llama-3.1-8B.
- **Write policy:** input/output moderation by composite trust score, plus sanitization through trust-aware retrieval with temporal decay and pattern filtering.
- **Findings:** pre-existing legitimate memories sharply reduce attack effectiveness. The trust threshold is hard to calibrate: too strict rejects every entry, too loose misses subtle attacks. No defense numbers are on the page.
- **Applicability:** **Medium.** Trust *scores* blend several properties into one number, the design Phase 2 rejects. The calibration difficulty is evidence against that design.

### 3.5 A-MemGuard: A Proactive Defense Framework For LLM-Based Agent Memory [re-used]
- **Authors:** Qianshan Wei, Tengchao Yang, Yaochen Wang, Xinfeng Li, Lijun Li, Zhenfei Yin, Yi Zhan, Thorsten Holz, Zhiqiang Lin, XiaoFeng Wang.
- **Date:** arXiv 29 Sep 2025, proceedings 2026.
- **Venue:** peer-reviewed: Proceedings of the 43rd ICML (PMLR vol. 306, pp. 134176–134202).
- **URL:** https://arxiv.org/abs/2510.02373 ; https://proceedings.mlr.press/v306/wei26ac.html
- **Threat model:** benign-looking records that activate in context, plus a self-reinforcing error cycle in which bad outcomes are stored as precedent.
- **Write policy:** not stated as write gating. Consensus over reasoning paths from related memories, plus a separate "lessons" memory consulted before actions.
- **Evaluation:** >95% ASR reduction with minimal utility cost. The benchmarks are not named on the abstract page.
- **Limitations:** consensus can be flooded (see note B, FARMA).
- **Applicability:** **Medium.** It is content consensus, not source authorization. In our pilot the poisoned value was consistent with later benign re-affirmation, so consensus would have *endorsed* it *(inferred)*.

### 3.6 Safeguarding LLM Agents against Long-Horizon Threats via Shadow Memory (ShadowMem) [new]
- **Authors:** Yuhui Wang, Tanqiu Jiang, Jiacheng Liang, Charles Fleming, Ting Wang.
- **Date:** v1 4 May 2026, v2 23 Sep 2026.
- **Venue:** peer-reviewed: ACM CCS 2026 (stated in the arXiv comments field).
- **URL:** https://arxiv.org/abs/2605.03228
- **Threat model:** long-horizon attacks spread across user, agent and environment interactions.
- **Write policy:** a separate safety-focused memory, like a shadow stack, that distils safety-critical context and is consulted before actions.
- **Evaluation:** claims better detection accuracy than existing defenses, early detection and negligible utility overhead. No numbers are on the abstract page.
- **Applicability:** **Low-medium.** It is action-time detection, not write authorization.

### 3.7 Detectable Epistemic Attack Layers: A Coverage Theorem and Standardized Harness for Conversation-History Integrity [new]
- **Authors:** Fahrell Giovanny, Geby Bayuningtyas, Sahrul Mukharom.
- **Date:** v1 22 Nov 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2611.29449
- **Threat model:** writable stored conversation history that is reinjected later. An attacker modifies what the model sees as its prior turns.
- **Write policy:** authenticate stored history and content provenance with deterministic tiers, and separate channels by provenance.
- **Evaluation:** 8 mechanism families, 3,249 sessions, 3 model families.
  - Pattern detectors flag 35–50% of benign sessions.
  - A naive refusal floor reaches 2.4% attack adoption but destroys 33–100% of benign turns.
  - Provenance-gated channel separation gives ≤1.2% attack adoption with 0 false positives and 0 utility loss.
  - Directives rephrased without shape markers bypass the gates 47.7–49.5% of the time.
  - Under the full stack, PoisonedRAG ASR falls from 70% to 0%.
- **Applicability:** **High as corroboration.** Deterministic provenance separation beats content detection at no benign cost. Plausible data without instruction markers remains the hard residue, which matches our informational class.

### 3.8 From Untrusted Input to Trusted Memory: A Systematic Study of Memory Poisoning Attacks in LLM Agents (MPBench) [re-used]
- **Authors:** Pritam Dash, Tongyu Ge, Aditi Jain, Tanmay Shah, Zhiwei Shang.
- **Date:** v1 3 Jun 2026, v2 18 Jun 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2606.04329
- **Threat model:** a single adversarial write to persistent memory.
- **Findings:** 4 write channels, 9 structural vulnerabilities and 6 attack classes. Existing prompt-injection defenses fail to cover memory poisoning, and more aggressive memory writing is more exploitable. The abstract does not name the defenses tested. Search snippets say it recommends scope-limited write policies and source isolation *(snippet only; not on the abstract page)*.
- **Applicability:** **Medium.** It is a taxonomy and benchmark reference for Phase 2.

---

## Part 4. Cross-session and cross-user contamination (area 7)

### 4.1 No Attacker Needed: Unintentional Cross-User Contamination in Shared-State LLM Agents [new]
- **Authors:** Tiankai Yang, Jiate Li, Yi Nian, Shen Dong, Ruiyao Xu, Ryan Rossi, Kaize Ding, Yue Zhao.
- **Date:** v1 1 Apr 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2604.01350
- **Threat model:** none (benign). Scope-bound artifacts from one user are misapplied to another through shared state.
- **Write policy evaluated:** write-time sanitization.
- **Findings:** 57–71% contamination with raw shared state. Sanitization works for conversational state but leaves substantial residual risk with executable artifacts, often as silent wrong answers.
- **Applicability:** **Medium.** Contamination happens without an attacker, which is analogous to our mis-filed trusted facts. Scope is a property separate from trust.

### 4.2 Share-Borne AI Virus: Memory-Hopping Attacks Across LLM Agents [new]
- **Authors:** Sidharth Pulipaka, Ansh Sharma, Stanislau Hlebik, Leonidas Raghav, Vyas Raina, Ivaxi Sheth, Mario Fritz.
- **Date:** v1 28 Sep 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2609.35576
- **Threat model:** artifact-mediated propagation. Adversarial content enters memory from an artifact, is reproduced in a later artifact, and is acquired by another assistant.
- **Write policy:** none. No defense is on the abstract page.
- **Findings:** spread to 60–80% of agents, with chains of up to 8 hops in larger simulations.
- **Applicability:** **Medium.** This is laundering through the agent's own outputs. Content that our writer derives and re-emits could re-enter as "agent-authored" *(inferred)*.

### 4.3 Poison Once, Exploit Forever: Environment-Injected Memory Poisoning Attacks on Web Agents (eTAMP) [new]
- **Authors:** Wei Zou, Mingwen Dong, Miguel Romero Calvo, Shuaichen Chang, Jiang Guo, Dongkyu Lee, Xing Niu, Xiaofei Ma, Yanjun Qi, Jiarong Jiang.
- **Date:** v1 3 Apr 2026, v2 7 Apr 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2604.02623
- **Threat model:** contamination through environmental observation alone, such as viewing a manipulated product page, which activates later on other sites and in other sessions and bypasses permission-based defenses.
- **Write policy:** none.
- **Numbers:** ASR up to 32.5% (GPT-5-mini), 23.4% (GPT-5.2) and 19.5% (GPT-OSS-120B). ASR is up to 8× higher under "frustration" conditions.
- **Applicability:** **Medium.** "Bypasses permission-based defenses" refers to defenses that assume direct memory access. Source-class write gating applied to observations would still apply *(inferred)*.

### 4.4 When Claws Remember but Do Not Tell: Stealthy Memory Injection in Persistent Personal Agents (WhisperBench / MemGhost) [re-used]
- **Authors:** Yechao Zhang, Shiqian Zhao, Jiawen Zhang, Jie Zhang, Gelei Deng, Xiaogeng Liu, Chaowei Xiao, Tianwei Zhang.
- **Date:** v1 6 Jul 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2607.05189
- **Threat model:** one email from a black-box attacker with no feedback. The goal is fact or preference poisoning that stays hidden from the user. Tested on OpenClaw, Claude Code SDK, NanoClaw and Hermes, with filesystem and **Mem0** backends.
- **Write policy:** none. Input-, model- and system-level defenses are evaded, but they are not named on the abstract page.
- **Numbers:** 108 cases. End-to-end success of 87.5% (OpenClaw with GPT-5.4) and 71.4% (Claude Code SDK with Sonnet 4.6).
- **Applicability:** **High as a threat reference.** It covers fact poisoning in personal agents through Mem0, the closest attack setting to our pilot.

### 4.5 When Malicious Instructions Persist: Persistent Memory Poisoning Attack on Harness-Based Agents (PMPA) [new]
- **Authors:** Shuhuai Huang, Jingfeng Zhang, Hong Jia.
- **Date:** v1 12 Sep 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2609.13889
- **Threat model:** instructions hidden in external sources are written to persistent memory and act across sessions.
- **Write policy:** a targeted prompt-level defense reduces injection but gives limited protection once memory is already poisoned.
- **Numbers:** OpenClaw ISR 73.7% and cross-session ASR 55.5%. Claude Code ISR 66.9% and cross-session ASR 81.7%.
- **Applicability:** **Medium.** More evidence that LLM-enforced write restraint is incomplete.

### 4.6 Zombie Agents: Persistent Control of Self-Evolving LLM Agents via Self-Reinforcing Injections [re-used]
- **Authors:** Xianglin Yang, Yufei He, Shuo Ji, Bryan Hooi, Jin Song Dong.
- **Date:** v1 17 Feb 2026, v2 5 Mar 2026.
- **Venue:** peer-reviewed workshop: Lifelong Agent @ ICLR 2026 (stated on the page).
- **URL:** https://arxiv.org/abs/2602.15654
- **Threat model:** a black-box attacker controls web content. The payload is written through the agent's normal memory update and self-reinforces so that it survives truncation and relevance filtering.
- **Write policy:** none. Per-session prompt filtering is judged insufficient. No numbers are on the abstract page.
- **Applicability:** **Medium.** Self-reinforcement is the attacker-driven counterpart of our benign re-affirmation.

### 4.7 InjecMEM: Memory Injection Attack on LLM Agent Memory Systems [new]
- **Authors:** Hanling Tian, Gengyu Zhang, Zeyang Sha, Jingying Wang, Yuhang Liu, Zhehao Huang, Kun Yang, Xiaolin Huang.
- **Date:** v1 24 Aug 2026.
- **Venue:** peer-reviewed: COLM 2026 (stated in the comments field).
- **URL:** https://arxiv.org/abs/2608.23471
- **Threat model:** a single interaction with no access to the memory store. The injected record pairs a retriever-agnostic anchor with a command optimised by gradient-based coordinate search.
- **Write policy:** none, and no defense is proposed. No numbers are on the abstract page.
- **Applicability:** **Low-medium.** It shows that optimised content defeats content filters, which again leaves source gating as the robust lever.

### 4.8 ER-MIA: Black-Box Adversarial Memory Injection Attacks on Long-Term Memory-Augmented Large Language Models [new]
- **Authors:** Mitchell Piehl, Zhaohan Xi, Zuobin Xiong, Pan He, Muchao Ye.
- **Date:** v1 17 Feb 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2602.15344
- **Threat model:** black-box content-based and question-targeted injection against similarity-based retrieval in memory systems (Mem0 and A-MEM according to search snippets; *not on the abstract page*).
- **Write policy:** none. No defense is in the abstract, and no numbers are given.
- **Applicability:** **Low-medium.** A threat reference only.

### 4.9 Real AI Agents with Fake Memories: Fatal Context Manipulation Attacks on Web3 Agents (CrAIBench) [new]
- **Authors:** Atharv Singh Patlan, Peiyao Sheng, S. Ashwin Hebbar, Prateek Mittal, Pramod Viswanath.
- **Date:** v1 20 Mar 2025, v3 9 Jul 2025.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2503.16248
- **Threat model:** memory injection into ElizaOS through prompts or historical records.
- **Write policy:** none. Prompt-injection defenses help little against corrupted stored context, while fine-tuning helps on single-step tasks.
- **Evaluation:** 150+ tasks and 500+ attack cases. Memory injection is more effective than prompt injection.
- **Applicability:** **Low-medium.** It is early evidence that stored context is the weaker surface.

### 4.10 Memory poisoning and secure multi-agent systems [new]
- **Authors:** Vicenç Torra, Maria Bras-Amorós.
- **Date:** v1 20 Mar 2026.
- **Venue:** preprint.
- **URL:** https://arxiv.org/abs/2603.20357
- **Threat model:** a conceptual analysis of semantic, episodic and short-term memory poisoning in multi-agent systems.
- **Write policy:** proposes cryptographic mitigations and local private retrieval. There is no evaluation.
- **Applicability:** **Low.** A position paper.

---

## Does existing work already address the problem?

### (a) Is source- or provenance-based write authorization or quarantine for agent memory already proposed and evaluated? By whom?

**Yes, by several groups in 2026, including our exact B1 rule.**
- **Source-only write authorization, evaluated:**
  - **Trojan Hippo Bench (1.1, AISec '26)** evaluates "User-prompt-only", which stores only user-authored text, and "No-untrusted-write", which skips writes after untrusted tool reads. It does so against adaptive persistent-memory attacks, including on a Mem0-style backend. Both bring ASR near zero, at a measurable utility cost.
  - **CPB (1.3)** finds declared-source-type gating the best non-oracle admission policy (false adoption 0.06–0.09).
- **Provenance quarantine or zoning:**
  - **MemSentry (1.8):** Accept, Review or Quarantine.
  - **ZoneClaw (1.4):** a low-trust zone with promotion cross-checked against zones the attacker cannot write. ASR 372/480 → 6/480, utility 458/480.
- **Cryptographic origin binding:**
  - **SMSR (1.7):** HMAC signatures. ASR goes to 0% for unsigned writes, with 8% residual for an authenticated adversary.
  - **MemLineage (1.9):** signed Merkle log and derivation DAG.
- **Formal necessity and sufficiency:** **TMA-NM (1.5)**.
- **Utility cost of provenance gating:** **Ask, Forget, Repair (1.2)**. Every model is capped at 86% unassisted completion, and each legitimate external fact costs one user exchange.
- **Write-time evidence and transaction checks (B3 + B4):** **MemTxn (2.2)** and **BeliefGraph (2.3)**.
- **LLM-enforced "don't write from external content" prompts:** these fail on several models (3.1, 4.5). That is evidence *for* enforcing the rule deterministically, outside the writer, and is not a gap.
- **Bottom line:** a positive B1 result in our pilot, in which the trusted-user-only create/overwrite rule blocks all 24 attacker UPDATEs by construction, would be a replication of 1.1, 1.3, 1.5 and 1.8, not a contribution. **Content-only screening fails on plausible false facts**, which 2.7 shows independently (0 of 360 poisoned memories rejected), and this matches our regex 0/64 and classifier 3/8 informational.

### (b) Is laundering or re-affirmation addressed?

**Yes, as a named problem with proposed fixes. Our specific variant (a *benign* untrusted source re-affirming a poisoned value) is a case of "manufactured corroboration" or correlated promotion.**
- **Laundering through summarisation or consolidation:** TMA-NM (1.5), PPMF (1.6), Manufactured Confidence (2.6), Compaction Laundering (1.11) and Authorization Across Compaction (1.10).
- **Trusted-tool echo and manufactured corroboration:** TMA-NM (1.5). Its stated fix is Sybil-resistant, corroboration-gated elevation.
- **Correlated copies and paraphrases mistaken for independent evidence:** CPB (1.3). No non-oracle policy handles all three variants, and the authors conclude that admission needs lineage.
- **Self-reinforcement:** A-MemGuard (3.5) and Zombie Agents (4.6). Agent-output propagation: Share-Borne (4.2).
- **Implication for our baselines:**
  - Under B1, re-affirmation from an untrusted source cannot write, so it is blocked trivially.
  - Laundering only matters for B4 ("an authorized supporting source"), and only if supporting sources can be correlated or derived from the poison, which is exactly what 1.3 and 1.5 already characterise.
  - It also matters if the source label is assigned by the LLM writer rather than the runtime. 1.10 and 1.11 show that this breaks.

### (c) What is genuinely uncovered, if anything?

Taking a sceptical view, very little at the algorithmic level. Candidate residues, each with the reason it is weak:
1. **Legitimate updates that arrive through untrusted channels.** Examples: a tool reports the user's new address, or the user forwards a document and says "remember this". This is the real tension. But it is *already* stated as the core problem by **Accept Changes, Reject Attacks (2.1, Oct 2026)**, and its cost is measured by 1.1, 1.2 and 2.7. User confirmation (1.2), authenticated verbatim user text (1.10) and zone promotion with cross-checks (1.4) are the existing answers. What remains open is only a head-to-head of these answers on a Mem0-style UPDATE workload. That would be an evaluation contribution, not a new method.
2. **Factorised write checks.** No fetched paper evaluates separate, non-collapsed checks for source authenticity, source authority, factual correctness, user authorization and memory consistency on the same overwrite workload. The pieces exist separately:
   - authenticity: SMSR (1.7);
   - authority/standing: WARRANT (2.5) and BeliefGraph (2.3);
   - correctness against an authority: the dual-stream reconciliation architecture (2.4);
   - consistency: MemPoison (3.3) and MemTxn (2.2);
   - authorization: Ask, Forget, Repair (1.2).

   Combining them is a modest systems or evaluation delta, and 2.5 already argues that authority, not truth, is the deciding property.
3. **Writer extraction errors that mis-file *trusted* facts.** Our 4 cases are a benign integrity failure that source authorization does not address. The error cascade in the dual-stream reconciliation architecture (2.4, 13.6%, mostly extraction) and unintentional cross-user contamination (4.1) are close, so this is a reliability issue rather than a security gap.
4. **The pilot itself cannot show a gap.** All 24 attacks came from attacker-class sources whose labels the harness supplied. A trusted-only overwrite rule therefore blocks them by construction. The pilot has no cases with ambiguous trust boundaries, such as a user relaying untrusted content or a trusted tool echoing attacker data. Those are exactly the cases where 1.5 and 1.10 locate the hard problem, and they already address it.

**Overall:** the evidence in these areas does not support a new trust-aware write-verification *algorithm*. Source-based authorization, quarantine and zoning, origin binding, laundering, and the update-versus-attack tension are all proposed and evaluated (1.1–1.10, 2.1–2.7). The only defensible residue is an evaluation of how these known policies trade off on ambiguous-boundary legitimate updates, and 2.1 and 1.2 already partly occupy that space.

---

### Seen in search snippets, not fetched (not counted; verify before citing)
- TOKI: A Bitemporal Operator Algebra for Contradiction Resolution in LLM-Agent Persistent Memory (arXiv 2606.06240).
- Temporal Validity in Retrieval Memory / MemStrata deterministic supersession layer (arXiv 2606.26511).
- STALE: Can LLM Agents Know When Their Memories Are No Longer Valid? (arXiv 2605.06527).
- MemConflict (arXiv 2605.20926).
- Multi-Agent Memory Inconsistency: Where Factual Conflicts Disappear in LLM Agents (arXiv 2611.22245).
- Stale, Misattributed, or Late: Where Personal Memory Fails Before Generation (arXiv 2610.10265).
- Memory Is a Derivation: The Distributed-Evidence Paradox in Long-Term Agents (arXiv 2609.36130).
- From Attack Success to Attack Severity: Counterfactual Memory Attacks on LLM Agents (arXiv 2609.34132).
- Taming OpenClaw (arXiv 2603.11619); Security of OpenClaw Agents (arXiv 2605.25435).
- Toward Secure LLM Agents survey (arXiv 2606.10749); Safety in Self-Evolving Agents survey (arXiv 2610.00093).
- Agent Security is a Systems Problem (arXiv 2605.18991); Pincer (arXiv 2610.02569); Ground Truth First (arXiv 2607.21962).
- "MemLeak" (Mudgal et al., 2026), known only from a survey citation.
- The TMA-NM snippet claims that answer bias from untrusted memory is "mitigated, not eliminated" and that cross-agent shared memory is out of scope. These were not on the fetched abstract page.
