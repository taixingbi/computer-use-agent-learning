# P4-D4 Phases C and E: safety, survival and external memory competition

**Runs:**

| Phase | Seed | Session | Content | Data |
|---|---|---|---|---|
| C | 61 | 13:48–14:26 EST | W1 × 5 configurations, W2 ladder, C256 on W2r2 | `results/p4d4/phasec/` |
| E | 71, 72, 73 | 14:27–16:55 EST | W1 × 5 and W2r2 × 5 each | `results/p4d4/primary/` |

- **Analysis:** `experiments/p4d4/analyze_limit.py` (frozen; SHA-256 verified against `results/p4d4/frozen.json` before use) and the post-freeze descriptive `describe_e.py`.
- **Safety guard (every run, unchanged from P4-D3):** abort at headroom < 4,096 MiB, swap growth ≥ 64 MiB, pressure ≥ 2 for > 5 s, critical pressure, or available < 3,072 MiB.

**Result:**
- **Under the P4-D3 workload (W1)** the default allocator breached the 4 GiB headroom margin in **4 of 4** runs (Phase C + E), always within 21–34 s and **before any co-tenant**.
- **C256, C512 and C1024** completed W1 with **0 trips in all 4 runs**, exposed to every co-tenant block.
- **C2048** survived the no-co-tenant block but tripped under co-tenants in 3 of 3 Phase E runs (it survived Phase C).
- **No run of any configuration grew swap or reached pressure warn.**

## 1. Competitor exposure and ground truth

- **Schedule per seed** (`wl4.make_schedule`): warm 5 s; 40 s with no co-tenant; mod (1,536 MiB), burst (3 × 2,048 MiB for 6 s), cpu (4 busy processes) and sust (2,048 MiB for 75 s), in seeded order; then 25 s with no co-tenant.
- **Ground truth** is the co-tenant's measured footprint above its base.
- **Actual allocation timing** (first sample at ≥ 90% of target) agreed within 0.5 s across configurations in every seed. Seed 61, for example: burst 48.5 s, sust 112–114 s, mod 202–203 s.

**Exposure (seconds at ≥ 50% of target: mod / burst / sust; nominal about 32 / 18 / 73):**

| Configuration | W1, seeds 71 / 72 / 73 | W2r2, seeds 71 / 72 / 73 |
|---|---|---|
| default | **0 / 0 / 0** (tripped before any co-tenant) | 32 / 18 / 73 · 31 / 17 / 73 · 31 / 17 / 73 |
| C256 | 31 / 17 / 72 · 32 / 17 / 72 · 30 / 13 / 72 | 32 / 18 / 73 · 31 / 18 / 73 · 31 / 17 / 73 |
| C512 | 31 / 17 / 73 · 31 / 18 / 72 · 31 / 14 / 74 | 32 / 18 / 73 · 31 / 17 / 73 · 31 / 17 / 73 |
| C1024 | 32 / 17 / 73 · 32 / 17 / 72 · 30 / 14 / 72 | 32 / 18 / 72 · 32 / 17 / 73 · 31 / 17 / 73 |
| C2048 | 32 / 0 / 3 · 0 / 10 / 0 · 22 / 0 / 0 (tripped) | 32 / 18 / 73 · 32 / 17 / 73 · 31 / 17 / 73 |

- **On W2r2 every configuration, the default included, received the same exposure** (within 1–2 s per block). Pressure-period latency is compared there only (`P4D4_primary_comparison.md`).
- **On W1 the default received none,** so no W1 pressure-performance claim is made for it.
- **The co-tenant never released for its own safety** (0 events) and was never forced down except by a harness guard trip.

## 2. Survival and guard trips

| Configuration | W1 trips (C + E) | Where and when (Phase E: 71 / 72 / 73) | W1 served / arrived (E) | W2 trips (E) |
|---|---|---|---|---|
| default | **4 / 4** (Phase C: neg_infer 29 s) | neg_infer 34 s / neg_infer 21 s / neg_infer 32 s | 34 / 449 (8%) | 0 / 3 |
| C256 | **0 / 4** | — | 449 / 449 | 0 / 3 |
| C512 | **0 / 4** | — | 449 / 449 | 0 / 3 |
| C1024 | **0 / 4** | — | 449 / 449 | 0 / 3 |
| C2048 | 3 / 4 | sust 134 s / burst 71 s / mod 74 s | 136 / 449 (30%) | 0 / 3 |

**State at the trip (Phase E):**

| Configuration | MLX cache (MB) | Footprint (MB) | Co-tenant held (MB) | Headroom (MB) | Swap growth |
|---|---|---|---|---|---|
| default | 4,561–5,621 (safety clear) | 12.1–13.2 GB | 0 | 3,277–4,035 | 0 |
| C2048 | 1,705–2,058 | 10.7–11.2 GB | 1.5–2.0 GB | 3,814–4,012 | 0 |

