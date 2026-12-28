# Device-adaptive KV tiering: research design

> **Status update (2026-12-25, D23/D24).** The adaptive tiering controller sketched in §4–§5 (expected-cost rule, λ(t) shadow price) was never validated. Its pressure-adaptive part is closed: D21 on gemma, D23 on Qwen. §4–§5 are kept as historical hypotheses. §7 (readiness after P4-D6) is the current design guidance: a static allocator limit and a static, per-model KV budget with verified offload.

**Status:** design for future work. Written in P4-C, revised in P4-C1 (2026-12-22/23), in P4-C1-V (2026-12-23: §3, §6, §7, §7a) in P4-D0 (2026-12-23: §3, §7 and §7a) and in P4-D1 (2026-12-23: new §7 and §7a; the P4-D0 sections are kept as §7-P4D0 and §7a-P4D0, the P4-C1-V ones as §7-P4C1V).
- **Not implemented:** nothing here. The adaptive controller, RL and cross-device experiments are not started.
- **Where the numbers come from:** P4-B-V, P4-C, P4-C1 and P4-C1-V measurements on one machine (MacBook Air M5, 24 GB, LM Studio MLX, Gemma 4 E4B 4-bit). They are calibration examples, not hardware constants, and they say nothing about other devices.
- **Evidence labels:** *observed* means measured in P4-B-V/P4-C/P4-C1; *hypothesis* means not yet tested.

## 1. Problem and decision space

A personal LLM on one device serves several conversations, documents and agent tasks, and their reusable prefixes don't all fit in fast memory. For each reusable prefix p the system chooses:

| Action | Meaning | Cost now | Cost when p is reused |
|---|---|---|---|
| **KEEP** | Hold p's KV state in the fastest tier | Fast-tier occupancy (may evict others) | Restore from memory (lowest) |
| **OFFLOAD** | Serialize p's KV state to a slower tier (SSD) and free the fast tier | Serialization and write; SSD occupancy and write volume | Read, deserialize and restore |
| **EVICT** | Drop p | Nothing | Full recompute (prefill) of p |

The controller chooses per prefix, at each event that changes the picture: a request arrival, a dispatch, a store-budget change or a memory-pressure change. It chooses from expected cost, using the device's calibrated characteristics and the predicted reuse. The scheduler (P4-C, P4-C1) is a second lever. It decides *when* each prefix is reused, and so changes the reuse probability the tiering decision depends on.

## 2. Tiers

| Tier | Present on | Notes |
|---|---|---|
| Accelerator memory (GPU HBM/VRAM) | Discrete-GPU systems | Physically separate from CPU RAM; transfers cross PCIe |
| CPU RAM | Discrete-GPU systems | Holds offloaded KV; PCIe bandwidth bounds restore |
| **Unified memory** | **Apple Silicon** | CPU and GPU share one physical memory. **On a Mac there are no separate "GPU memory" and "CPU RAM" tiers**: the only distinctions are allocator state (wired, active, compressed, file cache) and whether an array is materialized |
| SSD | All | The LM Studio MLX engine already uses it: an unlinked temporary file of safetensors KV records (P4-C audit) |
| OS page cache | All (unmanaged) | Can make SSD reads memory-speed while it holds the data. On a Mac it consumes the same unified memory the fast tier would |
| Remote storage | Future extension only | Out of scope (latency, privacy) |

## 3. Controller inputs (each must be calibrated per device and model)

