# Where On-Device LLM Memory Risk Comes From: A Pre-Registered Study of Static Bounds and Adaptive Control on Apple Silicon

*Working title, as filed: "Cache- and Resource-Aware Adaptive Memory Management for On-Device Personal LLMs." See the revision report (`reports/PAPER_A_REVISION_REPORT.md` §2) for why the title leads with the finding rather than with "adaptive".*

**Draft v0.2, 2026-12-26. Not submitted.**

**Changes from v0.1:** every number was re-verified against the source artifacts. The corrections are listed in `reports/PAPER_A_REVISION_REPORT.md`.

**Sources and conventions:**
- **Numbers** come from `reports/paper_a/CLAIMS_TABLE.md`, which `experiments/paper_a/build_paper_a.py` generates from frozen analyses with hashes verified, and from the phase decision reports `reports/P4D0–P4D6_final_decision.md`.
- **Scope and caveats** for every claim are in `reports/P4_CLAIM_EVIDENCE_MATRIX.md`.
- **Citations:** bracketed keys refer to `paper/paper_a_refs.bib`.
- **Units:** all memory quantities are binary. Our instruments divide bytes by 2^20, so "MB" in the phase records means MiB; we write MiB and GiB here.

---

## Abstract

Personal LLM assistants increasingly run on laptops, where the model shares one pool of unified memory with the operating system and the user's other applications. We set out to build an adaptive memory controller for multi-session on-device serving: one that would predict reuse, react to memory pressure, and shed or restore KV state. We ran seven pre-registered phases on a 24 GB fanless Apple M5 laptop running MLX. The risk turned out to be elsewhere.

**The adaptive components we built did not earn their place.**
- Revisit prediction was weak and gave no decision value.
- OS signals were not specific under inference.
- A specific external-pressure detector reacted no better than a fixed budget.
- Pressure-triggered cache clearing never fired.

**The dominant self-inflicted risk was MLX's pool of freed buffers,** which the OS does not reclaim.
- With no co-tenant, the pool grew to 3.0–5.6 GiB within 15–38 s on both models we tested.
- A static cache limit set before model load bounded it on both models.
- On gemma-4-E4B, a limit of at most 1 GiB removed every guard trip under real co-tenants of up to 2 GiB, with no measurable latency, throughput or output cost.

**What remains after the bound depends on the model's attention architecture.**
- **gemma-4-E4B (KV-shared, sliding window: 16 KiB/token).** Live KV stayed at or below 0.99 GiB at headroom minima. A static KV budget with verified SSD offload passed the static gate conditionally.
- **Qwen3-VL-8B (full attention: 144 KiB/token).** Live KV reached 1.4–2.6 GiB. In unbounded runs, projected KV growth alone triggered our pre-registered request-safety rule. No static or reactive KV policy made room for a 1.5–2 GiB co-tenant within that rule's margin.

**Three results hold on both models:**
- an external-pressure detector is structurally blind to growth inside the inference process;
- verified restore is 21–227× faster than recompute and, unlike recompute, does not lower headroom minima through re-prefill;
- restoring KV without verification served silently wrong state, while hash-verified restore with recompute fallback recovered every injected fault.

Every stop we report was raised by our own guard or projection before the operating system acted; none is an observed OS out-of-memory event. We report all gates, including the negative results and one case in which a safety rule decided a verdict.

---

## 1. Introduction

**The setting.** On-device LLM assistants keep several conversations, agent sessions and documents warm at once.
- *Datacenter serving.* KV memory competes with weights for accelerator HBM, and a large literature manages it: paging, prefix caching, offload and preemption [Kwon23, Zheng24, Gao24, Qin25].
- *A unified-memory laptop.* The model's memory competes with the operating system and with the user's browser, editor and other applications. When it loses, the failure is not a framework out-of-memory error. It is swap, stalls and degraded interactivity for the whole machine.

**What we set out to do.** Our goal was an adaptive controller. It would predict which sessions will be revisited, sense memory pressure, and keep, offload, evict or recompute KV state accordingly. We pursued it through a sequence of pre-registered experiments. Each phase froze its gates, analysis code and seeds before collecting primary data.

**Research questions.**
- **RQ1.** Do adaptive mechanisms improve multi-session on-device serving over static configuration? We tested revisit prediction, OS-signal reaction, a specific pressure detector and pressure-triggered allocator clearing.
- **RQ2.** Where does memory risk originate on a unified-memory laptop: the framework allocator, live KV, transients, or co-tenants?
- **RQ3.** Does the answer to RQ2, and the verdict on a fixed KV policy, transfer across attention architectures on the same device?
- **RQ4.** What does persisting and restoring KV state cost, and what makes a restore correct?

