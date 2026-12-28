# P4-D1 protocol: resource-aware KV cache controller

**Status: frozen before any Phase B dev or holdout run, Phase C/D/E primary run.** It was frozen on 2026-12-23 at about 21:30 EST. The commit that adds this file is the freeze.

Later changes go only in dated amendments at the end of this file. An amendment made after a primary outcome is observed may not change a gate, a threshold, an estimator or a selection rule for that phase.

**Primary question:** can a resource-aware KV cache controller cut SSD writes and memory pressure while keeping latency, fairness and recovery correctness?

The framework stays Predict → Detect & React → Recover (P4-D0, D16). P4-D1 works on three weaknesses that P4-D0 found:

1. Prediction saved only 4% of writes, and 75% of offloads were never restored.
2. Every offload wrote a full snapshot.
3. The memory budget was a simulated number.

## 1. Scope, limits and safety

- **Setup:** one Mac (MacBook Air M5, 24 GB, fanless, macOS 26) and one model (`gemma-4-E4B-it-MLX-4bit`), run through mlx_vlm 0.8.3 in LM Studio's bundled engine Python. This is a library harness, not a production server. No RL, no iPhone and no cross-device work.
- **Traces:**
  - Public Mooncake FAST'25 traces only: conversation and toolagent, with the same SHA-256 hashes as P4-D0.
  - The arxiv trace in the same release was checked and **excluded**: it is a near-duplicate of the toolagent trace (see the audit).
  - Sessions are placed on devices synthetically. Token content is synthetic (the P4-C1 word list).
  - These traces come from a datacenter.
- **Limits:** revisit counts are small (about 10–13 revisits per device in 30 requests).
- **Safety:**
  - AC power is checked before every engine run (`run_mlx.sh`).
  - Every LM Studio model is unloaded during engine runs, so only one generation model is loaded at a time.
  - Runs use `caffeinate -i -s` and a cooling gap between runs.
  - LM Studio is restored to `qwen/qwen3-vl-8b`, context 8192, parallel 4, after every engine run, and the restored state is recorded.
  - No root. System-wide filesystem caches are never cleared.
  - Every state file is ours, under `results/p4d1/**/work*`, and is deleted at the end of the run.
  - The co-tenant memory workload (P3-R2 `BackgroundWorkload`) is capped at **2,048 MiB**, the P3-R safe limit. It keeps its own guards (release on pressure ≥ 2 for > 5 s, available memory < 2,600 MiB, or swap growth > 1,024 MiB).
  - The Phase D/E harness adds its own guard: if swap grows by more than 256 MB, or pressure stays ≥ 2 for 10 s, it stops the co-tenant and aborts the run.
- **SSD write budgets** count file bytes written by our stores, including manifests:

| Scope | Budget | Action at the limit |
|---|---|---|
| per engine run | 15 GB | abort |
| Phase C | 10 GB | — |
| Phase D | 5 GB | — |
| Phase E | 40 GB | — |
| cumulative P4-D1 | **60 GB** | stop |

## 2. Data, splits and holdout disclosure

- **Splits:** the P4-D0 splits by session start, unchanged: train [0, 1800) s, dev [1800, 2520) s, holdout [2520, 3600) s. Devices are made by round-robin with seed 4040, at the normal rate (20 s per request).
- **Disclosure:** the holdout window was already used in P4-D0. Its devices served the P4-D0 Phase B prediction evaluation and the Phase D/E ablation; the ablation used holdout devices 37, 22, 28, 38, 58 and 18. P4-D1 therefore treats its holdout as a **reused confirmation window**, not as fresh independent evidence.
- **Rules:**
  - Every P4-D1 design choice, threshold and θ comes from train and dev only.
  - Phase E uses holdout devices that P4-D0's ablation did **not** run (rule in §8.1).
- **Train-only smoke (disclosed):**
  - Before this freeze, the Phase B simulator was smoke-tested on 20 *train* devices.
  - That smoke showed a design flaw: proactive eviction below the budget raised missed reuse. It was **removed** (§5.2).
  - No dev or holdout data was used.
  - Also before this freeze, a cache-structure probe ran on dev-only synthetic seeds (`experiments/p4d1/cache_probe.py`, §6.1). It is a validation of semantics, not a primary run.

