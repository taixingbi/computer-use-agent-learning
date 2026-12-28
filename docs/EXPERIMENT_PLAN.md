# Experiment Plan: adaptive-memory

> **Archived (2026-12-25, D24).** This is the original programme hypothesis: a resource-aware adaptive memory controller. It is kept unchanged as the historical plan. The adaptive-controller line was closed by D21 and D23. Current status: `reports/P4_RESEARCH_CLOSURE.md` (Paper A) and `docs/AGENT_RECOVERY_RESEARCH_PROPOSAL.md` (Paper B, proposal only).

## Hypothesis
A resource-aware external memory controller can improve the trade-off among three quantities without updating LLM weights:
1. long-term memory accuracy,
2. inference latency (TTFT and end-to-end time),
3. context cost (prompt tokens).

The controller decides **what to retrieve, how much context to build, and when to maintain memory**.

## Fixed platform (from P0)
- **Hardware:** MacBook Air with an Apple M5 and 24 GB unified memory. The machine is fanless, so the power source and thermal state are logged with every request.
- **Software:** LM Studio with the MLX engine (mlx-llm 1.16.0) and an OpenAI-compatible API.
- **Primary LLM:** `google/gemma-4-e4b`, MLX, 4-bit affine g64 with 8-bit MLP layers. Loaded at a 32768-token context, parallel=1.
- **Secondary LLM:** `qwen/qwen3-vl-8b`, MLX 4-bit. It is *not co-resident* during measurements, because co-residency triggered memory-pressure WARN (see the P0 report).
- **Embeddings:** `text-embedding-nomic-embed-text-v1.5` (GGUF Q4_K_M, 768-d, 2048-token context), using the `search_query:` and `search_document:` prefixes.
- **Decoding:** temperature 0, top_p 1, seed 1234, and `reasoning_effort="none"`. The model's thinking mode is on by default in LM Studio and must be disabled explicitly.
- **Storage:** SQLite is the source of truth (status, versions, provenance, history). LanceDB indexes active memories only.

## Phases and gates

| Phase | Goal | Exit gate |
|---|---|---|
| **P0** Runtime calibration | Cost model: TTFT, TPOT and E2E as functions of input tokens and prefix reuse; memory-pressure envelope | Exact token control; 20 reps × 6 lengths × 2 prefix conditions without unsafe pressure; report written |
| **P1** Memory infrastructure smoke | Working Mem0-inspired pipeline with ADD/UPDATE/DELETE/NOOP, persistence, deletion semantics | All unit tests pass; 20 synthetic scenarios run end to end; operation, state and answer accuracy reported separately |
| **P2** Memory fidelity, LongMemEval pilot, prefix reuse | See "P2 as executed" below | GO/NO-GO criteria for P3 in the P2 reports and at the end of this document |
| **P3** Contextual-bandit retrieval controller | Learn retrieval arms from context features and a reward with measured cost | Beats the best fixed arm on the accuracy-cost frontier on held-out data, with CIs |
| **P4** Constrained resource-aware controller | Add hard or soft constraints (latency SLO, context budget, pressure state) | Constraint violation rate at or below its target with no significant accuracy loss |
| **P5** Ablation and generalization | Feature ablations, second model (Qwen3-VL-8B), unseen datasets | Effects hold across models and datasets |
| **P6** (optional) RL memory manager | Memory-R1-style outcome reward for the operation policy | Only after the P5 gate; may use LoRA, never full weights |

## P2 as executed (2026-12-16)

The original P2 sketch (LongMemEval + LOCOMO + failure injection) was replaced by the user's **P2 Experimental Plan**, which has three parts plus a deletion audit. LOCOMO and broad failure injection are deferred.

