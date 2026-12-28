# P4-D0 protocol: predictive, reactive and recoverable KV-cache management (feasibility)

Status: frozen; see the freeze record (section 13).
Preceding phase: P4-C1-V (D15, commit `75776f2`). This phase changes none of its frozen results, gates or decisions.

## 1. Questions and hypotheses

- **Q1, revisit prediction.** Can a session's past behavior predict whether its KV state will be reused within a future window, better than recency, frequency and per-session rate baselines?
- **Q2, KV control.** Can a minimal MLX harness explicitly KEEP, OFFLOAD, RESTORE, EVICT and RECOMPUTE KV state, with correct continuations and OS-visible memory release?
- **Q3, controller (conditional).** Does a Predict → Detect & React → Recover controller improve latency, SSD writes and integrity over LRU, given equal memory budgets?

| Hypothesis | Statement |
|---|---|
| H1 | A recency × frequency (or logistic) predictor fitted on earlier sessions ranks future revisits better than LRU, the age table, LFU and a per-session rate model. Measured on later, disjoint sessions by PR-AUC at the 60 s horizon. |
| H2 | MLX states restore to bit-identical continuations, and OFFLOAD returns their memory to the OS. |
| H3 | Prediction reduces SSD writes against reactive offloading without a tail-latency penalty, and the recovery stage removes silent corruption and request failures. |

These are new gates for P4-D0. They are not revisions of earlier phases.

## 2. Data

| Source | Use |
|---|---|
| Mooncake FAST'25 request traces, `conversation_trace.jsonl` and `toolagent_trace.jsonl` (public, Apache-2.0; github.com/kvcache-ai/Mooncake, `FAST25-release/traces`) | Phases B, D and E |
| Synthetic word-list text | MLX harness token content, as in P4-C1 |

About the Mooncake traces:
- **Fetching.** `scripts/fetch_mooncake_traces.sh` fetches them into `data/external/mooncake/`, which is gitignored, and checks SHA-256: conversation `b8cbb061…08b9df`, toolagent `48a2db1a…5fa71`.
- **Content.** Each line holds an arrival timestamp (ms), input and output lengths, and 512-token block hash ids. There is no text and no user identifier.
- **Size.** 12,031 and 23,608 requests, each over one hour.

No personal data or private prompts are used.

**Disclosure.** Before this protocol was written, I computed whole-trace descriptive statistics on both traces: request counts, matched-block histograms, inter-turn gap quantiles and session-size counts. I also ran an in-sample pipeline check on the *train* split only. That check gave train base rates and in-sample PR-AUC for the 60 s horizon: LRU 0.097, rf 0.141, logit 0.149. No dev or holdout predictions were computed before the freeze.

## 3. Trace construction (`experiments/p4d0/traces.py`)

**Sessions.**
- A request continues the session of the earlier request that first produced its deepest matched leading block, provided at least 2 leading blocks match. (Block 0 is shared by every request.)
- Otherwise the request starts a new session.

**Chronological splits.**
- Each session is assigned by its first arrival: train [0, 1800) s, dev [1800, 2520) s, holdout [2520, 3600) s.
- The splits therefore contain disjoint sessions. A session keeps all its later requests, even after its window ends.

**Personal devices.**
- Within a split, sessions are shuffled (seed 4040) and dealt round-robin to devices. The number of devices is set so each receives about one request per `rate_s` seconds.
- Each session's real inter-turn timing is preserved. Mixing several sessions onto one device is synthetic, and is disclosed as such.

| Condition | Trace | `rate_s` | Role |
|---|---|---|---|
| normal | conversation | 20 | primary |
| bursty | conversation | 5 | robustness: denser device, larger reuse distances |
| shift_toolagent | toolagent | 20 | distribution shift, with models trained on conversation |

Each condition uses the holdout split for evaluation.

**Prediction points.**
- At every arrival on a device, every other session on that device is a candidate if it was accessed within the last 1,800 s. The arriving session is excluded.
- Features use only accesses before the arrival:

| Feature | Definition |
|---|---|
| age | time since the session's last access |
| n | number of accesses |
| has_gap, last_gap, mean_gap | the session's inter-access intervals |
| sess_age | time since the session's first access |
| inp_blocks | input length of the last request, in 512-token blocks |
| rate60 | device arrivals in the last 60 s |
| reuse_distance | distinct sessions accessed since this one |

- Output length is excluded, because it may not be known when the next arrival happens.
- Queue depth and memory pressure are not in the trace. They are recorded as unavailable for Phase B.

**Labels.**

