# P2-F Cross-Device Evaluation: MacBook side (cross-device part deferred)

Status: **MacBook Air M5 complete. Cross-device evaluation DEFERRED (not completed).** No cross-device
conclusion can be drawn. Decision 2026-12-17: the Mac mini runs move to a later Cross-Device Generalization phase,
after the proposed controller is implemented; they do not block further MacBook research. The cost-model
negative result in §6 is followed up in `reports/P2G_cache_cost_model.md`.
Every number below is from one device, measured 2026-12-16 21:19 to 2026-12-17 00:36.

## 1. Setup

| Item | Value |
|---|---|
| Device | MacBook Air M5 (Mac17,3), 10 CPU cores (4S+6E), 10 GPU cores, 24 GB, fanless, macOS 26.7.3 |
| Runtime | LM Studio 0.4.31+1, MLX engine 1.16.0, API on 127.0.0.1 only |
| Model | google/gemma-4-e4b, ctx 32768, parallel 1, the only generation model loaded (Nomic embedding model also loaded) |
| Decoding | temperature 0, seed 1234, reasoning off |
| Power | AC on all runs: 100 W adapter, battery 100%. Guard: AC required, battery floor 5% |
| Profile | `results/p2f/macbook/device_profile.json`, model hashes in `model_hashes.json` (scanned: no serial, UUID, hostname or username) |

- **Run.** Steps ran sequentially through `run_device_chain.sh`: E-F0, then E-F1 smoke and full, E-F2 smoke and full, E-F3 smoke and full.
- **Sleep prevention.** The whole chain ran under `caffeinate -i -s`. The assertion was released when the chain ended.
- **Exit codes.** All 7 steps returned 0.
- **Safety.** There were no safety aborts (`ef0/events_full.json`: `aborted: false`; `ef3/status.json`: `aborted: null`).
- **Resources.** Memory pressure never exceeded level 1, swap stayed flat at 1.27–1.41 GB, and no request failed.

**TTFT measurement rule (from P2-C).** Unless a row says "streamed", TTFT means the latency of a `max_tokens=1` request. Streamed TTFT on this server includes an output holdback, so it is not used as TTFT.

Everything here is client-observed. Prefix reuse is **inferred from timing**: the runtime does not expose cache-hit counters. No GPU-utilization, temperature or power figures were available or are claimed.

## 2. E-F0: Calibration repeat of P0 (AC)

20 repetitions per cell; the probe is a separate `max_tokens=1` request before each measured request.

| Prompt tokens | Unique-prefix TTFT, probe (s) | Unique, streamed (s) | P0 streamed, battery (s) | Repeated prefix, probe (s) | Repeated, streamed (s) | Decode gap (ms) |
|---|---|---|---|---|---|---|
| 512 | 0.32 | 0.68 | 0.67 | 0.22 | 0.58 | 39.1 |
| 1024 | 0.59 | 0.93 | 0.95 | 0.23 | 0.61 | 39.2 |
| 2048 | 1.16 | 1.45 | 1.69 | 0.31 | 0.63 | 37.9 |
| 4096 | 2.81 | 3.07 | 3.37 | 0.25 | 0.64 | 43.8 |
| 8192 | 5.94 | 6.23 | 6.72 | 0.38 | 0.74 | 43.5 |
| 16384 | 12.70 | 13.00 | 13.99 | 0.45 | 0.81 | 46.1 |

- **Holdback.** Streamed TTFT exceeds probe TTFT by about 0.3–0.4 s at every length. That is the holdback found in P2-C, so P0's repeated-prefix TTFT of roughly 0.6 s overstated server first-token latency by about 2×.
- **Cached latency grows with length.** Fully cached TTFT still rises with prompt length, from 0.22 s at 512 tokens to 0.45 s at 16K.
- **Compared with P0.** Streamed unique-prefix TTFT is 7–14% lower than in P0 for prompts of 2K tokens or more. P0 ran on battery, at a different time, and without interleaved probe requests. The difference is reported but not attributed to power source or cooling.
- **Prefill and decode.** Prefill throughput is about 1.3–1.8K tokens/s and falls as prompts grow. The decode gap is about 38–46 ms per token and grows with context.

## 3. E-F1: Generalization of prefix reuse

**Sweep:** 16K-token prompts, 10 repetitions; the shared prefix is measured as the LCP with the previous request.

| Shared prefix | 0% | 25% | 50% | 75% | 90% | 100% |
|---|---|---|---|---|---|---|
| E-F1 TTFT median (s) | 12.92 | 9.87 | 6.67 | 3.44 | 1.47 | 0.37 |
| P2-C (streamed, 32-token output) | 12.78 | 10.61 | 7.65 | 4.52 | 2.12 | 0.78 |

- **Agreement with P2-C.** At 0% the two runs agree within 1%.
- **The gap above 0%.** At 25–90%, E-F1 is about 0.4–1.1 s lower than P2-C. The holdback alone (about 0.4 s) explains only part of that gap, and the rest is unexplained.
- **Shape.** TTFT is close to linear in uncached tokens. The fully cached floor of 0.37 s reproduces the P2-C non-streamed check (0.365 s).

