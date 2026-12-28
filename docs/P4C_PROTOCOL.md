# P4-C protocol: contention-aware scheduling and KV-offloading feasibility

**Status:** frozen 2026-12-22, before any P4-C evaluation data exists.
- **Code:** `experiments/p4c/design.py` (policies, traces, frozen evaluation plan), `experiments/p4c/run.py` (live runner), `experiments/p4c/analyze.py` (metrics and gates).
- **Hash:** `design.code_hash()` covers the estimator, the policy and the trace generator. It is recorded in every session's RUN phase.
- **Changes:** after the first evaluation request, nothing in this document or in those files changes. Any later deviation is reported as a deviation.

**Context:**
- P4-B-V (D12) validated capacity model B: a record-LRU with a 1,792 MiB budget, 643/643 fresh revisits.
- P4-C registers **model B as its single fixed capacity model**. It is never refitted on P4-C data.
- Model A appears nowhere in a P4-C decision.

## 1. Questions and hypotheses

| | Question | Hypothesis / registered criterion |
|---|---|---|
| **Q1 (primary)** | Does cache-aware scheduling reduce user-facing tail latency under contention? | **H1:** on the designated high-contention workload HC8C, CA's pooled P95 arrival-to-first-token latency (A2FT) is ≤ 0.90 × FIFO's, and the upper bound of the paired cluster-bootstrap 95% CI for the ratio is < 1.00 |
| Q2 | Does the gain survive fairness and waiting-time constraints? | **F1** (no starvation) and **F2** (no session made materially worse) hold on HC8C (§6) |
| Q3 | Does the improvement conceal regressions elsewhere? | **G-overall:** the workload-weighted P95 ratio is reported. **NR** (non-regression): no workload has a geometric-mean P95 ratio CA/FIFO > 1.10 |
| Q4 | Does the capacity model generalize to scheduler-generated orders? | **E:** one-step-ahead predicted cached tokens (model B, at decision time) equal the server-reported cached tokens, floored to 256-token chunks, for ≥ 95% of scored requests |
| Q5 | Is real KV offloading supported, and is restore cheaper than recompute? | Capability audit (§10) and, if supported, an isolated proof of concept (§11). The break-even is reported; no gate |

RR is a fairness baseline. It enters no gate except as a reported comparison.

## 2. Policies

All three policies see only the past: arrivals up to now, their own dispatch history, and model B's predicted store state, updated after each of their own dispatches. Requests of one session are always served in arrival order, so a policy chooses among the head-of-line requests of the sessions that have queued work.

| Policy | Rule |
|---|---|
| **FIFO** | Earliest arrival |
| **RR** | Next session in cyclic session order after the last one served |
| **CA** | Fewest predicted uncached tokens: rendered prompt tokens minus model B's predicted restore. Ties go to the earliest arrival |

**Waiting-time override (RR and CA):** if any head-of-line request has waited at least **W_MAX = 20 s**, the oldest such request is served. Every override is logged.

**Development choices,** fixed here, made with a queue simulator on dev seeds 1–20 only:
- W_MAX (10–30 s examined);
- arrival rates;
- trace length;
- the CA scoring rule. A two-class "predicted hits first, then FIFO" variant behaved identically.

**Known risk, registered:** in the dev simulation CA lengthened the P95 of the low-contention workload LC4, because it defers compulsory first visits. NR may therefore fail. No CA variant is tuned to avoid this.

## 3. Workloads and traces

| Workload | Sessions × prefix | Session popularity | Arrivals | Mean gap | Role |
|---|---|---|---|---|---|
| **HC8C** | 6 × 8K | cyclic (round-robin-like) | bursty | 3.5 s | **Primary:** high contention, past the 8K cliff (4→5) |
| LC4 | 4 × 4K | uniform random | Poisson | 2.0 s | Low contention: everything fits |
| NC8Z | 5 × 8K | Zipf (1/rank) | bursty | 3.5 s | Near capacity, skewed |
| MIXC | 3 × 8K + 4 × 4K | cyclic | bursty | 3.0 s | Mixed lengths; about 2,140 MiB > 1,792 MiB |

**Bursty arrivals:** burst sizes are geometric with mean 4, and requests within a burst are 0.3 s apart. Burst starts form a Poisson process.

**Trace and request content:**
- 24 requests per trace.
- Each prompt is the session prefix (L − 128 tokens) plus a unique 128-token turn tail.
- Every prompt is derived only from (workload, seed, session, request id). All policies therefore receive byte-identical prompts at identical arrival offsets.
- Arrivals are logical offsets from the run's t0 and never depend on execution speed.