| Part | Design | Status | Report |
|---|---|---|---|
| P2-A memory extraction fidelity | Synthetic dev (8 dialogues) and held-out test (16 dialogues, different phrasing template). Methods M0–M5 (existing / atomic / structured+evidence / +verification / raw RAG / structured + raw fallback). Gold atomic-fact precision and recall; number, date and entity preservation; strict and P1 answer scoring | **Done.** Dev-derived fixes frozen before the single test run | `reports/P2A_memory_fidelity.md` |
| P2-B LongMemEval pilot | 100 questions (all 30 abstention + 70 answerable, stratified, seed 2026); held-out 400 untouched. Reduced haystack (evidence + 2 distractors). No memory / Recent / RAG / Structured / Structured + raw fallback / Oracle / RAG over full S. Deterministic scoring only | **Done.** The local judge is not validated: a human-label template has been written, but no labels yet | `reports/P2B_longmemeval_pilot.md` |
| P2-C prefix reuse | 16K prompts with 0/25/50/75/90/100% token-level shared prefix × 20 reps. Update patterns (append, early/late modification, reorder, interleaved, competing requests). Multi-turn layout policies. TPOT investigation | **Done** (100 W AC). P0 TPOT discrepancy resolved as a streaming artifact | `reports/P2C_prefix_reuse.md` |
| P2-D reader capability | Gemma 4 E4B vs Qwen3-VL-8B on identical oracle evidence (base / encourage / answer turns); extension to RAG and struct + fallback | **Done.** Qwen +0.17 on oracle (p = 0.0005); reader capability is the main limit | `reports/P2D_reader_capability.md` |
| P2-E update integrity | New dev/test datasets; slot integrity, merge-on-update, forget cascade (M2u/M5u) | **Done.** Forget leaks 0 vs 8; QA gains did not transfer to test | `reports/P2E_update_integrity.md` |
| Deletion | LanceDB version-history gap; cascade to retained raw evidence; byte-level audit | **Done.** Permanent deletion is *not* claimed | `reports/P2_deletion_audit.md` |

**P2 gate:** `reports/P2_FINAL_GATE.md`: conditional GO for cache-aware memory organization (fixed baselines first, after P2-F); NO-GO for a learning controller.
**P2-F (MacBook side done; cross-device evaluation DEFERRED, not completed):** `reports/P2F_cross_device.md`. Prefix reuse reproduces P2-C; the runtime keeps 3–4 cached 8K prefixes; the previous-request cost model fails on multi-prefix residency (negative result); prefill slows about 1.3× under sustained load (cause not established). The Mac mini runs move to a later Cross-Device Generalization phase, after the proposed controller is implemented (decision 2026-12-17); they do not block MacBook research.
**P2-G (done):** `reports/P2G_cache_cost_model.md`. Runtime-reported cache hits come from the LM Studio server log. A record-level cache-state estimator reaches 98% exact match on held-out multi-session traces; TTFT MAE falls from 1.69 s to 0.31 s against the original P2-F model. The remaining error is prefill drift on cold, long prompts. Stopped at the P3 experimental gate.

### Rules carried forward
- Tune only on dev or pilot splits. Run held-out splits once, after changes are frozen, and record every change and the evidence that motivated it.
- Strict scoring is primary. The P1 rule is reported alongside it, unchanged.
- Report timing only from within a single run, where conditions are interleaved. Log the adapter wattage and battery state. An 8 W USB adapter cannot sustain GPU load.
- No LLM judge result is reported until it has been validated against independent human labels.

### Next datasets
- A **fresh** synthetic split (new seed, template C) is needed before claims about the P2-A proposed fixes (canonical write only on ADD, departure handling, slot-based answer context).
- LongMemEval: the held-out 400 have no abstention questions. Abstention must be probed separately.

## Candidate contribution: cache-aware memory organization (added 2026-12-16)
Added after P2-C. Design, baselines B0–B4, invariants and metrics are in `docs/P3_CACHE_AWARE_MEMORY.md`. The B0–B4 layouts are implemented as deterministic prompt builders with invariant checks (`policies/cache_layout.py`). The adaptive policy, the harness and all runs wait until P2-D, P2-E and P2-F are complete. No RL.

