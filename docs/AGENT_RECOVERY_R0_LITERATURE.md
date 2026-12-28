<!-- Imported 2026-12-25 from the R0 review (Paper B). No experiment was run. Author's spot-checks after import:
  - "Where Does Exactly-Once Live? Model, Harness, and Tool-Contract Effects on Duplicate Side Effects in LLM Agents": arXiv 2609.29095 exists. Its abstract numbers were not re-read here.
  - Suneja et al., "Measuring Session State Recovery for Crashed LLM Agents": arXiv 2612.00477 confirmed. A conversation snapshot including tool results recovers losslessly at every crash depth (TauBench, AppWorld); without a snapshot, 78% / 95% pass with 22-25% more tokens.
  - Additional close preprints found during the spot-check, NOT yet read, to add before freezing R1:
    "Idempotency Is Not Recovery: A Fault-Injection Study of Language-Model Agent Tool Actions" (arXiv 2611.23353);
    "Safe Continuation in LLM Agents: Runtime and Tool-Contract Boundaries" (arXiv 2612.02524);
    "AgentFaultBench: State-Verified Evaluation of Tool-Fault Recovery" (arXiv 2611.20711);
    "SecondChance: Benchmarking Reliable Error Recovery in AI Agents" (arXiv 2611.31586);
    "RetryBench" (arXiv 2610.15884).
  Consequence: the tool-side exactly-once space is crowded; see docs/AGENT_RECOVERY_R1_PROTOCOL_DRAFT.md for the narrowed scope.
-->
# Paper B, R0: literature and novelty review
## Resource-Aware Recovery for On-Device LLM Agents

**Status:** R0 desk review, 2026-12-25. No implementation and no experiments. Only the proposal docs were read in the repository, and nothing there was changed.
**Inputs:** `docs/AGENT_RECOVERY_RESEARCH_PROPOSAL.md`, `docs/AGENT_RECOVERY_FAILURE_TAXONOMY.md`, `docs/AGENT_RECOVERY_ROADMAP.md`.

**Verification policy.**
- Every entry below was checked by a web search against an authoritative listing, or by fetching the publisher page, the arXiv abstract, the official docs or the PDF.
- "V" means verified: the authors, title and venue were confirmed from such a page.
- "S" means search-excerpt only: the listing was seen in search results, but the page was not fetched, or the fetched page did not contain the claimed detail. Treat S details as provisional.
- For most 2026 arXiv preprints **only the abstract was read**. They are not peer reviewed unless stated.
- Nothing here is fabricated. Venues are stated only as confirmed.

---

## 0. Headline finding (read first)

A wave of 2026 preprints already covers much of what the D24 proposal assumed was open (§6, A9–A17):
- **duplicate side effects** of LLM agent tool calls under injected faults, including idempotency keys and fault timing before and after commit (Li 2026, "Where Does Exactly-Once Live?"; UndoBench);
- **transactional or log-based agent runtimes** (Atomix; LogAct; Agent libOS);
- **crash recovery of agent session state** on τ-bench and AppWorld (Suneja et al. 2026);
- **crash consistency** of agent file writes (PromptCrash).

