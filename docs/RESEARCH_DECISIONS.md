# Research decisions

Decisions taken after an experimental gate. Each one records the evidence it rests on and what it does *not* claim. Gate definitions and frozen protocols are never edited after the fact.

## D1 (2026-12-17): proceed with P3-C using fixed resource limits

**Context.** P3-R (`reports/P3R_dynamic_resource_pressure.md`, frozen protocol `docs/P3R_PROTOCOL.md`) ended with:

| Gate | Result |
|---|---|
| G-R1 | Not met |
| G-R2 | Met |
| G-R3 | Not met |
| G-R4 | Met |

This combination is **not covered by the pre-registered decision rules**:
- GO needs all four gates.
- CONDITIONAL GO needs G-R1.
- NO-GO needs G-R4 to fail, or both G-R1 and G-R2 to fail.

The gate definitions stay as frozen. P3-R is recorded as *not passed under any pre-registered rule*, not as a passed gate.

**Decision (by the user, on the recommendation in the P3-R report).** This is a subsequent research decision, not a gate outcome.
- **GO** for cache-aware adaptive context selection (P3-C), with resources handled as fixed limits:
  - a prompt-length cap and memory headroom from the P3-R R3 measurements;
  - the existing safety guards.
- **Deferred, not abandoned:** reactive and predictive resource-aware controllers. Revisit them when realistic workloads produce measurable resource contention, for example multi-session cache contention, agent or tool workloads, or a smaller-memory device.

**What the evidence does and does not show.** P3-R found no detectable effect of memory pressure on latency, cache residency or ordering benefit *within the tested safe range* (≤ 2 GiB competing load, pressure level 1, no swap growth, one device and model, AC power). It does **not** establish that memory pressure is irrelevant. Severe pressure, swapping, smaller-memory devices, battery power and larger concurrent workloads were not tested.

**Execution order after P3-C** (user decision):
1. Cache-aware adaptive memory controller (P3-C)
2. Dynamic memory lifecycle management
3. Memory update and cache invalidation
4. Multi-session cache contention
5. Single personal-agent integration
6. Multi-agent and orchestrator integration
7. Tool integration, including controlled computer use
8. Cross-device generalisation on the Mac mini

Memory management remains the research focus. Agents, orchestrators and tools are progressively more realistic evaluation environments.

## D2 (2026-12-18): accept the P3-C NO-GO; start P3-L (dynamic memory lifecycle)

**Gate outcome.** P3-C's frozen gate gave **NO-GO for the adaptive controller** (`reports/P3C_adaptive_context_selection.md`):

| Criterion | Result |
|---|---|
| C1 vs `topk` | Failed: accuracy non-inferiority not shown, lower CI −0.075 |
| C2 vs `full` | Failed: latency ratio 1.20, above the 1.10 margin |
| C3 safety | Met |

The controller showed no detectable gain over `stable`.

**Decision (by the user).**
- The pre-registered NO-GO is accepted as is, and every negative finding and frozen artifact is kept.
- P3-C2 (a reset-cost variant) is **not run** at this stage.
- `stable` and `hybrid` become the primary practical baselines.
- The priority is practical memory management for a personal agent, not forcing a positive result from the adaptive controller.

**Next phase.** P3-L, dynamic memory lifecycle (`docs/P3L_PROTOCOL.md`). It merges roadmap items 2 (lifecycle) and 3 (update and cache invalidation) from D1. It starts with the infrastructure (P3-L1) and a dev-only smoke test. No held-out run happens until the protocol, statistics and success criteria are frozen. Resource limits stay fixed (10K cap and the existing guards), and resource-pressure control stays deferred under D1.

**Roadmap after P3-L:**
1. Multi-session cache contention
2. Single personal-agent integration
3. Multi-agent and orchestrator integration
4. Tool integration and controlled computer use
5. Cross-device generalisation on the Mac mini

No RL; no push.

## D3 (2026-12-20): close P3-L on the frozen held-out results; start P3-K (local knowledge store)

**Accepted as frozen** (`reports/P3L_heldout.md`, commit `1647ea3`). No gate is changed and no experiment is rerun.

| Item | Decision |
|---|---|
| G-L1 semantic deletion | **NO-GO**. Only exact and canonical deletion with provenance (`prov`) is claimed, and only descriptively. |
| G-L2 memory update handling | **GO** (`append`) |
| G-L5 temporal resolver | **GO** |
| LongMemEval external checks (G-L2x, G-L5x) | Passed, but **uninformative**: extraction coverage was insufficient (51 of 85 questions had no lineage) |
| Adaptive retention policies (`recency`, `frequency`, `cost_aware`) | **Rejected** |
| Retention baselines | `stable` and `hybrid` remain the practical baselines |

**Operating rules from P3-L.**
- **Ordinary memory updates use `append`.** Budget-triggered compaction (`append_cb`) is used where the block budget or historical questions matter.
- **Explicit deletion is never handled by `append` alone.**
  - A deletion rebuilds the affected working context from the store after the cascade.
  - Deletion and memory integrity override cache reuse.

**Unresolved issues, preserved as open:**
1. Semantic deletion and alias recognition. `sem_llm` misses alias references, and only oracle links reach zero leakage.
2. Historical-accuracy loss under `append` (−0.13 against `rebuild`), and its higher deleted-probe disclosure.
3. Knowledge-time (transaction-time) reasoning (0.16 in every arm).
4. Insufficient update-aware extraction coverage.

No further P3-L optimisation round is started.

**Next phase: P3-K, a lightweight local knowledge store (local RAG).** It comes before the multi-session experiments. The approach is practical first; paper novelty is not prioritised at this stage.

**Four layers, kept distinct:**
1. **Long-term memory:** personal facts, preferences, history, versions. Unchanged.
2. **Local knowledge store:** documents, chunks, embeddings, metadata. New.
3. **Working context:** recent turns, task state, retrieved evidence.
4. **KV cache:** runtime state of the inference engine, not persistent storage.

**Roadmap after P3-K:**
1. Multi-session cache contention
2. Dynamic memory pressure under realistic multi-session workloads
3. Single personal agent
4. Multi-agent and orchestrator
5. Tools and controlled computer use
6. Cross-device on the Mac mini

Memory management remains the subject. No RL; no Mac mini runs yet; no push.

## D4 (2026-12-21): accept the frozen P3-K NO-GO; start P4 (cross-layer resource-aware memory management) with P4-A

**P3-K is closed on its frozen held-out result: NO-GO** (`reports/P3K_heldout.md`, commit `d8c7d87`).
- The frozen protocols, raw results and reports are kept unchanged.
- No held-out experiment is rerun and no gate is changed after the fact.
- **Unresolved measurement issue:** I1. Post-hoc, the ground-truth matcher appears to count short removed-document numbers when they match the day of a memory date stamp. This stays unresolved; the gate stays failed.
- **Not claimed:** statistical superiority of dense retrieval over BM25 (H1 failed).

**Engineering defaults carried forward (provisional, not proven claims):**
- dense retrieval (Nomic + FAISS Flat);
- the memory-augmented document query;
- retrieve every turn with 4,096 evidence tokens at 25/75 memory/document as the **baseline**;
- the stable memory block kept as a latency–accuracy trade-off;
- conversation-history invalidation enabled.

No further time goes into optimising retrieval algorithms in P4.

**P4 roadmap** (`docs/P4_ROADMAP.md`): nine directions, in this order:
1. resource probing and observability;
2. multi-session cache contention;
3. cross-component contention;
4. tier-based memory management;
5. cross-layer adaptive controller;
6. fault tolerance and recovery;
7. multi-agent and tool integration;
8. RL;
9. cross-device.

Normal resource management and recovery stay in one project; the paper scope follows the evidence.

**Now:** only **P4-A** (`docs/P4A_PROTOCOL.md`), on development data, ending at its development gate.

**Deferred until after the P4-A review:**
- the full P4-B experiment (designed, not run);
- any controller;
- any RL.

RL in particular is deferred until observational experiments and deterministic baselines exist, and a contextual bandit comes before full RL if decisions are independent across requests.

No Mac mini runs; no push.

## D5 (2026-12-21): record the two P4-A follow-ups; P4-B design constraints proposed, P4-B not started

**Background memory** (`reports/P4A_bgcheck.md`, commit `2a407ef`): 2,048 MiB of incompressible background allocation had no practical effect on cold prefill. Probe TTFT ratio 0.997 [0.982, 1.011], interleaved ABBA/BAAB, display awake. The P4-A W5/W6 slowdown is attributed to run order (time under load), not to memory. Not claimed: any memory-contention effect at ≤ 2 GiB.

**Thermal soak** (`reports/P4A_thermal_soak.md`, protocol `docs/P4A_THERMAL_PROTOCOL.md`). Pre-registered decisions:

| Question | Result | Decision |
|---|---|---|
| Drift | +4.4% per 30 min [+0.8, +8.3] | inconclusive |
| Cooling level | 0.974 [0.952, 0.995] | absent at the 5% threshold |
| Gap recovery | 0.983 [0.960, 0.998] | absent |
| First-of-block | 1.049 [1.026, 1.078] | inconclusive |

**Post-hoc only, not used to change any decision:**
- one slowdown episode (+10–17% prefill, +33–38% first-of-block, decode +1.5%) during the longest near-continuous stretch, reversed after one 60 s gap;
- the 60 s-gap schedule held prefill within ±1% for 32 minutes.

Thermal throttling remains a hypothesis consistent with both runs. It is **not confirmed**: no temperature or clock was measured, and the OS thermal state alone is not sufficient.

**Proposed for P4-B** (`reports/P4A_thermal_soak.md` §6), **pending approval:**
- a duty-cycle-limited schedule (about 50 s of work, then 60 s idle);
- interleaved, counterbalanced short blocks;
- a sentinel cold probe per block with a pre-registered flag rule;
- the first request after a gap treated separately;
- time-under-load covariates;
- cached and cold requests analysed separately;
- the 10,000-token cap unchanged (contexts up to 8K).

No GO is claimed. P4-B, the controller and RL have not started. No push.

## D6 (2026-12-21): P4-B protocol proposed (design only; no GO, not run)

**Proposed:** `docs/P4B_PROTOCOL.md`, `docs/P4B_MEASUREMENT_PLAN.md` and `reports/P4B_design_review.md`. This entry records the proposal only.

**Scope of the proposal:**
- logical sessions with one request in flight;
- prompts of 2K, 4K and 8K tokens (the 10,000-token cap is unchanged);
- the duty-cycle, sentinel and first-after-idle controls from D5.

**Primary set** (confirmatory, 2 reps, 3 experiment sessions of ≤ 45 minutes): isolated baseline + round-robin + Zipf × N {2, 4, 8} × L {2K, 4K, 8K}.

**Exploratory set** (after the primary review): SEQ and BURST at 4K/8K, plus round-robin at N = 6 and 16.

**Pre-registered rules:**
- contended if residency R ≤ 0.90 (CI upper < 0.95) and the TTFT ratio to the isolated baseline T ≥ 1.25 (CI lower > 1.10);
- gates: G1 integrity, G2 no memory-pressure confound, H2 frozen P2-G agreement ≥ 95%, H1 class agreement ≥ 90% on non-borderline cells.

**Design-time prediction** (frozen P2-G, `results/p4b/feasibility.json`): no contention at 2K or at N ≤ 4; 8K round-robin collapses to 0 residency at N = 6–8; 4K × 8 round-robin is borderline.

**Runtime check:** the server log exposes per-request cached tokens and aggregate disk-store counters only. Per-session eviction is inferred, never observed.

**Requires approval before anything runs:**
- the design split and the extra N levels;
- thresholds and gates;
- the thermal controls;
- the request mix;
- the time plan;
- deferral of the concurrency sub-study.

No controller, no RL, no push.

## D7 (2026-12-21): P4-B conditionally approved; smoke gates not passed; stopped for review

**Approval and amendment:** the P4-B protocol was conditionally approved. Amendment 1 (`docs/P4B_AMENDMENT_1.md`) makes these changes:
- observed residency comes only from server-reported cached tokens;
- H1 and H2 are evaluated separately;
- the estimator stays frozen;
- a sentinel on/off development check is added;
- eight smoke gates are defined.

**Smoke result** (`reports/P4B_smoke.md`): S2, S4, S5, S6, S7 and S8 PASS. S7 passed after a disclosed gate-code input fix.

**S1 and S3 FAIL.** The server reuses the token prefix of an immediately preceding *short* request (warm-up): 27 tokens for an identical warm-up, and 5 template tokens for the request after any warm-up. Disk-chunk records were not displaced, and P2-G matched 56/56 session requests.

**Also found:** the cool-baseline sentinels are about 7% slow (first after load or idle), so the thermal flag as designed is insensitive.

**Not run:** the sentinel development check and the primary run. Proposed changes P1–P5 await review.

## D8 (2026-12-21): Amendment 2 (P1, P2, P4) applied; smoke re-run passes all eight gates

**Changes** (`docs/P4B_AMENDMENT_2.md`, written before the re-run):
- **P1:** "cold" means fewer than 256 cached tokens (no chunk restored); token-level reuse is recorded separately.
- **P2:** H2 compares chunk-level restores; exact-token agreement is also reported.
- **P4:** a warm-up precedes each cool-baseline sentinel.
- **Not adopted:** P3.

**Re-run** (`results/p4b/smoke2/`): S1–S8 all PASS. Block sentinel ratios 0.994–1.001 (0.93 before P4). The first smoke run and its failed evaluation are kept unchanged.

**Next, needing a go-ahead:** the sentinel on/off development check (Amendment 1 §3). The primary run has not started.

## D9 (2026-12-21): Sentinel on/off check is material; primary run not started

**Run** (`results/p4b/sentinel_dev/`, development data). It was valid on every count:
- 206/206 requests aligned; 0 errors; no stops;
- memory pressure ≤ 1, no swap growth, thermal state 0, AC power, no block flagged.

**Result** under the materiality rule of Amendment 1 §3: material.
- **4K×8 RR changes class:** partial with the sentinel (T 1.244), not contended without it (T 1.009). R = 1.00 in both, so the sentinel slows restores (0.35 s vs 0.28 s) without lowering reported residency.
- **8K×4 and 8K×6** keep their class.
- **Caveat:** one repetition, and the 4K×8 pair's order (ON first) is confounded with condition.

