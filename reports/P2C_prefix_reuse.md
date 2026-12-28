# P2-C: Prefix reuse on LM Studio / MLX (Gemma 4 E4B, MacBook Air M5)

**Status:** complete. All phases exited 0, with no safety aborts during measurement.
**Scope:** one device, one runtime, one model. These numbers do not transfer to other hardware (see P2-F).

## Claim discipline

- **Prefix reuse is inferred from TTFT.** LM Studio exposes no cache-hit counter, so no cache-hit rate is claimed.
- **Common-prefix length is measured, not assumed.** It is the token-level longest common prefix (LCP) of the locally rendered Gemma chat template between consecutive requests. The local token count matched the server's `prompt_tokens` on 100% of requests (`prompt_token_match_rate` = 1.0 everywhere).
- **Streamed TTFT has an output-dependent server holdback** (§5). It inflates absolute TTFT for some outputs by about 0.4–0.5 s. Differences between conditions with the same output type are unaffected.
- **No thermal-throttling claim.** `pmset -g therm` recorded no thermal or performance warning at any point. The drift in §4 is observational.

## Setup

| Item | Value |
|---|---|
| Model | google/gemma-4-e4b (MLX 4-bit), loaded `-c 32768 --parallel 1`; Nomic embedder also loaded; no other LLM |
| Runtime | LM Studio, MLX engine 1.16.0, OpenAI-compatible endpoint on localhost |
| Decoding | temperature 0, top_p 1, seed 1234, `reasoning_effort: none`, 32 output tokens (measure), 1 token (prime) |
| Power | AC, 100 W USB-C adapter. Battery 12–19% at start, charging; user override of the 30% start rule (see Safety) |
| Memory | Pressure level 1 (normal) throughout; available memory ≥ 4.1 GB; swap ≤ 1.29 GB (unchanged) |
| Runs | 11:54–13:34 local time on 2026-12-16; smoke `raw_sweep_smoke.jsonl` (24 rows) before the full sweep |

Each measurement is a pair: a prime request (`max_tokens=1`) followed by a measure request. The two share an exactly controlled token prefix of a 16,384-token prompt. Filler is deterministic synthetic text; seeds are `10000 + ratio*100*100 + rep` (Python `hash()` was removed because it is salted per process).

## 1. TTFT vs shared-prefix ratio (n = 20 pairs per ratio, 16,384-token prompts)

| Shared prefix | Measured LCP (tokens) | Median TTFT (s) | p10–p90 (s) | Measure/prime ratio, time-matched (median) |
|---|---|---|---|---|
| 0% | 6 | 12.78 | 10.63–14.38 | 1.04 |
| 25% | 4,096 | 10.61 | 10.35–11.52 | 0.79 |
| 50% | 8,192 | 7.65 | 7.53–7.82 | 0.55 |
| 75% | 12,288 | 4.52 | 4.46–4.60 | 0.30 |
| 90% | 14,746 | 2.12 | 2.09–2.15 | 0.14 |
| 100% | 16,384 | 0.78 | 0.78–0.79 | 0.053 |

- **Linear fit over all pairs:** TTFT = 1.20 s + 0.728 ms × uncached tokens (R² = 0.968). TTFT falls roughly in proportion to the shared prefix, which is what reuse of the KV cache for the shared prefix predicts. The 1.20 s intercept includes about 0.4 s of stream holdback (§5).
- **Time-matched ratio.** Cold prefill speed drifted during the session (§4). Each measure request is therefore divided by its own immediately preceding prime, which removes the drift. The ratio tracks the uncached fraction closely: 0.79 / 0.55 / 0.30 / 0.14 for 75 / 50 / 25 / 10% uncached.
- **Fit on time-matched values.** Fitting TTFT_measure = a + (TTFT_prime / 16384) × uncached gives a median a = 0.67 s (p10–p90 0.41–0.79). Most of that is the holdback (§5).
- **Fully cached 16K latency.** The streamed figure is 0.77 s. The latency without holdback is **0.365 s**, measured as non-streamed `max_tokens=1` E2E, n = 5 (`raw_cached_ttft_check.jsonl`). Against the prime TTFT of 8.8–9.3 s at the same time, that is about a 25× reduction.

