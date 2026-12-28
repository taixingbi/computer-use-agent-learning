# P4-D2 Phase C: real pressure experiments (online controller, MLX, real co-tenants)

**Headline.**

- **D2 releases memory only when another process actually takes it.** Across all primary runs:
  - **0 false sheds**, against 97 for the P4-D1 rule;
  - **0 false detector episodes** in shadow mode under every policy, against 25–63 for the P4-D1 rule.
  - With no co-tenant, it sheds no more than a pressure-ignoring fixed budget.
- **Under real pressure:**
  - the budget drops to its floor 1.5–2.5 s after the co-tenant reaches 1 GiB;
  - shedding follows at the next controller step, 1.8–3.2 s after it reaches 1 GiB;
  - the budget is back to full 9.8–12.3 s after release.
- **On this machine the KV lever is small.** The configured budget is 360 MB, against a process footprint of about 8 GB. Shedding it moved system headroom by only about 150–240 MB.
- **The memory that mattered was the MLX allocator cache.** The policy that drove the system into pressure warn and swap was LRU, which ignores pressure: it recomputes on every miss, and its allocator cache grew to 4.2 GB.

**Run details:**

| Item | Detail |
|---|---|
| Protocol | §§6–7, Amendments 1–3 |
| Harness | `experiments/p4d2/rtc.py` |
| Frozen analysis | `analyze_rtc.py` → `results/p4d2/primary/analysis.json` |
| Descriptive per-scenario breakdown | `analyze_scenarios.py` → `results/p4d2/primary/scenarios.json`; written after the freeze, no gate |
| Runs | 07:38–08:41 EST, 2026-12-24 |

## 1. Setup

| Item | Value |
|---|---|
| Model and harness | gemma-4-E4B (MLX), one worker, FIFO, **wall-clock** time; every prefill, decode, restore, write, fsync and SHA-256 is real |
| Workload (frozen, seeded) | 14 sessions; prefixes 512, 768 or 1,024 tokens; Zipf(0.9) popularity; exponential arrivals, mean 1.4 s; each request adds 96 tokens and decodes 16; 220–226 requests per seed |
| Co-tenant schedule, about 315 s per run | 45 s with no co-tenant; then, in seeded order, moderate (1,536 MiB, 37 s), bursts (3 × 2,048 MiB at maximum rate for 6 s), CPU (4 busy processes, 40 s) and high (3,072 MiB, 45 s); then 30 s with no co-tenant |
| Budget | B_cfg = 360 MB of KV state (about 72% of the working set); B_min = 90 MB |
| Store | COMPACT incremental, SHA-256 verified, fingerprint oracle on every full restore |
| Policies | LRU, FIXED, D1 (P4-D1 rule), D2 (frozen detector, hysteresis, cooldown) |
| Ground truth | Co-tenant measured footprint ≥ 1 GiB (Amendment 0) |

**What ran (Amendments 2–3):**

| Seed | Policies | Note |
|---|---|---|
| 21 | all four | LRU: the co-tenant's own guard released the high block (pressure warn > 5 s); 42 of 225 requests unserved at the drain limit |
| 22 | D1, D2; LRU aborted | LRU: the harness guard aborted on **+806 MB of swap**; the frozen code then skipped FIXED |
| 23 | D2 (first session); FIXED, D1 (second session, identical trace) | LRU excluded for safety (Amendment 3) |

## 2. Detection and reaction online