**Held-out lengths** (5 reps): TTFT medians at 0% / 50% / 90% shared prefix.

| Prompt | 0% | 50% | 90% |
|---|---|---|---|
| 4K | 2.80 s | 1.38 s | 0.39 s |
| 8K | 6.05 s | 3.05 s | 0.73 s |

**Scenarios** (16K tokens, 10 reps):

| Scenario | TTFT (s) |
|---|---|
| identical | 0.36 |
| competing chat request | 0.36 |
| competing embedding request | 0.36 |
| append-only | 0.67 |
| interleaved sessions | 0.67 |
| late modification | 1.32 |
| early modification | 11.40 |
| reorder | 11.89 |

- **Prefix-only reuse.** Reuse is prefix-only: an early edit or a reorder loses almost all of the benefit.
- **Competing requests.** In this setting a short competing chat request or an embedding request did not evict the cached prefix.

**Cache eviction** (8K context A, then k different 8K contexts, then A again; 3 reps):

| k | 0 | 1 | 2 | 4 | 8 |
|---|---|---|---|---|---|
| TTFT of A (s) | 0.29 | 0.30 | 0.29 | 5.95 | 6.04 |
| ÷ cold-prime TTFT | 0.05 | 0.05 | 0.05 | 1.03 | 1.01 |

The runtime keeps **more than one** cached prefix: A survives 2 intervening 8K contexts and is gone after 4. Capacity is therefore between 3 and 4 contexts of this size; k=3 was not tested, and the limit is inferred from timing. This matters for P3:
- A stable layout is not the only way to get reuse. Interleaving a few sessions still hits the cache.
- A cost model that looks only at the previous request is wrong (§6).

## 4. E-F2: Frozen 30-question replay

- **Data.** 30 questions (21 answerable, 9 abstention) frozen from the P2-B pilot (seed 2026). The manifest sha `25342879…` was verified before the run.
- **Purpose.** This is a determinism and latency replay on the **same** data. It is **not** independent accuracy evidence.

| Condition | Answerable strict | Answerable normalized | Correct abstention | Median context tokens | Median E2E (s) | Median TTFT (s, streamed) |
|---|---|---|---|---|---|---|
| struct | 0.143 | 0.190 | 1.00 | 266 | 0.54 | 0.47 |
| rag | 0.333 | 0.429 | 1.00 | 3,980 | 3.41 | 3.01 |
| struct+fallback | 0.333 | 0.429 | 1.00 | 3,581 | 3.23 | 2.69 |
| oracle | 0.286 | 0.333 | 1.00 | 6,250 | 3.86 | 3.80 |

- **struct+fallback.** The fallback fired on 63% of questions. Median E2E counts both requests when the fallback fires.
- **Reproducibility against the pilot.** 87 of 90 answers are byte-identical. All 90 strict labels match, and all 90 prompt token counts match. The 3 changed answers (2 rag, 1 oracle) did not change any score.
- **Accuracy figures.** These accuracies are pilot numbers on a 30-question subset (wide uncertainty; n = 21 answerable). They add no evidence beyond P2-B/P2-D.
- **Resources.** There were no resource violations.

## 5. E-F3: Sustained workloads

- **Run.** The smoke run took 10 min (2 min per workload); the full run took 85 min. Each window is 60 s.
- **Errors.** 1,230 requests, 0 errors.
- **Memory.** Pressure peaked at level 1. The smallest available memory was 6.6 GB, and LM Studio peaked at 5.7 GB RSS.

| Workload | Duration | Requests | E2E, first → last window | Decode gap, first → last |
|---|---|---|---|---|
| W0 idle | 5 min | 0 | n/a | n/a |
| W1 sequential unique 4K prompts, 64-token output | 30 min | 318 | 4.49 → 5.85 s (×1.30) | 38.6 → 39.3 ms |
| W2 alternating 512 / 16K | 10 min | 74 | 14.41 → 14.64 s (×1.02) | 43.0 → 43.0 ms |
| W3 three interleaved sessions | 10 min | 307 | 1.83 → 1.96 s (×1.07) | 43.3 → 58.6 ms |
| W4 frozen E-F2 prompts + embeddings | 30 min | 531 | 4.21 → 3.73 s (×0.89) | 40.0 → 41.5 ms |

- **W1 slowdown.**
  - The W1 slowdown is in prefill, not decode. Median streamed TTFT rose from 2.47 s to 3.53 s within 3–4 minutes, then crept up to 3.76 s and plateaued. The decode gap barely moved.
  - This matches the cold-prefill drift seen in P2-C (9.2 s → about 15 s at 16K, which recovered after idling).
  - `pmset -g therm` recorded **no** thermal or performance warning levels, and no temperature or clock data are available. A thermal cause is plausible on a fanless machine but **not demonstrated**, so throttling is not claimed.
- **W4 swing.** W4's swing between windows (2.6–5.0 s) follows the cyclic prompt order (struct, rag and oracle contexts of very different lengths), not the device.
- **W3 decode gap.** W3's decode-gap increase (43 → 59 ms) is a single-window endpoint comparison; the median over windows is not reported here and should not be overread.

