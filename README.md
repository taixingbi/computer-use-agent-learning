# computer-use-agent-learning

A reproducible research platform, originally built for **resource-aware adaptive memory management** in on-device personal LLMs. It targets an Apple M5 with 24 GB of memory, running models through LM Studio. The adaptive-controller hypothesis was tested and closed (D21, D23). The repository now supports two separate papers:

| Paper | Topic | State |
|---|---|---|
| **A** | *Cache- and Resource-Aware Memory Management for On-Device Personal LLMs*: an empirical systems study (P4-B → P4-D6) | Research closed (D24); draft v0.3 (`paper/paper_a_v03.md`) **ARCHIVED / NOT SUBMITTED** (D32) |
| **B** | *Resource-Aware Recovery for On-Device LLM Agents* (Memory Recovery) | **ARCHIVED — CHARACTERIZATION COMPLETE — NOT SUBMITTED (D37).** The pre-registered R2 controller-development gate was not met: the kill criterion fired and the RQ2 entry rule failed. R3 then found no new memory-dependent failure mode. Final technical report: `reports/PAPER_B_FINAL_TECHNICAL_REPORT.md`. History: closed (D28). R1 validated (D26); R2 run (D27): the kill criterion fired, RQ2 was not entered, and R3/R4 are NO-GO. It is a characterisation result: `reports/MEMORY_RECOVERY_FINAL_CLOSURE.md`, `reports/MEMORY_RECOVERY_CLAIM_MATRIX.md`. **Calibration phases (2026-12-26):** PB-C1 real memory pressure calibration (D33): safe and 1:1 displacement, but not holdable with Qwen serving and no OS-level pressure, so NO-GO (`reports/PAPER_B_REAL_MEMORY_PRESSURE_CALIBRATION.md`). PB-C2 adaptive stabilization (D34): the series stopped in its first trial (watchdog false-positive kill, then thermal level 2), so NO-GO (`reports/PAPER_B_C2_PRESSURE_STABILIZATION_RESULTS.md`). PB-C2b with a 12 s request interval (D35): safe and thermally viable; feedback held the cycle low in band 84–92% of the window, against a 90% gate, and a fixed allocation did as well (49–100%), so NO-GO (`reports/PAPER_B_C2B_RESULTS.md`). **R3 event-triggered recovery under constrained memory (D36):** B5 vs B6 with measured headroom held at about 6.25 GiB at the recovery boundary: 72/72 recovered, 0 duplicates, 0 safety stops, allocator rises and ranking unchanged, so **CHARACTERIZATION COMPLETE**; recommendation: close Paper B (`reports/PAPER_B_R3_EVENT_TRIGGERED_RECOVERY_RESULTS.md`). |

Archive summaries (executive summary, claims, contributions, readiness, reproducibility): `reports/PAPER_A_RESEARCH_SUMMARY.md` and `reports/PAPER_B_RESEARCH_SUMMARY.md`. Neither paper has been submitted.

**New, separate track (D28):** *Stateful LLM Agent Recovery Under Model and Service Failures*, in `research/llm-failure-recovery/`. It is not Paper B and shares no claims or experiments with it. R0 is done: architecture, failure taxonomy F1–F10, literature review and novelty assessment, and CPU-only infrastructure `lfr/` with 46 tests. R1 tier M (mock, CPU-only) ran on 2026-12-25 (D29, `research/llm-failure-recovery/R1_TIERM_RESULTS.md`): existing mechanisms handled every one-shot model-request fault class, and no residual was found in the primary block. A limited tier-L real-model validation (local Qwen3-VL-8B, 456 episodes, 2026-12-26; D30, `research/llm-failure-recovery/R1L_RESULTS.md`) reproduced the mock outcomes in 312/312 matched episodes, found no tool-decision divergence after recovery or fallback, and could not test provider-executed tools (Q2). NO-GO: the track closes as a characterisation result (**NO-GO / Characterisation Complete**, `research/llm-failure-recovery/LFR_CLOSURE.md`).

