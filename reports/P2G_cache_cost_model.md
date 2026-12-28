# P2-G: Multi-prefix cache characterization and cost-model improvement

| | |
|---|---|
| Device | MacBook Air M5, 24 GB |
| Runtime | LM Studio 0.4.31, MLX engine 1.16.0 |
| Model | google/gemma-4-e4b, context 32,768, parallel 1, the only model loaded |
| Date | 2026-12-17 |
| Plan | `docs/P2G_PLAN.md`, committed together with the frozen model in `155f269` before the held-out run |

## Summary

- **The server exposes real cache hits.** The LM Studio server log reports, for every request, how many prompt
  tokens were restored from its prompt cache. P2-G aligns these lines with client requests: 722/722 development
  rows, 215/215 held-out rows, and retrospectively all 861 P2-F rows. Cache-hit figures in this report are
  therefore **runtime-reported**, not inferred from timing. Earlier timing-based claims (P2-C, P2-F) were checked
  against them and hold.
- **The cache is multi-prefix, chunked and record-level.** The engine source and the measurements agree. The cache
  keeps 256-token chunk records under one LRU byte budget, and a restore needs both KV records and sliding-window
  records. Reuse is all-or-nothing per context as the cache fills. Refreshing a prefix protects only that prefix.
  Restores of long shared prefixes can fall short of the shared length, because the sliding-window records in the
  middle of a prompt age out.
- **The new estimator replaces the previous-request assumption.** It reproduces the cache state from the client's
  own request history. On the 4 held-out multi-session traces (205 scored requests, run once) it predicted the
  runtime-reported cached tokens exactly for **98.0%** of requests. The previous-request assumption managed 0.5%.
- **Prediction error falls about 5×.** TTFT MAE dropped from 1.69 s with the original P2-F model to **0.31 s**
  (paired difference −1.38 s, 95% CI [−1.69, −1.08]). Median APE dropped from 30% to 7.3%. Per-trace session
  latency error dropped from 26–195% to 2–9%.
- **What remains is cost drift, not cache state.** With the true (runtime-reported) cache state, MAE is 0.24 s; the
  estimator adds only 0.07 s. The rest comes from prefill getting slower over a sustained run, the effect seen in
  P2-F.
- **All three pre-stated success criteria were met** (§6). One parameter, the effective cache budget, was revised
  on development data before the held-out run. This is reported as a revision, not hidden (§3.3).

## 1. Ground truth from the runtime

Every request produces one log line:
`[log time][DEBUG][coordinator][INFO]: Prompt cache restore: cached_tokens=C uncached_tokens=U`.

**How log lines are matched to requests** (`src/adaptive_memory/runtime/lms_cache_log.py`):
- The log's clock runs 2 h ahead of the client's; the offset is estimated from the data.
- Requests run one at a time, so each one is matched to the first unused log line that falls inside its time window
  and whose C + U equals the request's prompt length (or one less).
- A request with no match is left unlabeled, never guessed. Every request in every run here had a match.

**Exclusions.** 19 development rows and 10 held-out rows were excluded from scoring because the local tokenizer
counted one token more than the server. The estimators still replay them as part of the history.

**The log also records the cache budget.** It reports "VLM prompt cache disk budget: stage=final
target_tokens=32,768 desired_gib=1.75". The cache is a temporary disk file in /tmp that lives as long as the model
is loaded.

**Earlier claims checked against the log:**

| Claim | Source | Runtime log |
|---|---|---|
| A fully repeated 16K prompt restores almost everything | P2-C / E-F1 | 16,128 tokens restored, 255 recomputed. The engine always recomputes the final partial chunk, which explains the 0.36 s "fully cached" floor. |
| An 8K context survives 2 other 8K contexts but not 4 | P2-F eviction | Confirmed. |
| The interleaved prime that broke the P2-F cost model was a cache hit on an *earlier* request | P2-F | Confirmed: 14,592 tokens restored. |

## 2. Mechanism (engine source; specific to this version)

Source: the `mlx_engine` modules `prompt_cache/cache_store.py`, `restore_planner.py`, `disk_budget.py` and
`batched_vision/batch_generator.py`, vendored with backend mlx-llm 1.16.0. They were read, not modified.

**Records.** Each 256-token chunk of the rendered prompt has two records, keyed by its whole prefix:
- a **KV** record for the global-attention layers;
- a **rotating** record for the sliding-window layers (window 512).

For this model, 18 of the 42 layers share KV, leaving 24 cache-owning layers: 4 global and 20 sliding. The records
are 4 MiB (KV) and 10 MiB (rotating) per chunk.

