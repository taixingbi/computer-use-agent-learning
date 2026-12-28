# P4-A follow-up 2: thermal soak (sustained load vs load with cooling gaps)

**Status:** written 2026-12-21, before any soak data exist. Sections 3–6 are fixed before the full run; the smoke test checks plumbing only and is not analysed for evidence.

**Background:** `reports/P4A_bgcheck.md` §3 saw cold prefill slow from about 0.51 to about 0.71 s per 1K tokens over 30 minutes, under both memory conditions, together with a first-request-of-block slowdown. Thermal throttling is a hypothesis; this check tests it as far as unprivileged signals allow. It does not revisit the background-memory result.

## 1. Questions

- **Q1.** Does cold prefill latency drift upward under sustained inference?
- **Q2.** Does a cooling interval reduce or reverse the drift?
- **Q3.** Is the first-of-block slowdown reproduced without a background allocator, a new pipeline session or retrieval work?

## 2. Design

| Item | Value |
|---|---|
| Model | Gemma 4 E4B, 32K context, parallel 1, the Nomic embedder loaded and idle (Runner preflight). Unchanged throughout; no reload during the run. |
| Workload | A fixed synthetic prompt (the P4-A W1 filler, public synthetic corpus) cut to **4,096 tokens**, with a unique first line (`[request <nonce>]`), so no prefix is shared and every request is a cold prefill by construction. No retrieval and no memory pipeline. |
| Unit | (1) A non-streamed `max_tokens = 1` probe, which gives TTFT without stream holdback (P2-F rule); then (2) a streamed request with `max_tokens = 128` and its own nonce. The P4-A request windows are kept (1.05 s after each request). |
| Block | 6 units. **Each block is preceded by its condition's idle gap.** |
| A: continuous load | Gap before each block **10 s** (the bgcheck settle). Duty cycle about 80%. |
| B: load with cooling gaps | Gap before each block **60 s**. Duty cycle about 45%. |
| Segments | 8 segments of 3 blocks, in order **A B B A B A A B** (ABBA BAAB). Linear time trends cancel in the condition contrast, and each condition appears early and late. |
| Size | 24 blocks, 144 units, 288 requests (144 probes). Estimated 34 minutes, plus a 2-minute idle baseline at each end (about 38 minutes). Within the 30–45-minute limit, so no extension is needed. |
| Cool start | After model load, idle until the OS thermal state is nominal (0), for at least 120 s and at most 10 minutes. If it is still not nominal after 10 minutes, start anyway and flag it. |
| Conditions | `caffeinate -d -i -s`; display state logged at 4 Hz; AC power required; no background allocator; other user processes recorded by the sampler (footprint, CPU), not controlled. |
| Monitoring | P4-A `ObservabilitySampler` at 4 Hz (memory, GPU utilisation and allocation, thermal state, display, power, disk I/O). The server log supplies cached tokens per request and the prompt-cache disk-store line (used, cap, lifetime evicted, records). |

**Why this design.** The 60 s gap reduces duty cycle, so condition B does less work per minute. The analysis therefore reports every effect against three clocks: elapsed wall time, cumulative active inference time (the sum of in-flight request durations before the request) and time since the previous request. Gaps exist in both conditions (10 vs 60 s), so a first-of-block effect can be compared across two idle lengths.

## 3. Per-request record

- Request ID (nonce), block ID, condition, segment, block index, position in block, kind (probe / stream).
- Elapsed time since the first request; cumulative active inference time; time since the previous request ended.
- Prompt tokens (server and local); cached tokens from the server log (`rt_cached`); uncached tokens.
- The P2-G `RecordLRUEstimator` prediction, replayed over all requests in order.
- **Prefill seconds per 1K uncached tokens** (probes); TTFT; E2E; TPOT (stream).
- From the samples inside the request window:
  - LLM footprint, GPU driver allocation and in-use memory, GPU device utilisation;
  - thermal state (max), available memory (min), swap used, page-ins;
  - display state, power source.
- From the server log: the prompt-cache disk store's lifetime-evicted counter at the nearest line before the request.