**New, separate track (2026-12-27):** *LLM agent security: persistent memory poisoning and selective recovery*, in `research/agent-security/`. Phase 0 covered a literature audit, a threat model, a frozen protocol, the `asec/` harness and a 12-scenario dev pilot on local Qwen. **NO-GO**: the method is already published, and overwrite loss is solved by standard versioning (`research/agent-security/reports/SECURITY_PHASE0_FEASIBILITY.md`). Phase 1 (trust-aware memory write verification, CPU-only) is also **NO-GO** for a new algorithm. Source-based write authorization already blocks 24/24 attacks without losing any trusted write, and the equivalent policies are published (`research/agent-security/reports/PHASE1_TRUST_MEMORY_FEASIBILITY.md`). Phase 2 (tool-mediated injection propagation, CPU-only replay of published AgentDojo traces) is **NO-GO**. Propagation is established, and published IFC and plan defenses already reach near-zero ASR. The remaining utility trade-off on data-dependent tasks is already an active topic (`research/agent-security/reports/PHASE2_TOOL_SECURITY_FEASIBILITY.md`). Phase 3 (research-gap discovery across evaluation, adaptive attacks and semantic tool-result integrity, CPU-only) is **NO-GO**. Each candidate is already published, has no room on public benchmarks, or, for value integrity of authorized data-dependent actions, was just established as a gap by others and may yield to a simple baseline (`research/agent-security/reports/PHASE3_RESEARCH_GAP_FEASIBILITY.md`). **The Agent Security exploration is now ARCHIVED / NO-GO** (S10, `research/agent-security/reports/SECURITY_RESEARCH_CLOSURE.md`). Future work needs a separately approved proposal.

**New, separate track (2026-12-29):** *Multi-agent failure detection, diagnosis and recovery*, in `research/multi-agent-recovery/`. **NO-GO** for dependency-aware selective recovery (D38): checking each step at once and retrying with feedback repaired as many natural failures (13/31) for fewer tokens, and the method is already published. Report: `research/multi-agent-recovery/docs/REPORT.md`. A follow-up on cross-agent verification is also **NO-GO** (D39): showing a verifier the other agents' work helped one of two models and missed the preset threshold. Report: `research/multi-agent-recovery/docs/REPORT_VERIFICATION.md`. **This track is ARCHIVED** (D40).

**New, separate track (2026-12-29):** *Single-agent computer use: failure analysis and post-training opportunities*, in `research/computer-use-agent-learning/`. **NO-GO** for post-training now (D41): two local models fail simulated multi-application tasks for different reasons, so no shared trainable gap was established. Several planned runs did not finish. Report: `research/computer-use-agent-learning/docs/REPORT.md`. Follow-up on decisions with complete information: also **NO-GO** (D42), because the weakness is severe in one model and not shared. Report: `research/computer-use-agent-learning/docs/DECISION_REPORT.md`. The official **MyPCBench** virtual machine and tasks now run on this Mac without KVM: **CONDITIONAL GO** for a small official evaluation (D43). Report: `research/computer-use-agent-learning/docs/OFFICIAL_MYPCBENCH.md`. First seven official tasks with a local model: none completed; the model often announces a scroll or drag that it never sends. **CONDITIONAL GO** for one test of action feedback, no training (D44). Not official scores. Report: `reports/D44_official_baseline.md`. That test is done and **NO-GO** (D45): told that its scroll was not carried out, the model never sent one next (0 of 25). Report: `reports/D45_action_feedback.md`. Changing the format rule in the prompt does not help either (D46, **NO-GO**, 0 scrolls in 30 replayed replies), and the parser is not the cause. Report: `reports/D46_action_format_diagnostic.md`. With correct scroll calls in its history the model does send them (D47: 9 of 10 states against 0 of 10), so it needs an example, not an instruction. Report: `reports/D47_corrected_history.md`. An example in the prompt helps at the first scroll of a run (5 of 6) but not after failed ones (0 of 7), and it can turn the direction around (D48, **INCONCLUSIVE**). Report: `reports/D48_prompt_example.md`. Wrong calls in the history also keep missing arguments going in Qwen3-VL-8B (D49, **SUPPORTED**); leaving failed steps out plus an example was a **FIX CANDIDATE** but missed its entry test in new states (9 of 17). Reports: `reports/D49_history_and_errors.md`, `reports/D49_ADDENDUM_regression_check.md`. In four whole tasks the example alone ends the unsent actions (25 to 0) and solves none (D50, **ENGINEERING FIX ONLY**). Validation of the local judge against people is **PENDING** (D51). Summary: `reports/D48_D51_SUMMARY.md`. With up to 100 steps instead of 25 the model still completes none of three tasks and ends each with an unjustified success report (D52, **MIXED**). Report: `reports/D52_long_horizon_capability.md`.