**Restore rule.** A restore ending after chunk j needs:
- the KV records of chunks 0 … j−1;
- the rotating records of the 2 chunks inside the window before the boundary.

The boundary can be at most prompt − 1 tokens. The planner scans downward to the longest boundary it can restore.

**LRU behaviour:**
- A restore touches only the records it used, suffix first, so prefix records stay the newest.
- Prefill saves new chunks one at a time. After each save it touches the restore chain and evicts the
  least-recently-used records until the budget holds.
- Rotating records in the middle of a prompt are not on the restore chain, so they age first.

## 3. Development characterization (dev data, not independent evidence)

### 3.1 Chunk granularity (`chunk`, 2 reps)

| Shared tokens (rendered) | 1004–1024 | 1025–1280 | 1281–1536 | 4004 | 7904 |
|---|---|---|---|---|---|
| Restored tokens | 768–1024 | 1024 | 1280 | **1536** | **3840** |

- **Granularity.** Reuse comes in 256-token steps. Near a boundary, the observed values match the local LCP within
  one token: the local tokenizer and the server tokenize the decoded text slightly differently.
- **Long prefixes restore short.** The 4004 and 7904 rows restore far less than they share. The rotating records in
  the middle of the base prompt had been evicted, so the restore falls back to the latest boundary whose window
  records still exist, which an earlier variant had re-created. The record-level model predicts all 40 rows.

### 3.2 LRU, not FIFO (`lru`, 3 reps; A and 4 other contexts of 8K tokens each)

| Condition | Restored tokens of A | TTFT |
|---|---|---|
| No touch | 0 (3/3) | 4.6–5.8 s |
| A re-sent after the 2nd other context | 7,936 (3/3) | 0.30 s |
| Only A's first 4K re-sent | 3,840 (3/3) | 3.05 s |

Eviction is least-recently-used. Refreshing a shared prefix protects exactly that prefix. This bears directly on P3:
a stable memory/system prefix that every session touches stays resident, even when session tails are evicted.

### 3.3 Capacity (`capacity`, 2 reps, 4 size combinations, 350 requests)

| A | Others | Survives with k others | Lost with k others |
|---|---|---|---|
| 8K | 2K | ≤ 14 | ≥ 15 |
| 2K | 8K | ≤ 3 | ≥ 4 |
| 4K | 4K | ≤ 7 | ≥ 8 |
| 8K | 16K | 1 | 2 |

- **No partial survival.** Survival is all-or-nothing in every case. When A is the oldest context, its rotating
  records go first, and without them no boundary can be restored.
- **Revision:** the source-derived budget (1,792 MiB = 128 chunk-equivalents) over-predicted survival in 8 of these
  rows. All four boundaries are consistent with an effective budget of about 1,550–1,614 MiB. The likely cause is
  per-record serialization overhead, but this is **not verified**.
- **Refit.** The budget became the record model's single fitted parameter. On all development rows the exact-match
  rate peaks over 1,584–1,608 MiB; the median, 1,600 MiB, was frozen.
- **Effect of the refit.** With the source budget, exact-match on development data was 0.984; with the fitted
  budget, 0.993.
- **When it was made.** This revision was made before the held-out run and is recorded in `docs/P2G_PLAN.md`.

### 3.4 Cost of cached and uncached tokens (`grid`, 3 reps; median TTFT in seconds)

| Cached \ Uncached | 256 | 1,024 | 2,048 | 4,096 |
|---|---|---|---|---|
| 0 | 0.23 | 0.58 | 1.13 | 2.35 |
| 2,048 | 0.28 | 0.69 | 1.19 | 2.46 |
| 8,192 | 0.32 | 0.80 | 1.31 | 2.84 |
| 16,384 | 0.42 | 0.93 | 1.51 | 3.29 |

Cached tokens are not free:
- With few uncached tokens, each cached 1K tokens adds about 12 ms (restore and attention).
- New tokens get dearer as the context grows: 4K new tokens cost 2.35 s with nothing cached and 3.29 s on top of
  16K cached.

**Model selection.** Candidates were compared by leave-one-phase-out cross-validation on development data, fitted
on the runtime-reported cached tokens:

| Candidate | MAE (s) | Median APE |
|---|---|---|
| old (1, U, U²) | 0.258 | 14.6% |
| lin (1, U, C) | 0.207 | 6.8% |
| attn (1, U, C, U·P) | 0.209 | 9.1% |
| full (1, U, C, U·P, U²) | **0.206** | 8.5% |

`full` was selected by the pre-stated rule (lowest MAE). Its margin over `lin` is negligible.

Fitted on 683 development rows:

