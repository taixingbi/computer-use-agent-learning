# P4-C1 protocol: contention-gated scheduling and device-aware KV-cache research

**Status:** frozen 2026-12-22, after the development smoke and before any P4-C1 evaluation request (§13 records the freeze commit, code hash and smoke outcome).
- **Code:**
  - `experiments/p4c1/design.py`: predictors, policies, workloads, evaluation plan and the development simulator.
  - `experiments/p4c1/predict_eval.py`: the decision-level prediction evaluation.
  - `experiments/p4c1/run.py`: the live runner.
  - `experiments/p4c1/analyze.py`: metrics, gates and decisions.
  - `experiments/p4c1/run_chain.sh` and `run_all.sh`: the chain scripts.
- **Hash:** `design.code_hash()` covers model B, the P4-C policies, the predictors, the CG policy, the trace generator, the workload table and every constant in §3–§4. It is recorded in every session's RUN phase and trace file.
- **Changes:** after the first evaluation request, nothing in this document or in those files changes. Any later deviation is reported as a deviation, beside the frozen result.

**Context:**
- P4-B-V (D12) validated capacity model B: a record-LRU with a 1,792 MiB budget.
- P4-C (D13) showed always-on cache-aware scheduling (CA):
  - pooled P95 arrival-to-first-token (A2FT) at 0.567× FIFO on an overloaded 6 × 8K cyclic workload;
  - but a 1.32× P95 regression on one low-contention 4 × 4K trace. CA defers compulsory first visits when nothing would be evicted anyway.
- P4-C1 asks whether a contention gate keeps the first result without the second.

**Fixed inherited components:**
- model B (never refitted; every parameter is in `results/p2g/frozen_model.json` plus the 1,792 MiB budget);
- the P4-C policies FIFO, RR and CA, imported unchanged from `experiments/p4c/design.py` (W_MAX = 20 s);
- the P4-C prompt construction;
- the P4-B session machinery: guards, reset by reload, end-of-block sentinel, per-run verification, checkpoints.

## 1. Questions

| | Question | Registered criterion |
|---|---|---|
| **Q1** | Can an interpretable predictor, using only decision-time information, tell when the queued work will lose cache residency? | §9.1: decision-level precision/recall against server-reported residency loss in FIFO runs, plus trace-level agreement (G5) |
| **Q2 (primary)** | Does contention-gated CA (CG) keep CA's high-contention improvement without CA's low-contention regression? | G1–G5 (§8) |
| Q3 | Which resource signals can this device provide, and how reliable are they? | §11 (profiler) |
| Q4 | What does KV offloading cost on this device's SSD, including cold reads? | §12 (offloading-cost validation) |
| Q5 | Is the evidence sufficient to begin device-adaptive KV tiering? | §9.5 |

## 2. Information available at a decision (leakage rule)

A policy or predictor may use only:
- the requests that have arrived and are queued: arrival offset, session, prompt chunk keys and token count;
- its own dispatch history: session, chunk keys and decision time of each request it has dispatched;
- model B advanced with exactly the requests already dispatched, in dispatch order.

It never reads:
- future arrivals;
- the trace file;
- server-reported cached tokens of the current run;
- future cache states.

Unit tests check this (`tests/unit/test_p4c1.py`):
- the estimator is not mutated by prediction;
- picks are identical whatever later arrivals exist;
- picks are always queued requests.

## 3. Contention predictors

The **residency-loss target** at a decision is: serving the current queue in arrival order would leave some queued request with fewer cached tokens at its service than it has now.

| Predictor | Rule (MiB under model B: a 4 MiB KV record plus a 10 MiB rotating record per 256-token chunk) |
|---|---|
| **static** (capacity threshold) | The summed full-prefix footprint of every session seen so far (queued or served) exceeds 1,792 MiB |
| **queue** (queue-aware working set) | In a simulation of FIFO service of the whole queue, on a copy of model B, some queued request is served with ≥ 256 fewer predicted cached tokens than it has now |
| **history** (access-history aware) | As queue, plus sessions served within the last H = 60 s that are not queued (likely to return): contention also if one of their resident prefixes would lose ≥ 256 tokens |

**Inputs.** Together these use:
- model B;
- current residency;
- footprint per prefix;
- the queue depth and content (including the incremental footprint of the uncached part of each queued request);
- recent access history.