The P2–P3 memory-layer work is kept as background; as a separate paper it is NO-GO for now (D22).

Status: P0–P3, P4-A through P4-C, P4-C1, P4-C1-V and P4-D0 through P4-D6 are complete; see `reports/` and `docs/RESEARCH_DECISIONS.md` (latest: D52). The dynamic memory-controller line is closed (D21, confirmed on a second model by D23). Paper A (empirical systems study, P4-B → P4-D6) closure: `reports/P4_RESEARCH_CLOSURE.md`, `reports/P4_CLAIM_EVIDENCE_MATRIX.md`, `reports/P4_PAPER_READINESS.md`. Paper B (resource-aware recovery for on-device LLM agents): R1 validated, R2 complete (kill criterion fired: characterisation result), closed by D28: `reports/R1_validation.md`, `reports/R2_results.md`, `reports/MEMORY_RECOVERY_FINAL_CLOSURE.md`. After calibration phases PB-C1/C2/C2b (D33–D35) and R3 (D36), Paper B is **ARCHIVED — CHARACTERIZATION COMPLETE — NOT SUBMITTED** (D37): `reports/PAPER_B_FINAL_TECHNICAL_REPORT.md`.
- **P4-B-V:** validated capacity model B, 1,792 MiB (643/643 revisits).
- **P4-C** (`docs/P4C_PROTOCOL.md`):
  - cache-aware scheduling is a CONDITIONAL GO: high-contention P95 arrival-to-first-token 0.57× FIFO, but a regression at low contention;
  - LM Studio's MLX engine already offloads serialized KV to an SSD-backed store; an isolated proof of concept measured a 30–40 ms restore against seconds of recompute;
  - the future device-adaptive tiering design is in `docs/DEVICE_ADAPTIVE_KV_TIERING.md` (not implemented).
- **P4-C1** (`docs/P4C1_PROTOCOL.md`):
  - contention-gated cache-aware scheduling is a GO: high-contention P95 0.64× FIFO, with no low-contention regression (1.00×);
  - the contention predictor is a CONDITIONAL GO: precision 1.00, recall 0.57;
  - the resource profiler and the SSD offloading-cost validation are in `reports/P4C1_*.md`.
- **P4-C1-V** (`docs/P4C1V_PROTOCOL.md`):
  - the history-based contention predictor (HL256) is a GO for detecting present contention (holdout precision 1.00, recall 1.00); it does not forecast future arrivals;
  - gated scheduling is a NO-GO on its frozen pooled-P95 gate (0.925× FIFO on 5 new HS traces), although every HS trace improved (geometric mean 0.74×) and low contention stayed at 1.00×;
  - a lean profiler costs 0.30% of a core; the bundled llama.cpp server's slot API saves, restores and erases KV state correctly (`reports/P4C1V_*.md`).

