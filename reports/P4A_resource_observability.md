# P4-A — Resource Probing and Observability (development)

**Status:** development run complete, 2026-12-21, 09:03–09:48. **Stopped at the P4-A development gate for review.**

- **Protocol:** `docs/P4A_PROTOCOL.md`. Its review criteria R1–R5 were fixed before the run.
- **Data:** synthetic development data only (P3-K dev users k-00 to k-03 and the dev corpus).
- **Results:** `results/p4a/dev/`, with the analysis in `analysis.json`.
- **Figures:** `reports/figures/p4a/`.
- **No held-out data, no gate, no controller.**

## Summary

**The monitoring layer works and is cheap:**
- **Cost:** about 1.8% of one core at idle, 0.18% of the machine.
- **No latency effect detected:** paired E2E ratio 0.997 [0.984, 1.009] over 12 pairs.
- **Sampling:** regular 4 Hz sampling with 0 errors.
- **Cache signal:** the frozen P2-G cache estimator reproduced the runtime's cached tokens on **492/492** requests.

**Signals divide clearly into usable and not usable** (§9):

| Signal | Verdict |
|---|---|
| Process footprints | Reproducible to ±2 MB; usable |
| GPU driver allocation | Reproducible to ±2 MB; usable |
| Runtime cached tokens with the P2-G estimator | Usable |
| GPU utilisation | Usable only as an "inference active" flag |
| Available memory | Not usable for attribution or real-time control: it understates the LLM's load cost by 11–20%, swings by up to 2.7 GB between identical load cycles, and its SD rises from 57 MB at idle to 581 MB during inference |
| Pressure level | Uninformative inside the safe range: level 1 throughout, as in P3-R |
| Thermal state | Uninformative: "fair" for 70% of the run, with no latency correlate |

**Component costs on this machine (dev):**

| Component | Cost |
|---|---|
| LLM worker (Gemma 4 E4B, 32K) | 7.96 GB loaded idle. 5.4 s to load, 0.65 s to unload. |
| Per-request transient (LLM worker) | +0.58 GB (1.1K-token prompt) to +1.31 GB (4.2K-token prompt). Released within about 1 s after the request. |
| LLM worker growth while loaded | Keeps about +0.76 GB over the run; released only by unloading |
| Embedding worker | 134–174 MB; 0.37 s to load |
| LM Studio app | 768 MB |
| Pipeline process (STM, SQLite LTM, FAISS) | 260–280 MB |
| Retrieval | 42 ms p50 per full-pipeline request; about 90% of it is Nomic embedding calls |

**Two P4-relevant findings:**
1. **Token-budget reduction is not physical reclamation.** A FAISS index built in-process costs 2.0–2.7× its analytic size, and deleting it returns nothing to the OS. Opened from disk, it costs exactly its analytic size. The LLM worker's growth is also released only by unload.
2. **Unexplained latency change late in the run.** In W5/W6 (background allocation), prefill latency rose by up to 27% in some sessions. The rise is not consistent with a dose-response on the allocation: it is absent in one W6 user and present without allocation in another. No monitored memory signal explains it. It is confounded with run order and with an inferred display sleep at 09:31. It is **not** attributed to background memory; see §8. **Follow-up (2026-12-21):** an interleaved, counterbalanced 0 vs 2,048 MiB check with the display awake found no effect (probe TTFT ratio 0.997 [0.982, 1.011]). It did find a strong time-on-load slowdown (about +40% over 30 minutes), which accounts for the W5/W6 observation; see `reports/P4A_bgcheck.md`.

## 1. Run health

| Item | Value |
|---|---|
| Requests | 492: W1 36, OV 24, W2–W4 96 each, W5 96, W6 48 |
| Errors / retries / skips | 0 / 0 / 0 |
| Server-log alignment | 492/492; 0 prompt-token mismatches |
| Power | AC throughout, battery 100%, Low Power Mode off |
| Memory pressure | Level 1 in all 10,223 samples |
| Swap growth | 0 MB |
| Minimum available memory | 3,690 MB |
| Allocator | rc 0, 0 safety events. Targets met: footprint minus its 76 MB base = 1,024 and 2,049 MiB. |
| LM Studio | Restored to qwen/qwen3-vl-8b (8192 context, parallel 4) |

