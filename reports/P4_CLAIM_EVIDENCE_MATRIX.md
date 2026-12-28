# P4 claim–evidence matrix (P4-B → P4-D6)

**Date:** 2026-12-25, after P4-D6 (D23).

**Inputs:**
- decisions D5–D23 (`docs/RESEARCH_DECISIONS.md`);
- the phase final-decision reports;
- `reports/P4D6_final_decision.md`.

No new experiment was run for this matrix. Every number below is taken from a frozen analysis or a committed report. Where a number is descriptive or post hoc, it is labelled as such.

**Scope symbols.**
- **G**: gemma-4-E4B 4-bit (KV-shared, sliding window, 16 KiB/token).
- **Q**: Qwen3-VL-8B 4-bit (full attention, 144 KiB/token).
- **M**: MacBook Air M5 24 GB, fanless.
- **X**: MLX 0.32.5, in-process harness with the LM Studio engine's libraries, not the LM Studio server.
- **LS**: LM Studio server path (P4-A → P4-C1-V).

**Qwen column** gives the frozen P4-D6 §7.1 verdict, then my reading in brackets where it differs.

**Defensible?** means: can the sentence in the Claim column appear in the paper as written?
- *Yes*: as written.
- *Scoped*: only with the stated scope.
- *Negative only*: as a result about the specific designs tested, never as a general impossibility.
- *No*: not as a claim.

## 1. Predictive memory control

| ID | Claim | Supporting | Contradictory / weakening | Scope | Intervals and limits | Qwen | Defensible? |
|---|---|---|---|---|---|---|---|
| P1 | Revisit prediction on public multi-turn traces is statistically better than recency, but too weak to drive KV decisions | P4-D0 B: PR-AUC 0.142 vs 0.106 (best baseline), every paired CI > 0. P4-D1 B (61 holdout devices): cost-aware policy beats reactive-only by 0.8–0.9% of net cost (gate ≥ 3%); ROC-AUC ≤ 0.64; offload precision 18–19% vs 83% for the oracle | P4-D0 found a statistically significant gain, so "no signal" is false. The oracle shows 6–34% lower net cost, so better prediction *would* pay | Public Mooncake traces, sessions packed onto synthetic devices; G for the controller trace | P4-D0 CIs all above 0. The P4-D1 gate is a simulation result. Personal-device traces were never collected | not tested | *Negative only:* "the predictors tested did not provide decision value". Report the oracle headroom |
| P2 | Present-contention detection works on the prompt-cache server; forecasting does not | P4-C1-V: HL256 holdout precision 1.00, recall 1.00 for *present* contention | Forecast (Yf) precision 0.19 | LS | 5 holdout traces | not tested | *Scoped:* detection yes, forecasting no |

## 2. Memory-pressure detection

| ID | Claim | Supporting | Contradictory / weakening | Scope | Intervals and limits | Qwen | Defensible? |
|---|---|---|---|---|---|---|---|
| D1 | Raw OS memory signals are not specific under MLX inference: our own memory moves between wired and anonymous pages (footprint ±1.5 GB) | P4-D1 D/E: background drift of ≤ 586 MB caused sheds; signal SD ≈ 0.7 GB pinned the budget at its floor 55–68% of the time. P4-D2: the P4-D1 rule made 139 false triggers. Kernel pressure-level recall 0.001 | — | M, X, G | Holdout negatives: 0.31 h | not tested | *Yes* (methodology) |
| D2 | A sustained, median-filtered external-rise detector separates real co-tenant pressure from inference noise | P4-D2 B holdout: 0 false triggers (95% upper bound 9.8/h), 18/18 events detected, median latency 2.0 s | Only 18 events, all from a synthetic co-tenant | M, X, G | Small event count; 0.31 h of negatives | not re-tested; frozen detector reused | *Scoped* |
| D3 | External-pressure detection cannot see self-inflicted growth, whether allocator cache or KV | P4-D3: detector-triggered clearing tripped 3/3, **identical** to the default; the detector never fired. P4-D6 D: D2R's detector was never ON before KV growth ended the run (3/3) | — | G (allocator), Q (KV) | 3 + 3 seeds | **replicates, and extends to KV** | *Yes*, as a structural result: an outside-in signal cannot see an inside-out threat |

## 3. Reactive KV management

