# P4-D4 protocol: bounded MLX allocator-cache evaluation

Status: **PRE-REGISTERED** 2026-12-24 ~13:20 EST (commit `f348f12`; an earlier draft of this line said ~13:40, which was wrong), after the Phase A audit probe (`results/p4d4/audit/audit.json`) and before any Phase B–F run. Values marked *frozen after Phase C* are set by the rules in §11 from Phase B/C data only and written to `results/p4d4/frozen.json` in a freeze commit, together with the analysis code, before any Phase E (primary) run. Nothing in §§6–11 may change after a primary outcome has been seen; later changes are amendments (§12) with reason and timing.

## 1. Question and scope

**Primary question:** can a *fixed* MLX allocator-cache limit prevent excessive memory growth and improve runtime stability without meaningful inference latency, throughput or correctness regressions?

- This is a baseline-establishment phase. No adaptive control, no detector tuning, no RL, no prediction, no iPhone, no production server.
- The question is about the **unused allocator cache**, not total process memory. Weights, live KV and in-flight temporaries are *active* memory and are not bounded by the cache limit. Every report keeps the two apart.

## 2. Evidence carried in (P4-D3, commits `ce7ee04`–`7f942a0`)

- The default allocator holds 5–6.7 GB of unused cache under the P4-D3 workload and breached a 4 GiB headroom guard within 25–45 s, with no co-tenant (3/3 seeds).
- Reactive clearing (pressure-triggered, headroom-triggered, periodic) failed its frozen gates. Clears cost 4–15 ms/GB and 88–93% of the cleared bytes were OS-visible within 0.25 s.
- A static `set_cache_limit(1 GiB)` (secondary comparator L) had 0/3 trips and served 707/707 requests. It was untuned and secondary, so it is **not** taken as established here.

## 3. Phase A audit (done before this pre-registration; `reports/P4D4_initial_audit.md`)

Sources: installed MLX 0.32.5 headers (`include/mlx/memory.h`, `backend/metal/allocator.h`, `backend/common/buffer_cache.h`), the upstream `mlx/backend/metal/allocator.cpp` at tag v0.32.5 (public source; the installed binary carries no `.cpp`), and an empirical probe in the engine Python.

