# P4-D4 final decision: bounded MLX allocator-cache evaluation

**Dates and protocol:** 2026-12-24, 13:10–17:21 EST (4 h 11 min of the 7 h allowed; stopped when complete). Protocol `docs/P4D4_PROTOCOL.md`:
- pre-registered at `f348f12`;
- Amendment 1 at `d9a32de`;
- frozen at `b5c1dc5`;
- primary results at `c1c02f2`.

## 1. Decisions (frozen rules, protocol §8.6, computed by the frozen code)

| Component | Decision | Basis |
|---|---|---|
| 1. Fixed-limit enforcement | **GO** | E1a (max ≤ limit + 1,152 MiB) and E1b (≥ 95% of samples ≤ limit + 64 MiB) for 256 MiB, 512 MiB, 1 GiB and 2 GiB in Phases B, C and E |
| 2. Memory stability | **GO** | C512 passes M1 (0 vs 3 W1 trips), M2 (no swap, no warn) and M3 (W1 min headroom ≥ 4,608 MiB in every seed; W2 not below the default) |
| 3. Latency and throughput | **GO** | C512 on W2r2 matched requests (n = 281): P95 TTFT 1.014 [0.897, 1.069]; co-tenant-block P95 0.978 [0.853, 1.076]; throughput 1.011 [1.004, 1.017] |
| 4. Correctness | **GO** | K1–K5: 0 output mismatches in 6,304 comparisons; live KV, restores (100 / 100) and weights intact at every limit including 0 |
| 5. Overall P4-D4 readiness | **GO** | A recommended limit exists (**512 MiB**), and components 1–4 are GO |

**Answer to the primary question.** Yes. On this machine and model, a fixed MLX cache limit of ≤ 1 GiB:
- prevents the default allocator's runaway cache (4.5–5.6 GB within 34 s);
- removes every guard trip under the P4-D3 workload and real co-tenants up to 2 GiB: 0 / 12 runs, against the default's 4 / 4;
- adds no measurable latency, throughput or correctness cost.

**The frozen selection rule recommends 512 MiB.** Two qualifications:
1. **The limit bounds the cache, not the process.** Active memory (8.1–8.4 GB peak) is untouched.
2. **The margin that separates 512 from 256 and 1024 MiB is partly background noise** (§5).

## 2. Coverage and elapsed time

| Phase | Runs | Report |
|---|---|---|
| A audit | 1 engine probe (API, headers, upstream source v0.32.5, 8 questions) | `P4D4_initial_audit.md` |
| B characterisation | 1 session: 2 passes × 6 configurations (default, C2048, C1024, C512, C256, C0) × 7 segments; plus 1 smoke run | `P4D4_fixed_limit_characterization.md` |
| C safety and competition | Seed 61: W1 × 5, W2 ladder (W2r1, W2r2) for default, C256 on W2r2; plus 2 harness smoke runs | `P4D4_pressure_survival.md` |
| D correctness | Analysis of A, B, C and E instrumentation (no separate session needed) | `P4D4_correctness.md` |
| E primary | Seeds 71–73: W1 × 5 and W2r2 × 5 each (30 runs) | `P4D4_primary_comparison.md` |
| F exploratory | F1: seed 74, W1 × C512 / C256 / C1024; F2: long context to 12.8K tokens × C512 / C256 / C1024 | §7 |

- **Engine sessions:** 11 (audit 1; Phase B smoke 1 and full 1; Phase C smoke 2, one of which crashed at run end on the tracker defect fixed in Amendment 1, and seed 61; Phase E 3; Phase F 2) in total (all counted below, smoke runs included).
- **Not run:**
  - true concurrent inference (single-threaded mlx_vlm; interleaved decoding instead);
  - the default at long contexts (unsafe by design);
  - pressure deeper than the 4 GiB headroom guard.

## 3. Tested limits; measured cache against configured limit