**Decision.** Stop before the primary run. The sentinel is to be redesigned, with a new on/off check, after review. The user had authorized unattended continuation *only* if no gate failed and the sentinel did not change classification. That condition is not met, so the primary run was not started.

**Also recorded:**
1. **Estimator adequacy (development data, not H2 evidence).** The frozen P2-G estimator agrees at 8K (1.00) but at 4K only 0.40 at chunk level. It predicts total eviction for 4K×8, where the runtime kept everything. The estimator is unchanged.
2. **Guard gap.** The P4-B guards in the smoke and sentinel runs did not call `Runner.checks()`. The samples show it would not have fired.
3. **Runner hardening for the primary run, not yet used:**
   - `Runner.checks()` before every request;
   - exact runtime check at start and after each cell;
   - per-cell server-log verification with a checkpoint;
   - no overwrite and no automatic resume;
   - sleep detection on probes;
   - 45-minute hard cap;
   - pre-registered primary analysis code, dry-run on smoke data only.

## D10 (2026-12-21): End-of-block sentinel passes the counterbalanced check; estimator diagnosed; safety guards verified

**Review decisions on D9:**
- end-of-block sentinel selected for testing;
- counterbalanced 4K×8 check;
- estimator diagnostic without refitting;
- safety-guard verification.

**Amendment 3** (`docs/P4B_AMENDMENT_3.md`) was committed before any data (`10e630c`).

**Counterbalanced check** (`reports/P4B_sentinel_cb.md`): **PASS (not material).**
- Validity: 330/330 aligned; no stops; runtime exact after 12 resets; `Runner.checks()` before every request.
- Result: pooled class not contended under both conditions; ΔR = 0; pair classes identical 4/4; Λ = 1.012 [0.996, 1.026]; carry-over Λ = 1.018 [1.002, 1.033], below the 1.10 bound.

**Estimator diagnostic** (`reports/P4B_estimator_diagnostic.md`; dev data; no parameter changed):
- Chunk-level agreement: 2K 1.00, 4K 0.40, 8K 1.00. All errors are under-predictions in 4K×8 RR.
- Cause: the fitted 1,600 MiB budget against the runtime-reported 1,792 MiB cap. The post hoc replay at 1,792 agrees on all dev requests; it is diagnostic only.
- The design-time feasibility study omitted chat-template tokens. With real prompt lengths, the frozen estimator predicts R = 0.00 for 4K×8 RR in the primary plan, so the cell will be scored, not borderline.
- **The primary protocol stays valid as a falsification test.** The observed outcomes are estimator-independent. H2 is projected to fail at 4K. H1 can pass at about 0.94 with the key cell wrong, so it must be reported with its per-cell disagreements.
- A fresh-data validation study (P4-B-V) is proposed, not run.

**Safety verification:** `tests/integration/test_p4b_safety_guards.py`. Every guard drives the real runner to a stop before dispatch:
- memory pressure, available memory, swap growth (SafetyGuard and the P4-B guard);
- power-source change, battery policy;
- thermal critical, thermal serious twice;
- model configuration (after a cell and after a reset);
- server-log matching, duration cap, system sleep.

Live invocation counts are recorded in `guard_checks.json`.

**Next (user authorization of 2026-12-21, evening):** all conditions are met (sentinel not material, guards verified, protocol valid as a falsification test). The approved primary run proceeds unattended, with the end-of-block sentinel, and stops for review afterwards.

## D11 (2026-12-21/22): P4-B primary run complete; G1 and G2 pass, H2 fails, H1 not supported

**Run:** three sessions, 22:08–23:46, under the user's overnight authorization, after D10's conditions were met. End-of-block sentinel. Integrity:
- 826/826 requests aligned;
- 42/42 planned cell runs verified and checkpointed;
- no stops, no skips;
- `Runner.checks()` before every request;
- pressure ≤ 1, swap growth 0, thermal state 0;
- LM Studio restored after each session.

**Pre-registered outcomes** (`reports/P4B_primary.md`):

| Outcome | Result |
|---|---|
| G1 | PASS |
| G2 | PASS |
| H2 | FAIL: 0.932 overall; 4K 0.80, as projected in D10 |
| H1 | NOT SUPPORTED: 12/18 |

**H1 disagreements:**
- 2 are capacity-model errors: 4K×8 RR predicted contended, observed fully resident; 8K×4 RR predicted partial.
- 4 are latency-only "partial" classes in fully resident cells.

**Findings:**
- **Cliff:** the only contended cell is 8K×8 RR (R = 0, T = 13.3). ZIPF at 8K×8 stays resident. Every other cell has R = 1.00.
- **Thermal:** 17–19% of blocks flagged, no session compromised; S1 changes 3 classes.
- **Post hoc:** an unexplained additive slowdown (+0.06–0.08 s per revisit) appeared late in session 3, confounding the rep-2 latency classes. Residency-only agreement is 17/18 (descriptive; H1 is not re-scored).

**Status.** Stopped for review. Nothing further started: not P4-B-V, not exploratory cells, not P4-C.

## D12 (2026-12-22): P4-B-V complete; capacity model B validated, cliff reproduced, residency signal not reliable by rule, drift controlled

**Run:** under `docs/P4BV_PROTOCOL.md`, with predictions frozen before data collection (da6d921). Seven sessions, all on AC power:
- five validation sessions, 08:00–10:59;
- two drift sessions, 11:01–12:26.

**Integrity:**
- 1,633/1,633 requests aligned;
- every planned run verified;
- no stops or skips;
- guards before every request;
- pressure ≤ 1, thermal state 0;
- swap growth ≤ 81 MB per session;
- LM Studio restored to qwen/qwen3-vl-8b, 8192 context, parallel 4 after each session.

**Phase 3 answers, by the pre-registered rules:**

| Question | Answer |
|---|---|
| Is B (1,792 MiB) better than A (1,600 MiB) on fresh data? | **Yes.** "B validated, better than A". Revisit agreement: B 1.000 (643/643), A 0.872 [0.829, 0.915]; Δ +0.128 [0.085, 0.171]. A fails at 4K (0.778). Informative revisits: B 82/82, A 0/82. P4-B's 4K × 8 RR is fully resident in 3/3 fresh reps |
| Is the cliff reproducible? | **Yes.** 8K RR: N = 4 resident (3/3), N = 5, 6 and 8 all lost. 4K RR boundary between N = 8 and N = 9 |
| Is residency a reliable independent signal? | **No, by rule.** Rep band agreement 0.857 < 0.90; S1 and "between" criteria pass. Both failing cells are ZIPF, whose reps use different sequences by design; B predicted every per-rep value. Residency is exact per run and per sequence, but not a stable property of a cell under skewed access near capacity |
| Can drift be controlled for scheduler comparisons? | **Yes, under the tested conditions.** "Drift controlled": D-time(restore) 0.996 and 1.002; D-hist(restore) 1.004 and 1.000; all CIs within [0.95, 1.05]. The P4-B late-session-3 slowdown was **not reproduced** and stays an unexplained limitation of P4-B. It is not attributed to heat |

**Descriptive:** the warm-up request after an idle gap is about 6–7% slower after THRASH or LIGHT histories than after IDLE (about +0.01 to +0.02 s). Scheduler comparisons should not score it.

**Not changed:**
- P4-B's protocol, H1/H2, thresholds, D10/D11 and raw results;
- the frozen P2-G estimator (model A).

No refit was made and no candidate was added. We do not claim that the runtime-reported store size is necessarily the effective capacity in general; it predicted all revisits correctly for these workloads only.

**Adopting B** in any later protocol needs that protocol's own pre-registration.

**Status.** Stopped for review. Contention-aware scheduling, the adaptive controller and RL have not been started.

**Reports:** `reports/P4BV_capacity_validation.md`, `reports/P4BV_latency_drift.md`.

## D13 (2026-12-22): P4-C complete; cache-aware scheduling is a CONDITIONAL GO; KV offloading to SSD is already built into the runtime

**Scope change.** The user's P4-C brief reassigns P4-C to contention-aware scheduling and KV-offloading feasibility. The cross-component contention study, formerly P4-C in `docs/P4_ROADMAP.md`, moves to a later phase.

**Protocol.** `docs/P4C_PROTOCOL.md`, frozen and committed (`3e7b4e6`) before any evaluation data.
- **Capacity model.** Model B (record-LRU, 1,792 MiB) is the single fixed model, registered and never refitted.
- **Policies:** FIFO, RR, and CA (fewest predicted uncached tokens), with a 20 s waiting override for RR and CA.
- **Dev simulation.** CA and the override were chosen with a queue simulator on dev seeds 1–20. Evaluation seeds were disjoint.

**Run.** Four sessions, 16:04–18:32, all on AC power:
- 960/960 requests aligned;
- 36/36 policy runs verified;
- no stops or skips;
- guards before every request;
- LM Studio restored after each session.

**Results by the frozen gates** (`reports/P4C_scheduling_results.md`):

