# P4-C1-V tiering readiness

**Decision (protocol §9.5): NO-GO under the frozen rule.**

The rule makes readiness NO-GO when contention-gated scheduling (§9.2) is NO-GO for both gated policies. That happened: HG and the CG replication both failed S1(a), the pooled high-contention P95 criterion.

**The tiering components themselves did not fail:**
- prediction is GO;
- the programmable KV backend is CONDITIONAL GO;
- offloading cost is GO (P4-C1).

The decision reflects the preregistered dependency of tiering readiness on a scheduling GO. It is not evidence that KEEP, OFFLOAD or EVICT are unworkable.

The detailed per-action table is in `docs/DEVICE_ADAPTIVE_KV_TIERING.md` §7a.

## 1. Inputs to the decision

| Component | Decision | Report |
|---|---|---|
| 9.1 Contention prediction (HL256) | **GO** | `P4C1V_prediction_validation.md` |
| 9.2 Scheduling, HG | **NO-GO** (S1(a): 0.925, upper 1.017) | `P4C1V_scheduling_validation.md` |
| 9.2 Scheduling, CG replication | **NO-GO** (S1(a): 0.924, upper 1.016) | same |
| 9.3 Profiler | **CONDITIONAL GO** (0.30% of a core; LM Studio eviction estimated) | `P4C1V_profiler_optimization.md` |
| 9.4 Programmable KV cache | **CONDITIONAL GO** (no OS-level reclamation on llama.cpp; not the study model) | `P4C1V_backend_capability_audit.md` |
| Offloading cost (P4-C1) | GO (carried forward) | `P4C1_offloading_cost_validation.md` |

| Readiness rule (§9.5) | Met? |
|---|---|
| GO: 9.1 GO, 9.2 GO, 9.4 GO, and the three actions each with interface, cost and correctness | no (9.2, 9.4) |
| CONDITIONAL GO: 9.2 GO/CONDITIONAL GO, 9.4 GO/CONDITIONAL GO, 9.1 GO/CONDITIONAL GO, interfaces exist | no (9.2) |
| **NO-GO: 9.2 NO-GO for both, or 9.4 NO-GO** | **yes (9.2)** |

## 2. Can the next phase implement real KEEP, OFFLOAD and EVICT?

| Action | Interface | Cost measured | Correctness | Blocker |
|---|---|---|---|---|
| KEEP | llama.cpp slot retained; MLX cache object retained | yes | yes | llama.cpp evicts silently under pool pressure; no pin in LM Studio |
| OFFLOAD | llama.cpp save + erase / restore; MLX save + drop / load | yes (3–7 ms save, 2–22 ms cold restore at 1–4K on llama.cpp; 28–120 ms write, 22–48 ms restore at 8K on MLX) | yes (15/15 each) | llama.cpp frees pool cells, not OS memory; MLX has no server |
| EVICT | llama.cpp erase; MLX drop + `clear_cache` | yes (recompute) | reference | none on those backends |

**Observed:** the interfaces and their costs exist and are correct on this machine, on two installed backends.

**Not available:** one backend that combines all of:
- a server API;
- the study model (Gemma 4 E4B, MLX only);
- OS-level memory release.

**Not tested at all:**
- a policy that chooses among the three actions;
- forecasting of future reuse. Label Yf: precision ≤ 0.19 for every predictor. OFFLOAD-before-loss depends on it.

## 3. What would change the decision (hypotheses, each needing a new frozen protocol)

1. **Scheduling evidence.** The S1(a) failure comes from one trace dominating the pooled tail: HS 9524, FIFO P95 115 s, with only 12.5% of its requests recoverable. A protocol that registers a stratified or per-trace high-contention criterion, decided before data, could test the same claim without that dependence. More HS traces under the same criterion would also narrow the CI. Neither can be applied retroactively here.
2. **One backend with all three properties.** Two routes:
   - (a) a minimal MLX serving loop around `mlx_lm` with the study model: server-side save, restore and drop, plus memory limits. That is new code, not a runtime fork; or
   - (b) a GGUF of the study model on llama.cpp, accepting pool-level rather than OS-level release.
3. **A revisit-probability model** that forecasts reuse among requests not yet queued (Yf), before OFFLOAD can be decided ahead of a loss.

Nothing here covers any device but this MacBook Air (M5, 24 GB). The controller, RL and cross-device work are not started.
