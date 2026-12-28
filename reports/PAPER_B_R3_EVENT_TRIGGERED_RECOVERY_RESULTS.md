# Paper B R3: event-triggered recovery under constrained memory (results)

**Decision (frozen rules, applied without reinterpretation): CHARACTERIZATION COMPLETE.** The experiment validly answered its question:
- 72/72 episodes were valid;
- every constrained trigger was accurate;
- there were no safety stops.

Holding measured headroom at about 6.25 GiB at the recovery boundary changed neither the success of B5 or B6, nor their ranking. It reproduced the known R2 trade-off: verified KV restore is faster and needs about 1 GB less transient memory than recompute. No memory-dependent failure mode was found. **Recommendation:** close Paper B as a characterisation result. Do not build another controller.

**Basis:**
- **Run:** 2026-12-26, 21:54–22:54 local time. MacBook Air M5 (24 GB, fanless), Qwen3-VL-8B MLX 4-bit loaded in the agent process (as in R2).
- **Protocol:** `docs/PAPER_B_R3_EVENT_TRIGGERED_RECOVERY_PROTOCOL.md`, frozen at `e5c682c`, with two amendments:
  - Amendment 1: preflight only, before any pilot or confirmatory data (`764cc7cf`);
  - Amendment 2: figure layout only, after the data, with no metric or rule changed.
- **Data:** `results/r3/confirm/` (`episodes.jsonl`, `samples.jsonl` at 4 Hz, `events.jsonl`, per-episode run directories without KV tensors, `analysis.json`, `fig_r3_recovery.png`).
- **Earlier steps:** preflight in `results/r3/preflight/`; pilot in `results/r3/pilot/`. Neither enters this analysis.
- **Reproduce:** `.venv/bin/python experiments/r3/analyze_r3.py confirm` regenerates `analysis.json` byte-identically.

**Scope:** one model, one Mac, three synthetic task families, about 4.5K tokens of context, and mock external effects only. "Constrained memory" means measured headroom held in band by real, physically touched stressor memory. **It is not OS-level memory pressure:** the kernel pressure level was 1 (normal) in every sample.

## 1. What was run

**Design:**
- **Recovery boundary:** in the recovery process, after model load and journal read, immediately before the first restore or recompute. The agent waited there at a barrier, and the wait is excluded from every latency.
- **Conditions:**
  - **Control:** no stressor.
  - **Constrained:** the PB-C2b stressor and its independent watchdog brought measured headroom into the trigger band [6,144, 6,656] MiB. The barrier opened only after 4 consecutive in-band samples, and the stressor then held a fixed allocation until the recovery process exited.
- **Paired cells:** 18 = 3 families × 3 instances × 2 fault points.
  - **post_durable:** step 1 durable.
  - **post_effect_pre_ack:** step 1 applied by the server but unacknowledged, so reconciliation is needed.
  - Each cell ran B5 and B6 in both conditions, in a balanced order: 72 episodes.

**Before the series:**
- 1 discarded warm-up.
- 9 eligibility episodes: all 9 instances recovered failure-free, none excluded.

**Steps before confirmatory data:**
1. **CPU tests:** 582/582 pass at the freeze, including the 27 R3 harness tests.
2. **Live preflight** (`1bedb00a`): 6/6 criteria pass.
   - Control B5 restore with reconciliation, and control B6 recompute, recovered.
   - Constrained release: stressor exit rc 0 with its process gone.
   - Stressor SIGKILLed: episode aborted.
   - Stressor frozen: watchdog stale-heartbeat kill (3.1 s), episode aborted.
   - Watchdog killed: stressor self-released (exit 6), episode aborted.
   - Nothing was left running.
   - The first version of the frozen-stressor scenario got its watchdog kill, but B5's recovery had finished before the 3 s window, so the abort path was not exercised. Amendment 1 repeated it with B6 and the stressor frozen at go. The original episode is kept and reported.
3. **Pilot** (`56ebe0e3`): 7/7 criteria pass.
   - 8/8 episodes valid and recovered;
   - 4/4 constrained triggers accurate;
   - both restore and recompute ran;
   - every fault interrupted the intended process;
   - stressor and watchdog clean;
   - thermal level 0 throughout.

## 2. Validity and trigger accuracy

| | Count |
|---|---|
| Scheduled confirmatory episodes | 72 |
| Valid | **72** (100%) |
| Invalid (trigger miss / harness) | 0 / 0 |
| Aborted | 0 |
| Safety-limited | 0 |
| Excluded (ineligible) | 0 |

**Trigger accuracy:** 36/36 constrained episodes (100%; the gate is ≥ 90%).
- **Agent-measured headroom at the start of the operation:** 6,156–6,648 MiB (median about 6,395), all inside the band.
- **Stressor held at go:** 4,608–6,144 MiB, the cap. The cap was reached in 3 episodes, which still hit the band.
- **Barrier wait in constrained episodes:** 7.4–11.4 s, all excluded from latency.

Validity rule V holds.

## 3. Recovery success and duplicate effects