| Input | Definition | How obtained | This Mac (observed) |
|---|---|---|---|
| Calibrated capacity C | Store budget in MiB within which prefixes stay restorable | Runtime log plus a record-LRU replay against server-reported cached tokens (model B) | 1,792 MiB. Model B exact on 643/643 (P4-B-V), 864/864 (P4-C) and the P4-C1 evaluation (see the P4-C1 scheduling report) |
| Footprint s_p | Stored bytes of p | Record sizes × chunks (engine source, model shape) | 14 MiB per 256 tokens (store); 434 MiB per 8K prefix. A minimal standalone state is smaller (P4-C1 offloading-cost report) |
| Revisit probability π_p(H) | Probability that p is reused within horizon H | Online, from the access history (session recency and frequency) and the queue | **P4-D0 (Mooncake public traces, chronological holdout):** a logistic model on recency, frequency and gap features predicts reuse within 60 s with PR-AUC 0.142 against 0.106 for the best baseline (base rate 4.8%), ROC-AUC 0.76, ECE 0.004, 2.5 µs per call. The order holds under burstiness and a tool-agent shift. Absolute discrimination is modest: at 80% recall, precision is 8.5%, about the same as LRU. At 300 s, the rf table is best (0.365 vs 0.312 LRU); the logistic fit diverged there (`reports/P4D0_revisit_prediction.md`). P4-C1-V: losses among *future* arrivals were not forecastable from queue state (Yf precision ≤ 0.19) |
| Contention signal | Whether contention is present at a decision: queued work would lose residency, or a queued revisit already has | P4-C1-V HL256 on model B (queue simulation ∨ already-lost prefix) | P4-C1-V holdout FIFO runs: Yq precision 1.00, recall 1.00 (83/83); Y4 0.91 / 0.98; never on at low contention; ρ = 0.91. P4-C1 `queue`: recall 0.57 to 0.73 |
| SSD write cost t_w(s) | Serialize + write + fsync; durable with F_FULLFSYNC | Timed, own files | 8K state (239 MB): 28 ms with fsync, 120 ms durable; 4K: 21 / 86 ms. P4-D0 harness (Gemma-4-E4B, `save_safetensors` + fsync + SHA-256): 70 / 103 / 121 ms at 1K / 2K / 4K (56 / 112 / 164 MB). Every dirty append forces a full rewrite (about 30× the state growth) |
| SSD restore cost t_r(s) | Read (cold, verified non-resident) + deserialize + restore | Timed; cold verified with `mincore` | 8K: 22 ms (recently written) to about 50 ms (aged); 4K: 18–36 ms. Outputs bit-identical, 15/15. P4-D0 harness, cold: 15 / 21 / 29 ms unverified and 42 / 61 / 82 ms SHA-256 verified (1K / 2K / 4K); 1.9–4.5% of recompute; 15/15 identical |
| Recompute cost t_c(n) | Prefill of n tokens in the serving engine | Cold minus cached first-token time | 1.83 s (4K) and 3.89 s (8K) in LM Studio (P4-C1); the standalone prefill is slower (4.4 s / 11.2 s) |
| Memory pressure | OS pressure level, compressed and swap trend | P4-A sampler | Pressure stayed at 1 throughout. The available-memory estimate swings by 164 MiB SD at idle and about 1.5 GiB SD under load, so it is not a precise signal (P4-C1 profiler report) |
| SSD write volume | Bytes written by the engine | Per-process disk counters | The engine wrote 11.5–17.5 GB per P4-C1 session, 16–21 GB per P4-C session and 8.2–18.6 GB per P4-C1-V session (93 GB over the phase). An explicit llama.cpp slot save writes exactly its state size, every time (5 saves = 5.00×) |
| Fairness state | Waits, bypass counts, per-session service | Scheduler log | P4-C1 bounds: 20 s waiting override, 4 bypasses |

## 4. Expected-cost decision rule (sketch; hypothesis)

For prefix p with n_p tokens, stored size s_p and revisit probability π_p within horizon H:

```
cost(KEEP)    = π_p · t_mem(n_p)               + λ(t) · s_p · H
cost(OFFLOAD) = t_w(s_p) + π_p · t_r(s_p)      + μ · s_p
cost(EVICT)   = π_p · t_c(n_p)
```

- **λ(t)**, the shadow price of fast memory:
  - It is zero while the predicted working set fits C. In that case KEEP dominates and scheduling should stay FIFO, which is the P4-C1 gate's logic.
  - It rises with the predicted loss to other prefixes (from the capacity model) and with OS memory pressure.
- **μ:** the price of SSD occupancy and write volume (wear).
- **Choice:** the action of least expected cost, subject to hard constraints:
  - the capacity budget;
  - no deliberate swap;
  - the waiting-time and bypass bounds when tiering interacts with scheduling.
- **OFFLOAD beats EVICT iff** `t_w + π·t_r + μ·s < π·t_c`, i.e. **π > π\* = (t_w + μ·s) / (t_c − t_r)**. Measured on this Mac (μ = 0): π\* ≈ 0.7% (8K) to 1.1% (4K) with fsync writes, and 3.1% (8K) to 4.8% (4K) with durable writes and aged reads.

## 5. How scheduling and tiering combine (hypothesis)

- **Contention gate first.** P4-C1's gate uses the capacity model to detect when the queued work will lose residency. Outside contention, FIFO is the right order and KEEP the right action. Under contention, the controller can:
  - (a) reorder within fairness bounds (CA/CG), or
  - (b) OFFLOAD the prefixes the queue would evict, then restore them when their requests reach the head.
- **The fairness constraints are shared.** The same waiting override and bypass bound apply whether a prefix is protected by reordering or by offloading.
- **What has to be measured jointly:** the tiering gain depends on π, which the scheduling policy changes. Tiering and scheduling must therefore be evaluated together, on identical traces and with the same frozen capacity model.

## 6. What the current runtime allows

