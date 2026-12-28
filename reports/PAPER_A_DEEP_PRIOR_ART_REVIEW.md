# Paper A: Deep Prior-Art Review

**Date:** 2026-12-26. **For:** the v0.3 revision of Paper A.

**Purpose:**
- Check the novelty of each Paper A claim against the full text of the closest prior work.
- Revise or remove any contribution that prior work already establishes.

---

## 0. Method and what was read

| Work | Source read | Depth | Gaps |
|---|---|---|---|
| **mzCache** [Yu26mz] | arXiv HTML v1, 2609.01338 | Full body text, §1–§7 | Reference list skimmed. Figure and table images not visible, so per-point values in Figs. 9 and 11–14 are not known |
| **LLMS** [Yin24] | arXiv HTML v1, 2403.11805 | Full body text, §1–§7 | Reference list not read in full. Only v1 exists ("Technical Report"), and no later venue is listed on arXiv |
| **KVSwap** [Zhang25KV] | arXiv HTML v2, 2511.11907 | Verbatim through §8 (about 80K of 120K characters) | Tail seen only as a summary: rest of §8, §9 and Appendices A–B. Items from the tail are marked *[tail]* |
| **SiliconBench** [Zhang26SB] | arXiv HTML v1, 2609.19169 | Main body §1–§9 verbatim | Appendices A and C–H seen only as a summary |

The four papers were read for this review. Every other reference was assessed earlier from abstracts or summaries (`docs/PAPER_A_RELATED_WORK.md`), and §6 marks them as such.

**Venue status, corrected:**
- **mzCache:** MobiCom '26. The arXiv comment and the HTML header carry an ACM DOI, 10.1145/3795866.3844495. The ACM DL entry itself was not checked.
- **LLMS:** an arXiv technical report only.
- **KVSwap:** arXiv only. **MobiSys 2026 is not stated** in any text read. The earlier note "reported as MobiSys 2026" is unverified and must not appear in the paper.
- **SiliconBench:** arXiv only.

---

## 1. mzCache: on-device LLM memory management under multitasking

**Problem.** On Android phones the OS reclaims an idle LLM's memory when the user switches apps:
- file-backed weight pages are dropped;
- anonymous KV pages go to zRAM or flash swap;
- under persistent pressure, the Low-Memory Killer (LMK) kills the process.

Time to first token (TTFT) then rises 18–20× with flash swap and 5–6× with zRAM. zRAM barely compresses KV: 0.19–1.19% with lz4 and 8.04–9.30% with zstd (Table 2). Page-locked GPU buffers cannot be paged at all.

**Architecture.**
- A user-space system on llama.cpp: 6k lines of C/C++ plus an OpenCL attention kernel, deployed as an Android app.
- Interfaces: `evict(size)` while idle, and `restore_generate()`, which overlaps restoration with prefill.
- No kernel changes.

**Mechanism.**
- *What is evicted.* Both weights, layer by layer to storage, and KV, in 256-token chunks to an in-memory compressed stack or to storage. Eviction goes through four stages (KVonly, KVandW, Wonly, CompKV).
- *Order.* Layers are evicted from the back and restored from the front.
- *No recompute path.* Recompute is only the baseline it beats.
- *Trigger.* Android's `onTrimMemory` callback, with a fixed eviction amount per callback (15 or 25 percentage points). System-level PSI/vmpressure is proposed but not implemented (§7).

**Models and hardware.**
- Models: Qwen3-0.6B and EXAONE-4.0-1.2B, both dense transformers. A motivation table also lists Gemma2-2B, Llama3.2-1B and Qwen3-1.7B.
- Hardware: Galaxy S25+ and OnePlus 12, both 12 GB LPDDR5X with UFS 4.0.

**Workloads and metrics.**
- *Workloads.* An 8-token follow-up query over 8K–32K tokens of context, with 0/25/50/75% of memory remaining. TriviaQA for F1. A real-app test: 10 rounds over about 45 min, cycling through 10 popular apps.
- *Metrics.* TTFT and its breakdown, CPU and GPU memory, power and energy, F1, and LMK kill counts.

