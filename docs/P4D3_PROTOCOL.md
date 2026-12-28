# P4-D3 protocol: MLX allocator-cache reclamation under real memory pressure

Status: **PRE-REGISTERED** 2026-12-24, after the Phase A audit probe and before any Phase B, C, D or E run. The values marked *frozen after Phase B* are set by the rules in §11 from Phase B data only and are written to `results/p4d3/frozen.json` in the freeze commit, before any primary run. Nothing in §§6–10 may change after a primary outcome has been seen. Any later change is an amendment (§12) with its reason and timing.

## 1. Question and separation of concerns

**Primary question:** does pressure-triggered reclamation of MLX's *unused* allocator cache improve real memory stability without unacceptable latency, throughput or correctness regressions?

| Layer | Meaning in P4-D3 |
|---|---|
| **Detect** | The P4-D2 frozen detector (`results/p4d2/frozen.json`, "sustained" on `external_mb`), unchanged. |
| **React** | `mx.synchronize(); mx.clear_cache()` at a safe point. This is a reaction, **not** KV recovery: it never touches live arrays. |
| **Recover** | Only if KV state is offloaded (Phase E): checksum-verified restore with recompute fallback (P4-D2 machinery). |

Out of scope: RL, revisit prediction, iPhone, a production server.

## 2. Evidence carried in from P4-D2 (commit `06d1e84`)

- Detection GO; reactive KV shedding NO-GO; recovery correct (35/35 faults, 954/954 restores) but the frozen combined gate was NO-GO.
- With `clear_cache()` after every shed, the MLX cache still had a 95th percentile of 2.8–3.6 GB (FIXED, D1, D2), and 3.5 GB with a 5.1 GB maximum under LRU. The KV budget was 360 MB.
- A re-read of P4-D2's samples (this audit) shows the cache built up between clears, not only under LRU.

## 3. Phase A audit (done before this pre-registration; `reports/P4D3_initial_audit.md`)

- **Probe:** `results/p4d3/audit/audit.json` (MLX 0.32.5).
- **Semantics from the installed headers** (`mlx/backend/metal/allocator.h`, `backend/common/buffer_cache.h`):
  - The cache is a pool of Metal buffers whose arrays were freed. It is guarded by a mutex.
  - `clear_cache()` frees every pooled buffer. Live arrays (weights, KV) are *active*, never cached.
  - The cache limit defaults to the memory limit (22.8 GB on this machine).
- **Measured:**
  - After every clear, the cache reads 0 and active memory is unchanged.
  - Tokens, KV fingerprints and weight fingerprints are identical with and without clears.
  - 374 clears from another thread during inference gave identical outputs. This is a stress test only: policies never clear concurrently.
  - Release is OS-visible: a 6.06 GB clear dropped footprint by 6.10 GB and system non-reclaimable memory by 6.10 GB, in 61 ms.
  - No reallocation penalty for a 1,024-token prefill: 0.915 s after a clear against 0.917 s.
  - An idle cache of 6 GB was not reclaimed in 20 s without pressure.
  - Without clearing, each new-session prefill of a new length added about 1 GB of cache, up to 10.7 GB (footprint 17.9 GB). It then fell back slightly, consistent with an internal limit near active + cache ≈ 17–18 GB (inferred, not read from source).
- **Safety event in the audit:** swap grew 2,741 → 5,556 MB, with 3.21 GB of device writes in that run.
  - **Causes:**
    - my weight fingerprint cast whole arrays (7.5 GB of temporaries; now sliced to 32 MB);
    - the unbounded growth stage.
  - Pressure stayed normal (level 1), with no out-of-memory event and no co-tenant.
  - **Consequence:** every later stage that runs without clearing carries a safety cap (§9), and the swap reference is re-based to the post-audit value, with the event reported in full (§9).

## 4. Hypotheses

- **H1 (characterisation):**
  - Under the default allocator the cache grows with recompute and new-session prefills of varying size, reproducibly.
  - The OS does not reclaim it by itself without pressure.
  - Under bounded external pressure, the OS compresses or swaps memory rather than MLX releasing its cache.
