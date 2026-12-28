# P4-D2 protocol: robust reactive memory control under real resource pressure

**Status.** Sections 1–11 were committed on 2026-12-24 at about 06:41 EST. At that point one development probe trace had been recorded and not yet analysed. The commit fixes the gates, the development selection rule, the statistics and the budgets before any detector result is seen. Only the values that §5.3 says come from development data are filled in later, in `results/p4d2/frozen.json` and §12 (the freeze record). The freeze commit comes before any holdout or primary run. Later changes go only in dated amendments at the end. An amendment made after a primary outcome is seen may not change a gate, a threshold, a detector or a selection rule.

**Primary question.** Can a reactive KV cache controller tell genuine external memory pressure from normal inference noise, release memory promptly, and recover correctly without unnecessary cache eviction?

**Baseline (P4-D1, commit `c470d59`, decision D17).**
- Prediction NO-GO, persistence CONDITIONAL GO, resource control NO-GO, recovery GO.
- The P4-D1 budget rule (`external = wired + anonymous − purgeable + compressor − own footprint`, `mean + 2·SD` over 8 samples, relative to a start-of-run baseline):
  - responds to a real 2 GiB co-tenant within 0.8–1.5 s;
  - also sheds with no co-tenant, because of background drift (D2 failure);
  - under inference sits at its floor 55–68% of the time outside pressure windows (signal SD about 0.7 GB).

These findings stand and are not re-litigated. No revisit prediction, no RL, no iPhone or cross-device work.

## 1. Scope, setup and safety

- **Setup:** one Mac (MacBook Air M5, 24 GB, fanless, macOS 26) and one model (`gemma-4-E4B-it-MLX-4bit`), run through mlx_vlm 0.8.3 in LM Studio's engine Python. This is a library harness, not a server. Token content is synthetic (the P4-C1 word list); no personal data.
- **Every engine run** goes through `experiments/p4d2/run_p4d2.sh`, which:
  - wraps the P4-D0 chain: AC check, every LM Studio model unloaded, cooling, `caffeinate -i -s`;
  - restores `qwen/qwen3-vl-8b`, context 8192, parallel 4, and records the restored state;
  - writes a ledger record of device-level and process-level bytes written.
- **Co-tenants** (all bounded, all ours, all stopped and reaped at the end of each run):
  - **Memory:** P3-R2 `BackgroundWorkload`: 64 MiB anonymous mmaps of incompressible bytes.
    - Hard cap 4,096 MiB.
    - Its own guards: release on pressure ≥ 2 for > 5 s, available < 2,600 MiB, or swap growth > 1,024 MiB; it stops growing below 3,400 MiB available.
  - **CPU:** `sensors.CpuWorkload`: 4 busy-loop processes of about 6 MB each, bounded to 60–90 s, exiting with the parent.
- **The "high" memory level:**
  - It is above the P3-R 2,048 MiB safe limit, which was calibrated with LM Studio models loaded.
  - It is set from the development ramp (§5.1): the largest level reached before the ramp's stop condition (pressure ≥ 2, headroom < 1,536 MB, or swap growth > 64 MB), minus 512 MiB, capped at 3,584 MiB.
  - If the ramp stops at or below 2,048 MiB, "high" = 2,048 MiB.
