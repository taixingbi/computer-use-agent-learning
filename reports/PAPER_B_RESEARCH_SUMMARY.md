# Paper B — Resource-Constrained Agent Recovery: research summary (archive)

**Final status (2026-12-27, D37):** **ARCHIVED — CHARACTERIZATION COMPLETE — NOT SUBMITTED.** After this summary was written, PB-C1/C2/C2b (D33–D35, all NO-GO) and R3 (D36, CHARACTERIZATION COMPLETE: no new memory-dependent failure mode) ran. The consolidated, re-verified account is `reports/PAPER_B_FINAL_TECHNICAL_REPORT.md`. The text below is the 2026-12-25 summary, kept as written.

**Status (2026-12-25):** **CLOSED** (D28). R1 validated; R2 complete (1,728 episodes). The registered kill criterion fired; RQ2 was not entered; **NO-GO for R3/R4.** No manuscript exists, and nothing has been submitted.

**Working title:** *Resource-Aware Recovery for On-Device LLM Agents* (`docs/AGENT_RECOVERY_RESEARCH_PROPOSAL.md`). It is now best framed as a **characterisation study**.

**Not to be confused with:**
- the old P2–P3 "memory-layer" candidate, which is NO-GO (D22);
- the new, separate track `research/llm-failure-recovery/`, which shares neither claims nor experiments with this one.

Authoritative records:
- `reports/MEMORY_RECOVERY_FINAL_CLOSURE.md`, `reports/MEMORY_RECOVERY_CLAIM_MATRIX.md`;
- `reports/R2_results.md`, `reports/R1_validation.md`;
- `docs/MEMORY_RECOVERY_DECISION_LOG.md` (index of D25–D28 in `docs/RESEARCH_DECISIONS.md`);
- `docs/AGENT_RECOVERY_R2_PREREGISTRATION.md`.

## 1. Executive summary
- **Question.** When an on-device LLM agent (Qwen3-VL-8B, MLX, 24 GB Mac) crashes mid-task, possibly while a tool call is in flight, can it recover without duplicating or losing side effects, and does a resource-aware choice between restore and recompute matter?
- **Design.** Seven baselines, B0–B6, were compared on 243 matched injected faults each: 216 process kills at 8 fault points, plus 27 memory faults. A loopback mock tool server records an atomic effect ledger, and an independent oracle judges each episode by ledger counts.
- **Recovery and duplicates:**
  - Prior-art recovery **B5** (journal + idempotency keys + reconciliation + verified restore) recovered **243/243** (Wilson 95% 98.4–100), with **0/486** duplicates. B6 also reached 243/243.
  - B0/B1 recovered 84/243, and B2–B4 recovered 165–168.
- **Restore vs recompute:** verified restore was about **3.4×** faster than recompute at about 4.5K tokens (4.5 s vs 15.4 s) and had a smaller peak rise (679 vs 1,698 MB).
- **Re-faults:** projected re-faults were rare (3/1,722), because memory stress was **milder than planned**. The co-tenant displaced only 1.1–1.8 GB against the planned 2.72–2.87 GB.
- **Decision:** the resource-aware controller question (RQ2) was not entered (oracle gap 0.5%; at least 20% needed).
- **Conclusion:** on this device, under the tested conditions, existing recovery techniques were sufficient.

## 2. Claim-to-evidence
Authoritative: `reports/MEMORY_RECOVERY_CLAIM_MATRIX.md` (M1–M16; status E = established, L = limited, H = hypothesis, X = not claimable).

