# P4-A Protocol — Resource Probing and Observability

**Status:** development protocol. Written 2026-12-21, before the P4-A development run. The review criteria in §7 were fixed before any P4-A data existed.

**Scope:** development data only. There is no held-out set, confirmatory test or freeze in P4-A. It ends at the P4-A development gate (§8).

## 1. Purpose

P4-A builds a lightweight monitoring layer over the whole Personal LLM pipeline and characterises, on development workloads:
- what each component costs in memory, latency and CPU;
- how reliably each signal reflects the resource state it is meant to report;
- what the monitoring itself costs.

It answers which signals a later controller could use as inputs. It does not build that controller.

It also carries one finding forward from P3-R: memory pressure did not degrade latency within the tested safe range. P4-A does not assume otherwise.

## 2. Platform (unchanged)

| Item | Value |
|---|---|
| Machine | MacBook Air, Apple M5 (10 cores), 24 GB unified memory |
| Runtime | LM Studio, MLX engine |
| Models | `google/gemma-4-e4b`, 32K context, parallel 1, temperature 0, 128 max tokens; `text-embedding-nomic-embed-text-v1.5` |
| Pipeline | P3-K baseline (closed at D4): retrieve every turn, 4096 evidence tokens, 25/75 memory/document split, memory-augmented document query, dense FAISS Flat. Local SQLite LTM. |
| Not used | Paid APIs, cloud, root. |

## 3. Monitoring layer

The code is in `src/adaptive_memory/runtime/observability.py`. It extends the validated P3-R sampler; nothing is duplicated.

### 3.1 Provenance classes

Every metric is registered in `METRICS` in one of three classes:

| Class | Meaning |
|---|---|
| **measured** | Read directly from an OS or runtime interface. |
| **inferred** | Derived from measured values by a stated rule. |
| **unavailable** | No user-level interface exists. Never filled in. |

### 3.2 System-level sources (no root)

| Source | What it provides |
|---|---|
| `host_statistics64` | Page counts (free, active, inactive, wired, compressor) and cumulative page-ins/outs and swap-ins/outs. |
| `sysctl` | Memory pressure level and swap usage. Swap growth is computed from the sampler start. |
| `psutil` | System CPU and system disk I/O (IOKit block-storage counters). |
| AGX accelerator `PerformanceStatistics` | GPU device, renderer and tiler utilisation, and the GPU driver's memory counters. Read in-process through IOKit, with `ioreg` as a fallback. Undocumented and **system-wide**. |
| `NSProcessInfo.thermalState` | A coarse OS thermal state, not a temperature. |
| `pmset` | Power source, battery, adapter and Low Power Mode. |

### 3.3 Component level

**Process attribution** uses `proc_pid_rusage` (`phys_footprint`, resident size, disk I/O) and psutil CPU:

| Component | Process |
|---|---|
| LLM runtime | LM Studio `llmworker.js` |
| Embedding model | `embeddingworker.js` |
| LM Studio app and helpers | the remaining LM Studio processes |
| Pipeline | the experiment process itself, which holds short-term memory, the SQLite LTM and the FAISS store |
| Controlled background allocator | the P3-R allocator process |
| Background applications | every other readable user process; root-owned processes are not readable without root |

**In-process components** are attributed by:
- the footprint delta when the component is opened;
- on-disk bytes;
- analytic size (FAISS: n × 768 × 4 bytes);
- a separate scaling probe (`experiments/p4a/components.py`) that runs each component and size in a fresh subprocess.

**KV cache:**

| Signal | Class |
|---|---|
| Cached tokens per request (server log `Prompt cache restore`) | measured |
| Prompt-cache disk store: used MiB, cap, records, lifetime evicted MiB (server log `VLM prompt cache disk usage`) | measured |
| Expected cached tokens from the frozen P2-G record-level estimator | inferred |
| KV-cache physical bytes; eviction in RAM | unavailable; eviction in RAM is only inferred, from cached-token shortfalls |

### 3.4 Rules