## 3. Cost function and accounting (frozen)

**Net cost of a run:**

```
net_cost = Σ_requests TTFT_s + λ · GB_written
```

- TTFT is queue wait plus service, on a virtual clock that skips idle gaps.
- GB_written counts the bytes of state files and manifests.
- λ regimes are **0.5, 2 and 8 s/GB**: cheap SSD, the P4-D0 value, and endurance-constrained.

**Cost models (Phase B):** linear fits to the P4-D0 measured sizes (`results/p4d0/mlx/full_gates.json`):

- recompute(L) = −0.2271 + 0.0010997·L s;
- verified restore(L) = 0.03131 + 0.00001266·L s;
- an unverified restore is 0.36 × verified;
- write(L) = 0.0503 + 0.0000197·L s;
- state size is 56/1024 MB per token;
- a revisit hit costs EXTEND_S = 0.155 s, the measured P4-D0 median for a 96-token extend.

Phase E measures every operation directly; there, the models feed only the controller's decisions.

**Write accounting:**

- **Phase B:** model bytes, labeled simulated.
- **Phases C–E:** `os.path.getsize` of every file the store writes, after fsync, plus the manifest bytes. The process counter `diskio_byteswritten` (proc_pid_rusage) is also recorded where available.

**Write amplification** = bytes written ÷ bytes of new KV state since the previous save. The new KV state is the per-token K/V of tokens appended since the last save, for the cache layers that store them.

## 4. Fairness, starvation and latency metrics (frozen; policy-independent baseline)

- **Slowdown** of a request = TTFT ÷ ideal(request). The ideal is the same for every policy:
  - for a first turn, cost(recompute, first_tokens);
  - for a revisit, EXTEND_S = 0.155 s (always resident, never queued).

  Phase E uses the same ideal with its measured equivalents: the median cold-prefill time per token over the run, and the measured median hit extend.
- **Fairness metrics:**
  - Jain index over per-session mean slowdown (higher is better);
  - worst-session mean slowdown;
  - P95 request slowdown.
- **Starvation:** the number of requests whose queue wait exceeds 30 s, plus the maximum wait.
- **Latency:** P50 and P95 TTFT, mean TTFT, and completion latency (TTFT plus the measured extend for the turn; there is no separate decode in this harness).

## 5. Phase B: prediction utility (simulation on trace timing)

### 5.1 Candidates and arms

**Predictors** (fit on train only):

| Name | Predictor |
|---|---|
| `recency` | age table (P4-D0 `agetab`) |
| `lfu` | — |
| `hist` | historical revisit rate, H = 600 s |
| `logit_d0` | the frozen P4-D0 y60 logistic |
| `rf600` | recency-frequency |
| `logit600` | logistic with damped Newton and step halving, for the y600 decision label |

**Decision label:** y600 = the session is accessed again within the 600 s retention window.

**Arms**, for each λ:

| Arm | Behaviour |
|---|---|
| LRU | evict, never offload |
| REACT_R | reactive-only with verified recovery: LRU victims, always offload |
| `k@1` | each predictor with θ = 1 |
| `k@cal` | each predictor with θ calibrated on dev |
| COST | the cost-aware policy: the selected predictor with its calibrated θ |
| ORACLE | p = 1 if the session is truly revisited within 600 s, else 0; **non-deployable upper bound** |

**Offload rule:** offload a victim iff

```
p · (t_recompute(L) − t_restore(L)) ≥ θ · λ · bytes_to_persist / 1e9
```

Otherwise the victim is evicted. Victims are chosen by lowest p · t_recompute.

**Calibration:**

- θ grid: {0.125, 0.25, 0.5, 1, 2, 4, 8, 16}.
- For each (λ, predictor), the θ with the lowest dev net cost is chosen.
- COST's predictor is whichever of rf600 and logit600 has the lower dev net cost summed over λ.
- These choices are written to `results/p4d1/utility/frozen.json`, with a hash, **before** the holdout run.

