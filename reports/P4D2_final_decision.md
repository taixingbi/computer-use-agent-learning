# P4-D2 final decision: robust reactive memory control under real resource pressure

**Written for:** the researcher who owns this project, reviewing P4-D2 results.

**Protocol:** [docs/P4D2_PROTOCOL.md](../docs/P4D2_PROTOCOL.md). Pre-registration `c414e8e`; freeze `ba8d9b8`; Amendments 0–3. Decision entry D18 in [docs/RESEARCH_DECISIONS.md](../docs/RESEARCH_DECISIONS.md).

## 1. Decisions (frozen rules)

| Component | Decision | One-line reason |
|---|---|---|
| **Detection** | **GO** | B1–B5 pass on 3 holdout traces. 0 false triggers in negative time: inference, idle, CPU co-tenant. 18 / 18 real events detected; median 2.0 s after 1 GiB. The P4-D1 rule made 139 false triggers on the same traces |
| **Reaction** | **NO-GO** | 0 false sheds (C1 pass, against 97 for P4-D1), but C2, C3, E1, E2, E3, E5 (as coded) and E7 fail. D2 is no faster than P4-D1 and slower than a pressure-ignoring fixed budget (P95 1.35× [1.01, 1.68]). It wrote 13% less than P4-D1, short of the 20% gate |
| **Recovery** | **NO-GO by the frozen rule as coded**; every recovery measurement passed | The frozen E5 code counts LRU's 183 *unserved* requests (queue collapse, then a safety abort) as failures, which makes recovery NO-GO by the letter of §9. All recovery checks passed: Phase F 35 / 35 cases correct with 0 silent wrong; positive control 5 / 5 flagged; 954 / 954 controller restores matched the oracle fingerprint. Counting only correctness, which is how P4-D0 and P4-D1 used "failed", the rule would give GO. The stricter reading is applied, because it was frozen |
| **Overall controller readiness** | **NO-GO** | §11: reaction is NO-GO |

**In plain terms:**

- P4-D2 fixed the specific failure P4-D1 found: the controller now tells real external memory pressure from inference noise.
- It did *not* show that reacting to that pressure helps on this machine and workload:
  - the KV budget (360 MB) is too small against an 8 GB process to matter to the OS;
  - the only memory emergency came from the MLX allocator cache under recompute-heavy load, which the frozen design does not control.

## 2. Elapsed time and coverage

**Time:** 06:28–08:52 EST, 2026-12-24, about 2 h 25 min of the 7 h allowed (last engine run ended 08:41). The work stopped when it was complete. No runtime was added to fill time.

| Phase | Planned | Ran |
|---|---|---|
| A audit and pre-registration | protocol, audit | done. Gates committed before any detector result (`c414e8e`); freeze before any holdout or primary run (`ba8d9b8`) |
| B pressure detection | 2 dev + 3 holdout traces, 5 detectors | done: 2 + 3 traces, about 10 min each; 5 detectors offline; 18 holdout events |
| C real pressure | 6 scenario types | done, inside the Phase E runs: no co-tenant, CPU, moderate, bursts, high, plus a sustained-type hold (the high block) |
| D controller | D2 with hysteresis, cooldown, minimum residency, clean-first victims, verified recovery | done |
| E evaluation | 4 policies × 3 seeds | D1 and D2 × 3 seeds; FIXED × 2; LRU: 1 complete run + 1 aborted run. Seed 22 lost FIXED after LRU's safety abort, by the frozen code. Seed 23 excluded LRU for safety (Amendment 3) |
| F recovery validation | 7 cases × 5 repetitions + positive control | done: 40 cases |

## 3. Frozen gates and outcomes

| Gate | Outcome | Gate | Outcome |
|---|---|---|---|
| B1 specificity | pass (0 episodes, FPR 0.0%) | C1 no false shed | pass (0) |
| B2 sensitivity | pass (9 / 9 non-burst, 9 / 9 bursts) | C2 response | **fail** (over-budget steps from protected sessions) |
| B3 latency | pass (2.0 s; recovery 3.0 s) | C3 recovery ≤ 12 s | **fail** (12.31 s, 1 of 6) |
| B4 overhead | pass (0.6 µs update; 0.27 ms sample) | E1 P95 vs D1 non-inferior | **fail** (upper 1.38) |
| B5 vs P4-D1 | pass (0 vs 139) | E2 P95 vs FIXED non-inferior | **fail** (1.35, upper 1.68) |
| F1 no silent wrong | pass (0 / 35) | E3 writes ≤ 0.8× D1 | **fail** (0.87, upper 1.03) |
| F2 all correct | pass (35 / 35) | E4 fairness | pass |
| F3 positive control | pass (5 / 5) | E5 correctness | **fail as coded** (LRU unserved); correctness itself holds |
| F4 pressure during restore / offload | pass (5 / 5, 5 / 5) | E6 overhead | pass (0.21 ms; 0.026 ms) |
| | | E7 safety | **fail** (both events in LRU runs) |

