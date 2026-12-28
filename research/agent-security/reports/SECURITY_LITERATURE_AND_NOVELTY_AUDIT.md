# Literature and novelty audit: provenance-aware selective recovery from persistent memory poisoning

**Date:** 2026-12-27. **Phase:** 0.1 of the agent-security track. **Coverage:** work through December 2026.

**Bottom line:**
- **The proposed method is not novel.** Provenance- and dependency-based selective recovery of poisoned agent memory was published in 2026 preprints. These four were re-fetched and checked by title and author:
  - Wang et al., arXiv 2608.10502;
  - Sui et al., MemSurgeon, arXiv 2612.13381;
  - Xu et al., arXiv 2612.12564, IEEE BigData 2026 workshop;
  - Chen et al., MemSecBench, arXiv 2607.27080.
- **The mechanism has a 20-year systems precedent:** BackTracker (SOSP 2003), Taser (SOSP 2005) and Retro (OSDI 2010).
- **Persistence and delayed activation of memory poisoning are also established.**
- **What remains open** is narrower: robustness of recovery when provenance is incomplete or laundered, repair of entries that mix legitimate and poisoned content (including in-place overwrites), a controlled head-to-head of recovery families, and detection of plausible false facts. Each is a candidate to check against the full texts of the closest papers before anything is claimed (§5).

## 1. Method
- **Searches:** three independent reviews ran in parallel, one per pair of areas:
  - A: prompt injection and memory poisoning;
  - B: detection, attribution and provenance;
  - C: rollback, unlearning and recovery.
- **Verification:** every listed item was fetched from its arXiv abstract page, a proceedings page, OpenReview, the ACL Anthology, a DOI record or the authors' PDF, and title, authors and year were checked against that page.
  - Items seen only in search results are listed separately in the notes and **not cited here**.
  - "Peer-reviewed" means a proceedings page or the arXiv comment states acceptance. Where only the arXiv comment says so, the notes say so.
- **Re-check of the decisive items:** the seven papers that decide novelty (2608.10502, 2612.13381, 2612.12564, 2607.27080, 2605.23723, 2605.14421, 2606.24322) were **re-fetched independently** to check their titles, authors, dates and abstract claims. All seven match; the notes give some of them by short names, and their full titles are in §3.
- **Counts:** about 107 verified entries (A 34, B 46, C 27 plus 8 context entries, with overlaps between areas).
- **Full records:** every entry's title, authors, year, venue, URL, threat model, attack surface, defense mechanism, evaluation, limitations and relationship to this project is in:
  - `lit/A_injection_and_memory_poisoning.md`;
  - `lit/B_detection_attribution_provenance.md`;
  - `lit/C_recovery_rollback_unlearning.md`.

  This report summarises them.
- **Caveat:** most 2026 agent-memory papers are **preprints**, and for many only the abstract page was read. The claims summarised here are the papers' own.

## 2. Area summaries

### 2.1 Prompt injection against RAG and tool-using agents: established and benchmarked
- **Threat model.** Indirect prompt injection through retrieved or tool content was set out by Greshake et al. (AISec 2023).
- **Benchmarks:** InjecAgent (ACL Findings 2024), AgentDojo (NeurIPS 2024 Datasets and Benchmarks), BIPIA (KDD 2025) and ASB (ICLR 2025, per the arXiv comment).
- **Attacks on RAG knowledge bases:** PoisonedRAG (USENIX Security 2025) and AgentPoison (NeurIPS 2024).
- **Defenses that only partly work:**
  - separation of instructions from data: spotlighting, StruQ (USENIX Security 2025), SecAlign (CCS 2025);
  - adaptive attacks break 8 of 8 indirect-injection defenses (Zhan et al., NAACL Findings 2025).

### 2.2 Persistent and cross-session memory poisoning: established
- **Shown in production:** attacker content persisting in agent memory and acting in later sessions appears in a production assistant (SpAIware, 2024; a blog post, not peer-reviewed).
- **Research agents:** MINJA (arXiv 2503.03704), MemoryGraft (2512.16962) and Zombie Agents (ICLR 2026 workshop).
- **Personal and coding agents:** Sleeper memory poisoning (2605.15338), WhisperBench/MemGhost (2607.05189) and Bad Memory (2607.14611).
- **Delayed activation is measured separately from injection:**
  - Sleeper: up to 99.8% written, 60–89% acted on once retrieved;
  - GhostWriter (2607.06595): about 98% injection, about 60% activation;
  - Injection-Execution Dissociation (2605.08442).