KV restore versus recompute as a *policy* is also published, but for servers:
- an SLO-driven restore/recompute policy (Najafizadeh et al., HotStorage '26);
- load-aware cluster recovery (LUMEN);
- KV retention across tool-call pauses (InferCept, Continuum).

**What I found no prior work on** (stated cautiously; not proof of absence):
- recovery of an LLM agent **on a single memory-constrained device**, where the failure cause (memory pressure, OOM/jetsam-style kill) competes with the recovery mechanism for the same unified memory;
- recovery that **verifies model state (bit-exact KV fingerprint), task state (log) and external state (reconciliation) together**, under one external end-to-end oracle;
- a recovery choice (restore / recompute / replay / replan / defer) **conditioned on measured device headroom and SSD cost**.

**Recommendation for the R0 exit gate: NARROW, do not stop.**
- Drop the claim that idempotent tool execution, intent/outcome logging or duplicate measurement is a contribution. Adopt them from prior art as a fixed substrate (M1) and cite them.
- Re-centre Paper B on **resource-coupled recovery on device**: RQ1 baselines under *real* memory-pressure faults, plus RQ3.
- RQ3 is currently gated behind RQ2. That ordering should be reconsidered, because M1 alone is unlikely to be novel.

---

## 1. Checkpoint/restart

| ID | Work (first author et al.) | Venue / year | URL | Ver. | Summary | Relevance to Paper B |
|---|---|---|---|---|---|---|
| C1 | Ansel et al., "DMTCP: Transparent Checkpointing for Cluster Computations and the Desktop" | IPDPS 2009 | https://arxiv.org/abs/cs/0701037 | V | User-level, transparent multi-process checkpointing. No recompilation and no root. About 2 s checkpoint and restart on 128 cores; 0.2 s with forked checkpointing | Classic system-level C/R. It captures the whole process, so it also captures the stale belief about whether a tool call happened (it does not resolve F7) |
| C2 | Gurfinkel (NVIDIA), "Checkpointing CUDA Applications with CRIU" (tech blog; CRIU = Checkpoint/Restore In Userspace) | NVIDIA blog, Jul 2024 | https://developer.nvidia.com/blog/checkpointing-cuda-applications-with-criu | V | `cuda-checkpoint` suspends a process's CUDA state into host memory so that CRIU can dump it. Limits: x64, single process, no UVM/IPC, no GPU migration | Shows accelerator state can join process C/R. It is Linux/CUDA. **Availability of an equivalent for macOS/Metal/MLX is not verified**; assume none until checked |
| C3 | Stoyanov et al., "CRIUgpu: Transparent Checkpointing of GPU-Accelerated Workloads" | arXiv 2502.16631, 2025 (preprint) | https://arxiv.org/abs/2502.16631 | V | CRIU plugins that use NVIDIA/AMD driver checkpoint features. Claims no steady-state overhead. Evaluated on GPT-2 1.5B and Llama 3.1 8B training | State of the art for transparent GPU C/R. Same F7 blind spot as C1 |
| C4 | Egwutuoha et al., "A survey of fault tolerance mechanisms and checkpoint/restart implementations for HPC systems" | J. Supercomputing 65(3), 2013 | https://link.springer.com/article/10.1007/s11227-013-0884-0 | V | Taxonomy of more than 20 C/R systems. Application-level vs system-level, rollback-recovery requirements | Background taxonomy for application-level vs system-level C/R |
| C5 | Elnozahy, Alvisi, Wang, Johnson, "A Survey of Rollback-Recovery Protocols in Message-Passing Systems" | ACM CSUR 34(3), 2002 | https://doi.org/10.1145/568522.568525 | V | Checkpoint-based vs log-based (pessimistic, optimistic, causal) recovery. Covers the **output commit problem**: a message to the "outside world" cannot be rolled back | **The key conceptual ancestor.** A tool call is an output to the outside world, and the output-commit problem is F7. Paper B must frame itself against this |
| C6 | Mohan et al., "CheckFreq: Frequent, Fine-Grained DNN Checkpointing" | USENIX FAST 2021 | https://www.usenix.org/conference/fast21/presentation/mohan | V | Two-phase (snapshot to CPU, persist to disk) pipelined checkpoints. Online-tuned frequency. ≤3.5% overhead | Model for checkpoint *frequency* tuned to overhead. Analogue: how often to checkpoint KV |
| C7 | Eisenman et al., "Check-N-Run: a Checkpointing System for Training Deep Learning Recommendation Models" | USENIX NSDI 2022 | https://www.usenix.org/conference/nsdi22/presentation/eisenman | V | Differential/incremental plus quantized checkpoints. 6–17× less write bandwidth, 2.5–8× less capacity | Write-budget-aware checkpointing. Relevant to the SSD write budget and incremental KV checkpoints |
| C8 | Wang et al., "Gemini: Fast Failure Recovery in Distributed Training with In-Memory Checkpoints" | ACM SOSP 2023 | https://doi.org/10.1145/3600006.3613145 | V | Checkpoints in peer CPU memory with replica placement. Traffic interleaved in idle periods. Up to 13× faster recovery | Tiered checkpoint placement. On device there is no peer memory: the tiers are only unified memory and SSD |
| C9 | NVIDIA Snapshot / vLLM experimental CRIU snapshot (inference-engine process snapshot for fast cold start) | vendor docs and blogs, 2025–26 | https://developer.nvidia.com/blog/start-and-restore-gpu-workloads-in-seconds-with-nvidia-snapshot | **S** | Search excerpts: CRIU plus cuda-checkpoint restores initialised inference replicas, 8–36× faster than cold start. Requires the same GPU model and driver | The only *LLM-inference process* checkpointing found. It targets cold start, not agent task recovery. Not fetched; treat the numbers as unverified |

## 2. Execution replay, deterministic replay, write-ahead logging

| ID | Work | Venue / year | URL | Ver. | Summary | Relevance |
|---|---|---|---|---|---|---|
| R1 | Mohan et al., "ARIES: A Transaction Recovery Method Supporting Fine-Granularity Locking and Partial Rollbacks Using Write-Ahead Logging" | ACM TODS 17(1), 1992 | https://doi.org/10.1145/128765.128770 | V | WAL, "repeating history", compensation log records, analysis/redo/undo passes | Gives the intent/outcome log its vocabulary: the WAL rule (log the intent before the effect) and CLRs (compensation). Paper B's log is ARIES-like, but the "pages" are external, non-transactional systems |
| R2 | O'Callahan et al., "Engineering Record and Replay for Deployability" (rr) | USENIX ATC 2017 | https://www.usenix.org/conference/atc17/technical-sessions/presentation/ocallahan | V | User-space record/replay on Linux/x86 with <2× slowdown. **Not implementable on ARM CPUs** | Deterministic replay records nondeterministic inputs. For an LLM, the "input" to record is the sampled tokens. Not usable on Apple silicon as a tool |
| R3 | Chen et al., "Deterministic Replay: A Survey" | ACM CSUR 48(2), 2015 | https://doi.org/10.1145/2790077 | V | Taxonomy of single-processor and multiprocessor replay schemes | Background. It frames "record outputs of nondeterministic steps, then replay" as the standard alternative to re-execution |

## 3. Durable workflows and durable execution

| ID | Work | Venue / year | URL | Ver. | Summary | Relevance |
|---|---|---|---|---|---|---|
| D1 | Garcia-Molina & Salem, "Sagas" | ACM SIGMOD 1987 | https://doi.org/10.1145/38713.38742 | V | A long-lived transaction is split into local transactions, each with a compensating transaction | Compensation is the only "undo" for externally visible effects. Many agent tools have no compensator (messages sent) |
| D2 | Zhang et al. (Beldi), "Fault-tolerant and Transactional Stateful Serverless Workflows" | USENIX OSDI 2020 | https://www.usenix.org/conference/osdi20/presentation/zhang-haoran | V | Log-based exactly-once for serverless workflows, extending Olive. Locks and transactions. Under 2× median latency at low load | Exactly-once over *storage the system controls*. Agent tools are third-party |
| D3 | Jia & Witchel, "Boki: Stateful Serverless Computing with Shared Logs" | ACM SOSP 2021 | https://par.nsf.gov/biblio/10541621 | V | Shared-log (LogBook) runtime. BokiFlow gives fault-tolerant workflows. Up to 4.7× faster | A shared log as the durability substrate. LogAct (A10) applies the same idea to agents |
| D4 | Qi, Liu, Jin, "Halfmoon: Log-Optimal Fault-Tolerant Stateful Serverless Computing" | ACM SOSP 2023 | https://doi.org/10.1145/3600006.3613154 | V | Exactly-once with asymmetric logging (log only reads or only writes). Claims log-optimality | A logging-cost lower bound. Relevant to RQ4 overhead and SSD writes |
| D5 | Burckhardt et al., "Durable Functions: Semantics for Stateful Serverless" | PACMPL 5 (OOPSLA), 2021 | https://www.microsoft.com/en-us/research/publication/durable-functions-semantics-for-stateful-serverless/ | V | Formal semantics. The runtime persists progress by event sourcing without language-runtime checkpoints | Formal grounding for replay-based durable execution |
| D6 | Microsoft Learn, "Durable orchestrator code constraints" | docs, updated 2026 | https://learn.microsoft.com/en-us/azure/azure-functions/durable/durable-functions-code-constraints | V | Orchestrators **must be deterministic** and are replayed many times. I/O, time and randomness are moved to activities, whose results are saved in the history | **Central to the gap:** the LLM call is nondeterministic. It must be treated as an *activity* whose output is journaled, not as orchestrator code |
| D7 | Temporal docs, "Workflow Execution" and "Activity Definition" | docs, accessed 2026-12 | https://docs.temporal.io/activity-definition | V | Replay is checked against the Event History. Activities "may be executed multiple times and may even partially complete more than once". Temporal "recommends that Activities be idempotent" | The canonical statement that durable execution gives exactly-once *observation*, not exactly-once *effect*. The side-effect problem is pushed to the tool |
| D8 | AWS, "Choosing workflow type in Step Functions" | docs | https://docs.aws.amazon.com/step-functions/latest/dg/choosing-workflow-type.html | V | Standard workflows: exactly-once, "unless you have specified Retry". Express asynchronous: at-least-once. Express synchronous: at-most-once | A clear menu of execution semantics. Useful for defining the proposal's outcome categories |
| D9 | Restate docs, "Durable Execution" | docs | https://docs.restate.dev/concepts/durable_execution | V | Journals each step and its result. On a crash, replays and skips completed steps. Idempotency-key deduplication of requests | A durable-execution journal. Same at-least-once caveat for a step that crashes mid-effect (not stated on the page; inferred from D7, so flag as inference) |

## 4. KV restore and LLM-serving state persistence or fault tolerance

| ID | Work | Venue / year | URL | Ver. | Summary | Relevance |
|---|---|---|---|---|---|---|
| K1 | Gao et al., "Cost-Efficient LLM Serving for Multi-turn Conversations with CachedAttention" | USENIX ATC 2024 | https://www.usenix.org/conference/atc24/presentation/gao-bin-cost | V | Keeps KV across turns in a tiered store with layer-wise preload and async save. Up to 87% lower TTFT | KV persistence for *performance*, not fault recovery. No integrity verification described (abstract level) |
| K2 | Qin et al., "Mooncake: Trading More Storage for Less Computation — A KVCache-centric Architecture for Serving LLM Chatbot" | USENIX FAST 2025 (Best Paper) | https://www.usenix.org/conference/fast25/presentation/qin | V | Disaggregated KV pool over DRAM/SSD/NIC. "Trade storage for compute" | The server-scale version of Paper A's restore-beats-recompute finding |
| K3 | Cheng et al., "LMCache: An Efficient KV Cache Layer for Enterprise-Scale LLM Inference" | arXiv 2510.09665, 2025. MLSys 2026 oral listing seen (S) | https://arxiv.org/abs/2510.09665 | V | Engine-external KV layer over CPU/disk/remote, chunked | A KV store that could be a restore substrate. Not about agent crashes |
| K4 | Strati et al., "DéjàVu: KV-cache Streaming for Fast, Fault-tolerant Generative LLM Serving" | ICML 2024 (PMLR 235) | https://proceedings.mlr.press/v235/strati24a.html | V | KV streaming library. **Replicates KV for failure recovery** in pipeline-parallel serving | The closest "KV for fault tolerance" work. Distributed, with replication to peers. Not on device and not agent tasks |
| K5 | Miao et al., "SpotServe: Serving Generative LLMs on Preemptible Instances" | ACM ASPLOS 2024 | https://arxiv.org/abs/2311.15566 | V | Stateful inference recovery within the preemption grace period. Dynamic re-parallelisation | A "grace period" analogue: on device, the memory-pressure warning before a kill is a grace period |
| K6 | Abhyankar et al., "InferCept: Efficient Intercept Support for Augmented LLM Inference" | ICML 2024 (PMLR 235) | https://proceedings.mlr.press/v235/abhyankar24a.html | V | During tool-call pauses, chooses to preserve, swap or discard-and-recompute KV to minimise waste | **A restore/recompute/swap decision at tool-call boundaries.** It is a serving-throughput policy, not crash recovery |
| K7 | Continuum / "CacheTTL": KV time-to-live for multi-turn agent scheduling | arXiv 2511.02230. ICLR 2026 listing seen | https://arxiv.org/abs/2511.02230 | **S** | Pins KV across tool calls for a TTL derived from predicted tool duration | Agent-aware KV retention. Abstract not fetched |
| K8 | Cao et al., "LUMEN: Coordinated Failure Recovery for Distributed LLM Serving" | arXiv 2606.17787, 2026 (preprint) | https://arxiv.org/abs/2606.17787 | V | Load-aware choice of checkpoint placement, request redistribution and capacity restore after worker failure | **Resource-aware recovery for serving** (cluster). Paper B's RQ3 must be distinguished: single device, agent task, external effects |
| K9 | Najafizadeh et al., "LLM KV-cache: To Restore or To Recompute, That Is the Question" | ACM HotStorage 2026 | https://doi.org/10.1145/3837053.3837336 | V (PDF p.1) | I/O-aware policy that restores or recomputes KV blocks by GPU and storage-tier performance and SLO. About 10× over static policies (initial theoretical results) | **Directly overlaps RQ3's restore-vs-recompute decision** (server, throughput). Paper B must add the memory-headroom constraint and the crash/correctness dimension |
| K10 | Shkolnikov, "Agent Memory Below the Prompt: Persistent Q4 KV Cache for Multi-Agent LLM Inference on Edge Devices" | arXiv 2603.04428, 2026 (preprint) | https://arxiv.org/abs/2603.04428 | V | Per-agent Q4 KV persisted to disk on an Apple M4 Pro. Up to 136× lower TTFT. Perplexity changes of −0.7% to +3.0% | **Closest on-device KV-persistence work, and it overlaps Paper A's setting.** No crash recovery, no bit-exact verification, no tool effects (abstract level) |
| K11 | Liu et al., "LOCAL: Enabling Learning On-device Contiguously for Agent LLMs" | arXiv 2608.15241, 2026 (preprint) | https://arxiv.org/abs/2608.15241 | V | Single 24 GB GPU runtime. Version-aware KV manager under memory pressure | On-device KV management under pressure, but for learning and scheduling, not recovery |

## 5. Exactly-once and effectively-once side effects

| ID | Work | Venue / year | URL | Ver. | Summary | Relevance |
|---|---|---|---|---|---|---|
| E1 | Stripe API reference, "Idempotent requests" | docs | https://docs.stripe.com/api/idempotent_requests | V | Client-generated key. v1 saves the first response once execution begins and replays it. Keys removed after at least 24 h. Errors if parameters differ | The reference idempotency-key contract. It needs **server cooperation**. Mock tools in Paper B should offer both keyed and non-keyed variants |
| E2 | Apache Kafka KIP-98, "Exactly Once Delivery and Transactional Messaging" | Apache wiki, 2017 | https://cwiki.apache.org/confluence/display/KAFKA/KIP-98+-+Exactly+Once+Delivery+and+Transactional+Messaging | V (search) | Producer ID plus sequence numbers for broker deduplication. Transactions across partitions. Fencing by transactional ID | Fencing is relevant: a restarted agent must fence its pre-crash "zombie" generation |
| E3 | Confluent blog, "Exactly-Once Semantics Are Possible: Here's How Kafka Does It" | blog, 2017 | https://www.confluent.io/blog/exactly-once-semantics-are-possible-heres-how-apache-kafka-does-it/ | **S** | Idempotence plus transactions. Exactly-once holds *within* Kafka (consume-transform-produce) | It also shows that exactly-once ends at the system boundary |
| E4 | Richardson, "Pattern: Transactional outbox" (microservices.io) | web pattern | https://microservices.io/patterns/data/transactional-outbox.html | V | The outbox is written in the same transaction as the state. The relay may publish twice, so consumers must be idempotent | Intent records equal an outbox. It also shows that at-least-once plus an idempotent consumer is the practical ceiling |
| E5 | Saltzer, Reed, Clark, "End-to-End Arguments in System Design" | ACM TOCS 2(4), 1984 | https://web.mit.edu/Saltzer/www/publications/endtoend/endtoend.txt | V | Duplicate suppression and crash recovery are correct only at the endpoints. Lower layers give only performance | **This justifies S1/S2:** correctness must be judged by an external-state oracle, not by KV fingerprint or log consistency alone |

## 6. LLM-agent reliability, recovery and transactional semantics

| ID | Work | Venue / year | URL | Ver. | Summary | Relevance |
|---|---|---|---|---|---|---|
| A1 | LangGraph docs: persistence (checkpointers, threads) and durable execution | docs, accessed 2026-12 | https://docs.langchain.com/oss/python/langgraph/persistence | V (persistence) / **S** (durability modes) | Checkpointers persist thread state "for fault tolerance". The durable-execution page (search excerpt only) says to wrap side effects in tasks, workflows should be deterministic and idempotent, and modes are `exit`/`async`/`sync`. `async` can lose a checkpoint on crash | The de facto agent-framework baseline (B4 below). Its guarantee is replay-level, not exactly-once effect |
| A2 | Cemri et al., "Why Do Multi-Agent LLM Systems Fail?" (MAST) | arXiv 2503.13657. v3 listed as NeurIPS 2025 D&B (not independently confirmed) | https://arxiv.org/abs/2503.13657 | V | 14 failure modes in 3 categories from 1600+ traces. κ=0.88 | The **F8 confound**: most failures are design and verification, not infrastructure |
| A3 | Yao et al., "τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains" | ICLR 2025 | https://arxiv.org/abs/2406.12045 | V | Scored on the final database state against the goal state. pass^k reliability metric | State-based oracle and pass^k. Paper B should adopt both |
| A4 | Trivedi et al., "AppWorld" | ACL 2024 (Best Resource Paper) | https://aclanthology.org/2024.acl-long.850 | V | 9 apps, 457 APIs, 750 tasks. State-based unit tests that also detect **collateral damage** | A collateral-damage check gives the "unintended action" half of S2 |
| A5 | Zhou et al., "WebArena" | ICLR 2024 | https://arxiv.org/abs/2307.13854 | V | 812 long-horizon web tasks on self-hosted sites. 14.4% agent vs 78% human success | Too heavy for on-device. Low baseline success worsens the F8 confound |
| A6 | Ruan et al., "Identifying the Risks of LM Agents with an LM-Emulated Sandbox" (ToolEmu) | ICLR 2024 (Spotlight) | https://arxiv.org/abs/2309.15817 | V | LM-emulated tools. 36 toolkits and 144 cases of risky actions | LM-emulated tools are nondeterministic. Paper B needs **deterministic** mocks, so this is a contrast |
| A7 | Patil et al., "GoEX: Perspectives and Designs Towards a Runtime for Autonomous LLM Applications" | arXiv 2404.06921, 2024 (preprint) | https://arxiv.org/abs/2404.06921 | V | Post-facto validation, undo, damage confinement | The undo/compensation design space for agent actions |
| A8 | Chang & Geng, "SagaLLM: Context Management, Validation, and Transaction Guarantees for Multi-Agent LLM Planning" | arXiv 2503.11951 (v3 in PVLDB format; acceptance not confirmed) | https://arxiv.org/abs/2503.11951 | V | Saga-style compensation and checkpointing for multi-agent planning | Sagas for agents already proposed. Planning focus, not crash or device |
| A9 | Mohammadi et al., "Atomix: Timely, Transactional Tool Use for Reliable Agentic Workflows" | arXiv 2602.14849, 2026 (preprint) | https://arxiv.org/abs/2602.14849 | V | Progress-aware transactions over tool effects: buffer, compensate, or gate irreversible effects. Better clean recovery under injected faults | **Covers transactional tool execution for agents.** Per a search excerpt (S), its dedup is in memory, so a crash before persistence can duplicate |
| A10 | Balakrishnan et al., "LogAct: Enabling Agentic Reliability via Shared Logs" | arXiv 2604.07988, 2026 (preprint) | https://arxiv.org/abs/2604.07988 | V | Agent as a state machine over a shared log. Actions are logged before execution, with voters. Consistent recovery and "semantic recovery" by LLM over the log | **Covers the intent-before-effect log for agents.** Per a search excerpt (S), it argues for at-most-once rather than replay-based exactly-once |
| A11 | Li, "Where Does Exactly-Once Live? Model, Harness, and Tool-Contract Effects on Duplicate Side Effects in LLM Agents" | arXiv 2609.29095, 2026 (preprint) | https://arxiv.org/abs/2609.29095 | V | LIMBO sandbox: 6 services, 12 fault modes, 25,930 episodes, 9 models. Proves no verification-only policy achieves exactly-once under late commits without an in-flight bound. Idempotency keys cut duplicates from 28% to 4%. Agents claimed success in 90% of duplicate episodes | **Covers RQ1/RQ2's duplicate-effect question** for cloud-style tool faults. No crash, no KV, no device |
| A12 | Suneja et al., "Measuring Session State Recovery for Crashed LLM Agents" | arXiv 2612.00477, 2026 (preprint) | https://arxiv.org/abs/2612.00477 | V | Crash injection on τ-bench and AppWorld with deterministic self-hosted inference. A conversation snapshot with tool results recovers losslessly. Without it, 78% / 95% success at +22–25% tokens. **Excludes crashes during tool execution** | **Closest to B0/B1/B3.** It largely answers "is a transcript snapshot enough?" for crashes *between* tool calls. Search excerpt (S): KV snapshot mainly saves prefill time, and llama.cpp KV restore diverged under sliding-window attention |
| A13 | Zhang et al., "Promptly Crashed: Systematic Crash Consistency Testing for LLM Agents" (PromptCrash) | arXiv 2612.18011, 2026 (preprint) | https://arxiv.org/abs/2612.18011 | V | Cross-layer crash-state exploration that maps syscalls to tool calls. 185 crash-consistency bugs in coding agents. Durable snapshots remain vulnerable | Crash consistency of *file* effects. A method for fault-point enumeration |
| A14 | Mraz et al., "Tracking State Footprints: How Agents Can Transact" | arXiv 2610.03140, 2026 (vision preprint) | https://arxiv.org/abs/2610.03140 | V | Agents cannot be deterministically replayed after failure. Proposes state footprints and transactional interfaces | Supports the nondeterministic-replay argument. Vision only |
| A15 | Zhang, "Agent libOS: A Runtime Substrate for Capability-Controlled Self-Evolving LLM Agents" | arXiv 2606.03895, 2026 (preprint) | https://arxiv.org/abs/2606.03895 | V | A prepare-dispatch-settle protocol "exposes ambiguity and prevents blind replay". Durable causal log. No rollback of irreversible effects | The proposal's "reconcile open intents, never guess" rule already appears here |
| A16 | Sah et al., "UndoBench: Separating Task Competence from Recovery Capability in Tool-Using AI Agents" | arXiv 2610.05622, 2026 (preprint) | https://arxiv.org/abs/2610.05622 | V | 83.5% nominal completion vs 46.7% conditional recovery. Naive retry duplicated in 53% of trials. Results by fault timing: before mutation, partial mutation, after commit but before ack | **Its fault timings match the proposal's fault points**, and it measures idempotency and journaling baselines |
| A17 | Gupta, "AgentFaultBench: State-Verified Evaluation of Tool-Fault Recovery" | arXiv 2611.20711, 2026 (preprint, submitted to NAACL 2027 Industry) | https://arxiv.org/abs/2611.20711 | V | State-verified tool-fault recovery in LangGraph/CrewAI on GitLab | F5-type tool faults, state-verified |

**Seen but excluded (grey literature, not verified as research):** Hugging Face blog on local KV persistence; a "revenant" GitHub project on KV-recovery output drift; a personal blog on KV swap vs recompute on RDNA4; "Guardrailed Meta-Agent Loops" (arXiv 2609.12216, not fetched). These may be useful leads, especially on restore-vs-recompute *output divergence*, but are not cited.

---

## 7. (a) Comparison of the five approaches

| | Checkpoint/restart (C1–C9) | Execution replay / WAL (R1–R3) | Durable workflows (D1–D9) | KV restore (K1–K11) | Exactly-once tool execution (E1–E5, A9–A11) |
|---|---|---|---|---|---|
| **State recovered** | L1–L3 (whole process: model, conversation, task). No L4 | L2–L3 by re-execution or redo. L4 only if effects are logged | L2–L3 (journaled step results). L4 only via the activity contract | **L1 only** (model state); L2 must exist to recompute | **L4 knowledge** (did the effect happen?). Nothing else |
| **Handles ambiguous side effects (F7)?** | No. It restores a pre-effect belief, which is the output-commit problem (C5) | Partly. WAL records intent, but redo of an external effect needs idempotency (R1's pages are local) | No by itself. Activities are at-least-once; idempotency is the tool's job (D7, D8). Sagas compensate only if a compensator exists (D1) | No (silent on L4; proposal §4) | Yes, **if the tool cooperates** (keys, read-back). A11 proves verification alone fails under late commits; E5 says correctness only end to end |
| **Needs deterministic code?** | No (transparent) | Yes. Replay requires recorded nondeterminism (R2, R3) | Yes for orchestrator code (D6); nondeterministic steps must be journaled activities | No, but restore vs recompute may diverge when recompute is not bitwise-deterministic (S: A12 excerpt) | No |
| **Cost profile** | Large image (weights plus KV plus heap). Pause on dump. Write-heavy (C6–C8 reduce it) | Log per step (cheap). Recovery cost = re-execution; **for LLM steps this is prefill and decode time** | Log per step plus replay of the orchestrator (cheap). Activity results stored | Write KV (GB-scale per long context); restore is I/O-bound; recompute is compute-bound (K9) | A per-call key or lookup (cheap). Needs server state (E1: 24 h retention) |
| **On-device suitability** | Weak. CRIU/DMTCP/rr are Linux and x86-centric (C2, R2); a macOS/Metal equivalent is **not verified**. The image competes with the memory that is short | Good for the log. Replay of LLM steps is expensive under memory pressure (Paper A: recompute raises the peak) | Good conceptually (embeddable journals, e.g. a SQLite-style store). Frameworks are server-oriented | Good. Paper A verified it on Mac; K10 shows the same on M4 Pro | Good on the client. Depends on the remote tool |
| **Gap for LLM agents** | No notion of tool semantics. Coarse | LLM output is nondeterministic, so it must be *recorded*, not replayed (A14) | Treats the LLM as an activity: correct, but ignores model-state cost and device resources | Model state only. Says nothing about task or world state | Largely studied for agents in 2026 (A9–A11, A15, A16). Not studied under on-device crash or memory faults |

## 8. (b) Research gap beyond existing checkpoint and workflow systems (stated cautiously)

**Already covered. Do not claim as new:**
1. *Intent-before-effect logging plus idempotency keys plus reconciliation for agent tool calls.* Covered by A10, A15, A9 and A11, and classically by R1, E1, E4 and D7.
2. *Measuring duplicate side effects of agents under injected tool faults, broken down by fault timing.* Covered by A11 and A16.
3. *Transcript or conversation snapshot recovery after agent crashes.* Covered by A12 for crashes between tool calls on τ-bench and AppWorld. A12 reports that a snapshot including tool results is lossless there.
4. *A restore-vs-recompute policy for KV.* Covered for servers by K9, K6 and K8.
5. *Persisting KV to SSD on Apple-silicon edge devices for speed.* Covered by K10 and by Paper A.
6. *The argument that LLM steps are nondeterministic and must be journaled, not replayed.* Covered by A14 and implied by D6.

**Plausibly open** (no prior work found; absence not proven):
- **G1. The failure is resource-coupled.**
  - On a single unified-memory device, the fault (memory pressure, a kill) and the recovery (KV restore or recompute, log replay) draw on the same scarce resource.
  - Server work (K4, K8, K9) assumes a peer or a tier with free capacity.
  - No study was found that injects *real memory-pressure* faults (headroom-guard kills, co-tenant growth) into agent tasks and measures whether recovery itself re-triggers the fault (taxonomy F1, "blind retry" row).
- **G2. Three-layer validated resume with an end-to-end bar.**
  - The pieces exist separately: A12 recovers the conversation; A11 and A16 measure effects; Paper A verifies KV.
  - No work found validates L1 (bit-exact fingerprint), L3 (log) and L4 (reconciliation) *together* before resume, judged by an external oracle and ledger (E5).
  - Whether this integration is a research contribution or engineering is a real risk. It needs a measured failure that integration fixes and no single layer fixes.
- **G3. A recovery decision under device constraints.**
  - Choosing restore / recompute / transcript replay / replan / **defer** (wait for headroom) by measured headroom, prefill reserve and SSD write budget.
  - K9 decides by SLO and throughput on servers. Nothing found decides by *memory minimum* and crash risk.
- **G4. Mid-decode and mid-tool crashes with KV state.**
  - A12 explicitly excludes crashes during tool execution.
  - A11 has no crash (only tool faults).
  - The cross-product (process kill × fault point × KV state available or not) appears unmeasured.
- **G5. Trajectory fidelity after resume.**
  - Whether a resumed agent follows the *same* trajectory under restore vs recompute matters, because divergence can change the plan (F8 interaction).
  - Paper A's bit-exact restore gives a clean control.
  - Only grey literature and a search excerpt from A12 touch this.

**Caution.** G1 and G3 carry the novelty. G2 alone is likely judged incremental given A9–A16. If R2 baselines show that a transcript snapshot plus idempotency keys (prior art) already reach about 100% success with acceptable time under memory faults, the resource-aware contribution disappears. The paper would then be a negative or characterisation result, which the roadmap already allows.

## 9. (c) Baselines, failure models, metrics, candidate R1 experiments

### 9.1 Baselines

Keep B0–B3 from the proposal and add B4–B6. Each added baseline is anchored in prior art so that M1 is not compared only against strawmen.

| ID | Baseline | Anchored in |
|---|---|---|
| B0 | Restart the task from scratch | proposal |
| B1 | Transcript replay with KV recompute; re-issue the pending step | proposal; A12 "no-snapshot" arm |
| B2 | Verified KV restore only (Paper A K4), then continue | Paper A |
| B3 | Transcript plus tool-result snapshot, replayed; no side-effect log | proposal; **A12's lossless arm** (must be reproduced) |
| **B4** | Durable-execution journal, LangGraph `sync` or Restate-style: tool results journaled; the LLM call is an activity; no idempotency keys | D6, D7, D9, A1 |
| **B5** | B4 plus idempotency keys plus read-back reconciliation = **M1 built from prior art**, with a fixed recovery policy (always restore if a verified KV exists, else recompute) | A10, A11, A15, E1 |
| **B6** | B5 with a *resource-naive* policy that always recomputes, the server default | K9 contrast; Paper A R2 |

- The candidate contribution is then **M2 = B5 + a resource-aware decision (RQ3)**.
- Positive controls:
  - B5 with reconciliation disabled must show duplicates;
  - B2 with verification disabled must show silent wrong state.

### 9.2 Failure model and fault-injection points

Faults: process SIGKILL (no clean shutdown) and memory-guard kill, injected at:
- **P0** before the intent record;
- **P1** after the intent is durable, before dispatch;
- **P2** after dispatch, before the effect: in flight or **late commit**. Per A11, verification alone cannot be exact here, so the mock tool must support a bounded in-flight time;
- **P3** after the effect, before the acknowledgement (lost ack);
- **P4** after the ack, before the outcome record is durable;
- **P5** mid-prefill;
- **P6** mid-decode;
- **P7** during the KV checkpoint write (torn checkpoint; F3);
- **P8** during restore (crash inside recovery; repeated faults);
- **P9** real co-tenant memory growth crossing the Paper A headroom guard, causing a guard-initiated kill.

Also:
- transport **redelivery** of a tool request (A11's dominant duplicate mode);
- **partial batch** effects (a multi-item write half-applied; F5/F6).

Excluded: power loss and lid sleep (already forbidden by the Paper A guards); network (F4, later).

### 9.3 Metrics

Keep the proposal §6 metrics and add the following.
- **Outcome categories per attempt** (proposal §4), with Wilson 95% CIs.
- **False-success rate.** Share of episodes in which the agent reported success while the ledger shows a duplicate or omission (A11 found 90%).
- **pass^k across seeds** (A3), to separate infrastructure recovery from model inconsistency (F8).
- **Recovery-induced pressure.**
  - Minimum headroom and peak footprint *during recovery* against the failure-free run.
  - **Re-fault rate:** share of recoveries that trigger another guard event. This is the G1 metric.
- **Lost work.** Committed tool steps redone; tokens recomputed; joules not measured unless a validated meter exists.
- **Trajectory fidelity.** First-divergence token index and step-level plan divergence after resume, restore vs recompute vs uninterrupted (G5).
- **Overhead.** fsync count and bytes per step; normal-operation P95 latency (G-3); IOKit device bytes per task.

### 9.4 Candidate R1 experiments

R1 builds the harness and pre-registration only. It needs approval. Smoke runs only.

| # | Experiment | Purpose | Exit criterion |
|---|---|---|---|
| R1-E1 | Oracle and ledger validation against about 60 hand-labelled episodes over 3 task families (file edit, message outbox, KV API) | The S1/S2 oracle is correct | 100% agreement on the dev set; disagreements fixed before freeze |
| R1-E2 | Fault-injector reachability: each of P0–P9 plus redelivery is hit deterministically on a scripted (non-LLM) agent | The injector works and is deterministic | Every point reachable; same seed gives the same ledger |
| R1-E3 | Positive controls on the scripted agent: naive retry at P2/P3 duplicates; unverified restore at P7 is wrong | The tests have power | Duplicates and wrong states observed as designed |
| R1-E4 | Failure-free task success of the on-device model(s) on dev tasks, 3 seeds, pass^k (F8 baseline) | Recovery is scored only on tasks solvable without faults | Report only. Freeze the eligible task list |
| R1-E5 | Determinism smoke test: greedy decoding, uninterrupted vs KV-restore vs recompute resume at P6, small n | Measures G5 feasibility and whether replay can be assumed deterministic | Report only |
| R1-E6 | Logging overhead microbenchmark (fsync per intent/outcome; KV checkpoint write cost) under the Paper A guards and write cap | Sizes the G-3 budget before freezing | Report only |
| R1-E7 | Reproduce A12's B3-style lossless result on one task family with crashes *between* tool calls | Calibrates against prior art: if it fails, the harness is suspect | Matches A12 qualitatively |

- **Pre-registration content.** G-B, G-1 to G-4 and the RQ3 entry rule from proposal §7, revised to add B4–B6, the re-fault rate, the false-success rate and a G1-specific gate.
- **Example G1 gate:** M2's re-fault rate is lower than B6's, with the lower CI above 0, at equal success.
- **Proposed reorder.** Allow RQ3 entry when B5 (prior-art M1) leaves at least a 20% recovery-time gap to the oracle choice, **or** a re-fault rate of at least 5%. This replaces "after M1 passes G-2", since M1 is no longer the claimed contribution.

---

## 10. Reference count

- **Verified (V): 51.** C1–C8, R1–R3, D1–D9, K1–K6, K8–K11, E1, E2, E4, E5, A1 (persistence page), A2–A17.
- **Search-excerpt only or partially verified (S): 4.** C9 NVIDIA Snapshot / vLLM CRIU snapshot; K7 Continuum; E3 Confluent blog; A1's durability-mode details.
- Some per-paper details are marked (S) inside verified rows: the A9 in-memory dedup caveat, the A10 at-most-once stance, the A12 KV-divergence remark, the A2 NeurIPS venue, the K3 MLSys venue.
- **Not cited, unverified grey literature: 4.**
- **Main limitation of this review.** For the 2026 preprints (A9–A17, K8, K10, K11), only abstracts were read. Full-text reading of A11, A12, A16 and K9 is recommended before freezing the R1 pre-registration, because these four define the closest prior art.
