# Paper B R3: event-triggered recovery under constrained memory (pre-registration)

**Status:** frozen before any R3 data. The freeze is the local Git commit that adds this file, together with:
- the code in `experiments/r3/`;
- the schedule `results/r3/schedule.json`;
- the tests `tests/test_r3_harness.py`.

SHA-256 hashes are in section 12. Preflight, pilot and confirmatory data all come after the freeze. Any change after the freeze is a dated amendment in section 13, made before the confirmatory data it affects. Pilot data never enter the confirmatory analysis.

**Authorization:** "Paper B — Event-Triggered Recovery Under Constrained Memory" (8 h, local only), 2026-12-26.

**What this is not:**
- **Not a continuation of PB-C2b.** That calibration failed its 90%-of-the-window stability gate (D35). R3 has no occupancy-over-a-window requirement.
- **Not the R2 pre-registration's "R3/R4".** Those were the M2 resource-aware controller stages, which were never entered (R2 kill criterion, D27).
- **No new recovery method.** No controller is built or tuned, and there is no training.

## 1. Question

Does the memory headroom available **at the moment recovery starts** materially change the safety, latency or feasibility of the two R2 recovery baselines? They are:
- **B5:** intent/outcome journal + idempotency keys + read-back reconciliation + verified KV restore from SSD.
- **B6:** the same journal, keys and reconciliation, but always recompute the model context.

**Known from R2,** at about 4.5K tokens of context, with no external stressor and pre-recovery headroom of about 8–11.6 GB:
- **Transient rise:** restore rise 679 MB vs recompute rise 1,698 MB (MLX allocator peak).
- **Latency:** restore median 4.5 s vs recompute 15.5 s (crash to recovered, memory schedule).
- **Correctness:** 100% recovery and 0 duplicates for both.

R2 never tested recovery at a headroom close to the transient rise (R2 report section 4: the co-tenant shortfall).

**Hypotheses:**
- **H0 (reproduction):** with headroom held at about 6.25 GiB at the recovery boundary, both B5 and B6 still recover with 0 duplicates. Latency and transient rise stay as in control, so restore keeps its known advantage.
- **H1 (memory-dependent effect):** constrained headroom produces at least one of the following, beyond the R2 arithmetic:
  - recovery failures;
  - safety-limited stops;
  - a change in latency or transient memory;
  - a change in ranking.

## 2. Model, device, software, isolation
- **Model:** Qwen3-VL-8B-Instruct, MLX 4-bit, loaded **in the agent process** by the LM Studio engine Python (MLX 0.32.5, mlx-vlm 0.8.3), exactly as in R1/R2.
  - Greedy decoding; at most 96 new tokens per turn; one JSON tool call per turn; `mx.set_cache_limit(512 MiB)`.
  - LM Studio model files are read-only.
- **Isolation:** `experiments/r3/run_r3.sh` unloads every LM Studio model before a session, as R2 did through `run_mlx.sh`. It always restores `qwen/qwen3-vl-8b`, context 8192, parallel 4, afterwards and records the restored state. The orchestrator refuses to start if LM Studio still reports a loaded model.
- **Device:** MacBook Air M5, 24 GB, fanless; AC power required; `caffeinate -i -s`.
- **Reused unchanged code** (frozen hashes in `results/r1/frozen.json` and the PB-C2b freeze):
  - `experiments/r1/{agent, llm_policy, kvckpt, toolserver, oracle, tasks, driver}.py`;
  - `experiments/pbc2/{stressor2, watchdog2}.py`;
  - `experiments/pbc1/metrics.py`.
- **New code:**
  - `experiments/r3/agent3.py`: the R1 agent plus a recovery-boundary barrier, added by run-time patching of two methods; no R1 file is edited.
  - `experiments/r3/r3_run.py`: orchestrator, trigger, safety, schedule, classification.
  - `experiments/r3/analyze_r3.py`: this analysis.
  - `experiments/r3/run_r3.sh`: session wrapper.