**Evaluation seeds** were never used in development:

| Workload | Seeds |
|---|---|
| HC8C | 9001–9006 |
| LC4 | 9101–9102 |
| NC8Z | 9201–9202 |
| MIXC | 9301–9302 |

Only their run durations were simulated, to plan the sessions. No policy outcome was computed on them.

**Execution:**

| Session | Traces in order (policy order) |
|---|---|
| 1 | HC8C-9001 (FRC), LC4-9101 (FRC), HC8C-9002 (FCR) |
| 2 | MIXC-9301 (RFC), HC8C-9003 (RFC), LC4-9102 (CRF) |
| 3 | HC8C-9004 (RCF), NC8Z-9201 (FCR), HC8C-9005 (CFR) |
| 4 | NC8Z-9202 (RCF), HC8C-9006 (CRF), MIXC-9302 (CFR) |

- **Counterbalancing:** the six HC8C traces use all six policy orders. Each secondary workload's two traces use mirrored orders.
- **Each policy run:**
  1. cache reset by reloading the model;
  2. 60 s idle;
  3. warm-up request (first after idle; never scored);
  4. the trace;
  5. end-of-block sentinel;
  6. server-log verification.

  A run is one continuous load block of about 1–3 minutes. Over a session the duty cycle is about 60%.
- **Skipping:** a trace is skipped whole if `elapsed + 1.15 × estimate > 44 min`. Traces are never split, never rerun, and skips are recorded.

## 4. Measures

**Latency** (all from client wall clocks; queue waiting is always included in the user-facing measures):
- **queue wait** = dispatch wall time − arrival wall time;
- **dispatch TTFT** = non-streamed `max_tokens = 1` response time;
- **A2FT** (arrival to first token) = wait + dispatch TTFT;
- **arrival-to-completion** = response end − arrival.

With one output token, completion ≈ first token. Decode cost is outside this study.

**Other measures:**
- **Measured cache residency:** server-reported cached tokens per request, from the aligned log. Hit means at least one chunk restored; for revisits, a full hit means all expected reusable chunks were restored.
- **Estimated state:** model B's predicted cached tokens and predicted store MiB, before and after each dispatch. These are labelled as estimates.
- **Throughput:** requests per minute over the run makespan.
- **Goodput:** requests with A2FT ≤ 10 s per minute (SLO fixed here).
- **Cliff-affected requests:** revisits with server-reported cached tokens below the expected reusable prefix.
- **Decision opportunities:** the share of dispatches with ≥ 2 head-of-line sessions, and the share where CA's choice differs from what FIFO would choose.
- **Resources:** swap growth, memory pressure, OS thermal state, sentinel ratio, GPU in-use memory, from the P4-A sampler.
- **First after idle:** dispatches preceded by ≥ 2 s with an empty queue are flagged for descriptive analysis.

## 5. Statistics

- **Primary ratio:**
  1. Pool the scored requests of the six HC8C traces per policy.
  2. Compute pooled P95(A2FT) for CA and for FIFO.
  3. Ratio = CA / FIFO.
  4. CI from a paired cluster bootstrap over traces: 5,000 resamples, seed 1, percentile 95%. Each resampled trace contributes its CA and FIFO requests together.
- **Per-workload ratios:** for each workload, the geometric mean over its traces of P95(CA)/P95(FIFO). The same is reported for mean A2FT and for RR/FIFO.
- **G-overall:** the equal-weight geometric mean of the four per-workload P95 ratios (and of the mean-A2FT ratios).

## 6. Gates (frozen)

| Gate | Rule |
|---|---|
| **V** (validity) | All four sessions pass integrity: ≥ 99% of requests aligned, every completed policy run verified, every reset left the expected runtime, no guard stop. ≥ 5 of 6 HC8C traces complete with all three policies |
| **OPP** (decision opportunities) | In HC8C FIFO runs, ≥ 30% of dispatches have ≥ 2 head-of-line sessions. Otherwise the scheduling result is "lacks decision opportunities" |
| **H1** (primary) | As in §1: pooled ratio ≤ 0.90 and CI upper < 1.00 |
| **F1** (no starvation) | In every HC8C trace, CA's maximum queue wait ≤ max(1.10 × FIFO's maximum queue wait, W_MAX + 15 s) |
| **F2** (fairness) | The geometric mean over HC8C traces of (CA's worst-session mean A2FT ÷ FIFO's worst-session mean A2FT) ≤ 1.10 |
| **NR** (non-regression) | No workload's geometric-mean P95 ratio CA/FIFO > 1.10 |
| **E** (estimator) | Agreement ≥ 0.95 over all scored requests of all policies |