| # | Question | Answer (source / probe) |
|---|---|---|
| Q1 | Cached or total? | **Cached only.** `set_cache_limit` sets `max_pool_size_`, the cap on the pool of *freed* buffers. Total use is governed separately by `set_memory_limit` (block limit) and a GC limit of 0.95 × recommended working set (≈ 18.1 GB here). |
| Q2 | Active, weights, live KV excluded? | **Yes.** Live arrays are never in the pool. Probe: active memory unchanged by trims (only +4 MB for the probe's own array); weights fingerprint, KV fingerprints and tokens identical at limits default / 1 GiB / 256 MiB / 0. |
| Q3 | Before model initialisation? | **Yes.** Set to 512 MiB before `load()`: accepted, returned the default, cache ≤ 0.03 MB during load. |
| Q4 | Synchronisation needed? | **No, for memory safety:** the setter swaps the value under the allocator mutex and trims nothing; trimming happens inside `malloc` under the same mutex and only touches unused buffers. 328 limit changes from another thread every 5 ms during inference left tokens identical (stress only). P4-D4 still changes limits only at safe points. |
| Q5 | Minimum value? | **0** (disables the cache: freed buffers are released immediately). 1 and 4096 accepted. Negative or > 2^64 values: `TypeError` (size_t). |
| Q6 | Enforced in prefill / decode / KV restore? | **Yes, at every allocation.** `malloc` trims the pool to the limit after each allocation (LRU first; if ≥ 90% of the pool must go it clears all). Probe: cache stayed near the limit in prefill, 4K extension, decode, export, restore and recompute. |
| Q7 | Transient overshoot? | **Yes, by one buffer, until the next allocation.** `free` recycles a buffer whenever `cache < limit`, so one large free can push the cache above the limit. Probe: C256 read 754 MB after a 1,024-token prefill (one ≈ 512 MiB logits buffer: 1,024 tokens × 262,144 vocab × 2 bytes); C1024 reached 1,614 MB during a recompute. Lowering the limit trims nothing until the next allocation (3,188 MB unchanged for 0.5 s, then 0 after a 64-byte allocation). |
| Q8 | Process-local? | **Yes.** The allocator is a per-process singleton. A child process saw the default (24,481,313,587 B) while the parent was at 512 MiB, and the parent's limit was unchanged after the child set 0. |

**Default cache limit:** 24,481,313,587 B (22.8 GiB) = MLX's memory limit = min(1.5 × recommended working set, 0.95 × RAM). So by default the cache is bounded only by the GC limit (≈ 18.1 GB of active + cache), which this 24 GB machine cannot spare safely.

**Background memory today:** with LM Studio unloaded and before our model load, system headroom was 15.3 GB (other processes ≈ 9.3 GB non-reclaimable, against ≈ 5.5 GB in P4-D3). After load (footprint 7.4 GB) headroom was 9.3 GB, so about 5.2 GB sits above the 4 GiB guard. Not controlled; recorded per run.

## 4. Hypotheses

- **H1 (enforcement):** with a fixed limit L ∈ {256, 512, 1024, 2048} MiB, the MLX cache stays ≤ L except for a one-buffer overshoot that disappears at the next allocation; the default configuration's cache exceeds every L under the same workload.
- **H2 (stability):** under the P4-D3 workload (W1) and real co-tenant schedules, a fixed limit avoids the guard trips the default configuration suffers, without swap growth.
- **H3 (cost):** a fixed limit adds no meaningful TTFT or throughput regression on matched requests (non-inferiority margins of §8).
- **H4 (correctness):** a fixed limit, including the tightest supported value (0), never changes a decoded token, a live KV fingerprint, a restored KV state or the weights.

## 5. Configurations

| Name | `mx.set_cache_limit` | Role |
|---|---|---|
| default | installed default (memory limit, 24.48 GB) | Baseline |
| C256 | 256 MiB | Fixed limit |
| C512 | 512 MiB | Fixed limit |
| C1024 | 1 GiB | Fixed limit |
| C2048 | 2 GiB | Fixed limit |
| C0 | 0 (cache disabled) | **Phase B/D only**: correctness and cost at the tightest supported value. Not a matrix configuration, not selectable |

- The limit is set once per run, at a safe point (serving thread, after `mx.synchronize()`), after a clear; the default is restored and the cache cleared between runs. No configuration calls `clear_cache` during a run (only the harness safety clear after a guard trip, recorded).
- All five matrix configurations are supported by the installed API (Q5). A configuration is **ineligible** only if it is unsafe in Phase B/C (it causes a session stop or a swap-growth guard trip with no co-tenant). Ineligibility is recorded, never silently substituted.

## 6. Workloads and phases

### 6.1 Phase B — fixed-limit characterisation (`experiments/p4d4/char4.py`)

- **One engine session, two passes** (pass 1 order default, C2048, C1024, C512, C256, C0; pass 2 reversed). Each configuration starts from a clear; closed loop; deterministic synthetic text.
- **Segments per configuration:**

| Segment | Content |
|---|---|
| B1 normal | One session: 512-token prefix + 10 turns (96 tokens + 16 greedy decode) |
| B2 recompute | The B1 session's full history recomputed 3 times, each followed by a turn |
| B3 long context | One session: 512 prefix, then 4 extensions of 1,024 tokens (to 4,608), 16 decode, 1 turn |
| B4 sequential | 8 new sessions (prefix 512–1,152, distinct lengths) + turn, each evicting the previous |
| B5 KV save/restore | 2 states exported (safetensors), then 4 cycles: restore both, turn + decode 16, compare |
| B6 interleaved | 3 sessions (640 prefix), 24 decode steps round-robin, token by token. True concurrent inference is **not supported** by the single-threaded mlx_vlm path; interleaving is the bounded alternative |
| B7 reuse | 4 lengths × 4 repetitions of new session + 8 decode, evicted; tokens and KV fingerprint compared with the first repetition |

- **Recorded:** MLX active / cache / peak (50 Hz tracker and 4 Hz sampler), footprint, headroom, swap, pressure; per request TTFT (prefill time), service time, tokens processed, decoded tokens, KV fingerprints; weights fingerprint after every configuration.
- **Phase B safety cap** (every configuration; only the default is expected to reach it): after any request or extension, if headroom < 5,120 MiB or footprint > 13,000 MiB, make an immediate safety clear (recorded; that configuration's growth is then censored). B3 extends in 1,024-token steps so the cap is checked between steps.

### 6.2 Phase C — safety and external competition (`experiments/p4d4/limit.py`, seed 61)

- **W1** = the P4-D3 frozen workload unchanged (`experiments/p4d3/wl.py` generator, reproduced exactly by `wl4.py`, mean gap 1.9 s): 15% new sessions (prefix 512–1,152, 11 lengths), 15% recomputes, 70% turns; ≤ 6 resident; retire past 2,048 tokens; 16 greedy decode tokens; one worker, FIFO, Poisson arrivals.
- **W2 ladder** (lower intensity, fixed now): W2r1 (prefixes {512, 768}, 5% recompute, ≤ 4 resident, retire past 1,536, gap 2.5 s); W2r2 ({512}, no recompute, ≤ 3, 1,280, 3.0 s); W2r3 ({384}, no recompute, ≤ 2, 1,024, 3.0 s).
- **Schedule** (`wl4.make_schedule`, identical for every configuration and workload of a seed): warm 5 s; 40 s with no co-tenant; then in seeded order **mod** (1,536 MiB, 33 s hold), **burst** (3 × 2,048 MiB for 6 s, 12 s apart), **cpu** (4 busy processes, 30 s, no intentional memory), **sust** (2,048 MiB, 75 s hold); then 25 s with no co-tenant. 300 s in total. A fresh co-tenant process per run.
- **Ground truth:** the co-tenant's measured footprint minus its base; the elapsed time at which it first held ≥ 90% of each block's target is recorded (actual allocation timing).
- **Seed 61 runs:** W1 for all five configurations; then the W2 ladder for `default` rung by rung (rule §11), then C256 on the selected rung.

### 6.3 Phase D — correctness and recovery

Analysis of Phase B (both passes, including C0) and of Phase C/E instrumentation. No separate engine session unless Phase B fails to run a check. Checks in §7.

### 6.4 Phase E — matched primary evaluation (`limit.py`, seeds 71, 72, 73)

- One engine session per seed: W1 for all five configurations, then the selected W2 rung for all five configurations.
- **Order balancing:** W1 order = [default, C256, C512, C1024, C2048] rotated by (seed mod 5); W2 order = the reverse of the W1 order.
- **W1** measures survival under the standard intensity. **W2** is the matched workload that the default can safely enter, so pressure-period latency is compared only where every configuration was exposed to the same co-tenant windows.

### 6.5 Phase F — optional exploratory validation

Only if Phase E justifies it; labelled exploratory, never pooled with primary evidence. No adaptive control, detector tuning, RL or predictor training.

## 7. Metrics

| Metric | Definition | Status |
|---|---|---|
| Guard trips, survival | Guard abort per run; elapsed time and block at the trip; requests served / arrived | Measured |
| Swap growth | Swap at run end (or abort) − run start | Measured |
| Warn time | Seconds with kernel pressure ≥ 2 | Measured |
| Headroom | total RAM − (wired + anonymous − purgeable + compressed), 4 Hz | Measured |
| MLX active / cache / peak | `get_active_memory`, `get_cache_memory` (50 Hz tracker and 4 Hz), `get_peak_memory` | Measured |
| Process footprint | `phys_footprint` (resident size misses Metal memory) | Measured |
| Competitor exposure | Seconds per block with co-tenant held ≥ 0.5 × target, and time to 90% of target | Measured |
| TTFT | Arrival → first token (prefill done), per request | Measured |
| Throughput | Tokens processed (prefill + decode) per second of service time | Measured |
| Allocation overhead | Paired per-request service-time ratio, matched requests (median, P90) | Measured |
| KV hits / recomputes | Turns on a resident session vs recompute requests (fixed by the trace; invariance check) | Measured |
| Allocator-cache reuse | No reuse counter in the API | **Unavailable** (inferred only from service time and cache growth) |
| Maximum wait, fairness | Max queue wait; share of requests waiting > 5 s | Measured |
| SSD writes | Device level, all processes (IOKit), per run, every run counted; process and store bytes separately | Measured |
| Correctness | §8 K | Measured |
| GPU utilisation | IOKit "Device Utilization %", 1 Hz | Measured (OS-reported) |
| Power / energy | powermetrics needs root | **Unavailable** |

**Matched requests:** request index *i* served by both configurations being compared (within the same seed and workload), before either run aborted.

**Statistics:** paired block bootstrap over matched requests (30 s blocks by arrival time, resampled jointly across seeds), 2,000 resamples, seed 4242, 95% percentile intervals. Ratios pool all valid seeds. Fewer than 30 matched requests in a comparison → **not evaluable (NE)**. Non-inferiority is claimed only from the CI bound, never from a non-significant difference.

## 8. Gates (frozen)

### 8.1 Enforcement (Phases B, C, E; per limit L)

| Gate | Criterion |
|---|---|
| **E1a** bounded | Max over every 50 Hz tracker read and every request-boundary read ≤ L + 1,152 MiB (one buffer: a 2,048-token logits array is 1 GiB) |
| **E1b** trimmed | ≥ 95% of 4 Hz samples during runs have cache ≤ L + 64 MiB |
| E1c binds (descriptive) | The default configuration's cache exceeds L in the same segment / run (otherwise the limit was vacuous there) |

### 8.2 Stability (Phase E; each limit Cx against default D)

| Gate | Criterion |
|---|---|
| **M1** survival benefit | W1: Cx has 0 trips in every valid seed **and** D has ≥ 2 trips over the seeds. If D has < 2 trips: Cx 0 trips and paired minimum-headroom gain ≥ 1,024 MiB in every valid seed |
| **M2** swap / pressure | Every Cx run (W1, W2): swap growth ≤ 32 MiB and warn time ≤ 5 s |
| **M3** margin | Cx minimum headroom ≥ 4,608 MiB in every W1 run, and in W2 ≥ D's minimum headroom − 256 MiB in every valid seed |

A seed is **valid** for a comparison if both runs completed or guard-tripped without a session stop before them.

### 8.3 Latency and throughput (Phase E, W2 matched requests; each Cx against D)

| Gate | Criterion |
|---|---|
| **L1** P95 TTFT, all blocks | Ratio Cx/D ≤ 1.10 **and** CI upper ≤ 1.20 |
| **L2** P95 TTFT, memory co-tenant blocks (mod, burst, sust) | Ratio ≤ 1.10 and CI upper ≤ 1.25; only seeds where D reached every co-tenant block without a trip count; < 2 such seeds → NE |
| **T1** throughput | Ratio ≥ 0.95 **and** CI lower ≥ 0.90 |
| L3 P50 TTFT (secondary) | Ratio ≤ 1.10, CI upper ≤ 1.25; reported, not part of the decision |

W1 matched comparisons (survivors only, before D's trip) are descriptive and never evidence of superiority.

### 8.4 Correctness (K)

- **K1 output:** 100% decoded-token identity for every request served by two configurations (Phases B, C, E), and for every Phase B repetition (B5 cycles, B7 repetitions).
- **K2 live KV:** 100% of KV fingerprint re-checks equal (Phase C/E idle checks; Phase B segment checks).
- **K3 KV restore:** 100% of restored fingerprints equal the exported ones, and continuations after restore identical across configurations.
- **K4 weights:** weights fingerprint unchanged after every configuration in every session.
- **K5 no exception** in any configuration, including C0.
- Request completion (served / arrived) and resource-safety completion (guard trips) are reported separately and are **never** counted as incorrect outputs.

### 8.5 Selection rule

Candidates = limits that pass E1a, M1, M2, M3, L1, T1 and K. If any candidate also passes L2, keep only those. **Recommend the largest (least restrictive) candidate.** No candidate → no recommended limit.

### 8.6 Decisions

| Component | GO | CONDITIONAL GO | NO-GO | INCONCLUSIVE |
|---|---|---|---|---|
| 1. Fixed-limit enforcement | E1a and E1b for all four limits in B, C and E | E1a for all four, E1b fails for some | E1a fails for any limit | — |
| 2. Memory stability | ≥ 1 limit passes M1–M3 | A limit passes M1 and M2, M3 fails | No limit passes M1, or every limit fails M2 | < 2 valid seeds |
| 3. Latency and throughput | A stability-passing limit passes L1, L2, T1 | It passes L1 and T1; L2 fails or NE | Every stability-passing limit fails L1 or T1 | L1 or T1 NE for all; or no stability-passing limit (then judged on all limits, labelled) |
| 4. Correctness | K1–K5 hold | — | Any K violation | Restore never exercised |
| 5. Overall P4-D4 | A recommended limit exists, components 1–4 are GO | A recommended limit exists, none of 1–4 is NO-GO, at least one is CONDITIONAL GO | Otherwise | Stability INCONCLUSIVE |

## 9. Safety and budgets

- **Power and heat:** AC power checked before and after every run; thermal state logged; a run is refused if a CPU speed limit is reported.
- **Isolation:** every LM Studio model unloaded before each engine run and LM Studio restored after it (`p4d0/run_mlx.sh`). No root, no system-wide cache clearing, no unrelated process touched.
- **Harness guard** (every Phase C/E run, unchanged from P4-D3 Amendment 1): abort if swap grows ≥ 64 MiB from the run start, pressure ≥ 2 for > 5 s, pressure critical, available < 3,072 MiB, or headroom < 4,096 MiB. On abort: co-tenant to 0, CPU load stopped, safety clear, 45 s cooling.
- **Phase B cap:** §6.1 (headroom < 5,120 MiB or footprint > 13,000 MiB → safety clear). No unrestricted growth probe is run in P4-D4.
- **Co-tenant:** at most 4,096 MiB; its own swap-growth release at 256 MiB; fresh per run.
- **Session stop:** no further run in an engine session after swap grew ≥ 256 MiB since the session start, or any critical pressure.
- **Phase stop (wrapper `experiments/p4d4/run_p4d4.sh`):** no new engine run if swap used is > 768 MiB above the P4-D4 reference (3,557 MiB, swap at P4-D4 start).
- **SSD writes (device level, all processes, IOKit; every run counted, including the audit, smoke, failed runs and retries):** cumulative budget 10 GB, new runs refused from 7 GB. Per-phase stops: A 1.0, B 2.0, C 1.5, D 1.0, E 2.5, F 1.0 GB.
- **Integrity checks** use 32 MB weight slices (never whole-array copies) and small KV fingerprints.
- **Files:** KV state files only in run work directories under `results/p4d4/`, deleted at the end of the run.
- **Engine shutdown:** SIGTERM (engine Python ignores SIGINT), bounded wait, verification that no experiment process remains, cleanup of work directories. No other process is signalled.
- **Finish:** restore LM Studio to `qwen/qwen3-vl-8b`, context 8192, parallel 4; verify health and idle state.

## 10. Analysis procedures

- `experiments/p4d4/analyze_char4.py`: Phase B tables, E1 in Phase B, K checks in Phase B.
- `experiments/p4d4/analyze_limit.py`: Phase C description and Phase E gates M1–M3, L1–L3, T1, E1, K, selection and decisions.
- Both are committed with the freeze, before Phase E. A post-freeze bug fix is an amendment and may not change a gate.

## 11. Values frozen after Phase C (rules fixed now)

- **W2 rung:** the first rung of the ladder (W2r1 → W2r2 → W2r3) on which `default` completed the seed-61 schedule with no guard trip and minimum headroom ≥ 4,608 MiB. If none qualifies, Phase E W2 uses W2r3, L2 is NE by rule, and the report says so.
- **Eligibility:** §5.
- Nothing else is tuned on Phase B/C data. Seeds 71–73 are fresh and unseen.

## 11a. Freeze (2026-12-24 ~14:30 EST, after Phase C seed 61, before any Phase E run)

- **W2 rung = W2r2.**
  - On W2r1 the default tripped the headroom guard at 49 s, in the first burst (3,399 MB headroom, 3.3 GB of cache, no swap).
  - On W2r2 it completed the schedule with a minimum headroom of 5,020 MiB (≥ 4,608 MiB), and C256 also completed W2r2.
- **Eligibility:** all five matrix configurations are eligible. None was unsupported or unsafe in Phase B/C. Every fixed limit completed W1 with no trip; the default tripped W1 at 29 s, before any co-tenant.
- **Primary seeds 71, 72, 73** are unseen. Orders are as in §6.4, with Amendment 1.
- **Frozen artefacts:** `results/p4d4/frozen.json` (rung, seeds, orders, SHA-256 of `limit.py`, `wl4.py`, `common4.py`, `analyze_limit.py`, `analyze_char4.py`, `run_chain_e.sh`, and the reused `p4d3/analyze_alloc.py`).

## 12. Amendments

### Amendment 1 (2026-12-24 ~13:50 EST; after Phase B and the harness smoke runs, before any Phase C or E run)

No Phase C/E run had been made and no gate had been computed.

1. **Thermal drift.**
   - **What Phase B showed:** per-configuration service time rose monotonically with session time, in both pass orders: 36.3 → 45.3 s (pass 1, default first) and 47.5 → 50.3 s (pass 2, reversed). That is +39% over 17 minutes, unrelated to the configuration.
   - **What the smoke run showed:** the OS thermal pressure level (`com.apple.system.thermalpressurelevel`, readable without root) reached 2 ("heavy"). This is a fanless machine under sustained load.
   - **Changes (none alters a gate):**
     - a 120 s closed-loop warm-up at the start of each Phase C/E session, not analysed;
     - per run, a speed probe *before* the run's limit is set: a new session, 1,024 prefill + 16 decode, default limit, cache cleared before and after. It is a configuration-independent device-speed index, and descriptive only;
     - the thermal pressure level is sampled every 5 s;
     - Phase E W2 order (§6.4) is changed from "reverse of W1" to the configuration list rotated by k2 = {71: 0, 72: 3, 73: 1}. That puts the default at W2 positions 0 / 2 / 4. Under the original rule it sat at 0 / 1 / 2, always early, which would bias every Cx/D latency ratio against the limits under drift.
     - The gates remain the raw matched ratios. A probe-adjusted ratio is reported as a descriptive sensitivity analysis only.
2. **Thermal safety stop.** No further run in a session after a thermal pressure level ≥ 3 ("trapping") is observed.
3. **Phase B safety note** (no change):
   - the default configuration's headroom fell to 3,570 MB for about 1 s inside one pass-2 recompute, because the Phase B cap acts after each request;
   - swap did not grow (−24 MB over the session), pressure stayed normal and the compressor stayed below 0.93 GB;
   - the cap then cleared 4,951 MB.
4. **Harness fix from the smoke run:** the 50 Hz tracker no longer registers an entry for the cleared tag (`None`), which crashed `limit.py` at the end of a run. Measurements are unaffected.
