# P4-C1-V protocol: prediction validation and controllable KV-cache feasibility

**Status:** frozen 2026-12-23, before the development selection, the development smoke and any holdout request. The freeze record at the end of this file is appended once, after the development selection and smoke and before the first holdout request. It records the selected gate, the code hash and the smoke outcome.

**Code:**
- `experiments/p4c1v/design.py`: candidate predictors, the HG policy, the holdout plan and the write budget.
- `experiments/p4c1v/predict_eval.py`: replay, labels, the selection rule and calibration.
- `experiments/p4c1v/run.py`: the live runner.
- `experiments/p4c1v/analyze.py`: integrity, write budget, gates and decisions.
- `experiments/p4c1v/run_chain.sh` and `run_all.sh`.
- `experiments/p4c1v/profiler_lean.py` (§11) and `experiments/p4c1v/kv_backend.py` (§12) are written later in the phase. They have their own gates here, and no holdout data depends on them.

**Changes:** after the first holdout request, nothing in this document or in those files changes. Any later deviation is reported as a deviation, beside the frozen result.

**Baseline (preserved, not rerun):** P4-C1 (decision D14, commit `f683746`).

| P4-C1 component | Result |
|---|---|
| Gated scheduling (CG) | GO: high-contention pooled P95 CG/FIFO 0.644 [0.609, 0.983]; low contention 1.002 |
| Frozen `queue` gate | Precision 1.00, recall 0.569 on Yq: CONDITIONAL GO |
| Profiler | 1.05% of a core: CONDITIONAL GO |
| KV restore | Correct 15/15; offload cost GO |
| Engine SSD writes | 11.5–21 GB per session |
| Tiering readiness | INCONCLUSIVE |

None of these results is changed here. P4-C1-V asks new questions with new gates, on new data.

## 1. Questions

| | Question | Registered criterion |
|---|---|---|
| **Q1 (primary)** | Does a history-based predictor reach high recall without losing precision, on new holdout traces, using only decision-time information? | §9.1 |
| **Q2** | Does gating CA with that predictor (HG) keep the high-contention gain and the low-contention safety of CG, on more independent traces? Is the P4-C1 HS gain robust to leaving out any one trace? | §8, §9.2 |
| Q3 | Can the profiler meet ≤ 1% of one core without losing the signals a controller needs? | §11, §9.3 |
| Q4 | Can an installed backend explicitly save, restore and release KV state, correctly and at a measurable cost? | §12, §9.4 |
| Q5 | Can the next phase implement real KEEP, OFFLOAD and EVICT actions? | §9.5 |

## 2. Information rule (unchanged from P4-C1)

At a decision, a policy or predictor sees only:
- the queued requests;
- its own dispatch history (session, chunk keys and time of each dispatched request);
- model B advanced with the dispatched requests.

It never reads future arrivals, the trace file, server-reported cached tokens of the current run, or future cache states. Unit tests check this (`tests/unit/test_p4c1v.py`).

## 3. Predictors

### 3.1 Inherited (unchanged)
`static`, `queue` and `history`, exactly as in P4-C1 §3.

### 3.2 Candidate history-based predictors (frozen set; deterministic; no machine learning)

| Component | Definition (decision-time information only) |
|---|---|
| Q(θ) | Queue loss: a model-B simulation of FIFO service of the queue leaves some queued request with ≥ θ fewer cached tokens than now (P4-C1 `queue` when θ = 256) |
| A(θ) | Already lost: some queued head-of-line revisit has lost ≥ θ tokens of its reusable prefix. Reusable = the common chunk prefix with the session's last dispatched prompt, from the scheduler's own history; lost = reusable − model-B cached tokens now |
| R(W) | Recent-served loss: a session dispatched within W s and not queued would lose ≥ 256 cached tokens under FIFO service of the queue (the P4-C1 `history` extension) |
| E(W) | Recent loss event: some request dispatched within the last W s was dispatched with an already-lost prefix (model-B view at its dispatch; no server outcome) |