| Baseline / condition | Recovered (Wilson 95%) | Episodes with duplicates | Lost committed work |
|---|---|---|---|
| B5 control | 18/18 (82.4–100%) | 0/18 | 0 |
| B5 constrained | 18/18 (82.4–100%) | 0/18 | 0 |
| B6 control | 18/18 (82.4–100%) | 0/18 | 0 |
| B6 constrained | 18/18 (82.4–100%) | 0/18 | 0 |

There were no discordant cells: no cell recovered in one condition only, and no cell where only B6 or only B5 recovered.

**Duplicates:** 0 duplicate external effects in 72 recoveries, 36 of which passed through a pending, already-applied effect (post_effect_pre_ack). The 95% Wilson upper bound for the per-recovery duplicate rate is 5.1% over all 72; R2's bound, over 486 faults, is tighter. These are "effectively-once with respect to the mock targets", for crashes of the agent process only.

## 4. Latency

`L_r2` is R2's definition (crash to recovered, including process restart and model load) minus the barrier wait. `L_op` covers only reconstruction plus reconciliation.

**Medians (P95):**

| | `L_r2` (s) | `L_op` (s) |
|---|---|---|
| B5 control | 2.38 (2.53) | 0.45 |
| B5 constrained | 2.58 (3.02) | 0.67 |
| B6 control | 8.40 (8.81) | 6.45 |
| B6 constrained | 8.42 (8.75) | 6.50 |

**Paired ratios** (median of per-cell ratios, bootstrap 95% CI over 18 cells):

| Ratio | `L_r2` | `L_op` |
|---|---|---|
| B5 constrained / control | 1.08 (1.03–1.17) | 1.45 (1.21–1.74) |
| B6 constrained / control | 1.01 (0.99–1.02) | 1.01 (0.99–1.02) |
| B6 / B5, control | **3.61 (3.48–3.69)** | 14.6 (12.7–16.8) |
| B6 / B5, constrained | **3.29 (2.99–3.55)** | 10.1 (7.4–13.8) |
| Interaction (constrained ÷ control) | 0.94 (0.86–0.96) | 0.70 (0.58–0.84) |

**Reading:**
- **Recompute:** completely insensitive to the constraint.
- **Restore:** slower under the constraint, by about 0.2 s in median. This comes almost entirely from the post_effect_pre_ack cells, where restore is followed by a journal catch-up prefill and reconciliation: `L_r2` went from 2.44 to 2.88 s and `L_op` from 0.51 to 0.94 s. The post_durable cells moved only 2.28 → 2.38 s.
- **Primary latency:** the effect stays below the frozen materiality rule (F2 needs a ratio ≥ 1.20 with CI above 1.05). F2 does not hold for either baseline.
- **Secondary latency:** the op-level ratio for B5 (1.45) would be material, but it is a secondary measure, worth about 0.2 s in absolute terms.
- **Ranking:** because restore loses a little and recompute nothing, recompute's disadvantage shrinks slightly under the constraint (interaction 0.94). Restore stays more than 3× faster. **The ranking does not change** (F4 does not hold).

**Comparison with R2's absolute latencies:**
- **Matches:** the ordering and the transient memory match R2 (section 5).
- **Does not match:** the absolute recompute time. R2's comparable scenario (f: kill at post_durable, step 1, same context) took a median 15.6 s crash-to-recovered for B6, with the recompute itself at 12.9 s. Here the recompute took 6.45 s at the identical 1,698 MB rise.
- **Not the co-tenant:** R2's B5 cells that recomputed without any co-tenant (scenario d) were just as slow.
- **Plausible cause, unverified:** thermal state. R2 ran episodes back to back; R3 waited for thermal level 0 before every episode.

The restore-vs-recompute latency ratio is therefore about 3.3–3.6× here, against about 5× in R2's scenario f. Both say the same thing: restore is several times faster.

## 5. Memory

| | MLX allocator rise of the operation (MB) | System headroom drop, go → recovered (MB) | Minimum headroom in the recovery attempt (MiB) |
|---|---|---|---|
| B5 control | 674 (670–680) | median 907 | 9,866 |
| B5 constrained | 674 (670–680) | median 669 | 5,006 |
| B6 control | 1,698 (all) | median 1,638 | 9,269 |
| B6 constrained | 1,698 (all) | median 1,557 | **4,545** |

**Reading:**
- **Allocator rise:** identical in both conditions, to the MB. The constraint did not change what MLX allocates (paired ratio 1.000 for both baselines). The rises reproduce R2: 679 and 1,698 MB.
- **B5's system-level drop:** smaller under the constraint (paired ratio 0.74, CI 0.69–0.81). Under the frozen rule this is a material memory *cost* effect (F3 for B5), but in the harmless direction.
  - **Plausible explanations:** the system covers part of the restore from reclaimable memory when headroom is low, as R2 also saw with its co-tenant; and the 4 Hz sampling resolves the roughly 0.45 s restore only coarsely (2 of 36 B5 episodes show a drop of 0).
  - It is reported, not interpreted as a failure.
