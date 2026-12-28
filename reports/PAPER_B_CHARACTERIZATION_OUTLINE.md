# Paper B: characterisation paper outline and contribution assessment

**Date:** 2026-12-26.
**Working title:** *Resource-Aware Recovery for On-Device LLM Agents*. Suggested descriptive title: *Does On-Device Agent Recovery Need to Be Resource-Aware? A Pre-Registered Characterisation on a 24 GB Laptop*.
**Status:** closed (D27, D28). No manuscript exists, nothing has been submitted, and R3/R4 stay closed. This document plans a write-up only. It adds no experiment.

**Sources, re-verified for this document:**
- `results/r2/analysis.json`, read directly;
- `.venv/bin/python experiments/r2/analyze_r2.py` regenerates `analysis.json` byte-identically, with an empty `git diff`;
- `reports/R2_results.md`, `reports/R1_validation.md`, `reports/MEMORY_RECOVERY_CLAIM_MATRIX.md`, and D25–D28.

## 1. What the evidence supports
| Quantity | What was measured | Result (source) | How it may be stated |
|---|---|---|---|
| **Recovery success** | Oracle category `recovered`, over 243 matched injected faults per baseline (216 process kills at 8 points plus 27 memory faults) | B5 243/243 and B6 243/243 (Wilson 98.4–100). B2 165, B3 168, B4 168. B0 and B1 84 (`analysis.json` baselines) | "Recovered all matched faults", scoped to the mock tool targets under A1–A5 and to agent-process crashes |
| **External side-effect correctness** | Duplicate external effects and lost committed work, from the independent ledger oracle; agent claims are never trusted | B5/B6: 0 duplicates in 486 faults (upper bound 0.8% per fault). B0–B4 duplicate in 75–159 episodes. Overclaim equals duplicates. Lost committed work is 0 everywhere | Report separately from recovery success. A completed task can still be wrong |
| **Recovery latency** | Time to resume, kill vs memory schedule | Kill schedule: median 2.3–2.7 s for all baselines, dominated by process restart and model load. Memory schedule: restore 4.5 s vs recompute 15.4–15.5 s at about 4.5K tokens (about 3.4×) | One context length. Restore over recompute is known qualitatively |
| **Transient memory** | MLX peak rise during recovery | Restore 679 MB vs recompute 1,698 MB | A measured rise; the headroom effect is projected (see the last row) |
| **SSD checkpoint cost** | IOKit device writes, all processes | 147,456 B/token; 334 MB (B5) and 380 MB (B2) per episode; 204.49 GB over R2 | Includes every process's writes. Cost is the device-wear axis |
| **Projected vs observed memory faults** | A projected re-fault is headroom minus the MLX peak rise falling below H_int = 6,144 MB. Observed means OS pressure level, swap growth or guard trips | Projected 3/1,722 attempts (B3 1, B6 2; B5 0/252). **Observed: 0** (maximum pressure level 1, swap growth 0 MB, 0 guard trips) | **Never call a projection an OOM.** No OS out-of-memory or pressure event occurred |

## 2. The limitation the paper must carry: insufficient memory stress
- **What was planned.** The frozen calibration sized the co-tenant at 2.72–2.87 GB to bring headroom to about 7.3 GB.
- **What happened.** The co-tenant lowered measured headroom by only about 1.1–1.8 GB, because the system released other reclaimable memory. The projected recompute low therefore stayed at 6.6–7.4 GB, above the threshold.
- **Cause.** The calibration measured headroom *without* the co-tenant present. In R1 E2f, the same rule achieved 3.0 GB of displacement, and B6 re-faulted 2/2.
- **Consequence.** R2 says nothing about recompute safety under severe pressure (claim M13 = X).
- **Reporting.** This should appear in the abstract, not only in the limitations.

## 3. Publication-form assessment
| Option | Verdict | Reason |
|---|---|---|
| Standalone full characterisation paper | **Not supported** | The hypothesised contribution (resource-aware recovery) was not supported (kill criterion fired; RQ2 not entered). The recovery mechanism B5 is prior art (P1, A11, A12). The key stress regime was not reached. One model, one device, mock tools |
| **Short workshop paper (4–6 pages), negative and characterisation result** | **Supported, recommended if an outlet is wanted** | A clean pre-registered negative result, an oracle methodology, and on-device cost numbers, with the stress shortfall as a worked pre-registration lesson. Reviewer risk: "known techniques work" |
| **Technical report (arXiv)** | **Supported; lowest risk** | Preserves the full gate history and artifact. It can be cited by Paper A and by future work |
| Supporting evidence for future research | Supported in any case | Use the oracle, fault points and calibration lesson as the methods base for any approved tighter-stress study |