**Smoke runs:**
- `results/p4a/smoke/` passed end to end: 30/30 aligned.
- An earlier smoke, with an `ioreg`-based GPU probe and no per-session embedding-cache reset, led to two changes before the dev run:
  - The GPU probe now reads IOKit in-process. The `ioreg` children had cost about 5% of a core.
  - Every session now starts with empty embedding caches. W5/W6 had reused W4's cached query embeddings: 5 ms vs 32 ms retrieval.

## 2. What is measured, inferred and unavailable

The full registry is `METRICS` in `src/adaptive_memory/runtime/observability.py`. All sources are user-level; nothing requires root.

| Class | Signals |
|---|---|
| **Measured** | Available, free, wired and compressed memory; pressure level; swap; page-in/out and swap-in/out counters; system CPU; system disk I/O; per-process footprint, resident size, CPU and disk reads for the LLM worker, embedding worker, LM Studio app, pipeline process, allocator and readable background processes; system-wide GPU utilisation and GPU driver memory (IOKit, undocumented counters); OS thermal state; power; runtime cached tokens per request; prompt-cache disk store (used, cap, records, lifetime evicted); TTFT (probe and streamed), E2E, TPOT, token counts, retrieval stage times, STM tokens, SQLite and FAISS file sizes |
| **Inferred** | Swap growth; expected cached tokens (P2-G estimator); RAM-side cache eviction (cached-token shortfall); FAISS vector bytes (n × 768 × 4); cache-hit fraction |
| **Unavailable** | KV-cache bytes (inside the LLM worker footprint); RAM eviction counters; GPU power, energy and temperature; per-process GPU memory. None are filled in. |

**Different views of the same memory are never added.** At W0b:
- the readable process footprints sum to 17.7 GB;
- total minus available is 15.6 GB;
- GPU driver allocation is 9.0 GB.

These are overlapping views. Footprints include compressed and Metal memory; the GPU counter re-counts the model's Metal pages; root-owned processes are unreadable.

## 3. Monitoring reliability and overhead (R1, R2)

| Measure | Result |
|---|---|
| Paired E2E, sampler on vs paused (12 pairs, cold 2K) | Ratio 0.997 [0.984, 1.009]; difference −0.007 s [−0.033, +0.019] |
| Paired streamed TTFT difference | +0.005 s [−0.009, +0.025] |
| Process CPU at idle (children included), on vs paused | 2.0% vs 0.2% of one core, so the sampler costs **1.8% of a core = 0.18% of the machine** |
| Process CPU during a request, on vs paused | 7.9% vs 6.4% of one core |
| Sampler's own thread CPU over 41 min | Fast loop 20.3 s, scan thread 17.7 s |
| Sampling interval (nominal 0.25 s) | p50 0.258 s, p99 0.262 s; 9,538 samples |
| Gaps > 1 s | 13, all inside the deliberate OV pauses (longest 30.3 s = the paused idle window) |
| Sampler errors | 0 |
| GPU read coverage | 100% of samples (IOKit) |
| Per-sample cost | p50 1.6 ms, p99 65 ms (when the 5 s process scan coincides) |
| Process-scan age | p95 4.8 s |

**R1 holds** (≤ 1% of the machine; E2E CI inside [0.97, 1.03]). **R2 holds.**

## 4. W0 and load/unload: what the components cost at rest

| State | Available (MB) | Notes |
|---|---|---|
| W0a, nothing loaded (30 s) | 12,413, SD 66 | GPU 14% system-wide (other apps); LM Studio app 769 MB; background readable footprints 8.5 GB (Chrome, VS Code) |
| W0b, LLM + embedder loaded (60 s) | 8,965, SD 57 | LLM worker 7,964 MB footprint (7,323 MB resident); embedder 134 MB; GPU 14% |

**Load and unload cycles (3 each):**

| | LLM (Gemma 4 E4B, 32K) | Embedder (Nomic) |
|---|---|---|
| Load time (`lms` wall) | 5.04–5.56 s | 0.30–0.49 s |
| Unload time | 0.60–0.69 s | 0.15–0.16 s |
| Worker footprint when loaded | 7,964–7,966 MB | 133–135 MB |
| Available-memory drop on load | 6,388 / 7,070 / 6,828 MB (80–89% of the footprint) | −2,707 / +204 / +204 MB |
| Recovered on unload | 6,775–6,979 MB; worker exited 3/3 | worker exited 3/3 |
| GPU driver allocation delta | +6,498 MB (±1.5 MB) on every cycle | — |
| GPU "in use system memory" delta | ±8 MB (does not track the model) | — |