## 4. Pressure detection (holdout, 0.31 h of negatives)

| Detector | Precision | Recall | FPR | False triggers (per h; 95% upper) | Median latency from 1 GiB | Recovery |
|---|---|---|---|---|---|---|
| **sustained (D2)** | **1.000** | 0.932 | **0.000** | **0** (0; ≤ 9.8) | 2.0 s (from command 4.75 s) | 3.0 s |
| P4-D1 external rule | 0.567 | 0.999 | 0.360 | 139 (454) | 0.0 s | 2.75 s |
| combined | 0.998 | 0.932 | 0.001 | 1 | 2.0 s | 3.0 s |
| absolute headroom | 1.000 | 0.007 | 0.000 | 0 | 23 s (2 / 9 events) | — |
| kernel pressure level | 0.429 | 0.001 | 0.001 | 1 | 35 s (1 / 9 events) | — |

- **False sheds with no co-tenant (online):**
  - D2: **0** in every policy's runs, counting the detector's false episodes in shadow mode, and 0 false sheds;
  - P4-D1 rule: 25–63 false episodes per policy, and 97 false sheds.
- **The narrow margin:** the largest filtered rise in negatives was 758 MB, against the 1,000 MB threshold.
- **The noise mechanism (new):** our own MLX memory moves between wired and anonymous pages, and our footprint swings by about ±1.5 GB. It was not non-atomic sampling: the footprint skew was always 0.

## 5. Controller latency, fairness and SSD writes

| Policy | P50 / P95 TTFT (s) | Jain | Max wait (s) | Store GB |
|---|---|---|---|---|
| LRU | 2.61 / 107 (queue collapse) | 0.49 | 132 | 0 |
| FIXED | 0.46 / 2.27 | 0.91 | 3.5 | 3.88 (2 seeds) |
| D1 | 0.61 / 2.99 | 0.89 | 6.4 | 8.76 |
| D2 | 0.64 / 3.08 | 0.87 | 5.5 | 7.59 |

- **D2 vs D1:** P95 per seed 0.99–1.03; bytes 0.87×.
- **D2 vs FIXED:** P95 per seed 1.18 and 1.01.

**SSD write accounting** (`results/p4d2/write_ledger.jsonl`, 14 records). Every engine run is counted, including the failed first probe, smokes, the terminated run and calibration.

| Level | Measured | Budget |
|---|---|---|
| Device-level, all processes (IOKit) | **26.0 GB** | 40 GB cap; runs refused from 32 GB |
| Store-level, our files | **23.2 GB** | 25 GB |
| Process-level, engine processes | 20.8 GB | — |

- **Device-level** includes model loads, LM Studio restores and every other process on the machine during runs, so it is an upper bound.
- **Process-level** is missing the terminated seed-23 run, whose process record was lost on SIGTERM. The device-level total covers it.
- **Store-level** for that run is reconstructed from its saved data, in a ledger adjustment record.
- **Not in the ledger:** git commits, reports and unit tests. Estimated at under 0.1 GB: the committed results total about 18 MB.

## 6. Recovery

Phase F results:

| Case | Path taken | Time |
|---|---|---|
| Missing state | recompute | 0.56 s |
| Truncated delta | partial restore | 0.13 s |
| Corrupted delta | partial restore | 0.13 s |
| Corrupted base | recompute | 0.57 s |
| Injected I/O failure | recompute | 0.57 s |

All are 5 / 5 correct.

- **Pressure during restore:** the active session stayed resident and correct, and 3 others were shed.
- **Pressure gone during offload:** every offload completed validly, and the budget waited exactly the 5 s cooldown.
- **Unverified control:** 5 / 5 silent wrong outputs. Verification is what prevents them.
- **In the controller:** 954 / 954 restores verified and fingerprint-matched; 0 recomputes needed.

## 7. Negative findings

1. **Reacting to real pressure did not pay on this machine and workload.**
   - D2 was slower than a fixed budget that ignores pressure, and wrote more.
   - Every policy that persists its state, FIXED included, kept kernel pressure at normal and swap flat under co-tenants up to 3 GiB.
2. **Both absolute signals the brief suggested failed as detectors:**
   - **Headroom** is dominated by our own inference: ±1.4–1.7 GB SD.
   - **The kernel pressure level** moves only near about 3–3.5 GiB of co-tenant memory.