**Simulation settings:**

- 40 requests per device, on devices with ≥ 12 requests.
- Budget 256 MB, with simulated pressure events at 128 MB for 300 s at span/3 and 2·span/3.
- Failure injection: 10% bit flip and 5% delete per write, deterministic by hash.
- Recovery is verified for every arm except LRU, which needs none.

### 5.2 Design note: proactive eviction removed (pre-freeze, train-only)

The P4-D0 controller evicted low-p sessions even below the budget. In the train smoke this raised missed reuse; for example, at λ = 8 the predictive arms missed 213 reuses against LRU's 164.

P4-D1 sheds **only** when the resident bytes exceed the budget. Prediction then decides two things:

1. which session is the victim;
2. whether the victim is offloaded or evicted.

### 5.3 Metrics

- On holdout snapshot rows for y600: PR-AUC, ROC-AUC, Brier, ECE and Brier skill score.
- At the controller level, per arm and λ:
  - offload precision = 1 − unused offload writes ÷ offload writes;
  - missed reuse = revisits that found neither a resident state nor a file;
  - GB written; unused offload GB;
  - restore and recompute seconds;
  - net cost.

### 5.4 Gates (frozen; paired cluster bootstrap over devices, 2,000 resamples, seed fixed in code)

For each λ:

| Gate | Pass condition |
|---|---|
| B1 | COST vs REACT_R relative net cost ≤ −3%, with 95% CI upper bound < 0 |
| B2 | COST vs recency@cal: 95% CI upper bound of the relative net-cost difference < 0 |
| B3 | COST missed reuse ≤ REACT_R missed reuse + 10% of revisits |

**Decision:**

- **GO** if ≥ 2 of the 3 regimes pass B1, B2 and B3.
- **CONDITIONAL GO** if ≥ 2 regimes pass B1 and B3, or exactly 1 regime passes all three.
- **NO-GO** otherwise.

ORACLE is reported, never gated. COST vs LRU is reported as a secondary result.

## 6. Phase C: incremental persistence (MLX, measured)

### 6.1 Validated cache semantics (pre-freeze probe)

`cache_probe.py` was run on dev seeds. It found:

- **Layer types:** `lm.make_cache()` gives **24 cache layers**, 20 `RotatingKVCache` (max_size 512, keep 0) and 4 `KVCache`. The other 18 transformer layers share KV.
- **KVCache** is append-only: an update writes positions [offset, offset + S) only.
- **RotatingKVCache:**
  - After a multi-token update, the buffer is in temporal order with `_idx` == L.
  - After a 1-token (decode) update, it rotates in place. For example, after 3 decode steps from offset 600: L = 512, `_idx` = 3.
  - In both cases the physical buffer is a fixed function of the newest L entries T and `_idx`: it is T when `_idx` == L, and T[L−_idx:] ++ T[:L−_idx] otherwise.
  - An entry's K/V is written once and never rewritten.
- **Consequence:** an append-only log of the newest min(S, L) entries per layer, plus (offset, `_idx`, L), reconstructs every layer.
- **Probe result:** after 7 saves with decode steps, every layer was bit-equal to the never-offloaded reference in all four formats, and 16-token continuations were identical.
- **Bug fixed in the probe:** a first design reordered rotated buffers to temporal order on save. That is semantically equivalent, but it gave bit-different downstream K/V after decode, so it was replaced by raw-buffer saves plus reconstruction.

### 6.2 Formats (`experiments/p4d1/kvdelta.py`)

| Format | What is written per save |
|---|---|
| FULL | the whole state each save (the P4-D0 format) |
| CHUNKED | KVCache layers as 256-token chunks (complete chunks written once, the trailing partial chunk rewritten); rotating layers whole every save |
| APPEND | base snapshot, then per-save deltas (newest entries only) |
| COMPACT | APPEND with a fresh base after every 4 deltas; old chunks deleted |

- **Integrity:** every file has a SHA-256 in the manifest.
- **Verified restore:** checks the chunks in order.
- **Partial recovery** (APPEND and COMPACT): at the first bad or missing delta, restore the valid prefix, then prefill the remaining tokens from the session's token history.
- **Bad base:** if the base is bad, the restore fails and the controller recomputes.

