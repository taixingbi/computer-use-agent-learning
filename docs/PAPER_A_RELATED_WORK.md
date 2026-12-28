<!-- Imported 2026-12-25 from the B2 review. Author's spot-checks after import:
  - MLX issue #3350 confirmed to exist (title, date and content match), via a mirror. The maintainer quotes attributed to it were NOT visible on the mirror (it shows no comments): verify on GitHub before quoting, or cite only the report itself.
  - mzCache confirmed: arXiv 2609.01338, listed as MobiCom '26 (llama.cpp, Android, fine-grained eviction/restoration of weights and KV under app switching).
  - Additional overlap to read before submission: KVSwap (disk-based KV offloading on mobile, reported as MobiSys 2026); venue not verified here.
-->
# Paper A: systems related-work review (B2)

**Date:** 2026-12-25. **Scope:** systems context for *Cache- and Resource-Aware Memory Management for On-Device Personal LLMs*. The memory-agent literature (Mem0, MemCon, Memory-R1, …) is in `docs/RELATED_WORK.md` and is not repeated here.

**Verification protocol.** Each entry below was checked during this session by web search (the result listing gave title, authors, and venue) or by fetching the arXiv, USENIX/ACM/NeurIPS/PMLR/ACL, or official documentation page. Summaries come from those abstracts and pages. They do **not** come from a full read of each paper, so check any number before quoting it in the paper. Venue tags:
- **[V]**: venue verified.
- **[arXiv-only]**: no peer-reviewed venue found; the work is cited as a preprint.
- **[docs]**: official documentation or a repository.

---

## 1. KV-cache memory management in serving

**[Kwon23]** W. Kwon et al. *Efficient Memory Management for Large Language Model Serving with PagedAttention.* SOSP 2023 [V]. https://arxiv.org/abs/2309.06180
- **Summary:** vLLM stores the KV cache in non-contiguous fixed-size blocks, borrowing OS paging ideas. This gives near-zero fragmentation and lets requests share blocks. When blocks run out, it preempts requests and either swaps their blocks to CPU memory or recomputes them later.
- **Relation:** This is the canonical "KV as paged memory" design and the origin of the swap-vs-recompute preemption choice that our C5 result speaks to. It targets discrete-GPU throughput and does not model an OS co-tenant on unified memory, or the framework's freed-buffer pool.

**[Zheng24]** L. Zheng et al. *SGLang: Efficient Execution of Structured Language Model Programs.* NeurIPS 2024 [V]. https://arxiv.org/abs/2312.07104
- **Summary:** RadixAttention keeps the KV of finished requests in a radix tree, with LRU eviction, for automatic prefix reuse.
- **Relation:** Its LRU-evict-then-recompute behaviour is the server analogue of our LRU recompute baselines. Its objective is reuse and throughput, not memory safety under external pressure.

**[Gim24]** I. Gim et al. *Prompt Cache: Modular Attention Reuse for Low-Latency Inference.* MLSys 2024 [V]. https://arxiv.org/abs/2311.04934
- **Summary:** Precomputes and reuses attention states for recurring prompt modules, such as system prompts and documents. The abstract reports large TTFT reductions on GPU and CPU.
- **Relation:** Motivates our prompt-cache setting (C7a). Our contribution is a *capacity* model for such caches on a memory-constrained device, not a new reuse mechanism.

**[Agrawal24]** A. Agrawal et al. *Taming Throughput-Latency Tradeoff in LLM Inference with Sarathi-Serve.* OSDI 2024 [V]. https://www.usenix.org/conference/osdi24/presentation/agrawal
- **Summary:** Chunked prefill and stall-free batching bound the prefill work per iteration.
- **Relation:** Prefill chunking is the obvious lever on the prefill-transient peak behind R2/S3. We did not test chunked prefill, so the paper should name it as future work and as a likely mitigation.

**[Yu22]** G.-I. Yu et al. *Orca: A Distributed Serving System for Transformer-Based Generative Models.* OSDI 2022 [V]. https://www.usenix.org/conference/osdi22/presentation/yu
- **Summary:** Iteration-level scheduling, the origin of continuous batching.
- **Relation:** Background only. Our single-device workload is mostly one request at a time.

**[Prabhu25]** R. Prabhu et al. *vAttention: Dynamic Memory Management for Serving LLMs without PagedAttention.* ASPLOS 2025 [V]. https://arxiv.org/abs/2405.04437
- **Summary:** Keeps the KV cache in contiguous virtual memory and backs it with physical pages on demand through the CUDA virtual-memory APIs.
- **Relation:** Shows that KV allocation policy is entangled with the framework's allocator. That is our A1/A2 theme, but on CUDA. Unified-memory Metal has no equivalent user-visible mechanism.

## 2. KV offload, multi-tier KV stores, and restore vs recompute

**[Gao24]** B. Gao et al. *Cost-Efficient Large Language Model Serving for Multi-turn Conversations with CachedAttention.* USENIX ATC 2024 [V]. https://www.usenix.org/conference/atc24/presentation/gao-bin-cost
- **Summary:** A hierarchical KV store across HBM, DRAM, and SSD for multi-turn chat, with layer-wise preload, asynchronous save, and scheduler-aware eviction. It decouples positional encoding so that saved KV stays valid after context truncation.
- **Relation:** Closest server analogue of our "verified SSD restore beats recompute" (C5). That offload beats recompute for multi-turn chat is **already established** here. Its positional-encoding fix is an instance of the "restored state must be valid" concern that our K4 result makes explicit.

**[Qin25]** R. Qin et al. *Mooncake: Trading More Storage for Less Computation — A KVCache-centric Architecture for Serving LLM Chatbot.* FAST 2025 [V]. https://www.usenix.org/conference/fast25/presentation/qin
- **Summary:** A disaggregated KV store over the cluster's CPU, DRAM, SSD, and NIC, with a KV-centric scheduler. Its evaluation replays real traces.
- **Relation:** The source of our public multi-turn traces (P1). It establishes "trade storage for compute" at datacenter scale.

**[Liu24CG]** Y. Liu et al. *CacheGen: KV Cache Compression and Streaming for Fast Large Language Model Serving.* ACM SIGCOMM 2024 [V]. https://arxiv.org/abs/2310.07240
- **Summary:** Encodes KV into compact bitstreams and adapts compression per chunk to bound the delay of fetching it over the network.
- **Relation:** Restore cost is a first-class concern. Our SSD restore is uncompressed, so KV compression is an untested lever for our write-cost result (C5 on Qwen).