- **A further W2r1 trip:** in Phase C the default also tripped on W2r1, at the first 2 GiB burst (49 s; cache 3.3 GB; headroom 3,399 MB). That is why the ladder moved to W2r2.
- **Why the default trips:** the cache grows to 4.5–5.6 GB from new-size prefills and recomputes (P4-D3, Phase B). On top of 6.5 GB of weights, about 0.9 GB of other process memory and about 9 GB used by other processes today, that leaves under 4 GiB of headroom.
- **Why C2048 trips:** a 2 GB cache plus the one-buffer overshoot, active temporaries (peak up to 8.4 GB) and a 1.5–2 GiB co-tenant together exceed the remaining margin by about 0.1–0.3 GB.
- **Why C1024 and below survive:** they leave 0.5–1.5 GB more headroom (§3).

## 3. Memory: active, cached, process and headroom (Phase E, W1, per seed)

| Configuration | Cache P95 (MB) | Max cache read (MB) | Footprint P50 / max (MB) | MLX active max (MB) | MLX peak (MB) | Min headroom (MB) |
|---|---|---|---|---|---|---|
| default | 3,353–4,153 | 4,554–5,614 | 10,242–11,250 / 12,123–13,158 | 7,291–7,946 | 7,622–7,998 | 3,277 / 3,732 / 4,035 |
| C256 | 257 | 293 / 1,120 / 927 | ≈ 7,920 / 9,288–9,449 | 8,084–8,195 | 8,137–8,368 | 5,632 / **4,540** / 4,809 |
| C512 | 512–513 | 540 / 968 / 540 | ≈ 8,130 / 9,429–9,764 | 7,814–8,071 | 8,137–8,368 | 5,355 / 5,210 / 4,714 |
| C1024 | 1,024–1,025 | 1,952 / 1,764 / 1,574 | ≈ 8,660 / 10,030–10,106 | 7,961–8,174 | 8,137–8,368 | **4,422 / 4,427 / 4,639** |
| C2048 | 2,047–2,049 | 2,504 / 2,067 / 2,070 | ≈ 9,500 / 10,739–11,215 | 7,638–7,814 | 7,998–8,369 | 3,814 / 4,012 / 3,949 (trips) |

- **The default's figures are truncated at its trip,** within 21–34 s.
- **The limits bound the cache, not the process.** Active memory peaks at 8.1–8.4 GB under every limit (weights plus temporaries of a 2,048-token recompute plus KV). Footprint falls by the cache difference only.
- **The headroom ordering is not monotone in the limit,** because other processes' memory varies by about 0.5–1 GB between runs.
  - In seed 72, C256's minimum (4,540) was lower than C512's (5,210).
  - The registered margin M3 (≥ 4,608 MiB in every W1 run) therefore separates C512 from C256 by one run that was 68 MB short.
  - That separation is within background noise. C1024 misses the margin in all three seeds.

## 4. Swap, pressure and thermal state

| Measure | Result |
|---|---|
| Swap growth, every run (Phases C and E, 38 runs) | ≤ 0 MB (range −56 to 0) |
| Session swap growth | −88 (C), −8 / −64 / −8 MB (E) |
| Kernel pressure ≥ warn | 0 s in every run |
| Co-tenant safety releases | 0 |
| Session stops | 0 |
| Thermal pressure level | 0–2 ("heavy") during W1 runs, mean 0.6–2.0 per run; 0–0.7 during W2r2 (lower utilisation). Never ≥ 3, so no thermal stop |
| Power | AC throughout; no root; no unrelated process touched |

- **In-run safety clears** (after a guard trip only): default 4.6–5.6 GB; C2048 1.7–2.0 GB.

**So the stability metric is the guard, as in P4-D3:**
- "Stability" here means not breaching a 4 GiB headroom safety margin.
- The guard never let a run reach swap.
- Where swap did occur in P4-D3 (unguarded default growth), it began at about 3.1 GB headroom.

## 5. CPU-heavy activity without memory competition

- **The cpu block** (4 busy processes, 30 s) changed no configuration's memory and caused no trip.
- **Under W1,** queueing lengthened during and after it for every configuration alike.
- **The default never reached it in W1** (it tripped earlier). It completed it in every W2r2 run.

## 6. Answers

1. **Does a fixed limit prevent the default's failure mode?** Yes, for limits ≤ 1 GiB: 0 of 12 W1 runs tripped, against 4 of 4 for the default, at identical co-tenant exposure.
2. **Is 2 GiB enough?** No, on this machine today. With about 5 GB above the guard after model load, a 2 GB cache plus temporaries plus a 1.5–2 GiB co-tenant breaches the margin (3 of 4 runs).
3. **Is the margin limited by the cache or by active memory?** At ≤ 512 MiB the remaining risk is active memory and the co-tenant, which no cache limit bounds: footprint maxima of 9.3–9.8 GB are mostly weights plus temporaries.
