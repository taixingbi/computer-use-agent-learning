# P4-B-V Phase 2: latency-drift diagnosis

**Date:** 2026-12-22. Two sessions on AC power:
- drift_s1: 11:01–11:42;
- drift_s2: 11:45–12:26.

These were the 6th and 7th sessions of the day, after five validation sessions. The P4-B slowdown appeared in the third consecutive session, so this setup reproduced at least that much accumulated load.

**Protocol:** `docs/P4BV_PROTOCOL.md` §Phase 2, frozen before data collection.
**Analysis:** `experiments/p4bv/analyze.py phase2` → `results/p4bv/phase2.json`.
**Figure:** `reports/figures/p4bv/drift_timeline.png`.

**Target:** the post hoc additive slowdown of cached revisits (+0.06 to +0.08 s, about +20–30% at these TTFTs) seen late in P4-B primary session 3 (`reports/P4B_primary.md` §5).

## 1. Design, as run

**Each cycle:**
1. A 45 s **history block**: THRASH (cold 8K prompts with fresh prefixes, causing heavy store writes and evictions), LIGHT (cached revisits of one 4K prefix), or IDLE (no requests).
2. A 60 s gap.
3. A **probe block**:
   - a warm-up request;
   - a persistent 4K prefix X;
   - a new 4K anchor, sent cold;
   - 4 cached revisits of the anchor;
   - a cold 2K prompt;
   - the end-of-block sentinel.
4. A 60 s gap.

**History order:** counterbalanced, reversed in the second session.

| Session | History order |
|---|---|
| drift_s1 | T L I I L T L T I I T |
| drift_s2 | L T I I T L T L I I L |

**Coverage:**
- 11 cycles per session, spanning 8.3 to 39.8 min of session time. The 42-minute cutoff stopped each session, as the protocol requires.
- This covers the window in which the P4-B slowdown appeared (after about 24 minutes).
- 511/511 requests were aligned with the server log.
- No stops; guards ran before every request; LM Studio was restored after each session.

## 2. Pre-registered outcome

Ratios are geometric means, with 95% bootstrap CIs.

| Measure | drift_s1 | drift_s2 |
|---|---|---|
| D-time (restore): cached anchor revisit TTFT, last third ÷ first third | 0.996 [0.986, 1.003] | 1.002 [0.993, 1.008] |
| D-time (compute): cold 4K prefill per 1K tokens | 1.002 [0.999, 1.004] | 0.999 [0.991, 1.007] |
| D-time (cold 2K) | 1.001 [0.998, 1.006] | 0.993 [0.970, 1.006] |
| D-time (sentinel ÷ cool baseline) | 1.002 [0.998, 1.008] | 0.998 [0.987, 1.007] |
| D-time (restore ÷ compute) | 0.994 [0.987, 1.001] | 1.003 [0.987, 1.017] |

| History measure (pooled) | Ratio |
|---|---|
| D-hist (restore): THRASH ÷ IDLE | 1.004 [0.997, 1.011] |
| D-hist (restore): LIGHT ÷ IDLE | 1.000 [0.995, 1.006] |
| D-hist (compute): THRASH ÷ IDLE | 1.004 [0.999, 1.009] |
| D-hist (compute): LIGHT ÷ IDLE | 1.002 [0.995, 1.011] |
| D-first: first anchor revisit ÷ later revisits | 1.004 [0.997, 1.009] |

**Conclusion by the pre-registered rule: drift controlled.** Every D-time(restore) CI and both D-hist(restore) CIs lie within [0.95, 1.05].

**The late-session slowdown was not reproduced:**
- Cached revisit TTFT stayed within 0.271–0.276 s in drift_s1 and 0.274–0.282 s in drift_s2 across the whole session.
- A +0.06 s shift would have been about +22%. That is far outside every CI above.
- No attribution was made: the protocol attributes only a reproduced drift or a reproduced history effect.

## 3. Secondary observations

These are descriptive; none of them enters the decision.

**1. Warm-up request (the first request after the 60 s idle gap).** It was slower after a THRASH or LIGHT history than after an IDLE one:

| Comparison | Ratio |
|---|---|
| THRASH ÷ IDLE | 1.072 [1.028, 1.116] |
| LIGHT ÷ IDLE | 1.061 [1.028, 1.090] |
| D-time(warm-up), drift_s1 | 1.052 [1.018, 1.111] |
| D-time(warm-up), drift_s2 | 0.979 [0.911, 1.052] |

- In absolute terms the effect is about +0.01 to +0.02 s on a TTFT of about 0.19–0.22 s.
- It affects only the first request after a gap. The cached revisits that follow show no history effect, and no first-revisit effect (D-first 1.004).
- The pre-registered drift and history rules do not cover the warm-up request, so this is reported, not tested.

**2. The persistent prefix X behaved as the cache model expects:**

| History before the probe | X still fully cached |
|---|---|
| THRASH | 0% (evicted, as designed) |
| LIGHT | 86% |
| IDLE | 100% |

When X was still cached, its TTFT did not differ with history: 0.278 s after LIGHT, 0.275 s after IDLE.

**3. Thermal and load indicators stayed flat:**
- OS thermal state was 0 in every cycle.
- Sentinel ÷ cool baseline stayed between 0.98 and 1.00.
- Maximum GPU in-use memory was 8,412 MB.
- Swap growth was 0 in both sessions.
- Hardware temperature and clocks were not measured (they need root). No claim about heat is made.

## 4. Phase 3 answer: can drift be controlled for scheduler comparisons?

**Yes, under the conditions tested.** These conditions are:
- end-of-block sentinel;
- 45 s blocks with 60 s gaps;
- sessions of at most 42–45 minutes;
- a single model;
- one request in flight;
- AC power with the lid open.

Under these conditions, cached-restore and cold-prefill latency stayed within ±1% from early to late in the session and across workload histories. This is the protocol's "drift controlled" outcome.

**Recommendations for a scheduler comparison** (not part of this protocol):
- keep counterbalanced ordering;
- treat the first request after an idle gap as a warm-up, and do not score it, because it carries a small history effect of about 6–7%.

## 5. What remains unexplained (limitation)

The P4-B session-3 slowdown has **no identified cause**:
- This study did not reproduce it under a duty cycle similar to P4-B's, with gaps, over the same time window, after more accumulated load in the day.
- That argues against a simple time-in-session or accumulated-history mechanism under these conditions.
- It does not rule out factors this design did not vary:
  - the P4-B cell mix (2K–8K, up to 8 sessions, background memory 0 vs 2 GiB);
  - outside system activity at that time;
  - a transient runtime state.

**We do not attribute it to heat.** P4-B's OS thermal state stayed 0, and here no slowdown appeared at all.

The P4-B finding stays as recorded in D11. It is a post hoc, unexplained, session-local slowdown that confounds P4-B's rep-2 latency classes. Its residency results are not affected.

## 6. Limitations

1. **Only two sessions, on one day, on one machine.** The 6th–7th-session position is a single realization.
2. **Small and short history blocks.** Each history block was 45 s. THRASH was about 9 cold 8K prompts with fresh prefixes; LIGHT was cached revisits of one 4K prefix. Longer sustained load, such as the P4-A soak with about 40% prefill slowdown over 30 minutes of near-continuous load, was outside this design's duty cycle and is not addressed here.
3. **Coarse restore timing.** The runtime does not report restore time. "Restore" is client-observed TTFT of a revisit the runtime reports as cached.
4. **GPU utilization** is as reported by the system sampler, without per-process attribution.