| Label | Meaning |
|---|---|
| y30, y60, y300 | the session's next access is within 30, 60 or 300 s |
| y4 | the session is among the next 4 arrivals (dispatch opportunities) on the device |

Censoring:
- A time-horizon label is censored (dropped) when its horizon extends past the end of the trace, 3,537 s.
- y4 is censored when fewer than 4 later arrivals exist on the device.

## 4. Predictors (`experiments/p4d0/predictor_rt.py`, fitted in `revisit.py`)

All predictors are fitted on the train split only, once per label, and never refitted.

| Name | Kind | Ranking score | Probability |
|---|---|---|---|
| lru | baseline, recency | −age | train age-bin table (14 bins) |
| agetab | baseline, recency calibrated | age-table probability | same table |
| lfu | baseline, frequency | n | train n-bin table (6 bins) |
| hist | baseline, per-session historical revisit rate | probability | 1 − exp(−λH), with λ = (n − 1 + a)/(sess_age + b); (a, b) chosen by train Brier score on a fixed grid |
| rf | candidate, recency × frequency statistical | probability | 2-D age × n table, smoothed (m = 10) toward the age marginal |
| logit | candidate, lightweight calibrated probabilistic | probability | L2 (λ = 1) logistic regression on standardized features: the 12 terms of `logit_x` plus age-bin indicators |

**Selection rule** (dev split, normal condition, label y60): `logit` is selected if its dev PR-AUC ≥ rf's + 0.01; otherwise `rf` is selected. The selected model and every model file are frozen in `results/p4d0/revisit/models.json`, and their hash is recorded in the freeze addendum before the holdout command runs.

**Thresholds.** For each model and label, the operating threshold is the largest threshold giving recall ≥ 0.80 on dev. It is reported on holdout, together with p ≥ 0.5 for probabilities.

## 5. Phase B metrics and statistics

Reported per condition and label:
- PR-AUC (average precision, ties grouped);
- ROC-AUC (rank, ties averaged);
- Brier score;
- Brier skill score (BSS) against the train base rate;
- ECE (15 equal-width bins);
- reliability table (10 bins);
- precision, recall, FPR and FNR at the dev threshold and at p ≥ 0.5;
- event counts.

Uncertainty and cost:
- 95% CIs come from a cluster bootstrap over devices: 1,000 resamples, seed 1. They cover PR-AUC and the paired PR-AUC difference between the selected model and each baseline.
- Prediction overhead is the per-call time of `predictor_rt.prob` on 20,000 holdout rows (P50 and P99, in µs).

## 6. Phase B gates (primary: normal condition, holdout, y60)

| Gate | Rule |
|---|---|
| B1 | PR-AUC(selected) − PR-AUC(best baseline) ≥ 0.03, and for every baseline the lower CI bound of the paired difference is > 0 |
| B2 | ROC-AUC ≥ 0.75 and PR-AUC ≥ 2 × holdout base rate |
| B3 | ECE ≤ 0.05 and BSS > 0 |
| B4 | P99 per-candidate prediction overhead ≤ 50 µs |
| B5 | For both bursty and shift_toolagent: PR-AUC(selected) ≥ best baseline − 0.01 and BSS > 0 |

Decision rules:
- **GO:** B1–B5 all pass.
- **CONDITIONAL GO:** B2 and B4 pass, and every paired-difference CI is above 0, but the B1 margin, B3 or B5 fails.
- **NO-GO:** B2 fails, or some baseline's CI is not above 0.
- **INCONCLUSIVE:** anything else.

B1's absolute margin was set after the train-only check in section 2; ECE is weak at a 3% base rate, so B1 and B2 carry the decision. The secondary labels (y30, y300, y4) are reported without gates.

## 7. Phase C: MLX cache control (`experiments/p4d0/kvctl.py`, `mlx_cache_tests.py`)

**Setup.**
- Model: `gemma-4-E4B-it-MLX-4bit`, the study model, using LM Studio's copy read-only.
- Runtime: the installed MLX engine's Python (mlx 0.32.5, mlx_vlm 0.8.3).
- Isolation: every LM Studio model is unloaded during the run.

**Operations.** All five are explicit `KVStore` methods:
- KEEP: arrays stay referenced.
- OFFLOAD: `save_safetensors` + fsync + SHA-256; drop the arrays; `mx.clear_cache`. Clean states are skipped (no rewrite) when an intact file of the same version exists.
- RESTORE: optional SHA-256 check, then `mx.load` and `from_state`. It raises `MissingState` or `CorruptState` and never falls back by itself.
- EVICT: drop the arrays and delete the file.
- RECOMPUTE: prefill the full token history.

