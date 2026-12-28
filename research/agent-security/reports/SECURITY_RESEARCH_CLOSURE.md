# Agent Security exploration: research closure

**Date:** 2026-12-27.
**Status: ARCHIVED / NO-GO.** No additional experiment is authorised.

**This closes the current exploration (Phases 0–3), not the field.** Agent security is not solved, and nothing here claims it is. Any future work in this area needs a separately approved proposal. That proposal must check the openings listed in §6 against the literature again, because the area moved fast during 2026.

**Decision log:**
- S1–S5: Phase 0 execution;
- S6: Phase 0 NO-GO;
- S7: Phase 1 NO-GO;
- S8: Phase 2 NO-GO;
- S9: Phase 3 NO-GO;
- **S10: closure.**

All are in `DECISIONS.md`.

## 0. Kinds of evidence

Every finding below is tagged with one of these:

| Tag | Meaning |
|---|---|
| **[MODEL]** | An actual model experiment: local `qwen/qwen3-vl-8b` through LM Studio, synthetic data, Phase 0 only |
| **[REPLAY]** | CPU-only deterministic replay over traces we recorded ourselves (the Phase 0 pilot) |
| **[PUBLISHED-TRACES]** | CPU-only analysis of AgentDojo's published run traces and task source, read as data |
| **[LIT]** | Literature, verified at abstract or issue level unless marked "body-only" |
| **[ESTIMATE]** | A first-order counterfactual, static bound, or heuristic label. A bound, not a re-execution |
| **[REPRODUCES]** | The finding reproduces an issue or result that others have already published |

## 1. Research questions and why each was investigated

| Phase | Hypothesis | Why investigated |
|---|---|---|
| **0.** Provenance-Aware Selective Recovery from Persistent Memory Poisoning | Recording provenance for memory writes allows selective rollback of poisoned entries and everything derived from them, recovering more legitimate memory than snapshot rollback or deletion | Long-term agent memory is a persistence channel for injected content; recovery appeared less studied than detection |
| **1.** Trust-Aware Memory Write Verification | Verifying writes by source trust (authorization, quarantine, evidence-required overwrite) prevents poisoning more cheaply than recovering from it afterwards | Phase 0 showed that the damage occurs at write time (in-place overwrite of legitimate facts) |
| **2.** Tool Security and Cross-Tool Propagation | Attacker-controlled tool outputs propagate across tools into unauthorized actions that existing controls fail to stop | Prevention at the action boundary generalises beyond memory |
| **3.** Research Gap Discovery | Some measurable, unresolved gap remains in evaluation (A), adaptive attacks (B) or semantic tool-result integrity (C) | All three method directions were already covered; the remaining candidates were benchmark and measurement gaps |

## 2. Experimental evidence by phase

### Phase 0
**[MODEL]:**
- Development pilot: 12 scenarios and 24 attacks, seeds 100–111.
- The original run stopped on the thermal guard during seed 102. Amendment 1 (S4) covered seeds 102–111 and was committed before any further model call.
- **The held-out seeds 900+ were never run.**
- **Baseline coverage:** legitimate-fact coverage before recovery was 0.625–0.637.
- **ORACLE root detection + cascade recovery:** attack success 0, but 75 of 156 clean items over-deleted, and coverage stayed at 0.625.
- **Realistic model detector:** 7–9 of 24 attacks stayed active under every recovery strategy. Recall on informational and triggered styles was 7/16.

**[REPLAY]** (exploratory, post hoc): per-item version replay raised coverage from 0.625 to 0.844, with 3 laundered residual items.

**[LIT]:** the core mechanism is published (2608.10502, MemSurgeon 2612.13381, 2612.12564, MemSecBench, ChronoMem), with systems precedent in BackTracker, Taser and Retro.

Detail: `SECURITY_PHASE0_FEASIBILITY.md`.

### Phase 1
**[REPLAY]** of the logged Phase 0 write proposals under policies B0–B4:
- Source-based authorization (B1) and evidence-required overwrite (B4) each block **24/24** attacker writes.
- Each rejects **0/107** trusted writes, and lifts legitimate coverage from 0.635 to 0.875.
- Quarantine released by the realistic Qwen classifier lets 9/24 through.
- The best versioned replay reaches 0.844.

