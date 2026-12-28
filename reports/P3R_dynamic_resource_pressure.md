# P3-R: Dynamic resource pressure and cache interaction

Device: MacBook Air M5, 24 GB unified memory. Runtime: LM Studio 0.4.31, MLX engine, `google/gemma-4-e4b` with parallel 1, one generation model loaded, no embedder. Every run was on AC power with Low Power Mode off and the battery at 100%. Protocol: `docs/P3R_PROTOCOL.md`, frozen before the held-out run (sha256 values in `datasets/p3r/MANIFEST.json`, checked again before analysis). Freeze commit: `53da0ff`.

## Summary

Inside the range of background memory load that this machine tolerates safely (up to 2 GiB held by a competing process, memory-pressure level always 1 (normal), no swap growth), dynamic memory pressure **did not change any outcome a controller acts on**:
- Latency did not change. TTFT and E2E ratios against the idle baseline were 0.975–1.015, every 95% CI fell within 0.946–1.048, and every Holm p = 1.0.
- Cache residency did not change: the server reported identical cached tokens in 100% of paired requests.
- The frozen P2-G cache estimator still matched the server exactly on 100% of held-out requests.
- The cache-aware ordering kept its benefit under every workload: chron/rel session time was 0.41–0.43.

**No OS memory metric was a reliable real-time controller input.**
- Available memory follows the competing allocation almost 1:1 (slope −0.81 MB per MB on dev).
- However, the LLM paging its own weights in during inference makes the reading swing by about 800 MB.
- The best metric reached |ρ| = 0.49 (0.48 between requests) against a required 0.8.

**The lever a controller does have is prompt length, not loaded context length.**
- Memory needed during a request grows by 112 MB per 1K prompt tokens (95% CI 105–127) on a cold prefill. That is about 2.4 GB at 16K tokens, and most of it is released afterwards.
- A cached prefix grows only 37 MB per 1K tokens.
- Reducing the loaded context from 32K to 2K did **not** lower resident memory: idle footprint stayed at 7,953–7,966 MB.
- It only lowers the prompt-cache *disk* budget, from 1.75 GiB to 0.11 GiB, and so the cache capacity.

**Gate:**

| Gate | Result |
|---|---|
| G-R1 (reliable metric) | **Fails** |
| G-R2 (memory lever) | Holds |
| G-R3 (resource state matters in the safe range) | **Fails** |
| G-R4 (cache-aware policy stays effective) | Holds |

The pre-registered decision rules do not cover this combination; see §8. **Recommendation:**
- **NO-GO** for a joint controller that uses live resource state as a latency or residency input.
- **GO** for P3-C/P3-D as a cache-aware controller with a *static* resource guard (a prompt-length cap and the existing safety thresholds) and a context-dependent cache capacity.

## 1. Setup (as frozen)

| Item | Value |
|---|---|
| Monitoring (R1) | `src/adaptive_memory/runtime/resource_monitor.py`: host VM statistics (`host_statistics64`), swap (`vm.swapusage`), pressure level (`kern.memorystatus_vm_pressure_level`), per-process `phys_footprint` and resident size via `proc_pid_rusage` (no root), CPU, power source. 10 Hz during R3 and R4 |
| Background workload (R2) | `src/adaptive_memory/runtime/mem_workload.py`: a separate process that allocates incompressible 64 MiB anonymous mappings at a set rate and touches every page. Release uses `munmap`. It has its own safety exits and dies with its parent |
| Workloads | W0 idle, W1 stable (mid), W2 gradual ramp, W3 sudden (high during request 6), W4 repeated allocate/release, W5 recovery (high, released before request 6), W6 seeded random level per request |
| Levels | low 640, mid 1,344, high 2,048 MiB, from dev calibration (§3) |
| R4 design | Held-out: 8 blocks × 4 users × 14 conditions (7 workloads × chron/rel) × 3 queries = 1,344 requests. Users are P3-A held-out users with 5.5K–10K-token prompts, disjoint from dev. Model loaded fresh at 32K context. Prompt reproduces P3-A exactly (`prompt_tokens` = P3-A − 9 nonce tokens for all 600 bank rows) |
| R3 design | Loaded context 2K–32K, each a fresh load. Prompt lengths 1K–16K wherever prompt + 200 ≤ context. Each prompt cold, then a cached repeat. 3 ascending passes plus 1 descending pass (held-out text) |
| Statistics | Block-cluster bootstrap of geometric-mean ratios (5,000 resamples); exact sign-flip permutation on block means; Holm over 6 workloads; equivalence band [0.95, 1.05] |