**Reported results.**
- 2.1–5.5× faster TTFT than the authors' own Partial Offload baseline.
- 2.5–3.0× (S25+) and 9.2–25.9× (OnePlus 12) faster than OS paging at full eviction.
- **In the real-app test, OS paging was killed by LMK in every round.** mzCache survived all 10 rounds at a 25-point eviction step, but was killed in 4/10 rounds at 15 points.

**Stated limitations.**
- It cannot prevent LMK kills, and when and how much to evict is left open.
- Thermal throttling shifts the balance.
- Single context only; dense models only; two phones; an estimated zRAM footprint.

**Relationship to Paper A.**
- *Closest problem statement:* an LLM sharing unified memory with other apps. The mechanisms and the platform differ.
- *Co-tenant pressure.* mzCache's pressure comes from **external** apps, and it reacts to an OS signal. In Paper A the dominant risk under our co-tenants (1–3 GiB synthetic) was **self-inflicted**: allocator growth on both models, plus KV growth on Qwen.
- *Observed kills.* mzCache observes **real OS kills (LMK)**. Paper A observes none, and its stops are guard or projection trips. A reviewer will contrast these directly. Our co-tenants are smaller and synthetic, and a 24 GB laptop differs from a 12 GB phone.
- *Signals.* mzCache shows that an OS pressure callback is useful for **external** pressure. This is consistent with our P4-D2 result: a specific external detector found 18/18 co-tenant events. Our blindness claim must stay restricted to **self-inflicted** growth.

**Items checked against the full text, and whether mzCache covers them:**

| Item | mzCache |
|---|---|
| Allocator caching pools | No |
| Static cap vs adaptive controller | No: fixed memory-remaining levels, and runtime adaptation left as future work |
| Recompute transient peaks as a safety cost | No: no recompute path |
| Pressure-signal blindness to in-process growth | No |
| Per-restore correctness verification | No: idempotent compression is asserted, and F1 checked |
| Attention architecture vs KV bytes per token | Partly: KV sizes differ, but attention types are not discussed |
| Apple Silicon or MLX | No |

**Overlap.** High at the level of *motivation*, and low at the level of *claims*. Our related-work text should describe it accurately: it evicts and restores both weights and KV, swap only, triggered by `onTrimMemory`, on Android with llama.cpp. It should also acknowledge that mzCache observes real LMK kills, whereas we do not.

---

## 2. LLMS: LLM as a system service on mobile devices

**Problem.**
- *Stateful contexts.* LLM contexts, mainly KV, must persist across invocations. One Llama2-7B context at 4K tokens is over 2 GB.
- *Recompute cost.* Rebuilding that context costs 22.92 s on a phone.
- *Goal.* Minimise context-switch latency under a tight memory budget.

**Architecture.**
- An OS-level LLM service, run as a separate process behind socket IPC, with an Android-Service-like API.
- Each context is split into swappable KV chunks of 16 tokens and resident text.
- Prototype: 3.5k lines, on Transformers (Jetson) and mllm (phone).

**Mechanism.**
- *Compression.* Chunk-wise lossy KV compression at {8, 4, 2} bits, ranked by attention-based information density at a global 50% ratio.
- *Restore.* A swap-recompute pipeline that overlaps next-layer I/O with recompute, planned by a linear program.
- *Swap-out.* Ahead-of-time swap-out when each call returns.
- *Eviction.* LCTRU, which evicts chunks that tolerate compression least, by recency.
- *Budget.* A fixed 1, 2 or 3 GB. The paper does not say how memory pressure is detected.

**Models and hardware.**
- Models: Llama2-7B and OPT-6.7B, with 4-bit weights and 8-bit KV.
- Hardware: Jetson Orin NX, Jetson TX2 and a Xiaomi 14, all 8 GB.

**Workloads and metrics.**
- *Workloads.* 72-hour synthetic Poisson traces with random, Markov and Gaussian switching. The paper notes that no public trace exists.
- *Metrics.* Context-switch latency, the maximum number of active contexts within a latency bound, and accuracy (WikiText-2 perplexity, plus an unspecified dataset average).

**Reported results.**
- Context switches are up to two orders of magnitude faster than LMK.
- Up to 20× faster than a vLLM-style swap baseline (9.7× on average).
- 1.99–4.16× more active contexts within a latency bound.

