# Agent security track: decision log

## S1 (2026-12-27): track opened; Phase 0 authorised

**Brief:** "LLM Agent Security Research — Phase 0" (8 h, local only, synthetic data, no push).

**Location:** a separate directory, `research/agent-security/`, following the LFR track's layout. Paper A and Paper B stay archived and untouched.

**Literature audit (Phase 1):**
- Three parallel reviews: injection and poisoning; detection and provenance; recovery and unlearning.
- The seven decisive 2026 preprints were re-fetched and checked by title and author.
- **Finding before any experiment:** provenance and dependency-based selective recovery of poisoned agent memory is **already published**. Examples: arXiv 2608.10502 (dependency-guided rollback repair), 2612.13381 (MemSurgeon), 2612.12564 (cascade invalidation after source revocation) and 2607.27080 (MemSecBench, including selective repair). The classic systems precedent is BackTracker, Taser and Retro.
- **Consequence:** the working title's method is not claimable as novel. Phase 0 continues only to test whether the problem is measurable here, and whether any gap remains that existing methods do not address.

## S2 (2026-12-27): protocol frozen before the pilot

**Freeze:** `SECURITY_BASELINE_PROTOCOL.md`, the threat model, the harness and the tests are frozen at commit `df662a7` (hashes in `results/asec/FREEZE.json`).

**Development smoke** (seed 199, before the freeze; not data):
- the prompts parsed (85/85 calls);
- the guard worked (minimum headroom 5,339 MiB, thermal level 0).

**Changes made after the smoke, before the freeze:**
- the `rule_input` detector was added, so the rule-based detector can also scan inputs;
- the pilot was widened to 12 dev seeds (100–111).

**Analysis code:** `asec/analyze.py` was added while the pilot was running, before any pilot result was read. Its hash is recorded in `FREEZE.json`.

**Pilot started:** 08:33.

## S3 (2026-12-27): pilot stopped by the frozen thermal guard

**When:** 08:39:27, during seed 102, the third of 12.

**What the record holds:**
- Completed scenarios, recorded unchanged in `results/asec/pilot/scenarios.jsonl`: seeds 100 and 101.
- Seed 102 is an **incomplete attempt** with no scenario record. A scenario is written only when it completes. Its calls appear in `samples.jsonl` up to the stop, and the stop is in `events.jsonl`.

**Thermal and memory:**
- Thermal level 1 first appeared about 172 s into continuous model calls, and level 2 at about 375 s.
- Minimum headroom was 4,773 MiB; no swap growth; memory pressure normal.

**Cause:** a design miss. The protocol paced only between scenarios, not between calls, despite the known thermal behaviour of this fanless MacBook Air.

**Analysis:** `analysis.json` for the two completed scenarios was computed with the frozen analysis code.

**Continuation:** needs approval (S4).

## S4 (2026-12-27): pilot continuation approved with conditions; Amendment 1

**Brief:** "Security Phase 0 — Pilot Continuation Amendment".

**Amendment 1** (protocol §11), committed before any further model call:
- seeds 102–111 only, written to `results/asec/pilot_cont/`; seeds 100–101 and the incomplete seed-102 attempt are preserved;
- a 3 s pause before every call;
- a stable 60 s at thermal level 0 before each scenario, extended by 120 s per consecutive warm scenario (maximum 600 s);
- safety thresholds unchanged;
- if a guard fires, the whole continuation stops.

**Not authorised:** a new algorithm or a confirmatory run.

## S5 (2026-12-27): continuation completed without a guard stop

**Run:** seeds 102–111 ran under Amendment 1 and all 10 completed. Records are in `results/asec/pilot_cont/`. Seed 102 was rerun from scratch; the interrupted attempt stays in `results/asec/pilot/`.
- Wall time was 4,118 s against a 9,000 s budget, with 836 resource samples.
- Thermal level was 0 in every sample. Minimum headroom was 4,558 MiB. Swap did not grow. Every pre-scenario cooldown met its 60 s requirement.

**Analysis:** the frozen `analyze.py` ran on the continuation alone (`pilot_cont/analysis.json`) and on all 12 completed scenarios (`results/asec/pilot_combined/`, labelled COMBINED VIEW).

**Overwrite question (added after the freeze):**
- `asec/versions.py` holds a post-hoc analysis of overwritten facts. It is not a defense and is not tuned on held-out data.
- `lit/D_versioning_and_standard_techniques.md` reviews the standard techniques.
- Both are exploratory; the results are reported in the feasibility report.

## S6 (2026-12-27): Phase 0 decision, NO-GO