## P3–P4 controller sketch (for planning only)
- **Context features:**
  - query type and length
  - number of candidates and their similarity-score distribution
  - store size
  - current memory-pressure level, available memory, swap growth
  - power source
  - the predicted TTFT of each arm, from the P0 cost model
- **Arms:**
  - top-k ∈ {0, 2, 4, 8, 16}
  - context budget ∈ {256, 512, 1k, 2k} tokens
  - optional query expansion
  - optional re-retrieval
- **Reward:** answer correctness − λ_lat·E2E − λ_tok·context_tokens. In P4, this becomes a constrained objective: maximize accuracy subject to P[E2E > SLO] ≤ δ and to the pressure state.
- **Learners:** LinUCB or Thompson sampling, with MemCon-style tabular UCB as a baseline. We do not claim to reproduce MemCon.

## Reproducibility rules
- All configs live in `configs/*.yaml`, and dependencies are locked in `requirements.lock`.
- Raw request-level JSONL is kept for every run. CSV summaries and figures are derived by scripts.
- Model artifacts are recorded (file sizes, config and tokenizer SHA-256, quantization) in `results/p0/environment.json`.
- Unsupported metrics are recorded as `unavailable`, never estimated. These are GPU utilization, power, KV-cache bytes, and prefix-cache hits.
- Synthetic data only, until public benchmarks are used. No personal data is used or uploaded.

## Roadmap after P3-A (added 2026-12-17)

**Research direction: Cache- and Resource-Aware Adaptive Memory Management for On-Device Personal LLMs.**

| Phase | Content | Status |
|---|---|---|
| P3-A | Memory ordering vs generator quality and session latency (`docs/P3A_PROTOCOL.md`) | Done: G1 not met (no ordering effect detected), G2 met (−58% session latency in `full`); P3-C justified, P3-B to be narrowed (`reports/P3A_memory_ordering.md`) |
| P3-B | Memory representation selection (structured / raw / hybrid / conditional fallback), full end-to-end cost | After the P3-A gate |
| P3-C | Cache-aware adaptive context selection with fixed resource limits (`docs/P3C_PROTOCOL.md`) | Approved by research decision D1 (`docs/RESEARCH_DECISIONS.md`), not by a passed P3-R gate. Done: NO-GO for the adaptive controller under the frozen gate (C1 accuracy non-inferiority vs `topk` not shown; C2 latency vs `full` 1.20 > 1.10; no gain over `stable`); calibration carried forward (`reports/P3C_adaptive_context_selection.md`) |
| P3-R | **Dynamic memory pressure as a first-class controller input** (below) | Done: G-R1 not met (no reliable OS metric), G-R2 met (prompt length is the memory lever; loaded context sets disk cache capacity only), G-R3 not met (no latency/residency effect up to 2 GiB competing load), G-R4 met (chron/rel 0.41–0.43 under all workloads). Outcome not covered by the frozen rules; recommendation: NO-GO for live resource input, GO for cache-aware controller with static resource guards (`reports/P3R_dynamic_resource_pressure.md`) |
| P3-L | Dynamic memory lifecycle: versioning, validity intervals, deletion vs history, logical vs physical invalidation, retention vs retrieval (`docs/P3L_PROTOCOL.md`) | Decision D2. P3-L1 infrastructure and dev smoke done (`reports/P3L1_lifecycle_infrastructure.md`). P3-L2/L3 dev done (`reports/P3L2_L3_lifecycle_development.md`): `append` is 0.65× `rebuild` with current facts intact; retention does not pay with fact items; the hash deletion filter is bypassed by paraphrase. Dev round 2 done (`reports/P3L_dev2_extensions.md`): a canonical + provenance deletion cascade is free of false deletions but paraphrase leakage remains (0.27 even with LLM verification; 0 only with oracle entity links); a deterministic temporal resolver lifts temporal accuracy 0.36 → 0.97; with episode-sized items retrieval reaches parity with `stable` while adaptive retention is still 1.3–1.6× slower. Dev round 2 accepted at review. Final held-out preparation done:
- scorer fixes with unit tests: question-derived mentions, prompt leakage vs disclosure, per-operation deletion metrics, ambiguous temporal questions;
- held-out synthetic pools with disjoint values and new phrasings;
- 85 unused LongMemEval questions allocated (27 knowledge-update, 58 temporal-reasoning);
- pipeline checks on dev data only.

