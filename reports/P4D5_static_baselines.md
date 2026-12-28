# P4-D5 Phase C: static KV-management baselines under a 512 MiB allocator cache

**Run:** 2026-12-24, 19:37–20:49 EST. Seeds 81–83, one engine session each (`results/p4d5/primary/pol_s{81,82,83}.json`).

**Code and analysis:**
- Harness `experiments/p4d5/pol5.py`.
- Frozen analysis `experiments/p4d5/analyze5.py` → `results/p4d5/primary/analysis.json`. SHA-256 hashes were re-verified against `results/p4d5/frozen.json` before the analysis (0 mismatches).
- Descriptive companion `experiments/p4d5/describe5.py` → `describe.json` (not a gate).

**Protocol history:** pre-registered at `b4f3ea7`; frozen at `d37aab4`; Amendments 1–3.

## 1. Setting

| Item | Value |
|---|---|
| Workload | WA (agent sessions): ≤ 8 open sessions (≤ 10 with branches); prefixes 2–4K; turns 256–768 + 32 decoded; branches p = 0.08; two 20 s idle periods each followed by 4 LRU revisits; retire at 10,240 tokens. 41 / 41 / 50 requests (seeds 81 / 82 / 83). Identical computations for every policy |
| Gap | 6.0 s. This is the frozen rule's fallback: no gap kept all four policies at predicted utilisation ≤ 0.75 |
| Co-tenants | P4-D4 schedule (mod 1,536 MiB, burst 3 × 2,048 MiB, CPU 4 threads, sustained 2,048 MiB; seeded order), a fresh process per run |
| Policies | UNB (all resident); CAP6 (≤ 6 states, discard / recompute); LRU512 (512 MiB budget, evict-before-admit, discard / recompute); OFF512 (512 MiB, offload / verified restore) |
| Allocator | C512 before load, never changed |
| Order | rotated per seed (81: UNB first; 82: OFF512 first; 83: LRU512 first) |
| Guard | identical in every run |
| Thermal level | 1–2 in every run |

**First-position effect.** The first run of each session was measurably slower: speed probe 2.4–3.0 s, against 1.56–1.9 s for the other runs. That run was UNB in 81, OFF512 in 82 and LRU512 in 83 (§6).

## 2. Safety, survival and exposure

| Policy | Trips | Minimum headroom, seeds 81 / 82 / 83 (MB) | Margin (≥ 4,608) met | Live KV at the minimum (MB) | Swap growth | Served |
|---|---|---|---|---|---|---|
| UNB | **1 / 3** (seed 83, 174.5 s, sustained block: headroom 3,987, live KV 838 MB, co-tenant 2,049 MB, footprint 9,123 MB) | 5,115 / **4,326** / **3,987** | 1 / 3 | 768 / 987 / 838 | none | 41 / 41 / **29 of 50** |
| CAP6 | **1 / 3** (seed 83, 160.6 s, sustained: headroom 3,511, active 8,325 MB during a recompute prefill, live KV 695 MB) | **4,238 / 4,170 / 3,511** | 0 / 3 | 675 / 709 / 695 | none | 41 / 41 / **24 of 50** |
| LRU512 | 0 / 3 | **4,345 / 4,189** / 4,928 | 1 / 3 | 490 / 382 / 495 | none | 41 / 41 / 50 |
| **OFF512** | **0 / 3** | 4,837 / 5,653 / 5,379 | **3 / 3** | 496 / 490 / 424 | none | 41 / 41 / 50 |

**Matched exposure.** Every run received the full co-tenant exposure:
- mod 21–30 s, burst 6–24 s, sustained 65–72 s at ≥ 90% of target;
- except the two tripped runs: UNB 83 got 42.5 s of the sustained hold and CAP6 83 got 28.75 s.

So latency on seed 83 is compared only on requests served before those trips (29 and 24); that is survival, reported here.