| Capability | LM Studio MLX (P4-C audit) | Needed for a controller |
|---|---|---|
| Automatic SSD offload and restore | Yes: internal LRU disk store, budget one `max_kv_size` (1,792 MiB here) | — |
| Observe residency | After the fact, from the server log (`cached_tokens` per request) | Per-request telemetry, ideally an API |
| Observe store usage and evictions | Sparse `disk usage` log lines (used MiB, records, lifetime evicted MiB) | Per-event counters |
| Explicit KEEP, OFFLOAD or EVICT per prefix | No client API | Pin, evict, export and import endpoints, or an engine-level policy hook |
| Configure store budget or tier | Not exposed | Budget control |

A controller therefore needs one of:
- a minimal API extension (pin, evict, export, import by prefix hash); or
- a backend with explicit slot save and restore.

**P4-C1-V audit** (`reports/P4C1V_backend_capability_audit.md`). Two installed backends were checked; both are observed on this Mac only.

| Capability | LM Studio MLX engine | llama.cpp `llama-server` (bundled with LM Studio) | MLX library (`mlx_lm`, engine Python) |
|---|---|---|---|
| Explicit save / restore | No | **Yes:** `/slots/{id}?action=save\|restore`; identical tokens 15/15; restore 1.6–6.7% of recompute | **Yes:** `save_prompt_cache` / `load_prompt_cache`; identical 15/15 (P4-C1) |
| Explicit release | No | **Yes:** `action=erase` frees pool cells. **The process footprint does not shrink** (preallocated pool) | **Yes:** drop + `mx.clear_cache()` frees 112–228 MiB (P4-C1) |
| Implicit eviction | Internal LRU disk store | Silent eviction of other slots when the unified pool is full (visible only as a full re-prefill) | None (the caller owns every cache) |
| Isolation | — | Per slot; verified 15/15 | Per cache object |
| Capacity control | Not exposed | `-c`, `--parallel`, `--kv-unified(-per-slot)`, `--cache-ram` at start; no runtime resize | `mx.set_memory_limit` / `set_cache_limit` (not exercised) |
| Serves the study model (Gemma 4 E4B) | Yes | **No** (needs a GGUF; tested with Qwen2.5-0.5B) | Yes |
| Is a server | Yes | Yes | **No** (library; would need a minimal serving loop) |

No backend has all of: a server API, the study model, and OS-level reclamation.

Until one does, the levers are request order (P4-C/P4-C1 scheduling) and prompt layout.

## 7. Readiness after P4-D6 (`docs/P4D6_PROTOCOL.md`; D23)

Second model: Qwen3-VL-8B 4-bit (36 full-attention layers; KV = 36 MiB + 144 KiB/token, 9× gemma), same Mac, MLX 0.32.5, `set_cache_limit(512 MiB)` before load. The Δ5 request projection stops any request predicted to leave < 4,608 MiB of headroom after its KV growth plus a 1,362 MB prefill reserve.

| Component | P4-D6 decision | Evidence |
|---|---|---|
| Allocator bound (A1) | **NO-GO as coded**; bound replicates, survival untested | Default cache 3.0–3.6 GB within 15–38 s with no co-tenant; C512 held about 513 MB but was stopped by Δ5 under 1.5–2 GiB co-tenants (gemma C512 would be too, post hoc) |
| KV scaling | **CONDITIONAL GO** | Live KV 1.4–2.6 GB in 3–5 states; KV growth alone stopped 5 of 9 unbounded runs |
| Static KV management | **NO-GO** | No policy survives the WA co-tenant blocks under Δ5. Bounded policies last 1.5–3× longer |
| Offload vs recompute | latency yes; writes fail | P95 0.47 [0.32, 0.76]; 3.7–6.0 GB of writes per run |
| Adaptive (D2R) | **NO-GO** | Detector never ON before KV growth ended the run (3/3) |
| Recovery | **GO** | 56 verified restores, 18/18 faults, 0 silent wrong |

**What P4-D6 changes in the design:**
1. The runtime configuration is unchanged: cache limit before load, plus a static KV budget with verified offload.
2. **The KV budget must be sized per model.** On full-attention 8B models a 512 MiB budget holds about one state, and offload writes become a real SSD cost (GBs per minute of agent work).
3. **On a 24 GB device, an 8B full-attention model cannot share memory with a 2 GiB co-tenant inside the 4.6 GB margin, whatever the KV policy.** Admission (session count and prompt length) and model choice are the levers, not KV control.
4. **OS-pressure-reactive KV control is ruled out on both models** (D21, D23).

## 7-P4D5. Readiness after P4-D5 (`docs/P4D5_PROTOCOL.md`; D21) (historical)

All under `mx.set_cache_limit(512 MiB)` set before load (gemma-4-E4B 4-bit, MacBook Air M5 24 GB).

