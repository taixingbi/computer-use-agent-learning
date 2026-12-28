# P4-B design review: feasibility, predicted contention, risks and decisions

**Status:** 2026-12-21. Design only; **no P4-B request has been sent.**

**Protocol documents:** `docs/P4B_PROTOCOL.md`, `docs/P4B_MEASUREMENT_PLAN.md`.

**Sources for the numbers:**
- every number in §2–§3 comes from `experiments/p4b/feasibility.py` (output `results/p4b/feasibility.json`), which replays synthetic token sequences through the frozen P2-G estimator and makes no LLM requests;
- latency assumptions are the P4-A cool-machine figures:
  - cold prefill 0.13 s + 0.524 s per 1K tokens;
  - cache restore about 0.2–0.4 s;
  - decode 33 ms per token.

## 1. Summary

1. **The full required factorial is feasible but takes 5 experiment sessions** (about 3.4 hours including overhead) under the duty-cycle schedule. That is too much for one confirmatory pass, so I propose:
   - a **primary design**: ISO + RR + ZIPF × N {2, 4, 8} × L {2K, 4K, 8K}, 2 reps; **3 sessions, about 1.8 hours**;
   - a separate **exploratory set**: SEQ and BURST at 4K/8K, plus RR at N = 6 and 16; **4 sessions, about 2.5 hours**, run only after the primary review.
2. **The frozen estimator predicts a sharp capacity cliff inside the required levels:**
   - no contention at 2K, or at any length with 4 or fewer sessions;
   - **8K round-robin drops from full residency at N = 4 to zero at N = 6**;
   - 4K × 8 round-robin is borderline (predicted residency 0.85–0.94, depending on cell order);
   - BURST loses a third of its revisits once contended;
   - SEQ and ZIPF stay resident.
   This makes H1 a sharp, falsifiable test.
3. **8K contexts with 8 logical sessions are memory-safe** with one request in flight. Eight *concurrent* 8K requests are **not** shown to be safe, and are kept out of the primary design.
4. **The runtime does not expose eviction events.** It exposes per-request cached tokens and aggregate disk-store counters only. Eviction of a specific session's prefix can only be inferred, through the frozen estimator. The design treats it that way.

## 2. Request count and wall-clock time

| Design | Cells | Reps | Requests (incl. warm-ups and sentinels) | Blocks | Active request time | Measurement wall time (50 s on / 60 s off) | Experiment sessions (≤ 45 min, 7 min overhead each) | Total incl. overhead | Est. disk-store writes |
|---|---|---|---|---|---|---|---|---|---|
| Full required factorial (ISO + 4 patterns × N {2, 4, 8} × 3 L) | 39 | 2 | 1,576 | 92 | 79 min | 169 min | **5** | **204 min** | 123 GiB |
| **Primary** (ISO + RR, ZIPF) | 21 | 2 | 816 | 48 | 41 min | 87 min | **3** | **108 min** | 68 GiB |
| Exploratory (SEQ, BURST at 4K/8K; RR N = 6, 16 at 4K/8K) | 16 | 2 | 936 | 68 | 59 min | 125 min | **4** | **153 min** | 155 GiB |

**Does it fit the budget?**
- Each experiment session must stay at or under 45 minutes. The design can be split to meet that, so **all combinations are feasible**.
- They do not fit in one or two sessions. That is why the required factorial is split into a primary set and an exploratory set.

**Notes on the estimate:**
- Session overhead: model load, cool-start gate (≥ 120 s), 3 baseline sentinels, two idle baselines, restore.
- Wall time scales with cold work: the all-miss cells (8K RR at N ≥ 6) dominate.
- The thermal soak showed the 50/60 schedule flat for 32 minutes. Longer cold-heavy blocks may still raise the sentinel, which is why it is measured rather than assumed.

**Disk writes:**
- These are prompt-cache records written to the temporary store on the internal SSD. The thermal soak measured 60 GB in 31 minutes.
- 68–155 GiB per set is acceptable for a modern SSD, but not negligible. Recorded as a cost.

