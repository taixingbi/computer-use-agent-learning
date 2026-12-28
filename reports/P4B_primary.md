# P4-B primary experiment: multi-session prefix-cache contention

**Run:** 2026-12-21, 22:08–23:46, three experiment sessions.
- **Protocol:** `docs/P4B_PROTOCOL.md` with Amendments 1–3; the end-of-block sentinel was adopted per Amendment 3 §5.
- **Authorization:** the user's overnight authorization of 2026-12-21. Its conditions were all met: sentinel check not material, guards verified, protocol valid as a falsification test (D10).
- **Outputs:** `results/p4b/primary_s{1,2,3}/`, `results/p4b/primary_analysis.json` (pre-registered), `results/p4b/primary_posthoc.json` (post hoc, descriptive), `reports/figures/p4b/primary_cells.png`.

## Summary

| Item | Outcome |
|---|---|
| Sentinel validation (end-of-block, Amendment 3) | **PASS** (not material; `reports/P4B_sentinel_cb.md`) |
| **G1 integrity** | **PASS:** 826/826 requests aligned; 0 errors; no stopping rule; in-flight never > 1; 3/3 sessions complete, all 42 planned cell runs verified and checkpointed, none skipped |
| **G2 no pressure confound** | **PASS** in every cell: pressure ≤ 1, swap growth 0 MB, no dispatch-guard waits or skips |
| **H2 estimator validity** | **FAIL:** chunk-level agreement 0.932 overall; 2K 1.000, **4K 0.800**, 8K 0.996 (criterion ≥ 0.95 overall and at each L) |
| **H1 capacity** | **NOT SUPPORTED:** class agreement 12/18 = 0.667 (criterion ≥ 0.90); no borderline cells |
| Cache capacity cliff | **8K × 8 RR only:** R = 0.00, T = 13.3. Every other primary cell is fully resident (R = 1.00), including 4K × 8 RR and 8K × 8 ZIPF |
| Thermal | Flagged blocks 19%, 17%, 19% (no session compromised; threshold 25%). OS thermal state 0 throughout. S1 changes the class of 3 cells |
| Safety | All guards active and invoked before every request (826/826). No safety event. LM Studio restored after each session: qwen/qwen3-vl-8b, 8192, parallel 4 |

**Request counts.** The session-request design is as approved: 720 session requests (21 cells × 2 reps). The "816" in the approval was the design-time total, 720 plus 96 estimated warm-up/sentinel requests. The actual total is 826: 720 session requests, 88 block warm-ups and end-of-block sentinels (44 blocks), and 18 cool-baseline requests. All 826 are included in G1.

## 1. Cache residency and TTFT by session count and context length

R = Σ server-reported cached / Σ expected reusable over revisits (both reps; 95% cluster-bootstrap CIs, 5,000 resamples, seed 1). T = revisit TTFT ÷ ISO at the same L. In every cell except 8K × 8 RR, the R CI is [1.00, 1.00].

