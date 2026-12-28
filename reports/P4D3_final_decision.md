# P4-D3 final decision: MLX allocator-cache reclamation under real memory pressure

**Dates and protocol:** 2026-12-24, 10:28–12:09 EST (1 h 41 min). Protocol `docs/P4D3_PROTOCOL.md`: pre-registered at `ce7ee04`, Amendment 1 at `583b22a`, frozen at `a8c8484`.

## 1. Decisions

| Component | Decision | Basis (frozen rules, §8 of the protocol) |
|---|---|---|
| 1. Allocator characterisation | **CONDITIONAL GO** | K1–K4 pass; K5 fails (the external-competition step never reached 2,048 MiB held in either run) |
| 2. Pressure-triggered clearing | **NO-GO** | C fails G1 (3 against 3 trips, no swap or warn difference) and G7 (3 trips). G4 is not evaluable. The secondary CS also fails G1, G5 and G7 |
| 3. Cross-layer controller | **NO-GO (not eligible; not run)** | Phase E required clearing GO or CONDITIONAL GO, so `reports/P4D3_cross_layer_ablation.md` was not produced |
| 4. Correctness and recovery | **GO** (correctness); **recovery not exercised** | 0 token mismatches over all matched requests; 123 / 123 KV fingerprint checks; weights and live KV intact across every clear (audit, Phase B). No KV offload ran in P4-D3, so recovery was not exercised |
| 5. Overall P4-D3 readiness | **NO-GO** | Clearing NO-GO |

**Answer to the primary question.** Pressure-triggered reclamation of MLX's unused allocator cache did **not** improve memory stability on this machine:
- The risk was **self-inflicted**. The default allocator held 5–6.7 GB of unused cache and breached the 4 GiB headroom safety margin within 25–45 s, with no co-tenant.
- A trigger on external pressure (the P4-D2 detector) never fired.
- A trigger that also reads headroom (CS), and periodic clearing (B), survived longer but still tripped under 2–3 GiB co-tenants in every seed.

**The exploratory finding worth carrying forward** comes from the secondary comparator L, a *static* `mx.set_cache_limit(1 GiB)`:
- 0 / 3 trips and 707 / 707 requests served;
- cache ≤ 1.06 GB, footprint ≤ 10.2 GB, headroom ≥ 4.6 GB;
- no measurable latency or throughput cost.

This is not a confirmed result: L was secondary and untuned.

## 2. Coverage

| Phase | Runs | Result |
|---|---|---|
| A audit | 1 engine probe (MLX 0.32.5 semantics, integrity, stress, growth, OS visibility, reallocation) | `P4D3_initial_audit.md` |
| B characterisation | 2 engine sessions × 8 segments (idle, normal, recompute, restore, sequential, interleaved, external competition, mixed) | `P4D3_allocator_characterization.md` |
| Smoke | 1 session × 5 policies × 90 s (code test, not analysed) | `results/p4d3/dev/` |
| C + D primary | 3 seeds × 5 policies (A, B, C, CS, L) on the frozen trace and real co-tenant schedule. Every policy ran in every seed | `P4D3_cache_clearing.md`, `P4D3_pressure_results.md` |
| E cross-layer | Not eligible | — |

- **Engine runs:** 7 in total (audit, 2 characterisation, smoke, 3 primary).
- **Not run:**
  - true concurrent inference (single-threaded mlx_vlm; interleaving instead);
  - pressure deeper than a headroom of 4 GiB (by design);
  - Phase E.

## 3. Frozen gates and outcomes

| Gate | C (primary) | CS (secondary) |
|---|---|---|
| G1 stability benefit | **FAIL**: trips 3 against 3, swap 0 against 0, warn 0 against 0 | **FAIL**: the same |
| G2 no-pressure TTFT (P50 / P95, CI upper) | pass: 0.99 [≤ 1.18] / 1.02 [≤ 1.08] | pass: 0.96 [≤ 1.18] / 1.01 [≤ 1.07] |
| G3 throughput | pass: 0.99 | pass: 0.98 |
| G4 pressure-block TTFT | not evaluable (A served no co-tenant-block request) | not evaluable |
| G5 false clears | pass: 0 / h | **FAIL**: 120 / h (8 headroom-triggered clears without a co-tenant) |
| G6 correctness | pass | pass |
| G7 no guard trip | **FAIL**: 3 | **FAIL**: 3 |