- System disk reads during the cycles totalled 17.3 GB: the weights are re-read on each load.
- **Available memory is not a reliable attribution signal.** The same load produced drops 700 MB apart. During one embedder load, available memory *rose* 2.7 GB because the OS reclaimed other memory at the same time. Part of the weights maps over pages already counted as available (file cache).
- Footprint and GPU allocation are reproducible to ±2 MB.
- **R3 therefore fails for available memory** (10% criterion) and holds for process footprints and the allocator: the allocator's footprint minus its constant 76 MB base tracked the targets to within 1 MB.

## 5. W1: LLM only, by prompt length

Three repetitions per cell (medians). Every cold request restored 0 tokens; every repeat restored the full prompt.

| Prompt | TTFT probe (cold) | TTFT streamed (cold) | Holdback | TTFT cached repeat | E2E cold | TPOT | Transient available drop | LLM footprint rise |
|---|---|---|---|---|---|---|---|---|
| 1K | 0.77 s | 0.90 s | 0.17 s | 0.36 s | 1.86 s | 34.6 ms | 664 MB | 684 MB |
| 2K | 1.14 s | 1.32 s | 0.16 s | 0.26 s | 2.06 s | 33.8 ms | 1,081 MB | 1,097 MB |
| 4K | 2.27 s | 2.34 s | 0.10 s | 0.39 s | 3.11 s | 34.5 ms | 1,356 MB | 1,390 MB |
| 8K | 4.43 s | 4.46 s | 0.05 s | 0.42 s | 5.37 s | 36.5 ms | 1,551 MB | 1,667 MB |

- **Probe TTFT** = 0.13 s + 0.524 s per 1K tokens (R² 0.998).
- **Holdback:** the streamed holdback (P2-C) is 0.05–0.17 s here, smaller than P2-C's ~0.4 s. As expected, it depends on the output.
- **Transient memory** grows with prompt length but sublinearly (+0.66 GB at 1K, +1.55 GB at 8K). The cold-request fit of 119 MB per 1K tokens (R² 0.23) matches P3-R's 112 MB per 1K only on average.
- **Cached repeats** need no transient memory (median drop ≈ 0 MB).
- **Release:** the transient is released within about 1 s after the request (median recovery 704–1,569 MB).
- **16K excluded:** the frozen P3-C dispatch guard caps prompts at 10,000 tokens.

## 6. W2–W4: the pipeline, layer by layer

96 requests each; 4 users, workload order rotated.

| | W2: LLM + LTM | W3: LLM + document RAG | W4: full pipeline (P3-K baseline) |
|---|---|---|---|
| Accuracy (M / D / MD / N) | 0.35 (1.00 / 0.00 / 0.05 / 1.00) | 0.27 (0.00 / 0.95 / 0.07 / 0.50) | **0.79** (1.00 / 0.85 / 0.66 / 0.75) |
| Prompt tokens (mean) | 1,100 (memory 816, raw 68) | 3,215 (documents 3,012) | 4,223 (memory 816, raw 68, documents 3,009, STM 88) |
| STM | — | — | 1.9 turns, 88 tokens |
| Retrieval p50 / p95 | 27 / 60 ms | 29 / 31 ms | 42 / 73 ms |
| Embedding calls / time per request | 1.0 / 25.5 ms | 0.8 / 25.9 ms | 1.9 / 38.8 ms (query + expanded query) |
| LTM read / rank | 0.47 / 0.87 ms | — | 0.46 / 0.90 ms |
| FAISS search | — | 2.4 ms | 1.9 ms |
| TTFT streamed p50 | 0.81 s | 1.84 s | 2.39 s |
| E2E p50 / p95 | 1.29 / 2.53 s | 2.47 / 6.72 s | 3.24 / 4.64 s |
| TPOT p50 | 27.6 ms | 31.6 ms | 32.7 ms |
| Runtime cached fraction | 9.4% | 8.0% | 4.3% |
| Transient available drop p50 | 576 MB | 1,107 MB | 1,313 MB (p95 1,387) |
| GPU utilisation during requests | 89% | 96% | 97% |
| Pipeline process / embedding worker | 259 / 170 MB | 259 / 170 MB | 260 / 173 MB |

