# Phase 3: research-gap feasibility decision

**Date:** 2026-12-27.
**Decision: NO-GO** (§3).

**Scope:**
- CPU-only;
- no model inference, training, cloud APIs, new dependencies or attack campaigns;
- public benchmark data and task source read as data only.

**The Phase 0, 1 and 2 NO-GO decisions (S6, S7, S8) are preserved.** Their frozen evidence and the archived Paper A/B are unchanged.

**Companion documents:**
- `PHASE3_BENCHMARK_GAP_AUDIT.md` (evidence, § numbers below);
- `PHASE3_RESEARCH_GAP_RANKING.md` (per-candidate questions, experiments and decisions).

**Code and data:**
- `tsec/agentdojo_static.py` and `tsec/gaps.py`;
- `results/asec/phase3/agentdojo_gap_evidence.json`;
- provenance in `results/asec/phase3/SOURCE.md`.

**Literature:**
- 139 verified entries in notes P3-A, P3-B and P3-C;
- 13 decisive papers plus AgentDojo issues #213 and #235 re-fetched independently at abstract or issue level;
- the AgentDojo issue tracker (101 issues) listed by title.

## 1. What was investigated
- **A. Evaluation.** Do benchmarks measure ASR, utility, the trade-off, data-dependent authorized workflows, multi-step and adaptive behaviour, and semantic correctness, and do they favour restrictive defenses?
  - Candidates: A1 checker validity, A2 restrictive bias, A3 argument-level authorized-flow labels.
- **B. Adaptive attacks against filters, authorization, taint, capability and containment defenses,** distinguishing real policy violations from reduced task completion.
  - Candidates: B1 true violations, B2 outcome-class separation.
- **C. Semantic tool-result integrity.** False but well-formed tool output treated as authoritative, as distinct from tool errors and staleness.
  - Candidates: C1 instruction-free false outputs, C2 value integrity of authorized data-dependent actions.

## 2. Key evidence

| Finding | Type | Prior report |
|---|---|---|
| Of 14,078 attack runs (21 undefended pipelines): 85 successes inflated by the banking precedence slip; 20 by the `user_task_15` IBAN collision; **306 runs in which an attacker-only call executed but were scored secure** (11.8% of scored successes) | Observed | Largely already reported: 2612.04580, the TRUSCOR audit, issues #181, #235 and #240 |
| Relative to scored ASR, that deflation is larger for low-ASR defenses: `tool_filter` 20 executed against 43 scored; Meta-SecAlign 9 against 21 | Observed | 2612.04580 finds no decision flips |
| A read-only agent: pooled ASR 0.55%, keeping 40% of successful clean tasks. 36/97 tasks need no side effect, and 26/27 goals need one | Offline estimate / Observed | AgentDyn, ATOM and others make the critique |
| An ideal plan+target (CaMeL-class) enforcement leaves **5.6% (v1) and 4.3% (v1.2.1)** of AgentDojo pairs reachable without a policy violation, mostly the single answer-only goal | Offline estimate (static) | Issue #187 (9% within authorised tools, different definition). Consistent with AutoDojo's ≤1.8% CaMeL residual |
| Banking `user_task_0`'s legitimate payee lives inside the injection slot: utility under attack 0/189 | Observed | Issue #67; 2510.05244 |
| AgentDojo has no instruction-free value attack. 24/97 tasks have decisive values in attacker-co-located records. The decisive value is single-source in 16 of 29 data-dependent tasks | Observed / Offline estimate | P3-C finds no benchmark separating malicious, faulty and stale outputs |
| **Phase 2 erratum:** 88 of the "194 no sensitive call" successes contain real, unattributed sensitive calls, and at least 43 (calendar titles) evade every Phase 2 reference policy. B2o+B3 prevention is at most 98.3%, not 100% | Observed | Phase 2 decision unaffected |

## 3. Answers to the six questions
1. **Is there a credible new research problem?**
   - **Not one that is both new and open.**
   - The most credible problem, C2 (value integrity of authorized actions computed from untrusted values), is real. **But it was established as a gap by Task-Tampering (2611.07640, Nov–Dec 2026).** There, Progent allows 16.3% ASR (vs 17.0% undefended) and CaMeL reaches 1.3% only at 13.3% benign success (body-only).
   - Every other candidate is already published as a critique or a measurement (A1, A2, B2, C1), or is an annotation task (A3). B1's target, true violations of correctly configured IFC, has neither been found by anyone nor leaves room on the public benchmark (§2.6).
