# P4 Roadmap — Cross-Layer Resource-Aware Memory Management for Personal LLMs

> **Status update (2026-12-25, D24).** All P4 phases through P4-D6 (row 3i) are done, and the P4-D experimental line is closed. The "Only P4-A runs now" line below is historical. Closure: `reports/P4_RESEARCH_CLOSURE.md`. Next research line (proposal only): `docs/AGENT_RECOVERY_ROADMAP.md`.

**Status:** approved 2026-12-21 (decision D4 in `docs/RESEARCH_DECISIONS.md`). Only **P4-A** runs now; every later phase starts only after the review of the phase before it.

**Focus:** practical memory management for Personal LLMs on a resource-constrained local device.

**Platform:**
- MacBook Air, Apple M5, 24 GB unified memory;
- LM Studio (MLX) with Gemma and Qwen models;
- local SQLite, LanceDB and FAISS;
- no paid cloud APIs and no root.

The Mac mini stays last.

## 0. Starting point (P3-K closed, D4)

P3-K ended **NO-GO under its frozen rule** (commit `d8c7d87`). The frozen protocols, raw results and reports are kept unchanged. No held-out experiment is rerun and no gate is changed after the fact.

**Carried forward as engineering defaults, not as proven claims:**

| Item | Status |
|---|---|
| Dense retrieval (Nomic + FAISS Flat) | Provisional default. Statistical superiority over BM25 is **not** claimed (H1 failed). |
| Memory-augmented document query (top 3 memory facts) | Kept. This was the strongest P3-K result. |
| Baseline context policy | Retrieve every turn, 4,096 evidence tokens, 25/75 memory/document. |
| Stable memory block | Kept as a documented latency–accuracy trade-off, not as the default. |
| Conversation-history invalidation | Enabled. |

**Unresolved measurement issue:** P3-K I1. Ground-truth matching appears to have collided with memory date stamps. This is recorded as unresolved and not reclassified.

**Not in P4:** further optimisation of retrieval algorithms.

## 1. Research directions