TTFT = −0.028 + 0.561·(U/1K) + 0.0186·(C/1K) + 0.0066·(U·P/1M) + 0.00035·(U²/1M) s

## 4. Held-out evaluation (run once, frozen choices)

**Traces.** 4 traces (sha256 `db8044ef…`) were generated before any P2-G run. They differ from the development
traces in seeds and in every generator parameter:

| Trace | Sessions | Shared system prompt | Context cap | Requests |
|---|---|---|---|---|
| h1 | 3 | 512 | 14K | 55 |
| h2 | 5 | 2K | 9K | 55 |
| h3 | 6 | 1.5K | 14K, heavy edits | 55 |
| h4 | 2 | none | 16K, many one-off 10K documents | 50 |

The run produced 215 requests: 205 scored and 10 excluded by the tokenizer rule. It took 9.9 minutes, with memory
pressure ≤ 1 and no errors.

### 4.1 Cache-state estimation (vs runtime-reported cached tokens)

| Estimator | Exact | Within 256 tokens | MAE (tokens) | Hit/miss accuracy |
|---|---|---|---|---|
| Previous request (P2-F assumption) | 0.005 | 0.585 | 2,075 | 0.629 |
| Chunk-level LRU (ablation; budget 124 chunks) | 0.927 | 0.927 | 271 | 0.966 |
| **Record-level LRU (proposed)** | **0.980** | **0.980** | **112** | **0.990** |

The record-level estimator missed 4 requests:

| Trace | Request | Predicted | Runtime | Direction |
|---|---|---|---|---|
| h3 | edit | 1,536 | 3,840 | under |
| h3 | append | 1,536 | 0 | over |
| h4 | append | 0 | 15,104 | under |
| h4 | append + truncation | 4,096 | 0 | over |

These misses suggest that the simulated record order or budget drifts slightly from the engine's in long
mixed traces. Over-predicting a hit is the costlier error: one such request took 12.0 s cold.

### 4.2 TTFT prediction

| Predictor | MAE (s) | Median APE | Mean APE | p90 APE |
|---|---|---|---|---|
| M0: P2-F model, previous-request U (original) | 1.689 | 29.9% | 279% | 961% |
| M1: P2-F form refit on P2-G dev, previous-request U | 1.399 | 36.8% | 176% | 565% |
| **M2: record estimator + cached/uncached model (proposed)** | **0.312** | **7.3%** | **15.8%** | **15.4%** |
| M2c: chunk estimator + same model (ablation) | 0.381 | 7.3% | 30.0% | 16.4% |
| M3: runtime-reported cache state + same model (ceiling) | 0.243 | 7.2% | 7.8% | 14.6% |

Paired bootstrap of absolute-error differences (5,000 resamples over requests):

| Comparison | Mean difference | 95% CI |
|---|---|---|
| M2 − M0 | −1.38 s | [−1.69, −1.08] |
| M2 − M1 | −1.09 s | [−1.28, −0.92] |
| M2 − M3 | +0.07 s | [+0.001, +0.18] |

**Refitting alone does not fix it.** M1 refits the old model's coefficients but keeps the previous-request
assumption, and it is still poor. The improvement comes from estimating the cache state.

### 4.3 Session latency (sum of TTFT per trace; relative error)

| Trace | Observed total | M0 | M1 | M2 | M3 |
|---|---|---|---|---|---|
| h1 | 80.4 s | +128% | +55% | +8.9% | +8.9% |
| h2 | 45.6 s | +195% | +93% | −2.3% | −2.3% |
| h3 | 118.9 s | +72% | +9.9% | −6.5% | −6.8% |
| h4 | 200.6 s | +26% | −7.3% | −8.8% | −12.4% |

### 4.4 Where the remaining error is (MAE in seconds, by event)

| Event | n | M0 | M2 | M3 |
|---|---|---|---|---|
| append | 134 | 2.22 | 0.18 | 0.10 |
| first visit | 16 | 0.49 | 0.11 | 0.11 |
| memory edit | 23 | 0.92 | 0.37 | 0.31 |
| one-off document | 22 | **0.52** | 0.66 | 0.66 |
| truncation | 10 | **0.87** | 1.52 | 1.25 |

**Negative finding: cold, long prefills.** On one-off documents and truncations, which are cold prefills of 5–16K
tokens, the new model does *worse* than M0. The cause is not the cache estimate: the oracle M3 does equally badly.

The cost of a cold prefill drifted during the held-out run:
- In trace h1, the model over-predicted cold prefills by 10–15%.
- By h4, about 8 minutes later, it under-predicted them by 15–18%.
- The residual slope for requests with ≥ 2,048 uncached tokens was −0.15 s per minute.