**Run integrity (held-out):**
- R4: 1,344/1,344 rows aligned with the server log, 0 errors, 0 prompt-token mismatches.
- 112/112 trials completed; the allocator had 0 safety events and 0 non-zero exits.
- Pressure was level 1 for all rows; swap stayed at 1,392–1,400 MB.
- The minimum available memory seen was 3,297 MB.
- R3: 120/120 requests, 0 errors.

## 2. R1: monitoring and its overhead

- **Validation:** sampled values equal `vm_stat` and `psutil` exactly (unit tests).
- **Overhead** (`results/p3r/r1_overhead/overhead.json`):

| Rate | Cost per sample | Process CPU |
|---|---|---|
| 10 Hz | 0.57 ms | 0.49% |
| 2 Hz | 1.5 ms | 0.19% |

- **Paired A/B with the 10 Hz sampler on vs off** (n = 10): TTFT +0.05 s (SD 0.15), E2E +0.06 s (SD 0.15). No detectable effect.

**Correction to P0.** P0 recorded that per-process GPU memory was not observable. `proc_pid_rusage` `phys_footprint` includes IOAccelerator (Metal) allocations and is readable without root:
- The Gemma worker's footprint is about 7.96 GB idle, while its resident size is 6.6–8.0 GB depending on how much of the file-mapped weights are paged in.

**Not measured:** GPU utilisation, temperature and power draw are not exposed without root, and none are reported. The server log exposes cached tokens per request; it does not expose cache hit rates in RAM. The prompt cache is a file on disk (§5).

## 3. R2: allocator and safe operating range (dev calibration)

- **Calibration** stepped the allocator by 512 MiB while sending an 8K-token probe at each level:

| Run | Pressure reached WARN at | Safe limit |
|---|---|---|
| cal1 | 2,560 MiB | 2,048 MiB |
| cal2 | 3,072 MiB | 2,560 MiB |

- Probe TTFT was flat across all levels (4.41–4.47 s). Swap did not grow.
- Levels were frozen at the smaller safe limit.
- **The safe range is narrow.** Baseline available memory is about 5.4 GB with the model loaded, and one 8K cold request takes about 1.7 GB of transient memory on top of paging the weights in. The machine therefore reaches the WARN state at about 2.5–3 GiB of competing load. Severe pressure was not induced, by design.
- **Compressor hysteresis (pilot, before calibration):** a 3 GB allocation pushed the compressor from 2.8 to 6.8 GB, and it stayed there after release. This is why levels stayed well below the WARN point.

**Recovery after release** (held-out, 67 releases ≥ 300 MiB at the end of a trial):

| Metric | Median | p90 | Recovered within the window |
|---|---|---|---|
| Available memory, back to block baseline − 512 MiB | 0.31 s | 0.91 s | 64/67 |
| Compressor occupancy and swap | 0.16 s | 0.24 s | 67/67 |

The figure is `reports/figures/p3r/recovery_heldout.png`.

## 4. R4: latency, residency and ordering under background load

### Latency vs W0 (paired by block, ordering, request; n = 192 pairs per workload)

| Workload | TTFT ratio [95% CI] | E2E ratio [95% CI] | TPOT ratio [95% CI] | Holm p (TTFT) |
|---|---|---|---|---|
| W1 stable 1.3 GiB | 0.975 [0.946, 1.004] | 0.977 [0.951, 1.004] | 0.969 [0.937, 1.004] | 1.0 |
| W2 gradual | 1.006 [0.976, 1.031] | 1.009 [0.980, 1.033] | 0.966 [0.920, 1.004] | 1.0 |
| W3 sudden | 1.013 [0.987, 1.040] | 1.015 [0.990, 1.042] | 1.023 [0.978, 1.073] | 1.0 |
| W4 repeated | 1.007 [0.983, 1.035] | 1.009 [0.985, 1.035] | 1.018 [0.966, 1.078] | 1.0 |
| W5 recovery | 0.985 [0.956, 1.018] | 0.988 [0.959, 1.020] | 0.992 [0.955, 1.028] | 1.0 |
| W6 changing | 1.015 [0.982, 1.048] | 1.016 [0.983, 1.048] | 1.018 [0.981, 1.059] | 1.0 |

- No workload changed latency. All E2E CIs lie inside the ±5% band.
- For TTFT, only W1's lower bound reaches 0.946, which is in the *faster* direction.
- TPOT has wider CIs (128-token outputs), so equivalence is not shown for W1–W4 and W6. No direction is consistent across workloads, though.
- **The single sudden step** (W3, 2 GiB allocated while request 6 runs) gave TTFT 1.028 [1.011, 1.043] for that request alone. That is +2.8%: detectable, but inside the band.
- On dev, the same segment showed +5.5% [2.5, 7.2]. Dev also showed +4.6% before the allocation had happened at all, so part of the dev effect was drift between trials.