**Measurements.**
- Memory is sampled at settled points (`mx.clear_cache` unless stated otherwise, then 0.2 s) at three levels:
  - logical: the reference is dropped;
  - allocator: `get_active_memory` / `get_cache_memory`;
  - OS-visible: this process's `phys_footprint` and resident size.
- Disk writes are measured as file bytes and as the process's `ri_diskio_byteswritten`.
- Cold restores use the P4-C1 page-cache tooling: `mincore`, then `msync` invalidate on our own fsynced file. A restore counts as cold only if 0 pages are resident.

**Full run.**
- Prefix sizes 1,024 / 2,048 / 4,096 tokens × 5 repetitions. Each repetition:
  - prefill;
  - OFFLOAD with logical, allocator and OS release sampled separately;
  - cold restore unverified, then cold restore verified;
  - a 64-token suffix and 16 greedy tokens, compared against a recomputed reference: token identity and max |Δlogit|.
- Allocator reuse: release without `clear_cache`, then build a same-size state.
- Isolation: 4 states, KEEP all, OFFLOAD all, then restore in a shuffled order. Each must match its own reference and no other.
- Repeated-offload amplification: 5 offload/restore rounds of an unchanged 2K state, naive (always rewrite) versus skip-clean; then 3 dirty appends of 128 tokens.
- Failure injection, on our own files only: missing, truncated to 50%, 256 bit flips in the data half, and a zeroed header. Each case is run with and without verification. Recovery is RECOMPUTE, compared against the reference.

**Gates.**

| Gate | Rule |
|---|---|
| C1 | All trials give identical greedy tokens, with max \|Δlogit\| ≤ 1e-3 |
| C2 | Isolation passes, 4/4 |
| C3a (allocator) | Active memory drops by ≥ 90% of state bytes after OFFLOAD |
| C3b (OS) | Median `phys_footprint` drop after OFFLOAD + `clear_cache` ≥ 50% of state bytes, at every size |
| C4 | Median verified cold restore ≤ 0.25 × median recompute, at 2K and at 4K |
| C5 | Verified restore detects every injected failure (no silent wrong output), and every recovery gives identical output |
| C6 | Skip-clean writes exactly 1 file per unchanged state across the rounds; naive writes `rounds` files |

Decision rules:
- **GO:** C1–C6 all pass.
- **CONDITIONAL GO:** C1, C2, C5 and C3a pass, but C3b, C4 or C6 fails.
- **NO-GO:** C1, C2, C5 or C3a fails.
- **INCONCLUSIVE:** the run could not complete.

## 8. Phase D: minimal controller ablation (`experiments/p4d0/ablation.py`)

**Precondition.** Phase D runs only if Phase B is GO or CONDITIONAL GO **and** Phase C is GO or CONDITIONAL GO. Otherwise it is NOT RUN, and the time goes to Phase E diagnostics.

**Workloads.**
- The 6 holdout normal-condition devices with the most requests. Each uses its first 40 requests, with real arrival times.
- Token mapping:
  - a session's initial prefix is clip(256 · round(input_len / 1024), 512, 2048) tokens, taken from its first request;
  - each request appends 96 new deterministic tokens, seeded by (device, session, turn), then produces its first token. The latency metric is time to first token, so no decoded tokens enter the state.
- A dev check uses 2 dev devices, to validate the code; no tuning.

**Execution.**
- A single worker with FIFO dispatch runs on a virtual clock.
- Arrivals follow the trace. Every model operation (prefill, restore, offload write) runs for real on the MLX model, and its measured duration advances the clock. Idle gaps are skipped.
- Latency is queue wait plus measured service.
- Controller work after a request (offload writes, evictions) is charged to the worker.

**Budget, pressure and failure injection.**
- Fast-memory KV budget: 256 MiB of state bytes, the same for all policies.
- Simulated memory pressure: at 1/3 and 2/3 of each trace's span, the budget drops to 128 MiB for 300 s. This is simulated, and labeled so.
- Failure injection is deterministic, by SHA-256 of (device, session, write index):
  - 10% of written state files get 256 bit flips;
  - 5% are deleted before their next restore.
  - The same rule applies to every policy.

**Policies.**

| Policy | Prediction | Reaction to pressure and overflow | Restore |
|---|---|---|---|
| LRU | none | on insert over budget: EVICT LRU | — (recompute) |
| REACT | none | on overflow or pressure event: OFFLOAD LRU victims at once | unverified |
| PRED | after each service: EVICT if p300 · (recompute − restore) < λ · GB, else KEEP; overflow victims by ascending value p300 · recompute, OFFLOAD if above the same rule, else EVICT | only at its own decision points | unverified |
| PRED+REACT | as PRED | plus immediate shedding by the same rule at pressure events | unverified |
| PRED+REACT+RECOVER | as PRED | as PRED+REACT | SHA-256-verified; on Missing or Corrupt → RECOMPUTE |