**Observations** (measured; §4–§7):
1. **The adaptive components did not earn their place (RQ1, §4).** Each failed its own pre-registered gate or was never needed.
2. **The dominant risk was self-inflicted (RQ2, §5).** MLX's allocator keeps freed buffers for reuse, and the OS does not reclaim them. With no co-tenant, the default configuration breached the 4 GiB headroom guard on gemma, and our request-safety projection on Qwen, within 15–38 s.
3. **What remains depends on attention architecture (RQ3, §6).**
   - The two models differ 9× in KV per token, on the same device and runtime.
   - The same static KV policy passes conditionally for the KV-shared, sliding-window model and fails for the full-attention model.
   - For the full-attention model, weights plus a prefill reserve plus a co-tenant leave no room within our safety margin, whatever the KV policy.
4. **Two results transfer across both models (RQ4, §7):**
   - an outside-in pressure signal cannot see inside-out growth;
   - restored KV must be verified. Without verification, restores were silently wrong in every phase that tested them.

**Mechanisms and recommendations** (configurations we validated, not new algorithms):
- a static allocator cache limit set before model load (§5);
- a static, model-sized KV budget backed by hash-verified SSD offload with recompute fallback (§6, §7);
- admission planning against weights + KV + prefill transient + co-tenant (§9).

**Contributions.** That framework caching pools exist, and that restore beats recompute, are known qualitatively [PyTorchMem, MLX3350, Gao24, Yu25]; we present those parts as replications. To our knowledge, we contribute:
- **(i)** a pre-registered, causal decomposition of memory risk for multi-session LLM serving on a consumer unified-memory device, with negative results for four kinds of adaptive control;
- **(ii)** evidence that external-pressure detection is structurally blind to self-inflicted growth, shown for both allocator and KV growth;
- **(iii)** evidence that, on this platform, recompute is not only slower than verified restore but also lowers headroom minima. This contrasts with the recompute default of a leading datacenter engine [vLLMopt];
- **(iv)** a demonstration that the verdict on a KV policy reverses with attention architecture on the same device;
- **(v)** a verified-restore correctness requirement, with a positive control in every phase that tested restore;
- **(vi)** the full gate history and a hash-verified artifact for P4-D2 to P4-D6.

**What we do not claim.**
- That no adaptive controller could help. Only the designs we built failed.
- That KV never matters on-device. It matters for one of our two models.
- Any OS out-of-memory event. Every stop is a guard trip or a projected trip (§2).
- Any generality beyond MLX 0.32.5, one 24 GB laptop, and two 4-bit models.

---

## 2. Setting

**Hardware.** MacBook Air with an Apple M5 and 24 GB of unified memory, fanless, with an internal SSD. Under sustained load, service time drifted by +39% over 17 minutes (thermal throttling, found in P4-D4). From P4-D4 onwards, every phase therefore used a warm-up, balanced run order, per-run speed probes and a thermal session stop.

**Runtime.**
- MLX 0.32.5 with mlx-lm/mlx-vlm, in-process, using the libraries bundled with LM Studio's MLX engine.
- *The allocator audit.* The allocator findings rest on a reading of the upstream MLX source at tag v0.32.5, not of the shipped binary.
  - `set_cache_limit` bounds only the pool of freed buffers.
  - It allows a one-buffer overshoot until the next allocation.
  - It can be set before load, and it is process-local.
- *Earlier phases* (P4-A to P4-C1-V) used the LM Studio server. A record-LRU model at the runtime-reported 1,792 MiB predicts its prompt-cache residency exactly, in 643/643, 864/864, 640/640 and 704/704 revisits. That model defines the multi-session setting.

**Models.**

| Model | KV layout | KV per state | Weights after load |
|---|---|---|---|
| gemma-4-E4B, 4-bit | 24 of 42 layers own KV; 20 of them use a 512-token sliding window | 20 MiB + 16 KiB/token | about 6.5 GiB active |
| Qwen3-VL-8B-Instruct, 4-bit | 36 full-attention layers, 8 KV heads × 128, bf16 | 36 MiB + 144 KiB/token, exactly the configuration's prediction | about 5.5 GiB active; 9.2 GiB of headroom after load |

**Workloads.**
- *W1* (allocator, P4-D3/D4): sessions of 512–1,152 tokens arriving every 1.9 s, with up to 6 resident.
- *W2* (P4-D4): a co-tenant competition ladder. Its rung W2r2 is used for matched latency comparisons.
- *WA* (agent, P4-D5/D6): up to 8 open sessions with tool-like turns and branches.
- *WR*: a realistic chat mix.
- *WL*: long sessions.

All content is synthetic. **Co-tenants** are a separate process that holds 1–3 GiB in moderate, burst and sustained blocks on a fixed schedule.

**Safety, and what a "stop" means.** In P4-D4 to P4-D6, every run had the same stops:
- a **guard trip**, when observed headroom falls below 4 GiB. Headroom is total RAM minus wired, anonymous and compressed memory, net of purgeable memory, sampled at 4 Hz;
- swap growth of at least 64 MiB, or OS pressure at or above "warn" for more than 5 s;
- a session stop at thermal level 3;
- AC power required;
- per-phase SSD write ledgers.

