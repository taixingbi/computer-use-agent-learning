# P4-D3 Phase C: controlled allocator-cache clearing

**Runs:** primary seeds 41, 42 and 43 (`results/p4d3/primary/alloc_s4{1,2,3}.json`). Each seed is one engine session of five policies on the same frozen trace (237, 244 and 226 requests) and co-tenant schedule.

**Analysis:**
- frozen: `experiments/p4d3/analyze_alloc.py` → `analysis.json`;
- descriptive, written after the freeze: `experiments/p4d3/analyze_blocks.py` → `blocks.json`.

This report covers the clearing mechanics and the no-pressure negative controls. The pressure results and gates are in `P4D3_pressure_results.md`.

## 1. Policies as run

| Policy | Rule | Clears (3 seeds) | Clears / min |
|---|---|---|---|
| A | No proactive clearing | 0 (+3 safety) | 0 |
| B | Every 5 s if cache ≥ 256 MiB | 89 (+3 safety) | 10.4 |
| C | P4-D2 detector ON → clear (≥ 256 MiB, 2 s cooldown) | **0** (+3 safety) | 0 |
| CS | Detector ON, pressure ≥ 2 or headroom < 6 GiB | 117 detector + 20 headroom (+3 safety) | 10.6 |
| L | `mx.set_cache_limit(1 GiB)`, no clears | 0 | 0 |

Safety clears are the harness's response to a guard trip. They are not policy actions.

## 2. What a clear reclaims

| | B | CS |
|---|---|---|
| Cache counter released, total | 110.8 GB | 182.0 GB |
| Median cache per clear | about 1.4 GB | about 0.4 GB |
| Footprint drop read immediately after the clear (ratio to cache, median) | 0.90 (slow clears 0.98; fast < 8 ms 0.12) | 0.18 (slow 0.82; fast 0.12) |
| **Footprint drop at the next 4 Hz sample (≤ 0.25 s; ratio, median [25th percentile])** | **0.93 [0.81]** | **0.88 [0.73]** |
| Clear duration P50 / max | 12.6 / 56 ms | 5.9 / 73 ms |

- **The release is OS-visible, but asynchronous.** For clears that took under 8 ms, the footprint read straight after `clear_cache()` had barely moved. By the next sample (≤ 0.25 s), it had fallen by about the cache size. The pre-registered K2 statistic uses the immediate read and still passed (0.88).
- The lagged measure is descriptive (added after the freeze). It is the better estimate of what the OS gets back.
- **My hypothesis for the mechanism** is deferred deallocation of Metal buffers. It is not verified.

## 3. Reclamation and reallocation cost

| Measure | Result |
|---|---|
| Reclamation latency | 4–15 ms per GB cleared; P50 6–13 ms per clear; max 73 ms |
| Reallocation: service time of the first request after a clear ÷ the same request under A | B: median 1.00, P90 1.05 (n = 19). CS: 1.00, P90 1.05 (n = 3) |
| Audit: 1,024-token prefill after a clear against warm | 0.915 against 0.917 s |

**Clearing has no measurable reallocation cost for this model and these prompt sizes.**

## 4. No-pressure negative controls (warm, neg_infer and cpu blocks)

### 4.1 Detector

- **The P4-D2 detector was never on in no-co-tenant time, for any policy:** 0.0 s detector-on.
- That held while our own MLX cache swung between 0 and 6.7 GB and our footprint between 8 and 14.4 GB.
- The detector's `external = used − own footprint` correctly excludes our own allocator growth. That is exactly why **C never fired**.

### 4.2 False clears (frozen definition: clears in no-co-tenant time, excluding 12 s after a release)

| Policy | False clears | No-co-tenant hours | Rate |
|---|---|---|---|
| C | 0 | 0.031 | 0 / h |
| CS | 8 (all headroom-triggered) | 0.067 | 120 / h |
| B | 34 (periodic) | 0.054 | 627 / h |

- CS's "false" clears answered real self-inflicted headroom loss. The frozen definition counts them anyway, and this report keeps that.

### 4.3 Latency and throughput on matched requests

The same request index served by both policies. Paired block bootstrap; all these matched requests fall in no-co-tenant time, before A tripped.

| Ratio (n = 53) | P50 TTFT [95% CI] | P95 TTFT [95% CI] | Throughput [95% CI] |
|---|---|---|---|
| C / A | 0.99 [0.96, 1.18] | 1.02 [0.96, 1.08] | 0.99 [0.97, 1.02] |
| CS / A | 0.96 [0.93, 1.18] | 1.01 [0.98, 1.07] | 0.98 [0.97, 1.00] |
| B / A (descriptive) | 1.01 [0.92, 1.25] | 1.01 [0.97, 1.11] | 1.00 [1.00, 1.01] |
| L / A (descriptive) | 1.04 [0.94, 1.34] | 1.01 [0.98, 1.07] | 0.99 [0.97, 1.01] |

Longer matched sets, between policies that survive past A (descriptive):

| Ratio | n | P95 TTFT [95% CI] | Throughput |
|---|---|---|---|
| B / L | 257 | 1.05 [0.99, 1.05] | 1.00 |
| CS / L | 418 | 1.02 [1.00, 1.10] | 1.00 |
| CS / B | 250 | 1.01 [0.98, 1.04] | 1.00 |

- **No policy regressed no-pressure latency or throughput beyond noise.**
- The one wide interval is L/A P50, with an upper bound of 1.34. It comes from 53 requests in the first minute.

### 4.4 Correctness

| Policy | Matched request pairs against other policies | Token mismatches | KV fingerprint checks around idle clears |
|---|---|---|---|
| A | 212 | 0 | — |
| B | 613 | 0 | 59 / 59 equal |
| C | 212 | 0 | — |
| CS | 774 | 0 | 64 / 64 equal |
| L | 781 | 0 | — |

## 5. Energy proxies

- **Process CPU per request:** 0.21–0.24 s for every policy.
- **OS-reported GPU utilisation (mean over each run, idle gaps included):** 63–74%.
- **Power and energy:** unavailable without root.
- **The clears themselves are not visible in CPU time.**