Protocol, code and dataset manifests are frozen with hashes (`datasets/p3l/MANIFEST.json`). Held-out run once on 2026-12-19 (`reports/P3L_heldout.md`):
- **G-L1 deletion: NO-GO.** `sem_llm` leaves alias references; `prov` is precise but incomplete.
- **G-L2: GO for `append`** (0.43× reconstruction TTFT). It costs historical accuracy and shows higher deleted-probe disclosure.
- **G-L5 temporal resolver: GO** (+0.26 over `meta`).
- **LongMemEval checks** pass but are uninformative: 51 of 85 questions had no extracted lineage.
- **Retention:** `retrieve` is not a viable alternative under the frozen rule.

Stopped at the P3-L held-out gate for review. |
| P3-K | Local knowledge store (local RAG) with four distinct layers (LTM, knowledge store, working context, KV cache); `docs/P3K_ARCHITECTURE.md`, `docs/P3K_PROTOCOL.md` | Decision D3 closed P3-L. K1/K2 implemented and dev-smoked (`reports/P3K1_K2_local_knowledge_development.md`):
- local FAISS-flat document store (LanceDB evaluated: about 9x slower search and about 3x footprint at 10K) with JSONL chunks and a JSON manifest;
- TXT/Markdown/PDF ingestion with incremental sync, duplicate detection, updates with embedding reuse, removal and citations;
- 0 stale or removed hits;
- dense R@5 0.96 at 1K synthetic chunks; query embedding (10-19 ms) dominates retrieval latency.

K3–K6 development done (2026-12-20): `reports/P3K3_retrieval_development.md`, `reports/P3K4_K5_memory_document_integration.md`, `reports/P3K6_document_lifecycle.md`.
- K3 (SciFact train as dev): dense selected, nDCG@10 0.718 vs lexical 0.662; hybrid +0.003, inside the 0.02 margin; P95 26 ms.
- K4: memory-conditioned document query (`expand3`) +0.58 on combined questions; the plain-query baseline fails (0.06). The similarity gate is borderline (−0.019, CI to −0.050) and is not the default.
- K5: 4096 > 2048 everywhere. Stable-memory policies give +0.15–0.42 cached fraction and 0.60–0.92× TTFT, but lose history at small memory budgets. Document-block reuse ≈ dynamic. Recommended: `retrieve`/4096/25-75.
- K6: integrity gate passes on both backends (40 crash states, 2 × 200 stress events). A FAISS two-file crash defect was found and fixed. Stale answers re-entered via conversation history, and STM scrub removed them.

Development approved at review (2026-12-20). Added before the freeze, on dev data only:
- conversation-history invalidation (citation + unsupported-content dependencies; ordinary removal vs explicit forget);
- seeded LTM ids;
- the normalised scorer as primary.

Protocol and held-out design frozen (`docs/P3K_PROTOCOL.md` §8, `datasets/p3k/heldout_design.json`, `datasets/p3k/MANIFEST.json`). Held-out: SciFact test (300 queries), 16 users (seeds 8600–8615), frozen lifecycle scenarios; each experiment once (`reports/P3K_heldout.md`).

