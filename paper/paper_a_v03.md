# Understanding Memory-Management Trade-offs for On-Device LLM Inference: A Case Study on Apple Silicon

> **STATUS (2026-12-26): ARCHIVED / NOT SUBMITTED.** The project lead closed Paper A v0.3 without submission (D32). The manuscript, figures, bibliography and reproducibility package are preserved unchanged as the final record. No EuroMLSys submission is being prepared, and no typesetting tools were installed.

*[AUTHORS AND AFFILIATIONS: anonymised for review. Placeholder; the project lead decides.]*

**Draft v0.3, 2026-12-26. Candidate for project-lead review. Not submitted.**

---

## Abstract

On a laptop, an LLM shares unified memory with the operating system (OS) and other applications. We set out to build an adaptive memory controller for multi-session on-device serving. Seven studies with gates frozen before primary data, on a 24 GB fanless Apple M5 laptop running MLX with two 4-bit models, instead showed where the memory risk lies:
- **Under our synthetic co-tenants (≤3 GiB), the dominant controllable risk was self-inflicted.** MLX's pool of freed buffers grew to 3.0–5.6 GiB within 15–38 s with no co-tenant. A static cache limit set before model load bounded it. On one model, a limit of at most 1 GiB removed every trip of a 4 GiB headroom guard (0/12 runs) under co-tenants of up to 2 GiB, with no detectable latency, throughput or output cost.
- **The adaptive designs we built, all driven by external pressure signals or weak predictors, did not beat static configuration.** Two acted and lost. Two never triggered, because external signals cannot see the process's own growth.
- **KV memory differed sharply between models.** A full-attention model (144 KiB/token) exhausted our projected safety margin whatever the KV policy. A KV-shared, sliding-window model (16 KiB/token) needed no KV control.
- **Verified SSD restore was 21–227× faster than recompute,** at a cost of up to 6.0 GiB of SSD writes per short run.

We measured risk to a safety margin, not failure. No result is an observed OS out-of-memory event, and every verdict on the full-attention model rests on a stricter pre-registered projection rule.

---

## 1. Introduction

**The problem.** An on-device assistant keeps several conversations, agent sessions and documents warm at once. In datacenter serving, KV memory competes with weights for accelerator memory and is managed by paging, prefix caching, offload and preemption [Kwon23, Zheng24, Gao24, Qin25]. On a unified-memory laptop, the model competes with the OS and the user's applications, and losing shows up as swap, stalls or termination for the whole machine.

**The gap.** Prior on-device work builds mechanisms: mzCache evicts and restores weights and KV across Android app switches [Yu26mz], LLMS compresses and swaps KV as an OS service [Yin24], and KVSwap streams KV from disk [Zhang25KV]. A benchmark shows that budgets on Apple Silicon do not guarantee headroom [Zhang26SB]. To our knowledge, no one has tested whether *adaptive* memory control is needed on such a device, or whether static configuration suffices.

**What we did.** We set out to build an adaptive controller that predicts session reuse, senses pressure, and keeps, offloads, evicts or recomputes KV accordingly. In seven studies (S0–S6), each froze its gates, analysis code and seeds in a committed protocol before primary data (an internal pre-registration, verifiable in the artifact, not a public registry). We report every gate, including those that failed.

**Research questions.**
- **RQ1.** How does memory behaviour differ between models of different attention architecture on the same device and runtime?
- **RQ2.** Where does memory pressure originate: the framework allocator, live KV, prefill transients or co-tenants?
- **RQ3.** Do adaptive mechanisms improve on static configuration?
- **RQ4.** What do offload and recompute cost, and what makes a restore correct?
- **RQ5.** What can pressure signals and projection-based safety rules observe?

**Contributions.** Two results are known qualitatively, and we present them as replications or confirmations: that framework caching allocators retain freed memory [PyTorchMem, MLX3350, Zhang26SB], and that KV restore beats recompute [Gao24, Yu25, Yin24]. To our knowledge, we contribute:
1. **An interventional comparison of static and adaptive memory management on a unified-memory laptop.** It validates a static configuration and reports negative results for the adaptive designs we built: two that acted and lost, and two whose external triggers never engaged (§4.2–§4.3).
2. **Evidence about observability limits.** External pressure signals detect co-tenants but not the process's own allocator or KV growth, and projection-based safety rules become part of the measurement instrument (§4.5).
3. **Recovery and offload costs on unified memory.** Recompute is slower than verified restore and lowers headroom minima. Offload writes scale with KV bytes per token, and an unverified restore path accepts damaged state without error (§4.4).