Earlier phases used the guards in their own protocols.

**The request projection (Δ5).** For Qwen we pre-registered an additional rule. A request is refused, and the run ends with a **projected trip**, if headroom minus its predicted KV growth and a 2K-chunk prefill reserve (1,362 MiB) would fall below 4,608 MiB. A projected trip is a refusal *before* a request runs, not an observed memory event. §8 discusses its consequences.

No result in this paper is an OS out-of-memory termination. Swap growth occurred only in the three safety events listed in §9.

**Statistics.**
- *Primary comparisons.* Mostly 3 seeds, with paired block-bootstrap 95% CIs on matched requests. Exceptions are stated where they occur: P4-D1 used a cluster bootstrap over 61 devices; P4-D2's FIXED arm had 2 seeds.
- *Hash verification.* For P4-D2 to P4-D6, the frozen analysis code's SHA-256 was re-verified before analysis; the paper's build script re-verifies the 42 files of P4-D4 to P4-D6. P4-D0 and P4-D1 were frozen by commit and model hash.
- *Multiplicity.* The programme has many gates and no multiplicity correction. We present it as a decision-oriented programme in which every gate is reported, not as a family of significance tests.

---

## 3. Methodology: a sequential, pre-registered programme

Each phase (P4-D0 … P4-D6) followed the same pattern:
1. **Protocol.** A protocol with numbered gates was committed before data. Its outcome table mapped results to GO / CONDITIONAL GO / NO-GO / INCONCLUSIVE.
2. **Audit.** An audit phase established the mechanism.
3. **Freeze.** A freeze record fixed parameters calibrated on development seeds and the hashes of all analysis code.
4. **Primary runs** on fresh seeds.
5. **Amendments**, each dated relative to the data it followed, and never changing a gate.

Gate verdicts are reported **as coded**. Where a frozen rule's letter and its intent diverge, we give both readings (Table 1).

**The programme was sequential and adaptive.** Each phase's brief was written after the previous result. The static cache limit, for example, first appeared as an exploratory arm in P4-D3, and P4-D4 then confirmed it on fresh seeds under pre-registration. We regard this as a strength when it is stated plainly.

**Table 1. Phases and frozen decisions, as coded.**

| Phase | Question | Decision |
|---|---|---|
| P4-D0 | Does revisit prediction plus KV actions help? | Prediction GO, but modest (PR-AUC 0.142 vs 0.106). Mechanism GO. Controller CONDITIONAL GO |
| P4-D1 | Does cost-aware prediction or a real OS signal help? | Prediction NO-GO (+0.8–0.9% net cost; gate ≥ 3%). OS-signal control NO-GO (not specific) |
| P4-D2 | Does a specific pressure detector help? | Detection GO (0 false triggers, 18/18 events). Reaction NO-GO (P95 vs fixed budget 1.35 [1.01, 1.68]). Recovery NO-GO as coded, but every recovery measurement passed |
| P4-D3 | Does pressure-triggered allocator clearing help? | NO-GO (the detector never fires; 3/3 trips, identical to default). Allocator characterisation CONDITIONAL GO. Static limit 0/3 trips (exploratory) |
| P4-D4 | Does a fixed cache limit work? | All GO; 512 MiB selected |
| P4-D5 | After the bound, does KV need adaptive control? (gemma) | KV scaling NO-GO. Static CONDITIONAL GO (OFF512). Adaptive not needed (Phase D not entered). Recovery INCONCLUSIVE as coded (an instrument defect), CONDITIONAL GO under the corrected reading |
| P4-D6 | Do the claims transfer to a full-attention model? (Qwen) | Allocator bound A1 NO-GO as coded (§8). KV scaling CONDITIONAL GO. Static NO-GO. Adaptive NO-GO. Recovery GO. Overall continuation INCONCLUSIVE as coded |

---

## 4. The adaptive controllers we built, and why they failed (RQ1)

**Prediction (P4-D0, P4-D1).**
- *P4-D0, public traces.* On public Mooncake multi-turn traces [Qin25], a logistic revisit predictor beat the best baseline at 60 s (PR-AUC 0.142 vs 0.106), with every paired CI above zero. At 80% recall, its precision was 8.5%, the same as LRU.
- *P4-D0, controller.* The prediction-guided controller did beat recompute-based LRU on P95 latency (0.682, upper bound 0.936). But a purely reactive controller did as well (0.664), so the gain did not come from prediction.
- *P4-D1, decision value.* In a cost-aware controller simulated over 61 holdout devices, the predictor beat a reactive-only policy by 0.8–0.9% of net cost, against a pre-registered gate of 3%. It met the cost gate only at λ = 8 s/GB, where it failed the missed-reuse gate.
- *The ceiling.* An oracle predictor would save 6–34%, with 89% fewer bytes written. So the signal exists, but the predictors we could build were too weak to change decisions.