- **Incremental cost of each layer:**
  - **Memory:** the in-process cost of the LTM and the document store is tens of MB:
    - the dev knowledge store adds +26 MB (437 chunks; 5.8 s to build, including embedding; 2.0 MB on disk);
    - SQLite LTM files are < 0.1 MB per user.
  - **Prompt:** each layer's real cost is its prompt share, which drives prefill time and transient LLM memory (+0.58 GB → +1.31 GB from W2 to W4).
- **Retrieval is about 1.3% of E2E in W4.** Embedding dominates it: in-pipeline query embedding is 26 ms p50, against 10 ms in the idle micro-benchmark. FAISS takes 2 ms; LTM read and rank take 1.4 ms.
- **Accuracy:** layers W2 and W3 alone answer only their own question types, as expected. Full W4 accuracy (0.79) is close to P3-K dev arm A.
- **Release:**
  - Per-request transients are released.
  - The **LLM worker's footprint ratchets up while loaded:** phase means 7,964 MB (W0b) → 8,494 (W1) → 8,676 (W4) → 8,728 MB (W6), about +0.76 GB retained.
  - Available memory between workloads stayed 1.3–2.7 GB below W0b, partly from that growth and partly because weight pages became active.
  - Everything was returned only by unloading: +1,330 MB (embedder), then +4,971 MB (LLM). Final available memory was 15,019 MB.

## 7. KV / prompt-cache signal (R4)

| Measure | Result |
|---|---|
| Frozen P2-G record-level estimator vs runtime cached tokens | **492/492 exact (100%)**; 0 requests below the prediction |
| Naive rule: cached = previous-request common prefix, floored to 256 tokens | Exact on only 89.8% of 432 within-session requests. It would falsely infer eviction or reuse. |
| Prompt-cache disk store (server log) | At its cap all run: 1,790.7 of 1,792 MiB, up to 266 records. Lifetime evicted 74,476 MiB since the model load. |
| RAM-side eviction (inferred) | None: no cached-token shortfall against the estimator |

- **R4 holds.**
- **The cached-token signal is usable as a controller input when paired with the P2-G estimator, not with a naive prefix rule.**
- The disk store churns continuously: it holds about 1.75 GiB at 32K context, and lifetime eviction reached 74 GiB in 45 minutes. Its eviction counter is a **measured** capacity signal for P4-B.
- KV-cache bytes in RAM remain unavailable.

## 8. W5/W6: controlled background allocation (descriptive; 2 users per arm)

| | E2E vs W4 (same user, question) | Streamed TTFT vs W4 | Accuracy | Notes |
|---|---|---|---|---|
| W5, 1,024 MiB held | 1.066× [1.006, 1.129] | 1.168× [1.098, 1.243] | 0.77 | Pressure 1; transient drop unchanged (1,271 MB) |
| W5, 2,048 MiB held | 1.143× [1.134, 1.153] | 1.271× [1.243, 1.301] | 0.77 | Compressed memory +1.0 GB; pressure 1; no swap |
| W6, dynamic | 1.119× [1.035, 1.209] | — | 0.83 | Step: allocator at 80% in 0.38–0.50 s; available memory followed in 0.38–2.56 s |

The CIs come from a cluster bootstrap over 2 users and understate the uncertainty.

**Per session, the pattern is not a dose-response on the allocation:**

| Session (run order) | Allocation | Streamed TTFT p50 | W4 same user | Page-ins / request |
|---|---|---|---|---|
| W5 k-00 (09:33) | 1,024 | 2.36 s | 2.37 s | 40 |
| W5 k-00 (09:36) | 2,048 | 2.93 s | 2.37 s | 112 |
| W5 k-01 (09:38) | 1,024 | 2.83 s | 2.44 s | 43 |
| W5 k-01 (09:40) | 2,048 | 2.85 s | 2.44 s | 43 |
| W6 k-02 (09:43), no / with allocation | 0 / up to 2,048 | 2.44 / 2.45 s | 2.39 s | 31 / 29 |
| W6 k-03 (09:45), no / with allocation | 0 / up to 2,048 | 3.02 / 3.05 s | 2.39 s | 37 / 74 |