**Stated limitations.** There is no limitations section. The traces are synthetic.

**Relationship to Paper A.**
- Shared ground: keeping KV for many sessions on a memory-constrained device, with swap versus recompute.
- LLMS uses recompute as a pipelined *partner* to I/O, and does not budget the memory recompute needs.
- **It does not measure** allocator pools, static-versus-adaptive control, recompute memory peaks, pressure-signal blindness or restore verification.
- Its compression is lossy, whereas we evaluate only lossless policies.
- It uses no GQA model, and Apple Silicon is not evaluated.

**Overlap.** Moderate on the problem, low on our specific claims. Our "verified offload beats recompute" result is consistent with the LLMS motivation (22.92 s to recompute versus a cheap swap) and must stay a **replication**.

---

## 3. KVSwap: disk-aware KV offloading for long-context on-device inference

**Problem.** Long-context inference on unified-memory edge devices hits a memory wall:
- Qwen3-4B at 16K tokens and batch 4 needs 9 GiB of KV.
- GPU-to-CPU offload does not fit unified memory, and disk bandwidth is low.

**Architecture and mechanism.** A PyTorch framework with an offline tuning step and a serving runtime:
- *Placement.* The full KV is kept on disk. A low-rank compressed K cache stays in RAM and is used only to *predict* which KV groups matter.
- *Loading.* Predicted groups are preloaded per layer, overlapped with compute, through a FIFO reuse buffer (75–81% reuse) and a rolling buffer.
- *Lossy selection.* Attention reads only the selected groups.
- *Tuning.* The offline solver tunes group size, compression ratio, group count and buffer size within a static budget.

**Models and hardware.**
- Models: LLaMA-3.1-8B, LLaMA-3.2-3B, Qwen3 at 4B, 8B and 14B, Qwen2.5-VL at 3B and 7B, and InternVL3-14B. All are GQA; KV bytes per token are not tabulated.
- Hardware: Jetson Orin AGX with 64 GB, NVMe at 1.8 GB/s and eMMC at 250 MB/s, on Linux, CUDA and PyTorch.

**Workloads and metrics.**
- *Workloads.* LongBench, NIAH and RULER from 4K to 32K tokens; multi-hop QA for the reasoning models; MLVU video.
- *Metrics.* Accuracy loss against full KV, decode throughput, and KV memory.

**Reported results.**
- Up to 1.8× (NVMe) and 4.1× (eMMC) the throughput of the strongest baseline at 32K tokens under a tight budget.
- Accuracy loss within 4.4% (RULER) and 1.1% (LongBench) in the main setting, and up to 10% for reasoning models in the tight variant.

**Limitations.**
- eMMC saturates at larger batches.
- The design targets decode, not prefill.
- One platform only.
- **Storage write volume and flash endurance are not discussed** in the text read.

**Relationship to Paper A.**
- *Disk-backed KV is viable on-device.* KVSwap shows this for long-context decode, with lossy group selection. Our verified SSD offload is lossless whole-state persistence across sessions, so the regimes differ.
- *Not measured.* KVSwap does not measure allocator pools, controllers, recompute transients, co-tenants, pressure signals or restore verification.
- *Write volume.* Our per-run SSD write measurements (up to 6.0 GiB per short Qwen run) are a small, concrete addition that KVSwap does not report.

**Overlap.** Low.

---

## 4. SiliconBench: LLM serving on unified-memory desktops

**Scope.** Nine Apple Silicon serving stacks, including mlx_lm, vllm-mlx, sglang (MLX backend), omlx, llama.cpp and Ollama:
- *Main track:* one 64 GB M5 Pro on macOS 26.6.
- *Models:* Qwen3-0.6B, plus larger 4-bit and 8-bit models and Gemma-4-E4B.
- *Measures:* speed, peak system memory and fidelity.