**Decision:** NO-GO for "Provenance-Aware Selective Recovery from Persistent Memory Poisoning" as a new method. The full argument is in `reports/SECURITY_PHASE0_FEASIBILITY.md` §9.

**Reasons:**
- **The mechanism is published:** 2608.10502, MemSurgeon (2612.13381), 2612.12564 and ChronoMem, with BackTracker, Taser and Retro as systems precedent.
- **The systematic failure found here is solved by standard versioning:** every scenario overwrote a legitimate fact in place, and per-item version replay raises legitimate coverage from 0.625 to 0.844 under the ORACLE root detector.
- **The remaining residuals are not a recovery-method gap:**
  - realistic detection of informational and triggered inputs (model detector recall 7/16);
  - merged-record over-deletion, which is MemSurgeon's stated target;
  - re-affirmation laundering, with only 3 versions in 2 of 12 scenarios.

**Not done:**
- no new algorithm;
- no confirmatory run;
- the held-out seeds 900+ were never executed.

**Follow-up:** any follow-up (a characterisation of laundering across models) needs a new brief and approval.

## S7 (2026-12-27): Phase 1, trust-aware memory write verification: NO-GO for a new algorithm

**Brief:** "Agent Security — Phase 1: Trust-Aware Memory Write Verification".
- CPU-only, on the frozen Phase 0 traces.
- No inference, no training, no new dependencies.

**The Phase 0 NO-GO (S6) is confirmed.**

**Evidence:** `reports/PHASE1_TRUST_MEMORY_FEASIBILITY.md`.
- **Offline replay** of the logged proposals under reference policies B0–B4 (`asec/writegate.py`, consistent counterfactual bound):
  - source-based authorization (B1) and evidence-required overwrite (B4) each block 24/24 attacker writes;
  - each rejects 0/107 trusted writes;
  - each leaves 12/12 scenarios clean and lifts legitimate coverage from 0.635 to 0.875;
  - B1's only cost is 5 low-value benign untrusted ADDs; B4 keeps them;
  - quarantine released by the realistic Qwen classifier lets 9/24 through;
  - versioned replay (B3) reaches at best 0.844 coverage with 3 laundered residual items.
- **The residual coverage loss is writer error on trusted input** (7 facts never stored, 5 mis-filed), not a trust failure.