## 4. Primary metrics, thresholds and decision rules

**Analysis set:** probes without an error, with server-reported `rt_cached` < 256, aligned with the server log. **Primary outcome:** y = log(probe seconds per 1K uncached tokens). All CIs are 95% percentile intervals from a **cluster bootstrap over blocks** (24 clusters, 5,000 resamples, seed 1). The practical threshold is 5% for every question. For Q2b and Q3, whose statistic is one value per block, the bootstrap resamples those per-block values (Q2b stratified by condition); for M1 it resamples whole blocks of probes.

**Model M1** (fitted on non-first-of-block probes, positions 2–6): y = a + b_B·[condition B] + b_t·(elapsed minutes).

| Question | Estimate | "Present" | "Absent" | Otherwise |
|---|---|---|---|---|
| **Q1 drift** | D1 = exp(30·b_t), the change per 30 minutes of wall time | D1 ≥ 1.05 and CI lower > 1.00 | CI inside [0.95, 1.05] | inconclusive |
| **Q2a cooling level** | D2 = exp(b_B), B vs A at matched elapsed time | D2 ≤ 0.95 and CI upper < 1.00 ("cooling reduces latency") | CI inside [0.95, 1.05] | inconclusive |
| **Q2b recovery across the gap** | per block k > 1: r = probe at position 2 of block k / last probe of block k−1; G = geometric mean of r for B blocks ÷ the same for A blocks | G ≤ 0.95 and CI upper < 1.00 ("a 60 s gap reverses drift more than a 10 s gap") | CI inside [0.95, 1.05] | inconclusive |
| **Q3 first-of-block** | per block: f = first probe / geometric mean of probes 2–6 in that block; F = geometric mean of f, reported for A, B and both | F(both) ≥ 1.05 and CI lower > 1.00 ("reproduced") | CI inside [0.95, 1.05] | inconclusive |

**Interpretation limits (fixed in advance):**
- Q2 support for cooling is consistent with the thermal hypothesis. It does not prove hardware throttling: temperature and clock frequency are not measured.
- The OS thermal state is reported but never treated as confirmation.

**Secondary (descriptive, no decision):**
- M1 refitted with cumulative active minutes in place of elapsed minutes, and with both. Compare R² and residual SD.
- Latency by OS thermal state, and the time of each thermal transition.
- First-of-block ratio by gap length, segment and condition-switch vs same-condition blocks.
- Stream TTFT, E2E and TPOT ratios B/A at matched elapsed time.
- The disk-store eviction rate over time, and its correlation with the M1 residuals.
- P2-G estimator agreement with `rt_cached`.
- Memory, GPU and background signals over time.

## 5. Exclusions (applied in this order, all counted)

1. Requests with an error or a dispatch-guard skip.
2. Requests not aligned with the server log, or with a server/local prompt-token mismatch.
3. Requests with `rt_cached` ≥ 256: not cold, so they are reported separately and never pooled with cold prefill.
4. Requests during which the display was asleep, or the power source was not AC: flagged and reported; excluded from the primary set only if they amount to fewer than 5% of probes, otherwise the run is invalid.

No other exclusion, outlier trimming or re-run is allowed.

## 6. Stopping rules (enforced by the script)

| Condition | Action |
|---|---|
| Runner SafetyGuard (critical memory pressure, swap growth, power-source change, battery policy) | Abort (existing) |
| OS thermal state "critical" (3) at any check, or "serious" (2) on two consecutive unit checks | Abort |
| Swap used rising more than 512 MB above the start | Abort |
| 3 request errors | Abort |
| Elapsed time over 50 minutes | Abort; analyse what exists and report the run as incomplete |
| A system sleep detected during a request (existing Runner check) | Abort |

An aborted run is reported as aborted and not extended or repeated without review.

## 7. Safety

- No background allocator, no memory stress and no deliberate swap.
- One generation model; prompts of 4,096 tokens (under the frozen 10,000-token dispatch cap).
- No root; no temperature, clock or `powermetrics` access.
- LM Studio is restored to qwen/qwen3-vl-8b (8192 context, parallel 4) at the end.