3. **Combining detectors added a false trigger** (pressure level lingering after release) and no recall.
4. **The real memory hazard was LRU's allocator growth** (MLX cache 2.5 → 4.2 GB under recompute), which led to pressure warn and +806 MB of swap. The frozen design has no lever on the allocator cache.
5. **Design sizing failed under primary load:**
   - B_min (90 MB) was smaller than the two protected sessions (up to 132 MB) (C2);
   - cooldown plus ramp sits at the 12 s recovery edge (C3).
6. **The P4-D1 hypothesis about noise** (non-atomic sampling) was wrong.
7. **Accounting and harness issues** that P4-D2 found and fixed:
   - the co-tenant's acknowledgements lag reality, which would have understated latency (Amendment 0);
   - the false-shed metric penalised designed recovery (Amendment 1);
   - E5 as coded mixes throughput with correctness (found only when LRU collapsed; not changed).
8. **SIGINT did not interrupt the engine process.** A watchdog's SIGINT was ignored twice; SIGTERM was needed. LRU then ran for about 40 s in a no-co-tenant block before it was stopped.

## 8. Hardware and workload limitations

- One MacBook Air M5 (24 GB, fanless) and one model (gemma-4-E4B, 4-bit MLX), in a library harness rather than a server. Synthetic text; seeded synthetic traces.
- **Co-tenants:** anonymous incompressible memory up to 3 GiB, and a CPU spinner. Not tested: slow-growing, compressible or GPU co-tenants, or a second model.
- **Small sample:** 0.31 h of holdout negative time; 3 / 3 / 2 seeds for D2 / D1 / FIXED; the LRU sample is partial.
- **A small KV budget** relative to the footprint. Restore and recompute costs inferred from service times; warm restores.
- Background processes were not controlled.

## 9. Safety status

**Mains power and thermals:** AC power on all 13 engine runs; thermal limit flag 0 at every start.

**Swap:**

| Point | Swap used |
|---|---|
| Before P4-D2 | 1,596 MB |
| After the first, crashed probe (model load) | 1,915 MB |
| After the seed-22 LRU guard abort | 2,757 MB |
| End | 2,757 MB, flat through the last 4 engine runs |

The **cumulative growth from the reference point was 842 MB, inside the frozen 1,024 MB session stop.** The guard tripped once, also inside the "twice" stop.

**Safety events,** all in LRU runs:

- one co-tenant self-release at pressure warn (seed 21);
- one harness abort on swap growth (seed 22).

LRU was then excluded from seed 23 (Amendment 3).

**Other conditions:**

- No OOM, no critical pressure, no root.
- System caches never cleared.
- All state files deleted; the one empty leftover work directory was removed.
- No personal data; no paid APIs or cloud.

**LM Studio at the end:** `qwen/qwen3-vl-8b`, context 8192, parallel 4. At 08:46 EST a one-line synthetic health check returned "OK", and the model was IDLE afterwards.

## 10. Commits (local only; nothing pushed)

| Commit | Content |
|---|---|
| `c414e8e` | pre-registration: gates, dev selection rule, statistics, budgets, code |
| `ba8d9b8` | freeze: selected detector, B_cfg, high level, Amendments 0–1, audit, dev data |
| `4a2ef0f` | Phase B holdout: detection GO |
| `82e3fed` | Amendment 2 (budget-only run order) |
| `600a494` | Phase F results, Amendment 3 (safety) |
| (this commit) | Phases C/E results, real-pressure, ablation and final reports, D18, roadmap, plan, README, tiering doc |

## 11. Readiness for the next phase

**Not ready for a controller GO.** The detector is ready to reuse.

Recommended next steps; none is started, and none involves RL, iPhone or cross-device work:

1. **Control the MLX allocator cache** (`mx.set_cache_limit` and a clear-cache policy) as a first-class lever beside the KV budget. It is the memory that actually threatened the system here.
2. **Re-size the reaction:**
   - B_min of at least the protected set, adaptive to session size;
   - a shorter cooldown, or a step-wise return.

   Then re-test against the same frozen gates on fresh seeds.
3. **Test where shedding can matter:**
   - KV large relative to the footprint: long contexts, many sessions;
   - co-tenants that push a fixed budget into warn or swap.

   Only there can a reactive controller beat FIXED.
4. **More negative time** (hours, real mixed background use) to bound the false-trigger rate below about 1 per hour. Also slow-growth and GPU co-tenants, where the τ = 120 s baseline is a known blind spot.
5. **Protocol hygiene:**
   - separate throughput from correctness in E5;
   - use an admission-controlled LRU baseline;
   - log per-operation restore and recompute times.