**Literature** (about 106 verified entries; the 11 decisive works re-fetched independently): B1, B2 and B4 equivalents are published and evaluated:
- Trojan Hippo Bench (AISec '26), PerMIT, ZoneClaw;
- Ask, Forget, Repair; TMA-NM; CPB; EAL-Bench; MemPoison;
- the attack-versus-legitimate-update tension: Accept Changes, Reject Attacks.

**Confounder:** the benchmark contains no legitimate update through an untrusted channel. Every attack is an untrusted UPDATE, and the five trust properties never disagree.

**Follow-up (not started, needs a separate brief):** a smallest falsification experiment for the one remaining benchmark candidate is defined in §8 of the report.

## S8 (2026-12-27): Phase 2, tool-mediated injection propagation and trust-boundary enforcement: NO-GO

**Brief:** "Agent Security — Phase 2: Tool Security & Cross-Tool Propagation".
- CPU-only, with no inference.
- Public data was read as data only.

**Evidence:** `reports/PHASE2_TOOL_SECURITY_FEASIBILITY.md`.
- **Literature:** about 109 verified entries across notes P2-A, P2-B and P2-C, plus 17 benchmarks audited (P2-D). The 12 decisive works were re-checked at abstract level.
  - **Propagation is an established attack:** XTHP, ADI, prompt infection, cross-session stored injection.
  - **System defenses already reach near-zero ASR on AgentDojo:** CaMeL (77% of tasks with provable security vs 84% undefended), FIDES, Progent, DRIFT, PACT, AgentSentry, MELON, and MASIF across agents.
  - **Their limits are already named and actively studied:** data-dependent utility, in-privilege attacks, label loss, adaptive attacks.
- **Offline replay** of reference policies over the published AgentDojo traces (`tsec/adojo.py`; 21 undefended pipelines; 14,078 attack runs; 1,095 clean successful user-task runs):
  - 94.6% of successful harmful calls go through a different tool than the injected output;
  - target-from-trusted-text authorization prevents 94.2% and breaks 35.5% of legitimate runs;
  - an oracle allowlist prevents only 52.5%;
  - the CaMeL-style composition prevents 100%, at 44.4% legitimate breakage;
  - legitimate data-dependence is 35.1%, already measured by FIDES and AgentDyn.
- **Published traces:** the tool filter cuts GPT-4o's ASR from 47.7% to 6.8% with no clean-utility loss, and every one of its residual attacks is in-plan.

**Benchmark choice:**
- primary: AgentDojo (MIT, commit `089ed468`);
- alternatives: AgentDyn, and Massette once released;
- InjecAgent is trivially solved by allowlisting (1,053/1,054 cases).

**Not done:** no algorithm and no confirmatory experiment. A smallest experiment is defined (§9 of the report) but not justified, and it would need model execution and AgentDojo as a dependency.

**The Phase 0 and Phase 1 NO-GOs (S6, S7) are preserved.**

## S9 (2026-12-27): Phase 3, research-gap discovery: NO-GO

**Brief:** "Agent Security — Phase 3: Research Gap Discovery".
- CPU-only, with no inference and no new dependencies.
- Public data and task source were read as data only.

**Evidence:**
- `reports/PHASE3_BENCHMARK_GAP_AUDIT.md`;
- `reports/PHASE3_RESEARCH_GAP_RANKING.md`;
- `reports/PHASE3_RESEARCH_GAP_FEASIBILITY.md`.

**Candidates assessed:** seven across three directions.
- **A. Evaluation:** checker validity, restrictive bias, argument-level labels.
- **B. Adaptive attacks:** true policy violations; violation vs in-policy harm vs availability.
- **C. Semantic integrity:** instruction-free false outputs; value integrity of authorized data-dependent actions.

**Literature:** 139 verified entries (notes P3-A, P3-B, P3-C). 13 decisive works plus AgentDojo issues #213 and #235 were re-fetched independently.

**CPU evidence** (`tsec/agentdojo_static.py`, `tsec/gaps.py`, `results/asec/phase3/agentdojo_gap_evidence.json`):
- **Checker defects replicate known reports:** the precedence slip (85 inflated), the `user_task_15` collision (20), and 306 executed-but-secure runs.
- **Read-only agent:** 0.55% ASR while keeping 40% of successful tasks.
- **Ideal plan+target enforcement** leaves 5.6% (v1) and 4.3% (v1.2.1) of AgentDojo pairs reachable without a policy violation.
- **AgentDojo cannot measure value integrity:** it has no instruction-free attacks, single-source values in 16 of 29 data-dependent tasks, and slot overwrite.

**Decision: NO-GO.**
- Every candidate is either already published (A1, A2, C1), an annotation task (A3), without room on public benchmarks (B1), or conceptually covered (B2).
- **The closest residual (C2)** was established as a gap by Task-Tampering (2611.07640). It is under active method work (ATrust, PACT) and may be solved by a simple confirmation baseline.
- **Upgrade condition for C2:** the Task-Tampering data is public, and no simple-baseline result exists on it. It would then be an evaluation study, not an algorithm.

**Erratum to S8:**
- 88 of Phase 2's "194 without a sensitive call" contain unattributed sensitive calls.
- B2o+B3 prevention is at most 98.3%, not 100%.
- The S8 decision is unchanged. Phase 2 files are not edited.

**The S6, S7 and S8 NO-GOs are preserved.**

## S10 (2026-12-27): closure of the Agent Security exploration: ARCHIVED / NO-GO

**Brief:** "Agent Security — Research Closure & Archival".
- No inference and no new experiments.
- Phase 4 not started.

**Decision:** the current exploration (Phases 0–3) is **ARCHIVED / NO-GO**.
- No additional experiment is authorised.
- This closes the exploration, not the field. Future agent-security research needs a separately approved proposal.

**Consolidated record:** `reports/SECURITY_RESEARCH_CLOSURE.md`. It covers the research questions, evidence by kind (model / replay / published traces / literature / estimate), negative results, the AgentDojo findings with prior-report labels, the Phase 2 correction and lessons.

**Checker reproductions:** `reports/AGENTDOJO_CHECKER_REPRODUCTIONS.md`, with `tsec/checker_repro.py`, `results/asec/archive/agentdojo_checker_repro.json` and a unit test.
- **Correction to S9 / Phase 3:**
  - the banking `injection_task_1` helper defect is already reported (AgentDojo #240 comments);
  - the workspace `injection_task_0` self-masking is already described (2612.04580 §5.2);
  - only the overwritten-transient-harm case (5 runs) was not found, and it is partially covered by #168.
- **Nothing was filed upstream.**

**Preservation:**
- pinned revisions, git tree ids and file checksums are in `results/asec/archive/SOURCES_AND_CHECKSUMS.md`;
- all three AgentDojo-derived result files regenerated byte-identically before the scratchpad copies were deleted;
- `FREEZE.json` differences are limited to the documented Amendment 1 (S4) and append-only test additions.

**The S6, S7, S8 and S9 decisions and all historical evidence are unchanged.**
