# P4-A follow-up 2: thermal soak (sustained load vs load with cooling gaps)

**Run:** 2026-12-21, 18:15–18:54, on AC power. Protocol fixed before the run: `docs/P4A_THERMAL_PROTOCOL.md`. Data: `results/p4a/thermal/`. Figures: `reports/figures/p4a/thermal_time.png`, `thermal_axes.png`.

**Scope:** development workload only (fixed synthetic 4,096-token prompts); no held-out data, gate or threshold was touched; no background allocator.

## 1. Summary

| Question | Pre-registered estimate | 95% CI (cluster bootstrap over blocks) | n | **Decision** |
|---|---|---|---|---|
| Q1: does prefill drift up under sustained load? | D1 = 1.044 per 30 min of wall time | [1.008, 1.083] | 120 probes, 24 blocks | **inconclusive** (point below the 5% threshold; CI excludes 1) |
| Q2a: B vs A at matched elapsed time | D2 = 0.974 | [0.952, 0.995] | 120 probes | **absent** (no practical effect; CI inside ±5%, though it excludes 1) |
| Q2b: recovery across a 60 s vs a 10 s gap | G = 0.983 | [0.960, 0.998] | 12 B, 11 A blocks | **absent** (same) |
| Q3: first-of-block slowdown | F = 1.049 | [1.026, 1.078] | 24 blocks | **inconclusive** (point just below the threshold; CI excludes 1) |

**Run health:**
- Completed, with no stopping rule triggered.
- 288/288 requests aligned with the server log; 0 errors, retries or skips; no exclusions (144/144 probes in the primary set).
- The display was never asleep (0 of 9,007 samples). Pressure stayed 1, swap growth 0, AC power throughout.
- The run started from a nominal thermal state (the cool-start gate waited its 120 s minimum).
- About 35 minutes from first to last request, within the 30–45-minute limit.

**Every request was a cold prefill:**
- server-reported cached tokens were 0 for all 288 requests;
- the frozen P2-G estimator predicted exactly that (288/288);
- the "per 1K uncached tokens" measure therefore equals the per-1K-token measure.

**The pre-registered rules do not support a sustained-drift or a cooling-gap effect at the 5% level.** The reason is visible in the data (§3): in this run the slowdown was not a gradual drift but one episode, which the linear and averaged estimators dilute. That episode is described post hoc below and is **not** used to change any decision.

## 2. What the run showed against each clock (pre-registered secondary, descriptive)

| Model of log probe s/1K tokens (positions 2–6) | Time coefficient | B vs A | R² | Residual SD |
|---|---|---|---|---|
| Elapsed wall time | ×1.044 per 30 min | 0.974 | 0.32 | 0.027 |
| Cumulative active inference time | ×1.127 per 30 active min | 0.975 | 0.35 | 0.026 |
| Both clocks | elapsed ×0.68, active ×3.04 per 30 min (collinear; not interpretable separately) | 0.980 | 0.44 | 0.024 |

Cumulative active time fits slightly better than wall time. Neither fits well, because the latency is flat most of the time and rises in one place.

- **Streams** (B vs A at matched elapsed time):
  - stream TTFT 0.968 [0.944, 0.991];
  - E2E 0.984 [0.964, 1.004];
  - TPOT 1.001 [0.995, 1.007].
- **By OS thermal state:** nominal 0.513 s per 1K tokens (n = 89); fair 0.539 (n = 31).
- **Thermal transitions** (minutes after the first request):
  - nominal → fair at 14.9; back to nominal at 16.8;
  - fair at 22.2; nominal at 28.0;
  - fair 28.8–29.5.

## 3. Post-hoc description: one slowdown episode, reversed by the next cooling gap

**Not pre-registered;** reported for interpretation only.