**OS signals (P4-D1, P4-D2).**
- *What happens under inference.* Our own MLX memory moves between wired and anonymous pages, which swings the process footprint by about ±1.5 GiB (P4-D2).
- *Effect on the budget.* A budget driven by "external non-reclaimable" memory reacted to a real 2 GiB co-tenant within 0.8–1.5 s. But background drift of up to 586 MiB triggered sheds with no co-tenant present. Outside the co-tenant windows, the budget sat at its floor in 55–68% of steps.

**A specific detector (P4-D2).** On held-out traces, a median-filtered external-rise detector with hysteresis gave:
- 0 false triggers (95% upper bound 9.8/h);
- detection of 18/18 co-tenant events, with a median latency of 2.0 s.

The previous rule gave 139 false triggers. But a controller that shed KV on this detector was no faster than its predecessor and slower than a fixed budget: P95 1.35 [1.01, 1.68] (the fixed-budget arm had 2 seeds). The KV budget was a small lever on this model. Meanwhile, recompute-based LRU drove the MLX cache from 2.5 to 4.2 GiB and caused +806 MiB of swap. That observation pointed at the allocator.

**Pressure-triggered clearing (P4-D3).** Clearing the MLX cache when the P4-D2 detector fired tripped the guard in 3/3 seeds, *identically* to the default: the detector never fired. The threat was self-inflicted, and an external-pressure detector by construction subtracts our own process. Periodic clearing and headroom-aware clearing still tripped under 2–3 GiB co-tenants.

**Reactive KV control on the second model (P4-D6).**
- *The policy.* The frozen P4-D2 detector drove a reactive policy (D2R). It is unbounded while the detector is off, and capped at 512 MiB while it is on.
- *The result.* On Qwen, D2R projected-tripped in 3/3 seeds after 25–70 s, having served 3–7 of 24–27 requests. Every stop came before any co-tenant memory was held, and the detector was never on. Projected KV growth inside the process ended the run before the outside world showed any pressure. At the stops, headroom was still 6,316–6,577 MiB, and its run minimum was 5,365–5,703 MiB. No guard trip and no swap occurred.

**Lesson.** The four designs fail for one shared reason. Pressure signals observe the system *from outside the inference process*. On this platform, the largest memory risk originates *inside* it: allocator growth on both models, and KV growth on Qwen. A safety mechanism must therefore act on the process's own allocations, which is what a static bound does.

---

## 5. The allocator pool and the static bound (RQ2)

**Mechanism (P4-D3 audit).**
- *Growth.* MLX keeps freed buffers in a size-keyed pool. Each prefill at a new size adds 640–670 MiB.
- *Ceiling.* Unguarded, the pool reached 10.7 GiB of unused memory.
- *No reclamation.* The OS did not reclaim it under a 1–2 GiB co-tenant. The external-competition step never reached 2 GiB held, so the allocator characterisation was CONDITIONAL GO.
- *Clearing.* Clearing is cheap (4–15 ms per GiB) and changes no token, KV state or weight.

**Effect (Fig. 1).** With no co-tenant at all, the default allocator was stopped:
- gemma, P4-D4: 3/3 primary W1 seeds, plus 1/1 in Phase C, by observed guard trips within 34 s; cache up to 5.6 GiB;
- Qwen, P4-D6: 3/3 seeds by projected trips within 15–38 s; cache 3.0–3.6 GiB.

**The static bound (P4-D4, gemma).** `mx.set_cache_limit(L)` set before load held the cache at L plus at most one buffer, for every limit from 256 MiB to 2 GiB. Guard trips on W1 with real co-tenants:

| Limit | Guard trips |
|---|---|
| ≤ 1 GiB | 0/12 |
| 2 GiB | 3/4 |
| default | 4/4 |

C1024 avoided the guard but missed the stricter 4,608 MiB margin in 2 of 3 seeds, which is one reason 512 MiB was selected. **C512 against the default**, on matched W2r2 requests (n = 281), where the default also had 0/3 trips:
- P95 TTFT 1.01 [0.90, 1.07]; throughput 1.01 [1.00, 1.02];
- 0 output mismatches in 6,304 comparisons;
- restores and weights intact at every limit.

**Transfer to Qwen (P4-D6).**
- *The bound transfers.* C512 held the cache at about its limit, with a maximum of 519–822 MiB (within the limit plus one buffer). It passed the frozen enforcement checks.
- *Survival is not established.* Under the stricter Δ5 projection, the C512 runs were refused a request once a 1.5–2 GiB co-tenant was held. Yet minimum headroom in W1 was at least 5,342 MiB, about 1.2 GiB above the 4 GiB guard. §8 explains why this tells us about the safety rule, not the bound.

