# Paper-readiness assessment: P0–P4-D5

> **Historical (superseded 2026-12-25 by `reports/P4_PAPER_READINESS.md`, after P4-D6).** The text below is unchanged apart from dated update notes.

**Date:** 2026-12-25. **Inputs:** decisions D1–D21 (`docs/RESEARCH_DECISIONS.md`), every phase report in `reports/`, `docs/P4_ROADMAP.md`, `docs/RELATED_WORK.md`, and an audit of the repository (tests, figures, tracked files). No new experiment was run for this assessment.

**What this document is.** An assessment, not a decision. It proposes which paper the evidence supports, what can and cannot be claimed, and what is missing. The go-ahead (a D22) is the user's.

## 1. Bottom line

| Candidate | Readiness | Summary |
|---|---|---|
| **A. Empirical systems study:** where on-device memory risk comes from in multi-session LLM serving on Apple Silicon, and why static bounds beat adaptive controllers (P4-B → P4-D5) | **CONDITIONAL GO**: start drafting now | Strong, pre-registered, replicated evidence for a clear storyline with honest negative results. Before submission it needs a second model with full-attention KV, a systems related-work review, figures and a clean artifact (§5). |
| **B. Memory-layer study:** fidelity, lifecycle and cache-aware memory organisation (P2–P3) | **NO-GO** as a separate paper now | Most held-out gates ended NO-GO or mixed. Any accuracy claim on LongMemEval rests on a local judge that has never been checked against human labels. The latency findings can be reused as motivation for A. |

**Recommendation:** write paper A as an empirical study with negative results, scoped to one model and one Mac. Run the single replication on a full-attention model (B1) before choosing a full-paper or workshop venue. It is the result most likely to change the paper's main message.

## 2. What P0–P4-D5 amounts to

The programme set out to build a resource-aware adaptive memory controller (`docs/EXPERIMENT_PLAN.md`). Across 21 gated decisions, each proposed adaptive component either failed its frozen gate or proved unnecessary. The static mechanisms under it held up. Three arcs:

1. **Memory layer (P0–P3-K, D1–D4).**
   - Prefix reuse is a large, predictable latency lever: TTFT ≈ 1.20 s + 0.728 ms per uncached token (P2-C).
   - A stable layout cut session latency by 58% (P3-A).
   - Adaptive context selection (P3-C), semantic deletion (P3-L G-L1) and P3-K overall were NO-GO. What did pass: `append` updates, the temporal resolver and the memory-augmented document query (+52 pp).
2. **Multi-session prompt-cache contention (P4-A → P4-C1-V, D5–D15).**
   - A record-LRU capacity model at the runtime-reported 1,792 MiB predicted residency exactly: 643/643, 864/864, 640/640 and 704/704 requests.
   - The capacity cliff reproduced.
   - Cache-aware scheduling gave large per-trace gains, but the pooled P95 GO (0.57, 0.64) did **not** replicate on new traces (0.925).
3. **KV and allocator control in MLX (P4-D0 → P4-D5, D16–D21).**
   - Revisit prediction, OS-signal reaction and pressure-triggered clearing were all NO-GO as controller components.
   - The real self-inflicted risk was MLX's freed-buffer pool, not KV.
   - A static `set_cache_limit(512 MiB)` removed it at no measured cost.
   - With that bound, live KV for gemma-4-E4B stayed small, and a static 512 MiB budget with verified offload was enough.

Arc 3 is the most coherent and best-evidenced result. Arc 2 supplies the multi-session setting and the capacity model. Arc 1 supplies the motivation.

## 3. Candidate paper A: claims against evidence

Strength:
- **strong:** pre-registered, frozen gate passed, and replicated across phases or seeds;
- **moderate:** pre-registered but narrow, or with wide intervals;
- **descriptive:** exploratory or post hoc.