| # | Direction | Phase | Status |
|---|---|---|---|
| 1 | Resource probing and observability | P4-A | **Running now** (`docs/P4A_PROTOCOL.md`) |
| 2 | Multi-session cache contention | P4-B | Design below; run after the P4-A review |
| 3 | Contention-aware scheduling and KV-offloading feasibility (reassigned by the user's P4-C brief; D13) | P4-C | **Done** 2026-12-22: scheduling CONDITIONAL GO; offloading built into the runtime, without a control API |
| 3a | Contention-gated scheduling and device-aware KV research (user's P4-C1 brief; D14) | P4-C1 | **Done** 2026-12-23: scheduling GO; contention prediction CONDITIONAL GO; profiling CONDITIONAL GO; offloading-cost validation GO; tiering readiness INCONCLUSIVE (frozen §9.5 rule; predictor not GO, no residency-control path) |
| 3b | Prediction validation and controllable KV-cache feasibility (user's P4-C1-V brief; D15) | P4-C1-V | **Done** 2026-12-23: prediction GO (HL256; present contention, not forecasting); gated scheduling NO-GO (pooled HS P95 0.925 > 0.90; per-trace gains replicate); profiler CONDITIONAL GO (0.30% of a core); programmable KV cache CONDITIONAL GO (llama.cpp slot API; no OS-level release; not the study model); tiering readiness NO-GO (frozen §9.5) |
| 3c | Predictive, reactive and recoverable KV management (user's P4-D0 brief; D16) | P4-D0 | **Done** 2026-12-23: revisit prediction GO (modest; 60 s PR-AUC 0.142 vs 0.106); MLX cache control GO; minimal controller CONDITIONAL GO (react + recover help, prediction inert at λ = 2 s/GB); recovery GO; P4-D1 readiness CONDITIONAL GO |
| 3d | Resource-aware KV cache controller (user's P4-D1 brief; D17) | P4-D1 | **Done** 2026-12-23: prediction (decision value) NO-GO; incremental persistence CONDITIONAL GO (bit-exact rotating-cache deltas, 6.4 MB/turn vs 46–96 MB; only −15% in the controller trace); real OS-signal resource control NO-GO (responsive but not specific); recovery GO; overall CONDITIONAL GO (frozen rule) |
| 3e | Robust reactive memory control under real resource pressure (user's P4-D2 brief; D18) | P4-D2 | **Done** 2026-12-24: pressure detection GO (sustained external-rise detector, 0 false triggers vs 139 for P4-D1, 18/18 events, about 2 s); reaction NO-GO (0 false sheds, but no latency or write gain over P4-D1 or a fixed budget; B_min and recovery sizing failed; LRU-run safety events); recovery NO-GO by the frozen E5 code only (35/35 faults, 954/954 restores correct); overall NO-GO |
| 3f | MLX allocator-cache reclamation under real memory pressure (user's P4-D3 brief; D19) | P4-D3 | **Done** 2026-12-24: allocator characterisation CONDITIONAL GO (default cache grows about 650 MB per new-size prefill, not reclaimed by the OS); pressure-triggered clearing NO-GO (the external detector never fires on self-inflicted growth; reactive clearing still trips under 2–3 GiB co-tenants); cross-layer NO-GO (not eligible); correctness GO; overall NO-GO. Exploratory: a static `set_cache_limit(1 GiB)` had 0 / 3 trips at no latency cost |
| 3g | Bounded MLX allocator-cache evaluation (user's P4-D4 brief; D20) | P4-D4 | **Done** 2026-12-24: fixed-limit enforcement GO (cache held at the limit plus one buffer); memory stability GO (W1: limits ≤ 1 GiB 0 / 12 guard trips against the default's 4 / 4; 2 GiB 3 / 4); latency and throughput GO (W2 matched P95 1.01, throughput 1.01); correctness GO; overall GO. Recommended `set_cache_limit(512 MiB)` before model load |
| 3h | Active memory and KV-cache scaling under a bounded MLX allocator (user's P4-D5 brief; D21) | P4-D5 | **Done** 2026-12-24: KV scaling NO-GO (16 KiB/token; live KV ≤ 0.99 GB at every headroom minimum; trips driven by co-tenant + prefill transient); static KV management CONDITIONAL GO (OFF512: 512 MiB budget + verified offload, only policy safe in 3 / 3 seeds; P95 non-inferiority not shown); offload beats recompute (80–230×); adaptive necessity NO-GO (Phase D not entered); recovery INCONCLUSIVE as coded (corrected CONDITIONAL GO); overall NO-GO: close dynamic memory-controller development, move to paper readiness |
| 3i | Replication of P4-D4 / P4-D5 on a full-attention model, Qwen3-VL-8B (D22, D23) | P4-D6 | **Done** 2026-12-25: A1 NO-GO as coded (allocator growth and bound replicate; survival confounded by the stricter Δ5 projection); KV scaling CONDITIONAL GO (C4 reverses: 1.4–2.6 GB live KV); static NO-GO; offload beats recompute on latency, fails on writes (3.7 GB/run); D2R NO-GO (detector never ON); recovery GO; overall INCONCLUSIVE as coded. Dynamic-controller line stays closed |
| 3b | Cross-component resource contention (LLM weights, KV cache, STM, LTM retrieval, embedding model, FAISS) | P4-C2 | After the P4-C review; builds on the P4-A component costs |
| 4 | Tier-based memory management | P4-D | Configuration space below; calibrate before any controller |
| 5 | Cross-layer adaptive controller | P4-E | Not before P4-D calibration; deterministic first |
| 6 | Fault tolerance and recovery | P4-F | Same project as normal resource management; reactive before predictive |
| 7 | Multi-agent and tool integration | P4-G | Future |
| 8 | Reinforcement learning | P4-H | Deferred (§6) |
| 9 | Cross-device generalisation (Mac mini) | last | Deferred |

Normal resource management and recovery stay in one project. The paper scope is decided from the evidence, not in advance.

## 2. P4-A — Resource probing and observability (now)

See `docs/P4A_PROTOCOL.md`. The deliverables:
- a monitoring layer covering system, component and request level, in which every metric is labelled measured, inferred or unavailable;
- workloads W0–W6 on development data;
- monitoring reliability and overhead;
- the P4-A development gate review.

## 3. P4-B — Multi-session cache contention (design only; not executed before the P4-A review)

> **Readiness (2026-12-21):** before a P4-B protocol is written, apply the thermal and time-order controls in `reports/P4A_thermal_soak.md` §6:
> - a duty-cycle-limited schedule;
> - a sentinel probe per block;
> - first-after-idle requests treated separately;
> - time-under-load covariates.
>
> The 16K level stays out (10,000-token cap). The background-memory arm is optional: there was no effect at 2 GiB (`reports/P4A_bgcheck.md`).
>
> **Protocol proposal (2026-12-21):** `docs/P4B_PROTOCOL.md` supersedes the variable list below for execution purposes, pending approval (D6). Shared-prefix length and reactivation-after-idle are not in the proposal; background memory is not crossed in.

**Question:** when do multiple active sessions exceed the effective prompt-cache capacity, and how does that differ from system-wide memory pressure?

### Variables

| Variable | Levels |
|---|---|
| Concurrent active sessions | 1, 2, 4, 8 |
| Context length per session | 2K, 4K, 8K, 16K. 16K needs the 10,000-token dispatch cap revisited in a decision before running; otherwise the levels stop at 8K. |
| Session switching frequency | Every turn, every 4 turns, bursts |
| Shared-prefix length | 0, 25%, 50%, 90% of the session prompt (system and instruction block) |
| Session reuse distance | Requests from other sessions between two turns of one session |
| Background memory | 0 and 2,048 MiB (P3-R safe range), crossed with the above, to separate capacity eviction from pressure |

### Access patterns

- sequential (one session at a time);
- round-robin;
- bursty (runs of turns per session);
- uneven popularity (Zipf over sessions);
- reactivation after an idle period (30 s, 5 min).

### Measures

| Measure | Source | Class |
|---|---|---|
| Cached tokens per request | Server log | measured |
| Expected cached tokens | Frozen P2-G record-level LRU estimator | inferred |
| Cache-hit fraction | cached / prompt tokens | inferred |
| Eviction | Disk store `lifetime_evicted_mib` and record count | measured |
| RAM-side eviction | Shortfall of cached tokens against expected | inferred only |
| Latency | TTFT by `max_tokens = 1` probes where needed; E2E; P95 per session | measured |
| Per-session fairness | Jain index of per-session E2E | inferred |
| Resource use | P4-A sampler | measured |
| Request failures | — | measured |

### Separating capacity eviction from system pressure

| Diagnosis | Evidence |
|---|---|
| **Capacity eviction** | Eviction counters rise and cached tokens fall below the no-eviction expectation, *with* pressure level 1 and no swap growth. |
| **Pressure effect** | Latency or cached tokens change *only* when the background allocation is present, at equal session count and context. |

The crossed design (background 0 vs 2,048 MiB) makes the two separable.

### Pre-registration hooks

Before the P4-B held-out run:
- the capacity point predicted by the P2-G estimator (sessions × context tokens at which eviction starts) is written down;
- the P4-B thresholds are frozen.

Development and held-out session traces use different seeds.

## 4. Tier-based configuration space (preliminary; not validated resource tiers)

| Component | Low | Medium | High |
|---|---|---|---|
| Short-term memory | Last 1 turn, answers truncated | Last 2 turns (P3-K baseline) | Last 4–6 turns |
| Long-term memory | Top-k facts for the query only | Retrieve-every-turn at 25% of 4,096 (baseline) | Larger memory share, plus raw turns |
| Document RAG | 1,024 evidence tokens | 3,072 tokens (75% of 4,096; baseline) | 6,144 tokens |
| Cache-related context policy | Small working set: no stable block | Stable reusable prefix (stable memory block, P3-K B) | Larger reusable working set: stable memory and document blocks |

These are **configuration definitions, not resource tiers.** Before any controller is built, their actual memory, latency and accuracy costs must be calibrated on development data, using P4-A component costs as the starting point.

**Token-budget reduction is not physical memory reclamation.** Lowering a token budget shortens prompts, and so reduces the transient prefill memory and the prompt-cache records; P3-R measured about 112 MB per 1K cold prompt tokens. It does **not** release model weights. P3-R also found that it does not shrink the loaded context's resident memory (32K vs 2K load: same idle footprint). Only unloading or reloading a component reclaims memory, and P4-A measures that cost.

Each tier change will be tagged as either *token-only* or *physical reclamation* when calibrated.

## 5. Future cross-layer controller (not implemented)

**Inputs:**
- query type;
- available system resources and memory pressure (only those signals that P4-A rates usable);
- cache state (P2-G estimator plus runtime cached tokens);
- active session count;
- retrieval requirements;
- recent workload history.

**Objectives:**
- preserve answer accuracy;
- reduce latency;
- limit memory consumption;
- avoid excessive cache eviction;
- reduce failures;
- recover from sudden resource changes.

**Order:**
1. Compare feasible static tier combinations first.
2. Then a deterministic rule controller.
3. Learned policies only later (§6).

Direct control of the KV cache in LM Studio is **not** assumed: there is no API for it. Cache effects are reached only through prompt layout, session scheduling and load parameters.

## 6. Fault tolerance and recovery (future phase P4-F)

**To investigate:**
- sudden memory pressure during inference;
- resource exhaustion; request timeouts;
- model runtime failure; interrupted retrieval;
- safe retries with lower-resource configurations;
- task continuation and state preservation;
- recovery latency.

**Rules:**
- Reactive strategies come before predictive ones.
- No deliberate, uncontrolled system-wide OOM. Pressure stays inside the allocator's safety limits.
- Checkpointing and mid-inference recovery in LM Studio are **not** assumed. Recovery means re-issuing a request (possibly at a lower tier) and restoring the pipeline state the client holds.

## 7. Reinforcement learning (deferred, P4-H)

**Preconditions:**
1. The observational experiments (P4-A to P4-C) are complete.
2. Deterministic baselines exist.

**First test:** whether controller actions have measurable consequences for *future* requests, through cache residency, resource availability and later request cost.
- If decisions are effectively independent across requests, a **contextual bandit** is evaluated before full RL.

**Possible formulation:**

| Element | Content |
|---|---|
| State | Resource usage, cache state, workload history, query features |
| Action | A cross-component tier configuration |
| Reward | Latency, accuracy, resource use, reliability |
| Transition | Changes in cache residency, resource availability and future request cost |

Safety constraints stay **hard constraints** (the guard and allocator limits), not reward penalties alone.

## 8. Experimental integrity (all P4 phases)

- **Data separation:** development data only in exploratory phases. Calibration, development and held-out workloads stay separate.
- **Before held-out runs:** thresholds and decision rules are frozen; nothing is tuned on held-out data.
- **Artifacts:** all earlier artifacts are kept; negative results are recorded.
- **Metrics:** monitoring overhead is measured, and every metric's provenance is stated.
- **Run conditions:** `caffeinate -i -s`; lid open; memory safety guards; power-source changes recorded; LM Studio restored after every run.
- **Git:** local commits only, no push.