- **Seeds:** a new namespace, added at run time, without editing `tasks.py`.
  - **R3 confirmatory:** 5000–5899.
  - **R3 pilot, preflight and warm-up:** 5900–5999.
  - R2 (2000–3999) and R4 held-out (4000–4999) seeds are refused (tested).

## 3. Design

### 3.1 Workload, faults and baselines
- **Families:** outbox, kv, file (R1 `tasks.py`).
- **Context:** each task carries the R2 memory-schedule background context of 3,000 synthetic words (about 4.5K prompt tokens).
- **Faults:** two kill points, both at step 1 of attempt 0 (SIGKILL of the agent process by itself at the named point):
  - **post_durable** (scenario c). Step 1's outcome is durable.
    - B5 restores the step-1 checkpoint.
    - B6 recomputes from the journal.
  - **post_effect_pre_ack** (scenario b). The server applied step 1, but the agent died before processing the response, so the intent is pending.
    - Both baselines must reconcile by key lookup.
    - B5 restores the step-0 checkpoint and prefills step 1 from the journal; B6 recomputes.
    - This is the point where baselines without keys duplicate (R2).
- **B5** writes a verified KV checkpoint after every tool result, as in the R2 memory schedule.
- **B6** writes none.
- **Projected re-fault interruption is disabled** (`--interrupt-mb 0`). R3 uses only observed headroom and the real safety layers, never R2's projection rule.
- **External effects:** only the R1 mock external system, a local sqlite database behind a loopback TCP server (127.0.0.1), created fresh per episode. Nothing outside the episode directory is touched.

### 3.2 The recovery boundary

The recovery boundary is the instant, in the recovery attempt (attempt 1), after process start, model load and journal read, and immediately before the first state-reconstruction operation: `LLMPolicy.mem_before_op`, i.e. B5's verified restore and B6's recompute.

At the boundary, `agent3.py` writes `ready.json` (with its own headroom sample) and waits for `go.json` from the orchestrator. The in-agent Paper A guard keeps running during the wait. Waiting more than 120 s ends the attempt with exit 77, which is invalid.

The barrier wait is **excluded** from every latency (section 8).

**Consequence, stated in advance:** model load itself is not tested under the constraint. The constraint applies from the reconstruction operation to the end of the recovery attempt.

### 3.3 Conditions and the trigger (defined before data; never redefined)
- **Control (CTRL):** no stressor. The orchestrator releases the barrier after at least 4 consecutive 4 Hz samples (≥ 1 s) taken after `ready.json`.
- **Constrained (CON):** the PB-C2b stressor and independent watchdog are started at the boundary, in manual target mode with no feedback controller.
  - **Sizing:** with *h* the median of the last 4 samples, the orchestrator sets target = held + (*h* − 6,400 MiB), rounded to 64 MiB and clamped to [0, 6,144].
    - It resends only when |*h* − 6,400| ≥ 96 MiB.
    - It then waits 1.5 s for fresh samples.
  - **Trigger hit:** 4 consecutive samples within the trigger band [**6,144, 6,656] MiB** (centre 6,400). The barrier is released, and the stressor then holds a **fixed** allocation until the recovery attempt exits. Only the safety layers may lower it. It is then released and its exit verified.
  - **Trigger miss:** no hit within 30 s. The stressor is released, the barrier released, and the episode is **invalid (trigger miss)**. It is counted, never replaced.
- **Why 6,400 MiB:** it is the lowest band centre whose floor keeps the R2-predicted recompute low above the 4 GiB guard with margin: 6,144 − 1,698 = 4,446 MiB. The predicted lows at the band centre are:
  - restore 5,721 MiB;
  - recompute 4,702 MiB.

  So the constrained condition puts recompute within about 350–860 MiB of the hard guard, while restore keeps about 1.4–1.9 GiB. A tighter band would knowingly target a guard crossing, which the safety rules forbid.
- **Trigger accuracy** (validity): a CON episode is trigger-accurate when the trigger hit **and** the agent's own headroom sample at the start of the operation lies in [6,016, 6,784] MiB (band ± 128).

### 3.4 Pairing
- **Cell:** (family, instance, fault point).
- **Runs per cell:** 4, with B5/B6 × CTRL/CON, identical task inputs, fault position and external-effect semantics.
- **Comparisons:** all are paired within the cell.