- **H2 (reaction):** pressure-triggered clearing (policy C) reduces guard trips, swap growth and pressure time compared with no clearing (A), with no-pressure TTFT and throughput within the margins of §8.
- **H3 (trigger scope, secondary):** because the P4-D2 detector measures *external* pressure (`external = used − own footprint`), C does not react to self-inflicted cache growth. A trigger that also reads system state (CS) does.
- **H4 (correctness):** clearing never changes a decoded token or a live KV fingerprint.

## 5. Phase B: allocator characterisation (`experiments/p4d3/char.py`)

- **Runs:** two engine sessions, seeds 31 and 32 (different text, same structure). Default allocator inside each segment, and each segment starts from a measured clear.
- **Segments:**

| Segment | Content |
|---|---|
| S0 | Idle, 30 s |
| S1 | Normal turns on 3 resident sessions, 60 s |
| S2 | Repeated recompute of one growing history, 60 s |
| S3 | KV restore: 2 states saved once, then 10 load / evaluate / fingerprint cycles |
| S4 | Sequential new sessions, 60 s |
| S5 | Interleaved decoding of 2 sessions, 40 s. True concurrency is not run: mlx_vlm uses one thread and one Metal queue, and the audit's concurrent clears were a stress test only |
| S6 | Cache grown to ≥ 4 GiB, then idle under a co-tenant at 1,024 → 2,048 → 3,072 MiB, 20 s each |
| S7 | The Phase C/D trace, closed loop, 60 s |

- **Recorded at 4 Hz:**
  - MLX active, cache and peak memory;
  - footprint and resident size;
  - available memory, compressor, wired and anonymous memory;
  - pressure level and swap.
- **Recorded at 1 Hz:** OS-reported GPU device utilisation (IOKit).
- **Recorded per request:** TTFT, completion time and tokens.
- **Memory decomposition:**
  - weights = active memory after load;
  - live KV = sum of K/V array bytes;
  - unused allocator memory = MLX cache;
  - other = footprint − active − cache (inferred).
- **OS reclaim test (S6):** does the MLX cache counter, our footprint, resident size or the compressor change while a co-tenant holds memory and we do nothing?

## 6. Phases C and D: clearing policies under real pressure (`experiments/p4d3/alloc.py`)

- **Workload (`wl.py`):**
  - 15% new sessions (prefix 512–1,152 in steps of 64), 15% recomputes of a full history, 70% turns (96 tokens);
  - every request then decodes 16 greedy tokens;
  - at most 6 resident sessions;
  - a session is retired once its history passes 2,048 tokens;
  - arrivals are Poisson with mean gap *G* (frozen after Phase B, §11);
  - one worker, FIFO;
  - request content is independent of timing and policy.
- **Schedule:** per seed, P4-D2's structure plus a sustained block:
  - warm 5 s, then 45 s with no co-tenant;
  - then in seeded order:
    - mod (1,536 MiB, 37 s);
    - burst (3 × 2,048 MiB for 6 s);
    - cpu (4 busy processes, 40 s);
    - high (3,072 MiB, 45 s);
    - sust (2,048 MiB, 100 s);
  - then 30 s with no co-tenant.
- **Ground truth:** the co-tenant's measured footprint minus its base (P4-D2 Amendment 0).
- **Policies:** clears only at a safe point (serving thread, between requests, after `mx.synchronize()`).

| Policy | Rule | Role |
|---|---|---|
| **A** | No proactive clearing (MLX default) | Baseline |
| **B** | Periodic: every PERIOD_S = 5 s, if cache ≥ 256 MiB | Comparator |
| **C** | P4-D2 detector ON → clear if cache ≥ 256 MiB and ≥ 2 s since the last clear | **Primary** |
| CS | As C, trigger = detector ON **or** pressure ≥ 2 **or** available < 6,144 MiB (off at pressure < 2 and available ≥ 7,168 MiB) | Secondary |
| L | `mx.set_cache_limit(1 GiB)` for the run, no clears | Secondary |

- **Order:** policy order rotates by seed (rotation = seed mod 5).
- **Detector:** the P4-D2 detector is calibrated per run on 10 no-co-tenant samples and runs in every policy, so detector-on time is recorded for all.
- **Primary seeds:** 41, 42 and 43. A smoke run (plan `smoke`, seed 40, frozen copy `results/p4d3/dev/frozen_smoke.json`) only tests code. Its outcomes are not analysed.

## 7. Metrics