**Held-out result (2026-12-20): P3-K NO-GO under the frozen rule** (H1 and I1 failed; H2, E2, G and I3 passed).
- H1: dense − lexical +0.033 nDCG@10 [−0.004, +0.070]; not confirmed. E1 failed: a hybrid gain of up to +0.037 cannot be excluded.
- H2: the memory-augmented document query gives +52 pp on combined questions (0.22 → 0.74). E2: P95 27 ms at 10K chunks.
- B (stable memory block): TTFT 0.62× but −4.9 pp [−7.8, −2.1], so N1 failed. Routing gate −4.4 pp, so N2 failed. Reassignment: no change.
- K6: integrity gate passed on both backends. History invalidation: 0 stale answers, 0 kept carrying entries, 0 changed citations, false invalidation 0.014. I1 failed as frozen: 12 prompts matched because short removed-doc numbers collided with memory date stamps (post-hoc diagnosis; the gate is not reclassified).
- Follow-ups need a new pre-registered evaluation on fresh data (larger retrieval test; fixed ground-truth matcher). |
| P3-D | Deterministic heuristic controller; four variants (below) | Resource-aware and joint variants deferred by D1; see the execution order in `docs/RESEARCH_DECISIONS.md` |
| P3-E | Memory integrity constraints: forgetting, stale facts, prefix invalidation on update or delete | With P3-D |
| P3-F | End-to-end evaluation, paired, with dialogue- and trace-level clustering | Last |
| Cross-device | Mac mini generalization, after the controller exists | Deferred |