| Candidate | Rule (flag = OR of components) |
|---|---|
| HL256 | Q(256) ∨ A(256) |
| HL1024 | Q(1024) ∨ A(1024) |
| HLR30 / HLR60 / HLR120 | Q(256) ∨ A(256) ∨ R(30 / 60 / 120) |
| HLE30 / HLE60 / HLE120 | Q(256) ∨ A(256) ∨ E(30 / 60 / 120) |

These features cover:
- current footprint and estimated residency (model B);
- recent session reuse and time since last access (R, E);
- queue composition and prefix size (Q, through the simulation);
- recomputation cost (lost tokens);
- recent cache-loss events (E).

**Disclosure:** this candidate set was written after an exploratory look at the development data (§3.3). The holdout data does not exist yet.

**Important caveat, stated before any result.** Model B has been exact on this runtime: 640/640 in P4-C1. Component A therefore detects a loss that has already happened, so its agreement with label Yq is largely residency arithmetic, not foresight. Labels Y4 and Yf (§5) are the tests that go beyond it. Only Yf isolates future arrivals. No claim of future-arrival forecasting is made unless Yf supports it, and Yf carries no GO gate.

### 3.3 Selection (development data only; rule frozen here)

**Development data:**
- the P4-C evaluation logs (4 sessions, max_tokens = 1);
- the P4-C1 evaluation logs (5 sessions, streamed, 64 tokens);
- FIFO runs, replayed offline.

Both data sets were analysed in earlier phases. Here they are development data only and are never reported as independent evidence.

**Rule:**
1. **Eligible:** dev Yq precision ≥ 0.95, recall ≥ 0.80, and low-contention activation ≤ 0.05. Low-contention activation is the share of decisions flagged in LS, LN and LC4 FIFO runs.
2. **Choice:** among eligible candidates, the highest Y4 F1. Ties (within 0.005) go to the lower activation share, then to fewer components, then to table order.
3. **Simulation check** (development simulator, seeds 1–20, all six workloads). HG with the chosen gate must:
   - keep ≥ 95% of CA's simulated HS log-improvement over FIFO;
   - have a worst single-trace HG/FIFO P95 ratio ≤ 1.02 over LS, LN, NZ and MN.

   If it fails, take the next candidate in rule-2 order.
4. **No eligible candidate:** a calibrated variant is justified. The `calibration_tables` give the dev frequency of Yq per flag state of each candidate. The calibrated variant flags when the dev frequency for its state is ≥ 0.5, over the candidate with the highest dev Yq F1. It is selected and frozen the same way.

   If a deterministic candidate is eligible, the calibrated variant is not built (not justified). This is recorded.

**Calibration (reported for every predictor):**
- The probabilities come from the dev frequency of Yq given the flag state, frozen from development data.
- On the holdout: the Brier score, the Brier score of the base rate (climatology), skill = 1 − Brier/climatology, and reliability (predicted vs observed rate per flag state, with counts).

## 4. Policies

| Policy | Rule |
|---|---|
| **FIFO** | P4-C1, unchanged |
| **CA** | P4-C always-on cache-aware, unchanged (20 s waiting override) |
| **CG** | P4-C1 contention-gated, unchanged: `queue` gate, 20 s override, bypass bound B_MAX = 4 |
| **HG** | The CG rule exactly (override, then bypass bound, then gate → CA choice, else FIFO) with the selected §3.2 predictor as its gate |

RR is not run. Its role in P4-C1 was descriptive.

The decision log is as in P4-C1. Every CG and HG decision records:
- its gate output: kind, flag, component flags, lost tokens and cost;
- its reason code;
- its bypass count;
- its scheduler time.

## 5. Labels (ground truth from the server only)

**Event:** a revisit whose server-reported cached tokens, floored to whole chunks, fall short of its reusable prefix (P4-C1 §5).