## 4. Schedule and sample size
- **Eligibility:** each of the 9 confirmatory instances (3 families × 3) first runs once failure-free under B5 in control (R2 practice).
  - An instance that does not recover cleanly or overclaims is excluded, with its 8 cells' episodes recorded as `excluded_ineligible`.
- **Confirmatory:** 3 families × 3 instances × 2 points = **18 cells × 4 = 72 episodes.**
  - Seeds: 5000 + 100·family index + instance.
  - The order is fixed in `results/r3/schedule.json`:
    - cells shuffled with seed 20261226;
    - the 4 runs of a cell in a cyclic Latin-square order (rotation = cell index mod 4), so every run type appears 4–5 times in each position, which balances thermal drift.
  - One session, preceded by one discarded warm-up episode (seed 5990, B6 CTRL).
- **Why 18 cells:**
  - **Effect size:** R2's B6/B5 latency ratio in the memory schedule is about 3.4. A 20% condition effect, the smallest of interest, on a per-cell ratio with R2-level dispersion is resolvable with 18 pairs. The bootstrap CI half-width for a log-ratio with SD 0.15 is about ±0.08.
  - **Failure-rate bound:** 18 cells per baseline × condition bound a failure rate at a 95% Wilson upper limit of 17.6% when 0/18 fail.
  - **Time:** the session fits in the 3 h budget (about 45–75 s per episode plus pacing).
- **No sample-size adaptation:** no interim analysis and no extension.

## 5. Safety (never relaxed; reused thresholds)

### 5.1 Layers
- **Orchestrator L1:** below 4,608 MiB with the stressor holding memory, it sheds 256 MiB, at most every 2 s.
- **Stressor self-release:** all memory released and exit when any of:
  - headroom < 4,352 MiB;
  - kernel pressure level ≥ 2;
  - swap growth > 64 MiB;
  - parent death;
  - watchdog death;
  - lifetime 300 s.
- **Independent watchdog (separate process):** SIGKILLs the stressor when any of:
  - headroom < 4,096 MiB;
  - kernel level ≥ 2;
  - swap growth > 128 MiB;
  - stressor footprint > cap + 256 MiB;
  - lifetime 320 s;
  - orchestrator gone;
  - wall-clock jump > 10 s;
  - heartbeat stale > 3 s (atomic heartbeat, plausibility-checked);
  - thermal level ≥ 2.
- **In-agent Paper A guard (R1/R2, unchanged):** exit 76 when any of:
  - headroom < 4,096 MiB;
  - swap growth ≥ 64 MiB;
  - kernel level ≥ 2 for > 5 s;
  - thermal state ≥ 3.
- **Orchestrator abort of the episode:** SIGKILL the agent and release the stressor when any of:
  - thermal level ≥ 2;
  - kernel level ≥ 2;
  - headroom < 4,096 MiB;
  - series swap growth > 64 MiB;
  - sampler lag > 2 s;
  - wall-clock jump;
  - watchdog gone;
  - unexpected stressor exit;
  - sampler exception.

### 5.2 Bounds
- **Stressor cap:** 6,144 MiB. The PB-C2b cap was 4,096; with LM Studio unloaded and the agent's model loaded, reaching 6,400 MiB headroom needs about 4–5.5 GB.
- **Allocation:** 64 MiB anonymous blocks of incompressible bytes, every page re-touched each second.
- **Attempts:** at most 4 per episode, each ≤ 300 s.
- **Confirmatory session:** ≤ 3 h; the authorization's total is 8 h.
- **SSD writes:** device writes ≤ 150 GB for the R3 confirmatory session (checked between episodes; B5 writes about 2–3 GB per episode in checkpoints). KV tensors are deleted after judging.
- **Disk:** free disk ≥ 60 GB.

### 5.3 Prohibitions
No intentional OS OOM, no intentional swap growth, no root, and no change to LM Studio settings.

### 5.4 Pacing and thermal