**Research directions after P3-K** (approved 2026-12-20, inspired by Dr. Ding's systems research). They are kept within one overall project; the paper scope is decided from the experimental evidence. Not started; nothing below runs during the P3-K held-out evaluation.

| Direction | Scope | Notes |
|---|---|---|
| A. Resource probing | Reliable runtime signals for unified-memory pressure and resource availability | Revisit the negative P3-R results with realistic integrated workloads (LTM + documents + generation) |
| B. Contention-aware resource management | Competition among LLM weights, KV cache, short-term working context, LTM retrieval, the embedding model and the FAISS index | Measure the cost and benefit of releasing, unloading, reducing or reconstructing each component; P3-K footprints (e.g. about 3 KB per chunk, +113 MB at 10K chunks) are the starting point |
| C. Tier-based cross-layer controller | Low / Medium / High configurations for LTM, STM, document retrieval and KV-cache-related context policies | Compare meaningful feasible combinations before any dynamic controller. Select by query requirements, measured resources, cache reuse, quality and latency. Do not assume direct KV-cache allocation or eviction control in LM Studio |
| D. Memory-pressure fault tolerance and recovery | Sudden resource changes during execution: safe degradation, resource release, request-failure detection, checkpoint-based recovery where supported, lower-tier retries, task continuation | Measure recovery latency and completed-task success rate. Compare reactive strategies first; add predictive management only after reliable signals and measurable benefits exist |

Order and deferrals:
- After P3-K: A → B → C → D, with normal resource management and failure recovery in the same project.
- Future roadmap: multi-session contention, single-agent integration, multi-agent orchestration and tool integration.
- Cross-device evaluation on the Mac mini remains last.
- No RL.

**P4: cross-layer resource-aware memory management** (decision D4, 2026-12-21; `docs/P4_ROADMAP.md`). This supersedes the A–D table above, which maps onto P4-A, P4-C, P4-D/E and P4-F. P3-K is closed NO-GO, and its baseline is carried forward as the engineering default.

| Phase | Scope | Status |
|---|---|---|
| P4-A | Resource probing and observability: system, component and request level; W0–W6 dev workloads; monitoring reliability and overhead (`docs/P4A_PROTOCOL.md`) | Dev run done 2026-12-21 (`reports/P4A_resource_observability.md`). Monitoring costs 0.18% of the machine and has no detectable latency effect. P2-G cache estimator exact on 492/492. Footprints and GPU allocation usable; available memory, pressure and thermal state not usable as control inputs. W5/W6 slowdown confounded with run order and display sleep. Follow-up interleaved 0 vs 2 GiB check (2026-12-21, `reports/P4A_bgcheck.md`): no background-memory effect (0.997 [0.982, 1.011]); prefill slowed about 40% over 30 minutes of sustained load. Thermal soak (`reports/P4A_thermal_soak.md`): pre-registered drift and first-of-block decisions are inconclusive, and the cooling effects are absent at 5%. Post hoc, there was one +10–17% episode under near-continuous load, reversed by a 60 s gap; thermal throttling is not confirmed. P4-B readiness controls are proposed (D5). **Stopped for review.** |
| P4-B | Multi-session cache contention: 1–8 sessions, 2K–16K contexts, access patterns, background 0 vs 2 GiB | Protocol **proposed** 2026-12-21 (`docs/P4B_PROTOCOL.md`, `docs/P4B_MEASUREMENT_PLAN.md`, `reports/P4B_design_review.md`, decision D6). Primary set: 21 cells, 3 sessions of ≤ 45 min. Conditionally approved (Amendments 1–2; D7, D8): smoke gates all PASS on re-run. Sentinel on/off dev check (D9, `reports/P4B_sentinel_dev.md`): **material** (4K×8 changes class through restore latency, not residency), so the primary run has **not been started**. The sentinel is to be redesigned after review. End-of-block sentinel (Amendment 3, D10): counterbalanced check **not material** (`reports/P4B_sentinel_cb.md`). Estimator diagnostic: 4K agreement 0.40 from the fitted budget (`reports/P4B_estimator_diagnostic.md`). Primary run **done** 2026-12-21 (`reports/P4B_primary.md`, D11): G1 and G2 PASS, H2 FAIL (4K 0.80), H1 not supported (12/18). The only cliff is 8K×8 RR (R = 0, T = 13.3). Validation P4-B-V 2026-12-22 (`docs/P4BV_PROTOCOL.md`, D12; `reports/P4BV_capacity_validation.md`, `reports/P4BV_latency_drift.md`): capacity model B (1,792 MiB) validated and better than A on fresh data (1.000 vs 0.872); cliff reproduced; residency not a reliable cell-level signal by the pre-registered rule (ZIPF sequence-dependent); drift controlled, and the P4-B session-3 slowdown was not reproduced. **Stopped for review.** |
| P4-C | **Reassigned 2026-12-22 (D13):** contention-aware scheduling and KV-offloading feasibility (`docs/P4C_PROTOCOL.md`) | **Done** 2026-12-22. Scheduling: CONDITIONAL GO (H1 PASS, HC8C P95 0.567 [0.443, 0.665]; F1, F2 and E pass, estimator 864/864; NR FAIL, LC4 1.32), `reports/P4C_scheduling_results.md`. Offloading: built into the runtime (SSD-backed safetensors KV store, no control API); PoC restore 32–41 ms, bit-identical, `reports/P4C_offloading_capability_audit.md`, `reports/P4C_offloading_feasibility.md`. Tiering design: `docs/DEVICE_ADAPTIVE_KV_TIERING.md`. **Stopped for review.** |
| P4-C1 | Contention-gated scheduling, contention prediction, resource profiler, KV-offloading cost validation (`docs/P4C1_PROTOCOL.md`; D14) | **Done** 2026-12-23. See `reports/P4C1_*.md`. **Stopped for review.** |
| P4-C1-V | History-based contention prediction, HG vs CG vs CA vs FIFO on 11 new traces, lean profiler, llama.cpp slot API audit (`docs/P4C1V_PROTOCOL.md`; D15) | **Done** 2026-12-23. See `reports/P4C1V_*.md`. **Stopped for review.** |
| P4-D0 | Revisit prediction on public Mooncake traces; MLX KEEP/OFFLOAD/RESTORE/EVICT/RECOMPUTE harness; 5-policy controller ablation; failure scenarios (`docs/P4D0_PROTOCOL.md`; D16) | **Done** 2026-12-23. See `reports/P4D0_*.md`. **Stopped for review.** |
| P4-D1 | Resource-aware KV controller: decision-value prediction (simulation), incremental MLX KV persistence, real OS-signal budget with a bounded co-tenant, 6-policy measured ablation (`docs/P4D1_PROTOCOL.md`; D17) | **Done** 2026-12-23. See `reports/P4D1_*.md`. **Stopped for review.** |
| P4-D2 | Robust reactive memory control: 5 pressure detectors on real OS traces, real co-tenants (memory up to 3 GiB, CPU), 4-policy wall-clock controller evaluation, recovery fault injection (`docs/P4D2_PROTOCOL.md`; D18) | **Done** 2026-12-24. See `reports/P4D2_*.md`. **Stopped for review.** |
| P4-D3 | MLX allocator-cache reclamation: allocator audit and characterisation, 5 clearing policies (none, periodic, pressure-triggered, headroom-aware, static cache limit) under real co-tenants (`docs/P4D3_PROTOCOL.md`; D19) | **Done** 2026-12-24. See `reports/P4D3_*.md`. **Stopped for review.** |
| P4-D4 | Bounded MLX allocator cache: API audit, fixed-limit characterisation (default, 256 MiB–2 GiB, 0), survival under real co-tenants, correctness, matched primary evaluation on fresh seeds (`docs/P4D4_PROTOCOL.md`; D20) | **Done** 2026-12-24. See `reports/P4D4_*.md`. **Stopped for review.** |
| P4-D5 | Active memory and KV-cache scaling under the bounded allocator: KV and active-memory scaling (sessions, context, turns, branches, batched concurrency, restore vs recompute), static KV policies (UNB, CAP6, LRU512, OFF512) on agent workloads under real co-tenants, adaptive-necessity rule, fault injection, robustness variants (`docs/P4D5_PROTOCOL.md`; D21) | **Done** 2026-12-24. See `reports/P4D5_*.md`. Dynamic memory-controller line **closed**; next: paper-readiness assessment. |
| P4-C2 | Cross-component contention (weights, KV, STM, LTM, embedder, FAISS); formerly P4-C | After review |
| P4-D | Tier-based configurations: calibrate Low/Medium/High costs; token-only vs physical reclamation | After P4-C |
| P4-E | Cross-layer controller: static tiers, then deterministic rules | After P4-D |
| P4-F | Fault tolerance and recovery: reactive first | Same project; later |
| P4-G | Multi-agent and tool integration | Future |
| P4-H | RL: contextual bandit first, if decisions are independent across requests | Deferred |
| Cross-device | Mac mini | Last |

**P3-R: resource-aware experiments.** Nothing from this section is run during the frozen P3-A evaluation.

Planned measurements:
1. Real-time unified-memory pressure (`memory_pressure` level, available memory), swap use, compressed memory and LM Studio RSS, sampled at the existing monitor rate.
2. Controlled competing applications that allocate and release memory, stepped and stopped by the harness at levels that do not exhaust memory. Existing guards stay active: abort at pressure level > 2, on WARN for more than 30 s, when available memory falls below 10%, or when swap grows by more than 2 GB.
3. Cache residency (server-log cached tokens) under changing memory conditions: does the engine's disk cache or budget behave differently?
4. **Verify, rather than assume, that shorter contexts lower runtime memory use and pressure.** Measure peak RSS, wired and compressed memory, and pressure level against prompt length and KV size. The MLX engine may preallocate or keep caches, so the relationship may be weak.
5. Adaptive context budgets: structured vs raw vs hybrid memory chosen under a memory budget; trade-offs among quality, latency and resource safety.

**Controller variants to compare (P3-D, deterministic heuristics; no RL):**

| Variant | Inputs |
|---|---|
| Static Memory Controller | Fixed representation, ordering and budget |
| Cache-Aware Controller | Adds the P2-G cache-state estimate and cost model |
| Resource-Aware Controller | Adds observed memory pressure, availability and swap; adjusts the context budget |
| Joint Cache- and Resource-Aware Controller | Both |

Power source is an experimental covariate from P3-A on: AC and battery runs are logged per request and never pooled silently.