| # | Claim (scoped to gemma-4-E4B 4-bit, MLX 0.32.5, MacBook Air M5 24 GB) | Evidence | Strength |
|---|---|---|---|
| C1 | MLX's default allocator keeps freed buffers in a pool, about 650 MB more per prefill of a new size. The OS does not reclaim the pool, and it is the dominant self-inflicted memory risk: 6.7–10.7 GB unused; the default breached the 4 GiB headroom guard in 4/4 runs within 34 s with no co-tenant | P4-D3 K4, Phase C/D; P4-D4 Phase E | strong |
| C2 | A static `set_cache_limit(L)` with L ≤ 1 GiB, set before load, removes that risk: 0/12 trips under real co-tenants, against 3/4 at 2 GiB. It has no measurable latency or throughput cost (matched P95 1.01, throughput 1.01) and changes no token, KV state or weight (4,701 token pairs, 1,928 KV checks) | P4-D4 (D20) | strong |
| C3 | Adaptive alternatives did not beat static policies, each by its frozen gate: revisit prediction (no decision value, D17), OS-signal reaction (not specific, D17; no gain over a fixed budget, D18), pressure-triggered clearing (never fires on self-inflicted growth, D19), adaptive KV control (entry condition never met, D21) | P4-D0 → P4-D5 | strong as a negative result **for the controllers tested** |
| C4 | With the allocator bounded, live KV is 20 MiB + 16 KiB per token per state and stayed ≤ 0.99 GB at every headroom minimum. Guard trips were driven by co-tenants plus prefill transients of 1.7–3.1 GB | P4-D5 A/B/C/E | moderate; **architecture-specific** (§4.1) |
| C5 | A verified SSD restore is 65–230× faster than recompute, and bit-identical. Recompute-based eviction is *worse* for memory than no eviction, because re-prefill brings the largest transient. A static 512 MiB budget with verified offload was the only policy safe in 3/3 seeds | P4-C, P4-C1, P4-D0, P4-D5 | strong (speed, safety); moderate (latency: P95 against keep-everything-resident 1.68, 95% CI [0.58, 2.43]) |
| C6 | Restoring without verification serves silently wrong state in every phase that tested it. Hash-verified restore with recompute fallback detected and recovered every injected fault: 4/4, 28/28, 35/35 and 18/18 recovered; the unverified controls gave 10–12, 5/5 and 3/3 wrong outputs | P4-D0, D1, D2, D5 | strong |
| C7 | Prompt-cache residency across sessions is predictable from a record-LRU model at the runtime-reported store size, with a sharp cliff (8K round-robin: N = 4 resident, N ≥ 5 lost). Cache-aware scheduling helps past the cliff, but its pooled tail gain is trace-dependent | P4-B, P4-B-V, P4-C, P4-C1, P4-C1-V | strong (model); moderate (scheduling, partly non-replicated) |
| C8 | Measurement pitfalls on a fanless unified-memory laptop:<br>• "available" memory does not warn of swap onset;<br>• footprint noise of ±1.5 GB as our own MLX memory moves between wired and anonymous pages;<br>• +39% service time over 17 min under sustained load;<br>• a slow first run in each session;<br>• a streamed-TTFT artifact | P3-R, P4-A, P4-D2, P4-D3, P4-D4, P4-D5, P2-C | moderate to descriptive; useful as a methodology section |

**Cannot be claimed:**
- anything beyond this model, runtime version and machine;
- that KV never matters on-device (§4.1);
- that *no* adaptive controller could help (only those tested failed);
- LM Studio's server behaviour under the cache limit: P4-D0 onward used an in-process MLX harness with the engine's libraries, not the server;
- a forecasting predictor (P4-C1-V Yf precision 0.19);
- permanent or semantic deletion (P2, P3-L).

**Proposed storyline:** "We set out to build an adaptive memory controller for an on-device personal LLM, and found that the risk lies elsewhere." Six beats:
1. the setting and workloads (arc 2);
2. the controllers that failed, and why (C3);
3. the allocator finding (C1);
4. the static fix (C2);
5. what remains once it is in place (C4, C5);
6. why verification is not optional (C6), then the methodology lessons (C8).