The figure is `reports/figures/p3r/pressure_vs_ttft_heldout.png`.

### Cache residency and the P2-G estimator

- **Server-reported cached tokens** were identical to the W0 pair in 100% of pairs, for every workload.
- **Cached fraction by ordering:**

| Ordering | Cached fraction |
|---|---|
| chron | 0.6526 |
| rel | 0.0008 |

  The values are the same under every workload.
- **Frozen P2-G record-LRU estimator** (not refitted): 100% exact match under every workload and ordering (n = 1,344).
- **Prompt-cache file:** at most 2,125 MB, against the engine's budget of 1.75 GiB at 32K.
- **LLM disk reads during requests:** 2–68 MB per workload.
- **Weight re-paging under load:** the extra disk reads under W2 and W4 (60–68 MB vs 9 MB at W0) indicate a small amount of weight re-paging, with no latency consequence.

**Limitation: eviction was not exercised on held-out.** Per-block prompt totals on held-out were 93–128 chunks of 256 tokens, below the estimator's capacity.

On dev, one block totalled 144 chunks. There the frozen estimator predicted eviction (0 cached) for the 8 follow-up requests of that block's chron trials, but the server still served them from cache. This happened identically under all 7 workloads: dev exact match was 0.833 for chron and 1.0 for rel, in every workload.

So the estimator's 1,600 MiB budget is conservative when the model is loaded at 32K context (the engine's cache budget scales with loaded context; §5). The mismatch is a *capacity calibration* issue, not a memory-pressure effect.

### Cache-aware ordering under background load

| Workload | chron/rel session time [95% CI] | Interaction vs W0 [95% CI] |
|---|---|---|
| W0 | 0.430 [0.414, 0.452] | – |
| W1 | 0.434 [0.413, 0.455] | 1.009 [0.945, 1.079] |
| W2 | 0.409 [0.384, 0.428] | 0.950 [0.903, 0.994] |
| W3 | 0.415 [0.391, 0.442] | 0.965 [0.930, 0.998] |
| W4 | 0.433 [0.405, 0.465] | 1.007 [0.942, 1.097] |
| W5 | 0.426 [0.405, 0.446] | 0.991 [0.920, 1.062] |
| W6 | 0.424 [0.392, 0.463] | 0.986 [0.877, 1.109] |

- chron cuts session time by about 57–59% under every workload, matching P3-A's −58%.
- Under W2 and W3 the advantage is slightly *larger*, with interaction CIs below 1. Under load, the cold prefills of rel suffer marginally more than chron's cached prefixes. This effect is exploratory and not gated.

## 5. R3: context length and runtime memory

| Prompt (tokens) | Cold TTFT | Cold transient | Cached TTFT | Cached transient | Cached tokens |
|---|---|---|---|---|---|
| 1K | 0.77 s | +738 MB | 0.44 s | +432 MB | 768 |
| 2K | 1.27 s | +1,181 MB | 0.41 s | +477 MB | 1,792 |
| 4K | 2.29 s | +1,395 MB | 0.42 s | +546 MB | 3,840 |
| 8K | 4.44 s | +1,715 MB | 0.46 s | +672 MB | 7,936 |
| 16K | 9.08 s | +2,455 MB | 0.58 s | +1,002 MB | 16,128 |

Loaded context 32K, held-out text, means of 4 repetitions. "Transient" is the peak footprint during the request minus the footprint just before it.

- **Transient memory grows with prompt length:**

| Prefill | Slope | Intercept |
|---|---|---|
| Cold | 112 MB per 1K tokens [105, 127] | 794 MB |
| Cached | 37 MB per 1K tokens [35, 38] | |

  The theoretical KV size of the cache-owning layers is only 36–276 MB over this range. Most of the transient is activation and working memory, not KV.
- **Footprint after the request** returns to within −105 to +204 MB of the pre-request level.
- **Descending pass:** going down from 16K, post-request footprint falls from about 8.38 GB to about 8.03–8.15 GB, so little is retained between requests.
- **Loaded context does not preallocate memory:**
  - Idle footprint after a fresh load was 7,964 / 7,953 / 7,964 / 7,964 / 7,966 MB at 2K / 4K / 8K / 16K / 32K (slope 1.5 MB per doubling).
  - Cold TTFT for the same prompt is identical across loaded contexts (1K: 0.772–0.776 s; 2K: 1.264–1.271 s).