| L | N | Pattern | R obs | T obs [CI] | Observed class | R pred | Predicted class | S1 class | S3 class |
|---|---|---|---|---|---|---|---|---|---|
| 2K | 2 | RR | 1.00 | 0.894 [0.792, 1.011] | not contended | 1.00 | not contended | not contended | not contended |
| 2K | 4 | RR | 1.00 | 1.028 [0.834, 1.226] | **partial** | 1.00 | not contended | (no unflagged revisits) | partial |
| 2K | 8 | RR | 1.00 | 0.894 [0.793, 1.008] | not contended | 1.00 | not contended | not contended | not contended |
| 2K | 2 | ZIPF | 1.00 | 0.964 [0.784, 1.186] | **partial** | 1.00 | not contended | not contended | partial |
| 2K | 4 | ZIPF | 1.00 | 0.894 [0.792, 1.008] | not contended | 1.00 | not contended | not contended | not contended |
| 2K | 8 | ZIPF | 1.00 | 0.894 [0.794, 1.008] | not contended | 1.00 | not contended | not contended | not contended |
| 4K | 2 | RR | 1.00 | 0.998 [0.992, 1.004] | not contended | 1.00 | not contended | not contended | not contended |
| 4K | 4 | RR | 1.00 | 1.110 [1.029, 1.201] | **partial** | 1.00 | not contended | partial | partial |
| 4K | 8 | RR | 1.00 | 1.097 [1.042, 1.156] | **partial** | **0.00** | **contended** | not contended | partial |
| 4K | 2 | ZIPF | 1.00 | 0.999 [0.992, 1.010] | not contended | 1.00 | not contended | not contended | not contended |
| 4K | 4 | ZIPF | 1.00 | 0.996 [0.988, 1.005] | not contended | 1.00 | not contended | not contended | not contended |
| 4K | 8 | ZIPF | 1.00 | 0.996 [0.989, 1.004] | not contended | 1.00 | not contended | not contended | not contended |
| 8K | 2 | RR | 1.00 | 1.118 [1.022, 1.222] | **partial** | 1.00 | not contended | partial | partial |
| 8K | 4 | RR | 1.00 | 1.011 [0.998, 1.025] | not contended | 0.958 | **partial** | not contended | not contended |
| 8K | 8 | RR | **0.00** | **13.34 [13.24, 13.44]** | **contended** | 0.00 | contended | contended | contended |
| 8K | 2 | ZIPF | 1.00 | 1.001 [0.990, 1.011] | not contended | 1.00 | not contended | not contended | not contended |
| 8K | 4 | ZIPF | 1.00 | 1.008 [0.995, 1.020] | not contended | 1.00 | not contended | not contended | not contended |
| 8K | 8 | ZIPF | 1.00 | 1.009 [0.997, 1.024] | not contended | 1.00 | not contended | not contended | not contended |

**ISO revisit TTFT (geometric mean):**

| L | Rep 1 | Rep 2 |
|---|---|---|
| 2K | 0.254 s | 0.321 s |
| 4K | 0.275 s | 0.277 s |
| 8K | 0.318 s | 0.314 s |

**Contention point N\*(L, pattern):**

| | RR | ZIPF |
|---|---|---|
| 2K | none up to N = 8 | none up to N = 8 |
| 4K | none up to N = 8 | none up to N = 8 |
| 8K | **N\* = 8** (monotone above: trivially, as 8 is the largest primary N) | none up to N = 8 |

**Fairness (Jain index over sessions, per cell × rep):** 0.987–1.000 everywhere. In the contended cell every session loses equally (R = 0 for all), so it is fair as well.

**Descriptive:**
- First-visit cold TTFT: 2K 1.09 s, 4K 2.10 s, 8K 4.19 s.
- Streamed E2E (64 tokens): 2.53, 2.59, 3.02 s.
- Disk store at its 1,792 MiB cap in every session. Lifetime evicted: 26.7, 19.7, 26.9 GiB per session.

## 2. The capacity cliff

- **All or nothing.** The only contended primary cell, 8K × 8 RR, loses everything: R = 0.00 in both reps, and every revisit is a full 8K prefill (4.2 s against 0.32 s). Every other cell keeps everything (R = 1.00).
- **Pattern matters.** With the same 8 sessions at 8K, ZIPF stays fully resident (R = 1.00, T = 1.009). RR's cyclic order always revisits the least recently used session. ZIPF's skewed order keeps the hot sessions in the cache.
- **Where the cliff sits.** Combined with development data (not primary evidence), the 8K RR cliff lies between N = 4 (resident) and N = 6 (total loss, sentinel check). 4K × 8 RR is still resident.
- **Matches the runtime's budget, not the frozen one.** This agrees with the runtime-reported 1,792 MiB store. The frozen estimator's 1,600 MiB budget does not fit (see §4).

## 3. Gates and hypotheses

### G1 integrity: PASS

| Session | Requests aligned | Planned cell runs verified | Stops | `Runner.checks()` calls |
|---|---|---|---|---|
| s1 | 302 / 302 | 17 / 17 | 0 | 302 |
| s2 | 222 / 222 | 8 / 8 | 0 | 222 |
| s3 | 302 / 302 | 17 / 17 | 0 | 302 |

