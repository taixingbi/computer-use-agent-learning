# P4-D6 §5: does the allocator bound transfer to Qwen3-VL-8B? (gate A1)

**Protocol:** `docs/P4D6_PROTOCOL.md` §5. **Data:** `results/p4d6/w1/`. **Analysis:** `experiments/p4d6/analyze6.py` (hashes verified) and the post-hoc check `experiments/p4d6/posthoc_gemma6.py`.

**Setup:** the P4-D4 harness, unchanged apart from the model. W1 is the P4-D3 frozen workload with its 1.9 s gap, and the P4-D4 co-tenant schedule. Configurations default and C512; seeds 101–103; Δ5 projection active.

## Gate A1 as coded: **NO-GO**

| Seed | Config | Ended | At (s) | Segment | Co-tenant held | Cache at min headroom | Live KV at stop | Served |
|---|---|---|---|---|---|---|---|---|
| 101 | default | projected trip | 15.3 | no co-tenant | 0 | 3,570 MB | 205 MB | 5 / 162 |
| 101 | C512 | projected trip | 59.5 | sustained | 2,049 MB | 515 MB | 695 MB | 26 / 162 |
| 102 | C512 | projected trip | 58.6 | moderate | 1,537 MB | 513 MB | 902 MB | 34 / 156 |
| 102 | default | projected trip | 14.9 | no co-tenant | 0 | 3,470 MB | 425 MB | 7 / 156 |
| 103 | default | projected trip | 38.0 | no co-tenant | 0 | 3,009 MB | 490 MB | 18 / 161 |
| 103 | C512 | projected trip | 60.6 | moderate | 1,537 MB | 513 MB | 580 MB | 34 / 161 |

- **Default** "trips" in 3/3 seeds.
- **C512** trips in 3/3 seeds with its cache bounded: E1a passes (maximum 539–822 MB ≤ 512 + 1,152), and E1b passes (share 1.00).
- The frozen table gives **NO-GO** for that combination ("C512 trips in any seed with its cache bounded").
- **No run** went below the 4,096 MiB guard (minimum free memory 5,342–5,968 MB), and none grew swap.

## What the result does and does not show

- **The allocator effect does replicate.** With the default allocator, Qwen reached 3.0–3.6 GB of idle allocator cache and was stopped within 15–38 s, **with no co-tenant**. C512 held the cache at about 513 MB. It ran 1.6–4× longer and was stopped only once a 1.5–2 GiB co-tenant was held. This is the P4-D3/P4-D4 pattern.
- **The NO-GO comes from the stricter safety rule, not from the model.**
  - Δ5 reserves the full 2K transient (1,362 MB) before every request, so a run stops once free memory falls below about 5.97 GB. Amendment 1 recorded this property before any primary data.
  - Applied post hoc to P4-D4's gemma W1 records, the same rule would have stopped **gemma's C512 in 3/3 seeds** (at 54–155 s, during co-tenant blocks) and gemma's default at 7–13 s (`results/p4d6/posthoc_gemma_projection.json`).
  - Under this rule, A1 would be NO-GO on gemma too. So A1 as coded cannot separate "the bound fails on Qwen" from "the rule is stricter than the P4-D4 guard".
- **Reading for paper claims C1/C2:**
  - The §7.1 map turns the A1 NO-GO into **"reverses"**, and that coded verdict is reported.
  - My reading is that C1/C2 is **not tested** on Qwen in the P4-D4 sense: survival under ≤ 2 GiB co-tenants with the 4,096 MiB guard. The part that was tested is that the default cache grows, without a co-tenant, to multi-GB on this model as well, and that the limit bounds it. That part is consistent with C1/C2.