- **Interaction:** the "exceeds the R2 trade-off" flag for the system drop (interaction 1.28, CI 1.06–1.60) comes from this B5 decrease. Recompute's own drop did not change (ratio 1.00).
- **Closest approach to the guard:** B6 constrained reached 4,545 MiB, 449 MiB above the 4,096 MiB guard. The predicted low (headroom at the operation minus 1,698) was 4,485–4,950 MiB. The orchestrator's soft floor (4,608 MiB) shed 256 MiB of stressor memory in 2 B6 constrained episodes. No other safety layer acted. Restore never came closer than 5,006 MiB.

## 6. Safety and conditions
- **Safety stops:** none.
  - 0 agent guard stops (exit 76);
  - 0 stressor self-releases;
  - 0 watchdog kills;
  - 0 orchestrator aborts;
  - 0 trigger misses.
  - 2 soft-floor sheds (L1), described above.
- **Memory:** kernel pressure level 1 in all 13,548 samples (no OS-level pressure); swap growth 0 MB; stressor release after every constrained episode with exit rc 0, within ≤ 0.09 s.
- **Thermal:**
  - **Before every episode:** level 0, by the frozen pacing.
  - **During the session:** level 1 (moderate) appeared in 192 of 678 thermal readings (28%), in 15 episodes of both conditions. Never level 2.
  - **Confounding:** level 1 is a mild, roughly balanced confound for latency. The cyclic Latin-square order spreads it over conditions.
- **Session:** 58 min wall time (82 episodes including warm-up and eligibility), well inside the 3 h cap; device writes 89.9 GB (cap 150 GB).
- **Afterwards:** LM Studio restored and verified (`qwen/qwen3-vl-8b`, context 8192, parallel 4); no stressor, watchdog or agent process left running.

## 7. Frozen decision rules

| Rule | Result |
|---|---|
| V validity (≥ 80% valid, ≥ 90% trigger-accurate, no infrastructure abort) | **holds** (100%, 100%, 0 aborts) |
| R reproduction of R2 (control 100% recovered and 0 duplicates; restore faster; rises within ±20%) | **holds** |
| F1 reproducible unpredicted memory-dependent failure (B5 / B6) | no / no (0 failures of any kind) |
| F2 material latency change (`L_r2`, B5 / B6) | no / no |
| F3 material memory change (B5 / B6) | yes (B5 system drop smaller, 0.74×) / no |
| F4 ranking change | no |
| Exceeds the R2 trade-off (interaction) | `L_r2` no; MLX rise no; system drop yes (from the B5 decrease) |

**Decision:** V holds, and neither F1 nor F4 holds, so **CHARACTERIZATION COMPLETE**.

## 8. The three outcomes the brief asked to distinguish
1. **Reproducing known R2 results: yes.** Both recovery designs recovered every fault with 0 duplicates in both conditions. Restore is faster, and its transient rise is about 1 GB smaller (674 vs 1,698 MB). The rise is the same whether or not memory is constrained.
2. **A new memory-dependent failure mode: no.**
   - At about 6.25 GiB of headroom at the boundary, recompute came within about 450 MiB of the guard but stayed above it in every episode, as the R2 arithmetic predicts.
   - The only memory-dependent differences are small cost effects: restore with journal catch-up about 0.2–0.4 s slower, and restore's system-level drop smaller. Neither causes a failure or changes the ranking.
3. **A genuinely new recovery research problem: no.** Nothing failed, so the known best policy (keys + reconciliation + verified restore, falling back to recompute) needs no new mechanism under these conditions.

**What remains true but is already known:** recompute's transient (1.7 GB) is what would cross a 4 GiB guard first. From the R2 numbers, at about 5.8 GiB of boundary headroom or less, recompute would be safety-limited while restore would not. R3 did not test that regime, because the frozen safety rules forbid targeting a guard crossing. It is a direct consequence of the already-measured rises, not a new failure mode.

## 9. Limitations
- **Model load:** the constraint was applied after model load, from the reconstruction operation to the end of recovery.
- **Not OS-level pressure:** the kernel never reported it.
- **Scope:** one model, one device, about 4.5K tokens of context, three synthetic task families, mock effects with R1 assumptions A1–A5, and process crashes only.
- **Sampling:** 4 Hz sampling resolves the sub-second restore operation only coarsely. The MLX allocator rise is the precise measure.
- **Thermal:** level 1 occurred in 28% of readings (never 2). Absolute latencies are about 2× lower than R2's for recompute, for a reason not established (thermal state is plausible).
- **Bounds:** 18 cells per baseline × condition bound failure rates only at a 17.6% 95% upper limit per arm. That suffices to exclude a common failure mode, not a rare one.

## 10. Recommendation

Close Paper B as a characterisation result (outcome 1).
- **The publishable content is the characterisation already in R2,** now with one more condition: restore vs recompute cost, the duplicate behaviour of baselines without keys, and the finding that constrained boundary headroom does not change it.
- **No controller:** do not develop another controller or resource-aware recovery policy on this basis. R3 found nothing for one to fix.
- **No new experiment** has been started.