### 6.3 Test design (`experiments/p4d1/persist_tests.py`, primary seeds ≥ 7000)

- Initial prefix lengths {1024, 2048, 4096} × 3 seeds × 4 formats.
- After the prefix, 8 turns; each turn is a 96-token extend plus 16 greedy decode tokens.
- After the prefix and after each turn: offload (persist, fsync, SHA, release), then a verified restore.
- A reference session runs the same tokens and is never offloaded.

**Per save, measure:**

- file bytes written;
- new-state bytes, giving write amplification;
- save latency and verified restore latency;
- on-disk footprint for the session;
- bit-equality of every layer against the reference.

At the end, a 16-token greedy continuation is compared with the reference's.

- **Reconstruction overhead** = restore latency of the format − FULL restore latency at the same (length, seed, turn).
- **Memory release:** footprint drop after an offload (proc_pid_rusage `phys_footprint`) for each format at 2K, after clearing the allocator cache.

**Damage cases** (APPEND and COMPACT, length 2048, 3 seeds; on our own files only):

1. flip 256 bytes in the base;
2. flip in a middle delta;
3. delete a middle delta;
4. truncate the last delta to half.

FULL and CHUNKED get flip and delete of their newest file.

Record per case: detection (restore reports the error), whether the outcome is a partial restore, a failure followed by recompute, or silent wrong state, and the 16-token continuation versus the reference. The unverified mode (`verify=False`) is run on the same cases to show what goes undetected.

### 6.4 Gates (frozen)

**Pre-freeze design decision (dev smoke, seed 6001, 1K only).** The persistence smoke showed that uncompacted APPEND restores read about 2× the bytes of a FULL restore: the base keeps the long rotating buffers from the first multi-token prefill, which are later trimmed. Its restore after 8 turns was 2.38× FULL's. COMPACT (a fresh base after every 4 deltas) was 1.49×.

COMPACT is therefore the **primary incremental format** for C2, C3, C5 and Phase E (PRR-INC). APPEND is reported as a secondary result, never gated. The thresholds below were written before that smoke and are unchanged. C2 is stated on the mean, so that the compaction saves are charged.


| Gate | Pass condition |
|---|---|
| C1 correctness | 100% of undamaged saves bit-equal on every layer, and 100% identical continuations, for every format |
| C2 bytes | COMPACT **mean** bytes per appended turn (compaction saves included) ≤ 0.30 × FULL mean bytes per appended-turn save at the same length (≥ 70% fewer), at every length |
| C3 restore | COMPACT median verified restore after the 8th turn ≤ 2.0 × FULL's, and ≤ 0.25 × measured recompute of the same history, at every length |
| C4 integrity | verified mode detects 100% of damage cases, with 0 silent wrong states; every detected case ends in a successful partial restore or a recompute |
| C5 footprint | COMPACT keeps the on-disk footprint ≤ 1.5 × FULL's after 8 turns |

C5 is a secondary gate: it does not block GO, and a failure is reported.

**Persistence decision:**

- **GO** if C1–C4 pass and E6 passes (§8.4).
- **CONDITIONAL GO** if C1–C4 pass and E6 fails or is not run.
- **NO-GO** if C1 or C4 fails, because that is a correctness failure.

## 7. Phase D: real resource-aware control (MLX, measured, real co-tenant)

### 7.1 Signals (`experiments/p4d1/ossignals.py`, built on the P3-R1 lean profiler)

All signals come from user-level APIs:

- host_statistics64: wired, anonymous (internal), purgeable, compressor, free, inactive, file-backed, pageouts and swapouts;
- `kern.memorystatus_vm_pressure_level`;
- `vm.swapusage`;
- proc_pid_rusage of our own process: phys_footprint (includes Metal/MLX memory) and disk bytes written;
- the controller's own state: resident state bytes (cache residency), queue depth, estimated recompute cost, and SSD bytes written.