| ID | Claim | Supporting | Contradictory / weakening | Scope | Intervals and limits | Qwen | Defensible? |
|---|---|---|---|---|---|---|---|
| R1 | Reactive, pressure-driven KV control did not beat a fixed KV budget | P4-D2 C/E: P95 vs FIXED 1.35 [1.01, 1.68] (worse); writes 0.87 [0.72, 1.03]. P4-D5: Phase D not entered (no residual cost to recover). P4-D6 D: D2R NO-GO (stopped at 25–70 s, 3–7 requests served) | P4-D0 D: REACT/LRU P95 0.664 (a gain, but against LRU recompute, not against a fixed offload budget) | G, Q; M, X | 3 seeds per phase; P4-D2 detector frozen | **replicates (coded C3)** | *Negative only:* "the reactive controllers tested". Not "no adaptive controller can help" |
| R2 | Recompute-based KV eviction is worse than offload: slower and *lower* memory minima, because re-prefill brings the largest transient | P4-D5 C: OFF512/LRU512 P95 0.20 [0.05, 0.49]; CAP6/LRU512 lowered minimum headroom; LRU512 max wait 75–80 s. P4-D6 C: P95 0.47 [0.32, 0.76], miss 0.35×. P4-D2: LRU's recompute-driven cache growth caused +806 MB swap | — | G, Q | P95 CIs exclude 1 on both models | **replicates** (latency part of C5) | *Yes* |
| R3 | With the allocator bounded, live KV is not a material memory risk (C4) | G: P4-D5 live KV ≤ 0.99 GB at every headroom minimum; Phase E trips at 190–442 MB of KV | **Q: P4-D6 live KV 1.4–2.6 GB with 3–5 states; KV growth alone stopped 5 of 9 unbounded runs; Phase E WR UNB stopped with 1.74 GB** | G only | G: one near-miss at 987 MB of the 1,024 MB bar | **reverses** | *Scoped to G* (KV-shared / sliding-window). Must be presented together with the Q reversal |
| R4 | A static KV budget with verified offload is sufficient | G: OFF512 the only policy with 0 trips and margin met in 3/3 (static CONDITIONAL GO) | G: OFF512 tripped once in Phase E (WL, 12K-token prefill). **Q: no static policy passed (static NO-GO);** OFF512 completed 1/3 D seeds and WR | G only | G P95 vs UNB 1.68 [0.58, 2.43], non-inferiority not shown | **does not transfer** (static NO-GO) | *Scoped to G*, with the WL exception. On Q: "necessary but not sufficient" |

## 4. Static MLX allocator bounding

| ID | Claim | Supporting | Contradictory / weakening | Scope | Intervals and limits | Qwen | Defensible? |
|---|---|---|---|---|---|---|---|
| A1 | MLX's default allocator keeps freed buffers in a pool that the OS does not reclaim (≈ 650 MB per new-size prefill). It is the dominant self-inflicted risk | P4-D3 A/B: cache to 10.7 GB; K4 growth 640–670 MB per prefill; unchanged under co-tenants. P4-D4: default tripped 4/4 within 34 s with no co-tenant. **P4-D6 W1: Q default cache 3.0–3.6 GB within 15–38 s with no co-tenant** | — | G, Q; X | Source-level audit of MLX 0.32.5 semantics | **replicates** (in growth and bound) | *Yes*, for MLX 0.32.5 |
| A2 | `set_cache_limit(L ≤ 1 GiB)` before load bounds the cache to L plus one buffer (C2a) | P4-D4 E1a/E1b for 256 MiB–2 GiB. P4-D6: C512 at about 513 MB, E1a/E1b pass | — | G, Q; X | — | **replicates** | *Yes* |
| A3 | With that bound, the workload survives real co-tenants ≤ 2 GiB at no measurable latency, throughput or correctness cost (C2b) | P4-D4: 0/12 trips (L ≤ 1 GiB) vs 4/4 default; matched P95 1.014 [0.897, 1.069], throughput 1.011 [1.004, 1.017]; 0 mismatches in 6,304 comparisons | P4-D4: C2048 tripped 3/4. P4-D6: C512 projected-tripped 3/3, **but under the stricter Δ5 rule**, which also stops gemma's C512 in 3/3 (post hoc) | G only for survival | 3 seeds + 1 exploratory | coded **reverses**; reading: **not tested** | *Scoped to G.* Paper must say survival was not replicated on Q because of the confound |

## 5. KV persistence and verified recovery