**What we do not claim.**
- That no adaptive controller could help. We claim only that the designs we built did not, and we did not build one driven by the process's own memory signals.
- That KV never matters on-device. It matters for one of our two models.
- Any OS out-of-memory event.
- Generality beyond one device, one MLX version and two 4-bit models.

---

## 2. Setting and terminology

**Hardware and runtime.**
- *Hardware.* A MacBook Air with an Apple M5, 24 GB of unified memory, no fan and an internal SSD. Sustained load slowed service by 39% over 17 minutes from thermal throttling (S4). Later studies therefore used a warm-up, a balanced run order, per-run speed probes and a thermal stop.
- *Runtime.* MLX 0.32.5 [MLX] with mlx-lm/mlx-vlm, run in-process as a library harness (not a production server), with sequential serving and no batching.
- *Simulation.* Parts of S0 and S1 were simulations over trace timing, with simulated memory-pressure events and a simulated budget. They are labelled as simulated where they are used (§4.3).

**Models.**

| Model (4-bit) | KV layout | KV per state | Weights after load |
|---|---|---|---|
| gemma-4-E4B | 24 of 42 layers own KV; 20 of them use a 512-token sliding window | 20 MiB + 16 KiB/token | about 6.5 GiB |
| Qwen3-VL-8B-Instruct | 36 full-attention layers, 8 KV heads × 128, bf16 KV | 144 KiB/token logical, plus a 36 MiB allocation step (256-token steps) | about 5.5 GiB |

At 8K tokens, one session holds about 0.15 GiB of KV on gemma and about 1.2 GiB on Qwen. Weights are measured active memory after load. Gemma's exceeds Qwen's despite its smaller nominal size, and we did not decompose it.

**Workloads** are synthetic: an allocator workload (512–1,152-token sessions every 1.9 s, up to 6 resident), an agent workload (up to 8 open sessions with tool-like turns and branches), a realistic chat mix, and long sessions. S0 also used public multi-turn traces [Qin25]. **Co-tenants** are a separate process holding 1–3 GiB in moderate, burst and sustained blocks on a fixed schedule, not real applications.

**Interventions.**
- MLX's `set_cache_limit`, which bounds only the pool of freed buffers. According to the upstream source we audited, it is process-local, settable before model load, and may overshoot by one buffer.
- Five KV policies, all run under a 512 MiB cache limit:

| Policy | KV handling |
|---|---|
| UNB | All KV resident |
| CAP6 | At most 6 resident states; the rest recomputed |
| LRU512 | 512 MiB KV budget; evict and recompute |
| OFF512 | 512 MiB KV budget; hash-verified SSD offload and restore, with recompute fallback |
| OFF-H (Qwen only) | 1 GiB budget derived from headroom arithmetic |

**Events, kept distinct throughout the paper.**
- **Headroom:** total RAM minus wired, anonymous and compressed memory, net of purgeable memory, sampled at 4 Hz. File-backed pages count as available because the OS can reclaim them. This is our own metric, not macOS's pressure level.
- **Guard trip:** observed headroom fell below 4 GiB, and our harness stopped the run.
- **Projected trip (Qwen only, S6):** a pre-registered rule refused the next request because headroom, minus that request's predicted KV growth and a 1,362 MiB prefill reserve, would fall below 4,608 MiB. **Nothing had happened in memory yet.**
Three thresholds recur:

| Threshold | Value | Used for |
|---|---|---|
| Guard | 4,096 MiB of observed headroom | all device studies (stop) |
| Margin | 4,608 MiB of observed headroom | pass criterion in S4–S6 |
| Projection stop line | 5,970 MiB + predicted KV growth | S6 (Qwen) request refusal |

- **Observed OS events:** swap growth and OS pressure level, which also stop a run (swap ≥64 MiB, or pressure at "warn" for >5 s), as does thermal level 3. Swap grew only in the three safety events in §5. **We observed no OS out-of-memory termination** and make no claim about jetsam on macOS.

**Statistics.** Primary comparisons mostly use 3 seeds, with paired block-bootstrap 95% CIs on matched requests (S1: cluster bootstrap over 61 simulated devices; one S2 arm: 2 seeds). Frozen analysis hashes were re-verified before analysis (S2–S6; S0–S1 frozen by commit). The CIs treat seeds as fixed, so between-run variance is largely not captured. Gates are decision rules reported in full, with no multiplicity correction.

