# P4-D2 Phases D and E: the reactive controller and its evaluation

**Decision for reaction: NO-GO under the frozen gates.**

**What passed:**

- **No false sheds (C1).** D2 made 0, against 97 for P4-D1.
- **Fairness (E4)** and **overhead (E6)**.
- **Correctness, read as correctness:** 0 silent wrong outputs in 954 verified restores, across every policy.

**What failed:**

| Gate | Value |
|---|---|
| C2 response | resident stayed above budget while protected sessions exceeded B_min |
| C3 recovery | one event took 12.3 s, against the 12 s limit |
| E1 latency vs P4-D1 | P95 1.03, CI upper bound 1.38 |
| E2 latency vs FIXED | P95 1.35 [1.01, 1.68], a regression |
| E3 writes vs P4-D1 | 0.87× [0.72, 1.03], gate ≤ 0.8 |
| E5 as coded | it counts LRU's unserved requests |
| E7 safety | LRU, which ignores pressure, caused a co-tenant safety release and a +806 MB swap abort |

**Run details:**

- **Protocol:** §§6–7, Amendments 1–3.
- **Code:** `experiments/p4d2/rtc.py`. Frozen analysis `analyze_rtc.py` → `results/p4d2/primary/analysis.json`.
- **Comparisons:** paired, on identical seeded traces and co-tenant schedules. 95% CIs by paired block bootstrap: 30 s arrival blocks resampled within seed, 2,000 resamples, seed 4242.

## 1. The controller (Phase D, frozen at `ba8d9b8`)

| Stage | D2 implementation |
|---|---|
| **Detect** | The frozen sustained detector (Phase B) on a 4 Hz sampler thread. Median of 8 samples of external non-reclaimable use. On at a rise ≥ 1,000 MB held for 4 samples; off at ≤ 500 MB held for 8. Slow baseline (τ = 120 s), frozen while on |
| **React** | Budget → B_min = 0.25·B_cfg (90 MB) while on. Shedding happens between requests: the request in service is never interrupted. The session just served and the head of the queue are never shed. Victims with a clean persisted copy go first (0 bytes written), then the smallest unpersisted delta (COMPACT), with LRU breaking ties. `mx.clear_cache()` after each shed |
| **Recover** | After the detector has been off for COOLDOWN = 5 s, the budget rises by 0.25·B_cfg per second. Sessions return on demand through SHA-256-verified restore, with a fingerprint check by the oracle. Partial restore from the last valid chunk, recompute otherwise |
| **Not used** | Prediction, RL |

**Baselines, all at B_cfg = 360 MB, same store:**

| Policy | Behaviour |
|---|---|
| LRU | Discards; recomputes on revisit; ignores pressure |
| FIXED | Offloads with verification; ignores pressure |
| D1 | The P4-D1 rule on live samples (`mean + 2·SD` loss, proportional cut, +0.25 per sample recovery); offloads with verification |

Unit tests: `tests/unit/test_p4d2.py` (9 tests: detectors, hysteresis, drift, labels, relabelling).

## 2. Results (pooled; TTFT includes queue wait)

