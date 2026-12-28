# P4-D6 Phase C: static KV policies on Qwen3-VL-8B (seeds 111–113)

**Protocol:** `docs/P4D6_PROTOCOL.md` §6–7 (P4-D5 gates unchanged; OFF-H added by Δ3). **Data:** `results/p4d6/primary/`. **Analysis:** `results/p4d6/analysis_c.json` (frozen code, hashes verified) and `results/p4d6/describe.json` (descriptive).

**Setup:** WA trace; gap 12.0 s (the frozen rule's fallback); C512 before load; P4-D4 co-tenant schedule. Policies UNB, CAP6, LRU512, OFF512, and OFF-H (budget 1,024 MiB), in a cyclic Latin-square order.

## How the runs ended

**All 15 runs ended with a Δ5 projected trip.** No run reached the 4,096 MiB guard (minimum free memory 4,720–5,902 MB). Swap growth was 0 and pressure stayed at 1 throughout.

| Policy | Ended at (s), seeds 111 / 112 / 113 | Live KV at the stop (MB) | Served |
|---|---|---|---|
| UNB | 55.9 (CPU block, **no co-tenant memory**) / 49.5 (burst) / 62.5 (moderate) | 2,444 / 1,431 / 2,115 | 6/36, 6/26, 6/28 |
| CAP6 | 39.8 (**no co-tenant**) / 52.8 / 62.5 | 1,971 / 1,508 / 2,115 | 5, 7, 6 |
| LRU512 | 101.4 / 78.4 / 183.9 | 738 / 666 / 621 | 12, 9, 15 |
| OFF512 | 98.4 / 55.1 / 147.8 | 626 / 446 / 698 | 16, 8, 13 |
| OFF-H | 98.5 / 52.8 / 76.3 | 626 / 882 / 1,202 | 16, 7, 7 |

- **Unbounded policies (UNB, CAP6) stop first.** They held 1.4–2.4 GB of live KV with 3–5 resident states. In seed 111 they were stopped **without any co-tenant memory held**, by KV growth alone. gemma never held more than 0.99 GB of KV at any free-memory minimum (P4-D5).
- **Bounded policies (LRU512, OFF512, OFF-H) last 1.5–3× longer, then stop at the first 1.5–2 GiB co-tenant block.** With 5.5 GB of weights, about 0.6 GB of live KV, the cache and the co-tenant, free memory sits at about 5.3–5.9 GB. The Δ5 stop line is 4,608 + 1,362 MB plus growth, so the projected margin is short by 30–600 MB **even when a request adds no KV**.

## Frozen gates

| Gate | Result |
|---|---|
| **KV scaling** | **NO-GO**: K-a holds (UNB trips 3/3); K-b holds (live KV at the stop 1,431–2,444 MB ≥ 1,024); **K-c fails**: no bounded policy survives any seed |
| **Static management** | **NO-GO**: every policy fails (i) 0 trips and (iii) all served; (iv) 0 silent wrong holds everywhere |
| Best static policy | none |
| **Offload vs recompute (2b)** | **fails on one criterion only**. OFF512 against LRU512 on 33 matched requests: P95 TTFT 0.47 [0.32, 0.76] (upper < 1.00 ✓); mean TTFT when both missed 0.35× (≤ 0.5 ✓); restores verified 13/13 ✓; mean writes **3.66 GB per run** (> 3 GB ✗) |
| N1 / N2 | false / true, so **Phase D not entered** and adaptive necessity is NO-GO by the P4-D5 rule |
| Ratios against UNB | not estimable: UNB served only 6 requests per seed (matched n = 17–18, below the bootstrap minimum) |
| Token agreement against UNB | 1.00 for every policy; OFF512 against LRU512 0.97 (one recompute-numerics difference) |

## Reading
- **The KV-scaling NO-GO here is not P4-D5's NO-GO.** On gemma, K-b failed: KV was never material. On Qwen, **K-a and K-b hold**: KV is material, and it alone stopped two unbounded runs. The verdict is NO-GO only because K-c, the attribution check, needs a bounded policy that survives, and under Δ5 none survives the co-tenant blocks.
- **Static bounding helps, but does not make the workload safe.** The bounds kept live KV at about 0.45–1.2 GB and roughly doubled the time before a stop. On this model, though, 5.5 GB of weights plus a 1.36 GB prefill reserve leave no room for a 1.5–2 GiB co-tenant within the pre-registered margin, whatever the KV policy.
- **Offload still beats recompute on latency,** as on gemma. The cost is SSD writes: 1.1–4.9 GB per run of at most 3 minutes, because each Qwen state is 0.3–1.2 GB.