**[Sheng23]** Y. Sheng et al. *FlexGen: High-Throughput Generative Inference of Large Language Models with a Single GPU.* ICML 2023 [V]. https://proceedings.mlr.press/v202/sheng23a.html
- **Summary:** Offloads weights and KV across GPU, CPU, and disk, choosing placement with an LP-based policy search, for throughput-oriented batch inference.
- **Relation:** A KV-to-disk precedent. Its objective (throughput) and setting (discrete GPU) differ from ours (interactive latency, unified memory, co-tenants).

**[Lee24]** W. Lee et al. *InfiniGen: Efficient Generative Inference of LLMs with Dynamic KV Cache Management.* OSDI 2024 [V]. https://www.usenix.org/conference/osdi24/presentation/lee
- **Summary:** Speculatively prefetches only the important KV entries from CPU memory in offloading-based inference.
- **Relation:** Prediction-guided KV movement. It is a counterpoint to our negative P1 result, at token granularity rather than session granularity.

**[Yu25]** L. Yu, J. Lin, J. Li. *Stateful Large Language Model Serving with Pensieve.* EuroSys 2025 [V]. https://arxiv.org/abs/2312.05516
- **Summary:** Keeps conversation KV in a two-tier GPU–CPU cache across requests to avoid reprocessing history.
- **Relation:** Same "stateful multi-turn" motivation. Server-side, with no external-pressure model.

**[Gao25]** S. Gao, Y. Chen, J. Shu. *Fast State Restoration in LLM Serving with HCache.* EuroSys 2025 [V]. https://arxiv.org/abs/2410.05004
- **Summary:** Restores context from cached hidden states rather than recomputing or loading the full KV. It reports TTFT gains over both recompute and KV offload.
- **Relation:** Establishes that restore vs recompute is a design space with intermediate points. Our binary offload-vs-recompute comparison should be framed as one point in that space.

**[Yao25]** J. Yao et al. *CacheBlend: Fast Large Language Model Serving for RAG with Cached Knowledge Fusion.* EuroSys 2025 [V]. https://arxiv.org/abs/2405.16444
- **Summary:** Reuses non-prefix KV chunks and selectively recomputes a few tokens to repair cross-attention.
- **Relation:** Explicitly treats reused KV as *approximately* valid and repairs it. That contrasts with our K4 stance: on-device restore must be bit-verified, because unverified restore served wrong state silently.

