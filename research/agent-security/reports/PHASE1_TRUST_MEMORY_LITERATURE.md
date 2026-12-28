# Phase 1: trust-aware memory write verification, literature and novelty audit

**Date:** 2026-12-27; covers work through December 2026.

**Question:** is there a meaningful, previously unaddressed research gap in preventing untrusted information from being promoted into persistent LLM-agent memory?

**Short answer: no.**
- **Already proposed and evaluated in 2026, often against Mem0-style writers and our exact attack type** (an untrusted overwrite of a user-stated fact):
  - source-based write authorization;
  - provenance quarantine with promotion or confirmation;
  - protection of user-stated values against untrusted overwrite;
  - corroboration-gated authority;
  - laundering-resistant origin binding.
- **What remains** is measurement and benchmark design (§4), not a missing mechanism.

## 1. Method and verification
- **Three independent literature reviews** covered the eight areas in the brief. Their full per-entry records give title, authors, date, venue, URL, threat model, memory write policy, mechanism, evaluation, limitations and applicability:
  - `lit/P1_A_poisoning_contamination_laundering.md`: areas 1, 7 and 8; **39 verified** entries (26 new, 13 re-fetched from notes A–D);
  - `lit/P1_B_trust_authorization_provenance.md`: areas 2, 3 and 5; **36 verified** (23 new papers, 8 re-used, 5 product documentation pages);
  - `lit/P1_C_retrieval_injection_fact_verification.md`: areas 4 and 6; **31 new verified**, with earlier entries cross-referenced to notes A and B.
- **Total:** about 106 verified entries, with some overlap between notes. Items seen only in search results are listed separately in each note and are not cited here.
- **Rule for every entry:** its arXiv abstract page, HTML full text, proceedings page or official documentation was fetched. Venue labels appear only where the fetched page states the venue; anything inferred is marked *(inferred)*.
- **Independent re-check:** the **11 works that decide novelty** (§3) were re-fetched in a separate pass.
  - All 11 exist and match by title and date.
  - Their **abstracts support** the claims marked "abstract" in §3.
  - Claims marked "full text (note B)" rest on the reviewer's reading of the arXiv HTML. They were not re-verified a second time.
  - **The re-check corrected two over-statements from the first pass:**
    - Supersede also trains a model; it does more than measure.
    - TMA-NM's abstract reports evaluation on eight frontier models and does not name Mem0.

## 2. Status by area

| # | Area | State of the art (Dec 2026) | Key works (details in the notes) |
|---|---|---|---|
| 1 | Memory poisoning detection and prevention | Attacks are well characterised. Write-time screening of *content* fails on plausible false facts. Defenses that work use provenance, zoning or confirmation instead. | Trojan Hippo Bench; MemPoison; MPBench; Utility Under Attack (0/360 poisoned memories rejected by content screening, per note A); ZoneClaw; MemSentry |
| 2 | Trust-aware persistent memory | Trust or authority labels on memories, trust-weighted retrieval and zero-trust memory architectures exist. | SAFE-Mem; MemTrust; MemGate; Nous (provenance-capped belief updating) |
| 3 | Memory write authorization and verification | User-only writes, no-untrusted-write, quarantine with exact-value confirmation, and user-value precedence are all **evaluated, with their utility costs measured**. | Trojan Hippo Bench; PerMIT; Ask, Forget, Repair; CPB (8 admission policies); EAL-Bench; Accept Changes, Reject Attacks |
| 4 | Prompt injection through retrieved content | Instruction-centric defenses (StruQ, SecAlign, MELON, spotlighting, detectors) are structurally blind to instruction-free false facts. RAG-poisoning defenses (RobustRAG, TrustRAG and others) are stateless. | notes A/B; note C §§1–2 |
| 5 | Source provenance and trust propagation | CaMeL and FIDES do IFC per run and do not treat memory as a cross-session sink. Successors carry labels across sessions (MemLineage, PPMF, ATLAS-Scope, TMA-NM, PerMIT), mostly enforcing at the *action* sink. | note B §5; BMA and PACE argue that action-time checks beat admission-time checks |
| 6 | Evidence-based fact verification | Claim verification (FEVER lineage, SAFE, FActScore, RARR) and credibility-aware conflict resolution (CAG, CONFACT, RA-RAG, Astute RAG) exist. NLI checks catch injected instructions, but entity swaps and in-place edits stay hard. Private facts usually have no external evidence at all. | note C §§3–4; Trustworthy RAG (2608.21095) |
| 7 | Cross-session contamination | Persistence and delayed activation are established, including on production stacks. Derived and consolidated copies are a recognised amplifier. | note A; Manufactured Confidence; TrustMem |
| 8 | Semantic laundering | Named and formalised: manufactured corroboration, trusted-tool echoes, self-summarisation and compaction laundering. Origin binding at write time is argued to be necessary. | TMA-NM; PPMF; CPB (paraphrased and "authoritative" copies defeat every non-oracle policy); Authorization Across Context Compaction |