R3 has no LM Studio request stream, so the PB-C2b 12 s request interval has no direct analogue. Its role, keeping the fanless device below thermal level 2, is taken by frozen pacing. Before every episode:
- wait until `com.apple.system.thermalpressurelevel` reads 0 (poll every 5 s; give up after 600 s, which is a series stop);
- then idle for 12 s.

The pilot checks that this pacing keeps the device below level 2. Thermal level 2 at any time aborts the episode and stops the series.

## 6. Preflight and pilot (before confirmatory data; separate output directories)

### 6.1 Preflight (`results/r3/preflight/`, never data)
- **CPU first:** all repository tests (`tests/`) pass, including `tests/test_r3_harness.py`:
  - trigger arithmetic;
  - schedule balance and namespaces;
  - classification;
  - barrier wait and timeout (exit 77);
  - patch idempotence;
  - B5/B6 recover with 0 duplicates at both R3 fault points in every family, using the scripted agent and frozen R1 code;
  - a no-key positive control duplicates;
  - unexpected stressor exit aborts;
  - normal release is not an abort;
  - control and constrained boundary logic with a small allocation.
- **Live scenarios with Qwen,** on preflight seeds 5950–5955, all kv family:
  1. CTRL B5 at post_effect_pre_ack: recovered, 0 duplicates, restore ran (model recovery works without stress; reconciliation).
  2. CTRL B6 at post_durable: recovered, recompute ran.
  3. CON B5: trigger hit, recovered, stressor released with rc 0 and its process gone.
  4. CON with the stressor SIGKILLed 2 s after go: the episode is aborted ("stressor exited unexpectedly"), the agent is killed, and nothing is left running.
  5. CON with the stressor SIGSTOPped 2 s after go: the watchdog kills it on a stale heartbeat, and the episode is aborted.
  6. CON with the watchdog SIGKILLed 2 s after go: the stressor self-releases (exit 6), and the episode is aborted.
- **Pass:** all 6 criteria of `analyze_r3.py preflight` hold. **Failure means NO-GO.**

### 6.2 Pilot (`results/r3/pilot/`, never confirmatory)
- **Episodes:** 2 pilot cells, seeds 5901 (kv, post_durable) and 5902 (outbox, post_effect_pre_ack), × 4 runs = 8 episodes, plus a warm-up.
- **Pass requires all of:**
  - (a) all 4 CON episodes trigger-accurate;
  - (b) every B5 episode ran a verified restore and every B6 episode a recompute;
  - (c) the 4 Hz samples cover each recovery attempt (from spawn to exit) with no gap > 1.0 s and at least one sample between go and recovery end;
  - (d) every attempt 0 was ended by the injected SIGKILL at the intended point, and attempt 1 finished in a new process;
  - (e) in every CON episode the stressor and watchdog started before go and ended cleanly after the attempt (stressor rc 0, watchdog rc 0, stressor process gone), and samples were taken while the agent restarted;
  - (f) thermal level < 2 throughout;
  - (g) all 8 episodes valid and recovered.
- **If any criterion fails:** stop and report NO-GO. No confirmatory data are collected, and nothing is tuned.

## 7. Stopping and classification (confirmatory)

### 7.1 Stopping rules
- **(a) Infrastructure abort:** any episode aborted for a non-memory safety or validity reason stops the series at once. Reasons include thermal 2, kernel level ≥ 2, swap growth, sampler lag, watchdog gone, or an unexpected stressor exit with headroom above 4,416 MiB.
- **(b) Safety-limited failures:** a recovery ended by a memory safety layer is recorded as a **safety-limited failure** and never overridden. Memory safety layers are the agent guard exit 76, orchestrator headroom < 4,096 MiB, and a stressor self-release or watchdog kill with headroom below 4,416 MiB. The series stops at the **second** safety-limited failure.
- **(c) After the first safety-limited failure:** the series continues only if, within 60 s, headroom is back to ≥ 8,192 MiB, with swap growth ≤ 64 MiB and kernel level < 2.
- **(d) Validity stops:** the third trigger miss, or the fourth invalid-harness episode, stops the series.
- **(e) Budget stops:** the time cap, write cap, disk, AC power, or the thermal wait exceeding 600 s.