## 3. Predicted residency (frozen P2-G replay; revisits only)

| L | N | ISO | SEQ | RR | BURST | ZIPF |
|---|---|---|---|---|---|---|
| 2K | 1 | 1.00 | | | | |
| 2K | 2 / 4 / 8 | | 1.00 | 1.00 | 1.00 | 1.00 |
| 4K | 1 | 1.00 | | | | |
| 4K | 2 / 4 | | 1.00 | 1.00 | 1.00 | 1.00 |
| 4K | 6 *(expl.)* | | | 1.00 | | |
| 4K | 8 | | 1.00 | **0.85–0.94** (order-dependent, borderline) | **0.67** | 1.00 |
| 4K | 16 *(expl.)* | | | **0.00** | | |
| 8K | 1 | 1.00 | | | | |
| 8K | 2 / 4 | | 1.00 | 1.00 | 1.00 | 1.00 |
| 8K | 6 *(expl.)* | | | **0.00** | | |
| 8K | 8 | | 1.00 | **0.00** | **0.67** | 1.00 |
| 8K | 16 *(expl.)* | | | **0.00** | | |

**Predicted revisit TTFT (geometric mean):**
- resident: about 0.52 s (2K), 0.58 s (4K), 0.70 s (8K);
- all-miss: about 2.3 s (4K) and 4.4 s (8K), i.e. up to 6.3× ISO.

At these effect sizes, the primary contrasts are far outside the ±5% thermal noise.

**Why the cliff is sharp:**
- A first visit at 8K writes 31 chunks × 14 MiB ≈ 434 MiB of records. That is KV plus rotating records; only about 144 MiB, the KV chain plus the last 2 rotating records, is needed for a later restore.
- Under round-robin with LRU, once a round's writes exceed the 1,600 MiB budget, each session's records are the oldest when its turn comes. Every revisit then misses and rewrites, so residency collapses rather than degrading gradually.

**Caveats on the prediction:**
- It **depends on order near the cliff.** 4K × 8 RR gave 0.85, 0.92 or 0.94 in three different simulated orders, because sentinel writes and block boundaries fall differently. H1 therefore scores only cells whose predicted residency is outside [0.85, 0.95]. Predictions are recomputed by replaying the frozen estimator on the *actual* request sequence after the run; nothing is fitted.
- The estimator's budget (1,600 MiB) was **fitted** on P2-G dev data. The source-derived 1,792 MiB over-predicted survival near capacity. The cliff region is therefore exactly where the estimator is least certain; H2 tests it there.

## 4. Memory feasibility (8K, 8 sessions)

- **Logical sessions with one request in flight:**
  - Memory per request is that of a single 8K prefill. P4-A W1 measured a transient of ≤ about 1.6 GB at 8K, with pressure 1 and no swap.
  - Minimum available memory in the recent follow-ups was about 4.7–5.2 GB with Gemma 32K loaded.
  - That leaves about 3 GB of margin above the 2.6 GB allocator floor, and the dispatch guard enforces it.
  - Session prefixes live in the disk store (on SSD, capped at 1.75 GiB), not in process memory.
  - **Verdict: feasible**, under the existing guards and stopping rules.
- **Eight genuinely concurrent 8K requests:**
  - They would need a reload at parallel 8, and up to 8 simultaneous prefill transients (about 8 × 1.5 GB) against about 5 GB available.
  - **Not feasible without a memory calibration, and likely unsafe.** Excluded.
- **A concurrency sub-study (P4-B-C), if wanted:**
  - parallel 2 and 4 at 2K/4K only, after a load-and-transient calibration;
  - its own protocol and approval;
  - no estimator predictions, since P2-G was validated only at parallel 1.

## 5. Runtime evidence: eviction vs simple miss

Checked against the current server log:

| Available | Not available |
|---|---|
| Per-request `cached_tokens` / `uncached_tokens` | Per-record or per-session eviction events |
| Aggregate disk-store `used_mib`, `cap_mib`, `lifetime_evicted_mib`, `records` (at saves) | In-RAM KV-cache contents or size |
| Store lifetime = model load, temporary, cleaned at unload (a clean start per experiment session) | Hardware temperature or clock (no root) |