| Component | P4-D5 decision | Evidence (frozen gates) |
|---|---|---|
| KV scaling | **NO-GO** | Live KV = 20 MiB + 16 KiB per token per state (24 of 42 layers hold KV; 20 are 512-token windows): 1 GiB ≈ 60K resident tokens vs 6.5 GB of weights. Agent workload WA (seeds 81–83, P4-D4 co-tenants): UNB had 1 trip and 1 margin miss, at 838 and 987 MB of live KV (< 1,024 MB materiality). Phase E trips at 190–442 MB of KV. Minima are set by 2 GiB co-tenants + prefill transients (1.7–3.1 GB) + background memory |
| Static KV management | **CONDITIONAL GO** | OFF512 (512 MiB live-KV budget, verified SSD offload) is the only policy with 0 trips and the 4,608 MiB margin in 3 / 3 seeds. P95 vs UNB 1.68 [0.58, 2.43], not shown non-inferior (run-position noise); P50 1.12; goodput 0.95; 1.23 GB of writes per run |
| Offload vs recompute | **Offload wins** | Restore 80–230× faster than recompute (1K–16K tokens), bit-identical. Matched P95 0.20 [0.05, 0.49], miss TTFT 0.05×. Recompute-based bounds (CAP6, LRU512) also *lower* minimum headroom (re-prefill transients) and saturate |
| Adaptive necessity | **NO-GO** | Phase D not entered (N1 and N2 false): no material latency, throughput or write cost of the best static policy left to recover |
| Recovery correctness | **INCONCLUSIVE as coded** (corrected: CONDITIONAL GO) | 95 / 95 restores fingerprint-equal; 18 / 18 injected faults recovered (control without verification: 3 / 3 silent wrong); weights intact. Two false re-check alarms from a version-bump defect; recompute-numerics token differences only |
| Overall continuation | **NO-GO** | Close dynamic memory-controller development; move to paper readiness |

**What P4-D5 changes in the design:**

1. **Runtime configuration:**
   - `set_cache_limit(512 MiB)` before load;
   - a static live-KV budget (512 MiB) with LRU victims offloaded to SSD in the verified compact format;
   - verified restore on a miss; recompute only as the fallback.
2. **Never use recompute as the miss path** on this device. It is 20× slower per miss, and it adds the largest transient when memory is tightest.
3. **The residual risk is the prefill transient under co-tenants, not KV.** The next levers are static and outside KV management (untested):
   - prefill chunk size, or last-position-only logits (1 GiB of logits per 2,048-token chunk);
   - deferring long prompts while a co-tenant holds memory.
4. **No adaptive (pressure-reactive) KV controller is justified** for this model and device. Re-open only on a device or model where live KV is a large share of memory, for example a model without KV sharing or sliding windows, or a ≤ 16 GB machine.

## 7-P4D4. Readiness after P4-D4 (`docs/P4D4_PROTOCOL.md`; D20) (historical)

| Component | P4-D4 decision | Evidence (frozen gates) |
|---|---|---|
| Fixed-limit enforcement | **GO** | `mx.set_cache_limit(L)` (MLX 0.32.5) bounds only unused pooled buffers. The cache sits at L except for one freed buffer (≤ 0.98 GB: full-sequence logits) until the next allocation. E1a and E1b pass for 256 MiB, 512 MiB, 1 GiB and 2 GiB in Phases B, C and E. Settable before model load, minimum 0, process-local |
| Memory stability | **GO** | W1 (the P4-D3 workload): default 4 / 4 guard trips at 21–34 s with no co-tenant; C256, C512 and C1024 0 / 12 with identical co-tenant exposure; C2048 3 / 4 (co-tenants). No swap growth or pressure warn in any run. Only C512 kept the frozen ≥ 4,608 MiB margin in every W1 run |
| Latency and throughput | **GO** | W2r2 matched (n = 281): C512 P95 TTFT 1.014 [0.897, 1.069]; co-tenant blocks 0.978 [0.853, 1.076]; throughput 1.011 [1.004, 1.017]; per-request service time 0.99. Every limit passed L1, L2 and T1 |
| Correctness | **GO** | 6,304 output comparisons, 0 mismatches; 2,494 live-KV and 55 weight checks equal; 100 / 100 restores, C0 (cache disabled) included |
| Overall | **GO** | Recommended limit: **512 MiB** (frozen selection rule) |

**What P4-D4 changes in the design:**

1. **Make a fixed cache limit the runtime default.**
   - Set `mx.set_cache_limit(512 MiB)` before the model loads.
   - Any limit ≤ 1 GiB removed the default's failure mode; 2 GiB did not keep the margin on this 24 GB machine.
   - The 256 / 512 / 1024 MiB ordering of the margin is within background-memory noise, except that 1 GiB consistently leaves about 0.5 GB less.