**Fig. 1.** MLX allocator cache over a W1 run, default against C512, for gemma (left) and Qwen (right). `reports/figures/paper_a/fig1_allocator_cache.png`.

---

## 6. After the bound: KV materiality depends on architecture (RQ3)

**KV per state (Fig. 2).** Measured after the first decoded token:
- gemma: 20 MiB + 16 KiB per token;
- Qwen: 36 MiB + 144 KiB per token.

The same 8K-token session costs about 0.15 GiB on gemma and about 1.2 GiB on Qwen.

**Policies.** All run with C512 set before load:

| Policy | KV handling |
|---|---|
| UNB | All KV resident |
| CAP6 | At most 6 resident states; the rest recomputed |
| LRU512 | 512 MiB KV budget, evict and recompute |
| OFF512 | 512 MiB KV budget, verified SSD offload and restore |
| OFF-H (Qwen) | A 1 GiB budget derived from headroom arithmetic |

**gemma (P4-D5).**
- *Live KV.* At the headroom minima of the unbounded policy, live KV was 0.77–0.99 GiB, below the pre-registered 1 GiB materiality bar. Away from the minima it was higher: 1.26 GiB with 6 long sessions (WL), and 1.67 GiB with 11 × 8K states and no co-tenant. All 5 robustness variants had their trips at 190–442 MiB of KV.
- *What set the minima.* The remaining minima came from co-tenants together with prefill transients: 1.7 GiB at 2K-token chunks, rising to 3.1 GiB at 32K.
- *Static policy.* OFF512 was the only policy with 0 trips in the primary phase and the 4,608 MiB margin met in 3/3 seeds. Static management was therefore CONDITIONAL GO.
  - In the robustness phase, OFF512 tripped once, during a 12K-token prefill.
  - Its P95 latency against UNB was 1.68 [0.58, 2.43]; non-inferiority was not shown. Most of that gap is run-position noise.
- *Adaptive control.* Its pre-registered entry rule was false, so adaptive control was never needed.

**Qwen (P4-D6).** The picture reverses (Fig. 4):
- *KV is material.* UNB and CAP6 held 1.4–2.4 GiB of KV with 3–5 states at their stops, and up to 2.6 GiB at peak. In 5 of 9 unbounded runs, projected KV growth alone ended the run by a projected trip, with no co-tenant memory held. KV scaling was CONDITIONAL GO, so the gemma conclusion reverses.
- *Bounding helps.* The bounded policies (LRU512, OFF512, OFF-H) lasted 1.5–3× longer.
- *But not enough.* Each was then stopped by a projected trip at the first 1.5–2 GiB co-tenant block. About 5.5 GiB of weights, about 0.6 GiB of KV, the bounded pool and the co-tenant left the projected headroom 30–600 MiB short of the margin, even for requests that add no KV.
- *Static verdict.* No static policy passed (static NO-GO). Matched latency ratios against UNB were not estimable (matched n = 16–18).
- *Where OFF512 completed.* It completed one Phase D seed (26/26) and the realistic WR run (21/21). UNB, on WR, was stopped at 255 s, holding 1.74 GiB of KV.

**Interpretation.** On a 24 GB device, a full-attention 8B model and a multi-GB co-tenant cannot fit within a 4.6 GiB margin, whatever is done with KV. The levers there are admission (session count and prompt length) and model choice; dynamic KV control is not one of them. For a KV-shared, sliding-window model, the same device has ample room.

**Fig. 2.** Live KV per state against context length, measured. `fig2_kv_per_state.png`.

**Fig. 4.** Share of requests served per policy and seed, gemma (P4-D5) against Qwen (P4-D6). `fig4_policy_survival.png`.

---

## 7. Persistence and verification (RQ4)

**Restore against recompute (Fig. 3).** Verified cold restore from SSD was compared with recompute (prefill); both produced bit-identical KV in these microbenchmarks.
- gemma: 82–227× faster (1K–16K tokens);
- Qwen: 21–24× faster (1K–4K tokens).

In matched workload comparisons, OFF512 against LRU512 gave a P95 TTFT ratio of 0.20 [0.05, 0.49] on gemma and 0.47 [0.32, 0.76] on Qwen.

**Recompute also lowers memory minima, and is not output-neutral in the workload.**
- *Lower minima.* Re-prefill is the largest transient allocation. On gemma, the recompute-based bounds (CAP6, LRU512) held less KV than UNB but had *lower* minimum headroom, and CAP6's one guard trip came inside a re-prefill.
- *Swap.* In P4-D2, recompute-driven allocator growth caused the only swap event in any controller-evaluation run.
- *Output drift.* Continuation agreement against UNB was 0.915 (CAP6) and 0.919 (LRU512), and every mismatch followed a recompute of that session. Agreement was 1.000 for OFF512 and on lineage-clean requests.

This is the platform contrast noted in §1. vLLM V1 defaults to recompute on discrete GPUs, because there it is cheap [vLLMopt]. On a unified-memory laptop, recompute is slow, and it lowers headroom minima.