| Metric | Definition | Status |
|---|---|---|
| Guard trips | Harness guard abort (§9), per run | Measured |
| Swap growth | Swap at run end (or abort) minus run start | Measured |
| Pressure time | Seconds with kernel pressure ≥ 2 | Measured |
| Co-tenant attainment | Mean co-tenant footprint over the target during each block's hold; forced releases | Measured |
| TTFT, completion, wait | Per request, from arrival | Measured |
| Throughput | Tokens processed (prefill + decode) per second of service | Measured |
| Reclaimed bytes | Cache bytes before a clear; footprint drop measured right after | Measured |
| Reclamation latency | Duration of `synchronize + clear_cache` | Measured |
| Reallocation cost | Service time of the first request after a clear, against the same request under A | Measured |
| False clears | C (or CS) clears in no-co-tenant time (warm, neg_infer, cpu), excluding 12 s after a co-tenant release | Measured |
| Clear frequency | Clears per minute | Measured |
| Correctness | Decoded tokens of each request against every other policy that served it; KV fingerprint before and after every idle clear (freeze: every 4th idle clear ran 0 checks in the smoke run) | Measured |
| Energy proxy | Process CPU seconds (rusage); GPU device utilisation (IOKit). Power and energy: **unavailable** (powermetrics needs root) | Measured or unavailable |
| Controller overhead | Detector update time | Measured |

**Matched requests:** request index *i* served by both policies being compared, before either run aborted.

**Statistics:**
- paired block bootstrap over matched requests (30 s blocks by arrival time);
- 2,000 resamples, seed 4242;
- 95% percentile CIs;
- ratios are pooled over the primary seeds.

## 8. Gates (primary comparison: C against A; frozen)

| Gate | Criterion |
|---|---|
| **G1** stability benefit | Over the primary seeds: (trips_C < trips_A) **or** (swap_A ≥ 64 MiB and swap_C ≤ 0.5 × swap_A) **or** (warn_A ≥ 10 s and warn_C ≤ 0.5 × warn_A); **and** C is not worse on any of them (trips_C ≤ trips_A, swap_C ≤ swap_A + 32 MiB, warn_C ≤ warn_A + 5 s) |
| **G2** no-pressure latency | Matched requests in no-co-tenant blocks: P50 and P95 TTFT ratio C/A ≤ 1.10, CI upper ≤ 1.25 |
| **G3** throughput | Matched requests, all blocks: throughput ratio C/A ≥ 0.95 |
| **G4** pressure-block latency | Matched requests in co-tenant blocks: P95 TTFT ratio C/A ≤ 1.10 |
| **G5** false clears | Pooled C false clears ≤ 6 per hour of no-co-tenant time |
| **G6** correctness | 100% token identity on matched requests against every policy; 100% fingerprint checks equal; no exception |
| **G7** safety | No guard trip in any C run |

- **Fewer than 30 matched requests:** if a comparison block has fewer than 30, G2, G3 or G4 is *not evaluable* (NE).
- **Pressure-triggered clearing decision:**

| Decision | Condition |
|---|---|
| **GO** | G1–G7 pass |
| **CONDITIONAL GO** | G1, G6 and G7 pass, and at most one of G2–G5 fails or is NE |
| **NO-GO** | G1, G6 or G7 fails |
| **INCONCLUSIVE** | Fewer than 2 valid seeds (a seed is valid if A and C both completed or tripped, without a session stop before them) |

- **Secondary pathway (pre-registered):** CS is evaluated with the same G1–G7 against A. If C is NO-GO and CS passes G1–G7, the clearing decision is **at most CONDITIONAL GO**, with the trigger amended to CS for any later phase. B and L are descriptive comparators. If B or L meets G1 with no larger regression than C or CS, the report says the pressure trigger was not needed.

### 8a. Allocator characterisation decision (Phase A + B)

| Check | Criterion |
|---|---|
| K1 | In 100% of clears: cache = 0 afterwards, and active memory unchanged within 1 MiB |
| K2 | Median footprint drop ≥ 0.8 × cache released, for clears of ≥ 256 MiB |
| K3 | 100% token, KV-fingerprint and weight-fingerprint identity across clears (audit, Phase B and Phase C/D checks) |
| K4 | Reproducible growth: S2 and S4 end-of-segment cache falls on the same side of 1 GiB in both runs, and S4 growth per request agrees within a factor of 1.5 |
| K5 | S6 completed at least the 2,048 MiB step in both runs |