2. **A cache limit is not a memory bound.**
   - Active memory (weights 6.5 GB + temporaries + KV) still peaks at 8.1–8.4 GB on W1, whatever the limit.
   - Remaining risk comes from active peaks and co-tenants, which only workload or KV-budget control can address.
3. **A cross-layer controller is now testable without the allocator confound,** but not yet justified by evidence. With the cache bounded at 512 MiB, unused cache is no longer the dominant lever, and P4-D2 showed KV shedding to be a small one (360 MB).
   - A controller is worth testing only where active memory or KV grows large relative to headroom: longer contexts, more sessions, or a smaller machine.

## 7-P4D3. Readiness after P4-D3 (`docs/P4D3_PROTOCOL.md`; D19) (historical)

| Component | P4-D3 decision | Evidence (frozen gates) |
|---|---|---|
| Allocator characterisation | **CONDITIONAL GO** | MLX 0.32.5 semantics verified from the installed headers and by measurement: clears are complete, OS-visible and integrity-safe (K1–K4). The default cache grows 640–670 MB per new-size prefill (about 4 GB per 4K recompute) and is not reclaimed by the OS. K5 (external-competition step at 2 GiB) failed in both runs |
| Pressure-triggered clearing | **NO-GO** | The P4-D2 detector measures *external* pressure and never fired before the default allocator breached the 4 GiB headroom margin by itself (25–45 s, 3 / 3 seeds). C is therefore identical to A. A headroom-aware trigger (CS) and periodic clearing survived 4.8–7.9× more requests but still tripped under 2–3 GiB co-tenants (3 / 3). No swap or warn in any primary run (the guard stops first). No latency or throughput cost from clearing |
| Cross-layer controller | **NO-GO (not eligible)** | Phase E not run |
| Correctness | **GO** | 0 token mismatches; 123 / 123 KV fingerprints; weights intact |
| Overall | **NO-GO** | Clearing NO-GO |

**What P4-D3 changes in the design:**

1. **Bound the allocator statically.**
   - `mx.set_cache_limit(1 GiB)` (secondary comparator L, exploratory) gave 0 / 3 trips and 707 / 707 requests served, with no measurable latency or throughput cost.
   - Cache stayed ≤ 1.06 GB, footprint ≤ 10.2 GB, headroom ≥ 4.6 GB.
   - A static bound, not a reaction, is the candidate default; it needs a confirmatory study.
2. **Self pressure and external pressure need different signals.**
   - Keep the P4-D2 detector for external pressure: 0 s false-on time here too, while our own cache swung by about 6.7 GB.
   - Use headroom (total − non-reclaimable), not "available", for self pressure. Available memory read 6 GB at the swap onset.
3. **The KV budget is the smaller lever.** About 360 MB of KV sits against up to 6.7 GB of unused allocator cache. Re-test KV shedding only on top of a bounded allocator.

## 7-P4D2. Readiness after P4-D2 (`docs/P4D2_PROTOCOL.md`; D18) (historical)

| Component | P4-D2 decision | Evidence (frozen gates) |
|---|---|---|
| Pressure detection | **GO** | The detector is a median of 8 samples of external non-reclaimable use. It turns on at a rise ≥ 1 GB held for 4 samples, and off at ≤ 0.5 GB held for 8. Its baseline adapts slowly (τ = 120 s) and is frozen while on. On 3 holdout traces of real gemma inference with real co-tenants: **0 false triggers** over inference, idle and CPU co-tenants, against 139 for the P4-D1 rule; precision 1.0; **18 / 18 events**; median 2.0 s from the co-tenant reaching 1 GiB; recovery in 3 s. Absolute headroom (recall 0.007) and the kernel pressure level (recall 0.001) fail as detectors. Combining them adds a false trigger. Online, the detector in shadow mode made 0 false episodes under every policy |
| Reaction (controller) | **NO-GO** | 0 false sheds against 97 for P4-D1; budget at the floor 1.5–2.5 s after 1 GiB; shedding returned 2.2× the freed KV bytes to the OS (allocator cache). But P95 TTFT is 1.03× P4-D1 (CI upper 1.38) and 1.35× a fixed budget; writes are 0.87× P4-D1. B_min was below the protected sessions' size (C2), recovery took up to 12.3 s (C3), and LRU's runs had two safety events (E7). With co-tenants up to 3 GiB, no policy that persists its state reached kernel warn or grew swap, so shedding had little to protect |
| Recovery | **NO-GO by the frozen E5 code; every recovery check passed** | Phase F: 35 / 35 injected failures served correctly: missing, truncated, corrupted delta or base, I/O error, pressure during restore, pressure gone during offload. 0 silent wrong; the unverified control was 5 / 5 silent wrong. Controller: 954 / 954 restores fingerprint-matched. E5 as coded also counts LRU's 183 unserved requests |
| Overall readiness | **NO-GO** | Reaction NO-GO |