---

## 3. Method: a sequential, pre-registered programme

Each study committed a protocol with numbered gates before any data, audited the mechanism, froze parameters calibrated on development seeds, and ran primary seeds fresh. Amendments were dated relative to the data and never changed a gate. **The programme was sequential:** each study was designed after the previous result. For example, the static cache limit first appeared as an exploratory arm in S3 and was confirmed on fresh seeds in S4. Verdicts are reported **as coded**. Where a frozen rule's wording and its intent diverge, we give both readings.

**Table 1. Studies and frozen decisions, as coded.**

| Study | Question | Decision |
|---|---|---|
| S0 | Revisit prediction + KV actions | Prediction GO (modest); controller CONDITIONAL GO |
| S1 | Cost-aware prediction; OS signal | Both NO-GO |
| S2 | Specific pressure detector | Detection GO; reaction NO-GO; recovery NO-GO as coded |
| S3 | Pressure-triggered clearing | NO-GO (never fired) |
| S4 | Fixed cache limit (gemma) | GO; 512 MiB selected |
| S5 | KV control after the bound (gemma) | KV scaling NO-GO; static CONDITIONAL GO; recovery INCONCLUSIVE as coded |
| S6 | Transfer to full attention (Qwen) | Allocator transfer NO-GO as coded; KV scaling CONDITIONAL GO; static and adaptive NO-GO; recovery GO |

---

## 4. Findings

### 4.1 Memory behaviour depends on the model (RQ1)

**KV per token.** The two models differ 9× in measured KV per token (Fig. 1). For Qwen, the measurement matched the model configuration's prediction exactly.

**Live KV under the bound.** With the cache bounded and all KV resident:
- *gemma (S5).* Live KV at the headroom minima was 0.77–0.99 GiB, below our pre-registered 1 GiB threshold for KV to count as material (elsewhere up to 1.67 GiB, with eleven 8K states and no co-tenant). The minima coincided with co-tenants plus prefill transients (1.7 GiB at 2K-token chunks, 3.1 GiB at 32K; observational).
- *Qwen (S6).* UNB and CAP6 held 1.4–2.4 GiB of KV with 3–5 states at their stops, peaking at 2.6 GiB. In 5 of 9 unbounded runs, a projected trip on KV growth alone ended the run, with no co-tenant memory held.

**Consequence.** The KV-scaling gate read NO-GO for gemma and CONDITIONAL GO for Qwen. The verdicts are not on a matched footing: gemma was judged by the observed 4 GiB guard, and Qwen by the stricter projection rule. Under the guard alone, no Qwen run tripped (minimum headroom 4,720 MiB). The models also differ in size, runtime wrapper (mlx-lm vs mlx-vlm), seeds, run length and study date. The reversal is therefore one of KV *relative to a margin*, consistent with the 9× per-token difference, not an isolated effect of attention architecture. The per-token arithmetic is textbook [Shazeer19, Ainslie23, Jiang23, Gemma25].

**Fig. 1.** Logical live KV per state against context length, measured after the first decoded token. Qwen's cache also allocates in 256-token steps of up to 36 MiB (not shown). `submission/figures/fig1_kv_per_state.png`

### 4.2 Allocator-cache and KV-cache pressure (RQ2)

**The allocator pool.** MLX keeps freed buffers in a size-keyed pool; each prefill at a new size added 640–670 MiB, and unguarded the pool reached 10.7 GiB of unused memory. The OS did not reclaim it under a 1–2 GiB co-tenant. Clearing took 4–15 ms per GiB and changed no token, KV state or weight.

**The default allocator stopped every run, with no co-tenant (Fig. 2):**
- gemma (S4): 3/3 seeds ended by observed guard trips within 34 s, with the cache at up to 5.6 GiB;
- Qwen (S6): 3/3 seeds ended by projected trips within 15–38 s, with the cache at 3.0–3.6 GiB.