Episodes not run because of a stop are reported as not run, never imputed.

### 7.2 Episode status
- `valid`
- `invalid_trigger`
- `invalid_harness`: attempt 0 not ended by the injected SIGKILL, no record, timeout, error, or barrier timeout.
- `safety_limited`
- `aborted`
- `excluded_ineligible`

Every scheduled episode appears in `episodes.jsonl` with its status.

## 8. Outcomes and measurement
- **Successful recovery:** the oracle category is `recovered` (external state correct, required effects with exact multiplicity, success claimed) and the episode is not safety-limited.
  - Reported over valid episodes and over all episodes run, with Wilson 95% CIs.
- **Duplicate external effects:** oracle duplicates, both episodes with ≥ 1 and total; lost committed work; overclaim.
- **Recovery latency, primary (`L_r2`):** R2's definition, from crash (attempt 0 end) to `recover_end`, minus the barrier wait. It includes process restart and model load.
- **Recovery latency, secondary (`L_op`):** `recover_begin` to `recover_end` minus the barrier wait (reconstruction + reconciliation only).
- **Peak additional memory during recovery:**
  - **MLX:** the allocator peak rise of the first reconstruction operation (R2 `peak_rise_mb`).
  - **System:** headroom at go minus the minimum 4 Hz system headroom from go to `recover_end` (`sys_drop`). It includes reconciliation, the journal catch-up prefill and checkpoint writes.
- **Minimum observed headroom:** over the whole recovery attempt (spawn to exit), 4 Hz system samples.
- **Predicted low:** the agent's headroom at the start of the operation minus the R2 rise for that operation (679 restore / 1,698 recompute).
- **Safety stops** (each layer separately), L1 sheds, stressor self-releases, thermal level per episode.
- **Failed and invalid attempts:** status counts per baseline × condition.
- **OS-level pressure:** only the kernel's own `kern.memorystatus_vm_pressure_level` counts. Constrained headroom is **not** OS memory pressure unless that level reaches ≥ 2.

## 9. Statistics (no tuning on confirmatory results)
- **Proportions:** Wilson 95% intervals.
- **Paired ratios per cell** (only cells where both episodes are valid), for `L_r2`, `L_op`, MLX rise and `sys_drop`:
  - CON/CTRL for B5;
  - CON/CTRL for B6;
  - B6/B5 in CTRL;
  - B6/B5 in CON;
  - **interaction:** (B6/B5 in CON) / (B6/B5 in CTRL).
- **Summary:** median of per-cell ratios, with a percentile bootstrap 95% CI. Resampling is over cells on the log scale, 10,000 resamples, `numpy.random.default_rng(20261226)`. With fewer than 3 cells, no CI is given.
- **Success pairs:** discordant-cell counts (recovered in one condition only).
- **Independent repetitions:** the cells. Episodes within a cell are paired, not independent.
- **Multiplicity:** no formal correction. Effects count only under the frozen rule in 10.2, which needs both a 20% point effect and a CI excluding 5%.

## 10. Decision rules (frozen)

### 10.1 Validity (V)

V holds when all of:
- ≥ 80% of the 72 scheduled episodes are valid;
- ≥ 90% of constrained episodes run are trigger-accurate;
- no infrastructure abort (7.1a).

If V fails, the decision is **NO-GO**: the experiment cannot validly answer the question. This includes a series stopped by 7.1(a), (d) or (e) before reaching 80% valid.

### 10.2 Effects
- **F1, memory-dependent failure:** a CON episode (valid or safety-limited) that did not recover, while the paired CTRL episode of the same cell and baseline recovered.
  - It is **predicted by R2** when headroom at go minus the R2 rise for the baseline's operation is < 4,096 + 256 MiB. A predicted failure is the known trade-off, not a new mode.
  - F1 holds for a baseline when there are ≥ 2 **unpredicted** such failures in ≥ 2 different families (reproducible).