**What changed:** TPOT was unchanged (31–34 ms), so prefill, not decoding, slowed.

**What was ruled out as an explanation:**
- the LLM's weights were not re-read from disk (llm disk reads ≈ 0);
- pressure stayed at level 1; swap did not grow;
- LLM CPU, background CPU and background footprint did not rise;
- the thermal state was already "fair" during the W4 sessions, which had normal latency.

**Confounds:** W5/W6 ran last, and the idle GPU baseline fell from 14% to 0% at 09:31 (most likely display sleep; `displaysleep 60`), just before W5.

**Conclusion:** P4-A cannot attribute the slowdown to background memory. It differs from P3-R's null result, and it is **recorded as an open observation, not a finding.**

**Resolved by the follow-up check** (`reports/P4A_bgcheck.md`, 2026-12-21). With interleaved ABBA/BAAB blocks and the display kept awake, 2,048 MiB of background memory had no effect on cold prefill: 0.997 [0.982, 1.011], decision "no practical effect" under the pre-registered rule. Prefill did slow by about 1.3% per minute of sustained load in both conditions, most consistent with thermal throttling (inferred from the coarse OS thermal state only). The W5/W6 slowdown here is attributed to run order (time on load), not to background memory.

**Design implications for P4-B and P4-C:**
- interleave and counterbalance conditions (ABBA by user) instead of running them in blocks;
- prevent and log display sleep (`caffeinate -d`);
- record the idle GPU baseline as a covariate.

**Signal tracking against the allocator:**

| | Slope (MB available per MB allocated) | R² | Residual SD |
|---|---|---|---|
| Between requests | −0.76 | 0.75 | 370 MB |
| During requests | −0.76 | 0.45 | 669 MB |

- A 512 MB change is about 9 SD at idle (SD 57 MB) but under 1 SD during inference (SD 581 MB in W4).
- This confirms P3-R: available memory is readable between requests, not during them.

## 9. Which signals could feed a controller (R5)

| Signal | Class | Verdict | Evidence |
|---|---|---|---|
| Per-process footprint (LLM, embedder, pipeline, allocator) | measured | **Usable** | ±2 MB across load cycles; allocator tracked to within 1 MB |
| GPU driver allocation | measured | **Usable** as a model-loaded / memory-held signal; never added to footprints | +6,498 MB per load, ±1.5 MB |
| Runtime cached tokens + P2-G estimator | measured + inferred | **Usable** | 492/492 exact |
| Prompt-cache disk store usage and eviction | measured | **Usable** as a capacity signal (P4-B) | Continuous log; at cap; evictions counted |
| Prompt length (tokens) | measured | **Usable** as the memory lever | Transient drop +0.66 → +1.55 GB from 1K to 8K; cached repeat ≈ 0 |
| Available memory | measured | **Usable with caveats:** as a coarse guard between requests only | Load-cycle spread 700 MB; SD 581 MB during inference; lags steps by up to 2.6 s |
| GPU utilisation (system-wide) | measured | **Usable with caveats:** an "inference active" flag | 87% in flight vs 14% idle; 89% of in-flight samples above idle p95. Includes other apps; the baseline shifted when the display slept. |
| Compressed memory, page-ins | measured | **Usable with caveats:** pressure diagnostics | Moved with the 2 GiB allocation (+1 GB compressed; page-ins in 2 sessions); no latency mapping |
| Memory pressure level | measured | **Not usable** inside the safe range | Level 1 throughout |
| Thermal state | measured | **Not usable** for latency | "Fair" 70% of the run with unchanged W4 latency |
| Swap | measured | **Not usable** (no growth in the safe range); stays a safety guard | — |
| GPU "in use system memory" | measured | **Not usable** | Does not move with model load |
| KV bytes; RAM eviction | unavailable | — | Inferred only through the estimator |

## 10. Component scaling probe (no LLM; each size in a fresh process)

