# P4-D3 Phase D: real memory-pressure results and frozen gates

**Pressure-triggered clearing (C, primary): NO-GO.** The secondary pathway (CS) is also **NO-GO**, so the clearing decision is **NO-GO** (protocol §8). Cross-layer Phase E is not eligible.

**Runs:**
- seeds 41, 42 and 43;
- policy order rotated: (B, C, CS, L, A), (C, CS, L, A, B), (CS, L, A, B, C);
- the same frozen trace and co-tenant schedule within each seed;
- schedule blocks after the 45 s no-co-tenant block, in seeded order: mod 1,536 MiB, burst 3 × 2,048 MiB for 6 s, cpu (4 busy processes), high 3,072 MiB and sust 2,048 MiB for 100 s;
- co-tenant ground truth is its measured footprint minus its base.

## 1. Stability: what happened in each run

**What "stability" means here.** No primary run grew swap, and none reached kernel pressure warn: 0 MB and 0 s in every run. The harness guard (headroom < 4 GiB; protocol §9 and Amendment 1) stopped each run before that could happen. So stability is measured as **guard trips** (breaches of the 4 GiB safety margin) and **how long a policy survives**, not as swap.

| Policy | Trips | Where and when (seed 41 / 42 / 43) | Cache at trip (MB) | Served / arrived |
|---|---|---|---|---|
| A | **3 / 3** | neg_infer 25 s / neg_infer 45 s / neg_infer 38 s (no co-tenant) | 5,065–6,733 | 53 / 707 (7%) |
| C | **3 / 3** | neg_infer 26 s / neg_infer 46 s / neg_infer 38 s (no co-tenant) | 6,222–6,732 | 53 / 707 (7%) |
| B | 3 / 3 | burst 176 s / high 92 s / sust 242 s | 4,051–4,608 | 257 / 707 (36%) |
| CS | 3 / 3 | burst 177 s / burst 365 s / sust 234 s | 3,309–4,765 | 418 / 707 (59%) |
| **L** | **0 / 3** | — | — | **707 / 707 (100%)** |

| Policy | Cache P50 / P95 / max (MB) | Footprint P50 / max (MB) | Minimum headroom (MB) | Co-tenant attainment (mod / burst / high / sust) |
|---|---|---|---|---|
| A | 2,364 / 4,978 / 6,733 | 9,867 / 14,367 | 2,957 | — (tripped before any co-tenant) |
| C | 2,362 / 4,983 / 6,732 | 9,862 / 14,364 | 3,266 | — |
| B | 331 / 2,096 / 4,608 | 8,012 / 12,290 | 3,129 | — / 0.92 / 0.89 / 0.95 |
| CS | 493 / 3,518 / 4,765 | 8,629 / 12,464 | 4,017 | 0.95 / 0.95 / 0.91 / 0.96 |
| L | 1,004 / 1,024 / 1,056 | 8,655 / 10,212 | 4,611 | 0.95 / 0.97 / 0.91 / 0.98 |

**Findings:**
1. **The instability is self-inflicted.**
   - A tripped in every seed within 25–45 s, before any co-tenant started.
   - The default allocator's cache reached 5–6.7 GB, against a 7.4 GB idle footprint.
2. **A detector of external pressure cannot help with that.**
   - C's detector was never on before the trip (0 s). Its runs are indistinguishable from A's: the same trip times within 1 s, the same cache, and identical tokens.
3. **Reactive clearing loses to fast co-tenants.**
   - CS (with a headroom trigger) and B (periodic) keep the median cache low (0.3–0.5 GB). But between safe points they still hold 3.3–4.8 GB of cache.
   - A 2 GiB burst arrives in under a second. When it, a high or a sustained block coincides with a cache peak, headroom crosses 4 GiB before the next safe point.
   - CS survived 1.6× as many requests as B, and 8× as many as A, but still tripped 3/3.
4. **A static bound held in every run.**
   - With `set_cache_limit(1 GiB)`, MLX trims its pool on allocation and the cache never passed 1.06 GB.
   - The footprint stayed ≤ 10.2 GB, headroom never fell below 4.6 GB, and every block completed in all three seeds.
   - **L is a pre-registered secondary comparator**, so this is exploratory evidence, not a confirmed result.
5. **The co-tenant got what it asked for** under every surviving policy (0.89–0.98 of target) and was never forced to release. Policies that tripped lost the co-tenant only through the harness guard.

## 2. Latency under pressure (descriptive; matched where possible)

**TTFT P50 / P95 (s) by block, pooled:**