How failures play out without recovery:
- A missing or unloadable file is a failed request. The state is then rebuilt for later turns.
- A corrupt file that loads is a silent integrity failure. The session is marked tainted until its state is next rebuilt.

**Cost and predictor parameters.**
- λ = 2 s per GB written. This is a preregistered value judgement.
- recompute(L) and restore(L) come from a linear fit to the Phase C full-run medians. No Phase D data is used.
- p300 is the frozen selected Phase B model for y300, applied to the harness's own session history.

**Metrics.**
- P50 and P95 TTFT;
- recomputed prefill tokens and seconds;
- reuse rate (KEEP or restore hits over revisits);
- mean and peak resident state MB, plus over-budget MB·s;
- SSD bytes (file bytes and process counters);
- offload and restore counts;
- prediction errors: evicted-then-revisited within 300 s, and offloaded-never-restored;
- injected-failure outcomes;
- Jain fairness index over per-session mean slowdown (TTFT / own service);
- maximum wait;
- controller decision time.

**Statistics.**
- P95 ratios against each comparator are pooled over traces.
- 95% CIs come from a trace-cluster bootstrap and a paired request-level bootstrap (2,000 resamples, seed 1). The gates use the larger upper bound.

**Gates** (PRED+REACT+RECOVER, called PRR):

| Gate | Rule |
|---|---|
| D1 | SSD file bytes ≤ 0.70 × REACT, and pooled P95 TTFT ratio PRR / REACT ≤ 1.10 |
| D2 | Pooled P95 TTFT ratio PRR / LRU ≤ 0.90, with upper CI bound < 1.0 |
| D3 | PRR has 0 silent wrong outputs and 0 failed requests; every injected failure is recovered |
| D4 | Jain index of PRR ≥ LRU − 0.05; maximum wait ≤ 2 × LRU's |
| D5 | Controller decision time P99 ≤ 5 ms |

Decision rules:
- **GO:** D1–D5 all pass.
- **CONDITIONAL GO:** D2, D3 and D5 pass and D1 fails, meaning prediction adds nothing over reaction.
- **NO-GO:** D2 or D3 fails.
- **NOT RUN:** the precondition failed.

## 9. Phase E: resource and failure scenarios

These are diagnostics, run whether or not Phase D runs, in the same harness on 2 holdout devices. Policies: LRU, REACT, and either PRR or a recovery-only variant (REACT with verified restore and fallback) if Phase D is not run.

| Scenario | Change |
|---|---|
| E1 burst | inter-arrival times ÷ 10 |
| E2 capacity exhaustion | budget 64 MiB, about one state |
| E3 failure storm | injection 30% bit flips + 20% deletions |
| E4 pressure increase | budget drops to 64 MiB during the events |
| E5 wrong predictions | PRR with p replaced by 1 − p; only if Phase D runs |

Phase E distinguishes ordinary eviction and recompute from request failure. It has no gates; it is reported descriptively.

## 10. Safety and budgets

**Power and memory.**
- Require AC power. The chain aborts at start if not on AC; power is logged before and after each run.
- One model at a time: LM Studio is unloaded during MLX runs and restored afterwards (`qwen/qwen3-vl-8b`, 8192, parallel 4), with the restored state recorded.
- Swap and memory pressure are logged before and after each run. A run stops at the next checkpoint if swap grows by more than 1 GB or pressure reaches warn (≥ 2).
- No deliberate OOM, no swap induction, no root, no system-wide cache flush. Page-cache control acts only on our own files.

**SSD writes** (file bytes, cross-checked with process counters).

| Scope | Budget |
|---|---|
| Phase C | ≤ 10 GB |
| Phase D | ≤ 40 GB total; ≤ 15 GB per chain |
| Phase E | ≤ 10 GB |
| Cumulative for P4-D0 | ≤ 60 GB |

The harness aborts a run that exceeds its chain budget.

**Files and runtime.**
- Every state file lives in `results/p4d0/**/work_*` and is deleted at the end.
- Sessions are bounded at ≤ 45 min of model time, with ≥ 120 s cooling between MLX chains.
- `caffeinate -i -s` is used. The lid must stay open (P3-L memory note).
- No downloads beyond the 7.4 MB of public traces. No paid APIs. No push.

## 11. Integrity rules