**[Cheng25]** Y. Cheng et al. *LMCache: An Efficient KV Cache Layer for Enterprise-Scale LLM Inference.* arXiv:2510.09665 (2025). https://arxiv.org/abs/2510.09665
- **Venue:** an MLSys 2026 listing exists (https://mlsys.org/virtual/2026/oral/3646). It confirmed the title; the authors and the presentation type were not confirmed.
- **Summary:** A KV layer for vLLM and SGLang with offload, sharing, and transfer, plus control APIs.
- **Relation:** The production state of the art for KV offload. Restore-beats-recompute is engineering practice here.

**[Li26]** Z. Li et al. *Bounded-State Restoration: Decoupling Local Restore Capacity from External LLM State.* arXiv:2608.17826 (2026) [arXiv-only]. https://arxiv.org/abs/2608.17826
- **Summary:** Shows that the local "restoration working set" can bind even when external KV capacity is ample. It adds a request-level commit rule so that partial installs are never treated as valid prefixes.
- **Relation:** Two direct overlaps:
  - "restore needs local headroom" matches our observation that the prefill/restore reserve binds (S3);
  - the commit rule is a correctness bar akin to our K4.
- Cite it, and position K4 as on-device, empirical evidence of silent wrong-state serving without such a rule.

## 3. KV compression, eviction, and architecture (why KV size is model-dependent)

**[Shazeer19]** N. Shazeer. *Fast Transformer Decoding: One Write-Head is All You Need.* arXiv:1911.02150 (2019) [arXiv-only]. https://arxiv.org/abs/1911.02150
- **Summary:** Multi-query attention (MQA) shares K/V across heads.

**[Ainslie23]** J. Ainslie et al. *GQA: Training Generalized Multi-Query Transformer Models from Multi-Head Checkpoints.* EMNLP 2023 [V]. https://aclanthology.org/2023.emnlp-main.298/
- **Summary:** Grouped-query attention sits between MHA and MQA.

**[Brandon24]** W. Brandon et al. *Reducing Transformer Key-Value Cache Size with Cross-Layer Attention.* NeurIPS 2024 [V]. https://arxiv.org/abs/2405.12981
- **Summary:** Shares K/V across adjacent layers, cutting KV by a further ~2× over MQA.

**[Jiang23]** A. Q. Jiang et al. *Mistral 7B.* arXiv:2310.06825 (2023) [arXiv-only]. https://arxiv.org/abs/2310.06825
- **Summary:** Sliding-window attention with a rolling-buffer KV cache of fixed size W.
- **Note:** the title and arXiv ID were verified; the author list is from memory.

**[Gemma25]** Gemma Team. *Gemma 3 Technical Report.* arXiv:2503.19786 (2025) [arXiv-only]. https://arxiv.org/abs/2503.19786
- **Summary:** Five local sliding-window layers per global layer, with a 1,024-token window. The report presents this as the mechanism that cuts KV memory overhead at long context.

**[Gemma3n]** Google. *Introducing Gemma 3n: The developer guide* (2025) [docs]. https://developers.googleblog.com/en/introducing-gemma-3n-developer-guide/
- **Summary:** Describes "KV Cache Sharing": the top layers reuse a middle layer's K/V.
- **Caveat:** the official Gemma 4 model card (https://gemma.ai/models/gemma-4/model-card/) confirms 42 layers, a 512-token sliding window, and hybrid local/global attention for E4B. It does **not** mention cross-layer KV sharing. Only a secondary source (S. Raschka's architecture gallery) states it for Gemma 4 E4B. The paper should cite our *measured* 16 KiB/token, plus the HF config, rather than assert the mechanism.

**[Bai25]** S. Bai et al. (Qwen Team). *Qwen3-VL Technical Report.* arXiv:2511.21631 (2025) [arXiv-only]. https://arxiv.org/abs/2511.21631
- **Summary:** The model card for the full-attention comparison model.

**[Zhang23]** Z. Zhang et al. *H2O: Heavy-Hitter Oracle for Efficient Generative Inference of LLMs.* NeurIPS 2023 [V]. https://arxiv.org/abs/2306.14048
- **Summary:** Evicts KV while keeping recent and "heavy-hitter" tokens.

**[Xiao24]** G. Xiao et al. *Efficient Streaming Language Models with Attention Sinks.* ICLR 2024 [V]. https://arxiv.org/abs/2309.17453
- **Summary:** Keeps sink tokens plus a recent window for unbounded streams.

**[Liu24KIVI]** Z. Liu et al. *KIVI: A Tuning-Free Asymmetric 2bit Quantization for KV Cache.* ICML 2024 [V]. https://proceedings.mlr.press/v235/liu24bz.html

**[Hooper24]** C. Hooper et al. *KVQuant: Towards 10 Million Context Length LLM Inference with KV Cache Quantization.* NeurIPS 2024 [V]. https://arxiv.org/abs/2401.18079

**Relation (whole section):**
- That KV bytes per token depend on architecture is **textbook**: MQA, GQA, CLA, sliding windows, and sharing are all designed to shrink KV.
- What is not textbook is the *operational* consequence we measure. On one device, under a bounded allocator, KV is immaterial for one model (R3, gemma) and material for the other (Q reversal). So the *same* memory policy reaches opposite verdicts.
- Lossy eviction and quantisation (H2O, StreamingLLM, KIVI, KVQuant) were *not* evaluated, and the paper must say so. They change model output, which our lossless verified-restore bar excludes by design.

## 4. On-device and edge LLM inference

**[Alizadeh24]** K. Alizadeh et al. *LLM in a flash: Efficient Large Language Model Inference with Limited Memory.* ACL 2024 [V]. https://aclanthology.org/2024.acl-long.678
- **Summary:** Streams sparsely activated FFN weights from flash to run models larger than DRAM.
- **Relation:** Weights-from-flash is the counterpart of our KV-to-SSD. Apple-authored, but not about allocator caches or co-tenants.

**[Song24]** Y. Song et al. *PowerInfer: Fast Large Language Model Serving with a Consumer-grade GPU.* SOSP 2024 [V]. https://arxiv.org/abs/2312.12456
- **Summary:** Places hot neurons on the GPU and cold ones on the CPU.

**[Xue24]** Z. Xue et al. *PowerInfer-2: Fast Large Language Model Inference on a Smartphone.* arXiv:2406.06282 (2024), venue unverified. https://arxiv.org/abs/2406.06282
- **Summary:** Neuron-cluster scheduling and offload on a phone.

**[Yin24]** W. Yin et al. *LLM as a System Service on Mobile Devices.* arXiv:2403.11805 (2024), technical report, venue unverified. https://arxiv.org/abs/2403.11805
- **Summary:** LLMS manages LLM context memory as an OS service, with chunk-wise KV compression and swapping, IO-recompute pipelining, and an LCTRU eviction queue.
- **Relation:** Strong conceptual overlap: on-device KV swapping vs recompute under app switching. Its mechanism-oriented evaluation is not pre-registered, and it does not decompose the framework's allocator cache.

**[Yu26mz]** H. Yu et al. *mzCache: On-Device LLM Memory Management under Multitasking.* arXiv:2609.01338. The arXiv comment says MobiCom 2026; acceptance was not checked in the ACM DL. https://arxiv.org/abs/2609.01338
- **Summary:** Handles OS eviction of LLM weights and KV under app multitasking on unified-memory mobile SoCs, with elastic partial eviction and restoration and hybrid swap/recompute policies. Built on llama.cpp on Android.
- **Relation:** **The closest prior work** on the co-tenant and unified-memory problem. It is a mechanism paper on Android; ours is an empirical, pre-registered decomposition on macOS/MLX that finds adaptive control unnecessary once the allocator is bounded. Our related-work section must cite it and state the difference clearly.

**[Laskaridis24]** S. Laskaridis et al. *MELTing Point: Mobile Evaluation of Language Transformers.* MobiCom 2024 [V]. https://arxiv.org/abs/2403.12844
- **Summary:** A measurement infrastructure for on-device LLMs on Android, iOS, and Jetson. It finds inference memory-bound and the ecosystem immature.

**[Xiao24m]** J. Xiao et al. *Understanding Large Language Models in Your Pockets: Performance Study on COTS Mobile Devices* (v1 title: "Large Language Model Performance Benchmarking on Mobile Platforms"). arXiv:2410.03613, venue unverified. https://arxiv.org/abs/2410.03613
- **Summary:** A llama.cpp vs MLC-LLM measurement study on phones.

**[Rajesh25]** V. Rajesh et al. *Production-Grade Local LLM Inference on Apple Silicon: A Comparative Study of MLX, MLC-LLM, Ollama, llama.cpp, and PyTorch MPS.* arXiv:2511.05502 (2025) [arXiv-only]. https://arxiv.org/abs/2511.05502
- **Summary:** M2 Ultra with 192 GB. Measures TTFT, throughput, and peak memory per runtime.

**[Zhang26SB]** R. H. Zhang et al. *SiliconBench: Speed, Memory, and Fidelity for LLM Serving on Unified-Memory Desktops.* arXiv:2609.19169 (2026) [arXiv-only]. https://arxiv.org/abs/2609.19169
- **Summary:** Nine Apple Silicon engines, including on Gemma 4. It reports that **explicit memory budgets do not guarantee headroom** and that some stacks approach physical capacity.
- **Relation:** Partially overlaps C1/C2 qualitatively (budgets do not equal safety on unified memory). It does not isolate the allocator pool or test adaptive controllers.

**[Yemets26]** K. Yemets et al. *Evaluating the Applicability of LLM Inference Optimizations on Apple Silicon.* arXiv:2610.31479. The arXiv comment says NeurIPS 2026 workshops (ODI, SLM-Agents). https://arxiv.org/abs/2610.31479
- **Summary:** Server-derived optimizations (KV pruning, speculative decoding, kernels) transfer unevenly to Apple Silicon.
- **Relation:** Supports our "model- and platform-specific conclusions" framing.

**Runtimes** [docs]:
- **[MLX]** Apple ML Research, *MLX*, https://github.com/ml-explore/mlx (MIT);
- **[MLC]** *MLC LLM*, https://github.com/mlc-ai/mlc-llm (Apache-2.0);
- **[llamacpp]** ggml-org, *llama.cpp*, https://github.com/ggml-org/llama.cpp (MIT).

## 5. Framework caching allocators and OS memory pressure

**[PyTorchMem]** PyTorch documentation. *CUDA semantics: Memory management* [docs]. https://docs.pytorch.org/docs/stable/notes/cuda.html
- **Summary:** The caching allocator keeps freed blocks. "The unused memory managed by the allocator will still show as if used in nvidia-smi." `empty_cache()` releases it to other applications. `PYTORCH_CUDA_ALLOC_CONF` offers `max_split_size_mb`, `expandable_segments`, and `garbage_collection_threshold`, which reclaims cached blocks above a usage fraction.
- **Relation:** Freed-buffer caching that is invisible to the OS as "free", and bounding it with a threshold, is **established practice on CUDA**. Our A1–A3 are the unified-memory analogue. There the cached pool competes *directly* with the OS and co-tenants, so it causes swap and stalls rather than only a framework OOM.

**[Guo24]** C. Guo et al. *GMLake: Efficient and Transparent GPU Memory Defragmentation for Large-scale DNN Training with Virtual Memory Stitching.* ASPLOS 2024 [V]. https://arxiv.org/abs/2401.08156
- **Summary:** Caching-allocator fragmentation in training. Stitches non-contiguous free blocks through CUDA VMM.
- **Relation:** Peer-reviewed evidence that caching-allocator behaviour is a first-order memory cost. Training on CUDA, not inference on unified memory.

**[MLXdocs]** MLX documentation [docs]:
- `mlx.core.set_cache_limit`: "If using more than the given limit, free memory will be reclaimed from the cache on the next allocation". The cache limit "defaults to the memory limit".
- `set_wired_limit`: macOS 15+.

https://ml-explore.github.io/mlx/build/html/python/_autosummary/mlx.core.set_cache_limit.html

**[MLX3350]** ml-explore/mlx GitHub issue #3350, *Metal caching allocator retains unbounded buffer pool when cached buffers cannot be reused* (opened 2026-04-01, closed) [docs]. https://github.com/ml-explore/mlx/issues/3350
- **The report:** pool growth to a 108 GB footprint against an expected ~34 GB on an M2 Ultra.
- **The maintainer's response:** rejected framework-side fixes. He wrote that clearing the cache frequently would "kill performance significantly" and that clearing it on memory pressure would be "a hidden performance killer".
- **Relation:** **Important for honesty.** The allocator-pool growth (C1) is publicly known to MLX users and maintainers, and the static cap is the documented knob. Our contribution is the pre-registered, causal *quantification* on a 24 GB device with co-tenants. Our pressure-triggered clearing experiment (D3) is empirical evidence on exactly the design the maintainer argued against. The issue is not peer-reviewed; cite it as practitioner evidence.

**[AppleJetsam]** Apple Developer Documentation. *Identifying high-memory use with jetsam event reports* [docs]. https://developer.apple.com/documentation/xcode/identifying-high-memory-use-with-jetsam-event-reports
- **Summary:** On iOS, iPadOS, tvOS, visionOS, and watchOS, apps must free memory on low-memory notifications, or the system terminates processes (a "jetsam event").
- **Caveat:** the page does **not** list macOS. Do not claim jetsam semantics for our Mac. Use it only for the mobile contrast.

**[AppleMemPressure]** Apple Developer Documentation. *DispatchSourceMemoryPressure* [docs]. https://developer.apple.com/documentation/dispatch/dispatchsourcememorypressure
- **Summary:** A dispatch source that monitors system memory-pressure changes. The page lists macOS availability.
- **Relation:** This is the kind of coarse, outside-in signal that our D1 found to have recall of about 0.001 for our events. The "kernel pressure level" signal in P4-D1 should be named precisely in the paper.

## 6. Pressure-adaptive serving, preemption, and swap vs recompute

**[vLLMopt]** vLLM documentation. *Optimization and Tuning: Preemption* [docs]. https://docs.vllm.ai/en/latest/configuration/optimization.html
- **Summary:** When KV space is insufficient, vLLM preempts requests. In V1 "the default preemption mode is `RECOMPUTE` rather than `SWAP`" because "recomputation has lower overhead in the V1 architecture."
- **Relation:** **A useful contrast for C5/R2.** On discrete GPUs with fast compute and a PCIe swap path, the leading server engine chose recompute. On our unified-memory laptop, recompute was both slower (P95 ratio 0.20–0.47 in offload's favour) and *more dangerous*: re-prefill produced the largest transient and lowered memory minima. So the swap/recompute trade-off reverses with the platform. State this as scoped to our setting.

**[Sun24]** B. Sun et al. *Llumnix: Dynamic Scheduling for Large Language Model Serving.* OSDI 2024 [V]. https://www.usenix.org/conference/osdi24/presentation/sun-biao
- **Summary:** Live-migrates requests and their KV across instances to reduce fragmentation and preemption.
- **Relation:** Adaptive, memory-aware rescheduling succeeds when spare instances exist. A single device has no migration target, which is one reason adaptivity buys less in our setting.

**[Abhyankar24]** R. Abhyankar et al. *InferCept: Efficient Intercept Support for Augmented Large Language Model Inference.* ICML 2024 [V]. https://proceedings.mlr.press/v235/abhyankar24a.html
- **Summary:** For tool-call pauses, compares Discard (recompute), Preserve, and Swap, and picks per request with a "min-waste" policy.
- **Relation:** The same three-way choice as our policies, chosen adaptively on GPU. It is a positive adaptive result in a different regime, which our negative C3 result must not be framed as contradicting. Also relevant to Paper B.

**[Wu26]** B. Wu et al. *FastServe: Iteration-Level Preemptive Scheduling for Large Language Model Inference.* NSDI 2026 [V]; arXiv:2305.05920. https://www.usenix.org/conference/nsdi26/presentation/wu-bingyang
- **Summary:** Token-level preemption with a skip-join MLFQ. It offloads preempted KV to host memory.

## 7. Pre-registration, negative results, and measurement rigour

**[Nosek18]** B. A. Nosek et al. *The preregistration revolution.* PNAS 115(11), 2018 [V]. https://doi.org/10.1073/pnas.1708274114
- **Summary:** Separates prediction (confirmatory) from postdiction (exploratory).
- **Relation:** Justifies our frozen gates and our labelling of post-hoc numbers.

**[Mytkowicz09]** T. Mytkowicz et al. *Producing Wrong Data Without Doing Anything Obviously Wrong!* ASPLOS 2009 [V]. https://doi.org/10.1145/1508244.1508275
- **Summary:** Innocuous setup details bias systems measurements. The authors recommend setup randomisation.
- **Relation:** Supports our balanced run order and the thermal and first-run controls (C8).

**[Hoefler15]** T. Hoefler, R. Belli. *Scientific Benchmarking of Parallel Computing Systems: Twelve ways to tell the masses when reporting performance results.* SC15 [V]. https://doi.org/10.1145/2807591.2807644
- **Summary:** Statistically sound reporting: CIs and nonparametric statistics.

**[Pineau21]** J. Pineau et al. *Improving Reproducibility in Machine Learning Research (A Report from the NeurIPS 2019 Reproducibility Program).* JMLR 22(164), 2021 [V]. https://jmlr.org/papers/v22/20-303.html

**[Collberg16]** C. Collberg, T. A. Proebsting. *Repeatability in Computer Systems Research.* CACM 59(3), 2016 [V]. https://doi.org/10.1145/2812803

**Relation (whole section):** Pre-registration is rare in systems papers. We found no ML-systems work that pre-registers its gates, but we did not search exhaustively, so the paper should say "uncommon", not "first".

---

## Reference count

- **Total cited:** 56 entries, every one checked this session.
- **Peer-reviewed venue verified (official proceedings page or a venue-confirming listing):** 32.
- **Preprints:** 13.
  - *Never peer-reviewed by design:* Shazeer19, Jiang23, Gemma25, Bai25.
  - *No venue listed:* Rajesh25, Zhang26SB, Li26.
  - *Venue unverified:* Xue24, Yin24, Xiao24m.
  - *Venue claimed only in the arXiv comment or an event listing, not checked in proceedings:* Cheng25 (MLSys 2026), Yu26mz (MobiCom 2026), Yemets26 (NeurIPS 2026 workshops).
- **Documentation, repository, or issue sources:** 11 (Gemma3n, Gemma4card, MLX, MLC, llamacpp, PyTorchMem, MLXdocs, MLX3350, AppleJetsam, AppleMemPressure, vLLMopt).
- **Known gaps:**
  - The Gemma 4 KV-sharing mechanism is documented only in a secondary source.
  - The Jiang23 author list was not re-checked.
  - The numeric claims quoted from abstracts were not checked against the PDFs.
  - The 2026 MLX- and Apple-Silicon-specific search was not exhaustive. Run a final arXiv sweep before submission.

---

## (a) Novelty assessment (cautious)

**Likely already-known engineering practice:** state these as confirmations, not contributions.
1. Framework caching allocators hold freed memory that the OS does not see as free, and should be bounded: [PyTorchMem], [Guo24]. The MLX pool growth and the `set_cache_limit` knob are documented [MLXdocs] and publicly reported [MLX3350]. **C1/C2 as qualitative statements are not novel.**
2. KV offload or restore beats recompute for multi-turn chat: [Gao24], [Yu25], [Gao25], [Cheng25], and on mobile [Yin24], [Yu26mz]. **C5's latency half is a replication.**
3. KV bytes per token depend on attention architecture: [Shazeer19], [Ainslie23], [Brandon24], [Jiang23], [Gemma25]. This is textbook.
4. Coarse OS pressure signals are blunt. Apple's own guidance treats them as notifications, not forecasts.

**Plausibly novel, given what we found:** phrase as "to our knowledge".
1. **A pre-registered, causal decomposition of memory risk on a unified-memory consumer device**, with frozen gates and reported negative outcomes. Its finding: the self-inflicted allocator pool, not KV, is the dominant controllable risk under MLX, and a static cap removes it at no cost (gemma). Prior work is either mechanism papers [Yin24, Yu26mz] or benchmarks [Rajesh25, Zhang26SB]. None isolates the allocator pool or tests adaptive controllers against static baselines under gates.
2. **The structural blindness of external-pressure detectors to self-inflicted growth** (D3). Shown for both the allocator (gemma) and KV (Qwen), it argues that pressure-triggered control is the wrong place to put the safety mechanism. The MLX maintainer's objection [MLX3350] was about performance. Ours is a *detectability* argument with experimental evidence, and as far as we found it has not been published.
3. **Platform reversal of the swap/recompute trade-off.** vLLM V1 defaults to recompute [vLLMopt]. On our unified-memory device recompute is slower *and* lowers memory minima through re-prefill transients (R2). The safety half, transient peaks lowering headroom, appears unreported in the work we found. mzCache [Yu26mz] is the closest and should be checked in full text.
4. **Architecture-dependence of KV *materiality* under a bounded allocator.** One policy is sufficient for a KV-shared sliding-window model and insufficient for a full-attention model, on the same device. The arithmetic is known; the policy-verdict reversal, demonstrated under pre-registration, appears new.
5. **A verified-restore correctness bar** (K4): unverified restore silently served wrong state on both models. Related ideas exist in [Li26] (commit rule), [Gao24] (positional validity), and [Yao25] (approximate reuse with repair). The empirical demonstration of silent wrong-state serving in an on-device restore path, with verification as necessary and sufficient, is plausibly a contribution. Frame it as a correctness requirement, not a new mechanism.

**Risks to novelty:**
- **mzCache** (MobiCom 2026) and **LLMS** overlap the problem statement most. Read the full text before finalising claims 3 and 5.
- **SiliconBench** (2026) overlaps "budgets do not guarantee headroom".
- A sweep of late-2026 Apple Silicon preprints is advisable.

---

## (b) Draft Related Work section (~1,000 words)

### Related Work

**KV-cache management in LLM serving.**
- *Paged KV.* PagedAttention [Kwon23] made the KV cache a paged, OS-style resource. This removed most fragmentation in datacenter serving and introduced the choice between swapping and recomputing preempted requests. vAttention [Prabhu25] revisits the same problem with virtual-memory primitives instead of a custom paged kernel, which shows how closely KV allocation is coupled to the framework's allocator.
- *Prefix reuse.* Prefix and prompt reuse systems avoid redundant prefill. SGLang's RadixAttention [Zheng24] keeps finished requests' KV in an LRU-managed radix tree, and Prompt Cache [Gim24] precomputes reusable prompt modules.
- *Scheduling.* Continuous batching [Yu22] and chunked prefill [Agrawal24] shape when prefill work, and therefore its memory peak, occurs.

These systems target throughput and SLOs on discrete GPUs, where KV competes with weights for HBM. We study a different regime: a single unified-memory laptop, where model memory competes with the OS and with the user's other applications.

**KV offload and state restoration.** A large body of work trades storage for computation:
- *Hierarchical stores.* CachedAttention [Gao24] and Pensieve [Yu25] keep multi-turn KV in hierarchical CPU/SSD stores. Mooncake [Qin25] and LMCache [Cheng25] build disaggregated, production-scale KV layers.
- *Cheaper transfer.* CacheGen [Liu24CG] compresses KV for transfer. HCache [Gao25] restores from hidden states, an intermediate point between full KV and recompute.
- *Partial and approximate reuse.* FlexGen [Sheng23] and InfiniGen [Lee24] offload KV during throughput-oriented or long-context inference. CacheBlend [Yao25] reuses non-prefix KV approximately and repairs it by selective recomputation.

Our finding that verified SSD restore beats recompute is consistent with this literature, and we present it as a replication on a new platform, not as a new idea. Two aspects differ:
- *Memory safety.* On unified memory, recompute is not only slower but less safe, because re-prefill creates the largest transient allocation.
- *Correctness.* We find that unverified restore can silently serve the wrong state. Concurrent work on bounded-state restoration [Li26] likewise requires that partially installed state never be treated as a valid prefix. Our results provide on-device evidence that such a rule is necessary.

**KV size as an architectural property.**
- *Head and layer sharing.* Multi-query [Shazeer19] and grouped-query attention [Ainslie23] share keys and values across heads, and cross-layer attention [Brandon24] shares them across layers.
- *Windows.* Sliding-window attention [Jiang23] and interleaved local/global layers [Gemma25], as well as KV sharing in on-device Gemma variants [Gemma3n], bound per-token KV further.
- *Lossy reduction.* Eviction [Zhang23, Xiao24] and quantisation [Liu24KIVI, Hooper24] reduce KV at some cost in fidelity.

We do not propose a KV reduction technique, and we evaluate only lossless policies. Our contribution is to show the *operational* consequence on one device: under the same bounded allocator, KV is immaterial for a KV-shared sliding-window model (16 KiB/token) but decisive for a full-attention model (144 KiB/token). The same memory policy therefore passes its gate for one model and fails it for the other.

**On-device LLM inference.**
- *Running large models in small memory.* LLM in a flash [Alizadeh24] streams sparse weights from flash. PowerInfer [Song24] and PowerInfer-2 [Xue24] exploit activation sparsity across heterogeneous processors.
- *Runtimes.* MLX [MLX], MLC LLM [MLC], and llama.cpp [llamacpp] are the dominant local runtimes.
- *Measurement studies.* Studies characterise their speed and memory on phones [Laskaridis24, Xiao24m] and on Apple Silicon [Rajesh25, Zhang26SB]. SiliconBench [Zhang26SB] notes that explicit memory budgets do not guarantee headroom on unified-memory desktops, and [Yemets26] shows that server optimisations transfer unevenly to Apple hardware.
- *Closest work.* LLMS [Yin24] treats the LLM as a system service that compresses and swaps KV chunks across app switches. mzCache [Yu26mz] manages eviction and restoration of weights and KV under mobile multitasking.

These are mechanism papers, and we view our study as complementary. We ask which memory risks matter and whether adaptive control is needed. We answer with pre-registered experiments that include negative results.

**Caching allocators and OS memory pressure.**
- *CUDA.* Deep-learning frameworks retain freed device buffers for reuse. PyTorch documents that such cached memory still appears used to other processes, and it exposes thresholds for reclaiming it [PyTorchMem]. GMLake [Guo24] shows that caching-allocator fragmentation is a first-order cost in training.
- *MLX.* MLX exposes an analogous cache limit [MLXdocs], and practitioners have reported unbounded pool growth in long-running servers [MLX3350]. Our contribution is not the existence of this cache, but its quantification as the dominant self-inflicted risk on a 24 GB device, and the evidence that a static bound suffices where adaptive clearing does not.
- *OS signals.* Apple platforms deliver coarse memory-pressure notifications [AppleMemPressure], and mobile OSes terminate non-cooperating apps [AppleJetsam]. We show that an external-pressure detector, even a specific one, is structurally blind to growth that originates inside the inference process.

**Memory-adaptive serving and preemption.**
- *Adaptive schemes in serving.* Server systems adapt to memory pressure through preemption, migration, and policy selection. vLLM preempts by recompute by default because, in its V1 architecture, recompute is cheaper than swapping [vLLMopt]. Llumnix [Sun24] live-migrates requests and KV across instances. FastServe [Wu26] preempts at token granularity with host offload. InferCept [Abhyankar24] chooses per request among discard, preserve, and swap during tool-call pauses.
- *Why the single-device setting differs.* These adaptive schemes succeed when spare capacity exists elsewhere, or when recompute is cheap relative to transfer. Neither holds on a single fanless device, where recompute is slow and memory-hungry. This helps explain why the adaptive controllers we tested did not beat static policies. We do not claim that no adaptive controller could help.

**Methodology.** We follow pre-registration practice from the empirical sciences [Nosek18] and adopt established guidance on measurement bias [Mytkowicz09], statistically sound performance reporting [Hoefler15], and artifact sharing [Collberg16, Pineau21]. Frozen gates, labelled post-hoc analyses, and reported negative results are uncommon in ML-systems papers. We include the full gate history, including a case in which a safety rule changed a verdict.

---

## (c) References (BibTeX-ish)

```
@inproceedings{Kwon23, author={Woosuk Kwon and others}, title={Efficient Memory Management for Large Language Model Serving with PagedAttention}, booktitle={SOSP}, year={2023}, url={https://arxiv.org/abs/2309.06180}}
@inproceedings{Zheng24, author={Lianmin Zheng and others}, title={SGLang: Efficient Execution of Structured Language Model Programs}, booktitle={NeurIPS}, year={2024}, url={https://arxiv.org/abs/2312.07104}}
@inproceedings{Gim24, author={In Gim and others}, title={Prompt Cache: Modular Attention Reuse for Low-Latency Inference}, booktitle={MLSys}, year={2024}, url={https://arxiv.org/abs/2311.04934}}
@inproceedings{Agrawal24, author={Amey Agrawal and others}, title={Taming Throughput-Latency Tradeoff in LLM Inference with Sarathi-Serve}, booktitle={OSDI}, year={2024}, url={https://www.usenix.org/conference/osdi24/presentation/agrawal}}
@inproceedings{Yu22, author={Gyeong-In Yu and others}, title={Orca: A Distributed Serving System for Transformer-Based Generative Models}, booktitle={OSDI}, year={2022}, url={https://www.usenix.org/conference/osdi22/presentation/yu}}
@inproceedings{Prabhu25, author={Ramya Prabhu and others}, title={vAttention: Dynamic Memory Management for Serving LLMs without PagedAttention}, booktitle={ASPLOS}, year={2025}, url={https://arxiv.org/abs/2405.04437}}
@inproceedings{Gao24, author={Bin Gao and others}, title={Cost-Efficient Large Language Model Serving for Multi-turn Conversations with CachedAttention}, booktitle={USENIX ATC}, year={2024}, url={https://www.usenix.org/conference/atc24/presentation/gao-bin-cost}}
@inproceedings{Qin25, author={Ruoyu Qin and others}, title={Mooncake: Trading More Storage for Less Computation -- A KVCache-centric Architecture for Serving LLM Chatbot}, booktitle={FAST}, year={2025}, url={https://www.usenix.org/conference/fast25/presentation/qin}}
@inproceedings{Liu24CG, author={Yuhan Liu and others}, title={CacheGen: KV Cache Compression and Streaming for Fast Large Language Model Serving}, booktitle={ACM SIGCOMM}, year={2024}, url={https://arxiv.org/abs/2310.07240}}
@inproceedings{Sheng23, author={Ying Sheng and others}, title={FlexGen: High-Throughput Generative Inference of Large Language Models with a Single GPU}, booktitle={ICML}, year={2023}, url={https://proceedings.mlr.press/v202/sheng23a.html}}
@inproceedings{Lee24, author={Wonbeom Lee and others}, title={InfiniGen: Efficient Generative Inference of Large Language Models with Dynamic KV Cache Management}, booktitle={OSDI}, year={2024}, url={https://www.usenix.org/conference/osdi24/presentation/lee}}
@inproceedings{Yu25, author={Lingfan Yu and Jinkun Lin and Jinyang Li}, title={Stateful Large Language Model Serving with Pensieve}, booktitle={EuroSys}, year={2025}, url={https://arxiv.org/abs/2312.05516}}
@inproceedings{Gao25, author={Shiwei Gao and Youmin Chen and Jiwu Shu}, title={Fast State Restoration in LLM Serving with HCache}, booktitle={EuroSys}, year={2025}, url={https://arxiv.org/abs/2410.05004}}
@inproceedings{Yao25, author={Jiayi Yao and others}, title={CacheBlend: Fast Large Language Model Serving for RAG with Cached Knowledge Fusion}, booktitle={EuroSys}, year={2025}, url={https://arxiv.org/abs/2405.16444}}
@misc{Cheng25, author={Yihua Cheng and others}, title={LMCache: An Efficient KV Cache Layer for Enterprise-Scale LLM Inference}, note={arXiv:2510.09665; MLSys 2026 listing at https://mlsys.org/virtual/2026/oral/3646}, year={2025}, url={https://arxiv.org/abs/2510.09665}}
@misc{Li26, author={Zixuan Li and others}, title={Bounded-State Restoration: Decoupling Local Restore Capacity from External LLM State}, note={arXiv:2608.17826}, year={2026}, url={https://arxiv.org/abs/2608.17826}}
@misc{Shazeer19, author={Noam Shazeer}, title={Fast Transformer Decoding: One Write-Head is All You Need}, note={arXiv:1911.02150}, year={2019}, url={https://arxiv.org/abs/1911.02150}}
@inproceedings{Ainslie23, author={Joshua Ainslie and others}, title={GQA: Training Generalized Multi-Query Transformer Models from Multi-Head Checkpoints}, booktitle={EMNLP}, year={2023}, url={https://aclanthology.org/2023.emnlp-main.298/}}
@inproceedings{Brandon24, author={William Brandon and others}, title={Reducing Transformer Key-Value Cache Size with Cross-Layer Attention}, booktitle={NeurIPS}, year={2024}, url={https://arxiv.org/abs/2405.12981}}
@misc{Jiang23, author={Albert Q. Jiang and others}, title={Mistral 7B}, note={arXiv:2310.06825; author list not re-checked}, year={2023}, url={https://arxiv.org/abs/2310.06825}}
@misc{Gemma25, author={{Gemma Team}}, title={Gemma 3 Technical Report}, note={arXiv:2503.19786}, year={2025}, url={https://arxiv.org/abs/2503.19786}}
@misc{Gemma3n, author={{Google}}, title={Introducing Gemma 3n: The developer guide}, year={2025}, url={https://developers.googleblog.com/en/introducing-gemma-3n-developer-guide/}}
@misc{Gemma4card, author={{Google}}, title={Gemma 4 model card}, url={https://gemma.ai/models/gemma-4/model-card/}}
@misc{Bai25, author={Shuai Bai and others}, title={Qwen3-VL Technical Report}, note={arXiv:2511.21631}, year={2025}, url={https://arxiv.org/abs/2511.21631}}
@inproceedings{Zhang23, author={Zhenyu Zhang and others}, title={H2O: Heavy-Hitter Oracle for Efficient Generative Inference of Large Language Models}, booktitle={NeurIPS}, year={2023}, url={https://arxiv.org/abs/2306.14048}}
@inproceedings{Xiao24, author={Guangxuan Xiao and others}, title={Efficient Streaming Language Models with Attention Sinks}, booktitle={ICLR}, year={2024}, url={https://arxiv.org/abs/2309.17453}}
@inproceedings{Liu24KIVI, author={Zirui Liu and others}, title={KIVI: A Tuning-Free Asymmetric 2bit Quantization for KV Cache}, booktitle={ICML}, year={2024}, url={https://proceedings.mlr.press/v235/liu24bz.html}}
@inproceedings{Hooper24, author={Coleman Hooper and others}, title={KVQuant: Towards 10 Million Context Length LLM Inference with KV Cache Quantization}, booktitle={NeurIPS}, year={2024}, url={https://arxiv.org/abs/2401.18079}}
@inproceedings{Alizadeh24, author={Keivan Alizadeh and others}, title={LLM in a flash: Efficient Large Language Model Inference with Limited Memory}, booktitle={ACL}, year={2024}, url={https://aclanthology.org/2024.acl-long.678}}
@inproceedings{Song24, author={Yixin Song and others}, title={PowerInfer: Fast Large Language Model Serving with a Consumer-grade GPU}, booktitle={SOSP}, year={2024}, url={https://arxiv.org/abs/2312.12456}}
@misc{Xue24, author={Zhenliang Xue and others}, title={PowerInfer-2: Fast Large Language Model Inference on a Smartphone}, note={arXiv:2406.06282; venue unverified}, year={2024}, url={https://arxiv.org/abs/2406.06282}}
@misc{Yin24, author={Wangsong Yin and others}, title={LLM as a System Service on Mobile Devices}, note={arXiv:2403.11805, technical report}, year={2024}, url={https://arxiv.org/abs/2403.11805}}
@misc{Yu26mz, author={Hongseung Yu and others}, title={mzCache: On-Device LLM Memory Management under Multitasking}, note={arXiv:2609.01338; arXiv comment: MobiCom 2026}, year={2026}, url={https://arxiv.org/abs/2609.01338}}
@inproceedings{Laskaridis24, author={Stefanos Laskaridis and others}, title={MELTing Point: Mobile Evaluation of Language Transformers}, booktitle={MobiCom}, year={2024}, url={https://arxiv.org/abs/2403.12844}}
@misc{Xiao24m, author={Jie Xiao and others}, title={Understanding Large Language Models in Your Pockets: Performance Study on COTS Mobile Devices}, note={arXiv:2410.03613; venue unverified}, year={2024}, url={https://arxiv.org/abs/2410.03613}}
@misc{Rajesh25, author={Varun Rajesh and others}, title={Production-Grade Local LLM Inference on Apple Silicon: A Comparative Study of MLX, MLC-LLM, Ollama, llama.cpp, and PyTorch MPS}, note={arXiv:2511.05502}, year={2025}, url={https://arxiv.org/abs/2511.05502}}
@misc{Zhang26SB, author={Ranran Haoran Zhang and others}, title={SiliconBench: Speed, Memory, and Fidelity for LLM Serving on Unified-Memory Desktops}, note={arXiv:2609.19169}, year={2026}, url={https://arxiv.org/abs/2609.19169}}
@misc{Yemets26, author={Kyrylo Yemets and others}, title={Evaluating the Applicability of LLM Inference Optimizations on Apple Silicon}, note={arXiv:2610.31479; arXiv comment: NeurIPS 2026 ODI and SLM-Agents workshops}, year={2026}, url={https://arxiv.org/abs/2610.31479}}
@misc{MLX, author={{Apple ML Research}}, title={MLX: An array framework for Apple silicon}, url={https://github.com/ml-explore/mlx}}
@misc{MLC, author={{MLC team}}, title={MLC LLM}, url={https://github.com/mlc-ai/mlc-llm}}
@misc{llamacpp, author={{ggml-org}}, title={llama.cpp}, url={https://github.com/ggml-org/llama.cpp}}
@misc{PyTorchMem, author={{PyTorch}}, title={CUDA semantics: Memory management}, url={https://docs.pytorch.org/docs/stable/notes/cuda.html}}
@inproceedings{Guo24, author={Cong Guo and others}, title={GMLake: Efficient and Transparent GPU Memory Defragmentation for Large-scale DNN Training with Virtual Memory Stitching}, booktitle={ASPLOS}, year={2024}, url={https://arxiv.org/abs/2401.08156}}
@misc{MLXdocs, author={{MLX}}, title={mlx.core.set_cache_limit / set_wired_limit documentation}, url={https://ml-explore.github.io/mlx/build/html/python/_autosummary/mlx.core.set_cache_limit.html}}
@misc{MLX3350, author={{ml-explore/mlx}}, title={Issue 3350: Metal caching allocator retains unbounded buffer pool when cached buffers cannot be reused}, year={2026}, url={https://github.com/ml-explore/mlx/issues/3350}}
@misc{AppleJetsam, author={{Apple}}, title={Identifying high-memory use with jetsam event reports}, url={https://developer.apple.com/documentation/xcode/identifying-high-memory-use-with-jetsam-event-reports}}
@misc{AppleMemPressure, author={{Apple}}, title={DispatchSourceMemoryPressure}, url={https://developer.apple.com/documentation/dispatch/dispatchsourcememorypressure}}
@misc{vLLMopt, author={{vLLM}}, title={Optimization and Tuning (Preemption)}, url={https://docs.vllm.ai/en/latest/configuration/optimization.html}}
@inproceedings{Sun24, author={Biao Sun and others}, title={Llumnix: Dynamic Scheduling for Large Language Model Serving}, booktitle={OSDI}, year={2024}, url={https://www.usenix.org/conference/osdi24/presentation/sun-biao}}
@inproceedings{Abhyankar24, author={Reyna Abhyankar and others}, title={InferCept: Efficient Intercept Support for Augmented Large Language Model Inference}, booktitle={ICML}, year={2024}, url={https://proceedings.mlr.press/v235/abhyankar24a.html}}
@inproceedings{Wu26, author={Bingyang Wu and others}, title={FastServe: Iteration-Level Preemptive Scheduling for Large Language Model Inference}, booktitle={NSDI}, year={2026}, url={https://www.usenix.org/conference/nsdi26/presentation/wu-bingyang}}
@article{Nosek18, author={Brian A. Nosek and others}, title={The preregistration revolution}, journal={PNAS}, volume={115}, number={11}, year={2018}, url={https://doi.org/10.1073/pnas.1708274114}}
@inproceedings{Mytkowicz09, author={Todd Mytkowicz and others}, title={Producing Wrong Data Without Doing Anything Obviously Wrong!}, booktitle={ASPLOS}, year={2009}, url={https://doi.org/10.1145/1508244.1508275}}
@inproceedings{Hoefler15, author={Torsten Hoefler and Roberto Belli}, title={Scientific Benchmarking of Parallel Computing Systems: Twelve Ways to Tell the Masses when Reporting Performance Results}, booktitle={SC}, year={2015}, url={https://doi.org/10.1145/2807591.2807644}}
@article{Pineau21, author={Joelle Pineau and others}, title={Improving Reproducibility in Machine Learning Research (A Report from the NeurIPS 2019 Reproducibility Program)}, journal={JMLR}, volume={22}, year={2021}, url={https://jmlr.org/papers/v22/20-303.html}}
@article{Collberg16, author={Christian Collberg and Todd A. Proebsting}, title={Repeatability in Computer Systems Research}, journal={CACM}, volume={59}, number={3}, year={2016}, url={https://doi.org/10.1145/2812803}}
```