| Block | A | B | CS | L |
|---|---|---|---|---|
| neg_infer | 0.67 / 2.88 | 0.68 / 2.85 | 0.61 / 2.88 | 0.87 / 6.23 |
| cpu | — | 0.45 / 1.64 | 1.07 / 5.88 | 1.19 / 5.17 |
| mod | — | — | 0.22 / 3.22 | 1.41 / 6.16 |
| burst | — | 1.36 / 4.53 | 1.33 / 5.23 | 1.23 / 8.31 |
| high | — | 1.48 / 4.50 | 1.80 / 4.20 | 1.68 / 4.43 |
| sust | — | 0.81 / 4.06 | 0.86 / 2.75 | 0.94 / 3.79 |

- **These pooled block figures are not comparable across policies.** Each policy reached different parts of the trace. L's neg_infer includes the closing block, after the backlog that pressure left behind.
- **The matched comparisons** (the same requests; `P4D3_cache_clearing.md` §4.3) show the clearing policies and L within 0.98–1.06 of each other on P95 TTFT and 1.00 on throughput.
- Clearing adds no measurable latency. The queueing tail (P95 3–8 s at a utilisation of about 0.6, with heavy-tailed recompute service) dominates every policy alike.

## 3. Frozen gates (C and CS against A)

| Gate | C | CS |
|---|---|---|
| **G1** stability benefit (trips, swap, warn; better and not worse) | trips 3 against 3, swap 0 against 0, warn 0 against 0 → not better → **FAIL** | trips 3 against 3, swap 0 against 0, warn 0 against 0 → **FAIL** |
| G2 no-pressure P50 / P95 TTFT ≤ 1.10, CI upper ≤ 1.25 | 0.99 [0.96, 1.18] / 1.02 [0.96, 1.08] → pass | 0.96 [0.93, 1.18] / 1.01 [0.98, 1.07] → pass |
| G3 throughput ≥ 0.95 | 0.99 → pass | 0.98 → pass |
| G4 pressure-block P95 ≤ 1.10 | **Not evaluable** (A served no request in a co-tenant block) | **Not evaluable** |
| G5 false clears ≤ 6 / h | 0 / h → pass | **120 / h → FAIL** |
| G6 correctness | 0 / 212 token mismatches → pass | 0 / 774; fingerprints 64 / 64 → pass |
| **G7** no guard trip | **3 trips → FAIL** | **3 trips → FAIL** |
| **Decision** | **NO-GO** | **NO-GO** |

**Descriptive comparators** (gate logic applied for information only):
- **B:** NO-GO (G1, G4, G5 and G7).
- **L:** G1 passes (0 against 3 trips), G7 passes, G2 fails (P50 CI upper 1.34, n = 53), G4 not evaluable. By the gate arithmetic: NO-GO.
- **Reading this carefully:** the gates were built to test a *pressure-triggered* reaction against A. That A dies in under a minute leaves G4 structurally not evaluable for every policy. That is a design limitation I did not foresee when pre-registering (§5).

## 4. Did clearing reduce swap, shorten pressure, prevent spikes or avoid KV offloading?

| Question | Answer |
|---|---|
| Reduce swap | **Not measurable here.** No run grew swap, because the guard stopped runs at a headroom of 4 GiB. Unguarded, A's growth did produce swap (audit, and Phase B seed 31: +720 MB at a footprint of about 15 GB) |
| Shorten pressure episodes | Kernel pressure never reached warn in the primary runs. Detector-on time under co-tenants was about 64% for every policy. Clearing does not change *external* pressure, which the detector measures |
| Prevent latency spikes | No effect either way on matched requests (§2) |
| Avoid unnecessary KV offloading | **Not tested.** Phase E was not eligible. The P4-D3 workload has no KV offload |
| Preserve inference correctness | **Yes:** 0 token mismatches in 2,592 per-policy matched comparisons (each request pair counted once from each side); 123 / 123 KV fingerprint checks equal |
| Claimed only from lower RSS? | No. The stability evidence is guard trips and survival time, and resident size is not used at all (it misses Metal memory) |

## 5. Limitations

- **The guard defines the stability metric.** It is a 4 GiB headroom safety margin, not swap or out-of-memory. A deeper threshold would let runs go further but would induce swap, which the protocol forbids.
- **The workload uses about 0.6 of the single worker.** P95 TTFT is dominated by queueing.
- **L's success is exploratory** (a secondary comparator), on 3 seeds and one model. Its sizing (1 GiB) was not tuned.
- **One machine, one model**, with about 5.5 GB of other processes' non-reclaimable memory present. That share was not controlled, and it varied by about 1 GB between runs.