- **Poison survives the LLM's memory-formation step:** MemPoison (CCS 2026 per the arXiv comment; 2605.29960), PipePoison (2609.00523), MemForm (2610.14431) and State Contamination (2605.16746, where summaries carry poisoned influence below detection thresholds).

### 2.3 Detection and attribution: partly solved for instructions, open for plausible false facts
- **Instruction detectors** look only for injected instructions, so a plausible false fact is outside what they can detect: known-answer detection (USENIX Security 2024), DataSentinel (IEEE S&P 2025), Attention Tracker and guard classifiers.
- **False-fact detectors collapse under adaptive attacks:**
  - TriShieldRAG's ingest guard is evaded on 500 of 500 documents;
  - MEMSAD is evaded by synonym substitution;
  - trajectory-based provenance detection has precision ≤ 3.85% at realistic prevalence (2606.30566).
- **Traceback and attribution:** RAGForensics (WWW 2025), ContextCite (NeurIPS 2024) and TracLLM (USENIX Security 2025).
- **Memory-specific defenses:**
  - A-MemGuard (ICML 2026) is detection, not recovery;
  - MemAudit (2605.23723) does post-hoc counterfactual attribution and removal.

### 2.4 Provenance and information-flow tracking: mostly prevention; lineage for agent memory exists
- **Prevention at action time:** CaMeL (2503.18813), FIDES (2505.23643), f-secure (2409.19091), IsolateGPT (NDSS 2025), Progent and MELON (ICML 2025).
- **Lineage for memory:**
  - MemLineage (2605.14421) records a signed derivation DAG for memory writes, but uses it only to gate actions;
  - a non-amplification firewall against provenance laundering (2607.29167).
- **Laundering defeats lineage defenses.** TMA-NM (2606.24322; a single-author preprint) argues that defenses based on content or derivation history cannot be sound once origins can be laundered, for example through summarisation, and that origin binding is required.
- **Classic provenance:** W3C PROV-DM and BackTracker-style dependency analysis.

### 2.5 Selective rollback, repair and unlearning: established in systems; already applied to agent memory
- **Classic intrusion recovery by selective revert and re-execution:** BackTracker, Taser, Retro, WARP (SOSP 2011), Aire (SOSP 2013) and Rail (OSDI 2014).
- **Lineage-aware forgetting:** Cao & Yang (IEEE S&P 2015) and SISA (IEEE S&P 2021).
- **Parametric unlearning** does not reliably remove poisoning (Pawelczyk et al., ICLR 2025). That argues for keeping poison in an explicit store where it can be deleted.
- **RESTOR (TMLR 2025)** gives the restorative criterion: the repaired state should match a run that was never poisoned.

**Agent memory specifically:**
- **Wang et al., 2608.10502:** a memory-to-action provenance graph, deactivation of unsupported state and selective replay. It reports 85.3% recovery against 77.3% for an LLM-judge baseline, but 26.6% recurrence, and it assumes the faulty memories are already diagnosed.
- **MemSurgeon, 2612.13381:** expands from a single alarm to copies, fragments and derived entries, and repairs with minimal benign loss. It reports 0% attack success with at most 0.3% of benign entries removed.
- **2612.12564:** compares full cascade invalidation, detector-screened descendants and regeneration after a source is withdrawn. This is close to our B2/B3 comparison.
- **ChronoMem (2607.27773):** version control and snapshot rollback, the B1 arm.
- **MemSecBench (2607.27080):** a benchmark from persistence through consequence to repair, which includes selective repair.

### 2.6 Security-aware agent recovery: emerging
- **Rollback can itself be unsafe:** "Safe to Resume?" (2608.29381) shows this.
- **Recoverable execution and lifecycle security:** AgentRewind (2608.14380) and SafeHarness (2604.13630).
- **Not addressed:** actions already taken while memory was poisoned are not undone by repairing the memory.

## 3. Closest prior art (all verified; all preprints unless stated)