The pre-registered gate history is itself part of the contribution, and an unusual one in systems work.

## 4. Readiness by criterion

### 4.1 Generalisation: the main weakness
- **One model.** gemma-4-E4B owns KV in only 24 of its 42 layers, and 20 of those use a 512-token sliding window, which is why its KV is so small. Computed from its `config.json` (not measured), the second model already on this Mac, Qwen3-VL-8B (36 layers, 8 KV heads, head dim 128, no sliding window), needs about **144 KiB per token, 9× more**. One 8K state would be about 1.1 GiB, so C4's conclusion could plausibly reverse. C1 and C2 concern the allocator, not the architecture, and are likely to hold, but that is untested.
- **One device.** The Mac mini cross-device work was deferred from P2-F onward and never run.
- **One runtime version.** C7 depends on LM Studio's MLX engine internals (`mlx-llm` 1.16.0); C1 and C2 depend on MLX 0.32.5 allocator semantics, which were audited at source level (a strength).

### 4.2 Statistical evidence
- **Strengths:**
  - every primary result came from frozen gates, with paired block-bootstrap CIs and a fixed seed;
  - held-out data was used once;
  - safety and correctness counts are large (thousands of token and KV checks).
- **Weaknesses:**
  - primary comparisons use 3 seeds, so latency intervals are wide (e.g. C5's [0.58, 2.43]);
  - the run-order effect made P4-D5's latency comparison mostly noise;
  - across P4 there are on the order of a hundred gates with no correction for multiplicity. Present it as a decision-oriented programme in which every gate is reported, not as a family of significance tests.

### 4.3 Process integrity: a strength, with things to disclose
- **For:**
  - pre-registration commits precede the data in every phase;
  - every amendment is dated relative to the data it followed;
  - the frozen code was hash-checked before each analysis;
  - no gate was changed after results;
  - negative results were kept.
- **To disclose in the paper:**
  - the programme was **sequential and adaptive**: each brief was written after the previous result. C2's static limit began as an exploratory arm in P4-D3 and was then confirmed in P4-D4 on fresh seeds under pre-registration. That is a strength if stated plainly;
  - outcomes not covered by the rules, or decided by lenient rules (P3-R → D1; P4-D1's overall CONDITIONAL GO);
  - instrument defects (P4-D5 R3 version bump; P3-K I1 matcher);
  - budget overruns (P4-D1 writes +1.8%; P4-D5 Phase E +0.53 GB);
  - safety events (P4-D2 +806 MB swap; P4-D3 audit +2.8 GB swap). All are already recorded in the decisions.

### 4.4 Related work and novelty: not yet assessed
`docs/RELATED_WORK.md` covers memory-agent work (Mem0, MemCon, Memory-R1, LongMemEval) and has no entries on:
- KV-cache serving and memory management (paged KV allocation, prefix caching, KV offload to host or SSD, multi-tier KV stores);
- on-device or Apple-Silicon inference;
- allocator behaviour in ML frameworks.

C1, C2 and C5 may overlap with known engineering practice (cache limits, offload), so **novelty is currently unverified**. Without that review, the paper cannot state its contribution. The likely defensible novelty is the *combination*:
- a pre-registered, end-to-end causal account on a real unified-memory device;
- negative results for adaptive control;
- verified-recovery correctness.

That needs checking.

### 4.5 Artifacts and reproducibility

| Item | State |
|---|---|
| Tests | 462 pass (`pytest -q`, 30 s) |
| Protocols, frozen hashes, raw JSONL | Present for every phase |
| Figures | Only for P3-C to P4-C1-V (`reports/figures/`); **none for P4-D0–P4-D5**, the core of paper A |
| Results size | 2.7 GB; a curated subset is needed for release |
| Licence | **No LICENSE file** |
| Third-party data | LongMemEval (MIT, per its README), Mooncake traces (Apache-2.0), SciFact (check its licence before redistribution) |
| Hardware-specific setup | The engine-Python path and the LM Studio backend version are machine-specific; reproduction needs a documented environment recipe |

### 4.6 Privacy: one issue
- **The issue:** 9 tracked files from P0–P2 (`results/p0/environment.json`, `results/p1/unit_tests.txt`, and P2-A/P2-E console logs) contain the real home-directory path. Git history keeps them, so a public artifact must be a **fresh, scrubbed snapshot**, not a push of this history.
- **Otherwise clean:**
  - serial numbers are already `[REDACTED]`;
  - UUID-like strings in `datasets/p3r` are LongMemEval question IDs;
  - the test fixtures use dummy paths;
  - all data is synthetic or public.

## 5. What is needed

**Blocking for any submission:**

| # | Item | Why | Effort (estimate) |
|---|---|---|---|
| B1 | **Second model with full-attention KV** (Qwen3-VL-8B, already on the device): repeat P4-D5 Phase B scaling and a reduced Phase C (UNB against OFF512, 2–3 seeds), plus P4-D4's W1 default-vs-C512 check | Decides whether C4 is a finding or an artifact of the architecture, and whether C1/C2 transfer. Must be pre-registered; a reversal is a legitimate and publishable outcome | 1–2 sessions on device, inside the existing safety rules |
| B2 | Systems related-work review (§4.4) and a novelty statement | The contribution cannot be stated without it | 1–2 days of reading |
| B3 | Claims-to-evidence table frozen from raw results by script, plus figures for C1–C6 | No P4-D figures exist; the paper needs numbers that regenerate from raw data | about 1 day |
| B4 | Release artifact: scrubbed snapshot, LICENSE, licence notes for the data, curated results subset, environment recipe | Reproducibility and privacy (§4.5, §4.6) | about half a day |

**Strengthening (venue-dependent):**
- **S1:** a second device or a smaller-memory configuration (the deferred Mac mini).
- **S2:** confirm C1/C2 in the LM Studio server path, not only the in-process harness.
- **S3:** close OFF512's one long-context trip with static means: smaller prefill chunks, last-position-only logits, or deferring long prompts under a co-tenant (the engineering follow-ups D21 named). This would make "static is enough" a cleaner claim.
- **S4:** more seeds, or longer counterbalanced runs, for the latency claims (C5).

**Paper B would additionally need:**
- human labels for the LongMemEval judge (the templates exist but are unlabelled);
- a new held-out split for the open failures F6–F8;
- a positive result against the fixed baselines.

Not recommended now.

## 6. Proposed next steps (for the user's decision)

> **Update (2026-12-25, D22):** step 1 decided (paper A). B1 is pre-registered as P4-D6 (`docs/P4D6_PROTOCOL.md`); not yet run.
>
> **Update (2026-12-25, D23):** B1 has been run as P4-D6 (`reports/P4D6_final_decision.md`). C4 reverses on Qwen3-VL-8B, and C1/C2 survival is untested there because of the Δ5 confound; C6 replicates. This assessment is kept as written. It is superseded by `reports/P4_PAPER_READINESS.md`, which covers P4-D0 through P4-D6.
1. **Decide on paper A's scope** (this assessment recommends it) and record it as D22.
2. **Pre-register and run B1.** It is the only on-device step, and the most likely to change the paper's headline.
3. In parallel, off device: B2, then B3 and an outline, then B4.
4. **Choose the venue after B1:**
   - if C1–C6 hold on the second model, a full empirical-systems paper is plausible;
   - if C4 reverses, the paper becomes "the allocator bound is necessary everywhere, and KV management matters once per-token KV is large". That is a stronger systems story, and it may reopen a *static* KV-budget study. It would not reopen adaptive control, which D21 closed.

Not authorized by this assessment: any experiment, new controllers, RL, cross-device runs, or pushing any repository.