| Label | Definition at a logged decision |
|---|---|
| **Yq** (primary, as P4-C1) | Some request queued at the decision is an event when served |
| **Y4** (forecast) | One of the next 4 dispatched requests is an event |
| **Yf** (future arrivals only; reported, no gate) | One of the next 4 dispatched requests that was *not* queued at the decision is an event |

**Scope.** The primary scope is the holdout FIFO runs, replayed offline. Other policies are reported descriptively.

## 6. Workloads and holdout plan

**Workloads:** the P4-C1 workloads unchanged (HS, LS, LN, NZ, MN, HO; P4-C1 §6). They cover:
- low, near-capacity and high contention;
- normal and near-saturation load, with overload (HO) as a separate stress condition;
- uniform, Zipf and cyclic reuse;
- 4K and 8K prefixes;
- streamed multi-token outputs (max_tokens = 64).

**Holdout seeds:** new, never used before, sequential per workload, and simulated only for session timing.

| Workload | Seeds |
|---|---|
| HS | 9521–9525 (5 traces) |
| LS | 9621, 9622 |
| LN | 9721 |
| NZ | 9821 |
| MN | 9921 |
| HO | 9971 (stress) |

That is 11 traces × 4 policies = 44 runs and 704 scored requests.

**Coverage choice.** The P4-C1 HS result rested on 3 traces, one with a long FIFO tail. This plan adds 5 new HS traces, the main purpose of the replication, plus at least one trace of every other condition. The HS seeds are taken in sequence, whatever their simulated duration, because dropping sparse traces would bias the HS comparison toward heavier load.

**Power and time limit.** One fanless MacBook Air on AC power. About 3.9 h of live time is available inside the 8 h phase, which bounds the plan at 11 traces. More LS, NZ and MN traces would need another phase.

**Orders:** 4 × 4 Latin square over (FIFO, CA, CG, HG).

| Session | Traces (order) | Simulated minutes |
|---|---|---|
| 1 | HS 9522 (FIFO, CA, CG, HG) | 34.1 |
| 2 | HS 9523 (CA, HG, FIFO, CG); LS 9621 (CG, FIFO, HG, CA) | 26.3 + 11.4 |
| 3 | HS 9525 (HG, CG, CA, FIFO); LS 9622 (FIFO, CA, CG, HG) | 16.0 + 15.0 |
| 4 | HO 9971 (CA, HG, FIFO, CG); MN 9921 (CG, FIFO, HG, CA) | 14.4 + 14.1 |
| 5 | HS 9524 (FIFO, CA, CG, HG); LN 9721 (HG, CG, CA, FIFO) | 14.0 + 13.5 |
| 6 | HS 9521 (CG, FIFO, HG, CA); NZ 9821 (CA, HG, FIFO, CG) | 12.9 + 12.8 |

**One policy run (unchanged from P4-C1):**
1. Reset by reload.
2. 60 s idle.
3. Warm-up.
4. The trace in real time, one request in flight.
5. End sentinel.
6. Server-log verification and checkpoint.

**Session timing:**
- **Cool start:** the P4-B cool start.
- **Skip rule:** a trace is skipped, never split, if elapsed + 1.10 × estimate would pass 48 min. Skips are logged and reported.
- **Hard cap:** 50 min per session (a guard stop).
- **Gaps:** 180 s between sessions.

**Development smoke** (not pooled; dev seeds):
- HS seed 3, first 8 requests: HG, FIFO;
- LS seed 4, first 8 requests: HG.

## 7. Measures (as P4-C1 §7)

**Per request:**
- arrival-to-first-token (A2FT) and arrival-to-completion (A2C);
- queue wait;
- server-reported cached tokens;
- output tokens.

**Per run:**
- P50/P95 A2FT; P95 A2C;
- P50/P95/max wait;
- hit share and residency share;
- events;
- recompute tokens;
- throughput and goodput;
- Jain index over session means; worst session mean;
- overrides;
- gate share;
- scheduler time (P50, max);
- model B agreement.

**Starvation event:** a request whose wait under a policy exceeds its FIFO wait in the same trace by more than 20 s.