**The static bound (S4, gemma).**
- *Enforcement.* `set_cache_limit(L)`, set before load, held the cache at L plus at most one buffer, for every limit from 256 MiB to 2 GiB.
- *Guard trips on the allocator workload with real co-tenants:* 0/12 for limits up to 1 GiB, 3/4 at 2 GiB, and 4/4 for the default.
- *Trips.* 0/12 has a Wilson 95% upper bound of 24%.
- *Cost.* Latency was compared on a lower-intensity co-tenant workload that every configuration, including the default (0/3 trips), could survive. On matched requests (n = 281), the 512 MiB limit against the default gave a P95 time to first token (TTFT) ratio of 1.01 [0.90, 1.07] and a throughput ratio of 1.01 [1.00, 1.02], with 0 output mismatches in 6,304 comparisons. This met the pre-registered non-inferiority criterion (ratio ≤ 1.10, CI upper bound ≤ 1.20).
- *Margin.* A 1 GiB limit avoided the guard but missed our stricter 4,608 MiB margin in 2 of 3 seeds, which is one reason we selected 512 MiB.

**On Qwen**, the 512 MiB limit held the cache at 519–822 MiB, within the limit plus one buffer. Whether that run survives is a separate question (§4.5).

SiliconBench reports that unbounded mlx_lm nearly triples its footprint, and mentions the cache limit without testing it [Zhang26SB]; we add the controlled test.

**Fig. 2.** MLX allocator cache over an allocator-workload run, default against a 512 MiB limit, for gemma (left) and Qwen (right). An × marks a stop: an observed guard trip on gemma, projected trips on Qwen (the bounded Qwen run was refused once a co-tenant was held, §4.5). `submission/figures/fig2_allocator_cache.png`

### 4.3 Static versus dynamic management (RQ3)

We group the adaptive designs by whether they acted. Prediction and detector-driven shedding acted and lost. Pressure-triggered clearing and the reactive Qwen policy never triggered, so they are evidence about observability (§4.5), not about adaptive control. The comparison is not tuning-matched: the static limit was selected from five values on development seeds, while the adaptive designs reused frozen detectors, not retuned for Qwen. No controller reading the process's own memory was built.

**Revisit prediction (S0–S1), acted and lost.** On public multi-turn traces (timing only, KV actions simulated), a logistic predictor beat the best baseline (PR-AUC 0.142 vs 0.106), passing its S0 gate, but at 80% recall its precision equalled LRU's (8.5%). A prediction-guided controller improved P95 latency over recompute-based LRU (0.682), but so did a purely reactive one (0.664). Simulated over 61 held-out devices, prediction improved net cost by 0.8–0.9% against a 3% gate; an oracle would have saved 6–34%. The signal exists, but our predictors were too weak to change decisions.

**OS-signal reaction (S1–S2).** MLX memory moves between wired and anonymous pages (about ±1.5 GiB). A budget driven by external memory reacted to a 2 GiB co-tenant within 0.8–1.5 s, but background drift of up to 586 MiB also triggered sheds.

**A specific detector (S2), acted and lost.** A median-filtered external-rise detector had 0 false triggers on held-out traces (95% upper bound 9.8/h) and detected 18/18 co-tenant events (median 2.0 s). Yet a controller shedding KV on it was slower than a fixed budget: P95 ratio 1.35 [1.01, 1.68], with the fixed arm at 2 seeds. Meanwhile, recompute-based LRU drove the MLX cache from 2.5 to 4.2 GiB and caused +806 MiB of swap.

**Pressure-triggered clearing (S3), never triggered.** Clearing the cache when the detector fired tripped the guard in 3/3 seeds, identically to the default: the detector never fired. Periodic and headroom-aware clearing also tripped under 2–3 GiB co-tenants. The static limit, in an exploratory arm, did not trip (0/3).

**Static versus reactive KV policies after the bound.**
- *gemma (S5).* Only OFF512 passed every static criterion (0 trips, margin met in 3/3 seeds, fairness and wait). LRU512 completed but had waits of 75–80 s, and CAP6 tripped. Static was CONDITIONAL GO: OFF512 tripped once in robustness runs (during a 12K-token prefill), and its P95 against UNB, 1.68 [0.58, 2.43], did not show non-inferiority. The pre-registered condition for testing adaptive control was not met.
- *Qwen (S6).* The bounded policies (LRU512, OFF512, OFF-H) lasted 1.5–3× longer than UNB, then were refused at the first 1.5–2 GiB co-tenant block: weights, about 0.6 GiB of KV, the pool and the co-tenant left projected headroom 30–600 MiB short, even for requests adding no KV. Static was NO-GO; matched latency ratios were not estimable (n = 16–18). In a later phase OFF512 completed one seed (26/26) and the chat mix (21/21), where UNB stopped at 255 s holding 1.74 GiB of KV.
- *Reactive Qwen policy (D2R), never triggered.* Unbounded until the S2 detector fired (then capped at 512 MiB), it was refused in 3/3 seeds after 25–70 s, having served 3–7 of 24–27 requests, before any co-tenant memory was held. The detector never switched on. Headroom at the stops was 6,316–6,577 MiB (minimum 5,365–5,703 MiB); no guard trip, no swap.

