# P4-D3 Phase B: MLX allocator characterisation

**Decision (pre-registered §8a): CONDITIONAL GO.**
- **K1–K4 pass.**
- **K5 fails in both runs.** In seed 31 the co-tenant had already released itself before S6 (a harness defect, fixed in Amendment 1). In seed 32 the safety guard stopped the co-tenant at the 2,048 MiB step, with about 2 GB held.

**Runs:** two engine sessions, seeds 31 and 32. Script `experiments/p4d3/char.py`, results `results/p4d3/char/`, analysis `experiments/p4d3/analyze_char.py` → `results/p4d3/char/analysis.json`. Seed 31 ran under the original safety cap; seed 32 under Amendment 1's headroom cap.

## 1. Gates

| Check | Result | Pass |
|---|---|---|
| K1: cache = 0 after clear, active unchanged | 46/46 clears (audit + both runs) | yes |
| K2: median footprint drop ÷ cache released (clears ≥ 256 MiB) | 0.88 (n = 38; 10th percentile 0.01) | yes |
| K3 (A + B part): token, KV and weight fingerprints; restore fingerprints | 8/8 checks | yes |
| K4: S2 and S4 on the same side of 1 GiB; S4 growth ratio | same side, same side; 1.05 | yes |
| K5: S6 reached 2,048 MiB held | seed 31: co-tenant gone (invalid); seed 32: guard stopped at about 2 GB | **no** |

- **K2's 10th percentile** comes from clears at the start of a segment, taken right after a previous clear or a co-tenant change, when little was resident in the pool. The median is the pre-registered statistic.
- **Clear latency:** median 4.1 ms per GB cleared, maximum 274 ms (a clear of about 7–8 GB during a safety cap).

## 2. Memory decomposition (gemma-4-E4B 4-bit, MLX 0.32.5)

| Component | Size | How obtained |
|---|---|---|
| Model weights (live) | 6,486 MB | MLX active memory after load, before any inference (measured) |
| Live KV and in-flight temporaries | +190 to +920 MB above weights (active P50 6.68–7.41 GB during work) | MLX active minus weights (measured difference) |
| **Unused allocator cache** | 0 at idle; P50 1.3–4.4 GB and max 3.1–8.2 GB while working (table below) | MLX `get_cache_memory` (measured) |
| Other process memory | about 0.9 GB at idle (footprint 7.41 GB − active 6.49 GB) | footprint − active − cache (inferred) |

- **Resident size is not used:** it excludes most Metal buffer memory (audit §3).
- **No double counting:** footprint and MLX counters are not summed. The decomposition subtracts within one process.

## 3. Behaviour by condition (no clearing inside a segment)

| Segment | Seed | Cache P50 / max (MB) | Footprint max (MB) | Requests | TTFT P50 (s) | Done P50 (s) | Throughput (tok/s) | GPU util (OS, mean %) | Safety clears |
|---|---|---|---|---|---|---|---|---|---|
| S0 idle | 31 / 32 | 0 / 0 | 7,406 / 8,105 | — | — | — | — | 7 / 13 | 0 / 0 |
| S1 normal (3 resident, turns) | 31 / 32 | 1,957 / 3,100; 1,957 / 3,159 | 10,758 / 10,826 | 77 / 78 | 0.10 / 0.10 | 0.73 / 0.74 | 189 / 191 | 95 / 96 | 0 / 0 |
| S2 recompute (one 4K history) | 31 / 32 | 1,331 / 4,402; 1,331 / 4,402 | 12,063 / 12,072 | 1 / 1 | 3.88 / 3.99 | 4.54 / 4.64 | 874 / 855 | 99 / 98 | 0 / 0 |
| S3 restore (10 load cycles × 2) | 31 / 32 | 77 / 118; 17 / 17 | 7,861 / 7,783 | — | — | — | — | — / 97 | 0 / 0 |
| S4 sequential sessions | 31 / 32 | 4,402 / 8,046; 2,892 / 6,740 | 15,752 / 14,454 | 42 / 42 | 0.77 / 0.78 | 1.38 / 1.41 | 590 / 594 | 95 / 97 | 3 / 4 |
| S5 interleaved decoding | 31 / 32 | 1,082 / 1,117; 1,082 / 1,117 | 8,868 / 8,868 | — | — | — | 25.7 / 25.2 | 96 / 97 | 0 / 0 |
| S7 mixed (Phase C/D trace, closed loop) | 31 / 32 | 3,600 / 8,181; 3,277 / 7,495 | 16,089 / 15,267 | 55 / 57 | 0.10 / 0.10 | 0.73 / 0.74 | 453 / 377 | 96 / 94 | 3 / 2 |

