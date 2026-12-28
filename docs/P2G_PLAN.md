# P2-G plan: Multi-prefix cache characterization and cost-model improvement

Written and committed **before** the held-out run. Changes after the held-out run are listed in the report as
post-hoc.

## Why

The P2-F E-F4 cost model assumed that only the previous request's prefix is cached, and it failed on interleaved
scenarios (negative result, `reports/P2F_cross_device.md` §6). P2-G replaces that assumption with an estimate of
the server's cache state built from the client's own request history. It also models the cost of cached and
uncached tokens separately.

## Ground truth

LM Studio's MLX VLM engine logs one line per request in the server log: `Prompt cache restore:
cached_tokens=C uncached_tokens=U`. P2-G aligns these lines with client requests. The alignment uses the
log/client clock offset, ordering and the token count, and covers 100% of the P2-F rows.

- **What this is.** These are **runtime-reported** cache hits, not timing inferences.
- **Use for scoring and fitting.** They are used to score the estimators, and to fit the cost model on development data only.
- **Use as an oracle.** They also give the oracle ceiling (M3), which could not be deployed.
- **Not available at prediction time.** Prediction uses only the client's request history.

## Mechanism (from engine source; version-specific)

Source: backend mlx-llm 1.16.0, vendored `mlx_engine` modules `prompt_cache/*` and `batch_generator.py`.

- **Records.** The cache stores records per 256-token chunk: a KV-delta record and a sliding-window
  (rotating) delta record.
- **Restore rule.** A restore needs the KV records of every chunk up to the boundary, plus the rotating records of
  the chunks inside the 512-token sliding window before the boundary. The boundary can be at most
  prompt_tokens − 1.
- **Touching.** A restore touches only the records it uses. Prefill saves the chunks after the restore point one at
  a time, touching the restore chain each time.
- **Eviction.** Eviction is LRU over records under a byte budget. For this model the budget is one 32,768-token
  context = 1,792 MiB.
- **Record sizes** (from the model config): KV record 4 MiB, rotating record 10 MiB per chunk.

**Development revision** (made before the held-out run; the held-out trace specs were already frozen): in the capacity phase, the source-derived budget
of 1,792 MiB over-predicted survival. A context survived 14 but not 15 intervening 2K contexts, and the 4K/4K
and 2K/8K boundaries agree, which puts the effective budget at about 1,550–1,614 MiB-equivalents. The budget is
therefore fitted on development data: the median of the set of values that maximize exact-match. The record sizes
and the window stay source-derived.

## Workloads

| Set | Phases | Use |
|---|---|---|
| Design input | `smoke` (20 requests) | Informed the record-level estimator. Not used for fitting. Not evidence. |
| Development | `chunk`, `capacity`, `lru`, `grid`, `traces_dev` (3 traces, 150 requests) | Characterization, chunk-LRU budget choice, cost-model feature selection and fit. |
| Held-out | `traces_heldout` (4 traces, 215 requests; sha256 `db8044ef…`) | Run **once**, after `results/p2g/frozen_model.json` is committed. The runner refuses otherwise. |

- **Held-out design.** The held-out traces differ from the development traces in seeds and in every generator parameter: session count (2–6), system-prompt length (0–2K), memory size, turn length, context cap (9K–16K), switching, edit and one-off rates.
- **Frozen evaluation sets not used.** The P2-B/E-F2/P2-E frozen test sets are not used.

## Predictors and selection rules (fixed now)

| Id | Cache-state estimate | Cost model |
|---|---|---|
| M0 | Previous-request LCP | P2-F E-F4 coefficients, frozen |
| M1 | Previous-request LCP | P2-F form a + bU + cU², refit on P2-G dev |
| **M2** (proposed) | Record-level LRU simulation; one fitted parameter, the effective budget (dev) | Selected cached/uncached model |
| M2c (ablation) | Chunk-level LRU; token budget = argmax dev exact-match | Same as M2 |
| M3 (ceiling) | Runtime-reported cached tokens | Same as M2 |

**Cost-model candidates** (C = cached tokens, U = uncached tokens, P = C + U):

| Name | Terms |
|---|---|
| `old` | 1, U, U² |
| `lin` | 1, U, C |
| `attn` | 1, U, C, U·P |
| `full` | 1, U, C, U·P, U² |

Coefficients are non-negative except the intercept. The model is selected by the lowest leave-one-phase-out MAE on development data, and fitted on development data with runtime-reported C.

## Metrics on held-out

- **Cache-state estimators:**
  - Exact-match rate against runtime-reported cached tokens.
  - Matches within 256 tokens.
  - MAE in tokens.
  - Hit/miss accuracy (cached ≥ 50% of the prompt).
- **TTFT** (max_tokens = 1):
  - MAE in seconds, and median and mean APE.
  - Paired bootstrap CI of the difference in absolute error: M2 − M0, M2 − M1, M2 − M3.
- **Session latency:** relative error of the summed TTFT per trace.
- **Breakdowns:** by event type (first visit, append, memory edit, truncation, one-off), and residual drift over time.

## Pre-stated success criteria

- **(a)** M2 has a lower MAE than M0, with the 95% CI of the paired difference below 0.
- **(b)** The record-level estimator's exact-match rate on held-out is at least 0.9.
- **(c)** M2's MAE is within 0.1 s of M3's, meaning estimator errors add little.

All three are reported whether or not they are met.

## Not in scope

- Reinforcement learning or any learning controller.
- Generated-token cache snapshots: all P2-G requests use max_tokens = 1, so this effect is not measured.
- Concurrency above parallel 1.
- Other runtimes or engine versions: the mechanism is version-specific.
- The Mac mini: deferred.