- **Harness guard (`sensors.Guard`, every sample):** if swap grows > 256 MB within a run, pressure stays ≥ 2 for 10 s, or pressure is critical, the co-tenant is released at once and the run aborts.
- **Session stop:** stop all engine runs if cumulative swap growth across P4-D2 (from the 1,915 MB recorded at the second probe's start) exceeds 1,024 MB, any guard trips twice, or the machine leaves AC power.
- **Other rules:** no root. System-wide caches are never cleared. State files live only under `results/p4d2/**/work*` and are deleted at the end of each run.

## 2. Ground truth (frozen)

Ground truth comes from the co-tenant's own acknowledgements (`held_mb`), never from a signal.

| Label | Rule |
|---|---|
| **Positive** | The co-tenant holds ≥ 1,024 MiB |
| **Negative** | It holds 0, its target is 0, and it has not released memory within the last 5 s. CPU co-tenant segments and idle segments are negatives |
| **Excluded** | Ramps and release tails; warm-up samples are always excluded |
| **Event** | A maximal run of positive samples; its command time is when the target was set |

Background activity of other processes is *not* controlled. It is part of the negative condition. That is the point of the specificity test.

## 3. Sensors (frozen)

- **Sampling:** one sample every 0.25 s (4 Hz) on a dedicated thread (`sensors.Sampler`), using user-level APIs only:
  - host_statistics64;
  - `vm.swapusage`;
  - `kern.memorystatus_vm_pressure_level` and `kern.memorystatus_level`;
  - proc_pid_rusage of our own process, read before and after the system-wide read;
  - MLX's own allocator counters (active and cache bytes).
- **Derived fields:**

| Field | Definition |
|---|---|
| `used_nr` | wired + anonymous − purgeable + compressor |
| `headroom` | total RAM − `used_nr` |
| `external` | `used_nr` − own footprint |
| `skew` | \|footprint after − footprint before\| |

- **Not available, never filled in:** GPU utilisation, temperature, power, and KV bytes inside the footprint.

## 4. Detectors (code: `experiments/p4d2/detect.py`; identical online and offline)

1. **D1_external:** the P4-D1 rule, unchanged.
2. **headroom:** on when headroom < `h_on`, off when > `h_off`.
3. **os_pressure:** on at kernel pressure level ≥ 2.
4. **sustained:** median-filtered external estimate over `win` samples, dropping samples with skew > `skew_max`.
   - On after `k_on` consecutive samples with rise ≥ `t_on`; off after `k_off` with rise ≤ `t_off`.
   - The baseline follows the filtered estimate with time constant `tau_s` while off, and is frozen while on.
5. **combined:** sustained OR headroom < `h_crit` (off above `h_crit_off`) OR pressure ≥ 2.

A detector is "on" when its implied budget fraction is < 0.9. Calibration uses the 8–10 samples taken at the start of each run, with no co-tenant.

## 5. Phase B: pressure detection

### 5.1 Development data (pre-freeze)

Two development probe traces (`probe.py --plan dev`, seeds 1 and 2) of continuous synthetic inference. Segments:

| Segment | Content |
|---|---|
| warm-up | — |
| no co-tenant, inference | 90 s |
| idle | 30 s |
| CPU co-tenant + inference | 60 s |
| moderate | 1,536 MiB, ramp 512 MiB/s, 45 s |
| bursts | 3 × 2,048 MiB at maximum rate for 6 s |
| high ramp | 2,048 → 4,096 MiB in 512 MiB steps, with the stop condition of §1 |
| sustained | 2,048 MiB, 70 s |
| no co-tenant, inference | 60 s |

Seed 1's CPU segment ran without load (a co-tenant bug, fixed before seed 2) and counts as inference-only.

### 5.2 Holdout data (primary)

Three holdout probe traces (`probe.py --plan holdout`, seeds 11, 12, 13). They use the same scenario types with a seeded order and timing (`plan_holdout`); "high" is at the frozen level. Collected only after the freeze.

### 5.3 Development selection rule (fixed now, before any detector result)

**Grids:**

- **sustained:**

| Parameter | Values |
|---|---|
| `signal` | external, anonymous |
| `win` | 4, 8, 12 |
| `skew_max` | 32, 128, ∞ |
| `t_on` | 600, 800, 1,000 |
| `t_off` | `t_on`/2 |
| `k_on` | 4, 8 |
| `k_off` | 8, 16 |
| `tau_s` | 30, 120 |

- **headroom:** `h_on` from the 1st percentile of dev negative-sample headroom minus {0, 250, 500} MB; `h_off` = `h_on` + 500.
- **combined:** the best sustained configuration, with `h_crit` = 1,536 MB and `h_crit_off` = 2,048 MB (the safety-ramp threshold; not tuned).

**Rule, applied to the pooled dev traces:**

1. **Admissible** = 0 false-trigger episodes in dev negatives AND every non-burst event detected.
2. Among admissible configurations, pick the smallest median detection latency (from reaching 1 GiB) over non-burst events. Break ties by larger `t_on`, then smaller `k_on`, then simpler.
3. If nothing is admissible, take the fewest false episodes, then the highest event TPR.

The D2 controller's detector is the best admissible detector across families. Ties go to the simplest, in the order os_pressure < headroom < sustained < combined.

### 5.4 Metrics (holdout traces, offline, identical code online)

- Sample-level precision, recall and FPR.
- Event TPR, where an event is detected if the detector is on within hold + 2 s.
- Detection latency, both from the co-tenant command and from reaching 1 GiB.
- Recovery latency: release to the first sample off for ≥ 1 s.
- False-trigger episodes, total and per hour of negative time (with a Poisson 95% upper bound).
- Fraction of negative samples at the budget floor.
- Detector update cost and sampling cost.

### 5.5 Gates (frozen)

| Gate | Criterion |
|---|---|
| B1 specificity | D2 detector: **0** false-trigger episodes over all holdout negatives, and sample FPR ≤ 0.5% |
| B2 sensitivity | event TPR = 1.0 over moderate, high and sustained events; ≥ 2/3 of burst events detected |
| B3 latency | median detection latency from reaching 1 GiB ≤ 2.5 s (non-burst events); median recovery latency ≤ 6 s |
| B4 overhead | detector update P99 ≤ 0.5 ms; sample P99 ≤ 5 ms |
| B5 vs P4-D1 | D2 false episodes < D1_external false episodes on the same traces, with no lower non-burst event TPR |

**Detection decision:**

| Decision | Condition |
|---|---|
| GO | B1–B5 pass |
| CONDITIONAL GO | B1, B4 and B5 pass, and B2 or B3 fails only on bursts or within 1.5× its threshold |
| NO-GO | B1 or B5 fails |
| INCONCLUSIVE | fewer than 2 holdout traces complete |

## 6. Phase D: the reactive controller (`experiments/p4d2/rtc.py`, policy D2)

- **Detect:** the frozen D2 detector, running on the sampler thread.
- **React:** when the detector is on:
  - The budget drops to B_min = 0.25·B_cfg.
  - Victims are shed in this order: sessions with a clean persisted copy first (zero-byte offload), then the smallest unpersisted delta, with LRU breaking ties.
  - The session being served, the most recently served one and the head of the queue are never shed.
  - Shedding offloads (COMPACT, SHA-256); after each shed, `mx.clear_cache()` returns allocator memory.
- **Recover:**
  - After the detector has been off for COOLDOWN = 5 s, the budget rises by 0.25·B_cfg per second.
  - Sessions return on demand through verified restore.
  - Missing or corrupt state falls back to recompute; partial state is restored from the last valid chunk and the rest is recomputed.
- **Excluded:** no prediction and no RL.

## 7. Phases C and E: real pressure and controller evaluation (online, `rtc.py --plan primary`)

- **Workload (frozen; `make_trace`, `make_schedule`):**
  - 14 sessions; prefixes from {512, 768, 1,024} tokens; Zipf(0.9) popularity in a seeded order.
  - Exponential inter-arrival times with a mean of 1.4 s.
  - Every request adds 96 tokens and decodes 16; a session's first request prefills prefix + 96.
  - The real-time schedule covers about 300 s:

| Block | Content |
|---|---|
| no co-tenant | 45 s |
| moderate | 1,536 MiB for 37 s |
| bursts | 3 × 2,048 MiB for 6 s |
| CPU | 40 s |
| high | the frozen level for 45 s |
| no co-tenant | 30 s |

    The four middle blocks run in a seeded order.
- **Policies, at equal B_cfg:**

| Policy | Behaviour |
|---|---|
| LRU | Fixed budget; discards victims |
| FIXED | Fixed budget; offloads, verified |
| D1 | The P4-D1 rule on live samples; offloads, verified |
| D2 | §6 |

  - All writing policies use the same COMPACT verified store.
  - The policy order rotates across seeds.
  - D1 and D2 detectors also run in shadow on every run.
- **B_cfg:** set at the freeze from the dev smoke so that capacity binds moderately: about 60–75% of the resident working set. Recorded in `frozen.json`.
- **Seeds:** primary 21, 22, 23. The smoke run uses seed 0 and is never analysed as primary.
- **Metrics:**
  - P50/P95 TTFT (queue wait included) and completion latency;
  - hit rate (resident at dispatch);
  - restores, partial restores and recomputes;
  - SSD bytes (store, process and device);
  - OS-visible release (footprint before → after each shed, ÷ freed state bytes);
  - online detection accuracy (§2 labels);
  - false sheds: pressure-driven shed operations, budget < B_cfg, made while the label is negative;
  - recovery correctness (the fingerprint oracle);
  - Jain fairness over per-session mean slowdown, where slowdown = TTFT ÷ the policy-independent ideal (pooled median service time of the same request kind and size with no queueing);
  - maximum wait;
  - controller overhead.
- **Statistics:**
  - Paired comparisons on identical traces.
  - 95% CIs by a paired block bootstrap: 30 s blocks of the arrival timeline, resampled within seed, pooled over seeds, 2,000 resamples, seed fixed in code.
  - Per-seed ratios are also reported.
  - An improvement is claimed only if the whole CI is on the right side of 1.0. A regression threshold of 1.10 applies to latency.

### 7.1 Gates (frozen)

| Gate | Criterion |
|---|---|
| C1 no false shed | D2: 0 false sheds across all primary seeds |
| C2 response | In every non-burst memory event, the D2 budget reaches B_min within 3.0 s of the co-tenant reaching 1 GiB, and resident ≤ budget at the next controller step. Aggregate footprint release ≥ 0.5 × freed state bytes |
| C3 recovery | After each non-burst event, the D2 budget is back to B_cfg within 12 s of release |
| E1 latency vs P4-D1 | D2/D1 P95 TTFT upper CI ≤ 1.10 (non-inferior) |
| E2 latency vs fixed | D2/FIXED P95 TTFT upper CI ≤ 1.10 |
| E3 writes | D2/D1 SSD store bytes ≤ 0.8 and upper CI < 1.0 |
| E4 fairness | D2 Jain ≥ LRU Jain − 0.05; D2 max wait ≤ 1.25 × LRU max wait |
| E5 correctness | 0 silent wrong outputs and 0 failed requests in every policy |
| E6 overhead | D2 detector update P99 ≤ 0.5 ms; controller decision P99 ≤ 2 ms (budget and victim selection, store operations excluded, timed directly) |
| E7 safety | no guard trip, no co-tenant safety event, swap growth ≤ 256 MB per run |

**Reaction decision:**

| Decision | Condition |
|---|---|
| GO | C1–C3, E1–E7 pass |
| CONDITIONAL GO | C1, C2, E1, E5 and E7 pass, but E2, E3, E4, E6 or C3 fails |
| NO-GO | C1, C2, E5 or E7 fails |
| INCONCLUSIVE | fewer than 2 seeds complete |

## 8. (reserved)

## 9. Phase F: recovery validation (`experiments/p4d2/faults.py`)

- **Cases, 5 repetitions each on fresh sessions (base + delta):**
  - missing state;
  - truncated newest chunk;
  - corrupted newest chunk;
  - corrupted base;
  - failed restore (injected OSError);
  - pressure arriving during restore (a real 2,048 MiB co-tenant at maximum rate);
  - pressure disappearing during offload (a real 1,536 MiB co-tenant released after the first victim).
- **Positive control:** corrupted, with an unverified store.
- **Oracle:** an in-memory order-invariant integer fingerprint of the K/V buffers at offload, plus the session's token history. A full restore must match the fingerprint. A fallback must be served from a recompute of the true token history.

**Gates:**

| Gate | Criterion |
|---|---|
| F1 | 0 silent wrong outputs in verified cases |
| F2 | 100% of verified cases served correctly |
| F3 positive control | the unverified store yields ≥ 1 silent wrong in the corrupted case, flagged by the oracle; otherwise the oracle is INCONCLUSIVE |
| F4 pressure during restore | the active session stays resident and is correct; others are shed; footprint release > 0 |
| F4 pressure gone during offload | every completed offload restores with a matching fingerprint; the budget does not rise sooner than COOLDOWN − 0.3 s after the detector turns off |

**Recovery decision:**

| Decision | Condition |
|---|---|
| GO | F1–F4 and E5 pass |
| CONDITIONAL GO | F1 and E5 pass, but F2 or F4 fails without a silent wrong |
| NO-GO | F1 or E5 fails |

## 10. SSD write accounting and budgets (frozen)

**Three measured quantities, kept separate in `results/p4d2/write_ledger.jsonl`:**

| Quantity | Source | Coverage |
|---|---|---|
| Device-level | IOKit block-storage "Bytes (Write)" before and after each engine run, including model load, restore and cooling | **all processes**: an upper bound |
| Process-level | proc_pid_rusage bytes written by the engine process, at its end | measured |
| Store-level | bytes our store wrote, including manifests | application count |

- **Not recorded:** writes outside engine runs (git, report writing, unit tests). They are estimated and reported separately at the end.
- **Budgets:**

| Scope | Budget | Action |
|---|---|---|
| Cumulative device-level (all P4-D2 engine runs, including smoke runs, reruns and calibration) | **40 GB** | `run_p4d2.sh` refuses to start a run once the ledger reaches **32 GB** (20% headroom for the run in flight and overhead) |
| Cumulative store-level | 25 GB | — |
| Per engine run, store-level | rtc 6 GB (stop after the policy that crosses it); faults 2 GB; probes ≈ 0 (no state files) | — |

## 11. Overall controller readiness

| Decision | Condition |
|---|---|
| GO | detection GO, reaction GO, recovery GO |
| CONDITIONAL GO | none is NO-GO, and at least detection and recovery are at least CONDITIONAL GO |
| NO-GO | detection or reaction is NO-GO |
| INCONCLUSIVE | otherwise |

## 12. Freeze record (2026-12-24, commit `ba8d9b8` at 07:04 EST, before any holdout or primary run)

`results/p4d2/frozen.json` (sha256 prefix `eec905af8a6b420d`; its `frozen_at` text says "~07:12", an estimate written before the commit — the commit time is authoritative). Every value below was set by the rules above from development data only (`results/p4d2/dev/`).

- **D2 detector, by the §5.3 rule on the pooled dev traces:** **sustained**.

  | Parameter | Value |
  |---|---|
  | signal | external |
  | win | 8 |
  | skew_max | 32 MB |
  | t_on | 1,000 MB |
  | t_off | 500 MB |
  | k_on | 4 |
  | k_off | 8 |
  | tau_s | 120 s |

  - **On dev:** 0 false episodes, every event detected (bursts included), median latency 1.25 s from reaching 1 GiB, sample FPR 0.0, recall 0.74.
  - **Admissibility:** 60 of 432 sustained configurations were admissible. Headroom, OS pressure and D1_external were not (D1_external had 42 false episodes).
  - **Combined** equals sustained on dev, so the simpler detector won the tie.
  - **Skew** was 0 MB on every dev sample, so `skew_max` has no effect.
- **Evaluated on holdout for comparison:**
  - headroom: `h_on` = 2,586 MB (1st percentile of dev negative headroom), `h_off` = 3,086 MB;
  - combined, with the parameters above;
  - os_pressure;
  - D1_external, unchanged.
- **Configuration:**

  | Item | Value |
  |---|---|
  | B_cfg | 360 MB, so B_min = 90 MB |
  | High level | 3,072 MiB: both dev ramps stopped at 3,584 MiB on pressure warn, minus 512 |
  | Seeds | holdout probes 11, 12, 13; controller primary 21, 22, 23; faults 5 repetitions |

- **Code hashes** are in `frozen.json`.
- **Dev writes before the freeze:** 1.54 GB device-level and 0.84 GB store-level, over five engine runs. They are counted in the ledger.

## Amendment 0 (2026-12-24, about 06:55 EST, before the freeze and before any holdout or primary run): ground-truth source

**Defect.** §2 defined ground truth as the co-tenant's own acknowledgements (`held_mb`). The P3-R2 allocator sends `held_mb` only when a target is *reached*. During a 512 MiB/s ramp the acknowledged value stays at the old level for up to 4 s, and on release it stays at the old level until the release completes. Labels built from it are late, so detection latency would be understated. This was found on the first development trace, from the event log, before any detector result was used.

**Correction:**

- **Online (all runs from now on):** ground truth is the co-tenant's **measured** phys_footprint, read with proc_pid_rusage at every sample, minus its footprint at the run's first sample (target 0).
  - P4-A measured this to track held memory to within 1 MB after a constant base.
  - Detectors never see it; it is used only for labels.
  - The acknowledged value is kept as `co_ack_mb`.
- **The two development traces recorded before the fix:** `co_held_mb` is reconstructed by linear interpolation between each target change, from the sample tags, and its acknowledgement, from the co-tenant log (`detect.relabel_interp`).
- **Unchanged:** the positive threshold (1,024 MiB), the exclusion rule, every gate and the selection rule.

## Amendment 1 (2026-12-24, about 07:05 EST, after the development smoke, before the freeze and before any holdout or primary run)

The development smoke (`results/p4d2/dev/rtc_smoke.json`, seed 0, policies D2 and FIXED) found two definitional problems. Neither changes a threshold that was set from data.

1. **False sheds (§7) exclude the recovery allowance.**
   - **Problem.** As first written, a pressure-driven shed counted as false whenever the label was negative. Labels turn negative 5 s after a release, but D2's own design (§6) keeps the budget reduced for detector-off latency + COOLDOWN (5 s) + a gradual rise, and C3 allows 12 s for that.
   - **Effect.** In the smoke, three recovery-tail sheds 5–8 s after a release counted as false, so C1 would fail by construction.
   - **New definition, for every policy:** a false shed is a pressure-driven shed (budget < B_cfg) made while the label is negative **and with no positive label in the preceding 12 s**, the C3 allowance.
   - Counts under the original definition are reported as well.
2. **Per-run store cap (§10) raised from 6 to 10 GB.** The smoke wrote about 24 MB per offload operation. The policy order rotates, so a 6 GB per-run cap could stop a seed before D2 has run. The cumulative caps are unchanged: 25 GB store-level, and 40 GB device-level with a stop at 32 GB.

**Also fixed from the smoke, by the frozen rule:** B_cfg = 360 MB, about 72% of the roughly 500 MB working set of 14 sessions at 31–41 MB each. The smoke's 560 MB never bound.

## Amendment 2 (2026-12-24, about 07:47 EST, during seed 21 of the primary run, before any primary outcome was analysed): run order and seed 23 under the write budget

**Trigger.** The first policy of seed 21 (FIXED) wrote 2.06 GB at store level for 225 requests, a write-volume observation only. Projected over four policies and three seeds, plus Phase F, that would exceed the frozen cumulative store budget of 25 GB (§10). No latency, detection, correctness or other outcome had been looked at.

**Change (budget only):**

1. Phase F runs **after seed 22** and before seed 23, so the recovery validation is protected.
2. **Seed 23 runs only if both projections hold:**
   - ledger store total + mean store bytes of seeds 21–22 ≤ 25 GB;
   - ledger device total + mean device bytes of seeds 21–22 < 32 GB.

   The decision is recorded in `results/p4d2/primary/amdt2_decision.json`.
3. **Unchanged:** every gate, threshold, metric and the analysis. With 2 seeds the analysis proceeds; it becomes INCONCLUSIVE only below 2 (§7.1).

**Mechanics.** The original chain's parent shell was stopped between steps; the seed-21 run in flight was not interrupted. The replacement chain is `experiments/p4d2/run_chain_e2.sh`.

## Amendment 3 (2026-12-24, about 08:27 EST, safety): LRU excluded from seed 23; seed 23 split into two engine sessions

**Trigger:** safety only.

- **Seed 21, LRU:** during the 3,072 MiB block the kernel pressure level stayed at warn for > 5 s, and the co-tenant's own guard released its memory. There was no swap growth.
- **Seed 22, LRU:** in the same block, the harness guard aborted on **+806 MB of swap growth**, from 1,915 to 2,757 MB in about 0.5 s.
  - Our footprint had grown to 11–12 GB, with the MLX allocator cache rising from 2.5 to 4.2 GB under LRU's recompute-on-miss prefills.
  - Headroom fell to 2.6 GB at pressure warn.
  - The frozen code then skipped seed 22's remaining policy (FIXED).
- **Cumulative swap growth** reached 842 MB of the 1,024 MB session stop (§1).
- **The pressure-aware policies** (D1 and D2) did not grow swap in the same blocks.

Running LRU against the high co-tenant again would knowingly induce swap.

**Change:**

1. LRU is **not run in seed 23**. LRU therefore has seed 21 (complete, but 42 of 225 requests unserved at the drain limit) and seed 22 (aborted after 85 requests).
2. Seed 23 runs **D2 in the original engine session**, which is interrupted with SIGINT after D2 completes, during the cooldown gap. A second session then runs **FIXED and D1**, on the identical seeded trace and schedule, into `rtc_s23b.json`. Policy order within seed 23 therefore differs from the frozen rotation.
3. A watchdog interrupts any remaining run if swap exceeds 2,939 MB, the session stop line.
4. **Unchanged:** every gate, metric and the analysis. Gates that involve LRU (E4) use the LRU data that exist. Runs aborted by a guard are reported as aborted, with their partial data.