**Decision:**

| Decision | Conditions |
|---|---|
| **GO** (scheduling) | V, OPP, H1, F1, F2, NR and E all pass |
| **CONDITIONAL GO** | V, OPP, H1, F1 and F2 pass, but NR fails or E is in [0.90, 0.95). The gain is real under contention but needs contention gating, or the model needs work |
| **NO-GO** | V and OPP pass, but H1 fails, or F1 or F2 fails, or E < 0.90 (the capacity model does not generalize to scheduler-generated orders) |
| **INCONCLUSIVE** | V or OPP fails |

If the result is NO-GO or INCONCLUSIVE, the report diagnoses the cause:
- insufficient queue flexibility;
- few decision opportunities;
- fairness overrides dominating;
- residency that scheduling cannot change.

## 7. Safety and limits

Unchanged from P4-B and P4-B-V:
- AC power, lid open, `caffeinate -d -i -s`;
- one request in flight;
- 10K dispatch cap;
- guards before every request (SafetyGuard, thermal, swap growth ≤ 512 MB, errors, failure rate, sleep detection);
- 45-minute session cap;
- cool start and cool baseline;
- runtime check at start and after every reset;
- end-of-block sentinel;
- per-run verification and checkpoint, with a stop on any log-match failure or unexpected runtime;
- no overwrite;
- 120 s between sessions;
- LM Studio restored to `qwen/qwen3-vl-8b`, 8192 context, parallel 4 after every session.

There are no model downloads. Disk writes are bounded by the runtime's own 1.75 GiB store.

## 8. Provenance

Every session directory holds:
- the RUN phase (plan, code hash, runtime);
- the trace JSON (arrivals, sessions, W_MAX, workload spec);
- raw and annotated request rows, carrying every decision-log field;
- the `DISPATCH` phase marks (estimated store after each dispatch);
- `checkpoint.json`;
- the sampler file (gzipped for commit);
- `restore_check.json`.

The development smoke goes to `results/p4c/smoke` and is never pooled with evaluation data.

## 9. Smoke gates (development; must all pass before evaluation)

| Gate | Requirement |
|---|---|
| C1 | All requests aligned, and every policy run verified |
| C2 | Arrival offsets in the logs match the trace (dispatch never precedes arrival) |
| C3 | The decision log is complete (every field in §4 present) |
| C4 | Each policy dispatched at least one request with ≥ 2 heads, and CA's choice differed from FIFO's at least once |
| C5 | Estimator agreement is computed, and resets show the expected runtime |
| C6 | Guards ran before every request; the sentinel closed every run; LM Studio was restored |

## 10. Offloading capability audit (after scheduling)

**What counts.** Only serialized KV tensors or cache state written to a slower tier and restored without recomputation count as KV offloading. Prompt text, conversation history, prompt-cache metadata and OS swap do not.

**Questions.** Using the installed engine source and versions:
- can KV blocks be exported;
- can they be serialized;
- can they be restored into a compatible context;
- is the restored state used without recomputing the prefix;
- is there a supported API;
- would another backend be needed?

**Report:** `reports/P4C_offloading_capability_audit.md`.

## 11. Offloading proof of concept (only if supported without backend modification)

**Setup:**
- Isolated: LM Studio models unloaded, nothing else generating.
- Uses the installed engine's own Python environment and its public `mlx_vlm` / `mlx` APIs, read-only. No runtime file is modified.

**Procedure:** Gemma at 4K and 8K prefixes, 3 repetitions each.
1. Prefill the prefix (recompute time).
2. Export the KV cache state.
3. Serialize it to SSD as safetensors, with fsync (write time, size).
4. Drop it and read it back (read time; the page cache is noted).
5. Restore it into a fresh cache object.
6. Decode the same next tokens from the restored and the recomputed cache.

**Correctness:**
- greedy next tokens identical over 16 decode steps;
- max |Δlogit| at the first step reported;
- the restored path must process only the suffix tokens. This is checked by token counts and time.

**Break-even:** report `export + write + read + restore` versus `recompute`.

No GO is attached. The result informs the device-adaptive KV-tiering design (`docs/DEVICE_ADAPTIVE_KV_TIERING.md`).

## 12. Stop conditions

Stop and report if:
- a critical guard fails;
- the runtime cannot be restored;
- integrity is compromised;
- a change would invalidate this protocol;
- the results suggest a different phenomenon is being measured;
- offloading would need major backend modification.

The adaptive controller, RL and cross-device work are not started.