**Memory findings.**
- *Explicit caps.* "Explicit memory budgets do not guarantee memory headroom." Two capped stacks complete every request while approaching physical RAM.
- *Unbounded MLX.* Unbounded mlx_lm "nearly triples its chat footprint for a 7% throughput gain".
- *Page compression.* On a 32 GB M1 Pro, mlx_lm triggers macOS page compression of active KV pages, which takes 2.5× the wall time, "with no error signal".
- *Allocator caches, as background.* §3.2 says MLX "may retain unused buffers for reuse", and that "periodic clear_cache calls or a separate allocator-cache limit can reduce this retention". **No experiment tests the cache limit**, and the overruns are not attributed to the allocator.
- *Adaptation not evaluated.* "Adaptation to changing foreground memory demand was not evaluated." No co-tenant experiments are run.
- *No OS kills reported.* Swap and jetsam are not reported. "Crashed" entries are harness outcomes.
- *KV architectures.* Gemma 4's KV sharing is described qualitatively, with no bytes-per-token figures.

**Relationship to Paper A.** SiliconBench is the most direct published corroboration on Apple Silicon:
- unbounded MLX memory growth is real and costly;
- budgets do not equal headroom.

It also **pre-empts the qualitative statement** that MLX retains freed buffers and that a cache limit can reduce the retention. Paper A's addition is the **interventional** test that SiliconBench lacks: limits from 256 MiB to 2 GiB under real co-tenants, with guard outcomes, latency and output equivalence. Paper A also tests adaptive alternatives against that static bound.

**Overlap.** Moderate on the qualitative allocator message, low on the experiments.

---

## 5. Claim-by-claim comparison matrix

Legend:
- **Est.**: prior work establishes the claim.
- **Part.**: prior work states it qualitatively or partly.
- **No**: not addressed in the text read.

| # | Paper A claim (v0.2) | mzCache | LLMS | KVSwap | SiliconBench | Other prior work | Verdict for v0.3 |
|---|---|---|---|---|---|---|---|
| A1 | Framework allocators retain freed memory that the OS does not see as free | No | No | No | **Part.** (§3.2, background) | **Est.** [PyTorchMem, MLXdocs, MLX3350] | **Not a contribution.** Cite as known |
| A2 | Quantified: the MLX pool reaches 3.0–5.6 GiB in 15–38 s with no co-tenant, and is the dominant self-inflicted risk in our workloads | No | No | No | Part. (unbounded mlx_lm about 3× footprint) | No | **Keep, scoped:** a measurement on one device and two models |
| A3 | A static `set_cache_limit` ≤ 1 GiB removes every guard trip under co-tenants of up to 2 GiB at no measurable cost (gemma) | No | No | No | No (mentioned as possible, not tested) | No | **Keep:** an interventional confirmation of a documented knob. Frame as a validated configuration, not a mechanism |
| A4 | Adaptive designs (revisit prediction, OS-signal reaction, a specific detector, pressure-triggered clearing) did not beat static configuration | No (adaptation is future work) | No | No (offline tuning only) | No ("not evaluated") | InferCept shows adaptivity can win in other regimes | **Keep, scoped:** a negative result for *these* designs on *this* platform |
| A5 | External-pressure detectors are blind to self-inflicted growth | No (uses `onTrimMemory` for external pressure) | No | No | No | No | **Keep, reworded:** a design observation that follows from how such detectors are built, shown empirically for allocator and KV growth. Do not present it as surprising. State that external signals *do* detect co-tenants (18/18), consistent with mzCache |
| A6 | Verified SSD restore is 21–227× faster than recompute | No (no recompute path; vs paging) | **Part.** (22.92 s recompute motivates swap) | Part. (disk-backed KV viable) | No | **Est.** [Gao24, Yu25, Gao25, Cheng25] | **Replication.** Say so |
| A7 | Recompute lowers headroom minima through re-prefill transients | No | No (recompute memory not budgeted) | No | No | No | **Keep** as an observation. The evidence is modest: one gemma guard trip inside a re-prefill, lower minima for CAP6/LRU512, and one swap event in P4-D2 |
| A8 | The verdict on a KV policy reverses with attention architecture (16 vs 144 KiB/token) on the same device | Part. (different KV sizes, not discussed) | No | No | Part. (KV sharing described qualitatively) | The arithmetic is textbook [Shazeer19, Ainslie23, Jiang23, Gemma25] | **Keep, modest:** an operational consequence of known arithmetic, not a discovery |
| A9 | Unverified restore serves silently wrong state; verification with recompute fallback recovers all injected faults | No | No (exactness asserted) | No | No | Part. [Li26 commit rule; Gao24 positional validity] | **Downgrade to a requirement.** The faults were *injected*, and the positive control covered a corrupted delta. The finding is that the restore path raises no error on damaged state, not that corruption occurs naturally |
| A10 | Offload costs SSD writes that scale with KV (gemma 1.2 GiB per 5 min; Qwen up to 6.0 GiB per short run) | No | No | No (not discussed) | No | No | **Keep** as a small quantified cost |
| A11 | Safety rules are part of the measurement instrument (Δ5 decided a verdict) | n/a | n/a | n/a | n/a | General methodology [Mytkowicz09] | **Keep** as a methodological lesson |
| A12 | Pre-registered gate history with negative results | No | No | No | No (no run-to-run variance) | Methodology [Nosek18] | **Keep:** distinctive, but a reviewer may weigh it lightly |
| A13 | No observed OS out-of-memory event; risk measured by guard and projection | mzCache observes real LMK kills | n/a | n/a | No kills reported | — | **Must be explicit.** It is a limitation relative to mzCache |