- **Different interfaces are never added.** The LLM worker's footprint already contains its Metal allocations. The GPU driver's memory counters view the same pages again.
- **Short-prefix reuse is not an eviction.** The server restores whole 256-token chunks (P2-G). A shared prefix under 256 tokens restoring 0 tokens is expected behaviour.

### 3.5 Request level

Every request row records:
- workload and session ID; prompt and output tokens;
- cached and uncached tokens (server log) and expected cached tokens (P2-G replay);
- retrieval stages: LTM read, LTM rank, document search, query and expansion embedding, number and time of embedding calls;
- streamed TTFT, E2E and TPOT;
- accuracy (P3-K normalised scorer);
- errors, retries and skips;
- resource windows before (1 s), during and after (1 s) the request.

### 3.6 TTFT rule (P2-C/P2-F)

Streamed TTFT includes an output-dependent server holdback. Therefore:
- TTFT without holdback comes from separate non-streamed `max_tokens = 1` probes on cold prompts in W1;
- E2E is the primary latency for W2–W6;
- streamed TTFT is reported only for comparisons with matched output.

### 3.7 Rates

| Probe | Rate |
|---|---|
| Fast loop (system, components, GPU, thermal, disk) | 4 Hz |
| Process scan and LM Studio PID refresh | every 5 s, on a second thread |
| Power | every 15 s |

## 4. Workloads (development)

**Data:**
- P3-K development users k-00 to k-03, with their 24-question sessions;
- the P3-K development corpus (default seed, 40 documents);
- W1 filler text drawn from that corpus.

**Sessions:**
- Every W2–W6 session starts with a unique session line, so no session reuses another's prompt cache. This removes the cross-arm carry-over found in P3-K k6gen.
- Every session also starts with empty embedding caches.
- The workload order is rotated across users.

| ID | Workload | Design |
|---|---|---|
| W0a | Idle, nothing loaded | 30 s |
| LC | Load/unload cycles | LLM × 3, then embedder × 3 (8 s settle each). Records wall time, footprint, available memory, GPU driver memory and worker exit. |
| W0b | Idle, LLM + embedder loaded | 60 s |
| EMB | Embedding micro-benchmark | 20 fresh single queries; 5 fresh 64-text batches. |
| KS | Document store build | Build time, footprint delta, disk bytes. |
| W1 | LLM only | Prompt lengths 1K, 2K, 4K, 8K × 3 reps in shuffled order. Per cell: cold streamed request, its fully cached streamed repeat, and a cold `max_tokens = 1` probe. 16K is excluded because the frozen P3-C dispatch guard caps prompts at 10,000 tokens. |
| OV | Monitoring overhead A/B | 12 pairs of cold 2K requests, sampler running vs paused, order alternating. Plus 30 s idle with the sampler running vs paused (process CPU including child processes). |
| W2 | LLM + long-term memory | No document store; plain query. |
| W3 | LLM + document RAG | No personal memory; plain query. |
| W4 | Full pipeline | STM (last 2 turns) + LTM + document RAG, expanded query: the P3-K baseline. |
| W5 | W4 + fixed background allocation | Users k-00 and k-01 at 1024 and 2048 MiB, each a full session. |
| W6 | W4 + dynamic background allocation | Users k-02 and k-03. Per session: idle, then a gradual ramp of +256 MiB per question at 64 MiB/s up to 2048, then release, then a sudden 2048 MiB step issued without waiting (it lands during the next request), held for 3 questions, then released during a request. |
| END | Release check | Embedder unload, LLM unload, release check. |
| C1 | Component scaling probe (no LLM) | FAISS Flat at 1K/10K/50K/100K vectors; SQLite LTM at 100/1K/10K facts. |

**Background allocation safety:**
- Allocations stay within the P3-R safe range: at most 2048 MiB, the safe limit calibrated in P3-R.
- Each target is clipped so that available memory stays at least 3,400 + 256 MB above the allocator's stop-growing threshold.
- The allocator has its own safety exits: pressure warning held for 5 s, critical pressure, available memory below 2,600 MB, or swap growth above 1 GiB.
- There is no deliberate OOM.

## 5. Safety and run conditions