Expected recomputation cost is the predicted uncached-token count, which CA and CG already minimise. No machine learning is used.

**Gate predictor of CG: `queue`.**

It was selected on development data only, by the rule fixed before the selection:
- **Data:** the simulator on dev seeds 1–20 for all six workloads, and a replay of the P4-C logs (development data; P4-C's results are not reused as evidence here).
- **Rule:** choose the predictor whose CG variant
  - keeps ≥ 95% of CA's simulated log-improvement on HS;
  - and minimises the worst simulated CG/FIFO P95 ratio over LS, LN, NZ and MN;
  - with ties going to the predictor with fewer gate activations.

**Dev values** (`results/p4c1/dev/sim_dev.json`, the final configuration: 16 requests per trace, arrival-ordered ids):

| Predictor | Simulated CG/FIFO P95 on HS (geometric mean) | Worst single-trace ratio over LS/LN/NZ/MN | Gate share on HS |
|---|---|---|---|
| static | 0.754 | 1.038 (MN) | 0.86 |
| queue | 0.753 | 1.000 | 0.26 |
| history | 0.753 | 1.000 | 0.47 |

- CA alone simulates at 0.754 on HS, with a worst low/near-trace ratio of 1.228 (LN).
- Queue and history tie on the criterion; queue wins the tie-break (fewer activations).

On the P4-C FIFO-run replay (label Yq, §5), queue had precision 1.00, recall 0.73 and false-positive rate 0.00. Static was 0.81 / 1.00 / 0.30, and history 0.94 / 0.94 / 0.08.

## 4. Policies

Per-session FIFO always holds: a policy chooses among the head-of-line requests of sessions with queued work.

| Policy | Rule |
|---|---|
| **FIFO** | Earliest arrival |
| **RR** | P4-C round-robin, with the P4-C 20 s waiting-time override (unchanged) |
| **CA** | P4-C always-on cache-aware: fewest predicted uncached tokens, ties by arrival; 20 s override (unchanged) |
| **CG** | Contention-gated cache-aware (below) |

**CG, in priority order:**
1. **Waiting override:** if a head-of-line request has waited ≥ 20 s, serve the oldest such request (`override_wait`).
2. **Bypass bound (bounded reordering):** if a head-of-line request has been overtaken B_MAX = 4 times, serve the oldest such request (`override_bypass`).
3. **Gate:** if the gate predictor flags contention and there are ≥ 2 heads, apply the CA choice (`gate_on_ca`, or `gate_on_same` when the CA choice is the oldest head anyway).
4. **Otherwise FIFO** (`gate_off_fifo`, or `single_head`).

The gate cannot fire merely because the queue is non-empty: a queue whose FIFO service evicts nothing never flags (unit test).

**Decision log.** Every decision records:
- the reason code;
- the gate output (flag, predicted queued loss tokens, number of resident queued requests, predictor cost in µs);
- queue length and head sessions;
- predicted cached tokens of every head;
- the pick's bypass count;
- whether the pick differs from FIFO;
- the scheduler's computation time.

## 5. Contention labels (ground truth from the server only)

A **residency-loss event** is a revisit request whose server-reported cached tokens, floored to whole 256-token chunks, fall short of the prefix it could reuse (`expected_reusable`, a property of the prompts). The estimator never produces a label.

| Label | Definition (at a logged decision) |
|---|---|
| **Yq** (primary) | Some request queued at the decision is a residency-loss event when it is served |
| Y4 (forecast, descriptive) | One of the next 4 dispatched requests is a residency-loss event. Those requests may arrive after the decision, so Y4 tests forecasting of future arrivals, not only residency arithmetic |

**Caveat.** Model B's one-step residency predictions have been exact before. Precision/recall against Yq therefore partly measures residency arithmetic, not foresight. Y4 and the trace-level criterion G5 are the checks that go beyond it. The report says so.

Predictor evaluation replays every logged run offline, at the logged decision times and in the logged dispatch order. The **primary scope is FIFO runs**: FIFO is the order the gate predicts about. Other policies are descriptive.

## 6. Workloads, evaluation traces and plan

**Load.** Load is set by the FIFO utilisation in the development simulation, including streamed decode:
- near-saturation ≈ 0.9;
- normal ≈ 0.6;
- overloaded ≈ 1.4.

The overloaded condition is a separate stress condition and enters no gate.

| Workload | Sessions × prefix | Popularity | Arrivals | Mean gap | Contention | Load | Role |
|---|---|---|---|---|---|---|---|
| **HS** | 6 × 8K | cyclic | bursty | 11.0 s | high (2,604 MiB, past the 8K cliff) | near-saturation | primary (G1, G3) |
| **LS** | 4 × 4K | uniform | bursty | 6.8 s | low (fits) | near-saturation | primary (G2) |
| LN | 3 × 8K | Zipf (1/rank) | Poisson | 7.0 s | low (fits) | normal | G2 |
| NZ | 5 × 8K | Zipf | bursty | 6.8 s | near capacity | near-saturation | G3, G4 |
| MN | 3 × 8K + 4 × 4K | uniform | bursty | 11.0 s | high (≈ 2,140 MiB) | normal | G3, G4 |
| HO | 6 × 8K | cyclic | bursty | 7.0 s | high | overloaded (stress) | reported only |

**Trace construction:**
- **Bursts:** burst sizes are geometric with mean 4, requests 0.3 s apart within a burst, and burst starts follow a Poisson process (as P4-C).
- **Ordering fix:** request ids and turn numbers follow arrival order. P4-C's generator could number overlapping bursts out of arrival order: 5 of P4-C's 288 trace requests were affected, and none changed a revisit label in service order.
- **Requests:** 16 per trace. Each prompt is the P4-C prompt: the session prefix (L − 128 tokens) plus a unique deterministic 128-token tail. Prompts are byte-identical across policies, at identical logical arrival offsets.

**Outputs.** Every scored request is streamed with **max_tokens = 64** (the P4-B streamed path).
- First token = the first streamed token seen by the client.
- Completion = end of stream.
- The client's 1.05 s post-request settle, inherited unchanged, is part of every service slot and is not counted in any latency.

**Seeds:**
- Development: 1–20 (simulation and smoke only).
- Evaluation: HS 9501–9503, LS 9601–9603, LN 9701, NZ 9801, MN 9901, HO 9951.
- Evaluation seeds were simulated only for session timing (`est_trace_s`), never for policy outcomes.

**Plan.** Every evaluation trace runs all four policies. Orders come from a 4 × 4 Latin square: each policy once in each position.

| Session | Traces (order) |
|---|---|
| 1 | HS 9501 (FIFO, RR, CA, CG); NZ 9801 (CG, CA, RR, FIFO) |
| 2 | LS 9601 (RR, CG, FIFO, CA); HS 9502 (CA, FIFO, CG, RR) |
| 3 | HS 9503 (CG, CA, RR, FIFO); LS 9603 (FIFO, RR, CA, CG) |
| 4 | LS 9602 (CA, FIFO, CG, RR); LN 9701 (RR, CG, FIFO, CA) |
| 5 | MN 9901 (FIFO, RR, CA, CG); HO 9951 (CG, CA, RR, FIFO) |

**One policy run:**
1. Cache reset (reload with identical settings).
2. 60 s idle.
3. Block warm-up (first request after idle; never scored).
4. The trace in real time: arrivals at fixed offsets from t0, one request in flight.
5. End-of-block sentinel.
6. Verification against the server log, then a checkpoint.

**Session timing:**
- A session starts with the P4-B cool start (≥ 120 s cool, 3 baseline pairs, 120 s idle).
- A whole trace is skipped, never split, if `elapsed + 1.10 × estimate` would pass 44 min. A skip is logged and reported.
- 180 s pass between sessions.

## 7. Measures

**Per request, measured:**
- A2FT = dispatch wall time − arrival wall time + client first-token time;
- arrival-to-completion (A2C) = stream-end wall time − arrival wall time;
- queue wait;
- server-reported cached tokens;
- output tokens.

**Per run:**
- P50/P95 A2FT and A2C;
- P50/P95/max wait;
- maximum per-session mean wait;
- hit share (cached ≥ 256);
- residency share (reported cached ÷ reusable, over revisits);
- residency-loss events;
- recompute tokens (prompt − cached);
- throughput;
- goodput (A2FT ≤ 10 s) per minute;
- Jain index over per-session mean A2FT;
- worst session mean A2FT;
- overrides;
- share of decisions with ≥ 2 heads;
- share differing from FIFO;
- gate share;
- scheduler time per decision (µs; P50, max);
- model B agreement (predicted vs reported cached tokens, whole chunks).

**Starvation event:** a request whose wait under a policy exceeds its own wait under FIFO in the same trace (same request id) by more than W_MAX = 20 s.

## 8. Gates (frozen)

**Statistics:**
- Pooled ratios combine all requests of the named traces.
- **CIs:** two 95% bootstraps (5,000 resamples, seed 1):
  - (a) trace-cluster: resample traces;
  - (b) paired request-level: within each trace, resample request ids, the same ids for both policies.
- A gate uses **the larger of the two upper bounds**.
- Per-trace ratios are reported without CIs.

| Gate | Requirement |
|---|---|
| **V** (validity) | Every evaluation session passes its integrity check (all requests aligned, every run verified, no stop, runtime as expected, LM Studio restored, guards before every request, no dispatch before arrival, CG gate logged). At least 2 HS and 2 LS traces complete. No scheduler-invariant violation in the logs |
| **E** (estimator) | Model B agreement ≥ 0.95 over all scored requests. Below 0.90 the result is INCONCLUSIVE |
| **OPP** (opportunity) | In HS FIFO runs, ≥ 30% of decisions have ≥ 2 heads |
| **G1** (preserve) | (a) HS pooled P95 A2FT CG/FIFO ≤ 0.90 and its conservative upper bound < 1.00; **and** (b) retention = log(CG/FIFO) ÷ log(CA/FIFO) ≥ 0.70. Part (b) applies only if CA/FIFO ≤ 0.95; otherwise it is not applicable and is reported |
| **G2** (low contention) | LS pooled P95 A2FT CG/FIFO ≤ 1.05, with conservative upper bound ≤ 1.10; **and** every LS and LN trace has CG/FIFO P95 ≤ 1.10 |
| **G3** (fairness) | In every HS, NZ and MN trace, CG max wait ≤ max(1.10 × FIFO max wait, W_MAX + 15 s). The geometric mean over HS of the worst-session mean A2FT, CG/FIFO, ≤ 1.10. Zero CG starvation events over all non-overloaded traces. Bypass bound and override invariants are never violated |
| **G4** (normal / near-saturation) | NZ and MN traces: CG/FIFO P95 A2FT ≤ 1.10 each |
| **G5** (gate validity) | Spearman ρ, across complete traces, between the CG gate share and the FIFO run's share of residency-loss events ≥ 0.60. Every high-contention trace (HS, HO) has a higher CG gate share than every low-contention trace (LS, LN). The gate predictor's precision on Yq in FIFO runs ≥ 0.85 |

**Reported, no gate:**
- A2C and mean/P50 ratios;
- RR;
- CA vs FIFO on every workload (including whether P4-C's low-contention regression reappears);
- HO stress results;
- first-after-idle effect;
- resources.

## 9. Decisions

**9.1 Contention prediction.** Frozen gate predictor `queue`, held-out FIFO runs, label Yq.

| Decision | Condition |
|---|---|
| INCONCLUSIVE | Fewer than 100 labelled decisions, or base rate outside [0.05, 0.95] |
| **GO** | Precision ≥ 0.85, recall ≥ 0.60, false-positive rate ≤ 0.10; decision agreement ≥ 0.90 with the budget scaled by 0.95 and by 1.05; E ≥ 0.95; and G5's ρ and separation hold |
| **CONDITIONAL GO** | Precision ≥ 0.70 and recall ≥ 0.40, with E ≥ 0.95 |
| **NO-GO** | Otherwise |

The comparators static and history, and label Y4, are reported without decisions.

**9.2 Contention-gated scheduling.**

| Decision | Condition |
|---|---|
| INCONCLUSIVE | V or OPP fails, or E < 0.90 |
| **GO** | G1–G5 all pass |
| **CONDITIONAL GO** | G1(a), G2 and G3 pass, and exactly one of {G1(b), G4, G5} fails |
| **NO-GO** | Otherwise |

**9.3 Device resource profiling** (§11).

| Decision | Condition |
|---|---|
| **GO** | Every metric in §11 classified with its source; profiler overhead ≤ 1% of one CPU core and ≤ 60 MB RSS at 1 Hz; ≥ 99% of scheduled samples delivered |
| **CONDITIONAL GO** | Classification complete, but an overhead bound fails, or KV residency/eviction is available only as an estimate |
| **NO-GO** | Classification incomplete |

**9.4 SSD offloading-cost validation** (§12).

| Decision | Condition |
|---|---|
| **GO** | All of: every cost measured with ≥ 5 repetitions per size; restored outputs identical in every repetition; cold reads verified, with no page of the file resident before the read (`mincore`) in ≥ 80% of cold repetitions; break-even computed from measured costs |
| **CONDITIONAL GO** | As GO, but cold reads only bounded, not verified |
| **NO-GO** | A restore is incorrect, or read plus restore ≥ recompute |
| **INCONCLUSIVE** | Measurement not possible |

**9.5 Readiness for device-adaptive KV tiering.**

| Decision | Condition |
|---|---|
| **GO** | 9.1 is GO; 9.2 and 9.4 are GO or CONDITIONAL GO; and a runtime path to control residency (pin, evict, size, or export/import of the engine's own store) exists without a runtime fork |
| **CONDITIONAL GO** | The same, but no such control path exists |
| **NO-GO** | 9.1 or 9.2 is NO-GO |
| **INCONCLUSIVE** | Otherwise |

## 10. Safety and limits

Unchanged from P4-B, P4-B-V and P4-C:
- AC power, lid open, `caffeinate -d -i -s`;
- one request in flight;
- the 10K dispatch cap (unchanged; the longest prompt is 8,192 tokens);
- guards before every request (SafetyGuard, thermal, swap growth ≤ 512 MB within a session, errors, failure rate, sleep detection; the dispatch memory guard);
- 45-minute session cap;
- cool start and cool baseline;
- runtime check at start and after every reset;
- end-of-block sentinel;
- per-run verification and checkpoint, with a stop on any log-match failure or unexpected runtime;
- no overwrite (an evaluation session directory is never rerun);
- 180 s between sessions;
- LM Studio restored to `qwen/qwen3-vl-8b`, 8192 context, parallel 4 after every session.

There are no model downloads. Disk writes during scheduling are bounded by the runtime's own 1.75 GiB store.

**Swap baseline.** Swap stood at 1.58 GB of 2 GB at audit time (pre-existing, not caused by this work). The guard is on growth within a session; the absolute level is recorded per session.

## 11. Device resource profiler (Phase E)

`experiments/p4c1/profiler.py`, a lightweight passive sampler. It never writes system settings and needs no root.

**Coverage.** For every metric, it records whether the value is directly measured, runtime-reported, estimated or unavailable, with its source:

| Category | Metrics |
|---|---|
| CPU | Utilisation, load, core counts |
| GPU | Device/renderer utilisation and in-use memory (IOKit performance statistics), and GPU-related inference latency (from request logs) |
| Memory | Physical memory, process memory (LM Studio engine processes), the available-memory estimate, memory pressure, swap use and growth |
| KV cache | Runtime-reported budget (engine log), estimated footprint (model B), actual cached tokens (server log), residency, eviction events (engine log if logged, else estimated) |
| SSD | Free capacity, read/write throughput and I/O latency (from §12), engine cache-file size (`lsof`, while models are loaded) |
| Thermal | OS thermal state, time under load, first-after-idle effect (from §8 data) |

**Overhead measurement:**
- CPU time and RSS of the profiler process, over a 10-minute 1 Hz idle run;
- the share of scheduled samples delivered;
- a noise characterisation of the available-memory estimate at idle (SD, range). It is not calibrated into a control signal here.

Unified memory: CPU and GPU share physical memory, so the GPU in-use and process figures are never summed.

## 12. KV-offloading cost validation (Phase F)

**Setup:**
- Isolated: LM Studio models unloaded, nothing else generating.
- Uses the installed engine's Python environment and the public `mlx_vlm` / `mlx` APIs, read-only. No runtime file is modified and there is no runtime fork.
- The P4-C proof of concept is extended (`experiments/p4c1/offload_cost.py`).

**Sizes and repetitions:** 2K, 4K and 8K prefixes, 5 repetitions each, after a discarded warm-up.

**Each repetition measures:**
- prefill (recompute) time;
- state export to host-side arrays (`mx.eval` of the cache state);
- serialisation plus write plus fsync (file size, write latency);
- memory reclaimed on drop;
- **warm read** (pages resident);
- **cold read:** the file is rewritten through an F_NOCACHE descriptor and fsynced, page residency is checked with `mincore` before the read, `msync(MS_INVALIDATE)` is tried if pages are resident, and residency is re-checked;
- deserialisation plus restore;
- suffix prefill and 16 greedy steps on the restored cache, against a cache recomputed from scratch: identical tokens, max |Δlogit|.

**Repeated-restore variability:** 5 restores of one file (CV reported).

**Limits:**
- No system-wide cache flush, no `purge`, no root.
- If cold reads cannot be verified, the report gives bounds: the measured read time is an upper bound on a warm read and a lower bound on a cold one, unless `mincore` shows no residency.
- SSD controller caches are outside the OS's view and are noted as a limitation.

**Break-even reuse probability:** offloading pays when p × (recompute − restore) > write cost. Every term is measured, and the assumptions are stated in the report (including that recompute is the LM Studio engine prefill time from §8 data, not the standalone prefill).

Prompt text, OS swap and the engine's own store are not counted as an offloading implementation of ours. The engine store's behaviour comes from source and server logs.

## 13. Smoke gates (development; all must pass before evaluation) and freeze record

**Development smoke** (`results/p4c1/smoke`; never pooled with evaluation data):
- HS dev seed 1, first 10 requests: CG, FIFO, CA, RR;
- LS dev seed 2, first 8 requests: FIFO, CG.

| Gate | Requirement |
|---|---|
| K1 | All requests aligned, and every run verified |
| K2 | Dispatch never precedes arrival |
| K3 | The decision log is complete, the CG gate is logged, and there are no invariant violations |
| K4 | All scored requests streamed, with a mean of more than 8 output tokens |
| K5 | Model B agreement ≥ 0.95 on streamed multi-token requests. **If K5 fails, stop and report.** Model B is not refitted, and multi-token outputs would invalidate the residency basis |
| K6 | The CG gate fires at least once in HS, and never in LS |
| K7 | Guards ran before every request, the sentinel closed every run, and LM Studio was restored |

The smoke also gives observed run durations. They may be used only to check session timing; workload parameters do not change after the smoke.

**Freeze record:** see the end of this file (appended at freeze, before evaluation).

## 14. Stop conditions

Stop and report if:
- a critical guard fails;
- the runtime cannot be restored;
- integrity is compromised;
- a change would invalidate this protocol;
- the results suggest a different phenomenon is being measured;
- work would need a backend fork.

A failed gate is reported. The threshold is not changed and no policy is tuned on evaluation traces. No further primary evaluation runs without a new frozen protocol.

The adaptive controller, RL and cross-device work are not started.

---

## Freeze record (2026-12-22, 21:10, before any evaluation request)

**Code and smoke:**
- **Code hash:** `design.code_hash()` = `a9db04320227414b`.
- **Freeze commit:** the commit that adds this file (P4-C1 pre-evaluation).
- **Development smoke** (`results/p4c1/smoke`, 20:41–21:05): **K1–K7 all PASS.**
  - 74 of 74 requests aligned, and all 6 runs verified.
  - Model B agreement 1.00 on 56 streamed multi-token requests (mean 49–58 output tokens).
  - The CG gate was on in 40% of HS decisions and never in LS.
  - No invariant violation, swap growth 0 MB, pressure 1, thermal state 0.

**Smoke-run timing:**

| Smoke run | Observed makespan / simulated makespan |
|---|---|
| HS runs | 1.02 |
| LS runs | 0.85 |

The evaluation plan above is unchanged. The largest session estimate, about 41 min including the cool start, stays under the 44 min trace-skip rule.

**Disclosed smoke deviations** (they don't affect any evaluation run):
1. The smoke process loaded `design.py` before the arrival-order fix (§6). Its HS trace is byte-identical to the fixed generator's. Its LS trace differs only in request numbering: the same arrivals and sessions, with ids in generation order. No smoke gate depends on numbering.
2. The smoke chain ran before the passive `engine_cache_files.txt` snapshot was added to `run_chain.sh`. The evaluation sessions record it.