## 6. E-F4: Device-calibrated cost model (MacBook only)

Model: TTFT = a + b·U + c·U², where U is the number of uncached tokens. It is fitted on 360 holdback-free points: the E-F1 16K sweep plus the E-F0 probes.

| Parameter | Value |
|---|---|
| a | 0.198 s |
| b | 0.664 ms per token |
| c | about 5.6e-9 s per token² |
| Fit RMSE | 0.54 s |

The P2-C fit (1.20 s + 0.728 ms per token) had absorbed the streaming holdback into its intercept.

The evaluation design was fixed before the data were seen: U is the prompt length minus its LCP with the **previous request**.

| Held-out set | n | Median APE | Mean APE | Median abs. error |
|---|---|---|---|---|
| heldout 8K | 30 | 0.7% | 1.2% | 0.04 s |
| heldout 4K | 30 | 11.2% | 12.3% | 0.20 s |
| eviction, k = 0 | 63 | 0.8% | 3.1% | 0.05 s |
| scenarios | 170 | 17.0% | 285% | 0.16 s |
| all pooled | 293 | 7.4% | 167% | 0.14 s |

**Negative finding: the previous-request assumption is wrong for this runtime.** The pooled mean error comes almost entirely from two scenario rows:
- **Interleaved prime:** observed 1.0 s, predicted 12.1 s.
- **Late-modification prime:** observed 0.36 s, predicted 11.9 s.

In both cases the prefix was still cached from an *earlier* request, not the previous one (see the eviction result, §3). The remaining bias is small but systematic: the model puts the fully cached floor at 0.20 s, while 0.36 s was observed at 16K, because cached latency grows with length (§2).

**Required change before P3 uses the estimator (not done here, to avoid tuning on this held-out data):**
- Track a small set of resident prefixes (at least 3 at 8K).
- Compute U against the best match in that set.
- Add a term for cached length.

**Recalibration with 6 points:** refit using the first unique-prefix probe at each of the 6 E-F0 lengths. It made errors **worse** (median APE 18.6% against 7.4% zero-shot), because those points contain no cached requests and the refit intercept went negative (−0.07 s). The light recalibration recipe needs cached points.

**Recent-TTFT drift adjustment:** also worse (16.0% static → 47.5% after recalibration). These are negative results.

**The 2×2 transfer matrix cannot be computed** without Mac mini data. The table "macbook→macbook" in `cost_model.json` is a self-test, not a transfer result.

## 7. Mac mini: deferred (was blocked)

Nothing was run on the Mac mini. `configs/devices/mac_mini.yaml` has every hardware field set to null, and the chip is not assumed.

Prerequisites, any one of which unblocks it:
1. **Remote Login.** Enable Remote Login on the mini and provide its hostname and username, so the runbook (`experiments/p2f_cross_device/README.md`) can be driven over SSH from this machine on the local network.
2. **Local session.** Run Claude Code on the mini itself with a copy of this repository. The repository has no git remote, so the copy needs a manual transfer: a `git bundle`, AirDrop, or an external drive.

In both cases LM Studio and the same model artifacts are needed on the mini, verified against `results/p2f/macbook/model_hashes.json`.

## 8. What this means for the P2-F gate

| Question | MacBook evidence | Cross-device |
|---|---|---|
| Is partial prefix reuse real and roughly linear? | Yes. It reproduces P2-C, and TTFT ∝ uncached tokens on held-out lengths. | Unknown |
| Is cache capacity more than one prefix? | Yes: 3–4 contexts of 8K tokens. | Unknown |
| Is the reader deterministic across reruns? | 87/90 answers identical; all labels identical. | Unknown |
| Is sustained operation safe? | Yes: 85 min with no pressure above level 1 and no errors. | Unknown |
| Does prefill slow down under sustained load? | Yes, about 1.3–1.5× within minutes; cause not established. | Unknown |
| Is a single-slot cost model adequate? | **No.** It must model multi-prefix residency. | n/a |

**Gate status: incomplete.** The MacBook half supports the narrowed P3 direction and adds two design inputs:
- **Multi-prefix residency.** The runtime keeps several cached prefixes, so a layout policy can exploit more than just the most recent one.
- **Prefill drift.** Prefill time drifts under load, so any latency budget needs margin or online correction.

The cross-device claims, and the decision on a device-adaptive policy, wait on the Mac mini.

## 9. Artifacts

| Path | Contents |
|---|---|
| `results/p2f/macbook/{ef0,ef1,ef2,ef3}/` | Raw logs, monitor logs, preflight files, smoke runs |
| `results/p2f/macbook/` | `chain.log`, `console_*.log` |
| `results/p2f/comparison/` | `ef0_summary.csv`, `ef1_summary.json`, `ef2_summary.json`, `ef3_summary.json`, `cost_model.json`, figures |

- **Previous artifacts.** No P0–P2 artifact was modified.
- **Restored state.** LM Studio was restored afterwards to the user's configuration: Qwen3-VL-8B at ctx 8192, parallel 4.
