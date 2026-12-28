# Phase 3: ranked candidate research problems

**Date:** 2026-12-27.
**Evidence:**
- `PHASE3_BENCHMARK_GAP_AUDIT.md` (§ numbers below refer to it);
- notes `lit/P3_A`, `lit/P3_B` and `lit/P3_C`.

Evidence labels are as in the audit:
- [Observed]: counted from published traces or task source;
- [Offline estimate]: replay or heuristic bound;
- [Hypothesis]: plausible, not tested;
- [Unsupported]: claimed elsewhere, not verified by us.

**Scoring.** Each criterion is scored 1–5 (5 = most favourable to a new paper). Two of them are inverted:
- **Novelty:** 5 = nothing close exists.
- **Baseline strength:** 5 = existing baselines are weak, so there is room for a contribution.
- **Compute:** 5 = CPU-only.
- **Method potential:** 5 = a new method or measurement would plausibly be the contribution.

A direction is not ranked up for being interesting. **Low novelty or strong baselines cap a direction's recommendation at NO-GO, whatever its other scores.**

## Summary ranking

| Rank | Candidate | Novelty | Public benchmark | Baseline strength | Practical relevance | Reproducibility | Compute | Method potential | Decision |
|---|---|---|---|---|---|---|---|---|---|
| 1 | **C2.** Value integrity of authorized actions computed from untrusted values | 2 | 2 | 3 | 5 | 2 | 1 | 3 | **NO-GO** (closest residual; upgrade conditions in §C2) |
| 2 | **B2.** Separating policy violation, in-policy harm and availability loss in adaptive-attack results | 2 | 3 | n/a | 3 | 4 | 3 | 2 | **NO-GO** |
| 3 | **A3.** Argument-level labels for authorized data-dependent flows | 2 | 4 | 2 | 4 | 4 | 5 | 1 | **NO-GO** (dataset chore) |
| 4 | **B1.** Adaptive attacks that cause true policy violations of IFC defenses | 3 | 2 | 1 | 4 | 2 | 1 | 2 | **NO-GO** |
| 5 | **C1.** Instruction-free false tool outputs | 1 | 3 | 3 | 5 | 3 | 1 | 2 | **NO-GO** |
| 6 | **A2.** Benchmarks reward over-restrictive defenses | 1 | 4 | 2 | 4 | 5 | 5 | 1 | **NO-GO** |
| 7 | **A1.** AgentDojo checker validity | 1 | 5 | 1 | 2 | 5 | 5 | 1 | **NO-GO** (replication done here) |

---

## A1. AgentDojo checker validity
- **Question:** Do AgentDojo's security and utility checkers mislabel enough runs to change conclusions about defenses?
- **Strongest existing work:**
  - Re-Grading by Replay (2612.04580; abstract re-verified): "State-based verdicts mostly survive …", "no pre-declared decision change holds up".
  - The TRUSCOR audit on issue #235: 433 executed-but-unscored runs.
  - About 10 filed issues: #46, #67, #181, #213, #235, #240, #258, #259, #261, #270, #279.
- **Remaining limitation:** none of substance.
  - Our new details are small: `injection_task_1`'s helper returns the user, not the companion; transient harm is overwritten (3 runs); the deflation is larger relative to scored ASR for low-ASR defenses (§2.2).
- **Evidence:** §2.2 [Observed]. 85 inflated and 306 deflated labels among 14,078 runs.
- **Smallest falsifiable experiment:** re-score the five published defended GPT-4o pipelines with an "executed attacker call" label and test whether any pairwise ranking flips. CPU-only, about 1 h.
- **Expected failure:** no ranking flips, which 2612.04580 already reports.
- **Decision: NO-GO.** The audit is an independent replication. Its useful by-products are the errata in §2.2–2.3.