**Recommendation:**
- **Primary:** a technical report.
- **Optional:** a short workshop paper. Fitting venues are the ones that welcome negative or measurement results (see `reports/RESEARCH_PUBLICATION_READINESS.md` §2).
- **Do not fold it into Paper A's main claims.** The verified-restore result is already Paper A's K4; at most cite the report.

## 4. Outline (workshop or technical-report length)
1. **Introduction:**
   - on-device agents crash mid-tool-call;
   - question: is resource-aware recovery (choosing restore vs recompute by memory headroom) needed?
   - answer under the tested conditions: no, because prior-art recovery suffices;
   - contribution list, as in §5.
2. **Setting and threat model:**
   - Qwen3-VL-8B 4-bit, MLX, MacBook Air M5 24 GB;
   - loopback mock tool targets with an atomic effect ledger;
   - assumptions A1–A5;
   - agent-process crashes only.
3. **Method:**
   - fault points (8 kill points, 3 memory-fault kinds) and matched schedules;
   - baselines B0–B6, all prior-art compositions;
   - an independent oracle with a `replay()` re-check;
   - pre-registration, the kill criterion and the RQ2 entry rule;
   - safety guards.
4. **Results:**
   - recovery success, then side-effect correctness, as separate tables;
   - duplicates by fault point (mid-prefill behaves like "result received, not durable");
   - overclaim equals duplicates.
5. **Costs:**
   - recovery latency (kill vs memory);
   - transient memory;
   - SSD writes per token and per episode.
6. **Memory faults, projected vs observed:**
   - 3/1,722 projected; 0 observed;
   - the stress shortfall and its cause.
7. **Discussion:** what "sufficient" means here. It holds under moderate pressure only; tighter regimes are untested.
8. **Limitations:**
   - one model and one device;
   - greedy decoding, synthetic tasks, mock targets;
   - in-harness crashes;
   - the `lost_work_resends` signature artifact;
   - the B5nr control differed from R1.
9. **Related work:** P1 (*Idempotency Is Not Recovery*), A11, A12, AgentFaultBench, SecondChance, and the KV restore literature (cross-reference Paper A). Most are 2026 preprints.
10. **Artifact:** `experiments/r1`, `experiments/r2` and the analysis command; the history-free release (`scripts/release/make_release.py --profile full`).

## 5. Defensible contributions (honest scope)
1. **A pre-registered negative result.** On a 24 GB laptop under moderate co-tenant pressure, an ordinary composition of journal, keys, reconciliation and verified restore (B5) recovered every matched fault with 0 duplicates. A resource-aware selector had no room to improve: the oracle gap was 0.5%, against at least 20% needed.
2. **The residue of partial techniques.** Keys without reconciliation, journals alone, or restore alone leave 31–32% of matched faults with a duplicate effect, concentrated where an effect was applied but not yet durable.
3. **Side-effect-first evaluation.** An independent ledger oracle with a re-check, separating "completed" from "correct". The agent claimed success in every duplicate episode.
4. **On-device cost numbers.** Restore vs recompute latency and transient memory at about 4.5K tokens, and SSD writes per token.
5. **A calibration lesson.** Calibrating co-tenant stress without the co-tenant present under-stressed the system. This is concrete guidance for pre-registering memory-pressure studies.

**Not claimable:**
- B5 is novel (M12);
- recompute is safe under severe pressure (M13);
- any projected re-fault was an observed OOM;
- generality beyond one model and one device.

## 6. Reviewer risks
- **"Known techniques work; so what?"** Answer with the pre-registered framing, the side-effect oracle and the on-device cost numbers. Keep the paper short.
- **"The stress regime was missed."** Concede it in the abstract and present the calibration lesson.
- **"Mock tools."** State A1–A5, and frame the results as "effectively-once with respect to the mock targets".
- **Overlap with 2026 preprints (P1, A11, A12).** Cite them prominently and claim only the device setting and the measurements.

## 7. Approval needed before any further step
- Writing the manuscript, and choosing between a technical report and a workshop paper.
- Any tighter-stress study, which would be a new pre-registration. It is not R3 or R4, and it is not started.
- Any submission.