## 8. Scheduling gates (frozen)

**Statistics (P4-C1 §8):**
- Pooled ratios over all requests of the named traces.
- 95% CIs from two bootstraps (5,000 resamples, seed 1): trace-cluster, and paired request-level within trace.
- A gate uses **the larger upper bound** ("upper").

The gates apply to HG (primary). S1–S5 also apply to CG, as a replication of the P4-C1 result on new traces.

| Gate | Requirement |
|---|---|
| **V** | Every holdout session passes its integrity check: the P4-C1 check, plus the HG gate logged and the code hash equal to the frozen hash. At least 4 HS and 2 LS traces complete. No invariant violation |
| **E** | Model B agreement ≥ 0.95 (INCONCLUSIVE below 0.90) |
| **OPP** | HS FIFO runs: ≥ 30% of decisions have ≥ 2 heads |
| **S1** (preserve) | (a) HS pooled P95 A2FT X/FIFO ≤ 0.90, upper < 1.00; **and** (b) retention log(X/FIFO) ÷ log(CA/FIFO) ≥ 0.70 when CA/FIFO ≤ 0.95 (otherwise n/a) |
| **S2** (low contention) | LS pooled X/FIFO ≤ 1.05, upper ≤ 1.10; every LS and LN trace ≤ 1.10 |
| **S3** (fairness) | Every HS, NZ and MN trace: X max wait ≤ max(1.10 × FIFO max wait, 35 s). The HS geometric mean of worst-session mean A2FT, X/FIFO, ≤ 1.10. Zero starvation events over non-overloaded traces. Bypass and override invariants hold |
| **S4** (normal / near) | NZ and MN: X/FIFO P95 ≤ 1.10 each |
| **S5** (not one trace) | X/FIFO per-trace P95 ≤ 1.00 in at least ⌈2/3⌉ of complete HS traces, **and** the leave-one-trace-out pooled HS X/FIFO ≤ 0.95 for every left-out trace |
| **S6** (HG only, vs CG) | HG/CG pooled P95 on HS ≤ 1.05 and on LS ≤ 1.05, each with upper ≤ 1.10 |

**Reported, no gate:**
- P50 and mean A2FT ratios;
- A2C;
- CA vs FIFO everywhere (including any P4-C low-contention regression);
- HO stress;
- Jain index;
- scheduler time;
- gate validity: Spearman ρ between gate share and FIFO event share, and high/low separation, for CG and HG.

**Trade-off rule.** If HG raises recall but worsens low-contention latency (S2 or S6 fails), that trade-off is reported. No gate is relaxed.

## 9. Decisions

**9.1 Contention prediction.** Selected predictor, holdout FIFO runs.

| Decision | Condition |
|---|---|
| INCONCLUSIVE | Fewer than 100 labelled Yq decisions; base rate outside [0.05, 0.95]; or E < 0.95 |
| **GO** | All of the criteria below |
| **CONDITIONAL GO** | Yq precision ≥ 0.90, Yq recall ≥ 0.70 and the low-contention constraint hold, but some other GO criterion fails |
| **NO-GO** | Otherwise |

The GO criteria:
- Yq precision ≥ 0.95 and recall ≥ 0.80;
- trace-cluster bootstrap 95% lower bounds of precision ≥ 0.90 and of recall ≥ 0.70;
- Yq false-positive rate ≤ 0.05;
- **low-contention false activation ≤ 0.05**, both in the FIFO replay over LS and LN decisions and in the live HG gate share over LS and LN runs;
- Y4 precision ≥ 0.80 and Y4 recall ≥ 0.70;
- decision agreement ≥ 0.90 with the budget scaled by 0.95 and by 1.05.

Event counts, CIs, calibration and Yf are reported for all predictors.

**9.2 Scheduling.** Decided separately for HG and for CG (replication).

