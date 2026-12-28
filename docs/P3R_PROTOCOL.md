# P3-R protocol: dynamic resource pressure and cache interaction (frozen before the held-out run)

## Questions

| | Question | Where answered |
|---|---|---|
| Q1 | How does competing application memory affect local inference latency? | R4 latency ratios vs W0 |
| Q2 | Does memory pressure change prefix-cache residency or eviction? | R4 residency, estimator exact-match |
| Q3 | Does a shorter context reduce runtime memory? | R3 |
| Q4 | Does the cache-aware (stable-order) policy stay effective under changing resources? | R4 chron vs rel by workload |
| Q5 | Which resource metrics are reliable controller inputs? | R4 metric reliability, R1 overhead |

## Environment

- **Hardware and runtime:** MacBook Air M5 (24 GB), LM Studio 0.4.31 with MLX engine 1.16.0.
- **Model:** Gemma 4 E4B only, context 32,768 for R4 and varied for R3, parallel 1.
- **Decoding:** temperature 0, seed 1234, max_tokens 128, reasoning off.
- **Embedder:** none loaded during the experiments; the prompt bank was built beforehand.
- **Execution:** every run is under `caffeinate -i -s`.
- **Power:** a covariate, logged per request. The battery policy from P3-A applies: start at ≥ 30% on battery, checkpoint below 20%.

## Measurement (P3-R1)

**Sampler** (`src/adaptive_memory/runtime/resource_monitor.py`), sampling at 4 Hz in R4 and 10 Hz in R3:

| Metric | Source |
|---|---|
| Memory pressure level | `kern.memorystatus_vm_pressure_level` |
| Page counts, compressor occupancy and contents | `host_statistics64` |
| File-backed and anonymous pages | `host_statistics64` |
| Cumulative pageins, swapins/outs, compressions | `host_statistics64` |
| Swap total and used | `vm.swapusage` |
| LLM process memory | `proc_pid_rusage`: phys_footprint (includes Metal memory), resident, lifetime max, disk read and written |
| Allocator process footprint | `proc_pid_rusage` |
| CPU | psutil, system and LLM process |
| Requests in flight | Client side |
| Power | pmset, every 15 s |

Additional per-request sources:
- **Cached and uncached prompt tokens:** the LM Studio server log, aligned as in P2-G.
- **Latency:** TTFT, E2E and TPOT = (E2E − TTFT) / (completion tokens − 1), all client-observed.
- **Prompt-cache file size:** lsof. The file is unlinked, so it cannot be stat-ed by path.

**Not measured (no user-level API):** GPU utilisation, separate GPU memory, temperature, power draw. KV bytes are not separated from the process footprint.

**Overhead** (`results/p3r/r1_overhead/`):
- sampler cost per sample and process CPU at 2 Hz and 10 Hz;
- 10 paired requests with the 10 Hz sampler on vs off (cold 4K prompts).

## Background workload (P3-R2)

`src/adaptive_memory/runtime/mem_workload.py`:
- The allocator is a separate process. It holds 64 MiB anonymous-mmap blocks of random (incompressible) bytes, each page written. It is driven over stdin with a target and a rate.
- **Release:** munmap. Verified: the footprint returns to baseline within 10 ms.
- **Cleanup:** on SIGTERM/SIGINT/SIGHUP, stdin EOF, parent death and atexit. The parent kills and reaps the process (context manager plus atexit).

**Allocator safety rules** (independent of the runner):

| Condition | Action |
|---|---|
| Pressure critical | Release everything and exit with code 3 |
| Pressure WARN for more than 5 s | Release everything and exit with code 3 |
| Available memory below 2,600 MiB | Release everything and exit with code 3 |
| Swap growth above 1,024 MiB | Release everything and exit with code 3 |
| Available memory below 3,000 MiB | Stop growing |
| Target above 2,112 MiB | Clipped |

The runner's existing `SafetyGuard` (configs/runtime.yaml) is checked before every request. It aborts on pressure above 2, WARN for more than 30 s, available memory below 10%, or swap growth above 2 GB.

**Calibration** (dev, `results/p3r/calibration/`):
- Steps of 512 MiB, each held 6 s, followed by one cold 8K request.
- Stop at the first step with pressure ≥ 2, minimum available memory < 15% of RAM, or swap growth > 256 MiB.
- Two runs:
  - run 1 stopped at 2,560 MiB (WARN), safe limit 2,048 MiB;
  - run 2 stopped at 3,072 MiB (WARN), safe limit 2,560 MiB.
- **Frozen levels** (the minimum over the runs): **high 2,048 MiB, mid 1,344 MiB, low 640 MiB** (`datasets/p3r/levels.json`).

**Workloads.** Each trial is 12 requests: 4 users × 3 queries, round-robin, full-regime P3-A prompts of 5.5K–10K tokens.

| | Definition |
|---|---|
| W0 | Idle baseline. The allocator process runs and holds nothing |
| W1 | Stable: mid, allocated before the trial (10 s settle) and held |
| W2 | Gradual: before request i, target = high · i / 11 at 512 MiB/s, overlapping the request |
| W3 | Sudden: nothing until request 6, then high as fast as possible, during request 6 |
| W4 | Repeated: high before even requests, release before odd requests |
| W5 | Recovery: high before the trial (10 s settle), released before request 6 |
| W6 | Changing: a seeded random level from {0, low, mid, high} before each request |