| Paper | Year | What it already does | What it leaves open |
|---|---|---|---|
| Wang et al., "From Faulty Memories to Corrected Actions: Dependency-Guided Rollback Repair for Memory-Augmented Agents", arXiv 2608.10502 | 2026 | Recorded runtime provenance graph; downstream tracing; keeps support that is independently trusted; selective replay | Assumes diagnosis; no adversarial provenance; 26.6% recurrence; its own 150-case benchmark |
| Sui et al., "One Bad Apple Spoils the Bunch: Tracing and Repairing Stealthily Poisoned Memory in LLM Agents" (MemSurgeon), arXiv 2612.13381 | 2026 | Alarm-seeded tracing of copies and derived entries; minimal-benign-loss repair; residual-risk validation | Relatedness is inferred, not recorded; whole-entry repair |
| Xu et al., "LLM Memory After Source Revocation: Claim Persistence and Targeted Invalidation in RAG", arXiv 2612.12564 (IEEE BigData 2026 workshop) | 2026 | Cascade vs screened vs regeneration; dependence on the writer model (10/43 vs 36/43 retained claims) | Revocation setting, not adversarial; small scale |
| Chen et al., "MemSecBench", arXiv 2607.27080 | 2026 | Persistence → execution → selective repair across 24 configurations | A benchmark, not a method; repair success modest |
| Tan et al., "MemAudit", arXiv 2605.23723 | 2026 | Counterfactual attribution and removal | No lineage; evaluated on MINJA |
| Ouyang and Hou, "MemLineage", arXiv 2605.14421 | 2026 | Signed derivation DAG for memory writes | Used for gating only, not for recovery |
| Louck, "Securing LLM-Agent Long-Term Memory Against Poisoning" (TMA-NM), arXiv 2606.24322 | 2026 | Laundering breaks lineage defenses; origin binding | Prevention, not repair |
| Kim et al., "Intrusion Recovery Using Selective Re-execution" (Retro), OSDI 2010; Goel et al., Taser, SOSP 2005; King & Chen, BackTracker, SOSP 2003 | 2003–2010 | Backward attribution, forward taint, selective undo and re-execution | Deterministic systems; whole-object granularity |

## 4. What is already solved
1. **Persistence and delayed activation:** attacker content entering persistent memory and influencing later sessions, with delayed or triggered activation, is shown repeatedly, including on production stacks (§2.2).
2. **Propagation through derived memories:** poison survives LLM extraction, rewriting and consolidation (§2.2).
3. **Instruction-injection detection on static attacks** works to a degree; it is not robust to adaptive attacks (§2.3).
4. **The recovery mechanism itself:** dependency-based selective removal or replay, including cascade over derived memories, both in classic systems and, in 2026, in agent memory (§2.5, §3). **Our B3 is a baseline, not a contribution.**

## 5. What remains plausibly open (to confirm against full texts before any claim)
1. **Robustness of recovery to incomplete or laundered provenance.**
   - Wang et al. assume provenance can be trusted, while TMA-NM shows lineage can be laundered.
   - Influence that passes through the context window (an "implicit flow") is not an explicit edge.
   - No paper found bounds residual attack success or benign loss under imperfect edges.
2. **Entries that mix legitimate and poisoned content, including in-place overwrites.**
   - Memory layers that UPDATE an existing entry (the Mem0 and A-MEM pattern) can replace a legitimate value with the attacker's.
   - Whole-entry deletion (B2/B3) then deletes the legitimate fact too, and global rollback (B1) loses later legitimate writes.
   - Claim-level or version-level repair is not addressed in the papers found. ChronoMem versions memory but rolls back globally.
3. **A controlled head-to-head of recovery families** on a shared benchmark: full rollback, direct deletion, recorded-provenance removal and inferred-relatedness expansion (MemSurgeon, MemAudit). It should report recovery, benign loss, recurrence and cost. None was found.
4. **The full pipeline from a realistic, imperfect detector to repair.** Most recovery papers start from a given diagnosis or a single alarm. Detection of plausible false facts is unsolved (§2.3).
5. **Actions already taken under poisoned memory,** and the restorative (counterfactual-run) criterion for non-deterministic LLM writers.

**Implication for Phase 0:**
- The working title's method should not be the claimed contribution.
- The pilot checks whether items 1, 2 and 4 show up as measurable failures of simple baselines on this benchmark.
- If B3 with available provenance solves the benchmark, there is no gap to pursue here.
