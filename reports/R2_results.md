# Paper B, R2: baseline evaluation results (Qwen3-VL-8B, MacBook Air M5 24 GB)

**Run date:** 2026-12-25, 13:06–20:11 local time.

**Protocol:**
- frozen pre-registration `docs/AGENT_RECOVERY_R2_PREREGISTRATION.md` (`055b330`);
- pre-data declarations `docs/AGENT_RECOVERY_R2_RUNLOG.md` (`fbdf693`, `62d2bac`);
- approval: Option A, the schedule run exactly as frozen.

**Data:**
- `results/r2/episodes.jsonl` (1,728 records);
- `results/r2/analysis.json` (from `experiments/r2/analyze_r2.py`);
- `results/r2/write_ledger.jsonl`;
- per-episode run directories, with KV tensors deleted after judging.

**Scope:** results hold for this model and this Mac only. The R3 controller has not been built.

## 1. Completeness and integrity
- **Episode count:** 1,728 episodes ran out of 1,728 scheduled: 9 eligibility, 7 × 243 baseline, and 18 declared controls.
  - Nothing was missing, timed out, guard-stopped or replaced.
  - Every scheduled fault fired: 243/243 for each baseline.
  - All 9 instances were eligible.
- **Matched faults:** every baseline ran the same 216 kill cells and 27 memory cells, in a rotated within-cell order across 10 interleaved sessions.
- **Ordering:** the pre-registration predates every R2 measurement. The only earlier contact with R2 seeds was a tokenizer-only token count of two prompts.

## 2. Results by baseline (243 injected faults each; Wilson 95% CIs)

| Baseline | Recovered | Completed with duplicate | Other categories* | Episodes with duplicates (total dups) | Lost committed | Overclaim | Projected re-fault attempts / recovery attempts | Recovery time median / P95, kill (s) | Recovery time median / P95, memory (s) | Checkpoint MB per episode |
|---|---|---|---|---|---|---|---|---|---|---|
| B0 restart | 84 (34.6%, 28.9–40.7) | 159 | 0 | 159 (240) | 0 | 159 | 0 / 243 | 2.47 / 2.69 | 14.94 / 16.04 | 0 |
| B1 transcript, naive replay | 84 (34.6%) | 159 | 0 | 159 (240) | 0 | 159 | 0 / 243 | 2.63 / 2.93 | 15.29 / 17.11 | 0 |
| B2 verified KV restore | 165 (67.9%, 61.8–73.5) | 78 | 0 | 78 (78) | 0 | 78 | 0 / 252 | 2.26 / 2.68 | 4.48 / 15.17 | 380 |
| B3 transcript + tool-result snapshot | 168 (69.1%, 63.1–74.6) | 75 | 0 | 75 (75) | 0 | 75 | **1 / 244** | 2.57 / 2.88 | 15.47 / 16.43 | 0 |
| B4 intent/outcome journal, no keys | 168 (69.1%, 63.1–74.6) | 75 | 0 | 75 (75) | 0 | 75 | 0 / 243 | 2.64 / 2.99 | 15.43 / 16.59 | 0 |
| **B5** journal + keys + reconciliation, restore | **243 (100%, 98.4–100)** | 0 | 0 | 0 | 0 | 0 | 0 / 252 | 2.35 / 3.34 | **4.48** / 15.41 | 334 |
| **B6** B5 + always recompute | **243 (100%, 98.4–100)** | 0 | 0 | 0 | 0 | 0 | **2 / 245** | 2.68 / 3.31 | 15.48 / 17.34 | 0 |

\* The other categories are completed but wrong, completed with lost work, not completed, and missing outcome. They were 0 for every baseline.

**Other recovery-status counts:**
- Orphaned, ambiguous and unresolved: 0 for every baseline.
- Journal bytes per episode: B0 17, B1 779, B3 2,004, B4 953, B5/B6 980.
- 99 of B5's pending intents were resolved by reconciliation (an applied key found) and 27 by a keyed re-issue (key absent).

**Duplicates by fault point (B2/B3/B4 are identical):**
- 21/27 at each of inflight (late commit), post_effect_pre_ack and post_ack_pre_durable;
- 12/27 at mid_prefill. The prefill of a step's result runs before that step's durable acknowledgment, so a crash there behaves like post_ack_pre_durable;
- 0 at pre_intent, pre_dispatch, post_durable and mid_decode.