| Characterisation check | Result |
|---|---|
| K1 | 46 / 46 |
| K2 | 0.88 |
| K3 | 8 / 8 |
| K4 | same side, same side; growth ratio 1.05 |
| K5 | **fail** in both runs |

- **K5 failed in both runs:**
  - seed 31: the co-tenant had released itself during S4, which is a harness defect;
  - seed 32: the headroom guard stopped the step at about 2 GB held.

## 4. Active versus cached MLX memory

| Component | Size |
|---|---|
| Weights (active after load) | 6,486 MB |
| Live KV and temporaries during work | +0.2 to +0.9 GB above weights |
| **Unused allocator cache, default allocator** | 0 at idle. Mixed workload: P50 2.4 GB, P95 5.0 GB, max 6.7 GB before the guard tripped. Unguarded audit: up to 10.7 GB (footprint 17.9 GB) |
| Growth per new-size prefill | 640–670 MB (seeds within 1.05×). A 4K recompute adds about 4.0 GB. Turns on resident sessions grow it slowly. KV restore loads barely grow it |
| Other process memory | About 0.9 GB (inferred: footprint − active − cache) |

- **Why it grows:** cached buffers are reused only for requests between their size and min(2× size, size + 2 pages) (installed `buffer_cache.h`). Prefills of varying length therefore keep adding pool entries.
- **Where it stops:** the pool trims itself only near active + cache ≈ 17–18 GB (inferred). Other processes held 10.3 GB, so that limit is beyond what this 24 GB machine can spare.

## 5. Reclaimed bytes and OS-visible release

| Measure | B | CS |
|---|---|---|
| Cache counter released (3 seeds) | 110.8 GB | 182.0 GB |
| Footprint fall at the next sample, median per clear | 0.93 | 0.88 |

- **The footprint read immediately after a clear understates the release.** For clears under 8 ms it showed only about 12%, because the release is asynchronous: it completes within ≤ 0.25 s.
- **Clear latency:** about 4–15 ms per GB; max 73 ms (primary) and 274 ms (an 8 GB Phase B safety clear).
- **Audit:** a 6.06 GB clear dropped footprint 6.10 GB and system non-reclaimable memory 6.10 GB.

## 6. Swap and memory pressure

- **No primary run grew swap or reached kernel warn.** The headroom guard (4 GiB) stopped runs first, so trips and survival time are the stability metric.
- **Where swap did occur, it came from unguarded default-allocator growth:**
  - the audit: 2,741 → 5,556 MB;
  - Phase B seed 31 S4: +720 MB, compressor 0.5 → 11.7 GB, pressure warn.
  - The onset came at a footprint of about 15 GB and a headroom of about 3.1 GB, while "available" memory still read 6 GB.
- **At the onset the OS took memory from other processes** (their non-reclaimable memory fell by about 1.7 GB) rather than from MLX's idle cache.
- **The co-tenant's attainment** under every surviving policy was 0.89–0.98 of its target, with no forced release.

## 7. TTFT and throughput

- **On matched requests,** every clearing policy and L were within noise of A and of each other:
  - P95 TTFT ratios 1.01–1.06;
  - throughput 0.98–1.00;
  - reallocation after a clear: median 1.00, P90 1.05.
- **The queueing tail dominates:** P95 TTFT 3–8 s under co-tenants at a utilisation of about 0.6, for every policy alike.

## 8. No-pressure regressions

- **None beyond noise.** The P4-D2 detector had 0 s on-time in no-co-tenant blocks for every policy, while our own cache swung by gigabytes.
- **The widest interval:** L/A P50 TTFT, upper bound 1.34, from n = 53 requests in the first minute.

## 9. Does the OS reclaim the allocator cache automatically?

**No, within the range tested safely.**
- An idle 6 GB cache was unchanged for 20 s.
- Under a co-tenant of 1–2 GiB, the MLX cache (4,355 MB), our footprint and the compressor were unchanged until the guard stopped the step.
- At the seed 31 swap onset, the OS compressed and swapped other memory, and the MLX cache counter never moved.
- MLX has no OS-pressure hook.

## 10. Was cross-layer integration justified?