- Session durations 34, 27, 35 minutes (hard cap 45).
- Exclusions (§8): 0 errors or skips; 0 unaligned or token-mismatched; 0 requests with the display asleep or off AC.

### G2 no pressure confound: PASS

In every cell, including the contended one: memory pressure ≤ 1, swap growth 0 MB, 0 dispatch-guard waits.

### H2 estimator validity: FAIL

| | Overall | 2K | 4K | 8K |
|---|---|---|---|---|
| Chunk-level agreement (H2) | **0.932** | 1.000 | **0.800** | 0.996 |
| Exact-token agreement | 0.903 | 0.983 | 0.775 | 0.950 |

- n = 720 session requests.
- **Errors go one way:** 0 unexplained shortfalls (observed < predicted); 70 unexpected hits (observed > predicted). The frozen estimator never over-predicted residency.
- **Where the 4K errors are:** entirely in 4K × 8 RR, where it predicted eviction and the runtime kept everything. This was projected before the run (`reports/P4B_estimator_diagnostic.md`: "4K agreement about 0.80 and overall about 0.93").
- **Consequence (protocol §6):** shortfalls cannot be attributed to capacity eviction by this model, and H1 is reported on observed classes. There were no shortfalls to attribute.

### H1 capacity: NOT SUPPORTED (0.667)

The six disagreements fall into two groups:

**(a) The capacity model is wrong (2 cells).**
- **4K × 8 RR:** predicted contended (R 0.00), observed R = 1.00. The fitted budget is too small (estimator diagnostic).
- **8K × 4 RR:** predicted R 0.958 (one request), so predicted T = 1.107 and class partial. Observed fully resident, not contended.

**(b) Observed latency, not residency (4 cells: 2K × 4 RR, 2K × 2 ZIPF, 4K × 4 RR, 8K × 2 RR).**
- These cells have R = 1.00, as predicted. They are "partial" because T or its CI crosses 1.10, or 0.95–1.10 for the T CI.
- See §5: the rep-2 halves of these cells all ran late in session 3, during an unexplained slowdown.
- For 2K, the ISO denominator has only two clusters, one fast and one slow, which makes the T CIs wide ([0.79, 1.23]).

**Post hoc** (descriptive, not a re-scoring of H1): comparing residency alone (bands ≥ 0.95 / 0.90–0.95 / ≤ 0.90), observed and predicted agree in **17/18** non-ISO cells. The one disagreement is 4K × 8 RR. H1 as pre-registered remains **not supported**. Its §5 class rule deliberately combines residency and latency, and the latency part did not behave like residency.

## 4. Thermal sensitivity

| Session | Flagged blocks | Share | Cool baseline (s/1K) | Compromised? |
|---|---|---|---|---|
| s1 | 3 / 16 | 19% | 0.519 | no |
| s2 | 2 / 12 | 17% | 0.527 | no |
| s3 | 3 / 16 | 19% | 0.526 | no |

- **OS thermal state** was 0 (nominal) in every sample.
- **S1** (flagged blocks excluded) changes the class of **3 cells**, marked thermally sensitive:
  - 4K × 8 RR: partial → not contended;
  - 2K × 2 ZIPF: partial → not contended;
  - 2K × 4 RR: its revisits all fall in flagged blocks.
- **S3** (first request per block dropped from T) changes no class.
- **Sensitivity model** (log revisit TTFT, n = 390, 144 session clusters, cluster-robust SE):

| Predictor | Coefficient | SE | Reading |
|---|---|---|---|
| Uncached tokens (per 1K) | +0.355 | 0.002 | Prefill cost dominates TTFT |
| Cached tokens (per 1K) | +0.034 | 0.003 | Restores are cheap but not free |
| **Block sentinel ratio** | **+0.99** | **0.30** | A block 5% hotter by its sentinel has about 5% slower revisits |
| First request in block | −0.026 | 0.011 | Slightly faster |
| Elapsed time, cumulative active time, time since previous request, cache used | — | — | Not distinguishable from 0 |

## 5. Order sensitivity and the late session-3 slowdown (post hoc, descriptive)