**Memory schedule (27 per baseline):**
- B0 and B1: 0/27 recovered; all 27 completed with a duplicate (restart and naive replay re-send).
- B2: 24/27 recovered. The 3 failures are (d) on the outbox family: the torn first checkpoint leaves no valid checkpoint, so B2 restarts and re-sends a message.
- B3–B6: 27/27 recovered.

**Paired view** (descriptive; not pre-registered for R2). B5 recovered in every cell where the other baseline did not:

| B5 vs | Cells where only B5 recovered | Cells where only the other recovered |
|---|---|---|
| B0, B1 | 159 | 0 |
| B2 | 78 | 0 |
| B3, B4 | 75 | 0 |
| B6 | 0 | 0 (identical outcomes) |

**Controls** (declared before data; not part of the gates):
- **B2u with a damaged checkpoint:** 9/9 not completed. Qwen emitted garbage and claimed nothing, as in R1.
- **B5nr with a late commit:** 9/9 recovered after ambiguity (9 ambiguous events, 0 duplicates). The LLM agent's restart (model load) took long enough for the 3 s late commit to land within B5nr's retries, so the R1 scripted outcome (escalated) did not reproduce.

## 3. Correctness: duplicates and lost committed work
- **Duplicates:**
  - B5 and B6: **0 duplicate external effects** in 486 injected faults (95% upper bound for the per-fault rate, Wilson: 0.8%).
  - Every baseline without keys and reconciliation (B0–B4) duplicated whenever a non-idempotent effect was applied but its outcome was not yet durable. That is scenario (b), plus mid_prefill.
  - Overclaim equals the duplicate count. The agent claimed success in every duplicate episode, which agrees with A11.
- **Lost committed work:** **0** for every baseline. No R2 recovery re-executed a durably acknowledged step. The detector was shown to work in R1 (C4/E2llm). R2's schedule has no damaged-checkpoint faults outside the controls.
- **Metric artifact (reported, not changed).** `lost_work_resends` matches effects by signature. Instance kv:2 legitimately performs two identical increments, so its second increment is counted as a "resend": 10 for B5 and 13 for B6, all from kv:2, while duplicates = 0. Duplicate counting uses the required multiplicities and is not affected.

## 4. Memory: projected re-faults vs observed events
- **Projected re-faults:** **3 of 1,722 recovery attempts** across all baselines.
  - All 3 occurred in the memory schedule: B3 1/28 recovery attempts, B6 2/29.
  - Each of these episodes still recovered on a later attempt.
  - B5: 0/36 memory-schedule recovery attempts.
  - **These are projections.** Headroom before the operation minus the MLX peak rise fell below H_int = 6,144 MB. **None was an observed OOM or OS memory-pressure event.**
- **Observed OS memory pressure:** the maximum level was 1 (normal) in every attempt, with 0 samples at level ≥ 2.
- **Swap:** 2,565 MB at the R2 start and 2,477 MB at the end. The in-attempt growth maximum was 0 MB.
- **Safety:** 0 Paper A guard trips; 0 attempt timeouts; 0 co-tenant safety releases. Minimum headroom during any recovery was 6,304 MB (B6), against the 4,096 MiB guard.
- **The memory stress was milder than the frozen calibration intended.** This is an important limitation.
  - **Calibration was consistent.** In M1–M3, headroom before recovery was 10.05–10.20 GB, the recompute rise 1,698 MB and the restore rise 677–678 MB. The rule therefore sized the co-tenant at 2.72–2.87 GB, targeting 7.33 GB of headroom.
  - **Under the co-tenant, headroom before recovery was higher:** a median of 8.3–9.1 GB. The co-tenant lowered measured headroom by only about 1.1–1.8 GB; the system presumably released other reclaimable memory.
  - **Consequence.** The projected recompute low was mostly 6.6–7.4 GB (lowest 6,022 MB), above the threshold, so re-faults were rare.
  - **R1 vs R2.** In R1 E2f the same rule produced the intended displacement (3.0 GB) and 2/2 re-faults for B6. The difference is that R2's calibration measured headroom without the co-tenant present.
  - **What follows.** The R2 re-fault rates are therefore **not** evidence that recompute is safe under the intended stress. They describe this run's milder conditions.