**The cost of offload is SSD writes, which scale with KV:**
- gemma: 1.2 GiB per 5-minute agent run;
- Qwen: 3.7 GiB per run of at most 3 minutes, and up to 6.0 GiB.

Qwen therefore failed the pre-registered 3 GB write criterion.

**Verification is necessary, and in our tests sufficient.**
- *Protocol.* Each offload records a fingerprint of the live state and a SHA-256 manifest of its files. Restore checks both, restores partially where chunks are intact, and recomputes the rest.
- *Positive controls.* Every phase that tested restore without verification served silently wrong state:
  - P4-D0: a bit-flip;
  - P4-D1: 10–12 wrong outputs per policy;
  - P4-D2: 5/5;
  - P4-D5: 3/3;
  - P4-D6: 3/3 wrong KV, one with changed tokens.
- *Verified recovery.* With verification, all injected faults were detected and recovered: 4/4, 28/28, 35/35, 18/18 and 18/18. Workload restores matched in every case (954/954, 95/95 and 56/56), with 0 silent errors.
- *Coded recovery gates.* Two of them did not read GO, for reasons outside correctness:
  - P4-D2's frozen recovery rule counted LRU's unserved requests as failures, so it reads NO-GO;
  - P4-D5's re-check raised 2 false alarms in 2,572 from an instrument defect (a missing version bump), so it reads INCONCLUSIVE.

  The defect was fixed before P4-D6, whose recovery gate is GO.

A correct fingerprint is a *necessary* condition for resuming from stored state.

---

## 8. A safety rule that decided a verdict

**Why Δ5 was added.** A single Qwen admission can add more than 0.5 GiB of KV, plus a 1.36 GiB prefill transient, between two guard samples. P4-D3 had observed swap onset at about 3.1 GiB of headroom. So for P4-D6 we pre-registered Δ5: refuse any request projected to leave less than 4,608 MiB of headroom after its predicted KV growth plus the full 2K-chunk prefill reserve.

**What it changes.** Δ5's effective stop line is headroom below 5,970 MiB plus the predicted growth. That is about 1.8 GiB stricter than the 4,096 MiB guard under which gemma's C512 was judged, and about 1.4 GiB stricter than the 4,608 MiB margin. We recorded this property *before* primary data. We did not relax it after seeing results: a request predicted to breach the guard was never run.

**Consequence.**
- Every early stop in P4-D6 was a projected trip. There were 0 guard trips and 0 swap growth.
- The allocator-transfer gate A1 is therefore NO-GO as coded. Applied post hoc to the P4-D4 gemma records, the same rule stops gemma's C512 in 3/3 seeds as well.
- So A1 cannot distinguish "the bound fails on Qwen" from "the rule is stricter".

**How we report it.**
- The bound itself transfers; its survival on Qwen is untested.
- The coded verdict ("reverses") is reported alongside this reading.

We include this as a methodological lesson: safety rules are part of the measurement instrument, and their stringency must be matched across the conditions being compared.

---

## 9. Discussion and limitations

**Practical implications (MLX on a unified-memory Mac).**
1. **Set `mx.set_cache_limit` before loading the model.** On our device, 512 MiB to 1 GiB removed the dominant self-inflicted risk at no measurable cost. The default limit equals the memory limit, so the pool can grow to many GiB of unused memory.
2. **Size the KV budget per model, from KV bytes per token.**
   - For KV-shared, sliding-window models, live KV may be immaterial; keep the configuration simple.
   - For full-attention models, budget KV explicitly and plan admission.
3. **Back the KV budget with verified offload, not recompute.** Restore was 21–227× faster than recompute, it avoided the re-prefill transient, and it preserved outputs. Budget for SSD writes, which scale with KV bytes per token (up to 6.0 GiB per short Qwen run).
4. **Never restore unverified state.** Fingerprint the live state, hash the stored files, and fall back to recompute on mismatch.
5. **Plan admission against weights + KV + prefill transient + expected co-tenants.** A full-attention 8B model on a 24 GB laptop leaves little room for a multi-GiB co-tenant under a conservative margin. Model choice and prompt-length limits are the effective levers there.
6. **Do not rely on OS pressure signals for safety.** They cannot see the inference process's own growth.

None of this requires an adaptive controller.

**Why adaptivity bought little here.**
- Datacenter adaptive schemes succeed when spare capacity exists elsewhere (migration [Sun24]) or when recompute is cheap [vLLMopt]. Neither holds on one fanless laptop.
- The pressure signals available to an adaptive policy cannot see the process's own growth.
- InferCept-style per-request choice [Abhyankar24] shows that adaptivity can win in other regimes. Our negative result is scoped to the designs and the platform we tested.