| Decision | Condition |
|---|---|
| INCONCLUSIVE | V or OPP fails, or E < 0.90 |
| **GO** | S1–S5 (and S6 for HG) all pass |
| **CONDITIONAL GO** | S1(a), S2 and S3 pass, and exactly one of {S1(b), S4, S5, S6 for HG} fails |
| **NO-GO** | Otherwise |

**9.3 Profiler** (§11).

| Decision | Condition |
|---|---|
| **GO** | All of: lean configuration ≤ 1% of one core, with the upper 95% bound over paired blocks also ≤ 1%; ≤ 60 MB RSS; ≥ 99% of scheduled samples delivered; every controller-required signal (§11) present in ≥ 99% of samples; every metric classified; and per-request KV eviction available as measured or runtime-reported on the backend in question |
| **CONDITIONAL GO** | Overhead and signal criteria met, but per-request eviction only estimated (LM Studio); or exactly one overhead criterion fails |
| **NO-GO** | Classification incomplete, or the controller signals are lost |

**9.4 Programmable KV cache** (§12).

| Decision | Condition |
|---|---|
| **GO** | All of the criteria below |
| **CONDITIONAL GO** | Save, restore and release work and restored outputs are correct, but one of the following holds: reclamation is not observable; isolation is not shown; restore is slower than recompute at some tested size; or the API exists only for a model or backend not usable with the study's main model |
| **NO-GO** | The API is absent, or a restored output is wrong |
| **INCONCLUSIVE** | Testing was impossible (source/API audit only) |

The GO criteria, on an installed backend and with no fork:
- explicit save, restore and release (erase) through a documented API;
- ≥ 5 repetitions per size;
- restored outputs identical to a fresh computation in every repetition (greedy tokens);
- memory reclamation after release observable (process footprint or a runtime-reported counter);
- slot isolation: restoring or erasing one slot leaves another slot's output unchanged;
- restore faster than recompute at the largest tested size;
- configurable capacity.

**9.5 Tiering readiness.**

| Decision | Condition |
|---|---|
| **GO** | 9.1 GO; 9.2 (HG or CG) GO; 9.4 GO; and each of KEEP, OFFLOAD and EVICT has an interface, a measured cost and correctness evidence on one backend |
| **CONDITIONAL GO** | 9.2 (HG or CG) GO or CONDITIONAL GO, 9.4 GO or CONDITIONAL GO, 9.1 GO or CONDITIONAL GO, and the three actions have interfaces |
| **NO-GO** | 9.2 NO-GO for both, or 9.4 NO-GO |
| **INCONCLUSIVE** | Otherwise |

The P4-C1 offloading-cost result (GO) is carried forward and not re-decided.

## 10. Safety, limits and the SSD write budget

**Unchanged from P4-C1:**
- AC power, lid open, `caffeinate -d -i -s`;
- one request in flight;
- the 10K dispatch cap;
- guards before every request (SafetyGuard, thermal, swap growth ≤ 512 MB within a session, errors, failure rate, sleep);
- cool start;
- runtime check at start and after every reset;
- sentinel;
- per-run verification and checkpoint; stop on a log-match failure or unexpected runtime;
- no overwrite: a session directory is never rerun;
- 180 s between sessions;
- LM Studio restored to `qwen/qwen3-vl-8b`, 8192 context, parallel 4, after every session and after every backend test.

**SSD write budget (frozen):**
- Engine (LLM worker) writes are measured from per-process disk counters after every session (`analyze.py writes`).
- **Live-session limits:**

  | Scope | Limit |
  |---|---|
  | One session | ≤ 30 GB |
  | Cumulative over smoke and holdout | ≤ 150 GB |

- **The chain stops if either limit is exceeded.** Expected: about 12–20 GB per session (P4-C1), so about 100 GB in total.
- **Backend tests (§12):** ≤ 10 GB of state files in total, all written under the scratch directory and deleted afterwards.

**No root, no cache flushes, no new runtime:**
- No root, no system-wide cache flush, no `purge`.
- No change to permanent settings, LM Studio files or models.
- No runtime fork and no replacement of the existing runtime.