**Findings:**
1. **Growth is driven by prefills of new sizes, and it is reproducible.**
   - Sequential new sessions add 640–670 MB of cache per request (seeds within 1.05×).
   - One 4K recompute adds 4.0 GB.
   - Turns on resident sessions accumulate more slowly (3.1 GB over about 77 turns).
   - Decode-only interleaving plateaus at 1.1 GB.
   - KV restore loads barely grow the cache (≤ 0.2 GB).
   - Buffers are reused only for requests of a similar size, so prefills of varying length keep adding new pool entries.
2. **The mixed workload, without clearing, reaches the safety cap in about 25–40 s.**
   - In both runs the safety cap fired 2–3 times within 60 s.
   - Footprint reached 15–16 GB, against 7.4 GB idle.
   - That is policy A's expected fate in Phases C/D.
3. **TTFT and throughput are the same at any cache level.** Turn TTFT P50 was 0.10 s and new-session TTFT P50 0.77 s. A large cache does not slow inference, and a cleared one does not either (audit: 0.915 against 0.917 s).

## 4. The swap onset (seed 31, before Amendment 1)

During seed 31's S4:
- **Before the onset:** available memory stayed at 6.0–7.1 GB while our cache grew from 0.1 to 7.2 GB and our footprint from 8.2 to 15.1 GB.
- **The onset:** within about 2 s, the compressor jumped from 0.5 to 11.7 GB, swap rose 720 MB (4,708 → 5,426 MB) and pressure reached warn.
- **The cost to other processes:** their non-reclaimable memory fell from about 7.2 to 5.5 GB. The OS made room for our idle cache by compressing and swapping *their* memory.
- **Headroom (total − non-reclaimable) at the onset was about 3.1 GB.** Later cycles capped at a headroom of 3.4–3.8 GB had no swap.
- **What changed:** headroom replaced available memory in the guard and the CS trigger (Amendment 1).
- **Seed 32**, under the headroom cap, had zero swap growth.

## 5. Does the OS reclaim the allocator cache by itself?

**No, within the range we could safely test.**

| Evidence | Observation |
|---|---|
| Idle, no pressure (audit) | A 6,061 MB cache was unchanged for 20 s |
| Seed 32 S6: 4,355 MB cache, co-tenant at 1,024 MiB held | MLX cache 4,355 MB unchanged; footprint 11,990 MB unchanged; compressor 427 MB unchanged; swap unchanged |
| Seed 32 S6: co-tenant ramping to 2,048 MiB | Footprint and cache still unchanged. Headroom fell below 4,096 MiB with the co-tenant at about 2.0 GB, and the guard stopped the step |
| Seed 31 S4 onset | The OS compressed and swapped other memory; MLX's cache counter did not change |
| First 1,024-token prefill after the S6 period | 0.95 s (no slowdown against about 0.92 s) |

- **MLX has no OS-pressure hook,** and the macOS compressor treats the idle cache as ordinary process memory.
- **Under external pressure the cache is not given back. The OS takes memory from elsewhere,** or the co-tenant is denied it.
- We did not push past a headroom of 4 GiB, by design, so behaviour under deeper pressure is **not measured**.

## 6. Coverage and limitations

- **Concurrency:** true concurrent inference was not run. mlx_vlm runs one Python thread on one Metal queue. S5 interleaves two sessions instead, and the audit's 374 concurrent clears are a stress test only.
- **S2:** ran a single 4K recompute in each seed, because S1's histories were already long (Amendment 1 §4). It still shows the per-recompute cost: +4.0 GB.
- **Power:** power and energy are unavailable (no root). GPU utilisation is the OS-reported IOKit "Device Utilization %".
- **Writes:** 1.01 GB (seed 31, mostly swap) and 0.25 GB (seed 32), including about 0.17 GB of S3 state files each, deleted after the run.