The plan ran rep 1 in shuffled order (sessions 1–2) and rep 2 in reverse order (sessions 2–3).

| | Value |
|---|---|
| Rep 1 (session 1): T against same-rep ISO, every cell except 8K × 8 RR | **0.99–1.02** |
| Rep 2: cells run in session 3 after about 24 minutes, every L | revisit TTFT up by +0.06 to +0.08 s |

Rep 2 cells affected late in session 3:

| Cell | Revisit TTFT | T (same-rep ISO) |
|---|---|---|
| 4K × 8 RR | 0.330 s | 1.19 |
| 4K × 4 RR | 0.338 s | 1.22 |
| 8K × 2 RR | 0.385 s | 1.23 |
| 2K × 4 RR | 0.338 s | 1.05 |
| ISO 2K | 0.321 s | — |

Earlier in session 3, revisits ran at 0.254–0.318 s, the same as session 1.

**What the slowdown looks like:**
- It is additive (about the same in seconds at 2K, 4K and 8K), so it affects restores, not prefill.
- It is larger than the block sentinels in that window, which read 1.03–1.07.
- The OS thermal state stayed 0.
- Session 1 ran its comparable cells at the same elapsed times without it.

**Cause: unknown.** Candidates (none tested):
- a background system process;
- a gradual state change in the runtime's cache store late in a long session;
- mild heat not visible in the OS thermal state.

**Consequence:** the four latency-driven "partial" classes and the "partial" class of 4K × 8 RR are confounded with time in session 3. Residency (R) is unaffected.

## 6. Failures and limitations

1. **H2 failed and H1 was not supported, as pre-registered.** The estimator failure was foreseeable from development data and is reported, not reinterpreted. Nothing was refitted and no threshold changed.
2. **Two reps per cell; the ISO denominators have two clusters each.** T CIs at 2K are wide, and one slow ISO run (2K rep 2) moves T for every 2K cell.
3. **Time in session is confounded with rep:** rep 2 ran late in session 3. The late slowdown is unexplained.
4. **The cache tier and per-record evictions are not exposed by the runtime.** Residency is measured; the mechanism is not.
5. **One machine, one runtime build** (CLI commit recorded in `runtime.json`), one model (Gemma 4 E4B, 32K, parallel 1). Results do not transfer automatically.
6. **The end-of-block sentinel has a small measured carry-over** (Λ_carry 1.018 [1.002, 1.033] in development).
7. **Design-time errors (disclosed in D10):** the feasibility study omitted chat-template tokens, so 4K × 8 RR was expected to be borderline but was scored. The smoke and in-block sentinel runs lacked `Runner.checks()` (fixed before this run).
8. **Not run:** exploratory cells (N = 6/16, SEQ, BURST), 16K, concurrency, Adaptive Controller and RL, as instructed.

## 7. Recommendations (for review; nothing started)

1. **Capacity-model validation (P4-B-V, proposed in the estimator diagnostic).** Use fresh data around the cliff (4K × N 6–9, 8K × N 3–5, 2K × N 12–14). Compare two pre-specified candidates: the frozen 1,600 MiB and the runtime-reported 1,792 MiB. Include RR and ZIPF, with a reset before each cell run.
2. **Separate residency from latency in future classification.** Residency was clean and decisive (R = 1.00 or 0.00). Latency-based classes were dominated by session-level drift of about ±20%. A future protocol could classify contention on R, and treat T as its cost, measured against an ISO run interleaved within each block window. This is a new pre-registration, not a reinterpretation of this one.
3. **Diagnose the late-session slowdown.** Repeat the session-3 order on fresh IDs with per-request system sampling (CPU from other processes, SSD activity) before attributing it to thermal or runtime state.
4. **For P4-C/D design:**
   - On this runtime, contention is a sharp cliff set by the 1,792 MiB store and the access pattern: RR at 8K with N ≥ 6 to 8 loses everything; ZIPF at the same load does not.
   - A cache-aware scheduler would gain most by avoiding cyclic access to more sessions than fit, not from fine-grained residency prediction.