| Gate | Result |
|---|---|
| V | PASS |
| OPP | PASS (81% of FIFO dispatches had ≥ 2 sessions waiting) |
| **H1** | **PASS**: HC8C pooled P95 arrival-to-first-token, CA ÷ FIFO = 0.567 [0.443, 0.665] |
| F1, F2 | PASS (CA max wait below FIFO's in 6/6 traces; worst-session ratio 0.48; no session worse in 36/36) |
| **NR** | **FAIL**: LC4 P95 ratio 1.32, from SJF-like deferral of compulsory misses when everything fits. This risk was registered in advance |
| E | PASS: model B matched 864/864 requests one step ahead, under all three policies |

**Decision: CONDITIONAL GO.** Cache-aware ordering removes avoidable cache loss past the capacity cliff:
- hits rise from 6% to 63%;
- throughput rises by 48%;
- P95 falls by 43%.

But it must be gated so that it does not act at low contention. **G-overall:** P95 ratio 0.74, mean 0.58.

**Offloading** (`reports/P4C_offloading_capability_audit.md`, `reports/P4C_offloading_feasibility.md`):
- **Already built in.** LM Studio's MLX engine (`mlx-llm` 1.16.0, `app-mlx-generate-mac26-arm64@45`) already serializes per-chunk KV state as safetensors into a temporary file on the internal SSD, and restores it with `from_state`, without recomputing. Every cross-session cached revisit in P4-B, P4-B-V and P4-C was such a restore. There is no client API to export, pin, evict or size the store.
- **Isolated PoC** with the engine's own libraries:
  - 4K/8K state of 164/228 MiB;
  - export with fsync about 28 ms;
  - `F_NOCACHE` read + deserialize 32/41 ms;
  - restored and recomputed caches give bit-identical logits and 16/16 identical greedy tokens in 6/6 runs;
  - break-even revisit probability about 1.3% (4K) and 0.7% (8K) against LM Studio's recompute.
- **SSD restore is 65–100× faster than recomputation** on this device. Occupancy and control, not speed, are the constraints.

**Device-adaptive KV tiering** (`docs/DEVICE_ADAPTIVE_KV_TIERING.md`): **CONDITIONAL GO for further research.** The evidence supports:
- calibration-first;
- cost-based KEEP / OFFLOAD / EVICT;
- contention-gated scheduling.

It also identifies the blocker: there is no control API in the current runtime. Any controller work needs:
- a new pre-registration;
- either a minimal engine extension or a backend with explicit slot save and restore.

**Not changed:** P4-B, P4-B-V, D10–D12, thresholds and raw data. Model B was not refitted.

**Status.** Stopped for review. The adaptive controller, RL and cross-device work have not been started.

## D14 (2026-12-23): P4-C1 complete; contention-gated scheduling GO; contention prediction, profiling CONDITIONAL GO; offloading-cost validation GO; tiering readiness INCONCLUSIVE

**Protocol.** `docs/P4C1_PROTOCOL.md`, frozen at `e530d4a` (code hash `a9db04320227414b`) after the development smoke (K1–K7 PASS) and before any evaluation request.
- **Gate selection:** the gate predictor (`queue`) was chosen on development data only: a dev-seed simulation plus a replay of the P4-C logs.
- **Inherited unchanged:** model B, and the P4-C FIFO, RR and CA policies.
- **New:** every scored request streamed with up to 64 output tokens.

**Run.** Five sessions, 2026-12-22 21:07 to 2026-12-23 00:19, all on AC power:
- 750/750 requests aligned;
- 40/40 policy runs verified;
- no stops or skips;
- swap growth ≤ 10 MB per session, pressure 1, thermal state ≤ 1;
- LM Studio restored after every session.

**Decisions by the frozen rules:**

| Question | Decision | Basis |
|---|---|---|
| Contention prediction (§9.1) | **CONDITIONAL GO** | Held-out FIFO runs: precision 1.00, false-positive rate 0.00, recall **0.569** (< 0.60); ±5% budget agreement 1.00 / 0.93; ρ = 0.83 |
| Contention-gated scheduling (§9.2) | **GO** | G1: HS P95 CG/FIFO 0.644 [0.609, 0.983], retention 0.998. G2: LS 1.002 [0.998, 1.002]. G3: fairness and starvation pass. G4: NZ 1.000, MN 0.979. G5: pass. E: 640/640 |
| Device resource profiling (§9.3) | **CONDITIONAL GO** | Classification complete. CPU overhead 1.05% (> 1%); eviction events only estimated per request (runtime counter sparse) |
| SSD offloading-cost validation (§9.4) | **GO** | 5 repetitions × 3 sizes; outputs identical 15/15; OS-cold verified 30/30 (`mincore`); 8K cold restore 22 ms (about 50 ms aged) vs 3.9 s LM Studio recompute; break-even 0.7–4.8% |
| Readiness for device-adaptive KV tiering (§9.5) | **INCONCLUSIVE** | GO and CONDITIONAL GO require a GO-level predictor; no runtime residency-control path exists |

**Other findings:**
- **CG made CA's high-contention reorderings and none of the others.** CG/CA 1.001 on HS. Where nothing would be evicted, CA's extra reordering regressed P95 slightly (LS 9602 1.04, NZ 1.02) and lowered fairness (Jain 0.79 vs 0.82 on LS). CG stayed FIFO there.
- **HS per-trace spread is large:** ratios 0.98, 0.77 and 0.61. The pooled ratio is driven by one trace's long FIFO tail. The CI upper bound is 0.983.

**Corrections to earlier work (recorded here; the P4-C artifacts are not changed):**
1. **P4-C cold-restore figures.** P4-C's "cold" restore of 32–41 ms used F_NOCACHE. `mincore` shows an F_NOCACHE read leaves about 98% of pages resident, so those figures are not verified cold. The conclusion, restore ≪ recompute, stands.
2. **P4-C trace generator.** It could number overlapping bursts out of arrival order: 5 of 288 trace requests. No served request's revisit label changed.
3. **Disk-write statement.** "Disk writes are bounded by the 1.75 GiB store" (P4-C and P4-C1 protocols) holds for the store's size, not its write volume. The engine wrote 11.5–21 GB per session.

**Not changed:** P4-B, P4-B-V, P4-C, D10–D13, thresholds and raw data. Model B was not refitted, and no gate or policy was changed after evaluation data existed.

**Status.** Stopped for review. RL, a full adaptive controller and cross-device work have not been started.

## D15 (2026-12-23): P4-C1-V complete; contention prediction GO; gated scheduling NO-GO on the pooled-P95 gate; profiler and programmable KV cache CONDITIONAL GO; tiering readiness NO-GO

**Protocol.** `docs/P4C1V_PROTOCOL.md`.
- **Commits:** protocol and implementation at `c72dc07`, before development selection; freeze record at `320a05e` (code hash `428b969235a48d4c`), before any holdout request.
- **Selection:** HG's gate, **HL256** (queue loss ∨ already-lost prefix), was selected from 8 candidates on development data only (P4-C and P4-C1 logs), by the frozen rule.
- **First smoke:** aborted on a missing re-export (`SUFFIX`). It was fixed without any logic change and is preserved (`results/p4c1v/smoke_attempt1`).
- **Second smoke:** K1–K7 pass.

**Run.** Six holdout sessions, 07:30–11:13; 11 new traces × FIFO, CA, CG and HG:
- 828/828 requests aligned and 44/44 runs verified;
- no stop or skip;
- AC power; swap growth ≤ 18 MB; pressure 1; thermal state ≤ 1;
- LM Studio restored after every session.

**SSD writes.** Engine (LLM worker) writes: 93.0 GB over the smoke and holdout; 8.2–18.6 GB per session. The frozen budgets were ≤ 30 GB per session and ≤ 150 GB cumulative. System-wide writes were 168 GB.

**Decisions by the frozen rules:**

| Question | Decision | Basis |
|---|---|---|
| Contention prediction (§9.1) | **GO** | Holdout FIFO, n = 176, 83 events: Yq precision 1.00, recall 1.00 (CI [1.00, 1.00]), false-positive rate 0; Y4 0.91 / 0.98; low-contention activation 0 (replay and live); ±5% budget agreement 1.00. Mostly residency arithmetic (model B exact, 704/704). **Not** a forecaster: Yf precision 0.19 at a 41% false-positive rate |
| Scheduling, HG (§9.2) | **NO-GO** | S1(a) fails: HS pooled P95 HG/FIFO 0.925, upper 1.017 (bar ≤ 0.90, < 1.00). S1(b), S2–S6 all pass: retention 0.96; LS 1.001; NZ/MN 1.00; 5/5 HS traces ≤ 1; leave-one-out ≤ 0.95; HG/CG 1.000 |
| Scheduling, CG replication | **NO-GO** | Same pattern: 0.924, upper 1.016 |
| Profiler (§9.3) | **CONDITIONAL GO** | Lean configuration 0.30% of one core (upper 0.35%) vs P4-C1 sampler 1.03% (paired); RSS 26 MB; 99.4% delivered; signals 100%. LM Studio eviction still estimated |
| Programmable KV cache (§9.4) | **CONDITIONAL GO** | The bundled llama.cpp server's slot save/restore/erase: identical tokens 15/15; cold verified 15/15; restore 1.6–6.7% of recompute; isolation 15/15. Process memory not reclaimed (0 MB; preallocated pool); not the study model (0.5B test GGUF) |
| Tiering readiness (§9.5) | **NO-GO** | 9.2 NO-GO for both gated policies |

**Findings:**
- **The P4-C1 high-contention pooled-P95 GO did not replicate** on 5 independent HS traces: 0.924 vs 0.644.
  - Per-trace gains did replicate: 0.62–0.95, geometric mean 0.74; mean A2FT 0.74×.
  - One trace, HS 9524 (FIFO P95 115 s; only 12.5% of its requests recoverable), dominates the pooled P95. Without it the pooled ratio is 0.722.
  - The P4-C1 GO should be read as trace-dependent in its pooled form.
- **CA's low-contention regression replicated** (NZ 1.148, LS 9622 1.032). Both gates removed it (1.001).
- **HG and CG are indistinguishable on latency** (HG/CG 1.000 on HS, 1.005 on LS). HG's gain is detection recall, not scheduling.
- **llama.cpp evicts silently.** It evicts another slot's KV when its unified pool is full, and a saved slot state restores correctly after such an eviction.

**Disclosures:**
- The candidate predictors were written after an exploratory look at development data.
- A functional dry run of the analysis on sessions 1–2 was made during the holdout; nothing was changed afterwards (`results/p4c1v/deviations.log`).
- One public 491 MB GGUF test model (Qwen2.5-0.5B-Instruct Q4_K_M) was downloaded to a scratch directory, outside LM Studio. It was used only for the backend API test, never as study evidence.

**Not changed:** D14 and every P4-C1 artifact, gate and threshold. No gate was relaxed after holdout data existed.

**Status.** Stopped for review. RL, an adaptive controller and cross-device work have not been started.

## D16 (2026-12-23): P4-D0 complete; revisit prediction GO (modest); MLX cache control GO; minimal controller CONDITIONAL GO; recovery GO; P4-D1 readiness CONDITIONAL GO

**Protocol.** `docs/P4D0_PROTOCOL.md`:
- protocol and implementation committed at `aeceffb` before dev selection;
- freeze 1 at `68a784e` (frozen revisit models `8ddf890951d6bae6`, before holdout);
- amendment 1 and freeze 2 at `b583708`, before any real Phase D/E run;
- decision-time measurement fix at `ae6033f`, before the primary.

**Data.** The public Mooncake FAST'25 conversation and tool-agent traces (Apache-2.0, SHA-256 verified), with sessions reconstructed from prefix-block chains. Splits are chronological with disjoint sessions. Packing sessions onto personal devices is synthetic.

**Phase B, revisit prediction: GO** (B1–B5 pass).
- At 60 s, PR-AUC is 0.142 for logit against 0.106 for the best baseline (age table) and 0.100 for LRU. Every paired CI is above 0; ROC-AUC is 0.76, ECE 0.004, P99 overhead 2.5 µs.
- The result holds under burstiness and a tool-agent shift.
- Caveats:
  - absolute discrimination is modest;
  - at 80% recall, precision is 8.5%, the same as LRU;
  - the y300 logistic fit diverged (visible on dev, ROC 0.500) and is preserved as a defect; rf is best at 300 s.

**Phase C, MLX cache control: GO** (C1–C6 pass).
- KEEP, OFFLOAD, RESTORE, EVICT and RECOMPUTE are implemented in an in-process harness.
- Restores are bit-identical (15/15) and states isolated (4/4).
- OS footprint drops by 82–100% of state bytes after `clear_cache`; a logical release alone frees nothing, but the allocator reuses the buffers.
- Verified cold restore is 1.9–4.5% of recompute.
- Skip-clean writes 1.00× against 5.00× for naive re-offloading, but every dirty append forces a full rewrite (about 30×).
- Unverified restore of a bit-flipped file gives silently wrong output; verified restore detected and recovered 4/4 injected failures.

**Phase D, minimal controller: CONDITIONAL GO** (D2, D3, D5 pass; D1 and D4 fail). 6 holdout devices × 24 requests × 5 policies, run for real on Gemma-4-E4B, with a virtual clock and simulated budget and pressure.
- PRR / LRU pooled P95 0.682 (upper 0.936); REACT / LRU 0.664.
- PRR had 0 failed and 0 wrong outputs, against 1 failed and 5–7 wrong for the unverified policies.
- Prediction cut writes by only 4% against REACT at the frozen λ = 2 s/GB; 75% of offload writes were never read back.
- The Jain index fell to 0.70 against LRU's 0.78, with no starvation; maximum wait was 2.1 s against 2.7 s.
- A post-hoc simulation shows an oracle predictor would cut writes by about 88% at near-equal latency, while the frozen rf predictor gives no intermediate operating point.

**Phase E: descriptive.** Burst, capacity exhaustion, failure storm, pressure increase and inverted predictions all produced 0 failures and 0 wrong outputs under PRR. Unverified offloading lost requests or served corrupted state.

**SSD writes.**

| Scope | File bytes |
|---|---|
| Phase C | 6.7 GB |
| Phase D, including dev checks (3.3 GB) | 26.4 GB |
| Phase E (amended budget 15 GB) | 12.0 GB |
| Total (cumulative cap 60 GB) | 45.1 GB |

**Safety.** AC power throughout; swap 1,604 → 1,596 MB; pressure 1. LM Studio was restored after every chain.

**Readiness for P4-D1: CONDITIONAL GO.**
- The mechanism (Phase C) and the Detect & React + Recover stages (Phase D) are ready to build on.
- The Predict stage is not yet justified as a controller component: its predictor is statistically better than baselines but too weak to cut writes without losing reuse.
- Recommended next: better reuse prediction on personal-device traces (or a personal-usage collection protocol), an append-only/delta state format, and a real OS-pressure input. Preserve the λ sweep and the oracle bound as the target.

## D17 (2026-12-23): P4-D1 complete; prediction NO-GO; incremental persistence CONDITIONAL GO; real resource-aware control NO-GO; recovery GO; overall readiness CONDITIONAL GO (frozen rule)

**Protocol.** `docs/P4D1_PROTOCOL.md`:

- freeze at `bb61dd8`, with the protocol, code and tests committed before any dev or holdout use;
- Phase B freeze record at `149c46f` (`frozen.json` `e4dd42507e65e2a0`), before holdout;
- Amendment 1: run order and write-budget allocation after the Phase C guard stopped part 1;
- Amendment 2: disclosure of a write-accounting gap.

**Disclosed before the freeze:**

- the arxiv trace duplicates toolagent, so it was excluded;
- the P4-D0 holdout is reused as a confirmation window;
- proactive eviction was removed after a train-only smoke;
- the rotating-cache semantics were validated, and a reorder-on-save defect was fixed;
- COMPACT was chosen as the primary incremental format on a dev-seed smoke;
- the memory signal free + inactive was replaced by external non-reclaimable use after a calibration showed it does not track a co-tenant.

**Phase B, prediction utility (simulation, 61 holdout devices): NO-GO.**

- **λ = 0.5 and 2 s/GB:** the cost-aware rf600 policy beats reactive-only by only 0.8% and 0.9% of net cost (gate ≥ 3%), and does not differ from recency.
- **λ = 8:** it wins (−24.6%) only by not writing, and misses 465 reuses against 84.
- **Oracle:** 6–34% lower net cost with 89% fewer bytes.
- **Label quality:** ROC-AUC is at most 0.64 for every predictor; offload precision is 18–19% for every deployable arm, against 83% for the oracle.

**Phase C, incremental persistence (MLX): C1–C4 pass.**

- 297 / 297 saves are bit-equal on all 24 cache layers, including rotating sliding-window layers after decode steps.
- A delta is 6.43 MB per 112-token turn (write amplification 1.0), against 46–96 MB for FULL (7–15).
- COMPACT, the primary format: mean bytes are 0.19–0.25× FULL; restore is 1.1–1.4× FULL and ≤ 1.3% of recompute; on-disk footprint is 1.1–1.3×.
- Uncompacted APPEND restores take 2.2× FULL's.
- Damage: 28 / 28 verified cases detected and recovered (18 by partial restore), with 0 silent wrong states. Without verification, flips were restored silently.
- Footprint released: 1.00× of state bytes.
- Coverage is incomplete under the write cap: 3 of the 36 cases and 10 unverified damage cases did not run.

**Phase D, real resource-aware control: NO-GO** (D2 fail).

- A real 2,048 MiB co-tenant cut the budget within 0.8–1.5 s and to its floor within about 3–4 s.
- Resident state never exceeded the budget, the footprint fell by 0.84–1.00× of the shed bytes, and re-admissions were 28 / 28.
- But with no co-tenant, background drift of up to 586 MB lowered the budget and caused 3 sheds.
- Decision P99 was under 1 ms, with no swap growth and pressure at normal.

**Phase E, measured ablation (6 new holdout devices × 30 requests × 6 policies, real co-tenant): E3, E4 and E7 pass; E1, E2, E5 and E6 fail.**

| Comparison | Result |
|---|---|
| PRED_REACT / REACT | bytes 0.956, P95 0.991 |
| PRR / LRU | P95 0.969 [0.91, 1.17] |
| PRR-INC / PRR | bytes 0.848 |

- **Recovery:** verified recovery gave 0 failed and 0 wrong outputs, against 10–12 wrong and 1–4 failed for each unverified policy.
- **Resource signal under inference:** the signal's SD of about 0.7 GB pinned the reactive budget at its floor for 55–68% of steps outside the co-tenant window. E7 passes as written but is not specific.
- **E5 as frozen:** P99 5.7 ms. Pure decision steps: P99 0.44 ms. The excess is untimed I/O bookkeeping and the injection.

**Decisions (protocol §8.5):**

| Component | Decision |
|---|---|
| Prediction | **NO-GO** |
| Persistence | **CONDITIONAL GO** (C1–C4 pass, E6 fail) |
| Resource control | **NO-GO** |
| Recovery | **GO** |
| Overall readiness | **CONDITIONAL GO** (E2 and E5 fail, two components NO-GO, no safety or integrity failure) |

The overall decision rests on persistence and recovery; the rule that produced it is lenient, and that is noted.

**SSD writes:** about 61.1 GB including the pre-freeze probes, which is 1.8% over the 60 GB cap (Amendment 2).

**Safety:** AC power throughout. Swap stayed at 1,596 MB throughout; pressure was normal (1) in every run. No co-tenant safety release and no harness abort. LM Studio was restored to `qwen/qwen3-vl-8b` (8192, parallel 4) after every engine run and verified idle at the end.

**Next.**

1. A **specific** pressure trigger: absolute headroom or the kernel pressure level, with a load-aware noise model and sampling between operations.
2. Reuse signals beyond access history, such as personal-device usage or application hints.
3. Test incremental persistence in a "persist delta, then evict" policy on workloads with repeated offloads.

RL, iPhone and cross-device work remain unauthorized.

## D18 (2026-12-24): P4-D2 complete; pressure detection GO; reaction NO-GO; recovery NO-GO by the frozen E5 code only (every recovery check passed); overall readiness NO-GO

**Protocol.** `docs/P4D2_PROTOCOL.md`:

- pre-registration at `c414e8e`: gates, development selection rule, statistics and budgets, committed before any detector result;
- freeze at `ba8d9b8`, before any holdout or primary run;
- Amendment 0: ground truth = the co-tenant's measured footprint, because its acknowledgements lag ramps;
- Amendment 1: the false-shed definition allows the 12 s recovery window; per-run write cap 10 GB; B_cfg 360 MB set from the smoke by the frozen rule;
- Amendment 2: budget only; Phase F before seed 23, and seed 23 conditional on the write projection;
- Amendment 3: safety; LRU excluded from seed 23 after a +806 MB swap abort.

**Phase B, detection (3 holdout traces, 0.31 h of negatives, 18 events): GO.**

- **Selected on dev by the frozen rule:** a median of 8 samples of external non-reclaimable use. On at a rise ≥ 1 GB held for 4 samples; off at ≤ 0.5 GB held for 8; baseline τ = 120 s, frozen while on.
- **Holdout:** 0 false triggers (95% upper bound 9.8 per hour), FPR 0, precision 1.0, recall 0.93, 18 / 18 events detected, median latency 2.0 s from 1 GiB, recovery in 3.0 s.
- **The P4-D1 rule:** 139 false triggers. Absolute headroom: recall 0.007. Kernel pressure level: recall 0.001. Combined: 1 false trigger, no recall gain.
- **Margin:** the largest negative-time rise was 758 MB, against the 1,000 MB threshold.
- **Noise mechanism:** our own MLX memory moving between wired and anonymous pages (footprint ±1.5 GB). Not non-atomic sampling: skew 0.

**Phases C and E, reaction (wall clock, real co-tenants; D1 and D2 × 3 seeds, FIXED × 2, LRU partial): NO-GO.**

| Gate | Result |
|---|---|
| C1 false sheds | **pass**: D2 0, D1 97 |
| E4 fairness | pass |
| E6 overhead | pass: detector 0.21 ms, decision 0.026 ms |
| C2 response | **fail**: budget at the floor 1.5–2.5 s after 1 GiB, but resident stayed above B_min = 90 MB because the protected sessions reached ≤ 132 MB |
| C3 recovery | **fail**: 12.31 s, against 12 s |
| E1 P95 vs D1 | **fail**: 1.03 [0.91, 1.38] |
| E2 P95 vs FIXED | **fail**: 1.35 [1.01, 1.68] |
| E3 writes vs D1 | **fail**: 0.87 [0.72, 1.03] |
| E5 as coded | **fail**: LRU's 183 unserved requests |
| E7 safety | **fail**: LRU's co-tenant self-release and swap abort |

- **Under co-tenants up to 3 GiB,** no policy that persists its state left kernel pressure level 1 or grew swap.
- **LRU's recompute-driven allocator growth** (MLX cache 2.5 → 4.2 GB) drove pressure warn and +806 MB of swap.

**Phase F, recovery: PASS.**

- 35 / 35 injected failures were served correctly, with 0 silent wrong.
- The unverified control gave 5 / 5 silent wrong outputs, all flagged by the oracle.
- In the controller, 954 / 954 restores were fingerprint-matched.
- The recovery decision is NO-GO only because E5 as coded counts LRU's unserved requests. On the correctness evidence alone it would be GO. The frozen, stricter reading is applied.

**Decisions:**

| Component | Decision |
|---|---|
| Detection | **GO** |
| Reaction | **NO-GO** |
| Recovery | **NO-GO** (frozen code; every recovery check passed) |
| Overall readiness | **NO-GO** |

**SSD writes:**

| Level | Measured | Budget |
|---|---|---|
| Device-level, all processes, every engine run including smokes and the terminated run | 26.0 GB | 40 GB cap; runs refused from 32 GB |
| Store-level | 23.2 GB | 25 GB |
| Process-level | 20.8 GB | — |

**Safety:**

- AC power on all 13 engine runs.
- Swap rose from 1,596 to 2,757 MB: 319 MB during the first, crashed probe's model load, and 806 MB in the seed-22 LRU run. Cumulative growth from the P4-D2 reference point was 842 MB, inside the 1,024 MB session stop.
- One harness abort and one co-tenant self-release, both in LRU runs. No OOM, no root.
- LM Studio was restored to `qwen/qwen3-vl-8b` (8192, parallel 4) and verified healthy and idle at the end.

**Next:**

1. Make the MLX allocator cache a controlled lever, beside the KV budget.
2. Size B_min from the protected set and shorten recovery; then re-test on fresh seeds.
3. Use workloads where KV is large relative to the footprint, and co-tenants that push a fixed budget into warn.
4. Collect hours of negative time, and test slow-growth and GPU co-tenants.

RL, iPhone and cross-device work remain unauthorized.

## D19 (2026-12-24): P4-D3 complete; allocator characterisation CONDITIONAL GO; pressure-triggered clearing NO-GO; cross-layer NO-GO (not eligible); correctness GO; overall readiness NO-GO

**Protocol.** `docs/P4D3_PROTOCOL.md`:

- pre-registration at `ce7ee04`, after the Phase A audit and before any Phase B, C or D run;
- Amendment 1 at `583b22a`, after Phase B seed 31 and before any policy run: a headroom-based safety cap and guard, the CS trigger on headroom, and a fresh co-tenant per run;
- freeze at `a8c8484`: arrival gap 1.9 s by the frozen rule, with the P4-D2 detector unchanged.

**Phase A audit (MLX 0.32.5):**

- `clear_cache()` frees only pooled buffers of freed arrays.
- Tokens, KV and weights are identical across clears, including 374 concurrent clears (a stress test only).
- Release is OS-visible: 6.06 GB cleared → footprint −6.10 GB.
- No reallocation penalty.
- The default cache grew to 10.7 GB (footprint 17.9 GB).
- **Safety event:** the unguarded audit grew swap 2,741 → 5,556 MB (3.21 GB of writes). Corrected before any further run.

**Phase B (2 runs): CONDITIONAL GO.**

| Check | Result |
|---|---|
| K1 | 46 / 46 |
| K2 | footprint drop 0.88 of cache |
| K3 | 8 / 8 |
| K4 | growth 640–670 MB per new-size prefill, ratio 1.05 |
| K5 | **fail**: the co-tenant step did not reach 2 GiB held in either run |

- **The OS does not reclaim the MLX cache.** It was unchanged under a 1–2 GiB co-tenant.
- **At the seed-31 swap onset** (footprint about 15 GB, headroom about 3.1 GB, "available" 6 GB), the OS compressed and swapped other processes.

**Phases C and D (3 seeds × A, B, C, CS, L; real co-tenants up to 3 GiB): pressure-triggered clearing NO-GO.**

| Policy | Trips | Requests served |
|---|---|---|
| A, default | 3 / 3, at 25–45 s with no co-tenant | 53 / 707 |
| C, P4-D2 detector | 3 / 3, identical to A: the detector never fired, because the threat was self-inflicted | 53 / 707 |
| B, every 5 s | 3 / 3, under co-tenants | 257 / 707 |
| CS, detector or headroom | 3 / 3, under co-tenants | 418 / 707 |
| L, `set_cache_limit(1 GiB)`, secondary | **0 / 3** | **707 / 707** |

| Gate | C | CS |
|---|---|---|
| G1 | fail | fail |
| G2 | pass | pass |
| G3 | pass | pass |
| G4 | not evaluable | not evaluable |
| G5 | pass | fail (120 / h) |
| G6 | pass | pass |
| G7 | fail | fail |

- **Swap and warn:** 0 in every primary run; the 4 GiB headroom guard stopped runs first.
- **Clearing costs:** none measurable. Matched P95 TTFT 1.01–1.06, throughput 0.98–1.00, reallocation median 1.00. Clears take 4–15 ms per GB, and the OS sees the release within 0.25 s (median 0.88–0.93 of the cache).

**Decisions:**

| Component | Decision |
|---|---|
| Characterisation | **CONDITIONAL GO** |
| Pressure-triggered clearing | **NO-GO** |
| Cross-layer | **NO-GO** (not eligible; Phase E not run) |
| Correctness | **GO** (0 token mismatches; 123 / 123 fingerprints). Recovery not exercised (no KV offload) |
| Overall | **NO-GO** |

**Writes (device level, all processes, every run):** 5.24 GB, 3.21 GB of it from the audit (budget 12 GB). Process-level 341 MB; store-level 0.33 GB.

**Safety:**

- The audit swap event (above).
- Seed 31 S4: +646 MB of swap under the original cap, which led to Amendment 1.
- Primary: 12 guard trips with 0 swap growth, 0 session stops and 0 co-tenant releases.
- AC power throughout, no root.
- LM Studio restored and verified (`qwen/qwen3-vl-8b`, 8192, parallel 4, IDLE, health "OK").

**Next:**

1. A pre-registered confirmation of a static MLX cache bound (cache-limit sweep, fresh seeds, a surviving baseline).
2. Then KV shedding and verified recovery on top of the bounded allocator.
3. External detector (P4-D2) plus a headroom signal for self pressure.

RL, revisit prediction, iPhone and production-server work remain unauthorized.

## D20 (2026-12-24): P4-D4 complete; fixed-limit enforcement GO; memory stability GO; latency and throughput GO; correctness GO; overall GO; recommended MLX cache limit 512 MiB

**Protocol.** `docs/P4D4_PROTOCOL.md`:

- pre-registration at `f348f12`, after the Phase A API audit and before any Phase B–F run;
- Amendment 1 at `d9a32de`, after Phase B and before any Phase C/E run: thermal drift (+39% service time over 17 min on this fanless machine), so a warm-up, a per-run speed probe, thermal sampling with a session stop at level ≥ 3, and a balanced W2 order. No gate changed;
- freeze at `b5c1dc5`, after Phase C: W2 rung = W2r2 by the frozen ladder rule, with SHA-256 of the harness and analysis code.

**Phase A audit (MLX 0.32.5, installed headers + upstream `allocator.cpp` v0.32.5 + probe):**

- `set_cache_limit` caps only the pool of freed buffers. A free is recycled when cache < limit, and each `malloc` trims the pool to the limit, so it overshoots by one buffer until the next allocation.
- It is settable before model load. The minimum is 0 (cache disabled), and negative values are a `TypeError`.
- It is process-local, and changing it needs no synchronisation for memory safety.
- The default equals the memory limit (22.8 GiB). By default the pool is trimmed only near the GC limit (0.95 × 19.07 GB of active + cache).

**Phase B** (2 passes × default, C2048, C1024, C512, C256, C0; 7 segments):

- every limit holds the cache at the limit plus at most 0.98 GB (one logits buffer after a recompute with no decode after it), so E1a and E1b pass;
- the default reached 5.4 GB and needed 13 safety clears;
- active peaks (8.1 GB) are identical at every limit;
- 803 items identical, 96 / 96 restores;
- latency not estimable because of thermal drift.

**Phase C (seed 61):**

- the default tripped W1 at 29 s with no co-tenant;
- every limit completed W1;
- the ladder selected W2r2 (the default tripped on W2r1 at the first 2 GiB burst).

**Phase E (seeds 71–73; W1 and W2r2 × 5 configurations):**

| Configuration | W1 trips | Min headroom (MB) | W2r2 P95 ratio [95% CI] | Throughput ratio | Frozen gates |
|---|---|---|---|---|---|
| default | 3 / 3 (21–34 s, no co-tenant) | 3,277–4,035 | — | — | — |
| C256 | 0 / 3 | 4,540–5,632 | 1.022 [0.934, 1.062] | 1.003 | M3 fail (4,540 once) |
| **C512** | **0 / 3** | **4,714–5,355** | **1.014 [0.897, 1.069]** | **1.011** | **all pass → selected** |
| C1024 | 0 / 3 | 4,422–4,639 | 1.009 [0.923, 1.048] | 0.995 | M3 fail |
| C2048 | 3 / 3 (co-tenants) | 3,814–4,012 | 1.001 [0.922, 1.066] | 0.996 | M1 and M3 fail |

- **Swap growth ≤ 0 and pressure warn 0 s in all 38 Phase C/E runs.**
- **Correctness:** 4,701 Phase E token pairs, 1,928 KV re-checks and 30 weight checks all equal.

**Decisions:**

| Component | Decision |
|---|---|
| Enforcement | **GO** |
| Stability | **GO** |
| Latency and throughput | **GO** |
| Correctness | **GO** |
| Overall | **GO** |
| Recommended limit | **512 MiB** |

- **Caveat:** the choice among 256, 512 and 1024 MiB rests on a headroom margin that is partly background-memory noise. The robust finding is "≤ 1 GiB: no trips; 2 GiB: trips".

**Phase F (exploratory, after the primary commit):**

- **seed 74 W1:** C256, C512 and C1024 had 0 trips; C1024's minimum headroom was 4,604 MiB, its 4th miss of the margin in 4 runs;
- **long context to 12.8K tokens:** KV 260 MB, active peak 7.79 GB at every limit, tokens identical.

**Writes (device level, all processes, every run):** 5.262 GB (budget 10 GB); process 1,477 MB; store 1.439 GB (KV files, deleted). Elapsed 13:10–17:21 EST.

**Next:**

1. Adopt `mx.set_cache_limit(512 MiB)`, set before model load, as the MLX runtime default for this project.
2. Any further controller work (KV shedding, cross-layer) must target **active-memory** and KV growth, measured on top of the bounded allocator: longer contexts, more resident sessions or a smaller device.
3. Keep the P4-D2 detector for external pressure, and headroom for self pressure.

RL, revisit prediction, iPhone and production-server work remain unauthorized.

## D21 (2026-12-24): P4-D5 complete; KV scaling NO-GO; static KV management CONDITIONAL GO; adaptive necessity NO-GO; recovery INCONCLUSIVE as coded; overall NO-GO; dynamic memory-controller line closed

**Context:** the user's P4-D5 brief asked whether, after bounding the MLX allocator cache to 512 MiB (D20), live KV growth or concurrent agent sessions create a memory-management problem that a dynamic KV controller solves better than static policies.

**Protocol history** (`docs/P4D5_PROTOCOL.md`):
- pre-registered at `b4f3ea7`, before any Phase B result was inspected;
- frozen at `d37aab4`, with the gap from the frozen calibration rule and code hashes;
- Amendment 1 at freeze (static-gate reading, dev observations);
- Amendment 2 during seed 81 (an instrument defect, nothing changed);
- Amendment 3 before Phase E (session order).

**Setting:** gemma-4-E4B 4-bit, MLX 0.32.5, MacBook Air M5 24 GB. `set_cache_limit(512 MiB)` before load.

**Evidence:**

| Phase | Finding |
|---|---|
| A / B | Live KV = 20 MiB + 16 KiB per token per state (24 of 42 layers own KV; 20 sliding windows of 512). Branches copy fully on first write; batched rows are separate states (throughput ×1.22–1.56). Prefill transient 1.7 GB (2K chunk) to 3.1 GB (32K). The projection allowed 20 × 2K or 11 × 8K resident states (1.67 GB of KV) with no co-tenant. Verified restore is 80–230× faster than recompute (1K–16K), bit-identical |
| C (seeds 81–83, WA, gap 6.0 s by the frozen rule) | UNB 1 trip + 1 margin miss (live KV 838 / 987 MB); CAP6 1 trip; LRU512 0 trips but saturated (max wait 75–80 s, Jain 0.64–0.75); **OFF512 0 trips, margin met 3 / 3**. Recompute bounds lowered the minimum headroom. OFF512 / LRU512 P95 0.20 [0.05, 0.49]. OFF512 / UNB P95 1.68 [0.58, 2.43], P50 1.12, goodput 0.95; 1.23 GB of writes per run |
| D | Not entered: N1 (KV scaling) and N2 (material static cost) are both false |
| Fault tests | 18 / 18 detected and recovered; 3 / 3 silent wrong without verification |
| E (WL, WB, WA seed 92, WU, WR) | No variant makes KV material; trips at 190–442 MB of KV (co-tenant + prefill transient); OFF512 tripped once (WL, 12K-token prompt). Realistic chat (WR) is comfortable for both policies |

**Decisions:**

| Component | Decision |
|---|---|
| KV scaling | **NO-GO** |
| Static KV management | **CONDITIONAL GO** (best policy: OFF512) |
| Offload vs recompute | **offload** |
| Adaptive control necessity | **NO-GO** |
| Recovery correctness | **INCONCLUSIVE** as coded (R3: 2 false alarms from `DeltaStore.recompute` not bumping the version; R5: recompute numerics); **CONDITIONAL GO** under the corrected reading; 0 silent wrong |
| Overall continuation | **NO-GO** |

**Decision:** close dynamic (pressure-adaptive) memory-controller development for this model and device.
- **Runtime configuration:** `set_cache_limit(512 MiB)` before load, plus a static 512 MiB live-KV budget with verified SSD offload (recompute only as the fallback).
- **Next:** a paper-readiness assessment of P0–P4-D5.

**Not authorized by this decision:**
- new controllers;
- detector tuning;
- RL or prediction work.

**Possible static follow-ups** (prefill chunk size or last-position logits; deferring long prompts under co-tenants) are engineering changes and need a new brief.

**Writes:** 14.99 GB device level (budget 25 GB): A 0.06, B 0.92, C 5.93, D 2.55, E 5.53 (0.53 over its refusal threshold after the last session; Amendment 3). Elapsed 18:56–22:10 EST.

## D22 (2026-12-25): paper scope set to paper A; P4-D6 (Qwen3-VL-8B replication) pre-registered, not run

**Context:** the paper-readiness assessment (`reports/PAPER_READINESS.md`, `7581d0f`) of P0–P4-D5.

**Decision (by the user, on the assessment's recommendation):**
- **Paper A is the paper.** It is an empirical systems study of where on-device memory risk comes from in multi-session LLM serving on Apple Silicon, and why static bounds beat the adaptive controllers tested. It is built mainly on P4-B → P4-D5. Claims C1–C8 are stated in the assessment §3, scoped to gemma-4-E4B, MLX 0.32.5 and this Mac.
- **Paper B (memory layer, P2–P3) is not pursued now.** Its latency findings may serve as motivation in paper A.
- **The venue is chosen after P4-D6.**

**P4-D6 is pre-registered** (`docs/P4D6_PROTOCOL.md`), before any measurement:
- it replicates P4-D4's W1 allocator check (gate A1) and P4-D5 Phases A–C plus a reduced E on **Qwen3-VL-8B**;
- by its config (computed, not measured), Qwen3-VL-8B has about 144 KiB of KV per token against gemma's measured 16 KiB;
- the P4-D5 gates apply unchanged;
- the differences Δ1–Δ12 are listed with reasons. Among them: a model-specific KV estimator fitted by a frozen rule; an OFF-H budget from P4-D5's headroom arithmetic; a wider gap grid; a request-level safety projection; the `DeltaStore.recompute` version fix; a 90 GB write budget;
- protocol §7.1 maps each outcome mechanically to "replicates / reverses" for claims C1–C6. A reversal is a legitimate outcome.

**Phase D** may run only the existing P4-D2 reactive policy, and only if the unchanged P4-D5 entry rule (N1 ∧ N2) holds.

**Not authorized:**
- new controllers;
- detector tuning;
- RL or prediction work;
- cross-device runs;
- any push.

**Status.** P4-D6 has not started. Implementation, then Phase A/B and the freeze record, come next, on the user's go-ahead.

## D23 (2026-12-25): P4-D6 complete; A1 NO-GO as coded; KV scaling CONDITIONAL GO; static NO-GO; adaptive (D2R) NO-GO; recovery GO; overall INCONCLUSIVE as coded; C4 reverses on Qwen3-VL-8B

**Context:** the user approved implementing and running P4-D6 under `docs/P4D6_PROTOCOL.md` (`bed77a8`, D22).

**Protocol history:**
- frozen at `f1db64a`;
- Amendment 1 at the freeze: `make_cache` default; analysis readings; Δ5 recorded as stricter than the P4-D4 guard, before any primary data;
- Amendment 2: Phase E pair UNB + OFF512 when no static policy passes;
- Amendment 3: Phase D runs after E, because its entry condition became true through E.

No gate was changed. Results: `8402817`, `4829f7a`, `dfa4504`. Final report: `reports/P4D6_final_decision.md`.

**Setting:** Qwen3-VL-8B 4-bit (36 full-attention `KVCache` layers), MLX 0.32.5, MacBook Air M5 24 GB, `set_cache_limit(512 MiB)` before load.

**Evidence:**

| Phase | Finding |
|---|---|
| A / B | KV = 36 MiB + 144 KiB/token (9× gemma). H₀ 9,239 MB; T₂ₖ 1,362 MB; B_H 1,024 MiB. Round trips bit-exact. Projection stopped growth at 8 × 2K or 1 × 8K resident states. Restore 21–29× faster than recompute |
| §5 W1 (101–103) | Default: projected trip in 3/3 at 15–38 s, no co-tenant, cache 3.0–3.6 GB. C512: cache about 513 MB (E1a/E1b pass), projected trip in 3/3 under 1.5–2 GiB co-tenants. Post hoc, the same Δ5 rule stops gemma's P4-D4 C512 in 3/3 |
| C (111–113, gap 12.0 s) | All 15 runs ended by projected trips. UNB/CAP6 stopped holding 1.4–2.4 GB of KV (seed 111 with no co-tenant). Bounded policies lasted 1.5–3× longer. OFF512/LRU512 P95 0.47 [0.32, 0.76]; 3.66 GB of writes per run |
| Faults | 18/18 recovered; control 3/3 silent wrong |
| E (WR 121, WA 122) | WR: UNB stopped at 255 s with 1.74 GB of KV; OFF512 21/21, no trip. WA122: both stopped at co-tenant blocks |
| D (114–116) | D2R projected-tripped 3/3 at 25–70 s, before any co-tenant memory; detector never ON. OFF512 26/26 in seed 114, stopped in 115 and 116 |

**Decisions (frozen code):**

| Component | Decision |
|---|---|
| A1 | **NO-GO** as coded. Reading: survival is not tested, because of the Δ5 confound; the allocator bound itself replicates |
| KV scaling | **CONDITIONAL GO** (Phase E WR clause) |
| Static KV management | **NO-GO** (no policy passes (i)–(iv)) |
| Offload vs recompute | fails on writes only |
| Adaptive necessity (D2R) | **NO-GO** |
| Recovery | **GO** (R1–R5) |
| Overall | **INCONCLUSIVE** as coded |

**Replication verdicts (§7.1):**
- C1/C2: reverses as coded; reading: not tested.
- C4: **reverses**.
- C5: partial (writes).
- C6: replicates.
- C3: replicates in the narrow sense that the reactive controller did not beat static. Static itself did not pass.

**Decision:**
1. **The dynamic-controller line stays closed** (D21). It now has a second-model negative: the only adaptive policy permitted, D2R, failed for the structural reason found in D19. System-pressure signals do not see self-inflicted growth.
2. **Paper A's claim C4 is model-specific.** It must be stated for KV-shared, sliding-window models only. For full-attention models of this size on a 24 GB device, KV is material, and the fixed footprint plus prefill reserve leaves no room for multi-GB co-tenants under the Δ5 margin.
3. **C1/C2's survival claim stays single-model.** The allocator-growth mechanism and the bound are cross-model.

**Writes:** 52.05 GB device level (budget 90, refusal at 80). Phase D ended 1.24 GB over its 15 GB refusal threshold: the last session started at 11.68 GB. 0 guard trips, 0 swap growth. Elapsed about 07:40–10:15 EST.

**Not authorized by this decision:**
- new controllers;
- detector tuning;
- RL;
- cross-device runs;
- a Δ5-free re-run of A1. That would be a new protocol, and it needs the user's approval.

## D24 (2026-12-25): Paper A research closure; P4-D experimental line closed; Paper A to be drafted as an empirical systems study

**Context:** the user's mission brief: complete P4-D6, consolidate P4-D0 → P4-D6, then prepare Paper B. The consolidation is in three reports:
- `reports/P4_RESEARCH_CLOSURE.md`;
- `reports/P4_CLAIM_EVIDENCE_MATRIX.md`;
- `reports/P4_PAPER_READINESS.md` (supersedes `reports/PAPER_READINESS.md`, which is kept unchanged as historical).

**Decision (under the brief):**
1. **The P4-D experimental line is closed** for Paper A. The dynamic-controller line has been closed since D21, and D23 confirms it on a second model. No new P4 experiment is authorized.
2. **Paper A is ready for drafting as an empirical systems study with negative results**, not as a controller paper. Its claims are those marked defensible in the matrix, each with its stated model scope:
   - cross-model: allocator growth and bound; offload beats recompute on latency; verification necessary and sufficient; the reactive designs tested do not help;
   - gemma-only: survival under co-tenants at no cost; KV not material; static sufficient;
   - Qwen-specific: KV material; the fixed footprint and reserve exclude co-tenants.
3. **Open before submission:** B2 (systems related work), B3 (scripted claims table and figures), B4 (scrubbed release artifact).
4. **Optional validation V1** (A1 survival on Qwen under the P4-D4 guard criterion) needs the project lead's approval, a new pre-registration and a safety decision. It is not run.
5. **Paper B** ("Resource-Aware Recovery for On-Device LLM Agents") is a separate research line. It exists at the proposal stage only (`docs/AGENT_RECOVERY_*.md`). **No Paper B experiment is authorized.**

**Pending the project lead:** venue; V1; the Paper B go-ahead.

## D25 (2026-12-25): Paper A blockers B2–B4 closed and drafting started; Paper B R0 done: NARROW; R1 protocol drafted for approval

**Context:** the user's brief after D24. For Paper A: B2, B3, B4, a draft and venue recommendations. For Paper B: R0 and an R1 protocol proposal. No experiments.

**Paper A:**
- **B2:** `docs/PAPER_A_RELATED_WORK.md`, 56 references, each checked by search or fetch; spot-checks recorded. Novelty finding: the MLX allocator pool and the restore-beats-recompute result are known qualitatively, so they are presented as replications. The contributions are the pre-registered decomposition, detector blindness, the recompute safety reversal, the architecture-dependent policy verdict, the verified-restore bar, and the gate history.
- **B3:** `experiments/paper_a/build_paper_a.py` regenerates `reports/paper_a/CLAIMS_TABLE.md` and 4 figures from committed results, after verifying 42 frozen-code hashes. A unit test checks the regeneration. One correction surfaced: the cold Qwen restore speed-up is 21–24×; "21–29×" includes warm restores.
- **B4:** MIT `LICENSE` for the repository's own material; `THIRD_PARTY_NOTICES.md` (all dependencies permissive; LongMemEval MIT redistributed verbatim; Mooncake and SciFact not redistributed); `ENVIRONMENT.md`; `scripts/release/make_release.py`. The exporter produces a history-free snapshot that rewrites home paths and the local login and re-scans for leaks (paper-a profile: 0 leaks). The historical evidence files in this repository are unchanged, so the git history must not be published.
- **Draft:** `paper/paper_a_draft.md` v0.1.
- **Decision:** ready to draft, as an empirical measurement study. Venue path: workshop first; a main track (ATC / MobiSys) only after a second device. Not submitted.

**Paper B:**
- **R0:** `docs/AGENT_RECOVERY_R0_LITERATURE.md`, 51 verified references and 4 partly verified. 2026 preprints already cover idempotent and logged agent tool execution, duplicate-effect measurement, conversation-snapshot crash recovery and server-side restore/recompute policies.
- **Exit:** **NARROW, not stop.** The candidate contribution is resource-coupled recovery on one device (G1), a device-aware recovery decision (G3), mid-decode and mid-tool crashes (G4), and trajectory fidelity (G5).
- **R1:** `docs/AGENT_RECOVERY_R1_PROTOCOL_DRAFT.md` covers the harness, smokes and pre-registration only, with a kill criterion at R2. **It is not approved, and nothing has been implemented or run.**

**Pending the project lead:**
- Paper A: venue; V1; the copyright-holder line.
- Paper B: R1 approval; the model choice; the R1 budgets.

## D26 (2026-12-25): Paper B R1 harness validated; R2 pre-registration frozen; GO for R2, pending approval

**Context:** the R1 authorization covered harness implementation and validation smokes on Qwen3-VL-8B under a 6 h budget, with an SSD refusal at 8 GB and a hard limit at 10 GB. It did not cover R2 baselines or the resource-aware controller.

**Before implementation:**
- `docs/AGENT_RECOVERY_R1_LITERATURE_ADDENDUM.md` records the full-text review of the five unread papers (plus A11 and A12) and the audit of smokes E1–E7 and baselines B0–B6.
- **Prior-art coverage.** Scenarios (a) and (b) with real process kills are covered by "Idempotency Is Not Recovery". Scenario (c) is covered by A12. **Scenarios (d)–(f) are covered by no prior work.**

**Freeze.** The final R1 protocol (with acceptance criteria), the R2 pre-registration and the code hashes were committed at `055b330`, before any validation run.

**Amendments:**
- **0** (pre-freeze): explicit M-RoPE text positions, needed for correct decoding after a cross-process KV restore; per-turn JSON stop.
- **1:** one KV checkpoint in the long-context cases, for the write budget.
- **2:** the co-tenant runs on the venv Python, as in Paper A.

**Results** (`reports/R1_validation.md`):
- E1 78/78 agreement, tamper detected;
- E2 every point hit, scripted runs deterministic, real (f) demonstrated (B6 re-faulted twice under a 3.07 GB co-tenant; B5's restore did not);
- E3 39/39 controls;
- E4 9/9 pass^3, 0 overclaims;
- E5 restore and recompute both token-identical to the uninterrupted run (3/3);
- E7 B3 lossless at 3/3 depths, B0 re-sends k+1;
- safety clean: 0 guard trips, no swap growth, 7.39 GB written, about 46 min.

**Caveats:**
- The real-(f) trigger is a projection from the MLX allocator peak against an experimental threshold; the sampled headroom never went below the threshold.
- Unverified KV restore failed visibly ("!!!!" output), not silently.
- Writes for per-step checkpoints are large (about 0.15 GB per short episode).

**Decision:** the frozen R2 GO rule is met: **GO for R2**. R2 runs only after the project lead approves it. That approval must also set R2's SSD budget, which is estimated at about 70 GB for the B2/B5 kill faults as pre-registered, or approve a pre-data checkpoint-frequency amendment.

**Other:**
- Gemma remains a future comparison.
- The resource-aware controller is not built.
- Paper A stays frozen. Its manuscript work should check whether any Paper A restore ran across processes, because of the mlx-vlm rope-state behaviour found here.

## D27 (2026-12-25): Paper B R2 complete; the frozen kill criterion fired: characterisation result; RQ2 not entered

**Context:** R2 Option A approval: the frozen schedule unchanged; SSD refusal at 220 GB, hard cap 260 GB.

**Run:**
- 1,728/1,728 scheduled episodes (9 eligibility, 7 × 243 baseline, 18 declared controls).
- 0 missing, 0 replaced, 0 timeouts, 0 guard trips.
- Swap 2,565 → 2,477 MB; maximum OS pressure level 1.
- 204.49 GB written (estimate 209.6 GB); 7 h 05 min.

**Results** (`reports/R2_results.md`):
- **B5 and B6:** 243/243 recovered (Wilson 98.4–100%), 0 duplicates, 0 lost committed work, 0 overclaims.
- **B2, B3, B4:** 68–69% recovered; duplicates at inflight, ack-loss and outcome-not-yet-durable points, and at mid_prefill.
- **B0, B1:** 34.6% recovered.
- **Projected re-faults:** 3/1,722 recovery attempts (B3 1, B6 2, B5 0). No observed OS pressure events.
- **Restore vs recompute at 4.5K tokens:** verified restore is about 3.4× faster to recover (4.5 s vs 15.4 s median).

**Decision (frozen rules, applied as written):**
- **Kill criterion fires** for B5: 100% recovered (lower CI 98.4%, reported); re-fault rate 0% < 1%.
- **Paper B becomes a characterisation result** ("prior-art recovery is sufficient on this device under the tested conditions"). **RQ2 is not entered** (gap 0.5% < 20%; re-fault rate 0% < 5%). M2/R3 and R4 are not started.

**Key limitation:**
- **Milder stress than calibrated.** The co-tenant lowered measured headroom by only about 1.1–1.8 GB, not the planned 2.7–2.9 GB, so the memory stress was milder than intended.
- **Scope of the verdict.** It does not establish that recompute is safe under the intended stress.
- **Re-test.** Re-testing under tighter memory would need a corrected calibration and a new, approved pre-registration.

**Paper A:**
- The read-only position audit was accepted; no frozen result changed.
- A one-line limitation was added to `paper/paper_a_draft.md`.

## D28 (2026-12-25): Memory Recovery (Paper B) closed; NO-GO for R3/R4; new, separate track opened for design only

**Memory Recovery:**
- **Closure:** `reports/MEMORY_RECOVERY_FINAL_CLOSURE.md`, `reports/MEMORY_RECOVERY_CLAIM_MATRIX.md`, `docs/MEMORY_RECOVERY_DECISION_LOG.md`.
- **Decision.** Per D27's fired kill criterion: NO-GO for R3 (resource-aware controller) and for R4. No new memory experiments.
- **Central limitation.** The R2 memory stress was milder than the frozen calibration intended (closure §3.1). Paper B does not claim that recompute is safe under severe pressure, and B5 is prior art, not a contribution.

**New track:**
- **Scope.** "LLM Failure Recovery for Stateful Agents" (`research/llm-failure-recovery/`) is a separate track. It does not rename or extend Paper B, and its claims are not merged with the memory studies.
- **Authorized:** literature review, design, CPU-only infrastructure and deterministic smoke tests.
- **Not authorized:** model-based experiments, a new recovery algorithm, any submission.

## D29 (2026-12-25): LFR track, R1 tier M (mock, CPU-only) run and evaluated; no residual in the primary block

**Approval:**
- **Tier M.** The project lead approved "tier M R1 on the mock, CPU-only".
- **Standing pre-approval.** The project lead added "always approve similar requested above". This is read as pre-approving CPU-only mock blocks of the same kind. It does not cover tier L, model runs, submission, pushing or installs.

**What ran:**
- **Pre-data declarations:** Amendment 1 (`research/llm-failure-recovery/R1_PROTOCOL.md` §13) and calibration (`results/lfr/r1_calibration.json`) were committed before LFR-test opened.
- **Episodes:** 18,240, with 0 harness errors.
- **Results:** `research/llm-failure-recovery/R1_TIERM_RESULTS.md`.

**Findings (mock and simulated semantics only):**
- **Block P, one-shot faults:**
  - L4 (journal + keys + reconciliation + service restart) recovered 120/120 in all 11 classes with 0 duplicates.
  - L2 matched L4 except on service crash and agent failure, where it has no mechanism.
  - L1 duplicated in 87/120 F9t episodes.
  - L5 and L6 were identical to L4.
  - Exit criteria (a), (b) and (c) were **not met**.
  - One §9 expectation was not held: continuing a cut stream cost +4 tokens vs regenerating.
- **Block S1, persistent faults:** only L6 fallback recovers persistent 429/503.
- **Block S2, simulated hosted tools:** every client-side mechanism duplicates in 33/60 (F9) and 27/60 (F4g) episodes. Only provider dedup with a stable request id removes the duplicates. This formally matches exit example (b), but it was predicted by construction and is simulated.

**Decision:**
- **No R2 on block P.**
- **The C3 residual (effectful model calls)** would need real provider semantics. That means paid APIs, which are excluded, or a local server with server-side tools, which is tier-L-like and not approved. It is **recorded as an open question, not pursued.**
- **Tier L** is not approved and not started.
- **Project-lead decision needed:** close the LFR track as a characterisation result, or approve a tier-L study of C3/C4.

## D30 (2026-12-26): LFR track, R1 tier L limited real-model validation run; NO-GO, the track closes as a characterisation result

**Approval:**
- **Tier L.** The project lead approved "LLM Failure Recovery — Tier L Authorization": a limited real-model validation with the local Qwen3-VL-8B. The limits were no R2 matrix, no new controller, no training, no paid APIs, no installs, at most 3 hours, and LM Studio restored to `qwen/qwen3-vl-8b`, 8192, 4.
- **Pre-data declaration.** `research/llm-failure-recovery/R1L_PROTOCOL.md` and `R1L_FREEZE.json` were committed before any LFR-test model episode (`d532647`).

**Departure from R1_PROTOCOL §3.** That section planned a separate server process for tier L. The authorization instead named the existing local model and asked for LM Studio to be restored, so the run used the everyday LM Studio instance. LM Studio was changed only by `lms unload` and `lms load` for the fallback blocks, and was restored and verified afterwards. `lfr/proxy.py`, whose docstring forbids this, was not used: the tier-L runner `lfr/r1l.py` wraps the same fault layer.

**What ran:**
- **Episodes:** 456, from 08:07 to 09:01 EST. 0 harness errors; 0 safety stops.
- **Results:** `research/llm-failure-recovery/R1L_RESULTS.md`.

**Findings (real model; all faults injected):**
- **Q1, decision consistency:**
  - In every task-correct episode under retry, resume or restart (0/242), the model's tool decisions were identical to the fault-free reference. Two fault-free runs per task were identical (24/24).
  - The real-model outcome categories reproduced tier M in 312/312 matched episodes.
  - Duplicates appear only under L3 × F10, from replaying without keys.
- **Q2, provider-executed tools: NOT TESTABLE.**
  - LM Studio's MCP integrations accept only public addresses for per-request servers.
  - Enabling `mcp.json` servers would need an everyday-settings change.
  - There is no client idempotency key and no retrievable request record.
  - A client disconnect cancels generation.
  - C3 remains simulated only.
- **Q3, fallback:**
  - L6 restored availability, with a correct task in 24/24 (outage from the first request) and 12/12 (outage mid-task, cold fallback with a model swap). L4 managed 0/36.
  - Gemma's decisions matched the Qwen reference in 36/36.
  - The cold switch costs about 6 s, because the two models cannot be resident together.

**Decision:**
- **NO-GO**, by the frozen rules: no GO condition holds.
- **The LFR track closes as a characterisation and replication result.**
- **C3** stays an open, untested question. Testing it would need paid APIs (excluded) or an LM Studio configuration change (needs approval).
- **No further phase** starts without new approval.

## D31 (2026-12-26): publication-readiness sprint; Paper A draft v0.2; Paper B form assessed; LFR marked NO-GO / Characterisation Complete

**Approval.** Project-lead brief "Autonomous Research Sprint — 8 Hours" (publication readiness). It authorized no new experiments, no inference, no training, no LM Studio changes, no installs, no submission and no push.

**Paper A:**
- **Draft v0.2** (`paper/paper_a_draft.md`), with the bibliography `paper/paper_a_refs.bib`.
- **Claims re-verified against the source artifacts:** 15 corrections and 10 omitted caveats, listed in `reports/PAPER_A_REVISION_REPORT.md`. The key ones:
  - Qwen stops are projected trips, not guard trips;
  - every memory "MB" in the instruments is MiB.
- **Erratum for a frozen report** (`reports/P4D6_final_decision.md` §6.1). Δ5 is about 1.8 GiB stricter than the 4,096 MiB guard, not "about 1.4 GB"; 1.4 GiB is the gap to the 4,608 MiB margin. The erratum is recorded in the revision report §5; the frozen file is not edited, and no verdict changes.
- **Venue assessment:** `reports/PAPER_A_VENUE_ASSESSMENT.md`. Primary: EuroMLSys 2027 (paper due 2027-02-10 AoE, verified on the official page). Backup: EMDL at MobiSys 2027 (not yet announced).

**Paper B:**
- `reports/PAPER_B_CHARACTERIZATION_OUTLINE.md`.
- **Recommendation:** a technical report, optionally a short workshop paper. A standalone full paper is not supported.
- **No manuscript has been started.** The publication form is the project lead's decision.

**LLM Failure Recovery:**
- `research/llm-failure-recovery/LFR_CLOSURE.md`. Status **NO-GO / Characterisation Complete**.
- **Kept explicit:**
  - provider-executed tools were not validated on a real provider;
  - the tasks specified exact tool actions;
  - zero decision divergence does not establish reliability for open-ended agents;
  - the primary model was not actually crashed in tier L.

**Validation:**
- Every frozen hash pin was checked: 107 entries. 7 differ, and all 7 are documented amendments or R2 pre-run pins (detail in `reports/RESEARCH_PUBLICATION_READINESS.md`).
- Paper A and R2 analyses regenerate byte-identically. 533 tests pass. The release dry run gave 0 leaks.

## D32 (2026-12-26): Paper A v0.3 archived, not submitted

**Approval.** Project-lead brief "Paper B — Real Memory Pressure Calibration", Phase 0.

- Paper A v0.3 (`paper/paper_a_v03.md`, `paper/submission/`, `reports/PAPER_A_V03_SUBMISSION_READINESS.md`) is **ARCHIVED / NOT SUBMITTED**. A status banner was added to those three files; nothing else in them changed.
- No EuroMLSys 2027 submission is being prepared; no typesetting tools were installed.
- Frozen experimental evidence (P4-D0 … P4-D6, Paper A build outputs) is untouched.
- Errata recorded in the readiness report (1.3 GiB margin gap; Qwen's 36 MiB allocation step) stay as recorded there.

## D33 (2026-12-26): Paper B real memory pressure calibration (PB-C1): NO-GO for a recovery experiment as specified

**Approval.** Project-lead brief "Paper B — Real Memory Pressure Calibration". PB-C1 is a new, separately numbered calibration phase: not R3/R4, no fault injection, no recovery baselines, no controller.

**Protocol:** `docs/PAPER_B_C1_CALIBRATION_PROTOCOL.md`, frozen at `700cf7c` before data.
- The series runner (`experiments/pbc1/run_series.py`) and the analysis (`experiments/pbc1/analyze_pbc1.py`) were written after the freeze. They implement protocol §5–§7 without changing any threshold or criterion.

**Runs:** N1–N3 (no LLM, model unloaded) and Q1–Q3 (Qwen serving the fixed workload). Data are in `results/pbc1/`; the report is `reports/PAPER_B_REAL_MEMORY_PRESSURE_CALIBRATION.md`.

**Findings:**
- **Safe:** 0 safety stops, 0 samples below the 4,096 MiB guard, kernel level never above 1, 0 swap growth.
- **Displacement:** 1.01 MiB of headroom per MiB held without the LLM (R2: 0.38–0.66).
- **Band reached** in 6/6 trials.
- **No OS-level pressure:** no compression and no swap-outs.
- **The band cannot be held with Qwen serving:** 48–82% in band. The LM Studio worker's footprint swings by about 700 MiB per request.
- **Latency** is thermally confounded (level 2 in Q2 and Q3).

**Outcome:**
- Under the frozen rule's literal reading: **NO-GO**. C3 and C4 fail, and C6 fails on N2 by 8 MiB under the "every trial" text.
- Under the §6-heading reading (Q trials only): CONDITIONAL GO.
- Recommendation: **NO-GO for a recovery experiment as currently specified.** Candidate fixes for a separately approved PB-C2 are listed in the report §9. Nothing has been started.

**LM Studio:** restored and verified as `qwen/qwen3-vl-8b`, context 8192, parallel 4.

## D34 (2026-12-26): Paper B PB-C2 adaptive pressure stabilization: NO-GO (series stopped in F1)

**Approval.** Project-lead brief "Paper B — PB-C2 Adaptive Pressure Stabilization": CPU-controlled calibration with bounded local Qwen inference, 4 h cap. No recovery experiment or algorithm.

**Protocol:** `docs/PAPER_B_C2_CALIBRATION_PROTOCOL.md`, frozen at `837054d`; amendment 1 (`8360c21`, before data) is a module rename.
- **Controller:** a bounded feedback controller on the 6 s trough (one request period), compensated for the stressor's own allocation, with hysteresis and rate limits.
- **Gates:** G1–G5 (≥ 90% trough in band in each of 3 trials, safety, stability, release, reproducibility).

**What happened** (`results/pbc2/`, `reports/PAPER_B_C2_PRESSURE_STABILIZATION_RESULTS.md`):
- **F1, the first trial, stopped:**
  - a false-positive watchdog kill at 22 s into control, caused by a non-atomic heartbeat write/read race (a defect);
  - the orchestrator did not detect the stressor death (a defect);
  - OS thermal level 2 at 201 s triggered the frozen stop.
- **The frozen series rule cancelled the other five trials.**
- **The controller was never tested in a valid window.**
- **No memory safety threshold was approached:** minimum headroom 4,943 MiB, kernel level 1, swap growth 0.

**Outcome:** **NO-GO** under the frozen gates.

**Binding constraint for any rerun:** thermal. The PB-C1 workload reaches level 2 at about 200 s of serving on this fanless Air.

**Fixes:** post-data fixes at `94bb9a7`, not used for data.

**Rerun:** a rerun (PB-C2b) needs approval and a thermal-plan decision (report §10).

**LM Studio:** verified as `qwen/qwen3-vl-8b`, context 8192, parallel 4. Nothing pushed.

## D35 (2026-12-26): Paper B PB-C2b (12 s request interval): NO-GO

**Approval.** Project-lead brief "Paper B — PB-C2b Authorization", option (a): the Qwen request interval goes from 6 s to 12 s, with no safety limit relaxed.

**Protocol:** `docs/PAPER_B_C2B_CALIBRATION_PROTOCOL.md`, frozen at `5959175`.
- The workload differs from PB-C1 and PB-C2 (12 s interval), as documented.
- The cycle-low window is 12 s (one request period).
- The band, guard, thermal stop, watchdog and gates are unchanged.

**Steps:**
- CPU tests 555/555.
- Live preflight P0–P3 all pass (`2f7dd87`).
- Thermal pilot PASS: thermal level 0 for 330 s (`51a6ae1`).
- Frozen series F1 M1 M2 F2 F3 M3 completed without any safety stop.

**Results** (`results/pbc2b/`, `reports/PAPER_B_C2B_RESULTS.md`):
- **Feedback cycle low in band:** 84.2 / 92.0 / 92.1%. F1 is below the ≥ 90% gate, so G1 and G5 fail.
- **Other gates:** G2 safety, G3 stability and G4 release pass in all F trials.
- **Fixed allocation:** 49.4 / 100 / 100%. Feedback showed no advantage.
- **Safety and pressure:** kernel level 1 throughout (no OS-level pressure); swap growth 0; thermal 0 throughout; minimum headroom 4,984 MiB.
- **LLM:** latency and throughput unchanged.

**Outcome:** **NO-GO.**
- **Shown:** low-headroom conditions can be held and released safely under the 12 s workload.
- **Not shown:** that they can be held reproducibly at the frozen 90% standard.
- **Not evidence of** OS-level memory pressure or a recovery method.

**LM Studio:** verified as `qwen/qwen3-vl-8b`, context 8192, parallel 4. Nothing pushed. No recovery experiment is authorised.

## D36 (2026-12-26): Paper B R3 event-triggered recovery under constrained memory: CHARACTERIZATION COMPLETE

**Approval.** Project-lead brief "Paper B — Event-Triggered Recovery Under Constrained Memory" (8 h, local only). It is a new, separately pre-registered experiment: not a continuation of PB-C2b, and not the R2 pre-registration's M2 stages.

**Protocol:** `docs/PAPER_B_R3_EVENT_TRIGGERED_RECOVERY_PROTOCOL.md`, frozen at `e5c682c`.
- Amendment 1: preflight scenario 5 only, before any pilot or confirmatory data.
- Amendment 2: figure layout only, after the data.

**Design:**
- B5 (verified KV restore) vs B6 (recompute), both with journal, keys and reconciliation.
- 18 paired cells × {control, constrained} = 72 episodes.
- **Trigger:** measured headroom in [6,144, 6,656] MiB at the recovery boundary (a barrier before the first restore or recompute), held by the PB-C2b stressor and watchdog.
- All safety thresholds unchanged. R1/R2 code reused unchanged.

**Steps:**
- CPU tests 582/582.
- Live preflight 6/6.
- Pilot 7/7 (8/8 recovered, thermal 0).

**Results** (`results/r3/confirm/`, `reports/PAPER_B_R3_EVENT_TRIGGERED_RECOVERY_RESULTS.md`):
- **Validity:** 72/72 valid; trigger accuracy 36/36.
- **Correctness:** 72/72 recovered; 0 duplicates; 0 safety stops.
- **Memory:** allocator rises identical in both conditions (674 / 1,698 MB, reproducing R2). The closest approach was B6 constrained at 4,545 MiB (guard 4,096); 2 soft-floor sheds.
- **Latency** (`L_r2`, constrained/control):
  - recompute unchanged (1.01);
  - restore 1.08 (CI 1.03–1.17; about +0.2 s, from journal catch-up), not material.
  - B6/B5 3.6× control and 3.3× constrained: no ranking change.
- **Conditions:** kernel level 1 throughout (no OS-level pressure); swap 0; thermal never 2 (level 1 in 28% of readings).

**Frozen rules:** V and R hold. F1, F2 and F4 do not hold. F3 holds for B5 only: system-level drop smaller under the constraint, 0.74×.

**Outcome:** **CHARACTERIZATION COMPLETE** (outcome 1: reproduction of R2; no new memory-dependent failure mode). Recommendation: close Paper B as a characterisation result; no further controller.

**LM Studio:** restored and verified (`qwen/qwen3-vl-8b`, 8192, parallel 4). Nothing pushed. No further experiment started.


## D37 (2026-12-27): Paper B final research closure: ARCHIVED — CHARACTERIZATION COMPLETE — NOT SUBMITTED

**Approval.** Project-lead brief "Paper B — Final Research Closure and Archive". It covers documentation, verification and archival only: no experiment, controller, training, submission, upload or push.

**Decision.** Paper B's final status is **ARCHIVED — CHARACTERIZATION COMPLETE — NOT SUBMITTED.**

**Reasons:**
1. **The pre-registered R2 controller-development gate was not met:**
   - the kill criterion fired (B5 243/243 recovered, memory-schedule re-fault 0/36);
   - the RQ2 entry rule failed on both conditions (B5 vs oracle gap 0.5% against the required 20%; re-fault 0% against the required 5%).
2. **R3 (D36) did not reveal a new memory-dependent failure mode.** At about 6.25 GiB of measured headroom at the recovery boundary, B5 and B6 recovered 72/72 with 0 duplicates. Allocator rises and ranking were unchanged.
3. **The calibration line produced no reproducibly holdable regime at the frozen standard** (PB-C1, PB-C2 and PB-C2b all NO-GO). Further stress would need the standing memory and swap safety rules to be relaxed.

**What is and is not claimed:**
- **Not claimed:** OS-level memory pressure or an OOM (kernel level 1 throughout every phase), or a novel adaptive recovery algorithm (B5 is prior art).
- **Faults:** every fault was artificially injected.

**Final report:** `reports/PAPER_B_FINAL_TECHNICAL_REPORT.md` (sections 1–11).

**Verification** (CPU-only, 2026-12-27):
- **Tests:** 582/582 pass.
- **Analysis reproductions,** run in a temporary git worktree so committed results were never regenerated in place:
  - byte-identical: R2, R3 (confirmatory, pilot and preflight), PB-C1, and PB-C2b (with its documented `--no-hist` flag);
  - PB-C2: the rerun adds only the descriptive fields `W` and `mode` (no value changes) and re-renders its figure, because the analysis code was later extended for PB-C2b. This is the known effect recorded in the PB-C2b report; the committed PB-C2 outputs stay as recorded.
- **Hash pins:** R2 `prerun_hashes.json` 14/14 match. R1 and R3 differences all match their recorded amendment hashes. 0 unexplained.
- **Frozen evidence:** unchanged since the commits that recorded it (`git log` per directory). No result file was modified in this closure.
- **Privacy:** no credentials or tokens in tracked files, and no home paths or identifiers in Paper B files. Pre-existing P0–P2 console logs contain home paths; they are frozen, so they are left unchanged and redacted by `scripts/release/make_release.py`.
- **Environment:** no experimental processes running; no new dependencies; LM Studio unchanged (`qwen/qwen3-vl-8b`, context 8192, parallel 4).

**Documentation discrepancies found** (frozen reports not edited; listed in the final report §11.3):
- R2 B5 `lost_work_resends` is 11 in `analysis.json`, where the R2 report says 10 (duplicates 0 either way);
- the R3 total device writes are 105.6 GB decimal (98.4 GiB), not the "98 GB" in the R3 completion message.

**Paper A:** status unchanged: draft v0.3 **ARCHIVED / NOT SUBMITTED** (D32). **Both papers are closed.** Nothing pushed or submitted.

## D38 (2026-12-29): Multi-agent failure detection, diagnosis and recovery: NO-GO for selective recovery

**Scope.** New, separate track in `research/multi-agent-recovery/` (8-hour study, local Qwen3-VL-8B, simulated applications). It shares no claims with Papers A or B. MyPCBench was assessed but not run.

**Decision.** NO-GO for dependency-aware selective recovery as a contribution. The frozen rule's GO condition failed. Its CONDITIONAL GO clause can be argued to hold only for whole-trace LLM diagnoses of injected faults; the decision deliberately does not rely on that.

**Evidence** (`research/multi-agent-recovery/docs/REPORT.md`):
- natural failures, 31 of 64 runs: restart 2/31, restart + feedback 12/31 (post hoc control), selective + feedback 13/31, per-step check and retry 13/31 with fewer tokens and no wrong irreversible effect left;
- injected failures, 209: restart and correctly aimed selective recovery both 209/209, selective with 61% fewer tokens (published result, replicated);
- plausible wrong choices, 19 of the 31 natural failures: 1/19 repaired by per-step check and retry.

**Limits.** The first held-out run was discarded for two harness defects, so the held-out templates had been seen when the harness was fixed. 12 of the 13 natural repairs come from two templates.

**Next, only if the track continues:** detection of plausible wrong choices in natural failures, on new templates and at least two models, with the stop rule in the report.

## D39 (2026-12-29): Cross-agent semantic failure detection and constraint verification: NO-GO

**Scope.** Follow-up to D38 in `research/multi-agent-recovery/cav/` (8-hour study, local models, simulated applications, natural failures only). MyPCBench was not run. D38 is unchanged.

**Decision.** NO-GO for cross-agent verification as a contribution.

**Evidence** (`research/multi-agent-recovery/docs/REPORT_VERIFICATION.md`; 48 held-out tasks in 8 new families, 38 wrong steps, 46 correct steps, executor Qwen3-VL-8B):
- **Cross-agent information (H1):** per-constraint verification caught 20 against 15 of 38 with Qwen as verifier, and 16 against 16 with Gemma. Pooled +6.6 points (95% interval -1.4 to +15.3); required 10.
- **Dead-end solver (H2):** +17.1 points pooled as frozen, which would have met the rule for CONDITIONAL GO. A scoring defect found after the results produced 6 of its 13 extra detections; without them +9.2 points (1.6 to 17.9), 6 of 7 from one family. **The decision treats the frozen number as invalid under the protocol's defect clause.** This correction is post hoc and the miss is narrow.
- 27 of 38 failures break a constraint on one agent's own result.
- A single agent solved 21 of 48 tasks, the team 10.
- **Literature:** the main method claims are published; a comparison on natural failures was not found in about 20 searches.

**Limits.** One executor; retries, Gemma as executor and the three-vote control were not run; small synthetic sample; 10 executor runs were invalidated and rerun before any verifier result.

**Next.** Stop. Two narrow questions with stop rules are in section 11 of the report.

## D40 (2026-12-29): Multi-agent failure recovery track archived; single-agent computer-use study opened

**Decision.** The multi-agent track (`research/multi-agent-recovery/`) is archived as NO-GO after D38 and D39. Its code, data, reports, negative results and reproduction steps stay unchanged. No completed recovery or cross-agent verification experiment is repeated.

**Opened.** `research/computer-use-agent-learning/`: does a small local model used as a single computer-use agent have a measurable, trainable capability gap? Eight-hour study, no model training. It shares no claims with earlier tracks.

## D41 (2026-12-30): Single-agent computer-use study: NO-GO for post-training now

**Decision.** No training. The frozen gap gate (G1) failed: Gemma's failures split over four causes, none in more than 3 of 8 task families, while Qwen's are mostly wrong decisions (5 of 10 failures, 5 families). No shared cause was established.

**Evidence.** Simulated held-out tasks, graded by code, not an official benchmark. Baseline: Gemma 4/24, Qwen 5/15. Correct actions given: 20/24 and 14/16. Best cheap fix for Gemma: conditions listed first, 9/24.

**Incomplete.** Qwen's B3-B6 and most of B2, the learning-signal samples (G3), retries, Gemma with reasoning on, and the browser version did not run. G2 and G3 are untested, not passed.

**Next.** `research/computer-use-agent-learning/docs/ROADMAP.md`; nothing in it is approved.

## D42 (2026-12-30): Decision-making with complete information: NO-GO for post-training

**Decision.** No training. D41 left one hypothesis open: small models still decide wrongly when every fact is supplied. It was tested on six new task families with a frozen rule. The shared-deficiency gate (G1) failed: both models fail most tasks in only one family (airport rides); three were needed. D41 is unchanged.

**Evidence.** Simulated tasks, graded by code, not an official benchmark. All facts given: Gemma with reasoning on 13/18, Qwen 4/18. Correct actions given: 6/6 each. Simple prompting did not help Qwen (1/12 against 4/12). Turning Gemma's reasoning on raised 16 earlier tasks from 9 to 13 correct (lenient reading, p = 0.29). Seven of Qwen's 14 failures are repetition loops under greedy decoding, and two more ran out of length.

**Incomplete.** Original agent, acting with facts, and feedback in both models; simple prompting and programs for Gemma; part of the samples. G2 and G3 are untested or partial, not passed. None of this can change G1.

**Next.** `research/computer-use-agent-learning/docs/ROADMAP.md`; nothing in it is approved.

## D43 (2026-12-30): Official MyPCBench on local hardware: CONDITIONAL GO for a small evaluation

**Decision.** The official MyPCBench virtual machine, tasks, runner and judge code run on the 24 GB Mac without KVM. A small official evaluation is feasible under two conditions: an approved budget for the paper judge (or a local judge checked against human labels), and a model that fits the official agent. This is a decision about infrastructure. D41 and D42 are unchanged and no training is proposed.

**Correction.** The earlier finding "cannot run here, needs `/dev/kvm`" was wrong. KVM affects speed only.

**Evidence** (`research/computer-use-agent-learning/docs/OFFICIAL_MYPCBENCH.md`, trajectories in `results/official/`): the official no-model check passes; 7 agent runs on 4 official tasks were completed and recorded, none did the task. One repeated task gave the same outcome. No official score exists. **Local judge, not official** (completed after the study, same evening): Qwen3-VL-8B graded all seven runs twice; the 29 verdicts were identical, 44% for the two chat-message runs and 0% for the other five. Two of its four passed items are wrong in both passes, so it is stable here but not validated, and the first condition stands.

**Findings about the setup.** (1) Under emulation the service that moves the seeded dates is killed after 120 s and the machine still looks healthy; longer limits fix it. (2) The official grader counts judge errors as failed items. (3) A crashed agent is still marked complete. (4) Qwen3-VL-8B does not fit the official XML tool format; with JSON calls it does.

**Limits.** One model, 25-30 steps, three tasks with a working format: no success rate and no claim about capability. Leads only: two of those three ended in repeated actions, one reported success after doing something else.

**Next.** `research/computer-use-agent-learning/docs/ROADMAP.md`, item 5; nothing in it is approved.

## D44 (2026-12-31): First official MyPCBench tasks with a local model: CONDITIONAL GO for one test of action feedback

**Decision.** One next experiment is supported: detect replies whose text and action differ, and tell the model when nothing happened. It is proposed as D45 and not approved. No training. D41, D42 and D43 are unchanged.

**Evidence** (`reports/D44_official_baseline.md`, data in `results/official/d44/`). Qwen 3.5 9B works with the official agent unchanged. 7 of 30 frozen tasks were run at 25 steps: none completed, 1 of 43 rubric items met by reference verdicts. In 29 of 29 cases an announced scroll, drag or triple-click was not sent, in 5 runs of 4 categories, counted without a model judge. An added sentence in the prompt did not help (0 of 12 against 0 of 12). **These are not official scores.**

**Local judge.** Qwen3-VL-8B gave the same verdict twice for 42 of 43 items, but 6 of its 7 passed items (7 of 8 in the second pass) are wrong by the reference, which is Claude's and not human. It must not be used for scores. Validation against people is **PENDING**: 72 items are ready to label, none is labelled.

**Findings about the setup.** (1) The official agent cannot type into the VM's terminal, because it pastes with Ctrl+V; this decided 2 of 7 runs. (2) A background service of the VM changes seeded data in the first minutes after the snapshot.

**Limits.** 7 of 30 tasks, one try each, one 4-bit model on one server, 25 instead of 100 steps. Why the actions are dropped is not established: model, quantization, server and the one-action rule of the prompt are all possible.

**Next.** `research/computer-use-agent-learning/docs/ROADMAP.md`, item 5; nothing in it is approved.

## D45 (2026-12-31): Telling the agent about actions without effect: NO-GO

**Decision.** Stop. One factual line of feedback ("You announced a scroll, but the action you sent was mouse_move ...", "The screen did not change ...") does not reduce steps without effect. No extension to further tasks, no training. D41-D44 are unchanged.

**Evidence** (`reports/D45_action_feedback.md`, data in `results/official/d45/`). Seven official tasks, each once with and once without feedback, Qwen 3.5 9B, 25 steps: 47 of 168 steps without effect with feedback, 42 of 166 without; the rule fixed in advance asked for at most half. After being told that a scroll was not carried out, the next action was a scroll in 0 of 25 cases. No task was completed; 3 and 1 of 43 rubric items met (Claude's verdicts). **Not official scores.**

**Findings about the setup.** (1) The repair of terminal typing works. (2) The official image moves the dates of 52 mails forward every 5 minutes; `official/settle.sh` stops it. (3) One run without feedback claimed success after damaging the file.

**Limits.** One run per task and version, and chance is large: in one task the two runs differ by 10 to 0 although no feedback was ever shown. The study excludes the large effect asked for; it does not show harm.

**Next.** `research/computer-use-agent-learning/docs/ROADMAP.md`, item 5; nothing in it is approved.

## D46 (2027-01-01): Changing the action format in the prompt: NO-GO

**Decision.** Neither allowing movement and scroll in one reply nor asking for a direct scroll makes Qwen 3.5 9B send the scroll it announces. No prompt repair, no further benchmark runs, no training. D41-D45 are unchanged. This is an engineering diagnostic, not a research result.

**Evidence** (`reports/D46_action_format_diagnostic.md`, data in `results/official/d46/`). Ten recorded D45 states, asked again without the VM: 0 scroll calls in 10 replies for each of the three prompts. The parser is not the cause: in the recorded D45 runs, 5 of 5 written scroll calls were carried out.

**Lead, found afterwards and not tested.** In D44 and D45, when the first announced scroll of a run was not sent, none of the 70 later ones was; when it was sent, both later ones were. The model may repeat its own earlier pattern.

**Limits.** One pass of 30 replies, four source runs, one 4-bit model, one wording per version. All ten states already hold earlier unsent scrolls, so the first scroll of a run was not tested.

**Annotation.** The 72 rubric items are ready for a person; none is labelled, validation stays **PENDING**.

**Next.** `research/computer-use-agent-learning/docs/ROADMAP.md`, item 5; nothing in it is approved.

## D47 (2027-01-01): Replay with a corrected history: a correct example makes the model scroll

**Decision.** The history explanation is supported in one form: Qwen 3.5 9B sends the scroll it announces when earlier replies in the request hold the scroll call (9 of 10 states, against 0 of 10 as recorded). Only removing the false claim does not help (0 of 10). A repair of the agent may be proposed; none is approved. No training. D41-D46 are unchanged.

**Evidence** (`reports/D47_corrected_history.md`, data in `results/official/d47/`). The ten D46 states, official prompt, without the VM. All nine scrolls are valid and go in the announced direction.

**Correction to D46.** The repair proposed there, to refuse the reply and ask again, is not supported.

**Limits.** One pass, four source runs, one 4-bit model. It shows that the model follows an example, not that a task gets solved. The first scroll of a run and the effect in an application were not tested.

**Next.** `research/computer-use-agent-learning/docs/ROADMAP.md`, item 5; nothing in it is approved.

## D48 (2027-01-01): A worked example in the prompt: INCONCLUSIVE, helps only before the first failure

**Decision.** No repair of the prompt is adopted. By the rule fixed in advance the result is INCONCLUSIVE: 5 of 13 new states (70% needed), 3 of 13 check states worse (2 allowed). D41-D47 are unchanged. No training.

**Evidence** (`reports/D48_prompt_example.md`, data in `results/official/d48/`). Recorded states, no VM, Qwen 3.5 9B. At the first announced scroll of a run the example gives a good scroll in 5 of 6 states, against 0 of 6 with the official prompt. After earlier unsent scrolls it gives 0 of 7, and 0 of 10 on the development states; the corrected history gives 7 of 7. An example that does not scroll works as well as one that does.

**Side effect.** With an example that scrolls down, all three scrolls announced as "up" went down.

**Limits.** Same four tasks as before, one model, next reply only. Variability was not measured (3 of 18 replies).

**Also.** The change of the bank data after the snapshot most likely comes from the official runner's own start, before the agent acts.

**Next.** `research/computer-use-agent-learning/docs/ROADMAP.md`, item 5.

## D49 (2027-01-01): Faulty history beyond scrolls: SUPPORTED; one deployable repair is a FIX CANDIDATE

**Decision.** Wrong calls in the history keep an error going in two models and for two kinds of failure. Leaving failed steps out of the history together with a worked example in the prompt is a candidate for a repair; it may be tested in whole runs, which is not approved here. D41-D48 are unchanged. No training.

**Evidence** (`reports/D49_history_and_errors.md`, data in `results/official/d49/`). Recorded states, no VM. Qwen 3.5 9B, scroll not sent, 10 new states: repair 7, as recorded 0, control with the failed steps kept 0. Qwen3-VL-8B, text or key missing, 11 states: completed history 11, repair 11, as recorded 0, control 0. A line that says the step failed: 0 of 21 (as in D45).

**Limits.** The 11 states are two runs, and for the repair only two different requests. Qwen 3.5 reaches the threshold exactly. The example changes 3 of 13 check states for the worse by the rule (2 allowed), one of them a scroll in the wrong direction. Next reply only. Both models are of one family. The thresholds are ours, because the plan reached us cut off.

**Next.** `research/computer-use-agent-learning/docs/ROADMAP.md`, item 5.

**Addendum (same day, `reports/D49_ADDENDUM_regression_check.md`).** The repair, corrected for scroll directions, was asked again in 17 new states: 9 proper scrolls, 12 needed; 1 wrong direction in 10 scrolls; 0 of 8 ordinary steps harmed. By the rule fixed in advance it is **not released for whole runs**. The figure of 7 in 10 is not confirmed; that the old failure does not return (0 of 17) is. Cause of the wrong directions: the official description of the amount does not explain the sign.

## D50 (2027-01-01): A prompt example on whole tasks: ENGINEERING FIX ONLY

**Decision.** The example text may become the default of the agent used here. Nothing more follows: no claim about finished tasks, no training, no research GO. The repair of D49 was not run, because it missed its entry test. D41-D49 are unchanged.

**Evidence** (`reports/D50_end_to_end.md`, data in `results/official/d50/`). Four official tasks, each once with the original agent and once with the example, 25 steps, Qwen 3.5 9B. Announced and not sent: 25 against 0. Steps without effect: 36 of 81 against 8 of 96. Tasks completed: 0 against 0. Rubric items met: 1 against 0 of 21. False claims of success: 1 against 0.

**Limits.** Four tasks, one run each; the smallest possible p value is 0.125. Verdicts are Claude's. Not official scores.

**Also.** The change of the bank data is explained and confirmed: the official runner's first call to the bank application creates two bookings. It is now made before the snapshot.

**Next.** `research/computer-use-agent-learning/docs/ROADMAP.md`, item 5; nothing in it is approved.

## D51 (2027-01-01): Validation of the local judge: PENDING

**Decision.** No validity is claimed for the local judge; it must not be used for scores. There are no human labels. Against Claude's verdicts it wrongly passes 6 of the 7 items it passes in D50, as in D44. 72 items from D44 and D45 and 42 new ones from D50 are ready (`reports/D51_judge_validation.md`).

**D48-D51 together** (`reports/D48_D51_SUMMARY.md`): **ENGINEERING FIX ONLY.** That failed calls in the history do harm, and that removing them helps, is published work since 2026; what may be new is small: actions announced and silently not sent in a computer-use agent.

## D52 (2027-01-01): More steps for the repaired agent: MIXED, no task completed

**Decision.** More steps are not pursued for this model. By the rule fixed in advance the result is MIXED: one of three tasks reached a milestone after step 25, two did not. D41-D51 are unchanged, including ENGINEERING FIX ONLY. No training.

**Evidence** (`reports/D52_long_horizon_capability.md`, data in `results/official/d52/`). Three official tasks, one run each, up to 100 steps, Qwen 3.5 9B. The runs ended at steps 13, 73 and 64, each with a wrong or only partly true report of success; none reached the limit. Tasks completed: 0. Rubric items: 3 of 13, all before step 25. After step 25: 87 steps, one milestone, 73 calls that had been sent before. Announced and not sent: 0 of 150.

**Limits.** One run per task; single runs differ a lot (the tax task went wrong from the start in D50). The one late milestone mostly makes up for a detour; without it the result would be CAPABILITY BOTTLENECK. Verdicts are Claude's. Not official scores.

**Next.** `research/computer-use-agent-learning/docs/ROADMAP.md`, item 5; nothing in it is approved.