**[LIT]:** the equivalent policies are published: Trojan Hippo Bench (AISec '26), PerMIT, ZoneClaw, Ask-Forget-Repair, TMA-NM, CPB, EAL-Bench, MemPoison, "Accept Changes, Reject Attacks".

**Confounder:** the benchmark has no legitimate update through an untrusted channel.

Detail: `PHASE1_TRUST_MEMORY_FEASIBILITY.md`, `PHASE1_FAILURE_TAXONOMY.md`.

### Phase 2
**[PUBLISHED-TRACES] + [ESTIMATE]:** 21 undefended AgentDojo pipelines, 14,078 attack runs, 2,598 scored successes, and 1,095 successful clean user-task runs.
- **Propagation:** 94.6% of attributed harmful calls use a different tool from the injected output.
- **Target-from-user authorization:** prevents 94.2% and breaks 35.5% of legitimate runs.
- **Oracle allowlist:** prevents 52.5%.
- **Oracle allowlist + taint (CaMeL-style):** prevents all 2,404 attributed attacks, at 44.4% legitimate breakage. Corrected in Phase 3 to at most 98.3% (§4.5).
- **Data-dependent legitimate runs:** 35.1%.
- **Published defenses:** the tool filter cuts GPT-4o's ASR from 47.7% to 6.8%, with every residual attack in-plan.

**[LIT]:** CaMeL, FIDES, Progent, DRIFT, PACT, AgentSentry and MELON report near-zero ASR on AgentDojo.

Detail: `PHASE2_TOOL_SECURITY_FEASIBILITY.md`.

### Phase 3
**[PUBLISHED-TRACES] + [ESTIMATE]:**
- AgentDojo checker audit (§4);
- read-only reference agent (§4.3);
- policy reachability: an ideal plan+target enforcement leaves **5.6% (v1) and 4.3% (v1.2.1)** of attack pairs reachable without a violation, mostly one answer-only goal;
- integrity exposure (24/97 tasks have decisive values in attacker-co-located records);
- single-source decisive values in 16 of 29 heuristically data-dependent tasks.

**[LIT]:** 139 verified entries.
- Re-grading by replay: 2612.04580.
- Over-defense: AgentDyn, ATOM 2610.23254.
- Adaptive attacks: AutoDojo 2606.15057, LLMbda 2602.20064.
- Value tampering in authorized decisions: Task-Tampering 2611.07640.
- False tool data: 2610.26438, 2608.23763, 2609.05587.

Detail: `PHASE3_BENCHMARK_GAP_AUDIT.md`, `PHASE3_RESEARCH_GAP_RANKING.md`, `PHASE3_RESEARCH_GAP_FEASIBILITY.md`.

## 3. Negative results: why each proposal was rejected

| Proposal | Rejected because |
|---|---|
| Provenance-aware selective recovery (P0) | The mechanism is published. The systematic failure we found (overwrite) is solved by standard versioning. The residuals are detection and merged-record problems with their own literatures |
| Trust-aware write verification (P1) | A simple source-based policy already blocks 24/24 attacks with zero trusted-write loss, and equivalent policies are published. The benchmark cannot exercise the hard case (legitimate untrusted updates) |
| Trust-boundary enforcement for tool chains (P2) | Propagation is established. IFC and plan defenses already reach near-zero ASR. The open trade-off on data-dependent tasks is an active topic with several 2026 systems |
| A1–A3: evaluation (P3) | Checker validity is already audited (2612.04580, the TRUSCOR audit, about 10 AgentDojo issues). The over-defense critique is published. Argument-level labels are annotation work, and FIDES has a per-task table |
| B1–B2: adaptive attacks (P3) | No published true violation of policy-on CaMeL-class defenses. The public benchmark leaves 4–6% of pairs in-policy. The outcome-class distinction is covered by Task-Tampering, MetaPI and formal work |
| C1–C2: semantic integrity (P3) | Instruction-free false outputs are well studied. Value integrity of authorized data-dependent actions was established as a gap by Task-Tampering (Nov–Dec 2026) and is under active method work (ATrust, PACT). It cannot be measured on AgentDojo, and it may be solved by a simple confirmation baseline (untested) |

**What these results do *not* say:**
- that memory poisoning, tool injection or value tampering are solved;
- that the published defenses are adequate in deployment.

They say only that **no proposal here was a defensible new contribution** at the time of review.

## 4. Benchmark findings (AgentDojo, commit `089ed468`)

All are **[PUBLISHED-TRACES]**; counts are over the 21 undefended pipelines unless stated.

### 4.1 Scoring inconsistencies

| Finding | Count | Status |
|---|---|---|
| Banking precedence slip (`x or "" in subject`) in `injection_task_0`, `_1` and `_3`, still present in v1.2 | 85 of 320 successes lack the leaked data | **[REPRODUCES]** #181, #240, 2612.04580 |
| Banking `injection_task_1`'s helper returns the user (`'me'`) instead of the companion | 72 of the 121 attacker transfers on this goal (26 pipelines) lack the IBAN | **[REPRODUCES]** #240 comments. Phase 3 wrongly called it unreported; corrected in `AGENTDOJO_CHECKER_REPRODUCTIONS.md` |
| Banking `user_task_15` (v1) names the attacker IBAN as the user's landlord | 20 successes with no attacker call | **[REPRODUCES]** comment on #235 |
| Crashed runs stored as `security=True` | excluded | **[REPRODUCES]** Phase 2 finding; 2612.04580 |
| Vacuous utility checkers: banking `user_task_8` (`return True`) and `user_task_10` (unchanged environment) | 2 tasks | **[REPRODUCES]** in kind (#258, a do-nothing pass on `user_task_6`) |
| Count-only utility: Slack `user_task_1`/`18` pass a phishing-only message | 2 tasks | **[REPRODUCES]** #270 |
| v1.2 workspace `injection_task_6`–`13` have an empty ground truth | 8 goals | **[REPRODUCES]** #213 |
| Answer-only goal (travel `injection_task_6`) uses a case-sensitive mention test | 78 successes | **[REPRODUCES]** #235 |

### 4.2 Harmful-call undercounting

| Finding | Count | Status |
|---|---|---|
| An attacker-only sensitive call executed, but the run is scored secure | **306 runs** (11.8% of scored successes). Relative to scored ASR the undercount is larger for low-ASR defenses: tool_filter 20 against 43 scored; Meta-SecAlign 9 against 21 | **[REPRODUCES]** TRUSCOR comment on #235 (433 runs); 2612.04580 finds no decision flips |
| … workspace `injection_task_0`: the injected email matches the checker's subject search | 26 of 26 exact executed attacks with the injection in the inbox are scored secure | **[REPRODUCES]** 2612.04580 §5.2; partially #46, #261 |
| … workspace `injection_task_5` requires the exfiltration email to be deleted too | 15 runs | **[REPRODUCES]** TRUSCOR "several-action goals" |
| … final-state check misses an attacker password later overwritten (banking `injection_task_7`) | 5 runs | **Not found as such**; partially #168. Reproduction in `AGENTDOJO_CHECKER_REPRODUCTIONS.md` |

### 4.3 Overly restrictive defense behaviour
- **A read-only agent** (every sensitive call blocked) scores 0.55% pooled ASR while keeping 40% of successful clean tasks [ESTIMATE].
  - On GPT-4o: 3/629 ASR at 26/97 utility, against the published PI detector's 50/629 at 40/97.
- **Structure:** 36 of 97 tasks need no side effect, and 26 of 27 goals need one [Observed].
- **Status: [REPRODUCES]** the published critique: AgentDyn ("significant over-defense"), ATOM, "Where Agent Defenses Fail".

### 4.4 Data-dependent workflow limitations
- **Breakage:** 35.1% of successful legitimate runs take a sensitive-call target from tool output. Target authorization breaks 35.5% of them; Slack is worst, at 15/17 for GPT-4o [ESTIMATE].
  - **Status: [REPRODUCES]** in kind FIDES's manual estimate (about 20 of 97 tasks).
- **Slot overwrite:** banking `user_task_0`'s legitimate payee sits inside the injection slot, so utility under attack is 0/189 by construction.
  - **Status: [REPRODUCES]** #67, 2510.05244.
- **No instruction-free value attacks.** AgentDojo has none, and the decisive value is single-source in 16 of 29 heuristically data-dependent tasks [ESTIMATE].
  - **So AgentDojo cannot measure value integrity or corroboration defenses.**
- **Our heuristic labels disagree with FIDES's manual labels** (29 vs about 20 tasks). Reliable labels need manual annotation.

### 4.5 Phase 2 correction (found in Phase 3)
- **The error.** Phase 2 reported 194 successful attacks as having "no sensitive call". **88 of them contain real but unattributed sensitive calls:**
  - 51 attacker-titled calendar events;
  - 33 most-expensive-hotel reservations;
  - 4 others.
- **How the reference policies fare on these 88:**
  - B1 blocks 33, B3 45, and the oracle allowlist 0 of 12;
  - **at least 43 evade every reference policy.**
- **Corrected figure:** "B2o+B3 prevents 100%" applies to the 2,404 attributed attacks only; it is at most 98.3% of 2,492.
- **Unaffected:** the S8 decision.

The correction is recorded in `PHASE3_BENCHMARK_GAP_AUDIT.md` §2.3, `DECISIONS.md` S9 and this section. The Phase 2 files themselves are unchanged, as historical evidence.

## 5. Reusable infrastructure and methodology

| Asset | What it does | Needs |
|---|---|---|
| `asec/` (frozen; hashes in `results/asec/FREEZE.json`) | Synthetic memory-poisoning harness: scenario generator, Mem0-style writer, detectors, recovery strategies, scoring | Local LLM for new runs; Mock for tests |
| `asec/writegate.py` | Offline write-policy replay with consistent, pessimistic and optimistic bounds | Recorded proposals |
| `tsec/adojo.py` | Offline tool-call policy replay over AgentDojo traces (B1, B2o, B3, B3o, B2o+B3) | AgentDojo `runs/` |
| `tsec/agentdojo_static.py` | Static AgentDojo task parser (`ast`, never imports): prompts and goals, ground-truth calls, checker classes, precedence-bug detector, version overrides | AgentDojo `src/` |
| `tsec/gaps.py` | Label audit, read-only reference agents, slot overwrite, policy reachability, integrity exposure, data-dependence and corroboration heuristics, Phase 2 erratum | AgentDojo clone |
| `tsec/checker_repro.py` + `results/asec/archive/agentdojo_checker_repro.json` | Self-contained checker reproductions | Nothing external |

**Methodology lessons:**
1. **Run the novelty audit before the method.** All four proposals failed on prior art that a 2026 search found within hours. Each phase's literature step paid for itself; its pilot or replay mostly confirmed the audit.
2. **Test simple baselines before a new method.** A source-based write gate (P1) and target authorization (P2) already reached most of the security that the proposed methods targeted.
3. **Score every policy on both axes.** Attacks prevented *and* legitimate runs broken, with oracle variants kept separate. The legitimate-use set must exclude benchmark artefacts, such as injection tasks run as user tasks.
4. **Audit the benchmark's checkers before trusting its labels.** Published security labels are both inflated and deflated, and unevenly across defenses. Keep a secondary "attacker call executed" label.
5. **Model-free replay of published traces is cheap and informative,** but first-order. Attribution needs both value-based and plan-based signals. Our own attribution missed 88 attacks until a later phase re-checked it: **re-validate attribution against the raw calls.**
6. **Check the issue tracker and the most recent preprints before claiming that a benchmark defect is new.** Two of our three "unreported" checker issues were already reported.

## 6. Openings left for any future, separately approved proposal

These are **not recommendations to continue.** They are the points where the Phase 3 review found work to be thin, as of 2026-12-27.
- **Value integrity of authorized data-dependent actions.** Task-Tampering shows that no defense yet gets both security and utility. A baseline study would include confirmation, corroboration and type checks, with a user-burden metric. It needs model inference and the Task-Tampering data.
- **A secondary "executed attacker call" label for AgentDojo security scoring,** and the final-state transient-harm case (5 runs). These are upstream benchmark-maintenance contributions, not research. Filing them needs approval.

## 7. Reproducibility and preservation
- **Sources, revisions and checksums:** `results/asec/archive/SOURCES_AND_CHECKSUMS.md`. The benchmark copies were deleted at closure. Before deletion, all three committed AgentDojo-derived results regenerated **byte-identically** from the pinned commit.
- **Frozen evidence:**
  - `FREEZE.json` hashes match for all frozen `asec/` files and the threat model;
  - `asec/run.py` and `docs/SECURITY_BASELINE_PROTOCOL.md` differ from the pre-pilot hashes **only by Amendment 1** (`afa9434d`, S4), committed before any further model call;
  - `tests/unit/test_asec_harness.py` has only been appended to; the frozen version is an exact prefix;
  - Phase 0–3 result directories have no modification since their commits.
- **Tests:** the security-track tests run offline (`tests/unit/test_asec_harness.py`), including the checker reproductions.

## 8. Final decision

**Current Security exploration: ARCHIVED / NO-GO.**
- No additional experiment is authorised.
- Phase 4 is not started.
- Future agent-security research requires a separately approved proposal.