---

## 6. Other close references

Earlier assessments were based on abstracts and summaries, not re-read in full this sprint:

| Reference | Relation | Overlap |
|---|---|---|
| [MLX3350] MLX issue on pool growth | Practitioner report of the same phenomenon; the maintainer's concern was performance | Establishes A1 qualitatively |
| [PyTorchMem] | Documents caching-allocator retention and reclamation thresholds on CUDA | Establishes A1 for CUDA |
| [vLLMopt] | vLLM V1 preempts by recompute by default | Background for the A7 contrast: a datacenter default, not a contradiction |
| [Abhyankar24] InferCept | Adaptive per-request discard, preserve or swap | A counterexample showing adaptivity can win elsewhere; scopes A4 |
| [Rajesh25] | Apple Silicon runtime comparison on an M2 Ultra with 192 GB | Measurement study; no memory control |
| [Laskaridis24], [Xiao24m] | On-device measurement on phones | Measurement studies; no memory control |

---

## 7. Revised contribution set for v0.3

**Removed or demoted:**
- **"Causal decomposition"** becomes an "interventional characterisation". The interventions are real (the cache limit, the KV policies), but "decomposition of memory risk" overstates what two models on one device can show.
- **Allocator retention** (A1) is stated as known, with SiliconBench added to the citations.
- **Restore beats recompute** (A6) is stated as a replication.
- **Verification** (A9) moves from a discovery to a *requirement backed by a fault-injection positive control*.
- **Architecture reversal** (A8) is stated as an operational consequence of known arithmetic.

**Remaining defensible contributions:**
1. **An interventional comparison of static and adaptive memory management on a unified-memory laptop,** with negative results for four adaptive designs and a validated static configuration. Neither the mechanism papers nor the benchmarks test this (A2–A4, A12).
2. **Observability limits,** with evidence for both allocator and KV growth: pressure signals see co-tenants but not the inference process's own growth (A5). Projection-based safety rules then become part of the measurement instrument (A11).
3. **Recovery and offload trade-offs on unified memory:** recompute is slower and lowers headroom minima, and offload costs SSD writes that scale with KV bytes per token (A7, A10).

**Is this enough for EuroMLSys?**
- *Scope fit.* EuroMLSys 2027 lists "benchmarking, workload characterisation, traces and reproducibility" as a topic.
- *Fit with the literature.* The remaining contributions are characterisation and negative results, with no new mechanism. The closest papers are mechanism papers (mzCache, LLMS, KVSwap) and a benchmark (SiliconBench), and none overlaps our experimental claims.
- *Weaknesses.* Single device, two models, synthetic co-tenants and no observed OS kills.
- *Assessment.* The contribution is **plausible but not strong** for a workshop paper. It is **not sufficient** for a main-track systems venue.
- *Most likely rejection.* "Set a documented cache limit" is engineering advice, and the rest is single-device.
- *Best defence.* Lead with the static-versus-adaptive negative result and the observability argument, not with the allocator knob.