- **P4-D0** (`docs/P4D0_PROTOCOL.md`):
  - revisit prediction on public Mooncake traces is a GO, but modest: 60 s PR-AUC 0.142 vs 0.106 for the best baseline;
  - an MLX harness performs KEEP / OFFLOAD / RESTORE / EVICT / RECOMPUTE with bit-identical restores and OS-visible release (GO);
  - in the controller ablation, reactive offloading and verified recovery help, while prediction is inert at the frozen cost weight (CONDITIONAL GO) (`reports/P4D0_*.md`).

- **P4-D1** (`docs/P4D1_PROTOCOL.md`):
  - cost-aware revisit prediction gives no controller-level benefit over reactive-only or recency (NO-GO);
  - incremental KV persistence for sliding-window (rotating) MLX caches is bit-exact and writes 6.4 MB per turn against 46–96 MB, but saves only 15% in the controller trace (CONDITIONAL GO);
  - a real OS-signal budget reacts to a 2 GB co-tenant within about 1.5 s but is not specific under background drift or inference (NO-GO);
  - verified recovery gives 0 wrong outputs against 10–12 for unverified policies (`reports/P4D1_*.md`).

- **P4-D2** (`docs/P4D2_PROTOCOL.md`):
  - a sustained, median-filtered external-rise detector with hysteresis tells real co-tenant memory pressure from MLX inference noise. On holdout it made 0 false triggers against 139 for the P4-D1 rule, and detected 18 / 18 events within about 2 s (detection GO);
  - the reactive controller built on it makes 0 false sheds. But it is no faster than P4-D1 and slower than a fixed budget, because on this machine the 360 MB KV budget is a small lever and the MLX allocator cache is the real memory risk (reaction NO-GO);
  - verified recovery: 35 / 35 fault cases and 954 / 954 controller restores were correct. Recovery is NO-GO only by the frozen E5 code, which counts LRU's unserved requests;
  - overall NO-GO (`reports/P4D2_*.md`).

- **P4-D3** (`docs/P4D3_PROTOCOL.md`):
  - MLX's default allocator keeps freed buffers in a pool and adds about 650 MB per prefill of a new size. Unguarded, it held 6.7–10.7 GB of unused memory, and the OS does not reclaim it (allocator characterisation CONDITIONAL GO);
  - clearing on P4-D2's external-pressure detector never fires on this self-inflicted growth. Reactive clearing (headroom-aware or periodic) still breached the 4 GiB headroom guard under 2–3 GiB co-tenants (pressure-triggered clearing NO-GO);
  - clearing itself is cheap and safe: 4–15 ms per GB, no latency or throughput cost, 0 token mismatches;
  - exploratory: a static `mx.set_cache_limit(1 GiB)` served every request with no trips;
  - overall NO-GO (`reports/P4D3_*.md`).

- **P4-D4** (`docs/P4D4_PROTOCOL.md`):
  - `mx.set_cache_limit(L)` bounds only MLX's pool of freed buffers: the cache stays at L plus at most one buffer until the next allocation; active memory is unaffected (enforcement GO);
  - on the P4-D3 workload the default allocator breached the 4 GiB headroom guard in 4 / 4 runs within 34 s, with no co-tenant. Limits ≤ 1 GiB had 0 / 12 trips under the same real co-tenants; 2 GiB tripped 3 / 4 (stability GO);
  - no measurable latency or throughput cost on matched requests; no change to any token, KV state, restore or weight (latency GO, correctness GO);
  - recommended: `mx.set_cache_limit(512 MiB)` before model load; overall GO (`reports/P4D4_*.md`).

- **P4-D5** (`docs/P4D5_PROTOCOL.md`):
  - with the 512 MiB cache limit, live KV is 20 MiB + 16 KiB per token per state; it stayed ≤ 0.99 GB at every headroom minimum, and guard trips were driven by co-tenants and prefill transients (KV scaling NO-GO);
  - a 512 MiB live-KV budget with verified SSD offload (OFF512) was the only policy safe in 3 / 3 agent-workload seeds (static management CONDITIONAL GO); restore beats recompute 80–230×, and recompute-based eviction lowers headroom;
  - Phase D (adaptive control) not entered by the frozen rule: adaptive necessity NO-GO; overall NO-GO, so the dynamic memory-controller line is closed (`reports/P4D5_*.md`).