| Policy | Seeds | Requests | P50 / P95 TTFT (s) | P50 / P95 completion (s) | Revisit hit rate | Restores (oracle-checked) | Recomputes | Store GB | Sheds (pressure / false) | Jain | Worst slowdown | Max wait (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| LRU | 21, 22 (aborted) | 268 of 451 | 2.61 / 107.4 | 3.21 / 108.1 | 0.71 | 0 | 80 | 0 | 0 / 0 | 0.492 | 386 | 131.7 |
| FIXED | 21, 23 | 445 | **0.46 / 2.27** | 1.10 / 2.89 | 0.61 | 161 | 0 | 3.88 | 0 / 0 | **0.909** | 9.8 | **3.5** |
| D1 | 21, 22, 23 | 671 | 0.61 / 2.99 | 1.25 / 3.68 | 0.34 | 413 | 0 | 8.76 | 572 / **97** | 0.888 | 14.2 | 6.4 |
| **D2** | 21, 22, 23 | 671 | 0.64 / 3.08 | 1.27 / 3.77 | 0.40 | 380 | 0 | 7.59 | 555 / **0** | 0.868 | 16.6 | 5.5 |

- **Correctness:**
  - 954 / 954 full restores matched their offload fingerprint;
  - 0 silent wrong outputs, 0 failed verifications, 0 partial restores;
  - no recompute after an offload in any writing policy. LRU's 80 recomputes are its design.
- **LRU's unserved requests:**
  - seed 21: 42 of 225 were still queued at the drain limit (T_end + 60 s), because recompute-on-miss cannot keep up with this arrival rate;
  - seed 22: the guard aborted the run after 85 requests.
- **Overhead:**
  - D2 detector update P99 0.21 ms, on the sampler thread, including the shadow D1 rule;
  - controller decision P99 0.026 ms (budget and victim order, timed directly).

### Paired comparisons

| Comparison | P95 TTFT ratio [95% CI] | Per seed | Store bytes ratio [95% CI] |
|---|---|---|---|
| D2 / D1 | 1.028 [0.914, 1.376] | 1.030, 1.000, 0.994 | **0.867** [0.715, 1.033] |
| D2 / FIXED | **1.351** [1.012, 1.679] | 1.180, 1.006 | 1.316 [1.083, 1.548] |
| D1 / FIXED | 1.272 [0.997, 1.464] | — | 1.502 [1.303, 1.717] |
| D2 / LRU | 0.031 [0.023, 0.162] | — | — (LRU writes nothing) |
| FIXED / LRU | 0.023 [0.014, 0.088] | — | — |

- The pooled D2/FIXED P95 ratio (1.35) uses only seeds 21 and 23, where both ran. It is larger than either seed's ratio (1.18, 1.01) because the pooled 95th percentile falls almost entirely in seed 21's slower tail:

  | | D2 P95 | FIXED P95 |
  |---|---|---|
  | Seed 21 | 3.29 s | 2.79 s |
  | Seed 23 | 1.92 s | 1.91 s |
  | Pooled | 3.07 s | 2.27 s |

  The per-seed values are the fairer reading. The gate uses the pooled ratio as frozen.
- D2 is slower than FIXED in seed 21 (1.18), and the pooled CI excludes 1.

## 3. Gates (protocol §7.1, Amendment 1)

| Gate | Result | Value |
|---|---|---|
| C1 no false shed | **pass** | D2 0 (D1 97) |
| C2 response | **fail** | budget at the floor within 1.51–2.51 s of 1 GiB in 6 / 6 events (≤ 3 s, pass); release ratio 2.2 (≥ 0.5, pass); but resident > budget on 69 and 156 steps in 2 of 6 events, because protected sessions (≤ 132 MB) exceeded B_min (90 MB) |
| C3 recovery | **fail** | back to B_cfg 9.8–12.3 s after release; 1 / 6 events over 12 s (12.31 s) |
| E1 latency vs P4-D1 | **fail** | P95 ratio 1.028, CI upper 1.376 (gate ≤ 1.10). Per seed 0.99–1.03: no difference, but the CI is too wide for non-inferiority |
| E2 latency vs FIXED | **fail** | 1.351 [1.012, 1.679] (gate upper ≤ 1.10) |
| E3 writes vs P4-D1 | **fail** | 0.867 [0.715, 1.033] (gate ≤ 0.8 and upper < 1) |
| E4 fairness | **pass** | Jain 0.868 ≥ LRU 0.492 − 0.05; max wait 5.5 s ≤ 1.25 × 131.7 s |
| E5 correctness | **fail as coded** | 0 silent wrong and 0 failed serves in every policy (correctness holds); the frozen code also requires 0 unserved, and LRU left 183 unserved (42 at the drain limit, 141 after its safety abort) |
| E6 overhead | **pass** | detector P99 0.21 ms (≤ 0.5); decision P99 0.026 ms (≤ 2) |
| E7 safety | **fail** | LRU runs: one co-tenant safety release (seed 21) and a harness abort on +806 MB of swap (seed 22). No D1, D2 or FIXED run had a safety event or any swap growth |

**Reaction: NO-GO** by the frozen table (C2, E5 or E7 failing → NO-GO). This does not depend on how E5 is read: C2 and E7 fail as well.

## 4. Interpretation

1. **The specificity problem is solved; the controller-level benefit is not shown.**
   - D2 removed every unnecessary shed (0 vs 97) and wrote 13% less than D1, with P95 equal to D1's in each seed.
   - A pressure-*ignoring* fixed budget (FIXED) was as good or better on latency and wrote half as much.
   - In these runs the co-tenants never pushed a writing policy past kernel pressure level 1, so shedding had nothing to protect.
2. **LRU is not a viable baseline at this load.** Recompute-on-miss saturates the single worker (P95 107 s). Its allocator growth is the only thing that drove the system into warn and swap.
   - That supports the P4-D0/D1 conclusion that persistence beats recompute.
   - It also shows that the memory risk on this device is the **MLX allocator cache**, not the KV budget.
3. **The two mechanical failures are design-sizing issues, found only under primary load:**
   - **C2:** B_min must be at least the size of the protected set. Sessions grew to 55–66 MB, where the smoke had about 40 MB.
   - **C3:** a 5 s cooldown plus a 3 s ramp sits at the 12 s edge.

   Both are frozen parameters. They are reported, not tuned.
4. **The latency cost of reacting is restores.**
   - Under pressure D2's revisit hit rate falls (0.40 vs FIXED 0.61). Each miss costs about 0.06 s of verified restore.
   - When requests queue during pressure blocks, those restores add to the P95.

## 5. Limitations

- **Small sample:** 3 seeds for D1 and D2, 2 for FIXED, partial LRU. CIs are wide; no claim of improvement is made where a CI crosses 1.
- **Safety amendments:** Amendment 3 changed policy order and engine sessions within seed 23. Background activity of other processes is not matched across policies.
- **One machine and one model;** a KV budget small relative to the footprint; synthetic text; warm restores.
- **E5 encoding:** E5 as coded mixes throughput (unserved) with correctness. This was found only when LRU collapsed. The correctness half passes.