| Configuration | Cache P95 (Phase E, W1) | Max read, any phase (MB) | Overshoot (MB) | Binds? |
|---|---|---|---|---|
| default (22.8 GiB) | 3.4–4.2 GB | 5,614 (Phase E), 5,355 (Phase B, under the safety cap) | — | — |
| C2048 | 2,047–2,049 | 3,026 | ≤ 978 | Yes on W1 and B (6 / 7 segments); **not** on W2r2 (the default's own cache ≈ 1.3 GB) |
| C1024 | 1,024–1,025 | 2,008 | ≤ 984 | Yes |
| C512 | 512–513 | 1,495 | ≤ 983 | Yes |
| C256 | 257 | 1,214 | ≤ 958 | Yes |
| C0 (B / D only) | 0 | 0 | 0 | Yes |

- **The overshoot is the documented one-buffer case:** a large free is recycled while the cache is below the limit, and trimmed at the next allocation. Its ≈ 0.96–0.98 GB size is the logits of a ≈ 1.9K-token prefill chunk.

## 4. Peak process memory

| Measure (Phase E, W1) | default | C256 | C512 | C1024 | C2048 |
|---|---|---|---|---|---|
| Footprint max (MB) | 12,123–13,158 (at trip) | 9,288–9,449 | 9,429–9,764 | 10,030–10,106 | 10,739–11,215 |
| MLX active max (MB) | 7,291–7,946 | 8,084–8,195 | 7,814–8,071 | 7,961–8,174 | 7,638–7,814 |
| MLX peak (MB) | 7,622–7,998 | 8,137–8,368 | 8,137–8,368 | 8,137–8,368 | 7,998–8,369 |

- **The default's active figures are lower only because it stopped before the heavier blocks.**
- **Under every limit,** active memory (weights 6.5 GB plus temporaries and KV) is the bulk of the footprint.

## 5. Guard trips, survival, swap, exposure

| Configuration | W1 trips (C + E) | W1 served (E) | W2r2 trips (E) | Swap growth, any run | Warn time |
|---|---|---|---|---|---|
| default | **4 / 4** (21–34 s, no co-tenant) | 34 / 449 | 0 / 3 | 0 | 0 s |
| C256 | 0 / 4 | 449 / 449 | 0 / 3 | ≤ 0 | 0 s |
| C512 | 0 / 4 | 449 / 449 | 0 / 3 | ≤ 0 | 0 s |
| C1024 | 0 / 4 | 449 / 449 | 0 / 3 | ≤ 0 | 0 s |
| C2048 | 3 / 4 (co-tenants: sust 134 s, burst 71 s, mod 74 s) | 136 / 449 | 0 / 3 | ≤ 0 | 0 s |

- **Matched competitor exposure:**
  - On W2r2 every configuration, the default included, was exposed to mod / burst / sust for 31–32 / 17–18 / 72–73 s in every seed.
  - On W1 every limit ≤ 1 GiB received the full exposure, and the default received none.
  - Pressure-period latency is therefore compared on W2r2 only.

**W1 minimum headroom (MB), seeds 71 / 72 / 73 (M3 needs ≥ 4,608):**

| Configuration | Seed 71 | Seed 72 | Seed 73 |
|---|---|---|---|
| C256 | 5,632 | **4,540** | 4,809 |
| C512 | 5,355 | 5,210 | 4,714 |
| C1024 | **4,422** | **4,427** | 4,639 |

- **C1024's shortfall is systematic:** a larger cache, plus an overshoot up to 1.95 GB.
- **C256's single shortfall is not.** C512 had 670 MB more headroom in the same seed despite a larger cache, so other processes' memory moved by more than the limit difference.
- **The robust conclusion is a family:** ≤ 1 GiB survives; 2 GiB does not keep the 4 GiB guard. 512 MiB is the frozen-rule pick within it.

## 6. TTFT and throughput (with uncertainty)

**W2r2 matched requests, each limit against the default** (n = 281, 196 in co-tenant blocks; paired block bootstrap, 95% CI):

| Limit | P50 TTFT | P95 TTFT | P95, co-tenant blocks | Throughput | Service-time median |
|---|---|---|---|---|---|
| C256 | 0.939 [0.894, 0.991] | 1.022 [0.934, 1.062] | 0.998 [0.919, 1.029] | 1.003 [0.997, 1.008] | 1.000 |
| **C512** | 0.958 [0.936, 1.001] | **1.014 [0.897, 1.069]** | 0.978 [0.853, 1.076] | **1.011 [1.004, 1.017]** | 0.988 |
| C1024 | 1.001 [0.944, 1.045] | 1.009 [0.923, 1.048] | 1.026 [0.912, 1.080] | 0.995 [0.988, 1.001] | 1.003 |
| C2048 | 1.002 [0.960, 1.062] | 1.001 [0.922, 1.066] | 0.991 [0.902, 1.073] | 0.996 [0.989, 1.002] | 1.003 |

**Absolute values (default):**
- P50 / P95 TTFT 0.23 / 1.21 s;
- 235 tokens per service-second;
- max wait 1.6 s.

**Non-inferiority rests on the CI bounds:** P95 upper ≤ 1.07, throughput lower ≥ 0.988, not on non-significance.

**W1:**
- Only survivor-only comparisons are possible (n = 34 matched), and they are descriptive.
- Limits served 449 / 449 requests, with P95 TTFT 6–10 s (queueing near saturation in blocks the default never reached).

## 7. Phase F (exploratory; not primary evidence)

Run after the primary results were committed (`c1c02f2`). Labelled exploratory and not pooled with Phase E.

**F1: fresh seed 74, W1 only, C512 / C256 / C1024** (`results/p4d4/phasef/limit_s74.json`):

| Configuration | Trips | Served | Min headroom (MB) | Cache max read (MB) |
|---|---|---|---|---|
| C512 | 0 | 153 / 153 | 5,744 | 539 |
| C256 | 0 | 153 / 153 | 5,578 | 282 |
| C1024 | 0 | 153 / 153 | **4,604** | 1,063 |

- 459 token pairs and 353 / 353 KV re-checks were identical.
- **C1024 fell short of the 4,608 MiB margin for the fourth time in four W1 runs,** so its shortfall is systematic. C256 cleared the margin with 970 MB to spare. That supports reading its single Phase E miss as background noise.
- **Exploratory reading:** 256 and 512 MiB are equivalent on stability; 1 GiB runs about 0.6–1 GB closer to the guard.

**F2: long context to 12,800 tokens under C512 / C256 / C1024** (`results/p4d4/phasef/longctx.json`; one session, 1,024-token extension steps; the default not run):

| Measure | Result |
|---|---|
| Steps completed | All, for all three limits (no headroom stop) |
| KV at 12.8K tokens | 260 MB (sliding-window layers) |
| MLX active / peak | 6.75 / 7.79 GB, identical across limits |
| Cache after each step | At the limit plus one ≈ 0.5 GB logits buffer (C512: 1,010 MB, C256: 256 MB, C1024: 1,504 MB) |
| Minimum headroom | 8.2–8.9 GB |
| Step time | 0.97 → 1.14 s per 1,024 tokens, the same at every limit |
| 16 tokens decoded at 12.8K | Identical across limits |
| Swap | 0 |
| Thermal level | ≤ 1 |

- **Exploratory reading:** on this model, longer contexts grow KV and active memory only slowly. Under a bounded cache, the long-context regime is not where memory risk lies. That weakens the case for KV-tier control on this model.

## 8. Correctness and recovery

**Correctness checks** (`P4D4_correctness.md`):

| Check | Result |
|---|---|
| Output comparisons (Phase B 803, Phase C 800, Phase E 4,701) | 6,304, **0 mismatches** |
| Live-KV re-checks under trimming | 2,494 / 2,494 |
| KV restores, fingerprint-equal, continuations identical across limits | 100 / 100 |
| Weight fingerprints | 55 / 55 |
| Exceptions, C0 included | None |

**Kept separate from correctness:**
- **request completion** (the default 34 / 449 on W1 and C2048 136 / 449, both from guard trips);
- **resource-safety completion.**
- **Not exercised:** restore under live memory pressure (no offload path in this workload).

## 9. Safety incidents and amendments

| Item | Detail |
|---|---|
| Amendment 1 (before any Phase C/E run) | Thermal drift: Phase B service time rose by 39% over 17 min, in both pass orders; OS thermal pressure reached "heavy". The response was a warm-up, a per-run speed probe, thermal sampling, a session stop at level ≥ 3 (never reached) and a balanced W2 order. Also a tracker fix (a crash at run end in the smoke run). No gate changed |
| Phase B | The default's headroom fell to 3,570 MB for about 1 s inside one recompute, because the cap acts after each request. No swap (−24 MB), pressure normal |
| Phases C/E | **8 guard trips**: Phase C default on W1 and on W2r1; Phase E default on W1 × 3 and C2048 on W1 × 3. All at headroom < 4 GiB, all with **0 swap growth**. 0 session stops, 0 co-tenant releases |
| P4-D3-style incident | **Not repeated.** No unrestricted growth probe; every default-limit stage was capped or guarded; weight checks used 32 MB slices |
| Swap | 3,557 MB at the start → 3,318 MB at the end; never above the start in any run |
| Power and heat | AC throughout; thermal pressure 0–2, never ≥ 3 |
| Privileges and processes | No root, no system-wide cache clearing. Every experiment process exited by itself (no termination needed); none remained at the end |

## 10. SSD writes (device level, all processes, IOKit; every run counted)

| Phase | Runs | Device | Process | Store (KV files, deleted) | Phase stop |
|---|---|---|---|---|---|
| A | audit | 0.326 GB | 290 MB | 0.304 GB | 1.0 GB |
| B | smoke, char | 1.397 GB | 1,084 MB | 1.135 GB | 2.0 GB |
| C | 2 smoke (1 failed), seed 61 | 1.233 GB | 17 MB | 0 | 1.5 GB |
| E | seeds 71–73 | 1.971 GB | 82 MB | 0 | 2.5 GB |
| F | seed 74, longctx | 0.336 GB | 4 MB | 0 | 1.0 GB |
| **Total** | 11 sessions | **5.262 GB** (budget 10 GB, runs refused from 7 GB) | **1,477 MB** | **1.439 GB** | — |

- **Every level is measured,** none estimated.
- **Device bytes include every process on the machine,** including background activity during the 4 hours. Most Phase B process bytes are the 12 × 87 MB KV state files of the restore segment.

## 11. Commits

| Commit | Contents |
|---|---|
| `f348f12` | Pre-registration: protocol and Phase A audit |
| `d9a32de` | Phase B results, Amendment 1, analysis code, unit tests |
| `b5c1dc5` | Freeze: Phase C, `frozen.json`, Phase B report |
| `c1c02f2` | Phase E primary results |
| `36a4804` | Reports (survival, primary, correctness), D20, docs |
| `bcfa2e0` | Phase F results, final decision |

## 12. Recommendation and next decision

1. **Recommended fixed limit: `mx.set_cache_limit(512 * 2**20)`, set before model load,** as the MLX runtime default for this project's gemma-4-E4B path on 24 GB machines.
   - Any value in 256 MiB–1 GiB is defensible on this evidence. 2 GiB is not.
   - Scale it with the device: what matters is the margin, total − (other processes + weights + active peak + limit + one buffer).
2. **Is a future cross-layer controller justified?** **Not yet, on this evidence.**
   - With the cache bounded, the remaining risk is active memory and co-tenants.
   - At this workload's sizes, KV (≤ 0.1 GB per 4.6K-token session here; 360 MB budget in P4-D2) is too small a lever for a controller to beat a static bound.
   - A controller becomes worth testing only where active or KV memory grows to a significant share of headroom: much longer contexts, many resident sessions, or a smaller-memory device. It must be tested on top of the bounded allocator.
3. **Next recommended research decision:**
   - adopt the 512 MiB default;
   - if memory control continues, pre-register a study of **active-memory and KV growth at long contexts / many sessions with the allocator bounded**, to decide whether any adaptive layer is needed;
   - otherwise close the P4 memory-control line with the static bound.
   - RL, revisit prediction, iPhone and production-server work remain out of scope.