**Findings:**
1. **Only OFF512 kept the 4,608 MiB margin in every seed.** UNB missed it in 2 of 3 seeds and tripped once.
2. **Bounding KV with recompute made memory worse.** CAP6 and LRU512 held 30–50% less live KV than UNB yet had lower minimum headroom. A recompute re-prefills a 4–10K-token history, and its 1.7–1.9 GB transient coincided with the co-tenant. CAP6 tripped inside such a prefill (active 8,325 MB).
3. **Live KV is a contributor, not the driver.**
   - At UNB's minimum, live KV was 0.77–0.99 GB.
   - OFF512's minimum headroom was 0.5–1.4 GB higher than UNB's in seeds 82 and 83, more than the 0.4–0.5 GB KV difference. In seed 81 it was 0.3 GB *lower*.
   - Background variation of the same size as the KV difference is present in every run, as already seen in P4-D2 and P4-D4.

## 3. Latency, throughput, fairness and SSD

**Per run** (P50 / P95 TTFT in seconds; goodput = useful tokens per service second):

| Policy | P50 TTFT, seeds 81 / 82 / 83 | P95 TTFT, seeds 81 / 82 / 83 | Hit rate | Misses: recompute / restore | Jain | Max wait (s) | Store writes |
|---|---|---|---|---|---|---|---|
| UNB | 0.76 / 0.82 / 1.22 | 10.6 / 10.6 / 7.7 | 1.00 | 0 / 0 | 0.80 / 0.86 / 0.85 | 9.9 / 11.7 / 5.5 | 0 |
| CAP6 | 6.3 / 4.9 / 2.7 | 23.2 / 11.1 / 9.2 | 0.65 / 0.64 / 0.88 | 12 / 12 / 2 | 0.84 / 0.85 / **0.44** | 22.9 / 11.8 / 6.0 | 0 |
| LRU512 | 22.1 / 6.9 / 11.0 | **81.2** / 15.7 / **64.7** | 0.41 / 0.55 / 0.63 | 20 / 15 / 16 | 0.84 / **0.75** / **0.64** | **79.8** / 21.2 / **74.9** | 0 |
| OFF512 | 0.72 / 1.02 / 1.44 | 6.0 / 21.3 / 7.6 | 0.47 / 0.58 / 0.63 | 0 / 18, 14, 16 | 0.98 / 0.84 / 0.88 | 5.7 / 22.1 / 6.9 | 1.09 / 1.25 / 1.35 GB |

**Matched ratios against UNB** (paired block bootstrap, pooled seeds, 95% CI):

| Policy | Matched requests | P50 TTFT | P95 TTFT | Goodput |
|---|---|---|---|---|
| CAP6 | 106 | 5.86 [3.29, 8.29] | 2.06 [1.01, 4.96] | 0.69 [0.54, 0.85] |
| LRU512 | 111 | 8.62 [4.64, 14.28] | 6.41 [2.09, 17.07] | 0.50 [0.38, 0.68] |
| **OFF512** | 111 | 1.12 [1.00, 1.28] | **1.68 [0.58, 2.43]** | 0.95 [0.83, 1.09] |

**OFF512 against LRU512, offload vs recompute** (132 matched requests):

| Measure | Ratio |
|---|---|
| P95 TTFT | **0.196 [0.051, 0.492]** |
| P50 TTFT | 0.111 [0.060, 0.212] |
| Goodput | 2.13 [1.56, 2.90] |
| Mean TTFT of the 48 requests that missed in both | **0.047×** |

**Recompute and restore cost inside the runs.** Each recompute cost 3–15 s, each restore 0.03–0.15 s. That is the Phase B7 ratio, now under co-tenants and queueing.

**SSD writes (OFF512):**
- 20–23 offloads per run, 49–63 MB each on average.
- Only one zero-byte (clean) offload: agent sessions change between visits, so almost every victim is dirty.
- Mean 1.23 GB per run, under the 3 GB gate.

## 4. Frozen gates (protocol §8.2), as computed by `analyze5.py`