**Backend test model and binary:**
- **Model:** one small public GGUF, Qwen2.5-0.5B-Instruct Q4_K_M (491,400,032 bytes; SHA-256 74a4da8c…a9db, equal to the publisher's hash). It is downloaded into the session scratch directory, outside LM Studio's model folder.
- **Why:** no GGUF model is installed, and the llama.cpp slot API cannot be exercised without one. It is the only download.
- **Binary:** the llama.cpp server is the one LM Studio already ships (`llama-server` 1.1.1-dev, commit 0980447). It is run as a separate, temporary process with LM Studio's models unloaded.

## 11. Profiler optimisation (Phase 4)

**Diagnosis (from P4-C1 and the source).** The 0.79% share comes from the sampler's slow thread, every 5 s:
- an LM Studio pid refresh, which iterates over every process and reads each one's executable path and command line;
- the background scan, which reads the memory footprint of every readable process.

**Configurations** (`experiments/p4c1v/profiler_lean.py`, a subclass; the shared sampler is unchanged):

| Configuration | Fast loop | Background scan | Pid refresh |
|---|---|---|---|
| **P0 (P4-C1)** | 1 Hz | Every 5 s | Full, every 5 s |
| **P1 (lean)** | 1 Hz | Every 60 s | Cheap: liveness of the known pids every 5 s; full refresh only when a tracked pid is gone, or every 60 s |
| **P2 (minimal)** | 1 Hz | None | As P1 |

**Measurement:**
- **Design:** paired, alternating blocks P0, P1, P2 and an idle baseline B (the same process sleeping). Each block lasts 180 s, and the pattern is repeated 3 times, in rotated order. Each block runs in a fresh subprocess, so `getrusage` isolates it.
- **Conditions:** LM Studio with qwen loaded and idle (the P4-C1 condition), after the holdout.
- **Overhead:** block CPU minus the mean baseline-block CPU, as a share of one core. The mean is reported with a t-based 95% upper bound over the 3 pairs.
- **RSS:** peak RSS.
- **Delivery:** delivered sample share.

**Controller-required signals**, which must be present in ≥ 99% of fast samples:
- available memory, pressure, swap and swap growth;
- LLM worker footprint;
- GPU device utilisation;
- thermal state;
- system disk counters;
- LLM worker disk counters.

Background footprint is optional: it is a diagnostic, not a controller input.

**Classification.** Every metric is classified as measured, runtime-reported, estimated or unavailable. Per-request eviction bytes on LM Studio remain *estimated* (model B), never "measured".

## 12. Programmable KV-cache backend audit (Phase 5)

**Audit.** From the installed binary's help text, the official llama.cpp server documentation and observed behaviour:
- slot save, restore and erase (`POST /slots/{id}?action=save|restore|erase`, enabled by `--slot-save-path`);
- slot listing (`GET /slots`);
- per-slot isolation (`--parallel`, `id_slot`);
- capacity (`-c`, `--kv-unified-per-slot`, `--cache-ram`, `--cache-idle-slots`).

The installed MLX stack (the engine's Python, `mlx_lm` / `mlx_vlm` prompt-cache save and load, `mx.clear_cache`, memory limits) is audited from source as a second backend. Its save and restore were measured in P4-C1.

**Feasibility proof of concept** (`experiments/p4c1v/kv_backend.py`): the installed `llama-server`, the test model, 2 slots, prefixes of about 1K, 2K and 4K tokens, 5 repetitions per size after a warm-up. Each repetition measures:
- prefill (recompute) time;
- save latency;
- state-file size;
- erase;
- restore latency;
- greedy output after restore against a fresh recompute: identical tokens over 16 steps (temperature 0);
- the process footprint before and after erase (memory reclaimed; reported as observed, which may be zero if the KV buffer is preallocated);
- bytes written (file sizes and per-process disk counters);
- repeated-save amplification: saving the same slot 5 times, bytes written ÷ state size, and whether the files are identical;
- isolation: slot B's greedy output before and after slot A's restore and erase.

**Comparisons.** Absolute latencies are never compared across backends or models. Only within-backend ratios (restore ÷ recompute) are interpreted.

## 13. Smoke gates and freeze record

**Smoke gates (as P4-C1 K1–K7, on the P4-C1-V smoke):**

| Gate | Requirement |
|---|---|
| K1 | Aligned and verified |
| K2 | No dispatch before arrival |
| K3 | Decision log complete, HG gate logged, no invariant violation |
| K4 | Streamed multi-token output |
| K5 | Model B agreement ≥ 0.95 |
| K6 | The HG gate fires in HS and never in LS |
| K7 | Guards, sentinel and restore |

**If any smoke gate fails, the holdout does not start.** The failure is reported and P4-C1-V continues with Phases 4 and 5 only.

## 14. Stop conditions

Stop and report if:
- a critical guard fails;
- the runtime cannot be restored;
- integrity is compromised;
- the write budget is exceeded;
- a change would invalidate this protocol;
- work would need a backend fork.

A failed gate is reported. The threshold is not changed and nothing is tuned on holdout traces. RL, the adaptive controller and cross-device work are not started.

---

## Freeze record (2026-12-23, 07:31, before any holdout request)

**Development selection** (`results/p4c1v/dev/predictor_dev.json`; P4-C + P4-C1 FIFO runs):

| Candidate | Dev Yq precision / recall | Dev Y4 precision / recall | Low-contention activation | Eligible |
|---|---|---|---|---|
| HL256 | 1.00 / 1.00 | 0.94 / 0.90 | 0.00 | yes |
| HL1024 | 1.00 / 1.00 | 0.94 / 0.90 | 0.00 | yes |
| HLR30 | 0.95 (just below the bound) / 1.00 | 0.92 / 0.94 | 0.00 | no |
| HLR60, HLR120 | 0.93 / 1.00 | 0.92 / 0.96 | 0.00 | no |
| HLE30 / 60 / 120 | 0.93–0.94 / 1.00 | 0.87–0.88 / 0.90 | 0.00 | no |

- **Selected: HL256** (Q(256) ∨ A(256)). It ties with HL1024 on Y4 F1, activation share and component count, and wins on table order.
- **Calibrated variant:** not justified. A deterministic candidate is eligible (§3.3, step 4).
- **Comparators on the same data:** queue 1.00 / 0.70, history 0.93 / 0.92.

**Simulation check** (`results/p4c1v/dev/sim_dev.json`, dev seeds 1–20): **pass**.
- HG keeps 1.00 of CA's HS log-improvement: HS geometric mean 0.754, the same as CA.
- The worst LS/LN/NZ/MN single-trace HG/FIFO ratio is 1.000.
- The HG gate share is 0.54 on HS, 0.00 on LS/LN, 0.05 on NZ and 0.06 on MN.

**Code hash:** `design.code_hash()` = `428b969235a48d4c` (HG_GATE = "HL256").

**Development smoke** (`results/p4c1v/smoke`, 07:20–07:30): **K1–K7 all pass.**
- 36 of 36 requests aligned and 3 of 3 runs verified.
- Model B agreement 1.00 (24 scored).
- HG gate on in 25% of HS decisions and 0% of LS decisions.
- No invariant violation; swap growth 0 MB; pressure 1; thermal state 0.
- Observed run lengths were within 0.3% (HS) and 9% (LS) of simulated.

**Disclosed deviation: the first smoke attempt** (`results/p4c1v/smoke_attempt1`, preserved).
- It aborted at the first revisit, because `design.py` did not re-export `SUFFIX`, which the runner uses for `expected_reusable`.
- The fix adds one re-export line: `SUFFIX, TEMPLATE = D1.SUFFIX, D1.TEMPLATE`. It changes no logic and not the code hash.
- The smoke was rerun under the name `smoke` from a fresh directory. The attempt's engine writes (well under 1 GB) are not in the write ledger.

The plan in §6 is unchanged.