- **Loaded context sets the prompt-cache capacity.** The engine's cache is an unlinked temporary *file* read via `pread`, not resident memory. Its budget (from the server log) scales with loaded context:

| Loaded context | Cache budget | Observed file size |
|---|---|---|
| 2K | 0.11 GiB | 142 MB |
| 4K | 0.22 GiB | 284 MB |
| 8K | 0.44 GiB | 538 MB |
| 16K | 0.88 GiB | 1,056 MB |
| 32K | 1.75 GiB | 2,103 MB |

  Reducing loaded context therefore reduces cache capacity, not RAM. Reloading to change it also discards the cache.

The figure is `reports/figures/p3r/context_vs_footprint_heldout.png`.

## 6. Cost model

- **Frozen P2-G cost model** (not refitted), held-out MAE:

| Workload | MAE |
|---|---|
| W0 | 0.297 s |
| W1 | 0.283 s |
| W2 | 0.342 s |
| W3 | 0.311 s |
| W4 | 0.300 s |
| W5 | 0.272 s |
| W6 | 0.328 s |
| All | 0.305 s (bias −0.12 s) |

- **Accuracy by prefill type:**

| Prefill | n | Observed / predicted (5th, 50th, 95th percentile) | MAE | Mean TTFT |
|---|---|---|---|---|
| Cold | 889 | 0.90, 1.00, 1.19 | 0.33 s | 4.7 s |
| Cached prefix | 455 | 1.60, 2.21, 3.18 | 0.25 s | 0.51 s |

  Cached-prefix requests are underpredicted by 0.15–0.31 s (5th–95th percentile), independent of background load. The figure (right panel) shows this.
- **Resource-aware extension, fitted on dev and frozen** (`results/p3r/frozen_resource_model.json`): a W0 scale (κ = 0.973) plus γ = 0.0137 per GiB of competing allocation, i.e. +1.4% TTFT per GiB.
  - Held-out MAE 0.306 s vs 0.316 s for the scale-only model.
  - Difference −0.010 s [−0.023, +0.001]: not significant, and small against the 0.3 s MAE.
- **Residual association:** the residual ratio's association with resource readings is weak (Spearman ρ = 0.07 with allocation, 0.51 with minimum available memory). The second value mostly reflects prompt length: long cold prefills page in more weights and lower available memory.

**Conclusion:** no resource term is needed in the latency model within the safe range. The cached-prefix error is a separate calibration item for P3-C.

## 7. Which metrics a controller could use (Q5)

Spearman ρ against the competing allocation, and SNR = |slope × 2,048 MiB| / SD under W0. "Between requests" uses only samples with no request in flight.

| Metric | ρ (all) | SNR (all) | ρ (between requests) | SNR (between requests) | Reliable |
|---|---|---|---|---|---|
| available memory | −0.49 | 2.0 | −0.48 | 4.3 | no |
| free | −0.58 | 2.8 | −0.22 | 4.0 | no |
| inactive | 0.58 | 1.8 | 0.06 | 1.3 | no |
| compressed | 0.15 | 0.9 | 0.09 | 1.0 | no |
| swap used | 0.07 | 0 | 0.26 | 0 | no |
| pressure level | constant (1) | – | – | – | no |
| LLM footprint | 0.14 | 0.8 | −0.02 | 9.5 | no |
| LLM resident | 0.08 | 0.1 | 0.10 | 0.1 | no |

The rule is |ρ| ≥ 0.8 and SNR ≥ 5 with lag ≤ 2 s. **No metric meets it on held-out, so G-R1 fails.**

Interpretation:
- **The pressure level carries no information** in the operating range: it stayed at 1 throughout and only changes near the safety limit. It works as a *guard*, not a control signal.
- **Available memory tracks the competing allocation** with the right slope, but inference itself moves it by about ±0.8 GB (weight paging, prefill working memory). Block-to-block drift adds more noise. On dev, readings between requests were better (ρ −0.65, SNR 5.7); held-out did not reproduce this.
- **Process-level observation is not enough:**
  - The LLM process's own footprint is mostly unaffected by external pressure.
  - Per-process footprint of *other* processes is measurable (`proc_pid_rusage`), but in deployment a controller does not know which process is the competitor.
- **What is reliable** is what the controller itself determines: prompt length (R3) and loaded context (cache capacity).

## 8. Gate decision