- Models are never refitted on dev or holdout data; dev serves only the frozen selection rule.
- Gates are never changed after results are seen.
- Failed attempts are preserved under `*_attempt*`.
- Measured, estimated and simulated quantities are labeled as such. In particular, the memory pressure events in D and E are simulated, the device mixing is synthetic, and the token content is synthetic.
- Everything here is one device. No cross-device or production claims are made.

## 12. Pre-freeze development record

- **Phase C smoke, attempt 1** (`results/p4d0/mlx/smoke_attempt1.json`): state active memory appeared as 568 MB for a 56 MB state. Cause: a slice of the full prefill logits buffer was retained. Fixed by copying the last position (`mx.contiguous`).
- **Attempt 2:** memory samples were taken while MLX's allocator held prefill transients. Fixed by sampling at settled points.
- **Attempt 3** (`smoke.json`): all checks behave as designed:
  - identical tokens, Δlogit 0;
  - verified restores detect all 4 injected failures and recover them;
  - unverified bit flips give silent wrong output.
- These are 1K-token development checks. They are not evidence for the gates.

## 13. Freeze record

**Freeze 1** (2026-12-23 19:17 EST), before any holdout row or Phase C full run:

**Commits and models.**
- Protocol and implementation commit: `aeceffb`.
- Dev selection (`revisit.py dev`, train-fitted models): `logit` was selected. Dev PR-AUC at y60: logit 0.1332, rf 0.1202, hist 0.1104, agetab 0.0950, lru 0.0940, lfu 0.0721.
- Frozen models: `results/p4d0/revisit/models.json`, SHA-256 prefix `8ddf890951d6bae6`.

**Disclosed.**
- The IRLS fit emitted a numpy `exp` overflow warning, because the sigmoid saturates in an iteration. The fit is left as it ran.
- The dev margin over the best baseline (0.023) is below B1's 0.03. B1 is evaluated on holdout only, unchanged.

**Phase D.** The implementation (`ablation.py`) will be committed before its own primary run. That commit is recorded as freeze 2, with the Phase C cost fit it uses.

**Amendment 1** (2026-12-23 19:26 EST). Written after the Phase B holdout and before any real Phase D or E run. No Phase B gate or result changes.

1. **Phase D's p300 model is `rf`, not `logit`.**
   - The train-fitted `logit` model for y300 diverged numerically: IRLS without step control reached max |w| ≈ 1.6e13 and outputs a constant.
   - This was visible on dev before the holdout (dev y300 ROC-AUC 0.500, PR-AUC 0.120), but was not checked then; it is confirmed on holdout.
   - Applying the frozen selection principle (dev PR-AUC) at y300 selects `rf`: dev 0.278, against logit 0.120. The model is the frozen train-fitted `rf` from `models.json`, with no refit.
   - Disclosed: I made this choice after seeing the Phase B holdout tables.
2. **Workload size cut for the SSD budget.**
   - Before the first real Phase D run, a dry run of the controller logic used a fake store: P4-C1 state sizes and modeled durations, with no model and no latency outcome.
   - By mistake it ran on the 6 *holdout* device traces rather than the dev traces. It produced only operation and byte counts.
   - It projected about 75 GB of writes, over the 40 GB Phase D budget. Phase D therefore uses:
     - the first **24** requests per device (was 40);
     - initial prefix clip(…, 512, **1024**) tokens (was 2048);
     - **3 chains × 2 devices**, to respect the 15 GB per-chain budget.
   - The dev check is 1 dev device × 12 requests.
   - Phase E uses **1** holdout device per scenario (the first selected device), 24 requests, policies LRU / REACT / PRR.
   - The Phase E budget is raised to 15 GB. The cumulative 60 GB cap is unchanged.
   - Projected writes: Phase D about 27 GB, Phase E about 13 GB.
3. **Unchanged.** λ = 2 s/GB, the decision rules, budgets of 256/128 MiB, injection rates and gates D1–D5 all stay as frozen.
   - Disclosed: the dry run suggests that at λ = 2 s/GB the predictive rule seldom chooses EVICT, so D1's write-reduction criterion is unlikely to pass. λ is deliberately not changed.

**Freeze 2** (2026-12-23 19:29 EST), before any real Phase D or E run:
- Phase C full run complete: `results/p4d0/mlx/full.json`, with gates in `full_gates.json` (decision GO).
- Phase D/E implementation: `experiments/p4d0/ablation.py` and `analyze_ablation.py`, committed in this freeze commit.
- Cost model, a linear fit to the Phase C medians (`ablation.fit_cost`): recompute(L) = −0.2271 + 0.0010997·L s; verified restore(L) = 0.03131 + 0.00001266·L s. (An earlier draft of this line gave rounded guesses; corrected to the computed fit before any Phase D run.)