**Limitations.**
- **Scope:** one device, one runtime version (MLX 0.32.5) and two 4-bit models. The allocator audit read the upstream source at v0.32.5, not the shipped binary.
- **Harness:** in-process, not the LM Studio server path, under the cache limit. Sequential serving with no continuous batching. We did not test chunked prefill [Agrawal24], although it is the obvious lever on the prefill transient.
- **Qwen3-VL restores were in-process,** after earlier prefills in the same model instance. A cross-process restore with mlx-vlm 0.8.3's Qwen3-VL wrapper needs explicit position ids, because the wrapper otherwise restarts positions at 0. This was found later, in separate work; an audit confirmed that no result here is affected (`docs/PAPER_A_RESTORE_POSITION_AUDIT.md`).
- **Synthetic workloads:** synthetic content and co-tenants. Lossy KV reduction (eviction, quantisation) was out of scope by design.
- **Sample sizes and statistics:**
  - mostly three primary seeds, so latency CIs are wide (for example 1.68 [0.58, 2.43]);
  - Qwen's matched latency ratios were not estimable;
  - no correction for multiplicity across the programme's gates.
- **Design:** the Δ5 confound (§8), and the sequential, adaptive design of the programme (§3).
- **Not replicated:** an earlier cache-aware scheduling result from the LM Studio phases (P95 0.57–0.64×) gave a pooled 0.925× on new traces. We do not rely on it.

**Disclosed protocol events.**
- *Two instrument defects:*
  - a tracker defect that crashed one P4-D4 smoke run, fixed in P4-D4 Amendment 1 before any primary run;
  - the R3 version-bump false alarm in P4-D5 (Amendment 2), fixed for P4-D6.
- *Budget overruns:* P4-D5 Phase E +0.53 GiB, and P4-D6 Phase D +1.24 GiB over the per-phase refusal thresholds.
- *Three safety events, all with swap, after which the guards were tightened:*
  - P4-D2: +806 MiB of swap from recompute-driven allocator growth;
  - the P4-D3 audit: +2.8 GiB of swap from unguarded default-allocator growth;
  - P4-D3 Phase B (development), seed 31: +720 MiB of swap from default-allocator growth, with OS pressure at "warn".

---

## 10. Related work

**KV-cache management in LLM serving.**
- *Paged KV.* PagedAttention [Kwon23] made the KV cache a paged, OS-style resource and introduced the choice between swapping and recomputing preempted requests. vAttention [Prabhu25] obtains the same effect from virtual-memory primitives, which shows how tightly KV allocation is coupled to the framework allocator.
- *Prefix reuse.* RadixAttention [Zheng24] and Prompt Cache [Gim24] reuse prefixes.
- *Scheduling.* Continuous batching [Yu22] and chunked prefill [Agrawal24] shape when the prefill peak occurs.

These systems target throughput and SLOs on discrete GPUs. We study a single unified-memory laptop, where model memory competes with the OS and the user's applications.

**KV offload and state restoration.** Hierarchical and disaggregated KV stores trade storage for computation:
- CachedAttention [Gao24], Pensieve [Yu25], Mooncake [Qin25] and LMCache [Cheng25];
- CacheGen [Liu24CG] compresses KV for transfer, and HCache [Gao25] restores from hidden states;
- FlexGen [Sheng23] and InfiniGen [Lee24] offload KV for throughput or long context;
- CacheBlend [Yao25] reuses non-prefix KV approximately and repairs it.

Our finding that verified SSD restore beats recompute replicates this literature on a new platform. We add two observations. On unified memory, recompute also lowers headroom minima. And unverified restore can silently serve the wrong state. Concurrent work on bounded-state restoration [Li26] likewise requires that partially installed state never be treated as a valid prefix.

**KV size as an architectural property.**
- *Sharing.* MQA [Shazeer19], GQA [Ainslie23] and cross-layer attention [Brandon24] share K/V across heads or layers.
- *Windows.* Sliding windows [Jiang23] and interleaved local/global layers [Gemma25, Gemma3n] bound KV further.
- *Lossy reduction.* Eviction [Zhang23, Xiao24] and quantisation [Liu24KIVI, Hooper24] reduce KV at some cost in fidelity.

We evaluate only lossless policies. The arithmetic is textbook. Our contribution is the operational consequence: under the same bounded allocator on one device, the same policy passes for one architecture and fails for the other.

**On-device LLM inference.**
- *Running large models in small memory:* LLM in a flash [Alizadeh24], PowerInfer [Song24] and PowerInfer-2 [Xue24].
- *Runtimes:* MLX [MLX], MLC LLM [MLC] and llama.cpp [llamacpp].
- *Measurement studies* on phones [Laskaridis24, Xiao24m] and on Apple Silicon [Rajesh25, Zhang26SB, Yemets26]. SiliconBench [Zhang26SB] reports that explicit memory budgets do not guarantee headroom on unified-memory desktops.
- *Closest work.* LLMS [Yin24] treats the LLM as an OS service that compresses and swaps KV chunks across app switches. mzCache [Yu26mz] manages eviction and restoration of weights and KV under mobile multitasking on llama.cpp and Android.