| Claim | Status | Evidence |
|---|---|---|
| B5 recovers all matched faults with 0 duplicates | E (scoped: mock targets, assumptions A1–A5, process-crash durability) | R2 243/243, 0/486 |
| Journals and keys without reconciliation, or restore alone, leave a large residue | E | B2–B4 165–168/243; kill subset 141/216 |
| Verified restore is faster than recompute and has a smaller transient at long context | E (one length) | 4.5 vs 15.4 s; 679 vs 1,698 MB |
| A resource-aware selector beats B5 | not entered | RQ2 gap 0.5% |
| **B5 is a novel algorithm** | **X** | B5 is the prior-art substrate (P1-B3, A11) |
| **Recompute is safe under severe memory pressure** | **X** | That regime was not tested (§3.1 confound) |
| Recompute re-faults more than restore under tight pressure | H1 only | R1 E2f, n = 2 |

## 3. Defensible contributions (modest)
1. **A device-level characterisation.** Ordinary crash-recovery techniques, combined (B5), suffice for single-agent tool tasks on a 24 GB Mac under moderate co-tenant pressure. The partial combinations leave 31–32% of matched faults unrecovered (75–78 of 243).
2. **An independent ledger oracle plus fault-point methodology** for judging recovery by side effects, not by agent self-report. It includes the `replay()` re-check, matched fault schedules and Wilson intervals.
3. **Restore vs recompute costs on device:** latency, peak rise and SSD writes (147,456 B/token; 204 GB written in R2), measured under a guarded harness.
4. **A documented negative and confound:** a calibration rule that measured headroom without the co-tenant under-stressed the system. This is a worked example for future pre-registrations.

## 4. Related-work gaps
Sources: `docs/AGENT_RECOVERY_R0_LITERATURE.md`, `docs/AGENT_RECOVERY_R1_LITERATURE_ADDENDUM.md`.
- The closest prior work is P1 (*Idempotency Is Not Recovery*), A11 (*Where Does Exactly-Once Live?*), A12 (*Measuring Session State Recovery for Crashed LLM Agents*), AgentFaultBench and SecondChance. These already cover journals, keys and session restore as recovery arms.
- **What remains:** on-device, memory-constrained recovery with verified KV restore as an arm, measured under real co-tenant pressure. R2 found no advantage for a resource-aware choice in the regime it reached.
- Most of these items are 2026 preprints and are not peer reviewed.

## 5. Submission readiness and blockers
**Not ready as a full paper, and no manuscript is planned without project-lead approval.**

| Blocker | Note |
|---|---|
| The hypothesised contribution (resource-aware recovery) was not supported | Kill criterion fired; RQ2 not entered |
| Central confound: memory stress milder than planned | Severe-pressure claims are impossible without a new, approved pre-registration (D28 forbids starting one now) |
| Strong overlap with 2026 prior art (P1, A11, A12) | B5 = prior art; the novelty is the device setting and the measurement only |
| One model, one device, synthetic tasks, mock tools | Disclosed |

**Possible outlet, if the project lead wants one:** a short workshop or negative-results note ("prior-art recovery suffices on device under moderate pressure"), or a section or appendix of Paper A. The verified-restore result already appears in Paper A as K4; do not double-count it.

## 6. Reproducibility
- **Code:** `experiments/r1/` (tool server, agent, verified KV checkpoints, oracle, driver, LLM policy, tasks) and `experiments/r2/` (schedule, wrappers with the 220 GB refusal / 260 GB hard cap, and analysis).
- **Analysis only:**
  ```
  .venv/bin/python experiments/r2/analyze_r2.py
  ```
  This reads the committed `results/r2/episodes.jsonl` and rewrites `results/r2/analysis.json`. The rewrite should be byte-identical; check with `git diff --stat results/r2`. `results/r2/prerun_hashes.json` pins the 14 code files that were run.
- **Device runs:** R2 needs about 212 GB of SSD writes, AC power, `caffeinate -i -s`, and the engine Python described in `ENVIRONMENT.md`. Do not re-run without approval.
- **Public release:**
  ```
  .venv/bin/python scripts/release/make_release.py --out <empty dir> --profile full
  ```
  The `paper-a` profile excludes R1/R2. A dry run on 2026-12-25 gave 18,602 files, 585 MB, 0 leaks. **History-free only; never publish the git history.**