**Answer to RQ3.** None of the adaptive designs we built beat static configuration. On a full-attention 8B model with a multi-GiB co-tenant, no KV policy made room within our *projected* margin. The effective levers there are admission control (session count and prompt length) and model choice.

**Fig. 3.** Share of requests served per KV policy and seed, gemma (S5) against Qwen (S6), on the agent workload. Stops are guard trips on gemma and projected trips on Qwen. On gemma, LRU512 completes but fails the fairness and wait criteria (not shown). `submission/figures/fig3_policy_survival.png`

### 4.4 Recovery and offload trade-offs (RQ4)

**Restore against recompute (Fig. 4).** Verified cold restore from SSD (the file's pages evicted from the OS cache and checked non-resident) produced bit-identical KV, 82–227× faster than recompute on gemma (1K–16K tokens) and 21–24× on Qwen (1K–4K). In the agent workload, OFF512 against LRU512 gave P95 TTFT ratios of 0.20 [0.05, 0.49] (gemma) and 0.47 [0.32, 0.76] (Qwen). This replicates prior work on a new platform [Gao24, Yu25, Yin24].

**Recompute also costs memory.** Re-prefill is the largest transient allocation. On gemma, CAP6 and LRU512 held less KV than UNB but reached *lower* minimum headroom, and CAP6's one guard trip came during a re-prefill. In S2, recompute-driven allocator growth caused the only swap event in any controller run. Continuation agreement against UNB was 0.915 (CAP6) and 0.919 (LRU512), every mismatch following a recompute, against 1.000 for OFF512. With a single trip and a single swap event, this is an observation, not a measured effect size. It contrasts with datacenter practice, where recompute is the default because it is cheap [vLLMopt].

**Offload costs SSD writes,** scaling with KV per token: 1.2 GiB per 5-minute agent run on gemma, and 3.7 GiB (up to 6.0 GiB) per run of at most 3 minutes on Qwen, which failed our pre-registered 3 GB write criterion. Sustained, the Qwen rate would exceed 70 GiB per hour (an extrapolation). These are application-level bytes; write amplification and flash wear were not measured.

**Restores must be verified.** Each offload records a fingerprint (hash) of the live state and a SHA-256 manifest of its files; restore checks both, restores intact chunks and recomputes the rest. We injected five kinds of damage: a deleted chunk, a truncated chunk, a corrupted delta, a corrupted base and an I/O error. With verification off (the positive control, a corrupted delta), restore loaded the damaged state without error and served wrong KV in every study that tested it (S2 5/5, S5 3/3, S6 3/3, one with changed tokens; S0–S1 controls also produced wrong outputs). With verification on, every injected fault was detected and recovered (S2 35/35, S5 18/18, S6 18/18), and workload restores matched with 0 silent errors. The faults were injected, not observed in normal use. The finding is that the stored arrays carry no integrity check of their own, so corrupted bytes load silently, and verification is a requirement.

**Fig. 4.** Verified cold restore against recompute, log scale. `submission/figures/fig4_restore_vs_recompute.png`

### 4.5 The limits of memory-pressure observability (RQ5)

**Pressure signals see co-tenants, not the process itself.** The designs in S1–S3 and S6 failed for a common reason: external pressure signals are computed from outside the inference process. They detected co-tenants (18/18 events) but by construction discount the process's own growth, which was the largest risk here: allocator growth on both models, and KV growth on Qwen.

This follows from how such detectors are built, so we offer it as a design consequence, not a surprise. We observed it for allocator growth on gemma (S3) and for KV growth on Qwen (S6), where runs stopped before any co-tenant was held. It is it is consistent with Android systems that react to OS signals for *external* pressure [Yu26mz]. Safety against self-inflicted growth must act on the process's own allocations, as a static bound does.

**A projection rule governs every Qwen verdict.**
- *Why.* One Qwen admission can add more than 0.5 GiB of KV and a 1.36 GiB prefill transient between two guard samples, and swap onset had been seen at about 3.1 GiB of headroom (S3).
- *How strict it is.* Its effective stop line is headroom below 5,970 MiB plus the predicted growth. That is about 1.8 GiB stricter than the 4 GiB guard under which the gemma bound was judged, and about 1.3 GiB (the 1,362 MiB reserve) stricter than the 4,608 MiB margin. We recorded this before primary data and did not relax it afterwards.
- *Consequence.* Every early stop in S6 was a projected trip, with 0 guard trips and 0 swap growth; under the guard alone the minimum headroom was 4,720 MiB. All S6 verdicts (KV scaling, static, adaptive, allocator transfer) therefore rest on the projection. The allocator-transfer gate reads NO-GO as coded. Yet the minimum headroom of the bounded Qwen runs on the allocator workload was at least 5,342 MiB, about 1.2 GiB above the guard. Applied post hoc to the S4 gemma records, the same rule also stops gemma's bounded runs in 3/3 seeds.
- *What it means.* That gate cannot distinguish "the bound fails on Qwen" from "the rule is stricter". We conclude that **the bound transfers to Qwen, but its survival there is untested.** The same caution applies to the cross-model KV comparison (§4.1).

The lesson is that safety rules are part of the measurement instrument, and their strictness must be matched across the conditions being compared.

---

## 5. Recommendations, limitations and threats to validity

**Operational recommendations** (validated configurations on our device, not new mechanisms; none needs an adaptive controller): (1) set `set_cache_limit` (512 MiB–1 GiB here) before loading the model; (2) size the KV budget from KV bytes per token and plan admission against weights, KV, the prefill transient and expected co-tenants; (3) back the budget with verified offload rather than recompute, and budget the SSD writes; (4) never restore unverified state; (5) do not rely on OS pressure signals to catch the process's own growth.

**Limitations and threats to validity.**
- **Single device.** One 24 GB fanless laptop. The results are relative to capacity: on 16 GB, Qwen plus a co-tenant would likely not fit at all, and on 36 GB or more our projection rule might never bind. Fanless thermal behaviour and macOS memory accounting may also matter. We controlled for thermal drift but did not remove it.
- **Two unmatched models.** The models differ in attention layout, size, runtime wrapper, seeds, run length, study date and safety rule (guard vs projection). The KV verdict reversal is consistent with the 9× KV-per-token difference but is not an isolated causal effect.
- **One runtime.** MLX 0.32.5 only. The allocator findings rest on the upstream source at that tag, not on an audit of the shipped binary.
- **Projection-based safety, and no observed OS out-of-memory event.** Our stops are guard or projected trips, chosen conservatively so that we never induced swap or termination on purpose. We therefore measured *risk to a margin*, not failure. Mobile studies observe real low-memory kills [Yu26mz].
- **Co-tenants.** Synthetic processes holding 1–3 GiB, not real applications. Larger co-tenants were outside our safety budget. Under real multi-GiB applications, external pressure may dominate, as it does on phones [Yu26mz].
- **Failed controllers.** Our negative results cover the designs we built, all driven by external signals or weak predictors, and two of them never triggered. Better predictors, controllers reading in-process memory, or per-request policies of the kind that succeed elsewhere [Abhyankar24] could change them.
- **Harness.** In-process serving with sequential requests and no batching. We did not test chunked prefill [Agrawal24], although it is the obvious lever on the prefill transient. Qwen restores ran in the same model instance; a later audit found that cross-process restore needs explicit position ids in mlx-vlm 0.8.3, and that no result here is affected.
- **Statistics.** Mostly 3 seeds, so latency CIs are wide (e.g. 1.68 [0.58, 2.43]), and Qwen's matched latency ratios were not estimable. There is no multiplicity correction.
- **Causal attribution.** The cache limit and the KV policies are interventions, compared on fixed seeds and, from S4 on, in balanced run order. Attributions beyond them, such as "co-tenants plus prefill set the gemma minima", are observational.
- **Design.** Pre-registration was internal (committed protocols and analysis hashes), and the programme was sequential: each study was designed after the last, and the cache limit first appeared as an exploratory arm. An earlier cache-aware scheduling result did not replicate on new traces (pooled 0.925×), and we do not rely on it.

**Disclosed events.**
- *Two instrument defects,* both fixed before the next primary run: a tracker crash in an S4 smoke run, and a false alarm in S5 recovery checks (2 of 2,572) caused by a missing version bump.
- *Two budget overruns,* of +0.53 GiB (S5) and +1.24 GiB (S6), over per-study refusal thresholds.
- *Three safety events with swap,* after each of which the guards were tightened: +806 MiB of swap in S2, +2.8 GiB in the S3 audit, and +720 MiB in S3 development with OS pressure at "warn".

---

## 6. Related work

**Closest on-device work.**
- **mzCache** [Yu26mz] evicts and restores weights and KV in chunks when Android apps switch. It is triggered by an OS memory callback, uses swap only (no recompute path), runs on llama.cpp [llamacpp] with two phones and two sub-2B models, and observes real low-memory kills.
- **LLMS** [Yin24] serves LLM contexts as an OS service, with lossy chunk-wise KV compression, pipelined swap and recompute, and a fixed context budget.
- **KVSwap** [Zhang25KV] keeps the full KV on disk and loads predicted groups for long-context decode on a Jetson.

These are mechanism papers. None measures framework allocator pools, compares static against adaptive control, budgets the memory of recompute, or verifies restored state. We ask a complementary question: which risks matter on a unified-memory laptop, and whether adaptive control is needed.

**Measurement studies.**
- On phones: [Laskaridis24, Xiao24m]. On Apple Silicon: [Rajesh25, Yemets26].
- SiliconBench [Zhang26SB] finds that explicit budgets do not guarantee headroom, notes MLX buffer retention, and leaves adaptation untested. We add controlled interventions and controller comparisons.

**KV management in serving.**
- Paging and memory: PagedAttention [Kwon23] and vAttention [Prabhu25].
- Prefix reuse: [Zheng24, Gim24].
- Scheduling: [Yu22, Agrawal24].
- Offload and restore: CachedAttention [Gao24], Pensieve [Yu25], Mooncake [Qin25], LMCache [Cheng25], CacheGen [Liu24CG], HCache [Gao25], FlexGen [Sheng23], InfiniGen [Lee24] and CacheBlend [Yao25].
- Bounded-state restoration [Li26] likewise requires that partially installed state never be treated as valid.

Our restore-versus-recompute result replicates this body of work. We add the memory cost of recompute on unified memory and the need for verification.

**KV size and architecture.**
- Sharing across heads or layers: [Shazeer19, Ainslie23, Brandon24].
- Windows and local/global layers: [Jiang23, Gemma25, Gemma3n].
- Lossy reduction: [Zhang23, Xiao24, Liu24KIVI, Hooper24].

We evaluate only lossless policies.

**Allocators and OS pressure.**
- Caching allocators retain freed memory: [PyTorchMem, Guo24, MLXdocs, MLX3350].
- Apple platforms expose coarse pressure notifications [AppleMemPressure], and mobile OSes terminate non-cooperating apps [AppleJetsam].

**Adaptive serving.**
- Preemption by recompute [vLLMopt], migration [Sun24], token-level preemption [Wu26] and per-request swap choice [Abhyankar24].
- These rely on spare capacity elsewhere or on cheap recompute, and neither holds on a single fanless device.

**Methodology.** We follow pre-registration practice [Nosek18] and guidance on measurement bias [Mytkowicz09], performance reporting [Hoefler15] and artifacts [Collberg16, Pineau21].

---

## 7. Conclusion

On a 24 GB unified-memory laptop running MLX, we set out to build an adaptive memory controller and instead found where the risk lies:
- a self-inflicted allocator pool, which a static limit removes;
- a KV footprint that differed sharply between our two models, consistent with their 9× KV-per-token difference;
- a recovery path where recompute costs memory and unverified restore accepts damaged state.

The adaptive designs we built did not beat static configuration: the predictors were too weak, and the external pressure signals could not see the process's own growth. We report every gate, including a safety rule that decided a verdict, so that others can test where these findings stop holding.

---

## Artifact availability

*[ARTIFACT URL: placeholder, anonymised for review; the project lead decides.]*

The artifact contains the code, protocols, frozen analysis hashes, raw results and generation scripts. Every number, table and figure in this paper regenerates CPU-only from committed data, with the hashes re-verified. Re-running the device experiments needs the device, AC power and the safety guards, and is not part of the artifact check.

## Use of AI tools

*[AI-USE DISCLOSURE: required by the venue. A draft is in `paper/submission/AI_USE_DISCLOSURE_DRAFT.md`; the project lead must review and finalise it.]*

## References

See `paper/paper_a_refs.bib`.