**No.**
- The frozen eligibility rule failed.
- Substantively, a reactive clear at request boundaries cannot beat sub-second 2 GiB bursts while seconds of cache build up.
- A static bound did better than any reaction.
- KV-budget shedding was already shown in P4-D2 to be a small lever (360 MB against 6–7 GB of cache).

## 11. Safety

| Event | Detail |
|---|---|
| **Audit swap event** | Swap 2,741 → 5,556 MB and 3.21 GB of device writes, from my unbounded growth stage and a weight fingerprint that cast whole arrays. Pressure stayed normal and no OOM occurred. Corrected before any further run: sliced fingerprint, safety caps, re-based swap reference (protocol §3, §9) |
| Phase B seed 31 S4 | +646 MB swap and a brief warn under the original "available" cap. This prompted Amendment 1 (a headroom cap) |
| Primary | 12 guard trips (A, C, B and CS, 3 each), all at headroom < 4 GiB, with 0 swap growth. 0 session stops. 0 co-tenant safety releases. Swap at the end: 4,530 MB (below the post-audit reference of 5,148 MB) |
| Power and heat | AC power and no thermal limit on every run |
| Privileges | No root and no system-wide cache clearing |
| Engine processes | None needed terminating |

**LM Studio** is restored to `qwen/qwen3-vl-8b`, context 8192, parallel 4. It is IDLE and answered "OK" to a health prompt.

## 12. SSD writes (device level, all processes, IOKit; every run counted)

| Run | Device | Process | Store |
|---|---|---|---|
| audit | 3.208 GB | 0.06 MB | 0 |
| char31 | 1.013 GB | 158 MB | 0.166 GB |
| char32 | 0.249 GB | 160 MB | 0.168 GB |
| smoke40 | 0.104 GB | 2 MB | 0 |
| alloc_s41 / s42 / s43 | 0.200 / 0.223 / 0.238 GB | 6–8 MB | 0 |
| **Total** | **5.236 GB** (budget 12 GB, runs refused from 9 GB) | **341 MB** | **0.334 GB** |

- **All three levels are measured,** none estimated. Device bytes include swap-out and every other process on the machine.

## 13. Negative findings and limitations

1. **The external-pressure detector is blind to self-inflicted pressure,** by construction.
   - C equals A run for run, with trip times within 1 s.
   - The pre-registered question (pressure-triggered clearing) had the wrong trigger for the actual hazard. That was foreseeable from the audit and was recorded as H3 before any run.
2. **The gates assumed A would survive long enough to compare under pressure.**
   - It never reached a co-tenant block, so G4 was not evaluable for every policy.
   - The pressure-block comparisons are therefore descriptive: L, B and CS against each other.
3. **The guard sets the outcome scale.**
   - Stability is "breached a 4 GiB headroom margin", not swap or OOM.
   - Deeper tests would require inducing swap, which is not allowed.
4. **The OS-visible release metric needed a lag.** The immediate read understates fast clears. The lagged estimate was added after the freeze (descriptive).
5. **One machine, one model,** with uncontrolled background memory (about 5.5 GB, varying by about 1 GB).
6. **L is untuned and secondary.** Its success needs confirmation on fresh seeds and other workloads.

## 14. Commits

| Commit | Contents |
|---|---|
| `ce7ee04` | Pre-registration and Phase A audit |
| `583b22a` | Phase B seed 31 + Amendment 1 |
| `a8c8484` | Freeze, Phase B results, smoke |
| `1b4311a` | Primary results, reports, decision D19, documentation |

## 15. Next recommended research decision

**Make a static MLX cache bound the default runtime configuration, and confirm it in a pre-registered study before any further reactive control.** A proposed P4-D4:

1. Confirm L on fresh seeds:
   - cache limits {256 MiB, 512 MiB, 1 GiB, 2 GiB};
   - the frozen P4-D3 co-tenant schedule, plus longer contexts.
   - Primary endpoints: guard trips and headroom. Non-inferiority on matched TTFT and throughput, against a *surviving* baseline (L at 1 GiB), not A.
2. Then, only if a bound is confirmed, re-test KV-budget shedding and verified recovery *on top of* the bounded allocator. That is P4-D2's design, without the allocator confound, and possibly where KV is larger relative to the footprint.
3. Keep the P4-D2 detector for *external* pressure (0 false-on time again here). Add a headroom signal for *self* pressure, not "available".

RL, revisit prediction, iPhone and production-server work remain out of scope.