Figure: `results/p2c/ttft_vs_shared_prefix.png`.

## 2. Prompt-layout scenarios (n = 20, 16K)

| Scenario | What changes between requests | Median LCP | Median TTFT (s) |
|---|---|---|---|
| identical | nothing | 16,384 | 0.78 |
| competing_embed | embedding requests between prime and measure | 16,384 | 0.76 |
| competing_chat | an unrelated short chat between prime and measure | 16,384 | 0.81 |
| append_only | new turn appended at the end | 15,844 | 1.10 |
| interleaved | two contexts alternate (A, B, A′) | 15,844 | 1.10 |
| late_mod | one memory item near the end edited | 14,705 | 2.01 |
| early_mod | one memory item near the start edited | 841 | 13.97 |
| reorder | memory items reordered | 26 | 14.58 |

- **A single edit near the start removes almost all benefit.** early_mod and reorder are as slow as a cold prompt. Reuse is strictly prefix-based; content shared out of order gives no benefit.
- **Interleaving and competing requests did not evict the cached prefix,** with parallel = 1 and one extra context. A short competing chat added about 0.03 s. This was tested only for one interleaved context; eviction under many contexts was not tested.

Figure: `results/p2c/ttft_scenarios.png`.

## 3. Multi-turn memory workload (8 turns, about 4–6K tokens, n = 10 sessions per layout)

| Layout | Shared prefix, turns 1–7 | Mean TTFT, turns 1–7 (s) | Session E2E (s) |
|---|---|---|---|
| stable (memory block fixed, new turns appended) | 0.76–0.97 | 0.82 | 15.9 |
| relevance-ordered (memory re-ranked each turn) | ≈ 0.005 | 4.15 | 39.1 |
| tail (memory placed after the conversation) | 0.005–0.20 | 3.80 | 36.9 |

On this runtime, keeping the memory block stable at the front of the prompt cut session latency 2.5×. That gives a layout constraint for P3: retrieval that re-ranks the memory block every turn pays the full prefill each time.

Figure: `results/p2c/ttft_workload.png`.

## 4. Drift in cold prefill (observational)

- **Rise during the sweep.** Cold 16K prime TTFT rose from 9.2 s to about 15 s over the first 30 minutes of sweeping, then held around 14.5–15 s (`results/p2c/drift_cold_prefill.png`).
- **Recovery probe** (`raw_recovery.jsonl`, battery 100%, adapter connected, not charging): after 600 s idle, cold 16K was 9.2–9.3 s again. Under continuous cold 16K load it rose to 12.4–12.5 s within about 8 minutes (47 requests).
- **No OS warning.** No thermal or performance warning was recorded. Plausible contributors are SoC heat in a fanless chassis and charging heat; the first sweep ran while charging from 19%. Neither is measured. **No cause is claimed.**
- **Consequence.** Absolute cold TTFT depends on recent load history. Sweep conclusions use paired, time-matched ratios. P0's 14.0 s cold 16K TTFT matches this sustained state, not a fresh device.

## 5. P0 TPOT discrepancy: resolved as a measurement artifact

P0 reported a 16 ms TPOT for its streaming verification ("Count from 1 to 10."), but every benchmark run showed 32–47 ms. Controlled checks:

| Check | Result | File |
|---|---|---|
| Loaded context 4,096 vs 32,768 (fresh load, exact P0 prompt) | 15.8 vs 15.9 ms: loaded context has no effect | `raw_tpot_loadctx.jsonl` |
| After one 16K or 2K prompt | 15.7 ms, unchanged: no state effect | `raw_tpot_loadctx.jsonl` |
| Plain vs nonce-prefixed prompt, alternating (n = 10 each) | 15.7 vs 31.9 ms: depends on the prompt and output | `raw_tpot_loadctx.jsonl` |
| Raw SSE chunk arrival times (n = 5 per prompt) | see below | `raw_stream_gaps.jsonl` |