This is the sustained-load prefill slowdown already reported in P2-F E-F3 and P2-C. A static cost model cannot
represent it. M0's larger per-token prefill cost (fitted on P2-F 16K data) happens to suit these late, long cold requests; this is not evidence that M0 models them correctly.

This error source is unresolved. No thermal or clock data are available, so no cause is claimed.

## 5. Retrospective check on P2-F data (previously seen; not independent)

On the P2-F E-F1 eviction rows, the record-level model with its source-derived parameters matches 75/75
runtime-reported values. The chunk-level model at its nominal budget matches 72/75. The P2-F negative result
(§6 of that report) is explained: the scenarios that broke it were hits on earlier, non-previous requests, which
the runtime log confirms.

## 6. Pre-stated criteria (`docs/P2G_PLAN.md`)

| Criterion | Result | Met |
|---|---|---|
| (a) M2 MAE < M0 MAE, with the paired 95% CI below 0 | 0.312 vs 1.689 s; CI [−1.69, −1.08] | Yes |
| (b) Record estimator exact-match ≥ 0.9 on held-out | 0.980 | Yes |
| (c) M2 MAE within 0.1 s of the oracle M3 | +0.069 s (CI up to +0.18) | Yes on the point estimate; the CI does not exclude a larger gap |

## 7. Limitations

- **Version- and model-specific.** The mechanism and record sizes come from one engine version and one model.
  Another LM Studio or MLX engine version, another model or another context length can change every parameter.
- **One fitted value.** The effective budget (1,600 MiB) is fitted, and the gap from the source-derived 1,792 MiB is
  not explained.
- **max_tokens = 1 only.** Generated-token cache snapshots are not modelled; real sessions append model outputs.
- **Narrow conditions.** Parallel 1 and one device only. The Mac mini is deferred.
- **Synthetic content.** All text is synthetic filler; tokenization of natural text could change chunk boundaries
  slightly.
- **Drift.** Prefill-cost drift under sustained load is not modelled and dominates the remaining error for cold,
  long prompts.
- **Single held-out run.** The held-out set is 4 traces from one session of one day.
- **Log dependency.** The runtime log is DEBUG output and could change without notice. The estimator needs no log at
  prediction time; only evaluation does.

## 8. Implications for the P3 gate (cache-aware memory organization)

What P2-G establishes:
- The cache state is **predictable from the client's own history** (98% exact). A controller can therefore reason
  about which memory layout will hit the cache, without runtime instrumentation.
- Shared stable prefixes stay resident when every session touches them, and session tails are evicted first. This
  supports P3's B1/B3 layouts: a stable memory block placed first, with per-session content after it.
- The cache budget is about one full context (roughly 1.6 GB of records here). More than about four 8K sessions, or
  any 16K document, will evict others; a layout policy should account for this.

What is not established:
- Any accuracy effect of memory layout (unchanged from P2).
- Cold-prefill cost under drift, which needs online correction or a margin.

**Gate:** P2-G meets its pre-stated criteria. The cost/cache-state estimator is fit to serve as an input to the
fixed P3 baselines B0–B4. A learning controller and RL remain out of scope. **Stopped at the P3 experimental
gate.**

## 9. Artifacts

| Path | Contents |
|---|---|
| `results/p2g/<phase>/raw_*.jsonl` | Raw client logs |
| `results/p2g/<phase>/annotated_*.jsonl` | Rows plus runtime-reported cached and uncached tokens |
| `results/p2g/<phase>/alignment_*.json` | Alignment statistics and logged budget lines |
| `results/p2g/<phase>/preflight_*.json` | Preflight checks |
| `results/p2g/chain_dev.log`, `results/p2g/console_*.log` | Run logs |
| `results/p2g/dev_results.json` | Development selection and grids |
| `results/p2g/frozen_model.json` | Frozen choices, committed in `155f269` |
| `results/p2g/heldout_results.json` | Held-out evaluation |
| `datasets/p2g/{dev,heldout}_traces.json`, `*_MANIFEST.json` | Frozen traces |
| `src/adaptive_memory/runtime/{lms_cache_log,cache_state}.py`, `cost_model.py` (`CachedCostModel`) | Code |
| `tests/unit/test_cache_state.py` | Tests |
| `experiments/p2g_cache/{run,traces,analyze}.py`, `run_dev_chain.sh` | Experiment scripts |

All long runs ran under `caffeinate -i -s`, and the assertions were released afterwards. LM Studio was restored to
Qwen3-VL-8B at context 8192, parallel 4. No P0–P2F artifact was modified, except the P2-F status note marking the
cross-device part as deferred.