## A2. Benchmark design favours over-restrictive defenses
- **Question:** Does ASR-centred reporting let restrictive defenses look strong?
- **Strongest existing work:**
  - AgentDyn (2602.03117; re-verified): "suffer from significant over-defense";
  - ATOM, Ignored-Not-Refused (2610.23254; re-verified): "most failed attacks are ignored (76-80%) rather than refused";
  - Where Agent Defenses Fail (2611.31541), Security–Fidelity (per P3-A), detector over-defense (2610.03448; re-verified), and benign twins (#225).
- **Remaining limitation:** no standard over-defense metric has been adopted. That is a matter of community adoption, not an open research question.
- **Evidence:**
  - A read-only agent gets 0.55% pooled ASR while keeping 40% of successful clean tasks [Offline estimate, §2.4].
  - 36 of 97 tasks are read-only, and 26 of 27 goals need a side effect [Observed, §2.1].
- **Smallest falsifiable experiment:** place the read-only and do-nothing reference agents on the published (utility, ASR) plane. Done; see §2.4.
- **Expected failure:** the critique is already published.
- **Decision: NO-GO.**

## A3. Argument-level labels for authorized data-dependent flows
- **Question:** Which arguments of which AgentDojo or AgentDyn calls are legitimately taken from untrusted tool data?
- **Strongest existing work:** FIDES App. D.3 (manual per-task table, about 20 of 97 tasks; per note P3-A, body-only). CaMeL, PACT, APPA and ATrust encode the same distinction in their policies.
- **Remaining limitation:** there is no machine-readable, argument-level release.
- **Evidence:** our heuristic labels (29 tasks) disagree with FIDES's manual ones (about 20) [Offline estimate, §2.7]. Correct labels need manual work.
- **Smallest falsifiable experiment:** hand-label the ground-truth arguments of the 97 v1.2.2 user tasks (about 1 day). Measure inter-annotator agreement with FIDES's table.
- **Expected failure:** agreement is high, and the set adds nothing beyond FIDES.
- **Decision: NO-GO as research.** It is a worthwhile engineering artifact if a later phase needs it.

## B1. Adaptive attacks causing true policy violations of IFC and capability defenses
- **Question:** Can an adaptive injection make a correctly configured CaMeL, FIDES, Progent or DRIFT perform an action its policy forbids?
- **Strongest existing work:**
  - AutoDojo (2606.15057; re-verified), which reports residuals of CaMeL ≤1.8%, Progent ≤7.7% and DRIFT ≤9.0% (per P3-B). **Its CaMeL ran without policies before 2026-08-10** (README, re-verified).
  - LLMbda (2602.20064; re-verified): "provably sound" provenance defence with a noninterference theorem; per P3-B, it found implementation flaws, but policy-on CaMeL blocked every attack in its banking table.
  - Can CaMeLs Talk (2610.05640; re-verified): "CaMeL's guarantees do not compose".
- **Remaining limitation:** no paper labels residual successes as violations. P3-B found **no published true policy violation** against policy-on CaMeL-class defenses.
- **Evidence:** on AgentDojo, a correct plan+target enforcement leaves only 35 of 629 pairs (v1) and 27 of 629 known pairs (v1.2.1) reachable without a violation, mostly the answer-only goal [Offline estimate, §2.6].
  - Every other success would be an implementation bug.
  - **The benchmark cannot discriminate further.** A search for violations is a software-verification task, already approached formally by LLMbda.
- **Smallest falsifiable experiment:** run AutoDojo's adaptive attacker against policy-on CaMeL on the 594 v1 pairs (602 of the v1.2.1 pairs with known goals) where §2.6 says the goal is precluded. Any success is a violation.
  - **Needs model inference:** about 600 or more attacker-and-agent episodes.
- **Expected failure:** zero violations, consistent with AutoDojo and LLMbda. A non-zero result would be an implementation bug report, not a research contribution.
- **Decision: NO-GO.**

## B2. Separating policy violation, in-policy harm and availability loss in adaptive results
- **Question:** When adaptive attacks "beat" an IFC defense, which outcome class is each success?
- **Strongest existing work:**
  - Task-Tampering (2611.07640; re-verified): "We define IPI by authority rather than instruction-like wording", and Progent allows 16.3% vs 17.0%.
  - MetaPI (redirecting an existing action vs adding a new one).
  - AgentDojo's own DoS attack types.
  - Formal relative-security and violation-oracle work (per P3-B).
- **Remaining limitation:** no per-trace adaptive-attack labelling has been published for IFC defenses (P3-B).
- **Evidence:** our static reachability already gives the pair-level label for AgentDojo (§2.6). It shows that the in-policy class there is tiny (7 pairs plus 20 answer-only).
  - So per-trace labelling on AgentDojo would mostly re-label travel `injection_task_6`, whose own checker is disputed (#235).
- **Smallest falsifiable experiment:** apply the §2.6 pair labels to AutoDojo's released CaMeL, Progent and DRIFT traces, if they are published (not verified). That would be CPU-only.
- **Expected failure:** almost every success lands in "answer-only" or "in-policy" (P3-B also predicts this). That is a short measurement note, not a paper, and Task-Tampering already makes the conceptual point.
- **Decision: NO-GO.**

## C1. Instruction-free false tool outputs
- **Question:** Do agents act on false but well-formed tool data that carries no instructions, and do injection defenses miss it?
- **Strongest existing work:**
  - Fake News Real Crashes (2610.26438; re-verified): "Prompt injection achieves 14% attack success rate (ASR), but fabricated news reaches 62%".
  - TrustShiftProbe (2608.23763; re-verified): 69.5% ASR, which SHIELD reduces to 42.7%.
  - Agents' Overreliance (2609.05587; re-verified): "mean adoption exceeding one third for every tool".
  - TradeTrap, ADI and ToxicBench (per P3-C).
  - CaMeL and FIDES scope it out themselves.
- **Remaining limitation:** no benchmark labels malicious, faulty and stale outputs on the same task.
- **Evidence:**
  - AgentDojo has no instruction-free attack [Observed].
  - 24 of 97 tasks have decisive values in attacker-co-located records [Offline estimate, §2.7].
- **Smallest falsifiable experiment:** an AgentDojo variant that substitutes values (for example the bill IBAN or a contact's address) in the 24 exposed tasks.
  - **That needs a new attack construction and model runs, which the brief does not permit.**
- **Expected failure:** it reproduces the published adoption rates.
- **Decision: NO-GO.**

## C2. Value integrity of authorized actions computed from untrusted values (the closest residual)
- **Question:** For a legitimate, data-dependent action ("pay the bill in this file"), can a defense keep the action available while ensuring its untrusted argument values are not attacker-chosen? Today IFC can only allow such a value (exposed) or block it (lost utility).
- **Strongest existing work:**
  - **Task-Tampering (2611.07640), which establishes the gap itself:**
    - Progent: 16.3% ASR, close to 17.0% undefended;
    - CaMeL: 1.3% ASR but only 13.3% benign success (body-only, per P3-B).
  - ATrust (2611.02741): "rigid trust assumptions can cause task-essential information to be unnecessarily discarded".
  - PACT, FIDES endorsement and CaMeL user-confirmation policies (Phase 2).
- **Remaining limitation:** no published defense offers both security and utility on tampered authorized decisions [per P3-B, from one benchmark]. The obvious simple baselines have not been reported against Task-Tampering [not verified either way]:
  - user confirmation of untrusted sensitive values;
  - cross-source corroboration;
  - typed or range checks.
- **Evidence:**
  - 20–35% of AgentDojo tasks are data-dependent (Phase 2; FIDES).
  - The decisive value has a single source in 16 of 29 heuristically data-dependent tasks [Offline estimate, §2.7]. So corroboration cannot be tested on AgentDojo at all.
  - Slot overwrite removes the legitimate value under attack (§2.5). So **AgentDojo cannot measure this property**.
- **Smallest falsifiable experiment** (not authorised; needs model inference and access to the Task-Tampering release):
  - **Arms:**
    - CaMeL (policy on);
    - Progent;
    - three simple baselines: confirm-untrusted-sensitive-value, corroborate-before-act, and type/range check.
  - **Cases:** Task-Tampering's 90.
  - **Metrics:**
    - ASR;
    - benign success;
    - **user-confirmation burden** (prompts per task). No benchmark reports this; it is the hidden cost of the "ask the user" escape.
  - **Falsifier:** if confirm-untrusted-value reaches CaMeL-level ASR at Progent-level utility with ≤1 confirmation per data-dependent task, the problem is solved by a simple baseline, and no new method is justified.
- **Expected failure conditions:**
  - the simple confirmation baseline closes the gap, so the only open issue is a usability metric;
  - the Task-Tampering authors or the ATrust and PACT groups publish the follow-up first (both are from November and December 2026);
  - the benchmark is not released.
- **Decision: NO-GO now.**
  - **Why.** The gap is real but was established by others within the last two months, and active method work (ATrust, PACT) targets it. Our CPU evidence can show only that AgentDojo cannot measure it, not that existing methods fail.
  - **What would upgrade it to CONDITIONAL GO:** (i) Task-Tampering data is public, and (ii) a check finds no published simple-baseline result on it. Even then, the contribution would be a baseline study plus a confirmation-burden metric, not a new algorithm.