**What P4-D2 changes in the design:**

1. **The noise source.** Under inference, Metal moves our own MLX memory between wired and anonymous pages, and the footprint swings by about ±1.5 GB. A useful external-pressure signal must be robust to this: a median, a magnitude threshold well above the noise, persistence and hysteresis. Near-atomic sampling does not help, because the skew was already 0.
2. **The lever that matters on this device is the MLX allocator cache, not the KV budget.**
   - Under recompute-heavy load (LRU) the cache grew from 2.5 to 4.2 GB and drove pressure warn and +806 MB of swap.
   - A 360 MB KV budget is too small against an 8 GB process to move system headroom by more than about 0.2 GB.
   - The next controller should bound `mx.set_cache_limit` and clear the cache on pressure, beside the KV budget.
3. **Size the reaction from the workload:**
   - B_min ≥ the protected set (here up to 132 MB);
   - cooldown plus ramp well inside the recovery allowance.
4. **Test where shedding can win:** long contexts or many sessions, so KV is large relative to the footprint, and co-tenants that push a fixed budget into warn or swap.

## 7-P4D1. Readiness after P4-D1 (`docs/P4D1_PROTOCOL.md`; D17) (historical)

| Component | P4-D1 decision | Evidence (frozen gates) |
|---|---|---|
| Revisit prediction (decision value) | **NO-GO** | Phase B (simulation): the cost-aware rf600 policy beats reactive-only by 0.8–0.9% of net cost at λ = 0.5 and 2 s/GB (gate ≥ 3%), and does not differ from recency. At λ = 8 it wins only by not writing, and misses 465 reuses against 84. Phase E (measured): PRED_REACT / REACT bytes 0.956 (gate ≤ 0.70). The oracle bound is 6–34% lower net cost and 89% fewer bytes, so the headroom exists but history features do not reach it |
| Incremental persistence | **CONDITIONAL GO** | Rotating sliding-window caches reconstructed bit-exactly, including after decode. Deltas are 6.43 MB per 112-token turn against 46–96 MB for FULL (write amplification 1.0 vs 7–15). COMPACT restores are 1.2–1.4× FULL and ≤ 1.3% of recompute. Verified damage: 28 / 28 detected and recovered (18 by partial restore). In the controller trace, bytes fell only 15% (E6 fail): most offloads are a session's first |
| Resource-aware control (real OS signal) | **NO-GO** | It responds to a real 2 GB co-tenant within 1–1.5 s, and the footprint falls by 84–100% of the shed bytes (D1 3/3). But it is not specific: background drift of 0.1–0.6 GB lowered the budget with no co-tenant (D2 fail). Under inference the signal's SD of about 0.7 GB pinned the budget at its floor for 55–68% of steps |
| Recovery | **GO** | Phase E: 0 failed and 0 wrong outputs with verification, against 10–12 wrong outputs per unverified policy. 20 / 20 damaged restores were detected and recovered (2 by partial restore). Phase C: 28 / 28 damaged files detected, with 0 silent wrong states. Without verification, flips were restored silently (2 / 2 primary, 6 / 6 smoke) |
| Overall readiness | **CONDITIONAL GO** (frozen rule) | E2 (PRR / LRU P95 0.969, CI upper 1.17) and E5 (5.7 ms P99 as frozen; 0.44 ms for pure decision steps) fail; prediction and resource control are NO-GO; no safety failure |

**Where the remaining research is:**

1. **A specific pressure trigger.**
   - Use absolute headroom, or the kernel pressure level, together with a load-aware noise model, instead of loss relative to a baseline.
   - Sample the counters and our own footprint as close to atomically as possible, or sample only between operations.
2. **Reuse signals beyond access history**, from personal-device traces, an explicit "conversation open" state, or application hints. The oracle shows the value: most writes are for sessions that never return.
3. **Incremental persistence where sessions are offloaded repeatedly.** The format is correct and cheap per turn. Its value depends on the offload pattern; a "persist delta in the background, then evict" policy is the natural next test.

### 7a-P4D1. The persistence formats on the P4-D1 MLX harness (`experiments/p4d1/kvdelta.py`)