- **P4-D6** (`docs/P4D6_PROTOCOL.md`), replication on Qwen3-VL-8B (full attention, 144 KiB/token of KV):
  - the default allocator cache again grew to 3.0–3.6 GB with no co-tenant, and the 512 MiB limit bounded it. Survival under co-tenants was not testable under the stricter pre-registered request projection (A1 NO-GO as coded);
  - live KV is material (1.4–2.6 GB; KV scaling CONDITIONAL GO): claim C4 reverses on this model, and no static policy survived the co-tenant blocks (static NO-GO);
  - the reactive D2R controller never detected pressure before KV growth stopped it (adaptive NO-GO); verified recovery GO (18/18 faults, 0 silent wrong); 52 GB of SSD writes (`reports/P4D6_*.md`).

## Layout
```
configs/            runtime.yaml (P0), memory.yaml (P1)
src/adaptive_memory/
  llm/client.py     OpenAI-compatible LM Studio client: discovery, chat, streaming timing (TTFT/TPOT/E2E), embeddings
  runtime/          monitor.py (macOS pressure/swap/CPU/RSS + safety guard), prompts.py (token-exact prompts),
                    artifacts.py (model artifact / quantization / runtime record)
  memory/           schemas.py (JSON schema + Pydantic), store.py (SQLite), vector.py (LanceDB),
                    embedder.py (Nomic + test embedder), llm_ops.py (structured calls, retry, fallback),
                    pipeline.py (extract -> retrieve -> decide -> apply -> context/answer)
scripts/            p0_runtime.py {verify,smoke,full}, p0_analyze.py, p1_smoke.py
tests/unit/         deterministic tests (mock LLM, hash embedder)
tests/integration/  scenarios.json: 20 synthetic scenarios
experiments/p4*/   P4 runners and analyses (p4c: design.py policies/traces, run.py queue runner, analyze.py gates, offload_poc.py)
results/p0, results/p1   raw JSONL, CSV summaries, figures (later phases: results/p2*-p4c)
reports/            P0_runtime_calibration.md, P1_memory_smoke.md
docs/               RELATED_WORK.md, EXPERIMENT_PLAN.md
experiments/r1, r2/ Paper B harness (frozen; hashes pinned in results/r1/frozen.json, results/r2/prerun_hashes.json)
experiments/r3/      Paper B R3 event-triggered recovery (barrier agent wrapper, orchestrator, analysis; results/r3/frozen.json)
research/llm-failure-recovery/   new separate track: design docs, literature, R1 protocol draft, lfr/ CPU-only harness
research/agent-security/         separate track: memory-poisoning audit, threat model, protocol, asec/ harness, Phase 0 report (NO-GO)
research/multi-agent-recovery/   separate track: multi-agent failure recovery (mafr/) and cross-agent verification (cav/), both NO-GO; results in results/mafr, results/cav
research/computer-use-agent-learning/   active track: single-agent failure analysis (cual/); results in results/cual
computer-use/                    separate component: local stdio Computer-Use MCP server (isolated Chrome), agent loop, own venv/tests (see computer-use/README.md)
```