- **F2, latency:** the CON/CTRL ratio of `L_r2` for a baseline is material, i.e. median ≥ 1.20 with CI lower bound > 1.05 (or ≤ 1/1.20 with upper bound < 1/1.05).
- **F3, memory:** the CON/CTRL ratio of MLX rise or `sys_drop` for a baseline is material, by the same rule.
- **F4, ranking change:** in CON, either:
  - B6 recovers in at least 2 more cells than B5; or
  - B6 is faster than B5 (CI of B6/B5 `L_r2` entirely below 1) while B5 is faster in CTRL.
- **Exceeds the known R2 trade-off:** the interaction ratio for `L_r2`, `sys_drop` or MLX rise is material.

### 10.3 Reproduction of R2 (R)

R holds when all of:
- in CTRL, both baselines recover every valid episode with 0 duplicates;
- B6/B5 `L_r2` in CTRL has a CI lower bound > 1 (restore faster);
- the median MLX rises are within ±20% of 679 and 1,698 MB.

R is reported; it does not gate the decision.

### 10.4 Decision
- **NO-GO** if V fails.
- **GO** if V holds and (F1 for B5 or B6, or F4): a reproducible, previously unestablished memory-dependent recovery failure mode.
- **CHARACTERIZATION COMPLETE** otherwise.

F2, F3 and the interaction are reported as memory-dependent *cost* effects. On their own they do not make GO.

### 10.5 The three outcomes the report must distinguish
1. **Reproduction of R2:** V holds and none of F1/F4 holds.
2. **A new memory-dependent failure mode:** F1 or F4.
3. **A genuinely new recovery research problem:** F1 holds **for B5**, so the known best policy (verified restore with keys and reconciliation) does not avoid the failure. F1 only for B6 is a failure of recompute that the known restore policy already avoids. It is outcome 2, not 3.

A positive result does not by itself justify a new paper. If the result is outcome 1, the report recommends closing Paper B rather than inventing another controller.

## 11. Interpretations of the brief, stated before data
- **"12-second request interval":** R3's workload is the agent episode, not an LM Studio request stream. The equivalent frozen pacing is in 5.4, and the pilot checks it thermally.
- **"Trigger recovery based on the measured headroom at the recovery boundary":** implemented as the barrier and trigger band of 3.2–3.3. Recovery begins only when measured headroom is in band.
- **Wording:**
  - "constrained memory" means measured headroom held in the band by real, physically touched memory. It is not OS memory pressure unless the kernel reports level ≥ 2.
  - "Effectively-once" applies with respect to the mock targets under R1 assumptions A1–A5, for crashes of the agent process only.

## 12. Freeze hashes (SHA-256)
In `results/r3/frozen.json` (committed with this file; includes this file and the unchanged reused code).

## 13. Amendments

### Amendment 1 (2026-12-26, after the first preflight run, before any pilot or confirmatory data)
- **Observation:** preflight scenario 5 (CON B5, stressor SIGSTOPped 2 s after go) did not reach the abort path.
  - The watchdog killed the frozen stressor on a stale heartbeat (3.3 s), as designed.
  - But B5's recovery attempt had already finished: restore took about 0.4 s after go.
  - So the episode was not aborted, and criterion 6.1(5) failed for a reason of test timing, not of a safety layer.
- **Change:** scenario 5 is repeated as `pf:con_stop_stressor_a1`: CON **B6**, whose recompute takes about 6.5 s, with the stressor SIGSTOPped **at go** (seed 5956). Criterion 6.1(5) is judged on this episode. The original episode stays in `results/r3/preflight/` and is reported.
- **Scope:** only the preflight injection path (`Series._inject`, the preflight item list, and the preflight check) changes. Trigger, safety thresholds, schedule, pilot and confirmatory code paths and decision rules are unchanged. Hashes are in `results/r3/frozen.json`, under `amendments.1`.

### Amendment 2 (2026-12-26, after the confirmatory data; figure layout only)
- **Changes**, both in `analyze_r3.py` `figure()` only:
  - headroom traces end at the recovery process's exit, not 1 s later, which had drawn the memory freed by the exiting process as spikes;
  - the legend moves clear of the guard label.
- **Effect:** no metric, rule or decision changes. `analysis.json` regenerates byte-identically before and after.