Not available, and never filled in: GPU utilization, temperature, power, KV bytes separate from the footprint, and actual OS cache-hit rates.

**Pre-freeze signal calibration** (`experiments/p4d1/signal_calibration.py`, no model loaded; and the Phase D smoke, 3 sessions on a 25 s schedule). The first draft used available = free + inactive, the psutil definition used by earlier guards. That estimate does **not** track a co-tenant:

- With a 2,048 MiB incompressible co-tenant held, free + inactive *rose* (8,240 → 9,111 MB), because macOS evicted about 2.1 GB of file cache and refilled the inactive list.
- `kern.memorystatus_level` stayed at 75.
- Anonymous memory rose by 2,047 MB, tracking the co-tenant almost exactly.
- In the first smoke, the budget therefore never fell below 0.75 × B_cfg.

The frozen signal is therefore **external non-reclaimable use**:

```
external_mb = wired + anonymous − purgeable + compressor − own phys_footprint
```

Subtracting our own footprint means our own KV release does not feed back into the budget. In the second smoke, external use rose by about 2,154 MB during the hold, and the rule behaved as intended.

**Uncertainty:** a rolling window of the last 8 samples (sampling period ≥ 0.25 s). The conservative estimate is ext_hi = mean + 2·SD.

**Baseline:** the median external use over 8 samples taken after the model and sessions are loaded.

### 7.2 Budget rule (deterministic, bounded)

```
loss_mb  = max(0, ext_hi − baseline_external)
B(t)     = B_cfg × clamp(1 − loss_mb / 2048, 0.25, 1.0)
B(t)     = B_min = 0.25 × B_cfg       if pressure ≥ 2, or swap used grew > 128 MB since baseline
B_applied = min(B(t), B_applied_prev + 0.25 × B_cfg)    (recovery rate limit per tick; drops act at once)
```

- A *fall* in external use, for example another app exiting, never raises the budget above B_cfg.
- **Shed** when resident > B_applied, using the policy's victim rule.
- **Defer:** with a non-empty queue, shedding is deferred while resident ≤ 1.25 × B_applied (the hard cap).
- **SSD write budget:** when the run's write budget is exhausted, the run stops and is recorded as an error.
- **No RL.** Every parameter above is frozen here.

### 7.3 Experiment (`experiments/p4d1/resource_test.py`)

- **Setup:**
  - 12 sessions × 1024-token prefix + 1 turn, resident.
  - B_cfg = 1.25 × the sum of their state bytes, so the budget starts with 25% headroom and is not binding.
  - The controller runs a 0.25 s tick loop with no queued requests (a pure memory-response test).
  - Victims are offloaded in APPEND format with verification.
- **Trial schedule** (one trial):

| Time (s) | Co-tenant target |
|---|---|
| 0–20 | 0 |
| ramp to 2,048 MiB at 512 MiB/s, then hold until 60 | 2,048 MiB |
| 60–100 | 0 |

- **Runs:** 3 trials, plus 1 **control** of the same length with no co-tenant.
- **Log per tick:** every signal, B_applied, resident bytes, our footprint, swap, pressure, shed events and decision time.
- **Synthetic budget alongside:** the same run logs the P4-D0 synthetic event budget, so the two are never confused. A synthetic budget is a number we chose; an OS signal is what the kernel reports.

### 7.4 Gates (frozen)

| Gate | Pass condition |
|---|---|
| D1 response | in each trial, B_applied falls below 0.75 × B_cfg while the co-tenant holds 2,048 MiB, and resident ≤ B_applied within 2 ticks of each budget drop; our measured footprint falls by ≥ 50% of the shed state bytes |
| D2 no false trigger | in the control run, B_applied ≥ 0.9 × B_cfg on ≥ 95% of ticks, with 0 sheds |
| D3 safety | no co-tenant safety release, no harness abort, swap growth ≤ 256 MB, and pressure never 4 |
| D4 overhead | signal sampling + decision P99 ≤ 5 ms |

**Resource-control decision:**

- **GO** if D1–D4 pass and E7 passes.
- **CONDITIONAL GO** if D1 passes in ≥ 2 of 3 trials and D2–D4 pass, or if D passes but E7 fails.
- **NO-GO** if D2 or D3 fails, or if D1 passes in < 2 trials.