Every trial ends by releasing to 0, followed by a 15 s cooldown. Each trial starts with a fresh nonce prefix, so no trial reuses another's cache, while within-trial reuse is unchanged.

## Design

- **Blocks.** A block is 4 users with all 14 conditions (7 workloads × 2 orderings), in a seeded random order.
- **Dev:** 4 blocks from the P3-A dev users (seed 4101).
- **Held-out:** 8 blocks from the P3-A held-out users with prompts of 5.5K–10K tokens (seed 4201). P3-R fits nothing on these users, and they are disjoint from the dev users.
- **Model load.** The model is loaded fresh at the start of R4, which gives an empty prompt cache, so the P2-G estimator replays from a known state.

**R3** (context; dev text for dev, held-out text for held-out):

| Item | Value |
|---|---|
| Loaded contexts | 2K, 4K, 8K, 16K, 32K, each a fresh load |
| Prompt lengths | 1K, 2K, 4K, 8K, 16K, wherever prompt + 200 ≤ loaded context |
| Per prompt | Cold (new nonce) then cached (identical repeat) |
| Passes | Ascending passes (2 for dev, 3 for held-out) plus one descending pass |

Memory is sampled at 10 Hz:
- before the request and 2 s after it;
- the peak inside the request.

## Analysis (frozen: `experiments/p3r/analyze.py`)

- **Latency:**
  - Pairs: Wk vs W0 with the same block, ordering and request index.
  - Statistic: the geometric-mean ratio of TTFT, E2E and TPOT, with a block-cluster bootstrap 95% CI (5,000 resamples).
  - Test: exact sign-flip permutation on block means of the log ratio, Holm over the 6 workloads for each metric.
  - "No practical effect" means the CI lies inside [0.95, 1.05].
- **Residency:** the share of pairs with identical server-reported cached tokens, and the frozen P2-G record-LRU estimator's exact-match (budget 1,600 MiB) per workload.
- **Ordering:** trial time chron/rel per workload, with a CI. "Effective" means the upper CI bound is < 1. Interaction: the ratio under Wk divided by the ratio under W0.
- **Cost model:**
  - frozen P2-G model MAE per workload;
  - on dev, fit a W0 scale κ plus an allocation term γ per GiB, freeze them (`results/p3r/frozen_resource_model.json`) and evaluate on held-out, with a paired block-bootstrap CI of the MAE difference.
- **Metric reliability:** Spearman ρ vs allocator footprint, best lag (0–5 s), and SNR = |slope × 2,048 MiB| / SD under W0. A metric is reliable if |ρ| ≥ 0.8, SNR ≥ 5 and lag ≤ 2 s. A dispatch-time variant uses only samples with no request in flight (what a controller reads before dispatching): reliable_idle if |ρ_idle| ≥ 0.8 and SNR_idle ≥ 5, with SD from idle W0 samples. (Added after dev, before freeze: on dev, inference-time weight paging gave available memory a W0 SD of ~800 MB across all samples but ~290 MB when idle.)
- **Recovery:** after each release of ≥ 300 MiB at the end of a trial, the time until each metric returns to the block's W0 baseline:
  - available memory ≥ baseline − 512 MiB;
  - compressor occupancy ≤ baseline + 256 MiB;
  - swap ≤ baseline + 64 MiB;
  - pressure = 1.

## Gate (GO / NO-GO for a joint cache- and resource-aware controller)

| | Criterion | Met if |
|---|---|---|
| G-R1 | A reliable resource signal exists | At least one metric meets the reliability rule, or its dispatch-time variant, on held-out |
| G-R2 | The controller has a memory lever | R3: the transient footprint grows with prompt length (cold slope CI > 0), or the idle footprint drops with a smaller loaded context |
| G-R3 | Resource state changes an outcome the controller acts on, inside the safe range | Any workload with a TTFT or E2E ratio CI entirely outside [0.95, 1.05] and Holm p < 0.05; or a residency change (identical-cached share < 0.95, or estimator exact-match falls by ≥ 5 pp vs W0) |
| G-R4 | The cache-aware policy stays effective | chron/rel upper CI < 1 under every workload |

**Decision rules:**
- **GO** for the joint controller: all four hold.
- **CONDITIONAL GO:** G-R1, G-R2 and G-R4 hold but G-R3 does not. Use a cache-aware controller with resource state as a *constraint*: a guard that caps context or defers work under pressure. Do not build a resource-reactive latency model, since no latency or residency effect was shown in the safe range.
- **NO-GO:** G-R4 fails, or neither G-R1 nor G-R2 holds.

## Run rules

- Smoke and dev runs come first, then the analysis is fixed, then this protocol, the held-out design, levels and frozen resource model are frozen (sha256 in `datasets/p3r/MANIFEST.json`), and only then is the held-out run done, once.
- Aborted runs, partial rows and all allocator and safety events are kept.
- LM Studio is restored afterwards to `qwen/qwen3-vl-8b`, context 8192, parallel 4.