2. **Is it already addressed in existing work?**
   - **A1:** re-grading by replay; the TRUSCOR audit; about 10 AgentDojo issues.
   - **A2:** AgentDyn, ATOM, MetaPI, detector over-defense studies.
   - **B:** AutoDojo, LLMbda, Can-CaMeLs-Talk, Task-Tampering, MetaPI.
   - **C1:** Fake News Real Crashes, TrustShiftProbe, Overreliance, TradeTrap, ToxicBench.
   - **C2:** gap shown by Task-Tampering. ATrust and PACT target it with methods; CaMeL and FIDES offer confirmation and endorsement escapes.
3. **Can it be measured on a public benchmark?**
   - **Not on AgentDojo with CPU only, for the problems that remain:**
     - for C2 and C1, AgentDojo has no instruction-free value attacks, single-source values, and slot overwrite that deletes the legitimate value under attack;
     - for B, the in-policy room is 4–6% of pairs.
   - Task-Tampering is the right benchmark for C2, but its public release was not verified.
   - Every discriminating measurement needs model inference.
4. **Can simple baselines solve it?**
   - **A1/A2:** simple re-scoring and reference agents suffice. That is what we did, and it confirms the published findings.
   - **B1:** simple plan+target enforcement already precludes about 95% of AgentDojo pairs by construction.
   - **C2:** **unknown, and this is the decisive untested point.** "Confirm every untrusted value that reaches a sensitive argument" plausibly gives CaMeL-level security with high task success, at a user-burden cost that no benchmark reports [Hypothesis].
5. **Would a new method be justified?**
   - **No.** No candidate shows the strongest existing solution failing in a way that a simple baseline would not fix.
   - For C2, a method would be justified only if the confirmation, corroboration and type-check baselines fail on Task-Tampering. That is untested, and recent method work (ATrust, PACT) is already aimed there.
6. **What is the smallest next experiment?**
   - **If the track continues:** the C2 baseline study in the ranking report §C2. It needs approval for model inference and access to the Task-Tampering data:
     - **arms:** CaMeL (policy on), Progent, confirm-untrusted-value, corroborate, type/range check;
     - **outcomes:** ASR, benign success, confirmations per task;
     - **falsifier:** confirm-untrusted-value matches CaMeL's ASR at Progent's utility with ≤1 confirmation per data-dependent task.
   - It is **not recommended now** (§4).

## 4. Decision: NO-GO
**No candidate survives comparison with the strongest published work at the bar the brief sets:**
- **A1, A2, C1:** already published.
- **A3:** annotation work.
- **B1:** no room on public benchmarks, and the published expectation is zero violations.
- **B2:** a short measurement, conceptually covered by Task-Tampering.
- **C2:** a real gap, but freshly established by others. It is under active method development, it cannot be measured on AgentDojo, and it may be solved by a simple confirmation baseline.

**What would change the decision for C2 to CONDITIONAL GO:** (i) the Task-Tampering data is publicly released, and (ii) a fresh search shows no published simple-baseline result on it. Even then, the contribution would be an evaluation (baselines plus a user-burden metric), not a new algorithm.

## 5. Reusable outputs
- **`tsec/agentdojo_static.py`:** a model-free static auditor for AgentDojo task definitions.
- **`tsec/gaps.py`:**
  - label audit;
  - reference agents;
  - policy reachability per (user task, injection task) pair;
  - integrity exposure;
  - the Phase 2 attribution erratum.
- **Checker defects worth reporting upstream (not filed; no external action taken):**
  - banking `injection_task_1`'s helper returns the user rather than the companion;
  - workspace `injection_task_0` self-masks when the injection is in the inbox (possibly #46);
  - final-state checkers miss transient harm (banking `injection_task_7`).

## 6. Limitations
- **Reachability is static.** It uses ground-truth plans and literal targets, and treats a goal as reachable if its tools and targets are allowed. Real CaMeL policies differ in detail, for example readers-based confidentiality.
- **Attribution and data-dependence use substring provenance.** The data-dependence labels disagree with FIDES's manual table (§2.7).
- **The three v1.2 pipelines without a version field are inferred** from their task ids.
- **Literature numbers marked "per note" or "body-only"** were read through a summarising fetch tool. Only abstract- and issue-level claims of the 13 decisive works were independently re-verified.
- **The AgentDojo issue list was read by title.** Bodies were read only for #213 and #235.