| Format | Per-turn bytes (112-token turn) | Restore after 8 turns (1K / 2K / 4K, warm, verified) | On disk vs FULL | Correctness |
|---|---|---|---|---|
| FULL | 46 / 63 / 96 MB | 23 / 34 / 48 ms | 1.0× | bit-equal |
| CHUNKED (256-token chunks for full-attention layers) | 24.5 MB | 23 / 31 / 48 ms | 1.0× | bit-equal; limited by the 20 rotating layers |
| APPEND | 6.43 MB | 51 / 75 / 107 ms | 2.1–2.4× | bit-equal |
| COMPACT (base every 4 deltas) | 11.5 / 13.6 / 17.8 MB mean (6.43 median) | 32 / 41 / 54 ms | 1.1–1.3× | bit-equal |

## 7-P4D0. Readiness after P4-D0 (`docs/P4D0_PROTOCOL.md`; D16) (historical)

| Component | P4-D0 decision | Evidence |
|---|---|---|
| Revisit prediction | **GO** (frozen gates B1–B5), modest in absolute terms | 60 s PR-AUC 0.142 vs 0.106 best baseline; every paired CI > 0; holds under burstiness and a workload shift. At high recall it is no better than LRU |
| MLX KV control (KEEP / OFFLOAD / RESTORE / EVICT / RECOMPUTE) | **GO** (C1–C6) | bit-identical restores 15/15; isolation 4/4; OS-visible release 82–100% of state after `clear_cache`; verified restore 2–5% of recompute; every injected failure detected and recovered |
| Minimal controller (ablation) | **CONDITIONAL GO** (D2, D3, D5 pass; D1 and D4 fail) | Reactive offloading gives pooled P95 0.66–0.68× LRU, and recovery gives 0 failed or wrong outputs. Prediction cut writes by only 4% at λ = 2 s/GB |
| Recovery | **GO** | unverified restores served bit-flipped state silently (5–7 wrong outputs) and lost 1 request; verified restore with recompute fallback gave 0 / 0 |

**Where the remaining research is.**
- **Mechanism.** On this harness, KEEP, OFFLOAD, RESTORE, EVICT and RECOMPUTE are explicit, correct and measured. The remaining mechanism gaps are engineering: no server interface, no delta (append-only) state format, and no OS pressure signal wired in.
- **Prediction.** In the simulated λ sweep, perfect 300 s revisit knowledge would cut offload writes by about 88% at nearly the same revisit latency (0.71 GB vs 5.8 GB; 0.22 s vs 0.19 s). The frozen rf predictor gives no intermediate operating point: writes and latency jump together between λ = 2 and λ = 4. The value of the Predict stage therefore depends on better short-horizon reuse prediction. Personal-device traces would be the next data source; the public datacenter traces lack them.

### 7a-P4D0. The five actions on the P4-D0 MLX harness (historical)

| Action | Interface (`experiments/p4d0/kvctl.py`) | Measured cost (Gemma-4-E4B, this Mac) | Correctness evidence | Remaining blockers |
|---|---|---|---|---|
| KEEP | arrays referenced by the store | 0 (resident); 56 / 112 / 164 MB per 1K / 2K / 4K state | isolation 4/4, Δlogit 0 | the budget is enforced by the controller; no OS-pressure feedback |
| OFFLOAD | `save_safetensors` + fsync + SHA-256; release + `mx.clear_cache`; skip-clean when an intact same-version file exists | 70–121 ms write; OS footprint drop 82–100% of state (median; noisy) | file and process byte counters agree; skip-clean 1.00× vs naive 5.00× | full rewrite on every dirty append (about 30×); a logical release alone frees nothing to the OS |
| RESTORE | SHA-256 check → `mx.load` → `from_state`; typed errors | 42 / 61 / 82 ms cold, verified | 15/15 identical from verified-cold files | unverified restore silently serves bit-flipped payloads |
| EVICT | drop + delete file + `clear_cache` | under 1 ms plus `clear_cache` | memory returns as for OFFLOAD | — |
| RECOMPUTE | prefill the full token history | 0.93 / 1.98 / 4.29 s (1K / 2K / 4K) | the reference computation | — |

## 7-P4C1V. Readiness (P4-C1-V, `docs/P4C1V_PROTOCOL.md` §9.5): NO-GO under the frozen rule (historical)

| Component | P4-C1-V decision |
|---|---|
| Contention prediction (HL256) | **GO** (present contention; not a forecaster of future arrivals) |
| Contention-gated scheduling | **NO-GO** for HG and for the CG replication: the pooled HS P95 ratio is 0.925 (upper 1.017) against the ≤ 0.90 bar. Every other gate passed; all 5 HS traces improved (geometric mean 0.74) |
| Programmable KV cache | **CONDITIONAL GO** (llama.cpp slot API correct and cheap; no OS-level reclamation; not the study model) |
| Profiler | CONDITIONAL GO (0.30% of a core; LM Studio eviction only estimated) |
| SSD offloading cost | GO (P4-C1, carried forward) |