- **Runner:** every request goes through the P3-L Runner:
  - dispatch guard (frozen P3-C limits);
  - SafetyGuard (pressure, available fraction, swap growth);
  - pause if the power source changes;
  - battery policy (start ≥ 30%, pause < 20% on battery);
  - abort on system sleep.
- **Errors:** at most one retry per request error.
- **Power:** `caffeinate -i -s`, lid open, power source logged on every sample.
- **Models:** one generation model at a time.
- **Restore:** LM Studio is restored afterwards to `qwen/qwen3-vl-8b`, 8192 context, parallel 4 (the chain script does this on exit).
- **Data:** only synthetic users and documents.

## 6. Analysis (descriptive)

The analysis script is `experiments/p4a/analyze.py`, with output in `results/p4a/dev/analysis.json` and figures in `reports/figures/p4a/`. All results are dev estimates; CIs are bootstrap CIs over pairs or questions, clustered by user where users exist. The analysis covers:

- **Run health:** requests, errors, retries, skips, alignment, power, pressure, swap, allocator safety events.
- **Metric inventory:** provenance class and observed availability of every metric.
- **Sampling reliability:** achieved interval (p50, p99), gaps, per-sample cost, scan age, GPU-read coverage.
- **Monitoring overhead:** paired E2E and TTFT difference with the sampler on vs off; process CPU (% of one core, children included) at idle and during requests; the sampler's own accounting.
- **Per workload:**
  - incremental cost (component footprints and available memory against W0b);
  - peak cost (per-request transient drop in available memory, LLM footprint rise);
  - release after completion (release windows against W0b, and the unload check);
  - latency distribution (p50, p95, geometric mean; probe TTFT by length in W1);
  - retrieval stage latencies, accuracy, cached fraction.
- **Signal reliability:**
  - available memory against the allocator's footprint (slope, R², residual SD, between and during requests);
  - noise of available memory at idle and during inference;
  - W6 step response;
  - GPU utilisation at idle and during inference;
  - GPU driver memory against the LLM footprint over load cycles (overlap, not additivity);
  - cached tokens against the P2-G estimator;
  - pressure and thermal states observed;
  - variability of background applications.
- **W5/W6 latency:** E2E ratio against W4 on the same user and question, cluster bootstrap over users. This is descriptive: there are two users per arm.

## 7. Development review criteria (fixed before the dev run)

These structure the P4-A review. They are not confirmatory gates.

| ID | Question | Criterion used in the report |
|---|---|---|
| R1 | Is monitoring cheap enough? | Idle sampler cost ≤ 1% of the machine's CPU (10 cores) and paired E2E ratio CI within [0.97, 1.03] |
| R2 | Is sampling regular? | p99 interval < 2 × nominal (0.5 s) and no gap > 1 s outside deliberate pauses; 0 sampler errors |
| R3 | Is attribution correct? | LLM load: available-memory drop within 10% of the LLM worker's footprint; unload returns it within 10%; allocator footprint tracks its target within 24 MB |
| R4 | Is the cache signal usable? | P2-G record-level estimator matches runtime cached tokens on ≥ 95% of aligned requests |
| R5 | Which signals could feed a controller? | Per signal: classified usable, usable with caveats, or not usable, from the R1–R4 evidence and from the noise and step-response results |

## 8. Stop gate

P4-A ends at the development gate. It is followed by:
- the report `reports/P4A_resource_observability.md`;
- a local commit, no push.

Not started without review:
- the full P4-B multi-session experiment (its design is in `docs/P4_ROADMAP.md`);
- any controller;
- any RL.

## 9. Amendment after the dev run (recorded, 2026-12-21)

**C1 component probe:**
- **The problem:** the first dev run of the FAISS probe counted a full-size temporary vector array in the index footprint.
- **The fix:** vectors are now added in 1,000-vector batches, and an open-from-disk measurement in a fresh process was added.
- **Re-run scope:** only the no-LLM probe was re-run. The first output is kept as `results/p4a/dev/components_v1_superseded.json`.

**Analysis fixes (no data changed):**
- W5 levels are parsed from the end of the session ID.
- The allocator footprint per request is taken from the samples.
- The per-session and drift tables were added.