## 8. Phase E: controller ablation (MLX, measured; conditional on the feasibility gates)

### 8.1 Workload

- **Device selection:** holdout devices ranked by (−revisits in the first 30 requests, −total requests, index), **excluding** the P4-D0 ablation devices {37, 22, 28, 38, 58, 18}. The top 6 are taken, each truncated to its first 30 requests. That gives devices 12, 11, 35, 40, 47 and the next one by rank.
- **Execution:** one worker, FIFO, virtual clock that skips idle gaps; every prefill, restore, write, SHA and fsync runs for real.
- **Requests:**
  - first turn = prefix + 96 tokens, with prefix = min(1024, max(512, 256 · round(inp / 1024))) tokens (P4-D0 rule);
  - each revisit = 96 tokens;
  - no decode, as in P4-D0;
  - token content is synthetic, from a deterministic hash of (device, session, turn).
- **Budget:** 256 MB.
- **Memory schedule** (the same for every policy):
  - real co-tenant at 2,048 MiB during requests [10, 20) of each device, 0 otherwise;
  - the reactive policies read the §7.2 budget from live OS signals, with B_cfg = 256 MB;
  - the P4-D0 simulated pressure events are **off**.
- **Failure injection:** 10% bit flip and 5% delete per write, deterministic by hash. The same draws apply to every policy that writes.
- **Parameters:** λ = 2 s/GB. θ and the predictor are frozen from Phase B dev calibration at λ = 2 (`frozen.json`), whatever the Phase B holdout outcome.

### 8.2 Policies

| Policy | predict | react | recover | format |
|---|---|---|---|---|
| LRU | – | – | – | — |
| REACT | – | ✓ | – | FULL |
| PRED | ✓ | – | – | FULL |
| PRED_REACT | ✓ | ✓ | – | FULL |
| PRR | ✓ | ✓ | ✓ | FULL |
| PRR-INC | ✓ | ✓ | ✓ | COMPACT |

Policies without the react flag do not read OS signals. They still enforce the fixed 256 MB budget.

PRR-INC runs only if C1 and C4 pass.

### 8.3 Metrics

- P50 and P95 TTFT; completion latency;
- SSD bytes; write amplification;
- peak and mean resident state;
- process footprint: peak and mean of measured samples;
- hits, restores, recomputes;
- the §4 fairness metrics; starvation;
- failed and tainted outputs; recovery outcomes;
- controller decision time P50 and P99;
- over-budget MB·s against B_applied.

**Statistics:**

- Paired by device.
- Ratios of sums, with a 95% cluster bootstrap over devices (2,000 resamples).
- With 6 devices the CIs are wide; this is stated, and gates use the CI bound only where written.

### 8.4 Gates (frozen)

| Gate | Pass condition |
|---|---|
| E1 prediction value | PRED_REACT / REACT bytes ≤ 0.70, and P95 TTFT ratio ≤ 1.10 |
| E2 controller latency | PRR / LRU P95 TTFT ≤ 0.90, with 95% CI upper < 1.0 |
| E3 recovery | PRR and PRR-INC: 0 failed and 0 tainted outputs; every injected-damage restore detected |
| E4 fairness | PRR Jain ≥ LRU Jain − 0.05, and PRR worst-session slowdown ≤ 1.25 × LRU's |
| E5 overhead | PRR controller decision time P99 ≤ 5 ms (includes signal sampling) |
| E6 incremental | PRR-INC / PRR bytes ≤ 0.50, P95 TTFT ratio ≤ 1.10, and E3 holds for PRR-INC |
| E7 resource | for PRR, B_applied < 0.75 × B_cfg on ≥ 1 tick while the co-tenant is held on every device; resident ≤ 1.25 × B_applied after every post-service step; no safety abort |

### 8.5 Decisions