| Measure | D2 | D1 (P4-D1 rule) |
|---|---|---|
| False sheds (pressure-driven, negative label, no positive in the previous 12 s) | **0** | **97** (142 victim operations) |
| Same, original definition (no 12 s allowance) | 72 (all within 5–12 s after a release, during D2's designed recovery) | 115 |
| Its own detector in shadow: false episodes, over every policy's runs | **0** under LRU, FIXED, D1 and D2 | 25–63 per policy |
| Its own detector: event TPR (online) | 1.0 | 1.0 |
| Budget at the floor, from the co-tenant reaching 1 GiB (6 non-burst events) | 1.51–2.51 s (median 1.87) | 0.50–2.00 s (median 1.39) |
| First shed at the floor (next controller step) | 1.77–3.23 s | 0.50–2.17 s |
| Budget back to B_cfg after release | 9.8–12.3 s (median 10.8), 6 / 6 events | 3.3–6.5 s in 3 events; **never within the window in 3 / 6** (noise kept cutting it) |
| Resident above budget while held | 2 of 6 high events: 69 and 156 steps, up to 132 MB against B_min = 90 MB | the same 2 events: 68 and 159 steps |

**Why resident stayed above budget.** The two sessions D2 never sheds, the one just served and the head of the queue, grew with each turn to 55–66 MB each. That exceeds B_min, which was sized from smoke-run sessions of about 40 MB. This is a frozen design parameter; it was not changed.

## 3. Per scenario (all seeds pooled; TTFT includes queue wait)

| Scenario | Policy | Requests | TTFT P50 / P95 (s) | Footprint median (MB) | Headroom P5 (MB) | Max pressure | Shed (MB, ops) | Offload GB | Budget at floor |
|---|---|---|---|---|---|---|---|---|---|
| No co-tenant | FIXED | 93 | 0.91 / 3.14 | 8,557 | 4,883 | 1 | 1,446, 27 | 0.76 | 0% |
| | D1 | 142 | 0.98 / 4.32 | 8,765 | 4,458 | 1 | 3,696, 69 | 1.97 | 1% |
| | **D2** | 142 | 0.95 / 4.03 | 8,471 | 4,451 | 1 | **1,584, 34** | **0.72** | **0%** |
| CPU co-tenant | FIXED | 68 | 0.62 / 1.69 | 8,268 | 7,260 | 1 | 1,654, 31 | 0.57 | 0% |
| | D1 | 102 | 0.69 / 2.24 | 8,310 | 7,092 | 1 | 3,391, 59 | 1.28 | 0% |
| | **D2** | 101 | 0.85 / 3.05 | 8,276 | 7,025 | 1 | 2,184, 45 | 0.59 | **0%** |
| Moderate (1.5 GiB) | FIXED | 85 | 0.24 / 2.95 | 8,275 | 5,769 | 1 | 967, 25 | 0.60 | 0% |
| | D1 | 131 | 0.36 / 2.39 | 8,071 | 6,072 | 1 | 3,912, 91 | 1.22 | 50% |
| | D2 | 131 | 0.46 / 2.35 | 8,079 | 5,914 | 1 | 4,570, 105 | 1.90 | 69% |
| Bursts (2 GiB, 6 s) | FIXED | 93 | 0.41 / 1.86 | 8,262 | 5,408 | 1 | 1,803, 40 | 0.59 | 0% |
| | D1 | 144 | 0.54 / 1.92 | 8,227 | 5,629 | 1 | 5,430, 103 | 1.92 | 36% |
| | D2 | 144 | 0.57 / 2.75 | 8,070 | 5,365 | 1 | 5,686, 106 | 1.85 | 49% |
| High (3 GiB) | FIXED | 102 | 0.33 / 1.62 | 8,302 | 4,116 | 1 | 3,452, 58 | 1.35 | 0% |
| | D1 | 146 | 0.36 / 2.85 | 8,064 | 4,301 | 1 | 8,048, 125 | 2.38 | 56% |
| | D2 | 147 | 0.36 / 2.29 | 8,064 | 4,267 | 1 | 7,517, 120 | 2.54 | 69% |
| High (3 GiB) | **LRU** (seeds 21–22) | — | P95 up to 79 s (queue collapse) | 9,163 → 12,181 | **2,593** | **2** | — | 0 | — |

**Notes on the table:**

- FIXED has fewer requests because it ran in 2 seeds.
- **Shedding in the CPU block** comes partly from recovery after a preceding pressure block, in seeds where CPU followed one. D2's detector was on for 0% of CPU-block samples.
- **Inferred costs** (service time minus a hit's, pooled medians):
  - a verified restore costs **0.058–0.060 s** over a hit;
  - a new-session prefill costs **0.72–0.73 s**;
  - a hit itself is 0.11 s: the 96-token extend.
  - No recompute occurred in any writing policy: 954 / 954 restores succeeded.

## 4. OS-visible effect

- **Footprint fall per shed** (before → after, including `mx.clear_cache()`) was 2.2× (D2), 2.5× (D1) and 3.1× (FIXED) the KV bytes freed. The allocator cache that `clear_cache()` returns is larger than the KV state itself.
- **During the high block,** D2's and D1's median footprints were about 240 MB below FIXED's, and their 5th-percentile headroom about 150–190 MB higher.
  - Kernel pressure stayed at level 1 (normal) for every policy that persists its state, including FIXED, which ignores pressure.
  - Swap did not move in any of their 8 runs.
- **The swap event** came from LRU, which discards on capacity and recomputes on every miss. Under the 3 GiB co-tenant:
  - its footprint grew from 9.2 to 12.2 GB, and its allocator cache from 2.5 to 4.2 GB;
  - headroom fell to 2.6 GB at pressure warn, then swap jumped 806 MB in about 0.5 s;
  - the harness guard aborted the run, and the co-tenant released at once.

## 5. Interpretation

1. **Specificity, the P4-D1 failure, is solved on this workload.**
   - With no co-tenant, or with a CPU-only co-tenant, D2 behaves like a fixed budget: about the same sheds and bytes as FIXED, and half of D1's.
   - D1's false sheds cost about 1.25 GB of extra writes in negative time alone.
2. **The response is prompt but not instant.** About 2 s after a co-tenant reaches 1 GiB, about 4–4.5 s after it starts, against about 1.4 s for D1. This is the price of the persistence requirement and the median filter.
3. **Recovery is deliberately slow,** at about 11 s: detector-off latency, then a 5 s cooldown, then a gradual rise. This avoided oscillation, but sits at the edge of the 12 s gate.
4. **Releasing KV under these co-tenants did not protect the system in a way the OS could see.** The 360 MB budget is too small against an 8 GB footprint. The risk came from allocator growth under recompute-heavy load.
   - A controller for this device would need to bound the MLX cache (`mx.set_cache_limit`), not only the KV budget. That lever was not part of the frozen design.

## 6. Limitations

- **Seeds:** 3 for D1 and D2, 2 for FIXED, and LRU partial (§1). Safety amendments changed the policy order in seed 23.
- **One machine, one model, one workload shape.** The KV budget is small relative to the footprint.
- **Co-tenant types:** anonymous incompressible memory up to 3 GiB, and CPU only.
- **Restore and recompute costs are inferred,** not logged per operation. All restores were warm.
- **Background processes were not controlled,** and they differ between runs.