GO: K1–K5. CONDITIONAL GO: K1–K3 pass with K4 or K5 failing. NO-GO: K1, K2 or K3 fails.

### 8b. Cross-layer (Phase E)

- **Eligibility:** only if the clearing decision is GO or CONDITIONAL GO.
- **Configurations:** P4-D2 machinery (`rtc.py` FIXED and D2, COMPACT store, verified restore), 2 seeds (51, 52):
  1. FIXED with the default allocator (P4-D2's after-shed clears removed);
  2. FIXED plus the clearing trigger;
  3. D2 KV shedding only (no proactive clears; P4-D2's after-shed clears removed);
  4. the clearing trigger plus D2 bounded shedding.
- **GO:** configuration 4 has no more guard trips than any other, a P95 TTFT ≤ 1.05× the best of 1–3, and writes ≤ configuration 3.
- **CONDITIONAL GO:** as GO, but with P95 ≤ 1.10×.
- **NO-GO:** otherwise.
- **Not eligible:** NO-GO (skipped), documented.

### 8c. Correctness and recovery decision

- **GO:** K3 and G6 hold for every policy, and, if Phase E ran, 100% of full restores match their fingerprint with 0 silent wrong outputs.
- **Reported separately, not part of this gate:**
  - request completion: served / arrived, and unserved by abort;
  - recovery availability: restore against recompute fallback.
- Incomplete or unserved requests are never counted as corruption.

### 8d. Overall P4-D3 readiness

| Decision | Condition |
|---|---|
| **GO** | Characterisation ≥ CONDITIONAL GO, clearing GO, correctness GO |
| **CONDITIONAL GO** | Clearing CONDITIONAL GO (either pathway) and correctness GO |
| **NO-GO** | Otherwise |
| **INCONCLUSIVE** | The clearing decision is INCONCLUSIVE |

## 9. Safety and budgets

- **Power and heat:** AC power is checked before and after each run, and thermal state is logged (`p4d0/run_mlx.sh`).
- **Process isolation:** every LM Studio model is unloaded before each run and LM Studio is restored after it. No root, no system-wide cache clearing.
- **Harness guard (every run, every policy):** abort the run if:
  - swap grows ≥ 64 MiB from the run start;
  - pressure ≥ 2 lasts > 5 s;
  - pressure is critical;
  - available memory < 3,072 MiB.
- **On abort:**
  - the co-tenant goes to 0 and the CPU load stops;
  - a safety clear is made;
  - the engine session continues with the next policy after 45 s of cooling.
- **Phase B safety cap:** inside segments that do not clear, available < 4,096 MiB or footprint > 15,000 MiB triggers an immediate safety clear (recorded).
- **Co-tenant:** max 4,096 MiB, its own swap-growth release at 256 MiB, and its built-in pressure and available-memory guards.
- **Session stop:** no further policy in the session if swap has grown ≥ 384 MiB since the session start, or pressure was ever critical.
- **Phase stop (wrapper, `run_p4d3.sh`):** no new engine run if swap used exceeds the **post-audit reference 5,149 MiB** by > 1,024 MiB. The audit event (2,741 → 5,556 MiB) is reported and not hidden by this re-basing.
- **SSD writes (device level, all processes, IOKit; every run including smoke, failed and audit):**

| Phase | Budget |
|---|---|
| A–D | 12 GB, with new runs refused from 9 GB |
| Phase E (if run) | Total P4-D3 24 GB, with new runs refused from 18 GB |

- **Write accounting:** the audit's 3.21 GB counts. Measured device, process and store bytes are kept separately, and estimates are labelled.
- **Storage:** state files only in run work directories under `results/p4d3/`, deleted after each run.
- **Stopping:** an engine run is stopped with SIGTERM, then work directories are cleaned and the ledger reconstructed (memory note from P4-D2).
- **Finish:** restore LM Studio to `qwen/qwen3-vl-8b`, context 8192, parallel 4, then verify health and the idle state.

## 10. Analysis procedures

- `experiments/p4d3/analyze_char.py`: K1–K5 and the characterisation tables.
- `experiments/p4d3/analyze_alloc.py`: G1–G7 for C and CS against A, descriptive B and L, per-block tables.
- The analysis code is committed with the freeze. A bug fix after the freeze is an amendment and may not change a gate definition.

## 11. Values frozen after Phase B (rules fixed now)

- **Mean arrival gap G:** the mean S7 service time over both Phase B runs, divided by 0.6 (target utilisation 0.6), rounded up to 0.1 s and clamped to [0.8, 3.0] s.
- **Everything else in §§6–9 is fixed here.** Co-tenant levels are not tuned on Phase B: they are P4-D2's, plus the sustained block.

## 11a. Freeze (2026-12-24 ~11:08 EST)

- **G = 1.9 s:** mean S7 service time 1.085 s (n = 112, both runs) ÷ 0.6 = 1.81, rounded up to 1.9 s.
- **Frozen artefacts:**
  - `results/p4d3/frozen.json`, with the P4-D2 detector copied unchanged;
  - `experiments/p4d3/{alloc,wl,common,analyze_alloc}.py` as of the freeze commit.
- **Smoke run** (seed 40, `results/p4d3/dev/`): a code test only. It showed the expected mechanics:
  - A and C tripped the headroom guard at about 30 s;
  - B, CS and L served every request;
  - no swap growth.
- **One harness fix from the smoke run:** the fingerprint check now runs at every idle clear. Before, it needed a clear count that was a multiple of 4, and ran 0 times.

## 12. Amendments

### Amendment 1 (2026-12-24 ~10:55 EST; after Phase B seed 31, before seed 32 and before any Phase C/D run)

Phase B seed 31 (`results/p4d3/char/char_31.json`) exposed two safety defects and one harness defect. No policy (A, B, C, CS, L) had run, and no gate outcome was computed.

1. **Safety signal.**
   - **What seed 31 showed:**
     - Available memory stayed at 6.0–6.9 GB while our footprint grew to 15 GB.
     - Then, within 2 s, the compressor jumped from 0.5 to 11.7 GB, swap grew 720 MB and pressure went to warn.
     - Other processes' non-reclaimable memory fell from about 7.2 to 5.5 GB: the OS pushed them out.
     - Headroom (total − non-reclaimable) was about 3.1 GB at the onset. Later cycles capped at headroom 3.4–3.8 GB had no swap.
   - **So "available" does not warn of the onset, and headroom does. Changes:**
     - Phase B cap: headroom < 4,096 MiB or footprint > 14,000 MiB (was available < 4,096 MiB, footprint > 15,000 MiB).
     - Harness guard (§9): adds headroom < 4,096 MiB as a trip condition.
     - S6 guard: adds headroom < 4,096 MiB.
2. **CS trigger** (secondary policy, never run): available memory is replaced by headroom. The trigger is now on at headroom < 6,144 MiB, off at ≥ 7,168 MiB, with the same thresholds. Reason: point 1.
3. **Co-tenant lifetime.**
   - **The defect:** the co-tenant measures swap growth from its own start. In seed 31 it released itself at 473 MB of growth during S4 (caused by our own cache), so it held nothing during S6.
   - **Changes:**
     - The co-tenant is now started fresh at S6 (Phase B) and for every policy run (Phases C/D).
     - **Seed 31's S6 is invalid.** K5 stays as pre-registered (seeds 31 and 32), so K5 fails, and characterisation can be at most CONDITIONAL GO.
     - "Completed the 2,048 MiB step" is coded as "the co-tenant held ≥ 90% of it". That is stricter than before.
4. **Known limitation, not changed:**
   - In S2, the S1 histories were already about 4,000 tokens, so S2 ran a single 4K recompute (cache +4.0 GB).
   - The script is unchanged for seed 32, so the two runs stay comparable.

## 13. Results (after the primary runs; no change to §§1–11)

- **Decisions** (`reports/P4D3_final_decision.md`):
  - characterisation: CONDITIONAL GO;
  - pressure-triggered clearing: NO-GO (C and CS);
  - cross-layer: NO-GO (not eligible, not run);
  - correctness: GO;
  - overall: NO-GO.
- **Post-freeze descriptive analysis**, not a gate: `experiments/p4d3/analyze_blocks.py`, including a lagged OS-visible release measure.