| ID | Claim | Supporting | Contradictory / weakening | Scope | Intervals and limits | Qwen | Defensible? |
|---|---|---|---|---|---|---|---|
| K1 | Verified SSD restore is bit-identical and much faster than recompute | P4-C PoC (30–40 ms vs seconds). P4-D0: cold restore 1.9–4.5% of recompute. P4-D5 B7: 80–230× (1K–16K). P4-D6 B: 21–29× (1K–4K), fingerprints equal | Speed-up shrinks on Q (larger states; slower recompute is offset by 9× bytes) | G, Q; M internal SSD | Microbenchmarks, few repetitions per size | **replicates** | *Yes*, with per-model numbers |
| K2 | Incremental (delta) persistence for rotating caches is bit-exact and cuts bytes | P4-D1 C: 297/297 bit-equal; 6.43 MB per turn vs 46–96 MB | Only a 15% saving in the controller trace; dirty appends force full rewrites (P4-D0) | G | — | delta round trip bit-exact on Q (Phase A); savings not measured | *Scoped* |
| K3 | Offload costs SSD writes that scale with per-token KV | G: 1.23 GB per 5-min run (P4-D5 C). Q: 3.66 GB per ≤ 3-min run (C), up to 6.0 GB (D) | — | G, Q | — | 2b fails on writes (C5 **partial**) | *Yes*, as a cost |
| K4 | Restoring without verification serves silently wrong state; hash-verified restore with recompute fallback recovers every injected fault (C6) | Unverified controls: P4-D0 (bit-flip → wrong output), P4-D1 10–12 wrong, P4-D2 5/5, P4-D5 3/3, **P4-D6 3/3**. Verified: P4-D0 4/4, P4-D1 28/28, P4-D2 35/35 + 954/954, P4-D5 18/18 + 95/95, **P4-D6 18/18 + 56/56** | — | G, Q | Injected faults are synthetic (5 damage kinds) | **replicates** | *Yes*: the strongest cross-model claim |

## 6. Active memory and prefill spikes

| ID | Claim | Supporting | Contradictory / weakening | Scope | Intervals and limits | Qwen | Defensible? |
|---|---|---|---|---|---|---|---|
| S1 | The cache limit does not bound active memory. Weights plus temporaries plus KV set the footprint | P4-D4: active peak 8.1–8.4 GB under every limit | — | G, Q | — | consistent (Q active ≈ 7.4–8.8 GB at stops) | *Yes* |
| S2 | Under a bounded allocator, the remaining minima are set by co-tenants plus prefill transients, not KV (G) | P4-D5: transient 1.7 GB at 2K chunks to 3.1 GB at 32K; every trip coincided with a 2 GiB hold plus a transient | Q: KV also sets minima (R3) | G | Descriptive attribution | partial: the transient remains (T₂ₖ 1,362 MB), but KV adds to it | *Scoped to G* |
| S3 | For an 8B full-attention model on a 24 GB device, the fixed footprint plus a prefill reserve leaves no room for a 1.5–2 GiB co-tenant within a 4.6 GB margin, whatever the KV policy | P4-D6 C: bounded policies stopped 30–600 MB short of the Δ5 line at the first co-tenant block, even for requests adding no KV | Δ5 is stricter than the P4-D4 guard; under the 4,096 MiB guard alone no run tripped (minimum headroom 4,720 MB) | Q, M | Descriptive; depends on the margin chosen | new in P4-D6 | *Scoped*, as a capacity statement *relative to the stated margin* |

## 7. Prompt-cache contention and methodology (supporting claims)

| ID | Claim | Supporting | Contradictory / weakening | Scope | Qwen | Defensible? |
|---|---|---|---|---|---|---|
| C7a | Prompt-cache residency across sessions is predicted exactly by a record-LRU model at the runtime-reported 1,792 MiB | P4-B-V and P4-C1-V: 643/643, 864/864, 640/640, 704/704 | — | LS engine version | not tested | *Scoped* (runtime version) |
| C7b | Cache-aware scheduling improves tail latency past the capacity cliff | P4-C: P95 0.57×; P4-C1: 0.64× | **P4-C1-V: pooled 0.925× on new traces (NO-GO)**, though each HS trace improved (geometric mean 0.74×) | LS | not tested | *Negative/mixed:* report the non-replication |
| C8 | Measurement pitfalls on a fanless unified-memory laptop (signal noise, +39% thermal drift over 17 min, first-run slowdown, streamed-TTFT artifact) | P3-R, P4-A, P4-D2–D5 | — | M | first-run effect again addressed by the Δ8 warm-up | *Yes*, as methodology |

## 8. Summary: what transfers from G to Q

| Category | Transfers | Reverses | Untested on Q |
|---|---|---|---|
| Predictive control | — | — | P1, P2 |
| Pressure detection | D3 (extends to KV) | — | D1, D2 (reused frozen) |
| Reactive KV | R1, R2 | R3 (C4), R4 | — |
| Allocator bounding | A1, A2 | — | A3 survival (Δ5 confound) |
| Persistence and recovery | K1, K3, K4 | — | K2 savings |
| Active memory and prefill | S1 | S2 (partially) | — |

**Never to be claimed:**
- a proven or superior adaptive controller;
- that no adaptive controller could help;
- that KV never matters on-device;
- generalisation beyond MLX 0.32.5, this Mac, and these two models;
- LM Studio server behaviour under the cache limit.