**Raw-stream finding.** For every prompt tested, the real interval between chunks is **36.6–36.8 ms** (median of non-zero gaps). The **last 16 tokens arrive in one burst** (zero gaps); for the city list it was about 41. For outputs that start with a number list (the "1, 2, …" output, "1. Aethelburg …"), the **first chunk is also held** until about 11–16 tokens have been generated:

| Prompt | Completion tokens | Streamed first chunk (s) | Client TPOT (ms) | Real inter-chunk gap (ms) |
|---|---|---|---|---|
| "Count from 1 to 10." (P0 prompt) | 31 | 0.78 | 15.7 | 36.6 |
| "[nonce] Count from 1 to 10." | 34–48 | 0.32 | 33.2 | 36.8 |
| numbers 1–60 | 230 | 0.79 | 33.8 | 36.7 |
| 60 invented city names | 128 | 0.39 | 34.8 | 36.8 |

- **Why P0 reported 16 ms.** Client TPOT is (last chunk − first chunk) / (tokens − 1). With 31 tokens, about 16 of them arriving at once at the end, and a late first chunk, it comes out at half the real rate. The non-streamed E2E for the same prompt (1.26 s for 31 tokens) agrees with about 36 ms/token.
- **Real decode rate.** On this device Gemma 4 E4B decodes at about **36–37 ms/token at short context** (≈27 tok/s). P0's 16K decode figures (42–47 ms) are client-side TPOTs over 128 tokens. They are biased low by at most about 16/127.
- **TTFT inflation from the same holdback.** The sweep and scenario measure outputs (n = 5 checked) start with "1. …", so their streamed TTFT carries about 0.4 s of holdback. P0's warm-prefix 16K TTFT (0.785 s) almost certainly includes it too. The true cached latency is about 0.37 s.
- **Scope.** This is server or engine behaviour that the API does not document. The 16-token tail suggests a look-ahead buffer (for example for stop strings), but that is a hypothesis.

**P0 artifacts are unchanged.** This report corrects their interpretation only.

**For P2-F and later work, measure:**
- TTFT as non-streamed `max_tokens=1` latency, or the prime request;
- decode rate as the median non-zero inter-chunk gap (or the E2E regression);
- and record the output text.

## Safety and deviations

- **Pre-run safety events:** `results/p2/safety_events.jsonl`. A preflight blocked on an 8 W adapter and a 13% battery; idle memory-pressure WARN with Gemma loaded; one power disconnection, after which Gemma was unloaded. All preflight files are kept: `results/p2c/preflight_*.json`.
- **User override (11:55).** The user instructed "no need to wait 30 % and do it now". With an adapter ≥ 30 W, the battery floor became 5% and any adapter disconnect aborts the run. The memory-pressure and swap guards were not changed.
- **No aborted runs** during P2-C measurement.
- **Deviation.** `scripts/p2c_tpot_loadctx.py`, `scripts/p2c_stream_gaps.py` and `scripts/p2c_cached_ttft_check.py` were added after the main chain to investigate TPOT. They are diagnostic, not part of the preregistered sweep.

## Limitations

- One device, one model, one runtime version, parallel = 1, single user. Results are not tested for other configurations.
- Eviction behaviour was not tested beyond one interleaved context, and neither were cache limits for many sessions.
- Drift makes absolute numbers depend on load history.
- The holdback magnitude depends on the output, so absolute streamed TTFTs across different output types are not comparable.

## Files

- Raw: `results/p2c/raw_{sweep,sweep_smoke,scenarios,workload,tpot,recovery,tpot_loadctx,tpot_after_long,stream_gaps,cached_ttft_check}.jsonl`
- Summaries: `summary.json`, `summary_{sweep,scenarios,tpot}.csv`
- Figures: `ttft_vs_shared_prefix.png`, `ttft_scenarios.png`, `ttft_workload.png`, `drift_cold_prefill.png`
- Code: `scripts/p2c_prefix.py`, `scripts/p2c_analyze.py`, plus the three diagnostic scripts above