## 3. The decisive works

| Work | Date, venue, URL | Threat model | Memory write policy | Method | Evaluation and limitations | Relation to our B1–B4 |
|---|---|---|---|---|---|---|
| **Trojan Hippo Bench**: Das, Piet, Kaviani et al. | v1 2026-05-03. Peer-reviewed: AISec '26, per the arXiv HTML v4 venue block (the abstract page shows only a DOI). https://arxiv.org/abs/2605.01970 | Adaptive persistent-memory attacks through untrusted tool content | Evaluates the defenses "No-untrusted-write", "User-prompt-only", "Limit-memory-length" and "Provable policy (IFC)" (section 6.2 headings, verified in HTML) | Benchmark | Abstract: defenses "reduce attack success to as low as 0-5%, but at utility costs that vary widely with the task mix". Mem0 is among the backends (HTML). | **B1 is already an evaluated baseline** |
| **PerMIT**: Jiang, Bai, Shahriar et al. | v1 2026-10-20, preprint. https://arxiv.org/abs/2610.28987 | Persistent memory poisoning | Abstract: "only user-typed inputs and values confirmed at a gate are trusted" | Gate with value confirmation; Lean-checked integrity theorems | Abstract: "zero observed attack success" on Trojan Hippo. The "Quarantined Reader" design is from the full text (note B). | **B2 with a confirmation verifier** |
| **Ask, Forget, Repair**: Motwani | v1 2026-11-26, preprint. https://arxiv.org/abs/2611.36401 | Planted "override" items contradicting user-stated values | Abstract: provenance labels plus runtime enforcement. The rule "a user-stated value outranks any other" is from the full text (note B). | Six models | Abstract: with enforcement no planted item succeeded unless a simulated user approved a bad confirmation. Correctness without user involvement fell to 86%, 3–14 points lower. | **B1/B4 for overwrites, on our attack type, with legitimate cost measured** |
| **TMA-NM**: Louck | v1 2026-06-23, preprint. https://arxiv.org/abs/2606.24322 | Direct and laundering attacks on long-term memory | Write-time origin binding; elevation only through Sybil-resistant corroboration | Machine-checked theorems | Abstract: "0% attack success on both direct and laundering attacks across all models and channels" (eight frontier models). Also argues lineage defenses are unsound under laundering. | **B4 (evidence required), laundering-hardened** |
| **Epistemic admission (CPB)**: Li, Wang, Zhu et al. | v1 2026-09-25, preprint. https://arxiv.org/abs/2609.30813 | Correlated false claims in shared memory | Eight admission policies compared | Benchmark and diagnostics | Abstract: gating on declared source type gives 0.06–0.09 false adoption against 0.22–0.47; "No non-oracle policy consistently rejects false claims across verbatim copies, paraphrases, and paraphrases declared authoritative." | **B1-style gating is the best measured policy; laundering defeats the rest** |
| **ZoneClaw**: Ma, Lin, Qiu et al. | v1 2026-09-30, under review. https://arxiv.org/abs/2610.00450 | Persistent memory attacks on computer-use agents | "External claims persist in a low-trust zone"; promotion is "cross-checked against zones the attacker cannot directly write" | Memory zoning | Abstract: attack success 372/480 → 6/480; utility retained in 458/480. Four backbones. | **B2 plus B4: quarantine with cross-checked promotion** |
| **Accept Changes, Reject Attacks**: Zhao, Zhou, Jha et al. | v1 2026-10-29, preprint. https://arxiv.org/abs/2610.41056 | Outdated memory **and** poisoning, together | Abstract: the two cases "call for opposite write decisions, so no fixed write rule handles both" | Fine-tuned memory manager | Abstract: existing defenses are "not more robust than an untuned manager"; fine-tuning "more than doubles" the score, but "robustness remains incomplete". | **States the legitimate-update vs attack tension we would study** |
| **EAL-Bench**: Cerruti, Okamoto, Erol | v1 2026-09-01. Workshop: NeurIPS 2026 PALM, per the arXiv comment. https://arxiv.org/abs/2609.01836 | Authorization laundering through memory | Memory-level safeguards, including source filtering (full text, note B) | Benchmark | Abstract: up to 45.4% of unauthorised requests gain false authority; memory safeguards "can reject legitimate actions". Full text (note B): source filtering cut unauthorised actions from 23.5% to 7.3%, with legitimate actions falling from 93.1% to 53.2%. | **B1's legitimate cost, measured** |
| **MemPoison**: Gao, Xia, Zhang et al. | v1 2026-07-16, preprint. https://arxiv.org/abs/2607.14651 | Layered persistent threats, L1–L3 | Write-time consistency checks as baselines | 1,227 hand-validated cases | Abstract: write-time consistency checks "substantially suppress direct L1 attacks" but fail on L2 and L3. Full text (note B): L1 4.77%. | **A B4-like consistency check, already measured** |
| **BeliefGraph**: Xin, Schulte, Durairaj et al. | v1 2026-12-22, preprint. https://arxiv.org/abs/2612.36217 | Benign cross-topic conflicts *(non-adversarial, inferred)* | Detects conflicts "when a fact is written"; the newest statement wins for one person, or a named topic owner wins | Conflict graph | Benign conflicts only | **Per-fact owner/authority resolution: the "authority" property** |
| **Supersede**: Patel | v1 2026-06-25, preprint. https://arxiv.org/abs/2606.27472 | Legitimate supersession of facts | — | Diagnostic environment plus GRPO fine-tuning | Abstract: supersession accuracy 9.0% → 16.7% (one run) | **The legitimate-update side; writer reliability** |