These are mechanism papers or benchmarks. Our study is complementary: it asks which risks matter and whether adaptive control is needed, using pre-registered experiments that include negative results.

**Caching allocators and OS memory pressure.**
- *CUDA.* Frameworks retain freed buffers. PyTorch documents that cached memory still appears used to other processes, and it exposes reclamation thresholds [PyTorchMem]. GMLake [Guo24] shows that caching-allocator fragmentation is a first-order cost.
- *MLX.* MLX exposes an analogous limit [MLXdocs], and practitioners have reported unbounded pool growth [MLX3350].
- *OS signals.* Apple platforms deliver coarse memory-pressure notifications [AppleMemPressure], and mobile OSes terminate non-cooperating apps [AppleJetsam]. We make no claim about jetsam on macOS.

Our contribution is not the existence of this cache. It is the cache's quantification as the dominant self-inflicted risk on a 24 GB device, and the evidence that a static bound suffices where pressure-triggered clearing does not.

**Memory-adaptive serving and preemption.** vLLM V1 preempts by recompute by default [vLLMopt]. Llumnix [Sun24] live-migrates requests across instances. FastServe [Wu26] preempts at token granularity with host offload. InferCept [Abhyankar24] chooses per request among discard, preserve and swap during tool-call pauses. These succeed when spare capacity exists elsewhere, or when recompute is cheap. Neither holds on a single fanless device.

**Methodology.** We follow pre-registration practice [Nosek18] and guidance on measurement bias [Mytkowicz09], performance reporting [Hoefler15] and artifacts [Collberg16, Pineau21]. To our knowledge, frozen gates and reported negative results are uncommon in ML-systems papers.

---

## 11. Conclusion

We set out to build an adaptive on-device memory controller and instead located the risk:
- a self-inflicted allocator pool, which a static bound removes;
- a KV footprint whose importance is set by the model's architecture;
- a correctness hazard in state restoration, which verification removes.

The adaptive controllers we built did not beat static configuration, for a structural reason that held on both models. We hope that the pre-registered gate history, including the negative results and a safety rule that decided a verdict, is as useful as the findings themselves.

---

## Appendix A. Reproducibility

**Environment.**
- MacBook Air (Apple M5, 24 GB, fanless), macOS, on AC power, under `caffeinate -i -s`.
- MLX 0.32.5 with mlx-lm/mlx-vlm, from the engine bundled with LM Studio. Exact paths and versions are in `ENVIRONMENT.md`.
- Analysis uses the repository's virtual environment (Python 3.12, numpy; pinned in `requirements.lock`).

**Models.** `lmstudio-community/gemma-4-E4B` 4-bit MLX (P4-D0 to P4-D5) and `lmstudio-community/Qwen3-VL-8B-Instruct-MLX-4bit` (P4-D6), as recorded in `ENVIRONMENT.md`. P4-D6 also records the model parameters (`results/p4d6/model_params.json`).

**Protocols and freezes.**
- `docs/P4D0_PROTOCOL.md` … `docs/P4D6_PROTOCOL.md`, with their amendments.
- Freeze records `results/p4d2…p4d6/frozen.json`, which hold the SHA-256 of every analysis module.
- Decisions D16–D23 in `docs/RESEARCH_DECISIONS.md`.

**Regenerating every table and figure** (CPU-only; reads committed data; verifies 42 frozen hashes):
```
.venv/bin/python experiments/paper_a/build_paper_a.py
```
On 2026-12-26 this regenerated `reports/paper_a/CLAIMS_TABLE.md`, `results/paper_a/claims.json` and all four figures and CSVs byte-identically (empty `git diff`).

**Tests.** `.venv/bin/python -m pytest -q tests/` passes 533 tests, including `tests/unit/test_paper_a_build.py`.

**Seeds and data.**
- Primary seeds per phase are listed in the protocols.
- Raw results are under `results/p4d0` … `results/p4d6`, and the public multi-turn traces come from Mooncake [Qin25] (`scripts/fetch_mooncake_traces.sh`).
- All other workload content is synthetic.

**Re-running device experiments** needs the engine Python, AC power, the safety guards (§2) and an SSD write budget. These runs are not part of the artifact check.

**Release.** A scrubbed, history-free snapshot is built with:
```
.venv/bin/python scripts/release/make_release.py --out <empty dir> --profile paper-a
```
It rewrites home paths, redacts identifiers and re-scans, and the build fails on any leak. Our own code is under the MIT licence; third-party notices are in `THIRD_PARTY_NOTICES.md`.

## Artifact

The code, protocols, frozen hashes, raw results and generation scripts will be released as the snapshot above. Every table and figure in this paper regenerates with `experiments/paper_a/build_paper_a.py`.