| FAISS Flat (768-d) | 1K | 10K | 50K | 100K |
|---|---|---|---|---|
| Analytic size | 2.9 MB | 29.3 MB | 146.5 MB | 293.0 MB |
| Footprint, built in-process | 5.9 MB | 79.3 MB | 337.3 MB | 671.4 MB (2.0–2.7×) |
| Footprint, opened from disk | 3.0 MB | 29.3 MB | 146.6 MB | 293.1 MB (1.00×) |
| Released by deleting the in-process index | 0 MB | 0 MB | 0 MB | 0 MB |
| Open time | 6 ms | 4 ms | 15 ms | 30 ms |
| Search p50 (k = 20) | 0.04 ms | 0.37 ms | 1.23 ms | 2.40 ms |

| SQLite LTM | 100 facts | 1K | 10K |
|---|---|---|---|
| DB size | 0.12 MB | 0.68 MB | 6.3 MB |
| Store footprint delta | 0.3 MB | 1.2 MB | 2.7 MB |
| Read all live facts p50 | 0.6 ms | 6.4 ms | 78.8 ms |
| Cosine rank p50 (precomputed vectors) | 0.02 ms | 0.17 ms | 2.2 ms |
| Build (inserts) | 0.03 s | 0.42 s | 15.1 s |

**Implication for tiers (P4-D):**
- **Physical reclamation needs a reopen or a process boundary.** Shrinking or deleting an in-process index frees nothing visible to the OS; reloading a saved index costs exactly its size.
- **LTM read time, not memory, becomes the cost at 10K facts:** 79 ms read-all, versus 42 ms for the whole W4 retrieval today.

**Correction, recorded:** the first dev scaling run (`components_v1_superseded.json`, kept) included a full-size temporary vector array in the FAISS delta. The probe now adds vectors in batches, and the open-from-disk measurement was added. Only the no-LLM probe was re-run; no workload was re-run.

## 11. Review criteria (fixed before the run)

| ID | Criterion | Result |
|---|---|---|
| R1 | Overhead ≤ 1% of the machine; E2E ratio CI within [0.97, 1.03] | **Holds:** 0.18%; [0.984, 1.009] |
| R2 | p99 interval < 0.5 s; no gap > 1 s outside pauses; 0 errors | **Holds:** 0.262 s; 13 gaps, all deliberate; 0 errors |
| R3 | LLM load: available drop within 10% of footprint; unload returns it; allocator tracks target within 24 MB | **Partly.** Available memory fails: drops 80–89% of the footprint, spread 700 MB. Footprints and allocator hold: within 1 MB after its constant 76 MB base. |
| R4 | P2-G estimator ≥ 95% exact | **Holds:** 100% (492/492) |
| R5 | Classification of signals | §9 |

## 12. Limitations

- Development data only: 4 synthetic users, 24 questions each; W5/W6 have 2 users per arm. Every CI is descriptive.
- One machine, one runtime and one model configuration (Gemma 4 E4B, 32K, parallel 1).
- Prompts are capped at 10K tokens by the frozen dispatch guard.
- **W5/W6 latency is confounded** with run order and an inferred display sleep (§8). The design ran conditions in blocks, not interleaved.
- **Unavailable signals:** GPU power, temperature and per-process GPU memory need root. KV bytes and RAM eviction are not exposed by LM Studio.
- **Undocumented GPU counters:** the IORegistry counters may change between macOS versions; `ioreg` remains a fallback.
- **Background processes:** only user-readable processes are counted (422–445 of about 715 during the run).
- **Accuracy** uses the P3-K normalised scorer; it is not the subject of P4-A.

## 13. Next steps (not started; for review)

1. **P4-B (multi-session cache contention)**, `docs/P4_ROADMAP.md` §3, with these additions:
   - interleaved, counterbalanced conditions;
   - `caffeinate -d` and a logged display state;
   - the disk store's eviction counter as the measured capacity signal;
   - the P2-G estimator's predicted capacity point written down before the run.
2. ~~A short targeted check of the open W5/W6 observation.~~ **Done 2026-12-21** (`reports/P4A_bgcheck.md`): no background-memory effect. A time-on-load slowdown was found; P4-B must counterbalance within short spans and record time on load.
3. **P4-D tier calibration:** tag every tier change as token-only or physical reclamation (reopen or unload).

No controller and no RL work has started.