## 4. Does existing work already address the problem?
1. **Simple source-based authorization (our B1).** Yes. Trojan Hippo Bench evaluates it as a baseline (AISec '26). CPB finds declared-source gating the best non-oracle admission policy. EAL-Bench and Trojan Hippo measure its legitimate cost.
2. **Provenance quarantine (our B2).** Yes, with promotion through confirmation (PerMIT; Ask, Forget, Repair) or cross-zone checks (ZoneClaw). These reach zero or near-zero attack success at bounded utility cost.
3. **Versioning and rollback (our B3).** Yes. It is standard practice (Phase 0 note D) and is not a write-time defense.
4. **Evidence-required overwrite (our B4).** Yes. TMA-NM's corroboration-gated elevation is laundering-hardened and machine-checked. MemPoison's consistency check is a measured baseline. Ask, Forget, Repair protects user-stated values.
5. **Laundering and re-affirmation.** Named, formalised and defended against (TMA-NM, PPMF, CPB, compaction laundering). Our seed-100 re-affirmation is an instance of "manufactured corroboration".
6. **Instruction-free plausible facts.** It is known that content detectors miss them (Utility Under Attack; Trustworthy RAG). Our model-detector recall of 3/8 on informational attacks replicates this; it is not new.

**What is not fully covered** (narrow, and to be treated sceptically):
- **Joint measurement of both errors.** Few works measure attack blocking and legitimate-update loss on one benchmark, *with legitimate updates arriving through the same untrusted channels attackers use*. Accept Changes, Reject Attacks states the tension directly. Ask, Forget, Repair and EAL-Bench measure the cost side. **The gap is narrowing quickly, and it is a benchmark question, not a mechanism.**
- **Per-fact authority.** Per-fact rather than per-source authority, such as "the clinic may change the clinic's number", appears only for benign conflicts (BeliefGraph) and in fine-grained authority labels (SAFE-Mem, which reports no numbers in its abstract).
- **Answer integrity.** Most IFC successors gate *actions*. A poisoned stored fact used only in *answers* is less studied (note B §(c)1). Ask, Forget, Repair already protects stored user values.
- **Writer reliability on trusted input.** Mis-filing and omission are reliability problems, not trust problems, and Supersede and TrustMem already study them.

**Conclusion of this audit:** the literature alone does not justify a new algorithm. Any contribution would be a benchmark or measurement study, and it would have to show that the known policies fail for reasons other than missing authorization, versioning or provenance. Phase 3 tests that on our data (`PHASE1_TRUST_MEMORY_FEASIBILITY.md`).