| Segment | Condition | Minutes | Cumulative active (min, at start) | Probes 2–6, geometric mean (s/1K) | First-of-block probes (s/1K) | Share "fair" |
|---|---|---|---|---|---|---|
| 0 | A | 0.0–2.5 | 0.0 | 0.512 | 0.523, 0.528, 0.530 | 0.00 |
| 1 | B | 3.6–7.8 | 1.5 | 0.513 | 0.520, 0.525, 0.527 | 0.00 |
| 2 | B | 8.9–13.1 | 3.1 | 0.514 | 0.521, 0.523, 0.523 | 0.00 |
| 3 | A | 13.3–15.9 | 4.6 | 0.516 | 0.531, 0.536, 0.534 | 0.39 |
| 4 | B | 17.0–21.2 | 6.1 | 0.513 | 0.524, 0.528, 0.524 | 0.00 |
| 5 | A | 21.4–24.0 | 7.7 | 0.518 | 0.528, 0.531, 0.533 | 0.67 |
| **6** | **A** | **24.2–26.9** | **9.2** | **0.563** (within-segment up to 0.598) | **0.707, 0.697, 0.680** | **1.00** |
| 7 | B | 28.0–32.2 | 10.9 | 0.514 | 0.529, 0.530, 0.529 | 0.06 |

**Observations:**
- **Flat for 22 minutes.** Latency stayed within ±1% (0.512–0.518) through five segments, including two continuous (A) segments and two spells of thermal state "fair".
- **One episode.** It came during the only stretch where two A segments ran back to back: segments 5–6, about 5.5 minutes at about 80% duty cycle. About 2.5 minutes in, prefill rose 10–17% above the cool level, and first-of-block probes rose 33–38%. The OS thermal state was "fair" for all of segment 6.
- **Fast reversal.** After the next 60 s gap (segment 7, condition B), the first probe was back at 0.529 and the rest at 0.509–0.517. The second probe of that block was 0.87× the last probe before the gap (the single low point in the recovery panel).
- **Prefill only.** Decode speed barely changed in segment 6: TPOT 33.7 ms vs 33.2–33.5 ms elsewhere (+1.5%), against +10% for prefill. Compute-bound prefill slowing while bandwidth-bound decode does not is what a reduced GPU clock would produce. It is still an inference: no clock or temperature was measured.
- **The "fair" state is not sufficient.** "Fair" also occurred in segments 3 and 5 without a slowdown, so the OS state is at most a coarse precursor.

**First-of-block, by state (descriptive):**
- In the cool state, first probes are consistently 2–3% slower than the rest of the block after both a 10 s gap (A, excluding segment 6, about 1.03) and a 60 s gap (B: 1.023 [1.019, 1.026]).
- In the hot episode they were about 23% slower (segment 6 block ratio 1.234).
- So the first-request-after-idle penalty exists independently of allocation and retrieval, is small when cool, and is amplified when hot. The bgcheck's 9–40% values were all recorded in a hot state.

**Comparison with the bgcheck run:**
- **Bgcheck:** about 90% duty cycle for 32 minutes; thermal state "fair" from minute 4.9 onwards; latency +40%.
- **Here:** mixed duty (A about 80%, B about 45%); "fair" in short spells; one episode of +10–17%.
- **Reading:** both runs are consistent with a load-dependent, threshold-like slowdown that sets in after several minutes of near-continuous inference and reverses within about a minute of idling. They are not consistent with a slow monotone drift that accumulates regardless of idle time. **This is consistent with the thermal hypothesis, but it is not confirmation.** The evidence for the onset/reversal pattern is a single episode in this run.

## 4. Do cache or resource signals explain it?

No.
- **Cache:**
  - every request was cold (0 cached tokens, P2-G exact on 288/288);
  - the prompt-cache disk store sat at its cap (1,788.7/1,792 MiB) and evicted 60.1 GB in 31.5 minutes at a steady rate;
  - the M1 residuals do not correlate with the eviction counter (r = 0.03).
- **Memory:**
  - LLM footprint flat (9,112 vs 9,115 MB by condition; 9,057–9,138 MB across 5-minute bins);
  - GPU driver allocation flat (9,744–9,807 MB);
  - minimum available memory about 4.8–5.2 GB;
  - pressure 1, swap growth 0, median page-ins 11–20 per request.
- **GPU utilisation:** 95–96% during requests in both conditions; idle baselines 0.3% and 0.1%.
- **Background:** about 8.3 GB footprint across about 425 readable user processes. Recorded, not controlled; no trend.

## 5. Answers to the five review questions