| Gate | Result | Evidence |
|---|---|---|
| G-R1: reliable resource signal | **Not met** | No metric reaches \|ρ\| ≥ 0.8 with SNR ≥ 5, in either variant |
| G-R2: the controller has a memory lever | **Met** | Cold transient slope 112 MB per 1K tokens, CI [105, 127] > 0. Idle footprint does *not* fall with loaded context |
| G-R3: resource state changes an outcome in the safe range | **Not met** | No TTFT or E2E CI outside [0.95, 1.05]; all Holm p = 1.0; identical cached tokens 100%; estimator exact match 100% under every workload |
| G-R4: cache-aware policy stays effective | **Met** | chron/rel upper CI ≤ 0.465 under every workload |

**The frozen decision rules do not cover this outcome.**
- GO requires all four gates.
- CONDITIONAL GO requires G-R1, which failed.
- NO-GO requires G-R4 to fail, or both G-R1 and G-R2 to fail; neither is the case.

I do not reinterpret the rules after the fact. My recommendation follows, and the user should confirm it:
- **NO-GO for a joint controller with live resource state as an input** (the "Resource-Aware" and "Joint" variants of P3-D, as specified). In the safe range, resource state has no effect on latency, residency or ordering, and no OS metric reports it reliably in real time. A controller that reacts to it would be reacting to noise.
- **GO for proceeding with the cache-aware controller (P3-C, then P3-D)**, with resources handled as *static constraints*:
  1. A prompt-length cap from R3: cold transient ≈ 0.79 GB + 0.11 GB per 1K tokens. Reject or trim a context that would push available memory below the existing floor, using an available-memory reading from before dispatch as a coarse check, not a control signal.
  2. The existing safety guards (pressure ≥ 2, WARN duration, available floor, swap growth) as hard stops.
  3. Estimator cache capacity tied to the *loaded context* (the engine's budget scales with it), not to memory pressure. Recalibrate the 1,600 MiB budget for 32K loads on dev data.
  4. A correction of the cached-prefix TTFT bias in the cost model, on dev data.

## 9. Negative findings and limitations

- **Narrow operating range.** Only up to 2 GiB of competing load was tested, the most this 24 GB machine tolerates with the model loaded without approaching WARN. Behaviour under real memory pressure (level 2 or 4, swapping) was not studied, by design and under the safety rules. The finding is "no effect in the safe range", not "no effect".
- **No eviction under load.** Held-out sessions never exceeded the cache capacity, so eviction under pressure was not observed. The disk-backed cache design makes RAM pressure unlikely to cause eviction, but this is inferred from source and measurements, not tested.
- **Compressor hysteresis** (pilot) and inference transients of about 4.5 GB available-memory drawdown for 8K cold requests (weight paging) shaped the safe levels. They are the main reasons OS metrics are noisy.
- **Dev-only finding not reproduced:** readings between requests gave SNR 5.7 for available memory on dev but 4.3 on held-out. I added this variant after dev and before the freeze (documented in the protocol), and it did not hold up.
- **Single device, single model, AC power only**, parallel 1, temperature 0, 128-token outputs. The Mac mini and battery runs are deferred. Battery behaviour may differ, but it was not tested.
- **Not measured:** GPU utilisation, temperature, power draw and RAM cache-hit rates. None are reported.
- **Dev power:** 4 dev blocks give a minimum sign-flip p of 0.125, so dev was useful only for estimates, not tests.

## Artifacts

| Item | Path |
|---|---|
| Protocol and freeze | `docs/P3R_PROTOCOL.md`, `datasets/p3r/MANIFEST.json` |
| Code | `src/adaptive_memory/runtime/resource_monitor.py`, `src/adaptive_memory/runtime/mem_workload.py`, `experiments/p3r/{prepare,run,analyze}.py`, `experiments/p3r/run_chain.sh` |
| Tests | `tests/unit/test_p3r_resources.py` (9), `tests/integration/test_p3r_allocator.py` (5) |
| Raw timestamped resource samples | `results/p3r/*/samples_*.jsonl.gz` (10 Hz, all runs including smoke and calibration) |
| Requests, trials, allocator events | `results/p3r/r4_{dev,heldout}/{raw,annotated,trials,alloc}_*.jsonl`, `results/p3r/r3_*/` |
| Analyses | `results/p3r/analysis_{dev,heldout}.json`, `results/p3r/frozen_resource_model.json` |
| Figures | `reports/figures/p3r/{pressure_vs_ttft,context_vs_footprint,recovery}_{dev,heldout}.png` |

LM Studio was restored to `qwen/qwen3-vl-8b`, context 8192, parallel 4, after the run. No allocator processes remain.