**How the protocol separates them:**
- A **simple miss** is a session's first visit (cold by construction) and is never counted as eviction.
- A **revisit shortfall** that the frozen estimator reproduces is counted as **capacity eviction (inferred)**.
- A shortfall it does not reproduce is an **unexplained miss**.
- The disk-store eviction counter is only corroboration: it also rises from stale records of earlier cells and from sentinel writes.

## 6. Risks

| Risk | Effect | Mitigation in the protocol |
|---|---|---|
| Estimator weakest near capacity | H2 may fail exactly at the cliff | H2 is a gate with a defined fallback (report unexplained misses); H1 excludes borderline cells |
| Sentinel writes (2K = 112 MiB of records per block) take cache capacity | Shifts the cliff slightly; it is part of the measured system | Included in the estimator replay; sentinel position and length fixed; cost reported |
| Order dependence near the threshold | Borderline cells can flip | Two reps in reversed orders; borderline cells reported, not scored |
| Thermal slowdown in cold-heavy cells | Inflates T in all-miss cells | Duty-cycle schedule; sentinel flag; sensitivity analyses S1/S2; R is a cache measure, unaffected |
| First-after-idle penalty | Inflates the first request per block | Absorbed by a ≤ 200-token warm-up (writes no chunk); first session request flagged (S3) |
| Runtime version change (LM Studio or MLX backend) | Cache behaviour may change | Runtime and backend versions recorded per experiment session; validation checks 3–5 pause the protocol if behaviour differs |
| ZIPF gives some sessions a single visit | Fewer revisits per cell | Fixed seed; revisit counts reported; ZIPF residency is a cell ratio |
| SSD writes of 68–155 GiB | Wear and disk activity | Recorded; temporary store cleaned at unload |
| A cell longer than the time left in an experiment session | A cut cell is unusable | No cell starts unless its estimated duration fits under 45 minutes; a hard stop at 50 minutes |

## 7. Decisions requiring approval

1. **Design split:** the primary set (ISO + RR + ZIPF; 21 cells; 3 experiment sessions) as confirmatory, and the exploratory set (SEQ, BURST, RR at N = 6/16) run only after the primary review. Or the full required factorial instead (5 sessions).
2. **Extra levels** N = 6 and N = 16, beyond the required 1, 2, 4, 8, to locate the predicted cliff (exploratory only).
3. **Dropping SEQ and BURST at 2K**, where the estimator predicts full residency and SEQ equals ISO by construction.
4. **Thresholds and gates:**
   - contended if R ≤ 0.90 (CI upper < 0.95) and T ≥ 1.25 (CI lower > 1.10);
   - not contended if R CI lower ≥ 0.95 and T CI upper ≤ 1.10;
   - gates G1, G2, H2 (≥ 95% estimator agreement) and H1 (≥ 90% class agreement on non-borderline cells).
5. **Thermal and idle controls:**
   - a ≤ 200-token warm-up, then a 2K cold sentinel per block;
   - the flag at > 5% over the cool baseline, with no automatic exclusion and sensitivity analyses S1–S3;
   - the 25% compromised-session rule.
6. **Request mix:** non-streamed `max_tokens = 1` session requests for TTFT and residency, with every 4th request streamed (`max_tokens = 64`) for E2E and TPOT.
7. **Time and conditions:**
   - 3 experiment sessions of ≤ 45 minutes for the primary set, each with a model load and a cool-start gate;
   - AC power, lid open, `caffeinate -d -i -s`;
   - sessions may run on different days.
8. **Concurrency** (P4-B-C) deferred to a separate protocol; 16K stays excluded under the 10,000-token cap.
9. **Implementation after approval:**
   - a P4-B runner, analysis and unit tests, reusing P4-A components;
   - a short smoke run checking the validation items in the measurement plan §5 (warm-up writes nothing; fresh store after load; sentinels cold);
   - then the first primary experiment session.

**No GO is claimed.** P4-B has not started; no controller or RL work exists.