1. **Did sustained latency drift reproduce?** Not as a sustained drift. Pre-registered Q1 is **inconclusive** (+4.4% per 30 min [+0.8, +8.3]). Descriptively, a load-dependent slowdown of +10–17% reproduced once, during the longest near-continuous stretch.
2. **Did cooling gaps reduce or reverse it?** Under the pre-registered rules, **no practical effect** (Q2a 0.974 and Q2b 0.983: small, statistically non-zero, below the 5% threshold). Descriptively, the one episode reversed fully after a single 60 s gap. The 60 s-gap condition (B) stayed within ±1% of the cool level for the whole run, even right after the hot episode.
3. **Did the first-of-block slowdown reproduce?** Pre-registered Q3 is **inconclusive** (F = 1.049 [1.026, 1.078]). Descriptively: a small consistent penalty when cool (+2–3%), and a large one when hot (+23–38%), without an allocator, a new pipeline session or retrieval work.
4. **Do cache or resource signals explain the results?** No (§4).
5. **Can P4-B proceed with adequate control of thermal and time-order confounders?** See §6. Yes, with the controls listed there, and only after its protocol is written and approved. **No GO is claimed:** this soak had no pre-registered readiness gate.

## 6. P4-B readiness recommendation (for review; nothing started)

P4-B (multi-session KV-cache contention: 1, 2, 4, 8 sessions × 2K, 4K, 8K contexts) is runnable on this machine with the controls below. They follow directly from the two follow-ups.

1. **Duty-cycle-limited schedule.** Measurement blocks of about 50 s of work followed by a fixed **60 s idle gap.** This is the B condition here, which held cold prefill within ±1% for 32 minutes. Never run more than about 3 minutes of near-continuous inference. This roughly doubles wall-clock time; size the design to fit, and split it into separate sessions of at most 45 minutes, each with a cool-start gate.
2. **Interleaved, counterbalanced short blocks** of session-count × context cells (ABBA-type orders per repetition). Never one long block per condition.
3. **A sentinel probe in every block.** One fixed cold 4,096-token `max_tokens = 1` probe at position 2 (after the first request, which carries the first-after-idle penalty). Pre-register a rule that flags blocks whose sentinel exceeds the run's cool baseline by more than 5% as thermally affected. Analyse with and without them, and report both.
4. **Discard-or-model the first request after each gap.** Either treat it as warm-up, or measure it as its own outcome. Never pool it with steady-state requests.
5. **Covariates in every model:** elapsed time, cumulative active time, time since the previous request, block position, OS thermal state.
6. **Cache measurement as in this soak:**
   - server-log cached tokens;
   - the frozen P2-G estimator as the no-eviction expectation;
   - the disk-store eviction counter, read only after the run's own model load (it resets per model process).
   Cache-hit requests are analysed separately from cold-prefill requests.
7. **Unchanged limits:**
   - the 10,000-token dispatch cap stays, so the 8K context is the maximum and 16K is out;
   - one generation model;
   - no allocator unless P4-B's background arm is approved separately (bgcheck showed no latency effect at 2 GiB, so that arm is optional).
8. **Stopping rules:** those of this soak, plus a per-session failure-rate stop.

**Still open (not blocking):**
- the mechanism (clock vs something else) cannot be settled without privileged counters;
- the episode-level evidence is n = 1 in this run.

A P4-B protocol should treat thermal regime as a measured nuisance variable, not as an outcome.

## 7. Limitations

- One run, one machine (fanless MacBook Air M5, 24 GB), unknown ambient temperature, AC power at 100%; LM Studio MLX, Gemma 4 E4B at 32K, parallel 1; fixed 4,096-token synthetic prompts.
- The pre-registered linear and averaged estimators were designed for a gradual drift. The observed pattern was episodic, so the primary decisions have low sensitivity to it. That is a design limitation, reported rather than corrected after the fact.
- The ABBA BAAB order put the only two consecutive A segments at minutes 21–27. The episode's timing therefore coincides with both "most continuous load" and "late in the run", which this run cannot separate.
- No temperature, clock frequency or power measurements (no root). The OS thermal state has two observed levels and is not sufficient to predict the slowdown.
- Background user processes were recorded, not controlled.