## Reproduce
```bash
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/pip install -r requirements.lock && .venv/bin/pip install -e . --no-deps
.venv/bin/python -m pytest -q                                   # unit tests (no LM Studio needed)
.venv/bin/python -m pytest -q tests/unit/test_lfr_*.py           # LFR track harness only (CPU-only, loopback, about 8 s)

# LM Studio: load the primary model with enough context for the 16k sweep
~/.lmstudio/bin/lms load google/gemma-4-e4b -c 32768 --parallel 1 -y
.venv/bin/python scripts/p0_runtime.py verify
.venv/bin/python scripts/p0_runtime.py smoke
.venv/bin/python scripts/p0_runtime.py full      # about 45-60 min; aborts automatically on unsafe memory pressure
.venv/bin/python scripts/p0_analyze.py full
.venv/bin/python scripts/p1_smoke.py             # 20 synthetic scenarios, local models only

# P4-C. The chain script loads Gemma 32K parallel 1 + Nomic and restores qwen 8K parallel 4 afterwards; sessions are 45 min or less.
.venv/bin/python -m pytest -q tests/unit/test_p4c.py
experiments/p4c/run_chain.sh smoke smoke && .venv/bin/python experiments/p4c/analyze.py smoke
experiments/p4c/run_all.sh                       # 4 evaluation sessions, then the frozen primary analysis
# offloading PoC: unload every LM Studio model first; runs on the installed engine's own Python (read-only)
~/.lmstudio/extensions/backends/vendor/_amphibian/app-mlx-generate-mac26-arm64@45/bin/python experiments/p4c/offload_poc.py results/p4c/offload/poc.json

# P4-C1 (same chain conventions; 5 evaluation sessions of 45 min or less)
.venv/bin/python -m pytest -q tests/unit/test_p4c1.py
experiments/p4c1/run_chain.sh smoke smoke && .venv/bin/python experiments/p4c1/analyze.py smoke
experiments/p4c1/run_all.sh                      # 5 evaluation sessions, then the frozen primary analysis
.venv/bin/python experiments/p4c1/predict_eval.py dev   # development replay of the predictors on P4-C logs
experiments/p4c1/run_offload.sh                  # offloading-cost validation (unloads every model; restores qwen afterwards)
.venv/bin/python experiments/p4c1/ssd_aging.py results/p4c1/offload/ssd_aging.json   # supplementary durable-write / aged-read test
.venv/bin/python experiments/p4c1/profiler.py inventory|overhead|sessions

# P4-C1-V (6 holdout sessions of 48 min or less, then profiler and backend tests)
.venv/bin/python -m pytest -q tests/unit/test_p4c1v.py
.venv/bin/python experiments/p4c1v/predict_eval.py dev   # frozen candidate selection on development logs
.venv/bin/python experiments/p4c1v/devsim.py HL256        # development simulation check of the selected gate
experiments/p4c1v/run_chain.sh smoke smoke && .venv/bin/python experiments/p4c1v/analyze.py smoke
experiments/p4c1v/run_all.sh                     # 6 holdout sessions (write-budget stop), then the frozen analysis
.venv/bin/python experiments/p4c1v/profiler_lean.py paired --reps 3 --s 180
KV_MODEL=<small gguf> KV_WORK=<scratch dir> experiments/p4c1v/run_backend.sh   # llama.cpp slot API (unloads, restores qwen)
# P4-D0 (public traces: scripts/fetch_mooncake_traces.sh; MLX runs unload LM Studio and restore qwen)
.venv/bin/python -m pytest -q tests/unit/test_p4d0.py
.venv/bin/python experiments/p4d0/revisit.py dev && .venv/bin/python experiments/p4d0/revisit.py holdout
experiments/p4d0/run_mlx.sh full 120 experiments/p4d0/mlx_cache_tests.py results/p4d0/mlx/full.json && .venv/bin/python experiments/p4d0/analyze_mlx.py results/p4d0/mlx/full.json
experiments/p4d0/run_abl_all.sh                   # Phase D primary (3 chains) + Phase E scenarios, write-budget stop
.venv/bin/python experiments/p4d0/analyze_ablation.py results/p4d0/ablation/primary/runs_primary.jsonl --gates
.venv/bin/python experiments/p4d0/lambda_sweep.py results/p4d0/ablation/lambda_sweep.json   # post-hoc simulation
# P4-D1 (MLX runs unload LM Studio and restore qwen; cumulative SSD-write cap 60 GB)
.venv/bin/python -m pytest -q tests/unit/test_p4d1.py
.venv/bin/python experiments/p4d1/utility.py dev && .venv/bin/python experiments/p4d1/utility.py holdout      # Phase B (simulation)
experiments/p4d1/run_chain_c.sh                    # Phase C part 1 + Phase D (real 2 GB co-tenant)
experiments/p4d1/run_chain_e.sh                    # Phase E primary (3 chains), write-budget stop
experiments/p4d0/run_mlx.sh persist2 60 experiments/p4d1/persist_part2.py results/p4d1/persist/part2.json <budget_gb>
.venv/bin/python experiments/p4d1/analyze_persist.py results/p4d1/persist/persist.json results/p4d1/persist/part2.json results/p4d1/persist/analysis.json
.venv/bin/python experiments/p4d1/analyze_ablation.py results/p4d1/ablation/primary results/p4d1/ablation/analysis.json
# P4-D2 (MLX runs unload LM Studio and restore qwen; write ledger results/p4d2/write_ledger.jsonl, device-level stop 32 GB)
.venv/bin/python -m pytest -q tests/unit/test_p4d2.py
experiments/p4d2/run_p4d2.sh probe_dev 20 experiments/p4d2/probe.py results/p4d2/dev/probe_dev.json --plan dev --seed 1
.venv/bin/python experiments/p4d2/select_detector.py results/p4d2/dev/probe_dev.json results/p4d2/dev/probe_dev2.json --out results/p4d2/dev/selection.json
experiments/p4d2/run_chain_b.sh                    # Phase B holdout probes (seeds 11-13)
.venv/bin/python experiments/p4d2/eval_detection.py results/p4d2/holdout/detection_eval.json results/p4d2/holdout/probe_h1{1,2,3}.json
experiments/p4d2/run_chain_e2.sh                   # Phases C/E primary + Phase F (Amendments 2-3; run_chain_e3.sh for seed 23b)
# P4-D3 (MLX runs unload LM Studio and restore qwen; write ledger results/p4d3/write_ledger.jsonl; swap stop vs results/p4d3/swap_ref_mb.txt)
.venv/bin/python -m pytest -q tests/unit/test_p4d3.py
experiments/p4d3/run_p4d3.sh audit 20 experiments/p4d3/audit_probe.py results/p4d3/audit/audit.json
experiments/p4d3/run_p4d3.sh char31 20 experiments/p4d3/char.py results/p4d3/char/char_31.json --seed 31   # and seed 32
.venv/bin/python experiments/p4d3/analyze_char.py [--freeze]
experiments/p4d3/run_chain_cd.sh                   # Phases C/D primary (seeds 41-43, 5 policies each)
.venv/bin/python experiments/p4d3/analyze_alloc.py # frozen gates G1-G7
.venv/bin/python experiments/p4d3/analyze_blocks.py  # descriptive (post-freeze)
# P4-D4 (wrapper: per-phase write budgets in results/p4d4/write_ledger.jsonl, swap stop vs results/p4d4/swap_ref_mb.txt)
.venv/bin/python -m pytest -q tests/unit/test_p4d4.py
P4D4_PHASE=A experiments/p4d4/run_p4d4.sh audit 20 experiments/p4d4/audit_probe.py results/p4d4/audit/audit.json
P4D4_PHASE=B experiments/p4d4/run_p4d4.sh char 20 experiments/p4d4/char4.py results/p4d4/char/char.json
.venv/bin/python experiments/p4d4/analyze_char4.py
P4D4_PHASE=C experiments/p4d4/run_p4d4.sh limit_s61 30 experiments/p4d4/limit.py results/p4d4/phasec/limit_s61.json --seed 61 --ladder --runs W1:default,W1:C2048,W1:C1024,W1:C512,W1:C256
experiments/p4d4/run_chain_e.sh                    # Phase E primary (seeds 71-73; W1 + frozen W2 rung)
.venv/bin/python experiments/p4d4/analyze_limit.py --dir results/p4d4/primary --seeds 71,72,73 --char results/p4d4/char/analysis.json --phasec results/p4d4/phasec/analysis.json
.venv/bin/python experiments/p4d4/describe_e.py    # descriptive (post-freeze)
# P4-D5 (wrapper: per-phase write budgets in results/p4d5/write_ledger.jsonl, swap stop vs results/p4d5/swap_ref_mb.txt)
.venv/bin/python -m pytest -q tests/unit/test_p4d5.py
P4D5_PHASE=A experiments/p4d5/run_p4d5.sh audit 20 experiments/p4d5/audit5.py results/p4d5/audit/audit.json
P4D5_PHASE=B experiments/p4d5/run_p4d5.sh scale 30 experiments/p4d5/scale5.py results/p4d5/scale/scale.json
.venv/bin/python experiments/p4d5/sim5.py           # frozen gap-calibration rule
experiments/p4d5/run_chain_c.sh                    # Phase C primary (seeds 81-83; UNB, CAP6, LRU512, OFF512)
P4D5_PHASE=D experiments/p4d5/run_p4d5.sh fault 30 experiments/p4d5/fault5.py results/p4d5/fault/fault.json
experiments/p4d5/run_chain_e.sh                    # Phase E robustness (WL, WB, WA s92, WU, WR)
.venv/bin/python experiments/p4d5/analyze5.py --fault results/p4d5/fault/fault.json --phasee results/p4d5/phasee --out results/p4d5/analysis_final.json
.venv/bin/python experiments/p4d5/describe5.py     # descriptive (post-freeze)
# P4-D6, Qwen3-VL-8B (wrapper: ledger results/p4d6/write_ledger.jsonl, refusal at 80 GB cumulative, in-session hard write cap)
.venv/bin/python -m pytest -q tests/unit/test_p4d6.py
P4D6_PHASE=A experiments/p4d6/run_p4d6.sh audit 30 experiments/p4d6/audit6.py results/p4d6/audit/audit.json
.venv/bin/python experiments/p4d6/params6.py        # frozen D2/D3 fit -> results/p4d6/model_params.json
P4D6_PHASE=B experiments/p4d6/run_p4d6.sh scale 30 experiments/p4d6/scale6.py results/p4d6/scale/scale.json
.venv/bin/python experiments/p4d6/sim6.py           # frozen gap rule (grid to 12 s)
.venv/bin/python experiments/p4d6/freeze6.py        # freeze record with SHA-256
experiments/p4d6/run_chain_w.sh                    # section 5 W1 (seeds 101-103; default, C512)
experiments/p4d6/run_chain_c.sh                    # Phase C (seeds 111-113)
P4D6_PHASE=F experiments/p4d6/run_p4d6.sh fault 30 experiments/p4d6/fault6.py results/p4d6/fault/fault.json
experiments/p4d6/run_chain_e.sh OFF512             # Phase E (WR s121, WA s122; Amendment 2)
experiments/p4d6/run_chain_d.sh OFF512             # Phase D (seeds 114-116; Amendment 3)
.venv/bin/python experiments/p4d6/analyze6.py --out results/p4d6/analysis_final.json
.venv/bin/python experiments/p4d6/describe6.py     # descriptive (post-freeze)
.venv/bin/python experiments/p4d6/posthoc_gemma6.py  # post-hoc D5 projection on P4-D4 gemma W1 records
.venv/bin/python experiments/p4d2/analyze_rtc.py results/p4d2/primary/analysis.json results/p4d2/primary/rtc_s2*.json
.venv/bin/python experiments/p4d2/analyze_faults.py results/p4d2/faults/analysis.json results/p4d2/faults/faults.json
```

## Notes
- `reasoning_effort: "none"` is required. LM Studio enables Gemma 4 thinking by default, and thinking would otherwise consume output tokens.
- No paid APIs, no cloud services, and no personal data are used. The integration data is entirely synthetic.