| Policy | i: 0 trips | ii: swap | iii: all served | iv: 0 silent wrong | v: Jain ≥ 0.80 and max wait ≤ 60 s | vi: P95 / UNB upper ≤ 1.25 |
|---|---|---|---|---|---|---|
| CAP6 | **no** (seed 83) | yes | **no** | yes | **no** (Jain 0.44, seed 83) | **no** (4.96) |
| LRU512 | yes | yes | yes | yes | **no** (Jain 0.64–0.75; max wait 75–80 s) | **no** (17.07) |
| OFF512 | yes | yes | yes | yes | yes | **no** (2.43) |

**Static KV management: CONDITIONAL GO.**
- OFF512 passes i–v. Its P95 non-inferiority to UNB is not shown: upper bound 2.43 against 1.25.
- **Best static policy: OFF512.**

**Offload beats recomputation (§8.2-2b): YES.**

| Criterion | Value | Gate |
|---|---|---|
| P95 upper bound | 0.49 | < 1.00 |
| Both-miss mean TTFT | 0.047 | ≤ 0.5 |
| Restores fingerprint-verified | 48 / 48 | all |
| Mean writes | 1.23 GB per run | ≤ 3 GB |

## 5. Why OFF512's P95 gate failed

These readings are descriptive, not gates.

| Seed | Order of OFF512 | Probe OFF512 / UNB (s) | Raw P95 ratio | Probe-adjusted P95 ratio | P50 ratio | Goodput |
|---|---|---|---|---|---|---|
| 81 | 4th (UNB 1st) | 1.87 / 3.04 | 0.57 | 0.93 | 0.95 | 1.17 |
| 82 | **1st** | 2.37 / 1.58 | **2.00** | 1.33 | 1.25 | 0.80 |
| 83 | 2nd | 1.88 / 1.56 | 1.17 | 0.97 | 1.23 | 0.93 |

- **The wide interval is not a stable P95 cost.** It comes from 111 matched requests (P95 rests on ~6 of them), plus the first-position slowdown that fell on OFF512 in seed 82 and on UNB in seed 81.
- **OFF512 does have a real cost:** a median TTFT about 12% higher than UNB (P50 ratio 1.12 [1.00, 1.28]). That is the 0.03–0.15 s restores on ~45% of revisits, plus queueing.
- The frozen gate is applied as written: CONDITIONAL GO.

## 6. Correctness inside Phase C

Recovery is reported in full in `P4D5_final_decision.md` §5.

| Check | Result |
|---|---|
| Restores | 48 / 48 verified with the offload-time fingerprint; 0 silent wrong; 0 fallbacks |
| Weights fingerprint | unchanged after all 12 runs |
| Live-KV re-checks | 1,235 / 1,237 equal. The 2 failures (CAP6 and LRU512, seed 81, `s0` at 75.6 s) are both the Amendment 2 instrument defect: a branch recomputed its parent without a version bump |
| Token agreement with UNB on matched requests | CAP6 0.915, LRU512 0.919, OFF512 1.000 |
| Lineage-clean token agreement (requests whose state was never recomputed) | 1.000 for every policy and seed |

All mismatches descend from a recompute.

## 7. Reading

1. **A static bound plus verified offload solves the observed problem.**
   - The only memory-safety failures in WA were UNB (1 trip, 2 margin misses) and the recompute-based bounds (CAP6 1 trip; CAP6 and LRU512 margin misses).
   - OFF512 had none, at ~1.2 GB of writes per run and a ~12% higher median TTFT.
2. **Recompute is the wrong miss path on this device.** It is 20× slower per miss, it saturates the queue (LRU512 max wait 75–80 s), and it adds the largest transient at the worst time.
3. **The headroom problem that remains is not mainly KV.** It is the 1.7–1.9 GB prefill transient and background variation, under a 2 GiB co-tenant. Live KV under UNB never reached the pre-registered 1 GiB materiality level at the critical instants (max 0.99 GB).