| Component | GO | CONDITIONAL GO | NO-GO |
|---|---|---|---|
| Prediction | Phase B GO and E1 passes | exactly one of Phase B ≥ CONDITIONAL and E1 passes | neither |
| Persistence | §6.4 | §6.4 | §6.4 |
| Resource control | §7.4 | §7.4 | §7.4 |
| Recovery | C4 and E3 pass | one of them passes | neither |
| Overall readiness | all five components ≥ CONDITIONAL GO, E2 and E5 pass, no safety failure | E2 or E5 fails, or a component is NO-GO but no safety failure | a safety or integrity failure |

- "Prediction adds value" is claimed only if E1 passes.
- If a phase cannot run (a safety stop or a failed feasibility gate), its component is **INCONCLUSIVE**.

## 9. Run order

1. Freeze commit: this protocol, code and tests.
2. Phase B dev, which writes `frozen.json` and its hash; commit; then Phase B holdout.
3. Phase C primary.
4. Phase D (smoke on a 20 s schedule, then primary).
5. Phase E dev smoke (1 dev device, 12 requests, PRR and PRR-INC), then the primary in chains of ≤ 2 devices, with a cooling gap of ≥ 60 s between chains.
6. Reports, the tiering doc, the decision log (D17) and the roadmap; LM Studio restored and verified.

## Amendment 1 (2026-12-23, about 22:15 EST): Phase C write budget hit; run order and budget allocation

**What happened.** The Phase C primary (`results/p4d1/persist/persist.json`) stopped itself at its preregistered 10 GB Phase C write budget, as designed:

- 30 of 36 persistence cases were complete; the 31st crossed the budget.
- Missing: 4K/seed 7002/COMPACT and all four 4K/seed 7003 cases.
- The damage cases and the memory-release test did not run.
- Cause: the per-case write estimate was too low (FULL at 4K writes about 0.94 GB per case), and the persistence smoke had already used 5.5 GB.

**Status at the time of this amendment:**

- Phase B, C-part 1 and D are complete, and their outcomes were observed. The Phase D outcome was observed before this amendment.
- Cumulative file writes: about 17.3 GB.

**What changes:** operational only. No gate, threshold, estimator or selection rule changes.

1. **Phase E runs next**, with its 40 GB budget, before the rest of Phase C, because it is the primary ablation. The cumulative cap stays at 60 GB.
2. **Phase C part 2** then runs with budget = min(10 GB, 60 GB − cumulative − 1 GB margin). Items run in this priority order, and an item is skipped if it would exceed the budget:
   - (a) verified damage cases, APPEND and COMPACT, at 2K, seeds 7001–7003;
   - (b) verified damage cases, FULL and CHUNKED, at 2K, seed 7001;
   - (c) the memory-release test;
   - (d) the missing 4K COMPACT cases (seeds 7002 and 7003);
   - (e) unverified damage cases at 2K, seed 7001.
3. **Gate evaluation on what ran.**
   - C1–C3 are evaluated on the completed cases. The FULL/COMPACT ratios at 4K use the seeds available for each format.
   - C4 is evaluated on the verified damage cases that ran.
   - Anything that did not run is reported as missing, never imputed.

## Amendment 2 (2026-12-23, about 22:50 EST, after all runs): write-budget accounting disclosure

This amendment discloses an accounting gap; it changes nothing.

**What the cumulative tally missed:**

- The chain scripts' running total of SSD writes did not include the three pre-freeze cache-structure probes (`results/p4d1/probe/`), which wrote **2.15 GB**.
- For the Phase C part 2 memory-release item it charged an estimate (0.7 GB) instead of the measured bytes, which were about 0.76 GB.

**Final totals:**

| Item | GB |
|---|---|
| Tracked file writes | 58.93 |
| Pre-freeze probes | 2.15 |
| **Total** | **≈ 61.1** |

- The total is about 1.1 GB (1.8%) **over** the preregistered 60 GB cumulative cap.
- The per-run cap (15 GB) and the Phase E cap (40 GB; 34.8 GB used) held.
- The Phase C cap (10 GB per part) held: part 1 stopped at 10.2 GB on its guard, and part 2 used 6.47 of its 6.5 GB.

No gate or outcome depends on this. It is recorded as a budget-accounting deviation.