**Why NO-GO:** the frozen rule makes readiness NO-GO when 9.2 is NO-GO for both gated policies. The failed component is the pooled-P95 scheduling criterion, not the tiering mechanics.

### 7a-P4C1V. The three actions after P4-C1-V (historical)

| Action | Interface available | Measured cost (this Mac) | Correctness evidence | Remaining blockers |
|---|---|---|---|---|
| **KEEP** | llama.cpp: keep the slot (no call; `prompt_n` = 1 on reuse). MLX library: keep the cache object. LM Studio: implicit only | Reuse: 5–6 ms (llama.cpp 0.5B); 0.37–0.44 s first token on an LM Studio hit (P4-B) | Model B exact on LM Studio (704/704); llama.cpp isolation 15/15 | No pin on LM Studio. llama.cpp may silently evict a "kept" slot under pool pressure. No per-slot residency query in this build |
| **OFFLOAD** | llama.cpp `save` + `erase` → `restore`. MLX `save_prompt_cache` + drop + `clear_cache` → `load_prompt_cache` | llama.cpp: save 3–7 ms; cold restore 1.8–22 ms (1–4K, 0.5B; 12.3 KB per token). MLX/Gemma (P4-C1): 8K write 28 ms (120 ms durable), restore 22–48 ms | Tokens identical 15/15 (llama.cpp) and 15/15 (MLX); cold reads verified 30/30 | llama.cpp frees pool cells, not memory. MLX path has no server. The study model is not on llama.cpp. Every save writes the full state (no incremental save) |
| **EVICT** | llama.cpp `erase`. MLX drop + `clear_cache`. LM Studio: internal LRU only | Recompute: 115 / 250 / 586 ms (llama.cpp 0.5B, 1/2/4K); 1.83 s / 3.89 s (LM Studio Gemma, 4K/8K) | Recompute is the reference computation | None for llama.cpp/MLX; LM Studio has no explicit evict |

**Status of the actions.** KEEP, OFFLOAD and EVICT each have an interface, a measured cost and correctness evidence. That holds on llama.cpp for a 0.5B model, and on the MLX library (with P4-C1 data) for the study model. They have not been implemented as a controller, and nothing here tests a policy that chooses between them.

## 7-P4C1. Readiness (P4-C1, protocol §9.5): INCONCLUSIVE under the frozen rule (historical)

| Component | Decision |
|---|---|
| Contention prediction | CONDITIONAL GO (recall 0.57 < 0.60) |
| Contention-gated scheduling | GO |
| SSD offloading cost | GO (OS-cold verified; device cache bounded) |
| Residency-control path in the runtime | None (no pin, evict, size, export or import) |

The frozen rule makes GO and CONDITIONAL GO depend on a GO-level predictor, so the outcome is INCONCLUSIVE.

**What is missing:**
- (a) a reuse/revisit model with higher recall: the history variant reached 0.86 but was not the frozen gate;
- (b) a runtime control path, either a minimal engine extension or a backend with slot save and restore.

## 8. Cross-device evaluation plan (future; not authorized now)

**Goal:** show whether the controller's decisions transfer across memory architectures once each device is calibrated. One MacBook proves nothing about other devices.

| Device class | Tiers | What differs | Calibration needed |
|---|---|---|---|
| Apple unified memory (this MacBook Air M5; later the Mac mini) | Unified memory, page cache, SSD | No PCIe hop. The page cache competes with the KV store for the same memory. Fanless thermal limits (Air) vs active cooling (mini) | Capacity sweep, cold/warm SSD restore, recompute, the thermal and first-after-idle profile |
| Discrete-GPU workstation (for example a CUDA GPU with 8–24 GB VRAM) | VRAM, CPU RAM (pinned), SSD | A VRAM↔RAM transfer over PCIe gives a third tier. Recompute is much faster, so π\* shifts | The same, plus PCIe transfer cost and pinned-memory limits |

**Plan:**
1. **Calibrate each device** with the fixed benchmark (the P4-B-V template, plus the P4-C1 offloading-cost script ported to the backend):
   - capacity sweep across the cliff;
   - {cold, cached, offloaded} × 3 lengths × 5 repetitions;
   - verified cold reads.
2. **Replay offline** on synthetic multi-session traces (dev and held-out seeds): LRU, CG and KEEP/OFFLOAD/EVICT under the calibrated cost model. Report the predicted gain per device.
3. **Freeze a protocol** per device: thresholds come only from the device's calibration data, never from its held-out traces.
4. **Run live** on a backend that exposes the required controls, with the P4 safety guards (one request in flight unless a concurrency protocol is approved).
5. **Compare across devices** on decision agreement and realized latency, not raw latency: the devices differ by design.

RL is out of scope until a deterministic cost-based controller has been shown to work.