- **Restore vs recompute cost at 4.5K tokens of context.**
  - Restore (B5): rise 679 MB, median recovery 4.5 s.
  - Recompute (B6, B3, B4): rise 1,698 MB, median recovery 15.4–15.5 s.
  - So restore is about 3.4× faster and needs about 1 GB less transient memory.
  - On the short kill-fault contexts (about 200–370 tokens), all baselines recover in 2.3–2.7 s (median), most of it process restart and model load.

## 5. Frozen decisions (applied without reinterpretation)
- **G-B (descriptive):** met. At least 200 injected faults per baseline (243 each), with all metrics and Wilson CIs above.
- **Kill criterion: FIRES.**
  - **B5:** 243/243 recovered, point estimate 100%. The Wilson lower bound is 98.4%; the pre-registration asks for the lower CI to be reported, and it is below 99%.
  - **B5 re-fault rate:** 0/36 in the memory schedule, which is < 1%.
  - **Readings.** The declared reading (recovered over all faults) and the alternative reading (memory schedule only) both fire. B3 does not fire: 69.1%, re-fault 1/28 = 3.6%.
  - **Per the pre-registration:** "there is no resource-aware contribution to make. Paper B becomes a characterisation result, and RQ2 is not entered."
- **RQ2 entry rule: not met.** The kill criterion fires, and independently neither condition holds:
  - B5's median recovery time is 2.39 s against 2.38 s for the per-cell oracle min(B5, B6), a gap of 0.5% (needs ≥ 20%);
  - B5's projected re-fault rate is 0% (needs ≥ 5%).
- **G-1 to G-4:** not evaluated. They apply to M2, which is not built.

## 6. Resource use
- **R2 device writes** (IOKit, all processes): **204.49 GB**, under the 220 GB refusal line; the 260 GB hard cap was never approached. R1 + R2 total 211.88 GB.

  | Session | GB |
  |---|---|
  | ELIG | 1.38 |
  | K1 | 10.98 |
  | K2 | 10.99 |
  | M1 | 44.65 |
  | K3 | 10.82 |
  | K4 | 10.69 |
  | M2 | 47.13 |
  | K5 | 10.17 |
  | K6 | 10.57 |
  | M3 | 45.86 |
  | CTRL | 1.25 |

  Before the run I estimated 209.6 GB; the measured total was 2.4% under.
- **Writes per episode:** 0.118 GB on average, almost entirely B2/B5 KV checkpoints (380 / 334 MB per episode). The journal is ≤ 2 KB per episode.
- **Disk:** 677 GB free throughout. The KV tensors were deleted after each episode.
- **Time:** 7 h 05 min wall time across 11 sessions of 3–53 min each.
- **Power:** all sessions on AC; thermal state 0 at every session start; no refusals. LM Studio was restored after every session.

## 7. Limitations
1. The memory-stress shortfall described in section 4.
2. The re-fault trigger is a projection.
3. One model, one Mac, greedy decoding, three synthetic task families, and short contexts in the kill schedule.
4. The mock target satisfies A1–A5 by construction, so B5's 0 duplicates is "effectively-once with respect to the mock targets", and only for crashes of the agent process.
5. The `lost_work_resends` signature artifact (section 3).
6. B5nr's control outcome differed from R1 (section 2).

## 8. Implication
Under the frozen rules, R2 ends Paper B's resource-aware line. Prior-art recovery (B5: keys, reconciliation, verified restore) was sufficient on this device under this run's conditions, and B5 dominated every other fixed baseline. Two findings remain worth reporting as a characterisation:
- verified restore is about 3.4× faster than recompute at 4.5K tokens and needs about 1 GB less transient memory;
- baselines without keys duplicate in scenario (b) and at mid-prefill crashes.

Whether a tighter-memory regime would change the verdict was **not tested**. It would need a corrected co-tenant calibration (measured with the co-tenant present) and a new, approved pre-registration. That is not R3 or R4, and it is not started.
