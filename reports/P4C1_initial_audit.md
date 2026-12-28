# P4-C1 initial audit

**Date:** 2026-12-22, before any P4-C1 evaluation data.

**Scope:** repository state, runtime, safety guards, the P4-C artifacts P4-C1 builds on, and issues found while preparing the protocol (`docs/P4C1_PROTOCOL.md`).

## 1. Repository and environment

**Repository state at the start of P4-C1:**
- Branch head `584280b` (P4-C results), working tree clean, nothing pushed.
- Frozen artifacts relied on, left unchanged: `f7a0693` (P4-B-V), `3e7b4e6` (P4-C protocol and implementation), `584280b` (P4-C results), and decisions D10–D13.

**Device:**
- Fanless MacBook Air with an Apple M5 SoC: 10 CPU cores (4 performance + 6 efficiency) and 24 GiB of unified memory.
- macOS 26 (Darwin 25.6), with 683 GiB free on the internal SSD.
- On AC power, battery charged.
- Serial numbers and identifiers are not recorded.

**Runtime:**
- LM Studio, MLX backend 1.16.0, `google/gemma-4-e4b` (4-bit MLX), 32K context, parallel 1, with the Nomic embedder for experiments.
- Configuration restored after every session: `qwen/qwen3-vl-8b`, context 8192, parallel 4 (checked at audit time).

**Tests:** 380 passing at audit time, including the 17 new P4-C1 tests.

## 2. Safety guards inherited without change

The P4-B `Session` (`experiments/p4b/run.py`), used again by P4-C1, provides:
- a preflight check (AC power, no battery policy, memory pressure ≤ 1);
- a runtime-configuration check at start and after every cache reset;
- guards before every request:
  - SafetyGuard and power change through `Runner.checks()`;
  - thermal state (stop at critical, or at serious twice);
  - swap growth ≤ 512 MB within a session;
  - errors (≤ 3) and failure rate (≤ 2%);
  - elapsed cap (45 min);
- the dispatch memory guard (`limits.fits`, 10K prompt cap unchanged);
- sleep detection;
- per-run server-log verification with a stop on any mismatch;
- checkpoints, and no overwrite of evaluation sessions.

The chain script restores LM Studio on exit, including after errors.

## 3. What P4-C1 inherits from P4-C

- **Model B:** record-LRU, a 4 MiB KV record plus a 10 MiB rotating record per 256-token chunk, 1,792 MiB budget.
  - It matched server-reported cached tokens on 864/864 P4-C requests.
  - It also matched every P4-B request under the 1,792 MiB counterfactual, including P4-B's streamed 64-token requests (one in four). That is the only prior evidence that generated tokens don't break it.
  - The estimator's docstring says generated-token snapshots are not modelled. P4-C1 streams every request, so the smoke gate K5 re-checks agreement before evaluation.
- **The P4-C policies** FIFO, RR and CA, used unchanged by import.
- **The P4-C logs** carry, for every request, the chunk keys of the rendered prompt (`ck`), arrival and decision times, queue contents and server-reported cached tokens. They can therefore be replayed offline.
  - P4-C1 uses them as development data for the predictors.
  - Anything computed on them is labelled development, not evidence.

## 4. Issues found during preparation

| Issue | Effect | Action |
|---|---|---|
| **The P4-C trace generator can number requests out of arrival order.** A burst's in-burst spacing (0.3 s × size) can run past the next burst's start | In P4-C's evaluation traces, 5 of 288 requests arrived before a lower-numbered request. None of the 864 served requests had a revisit label inconsistent with service order, so P4-C's labels and results are unaffected | P4-C1 sorts by arrival before assigning ids and turns. A unit test checks per-session order. P4-C artifacts are not changed |
| **Multi-token outputs** add about 36.5 ms per output token (P4-B streamed rows: about 47 tokens on 8K, 64 on 2K/4K) | P4-C's arrival rates would overload every workload: simulated FIFO utilisation about 1.7 | Arrival gaps were recalibrated in the development simulator to the registered utilisation levels (protocol §6) |
| **Stream first-token time includes streaming overhead.** Median hit first token: about 0.37–0.44 s streamed vs about 0.25 s probed | This is the user-facing first token, so it is the right measure here | A2FT uses the streamed first token |
| **Client settle.** The inherited 1.05 s sleep after every request remains in every service slot | Lengthens service time equally for all policies | Kept, for comparability with P4-B and P4-C. Stated as a limitation |
| **Swap baseline.** 1.58 GB of 2 GB was in use at audit time, from earlier activity | The guard is on growth within a session (512 MB). About 470 MB of headroom remained in the current swap allocation (macOS can grow it) | Swap level recorded per session. No action, since the system is not under memory pressure (free percentage 80%) |
| **`code_hash()` reads source through `inspect`** | A running process records the hash of the file on disk, not the code it loaded | `design.py` is not edited while sessions run. The smoke traces were checked to be byte-identical under the final generator |
| **The smoke process loaded `design.py` before the ordering fix** | Its traces could have differed | Checked: HS dev seed 1 (10 requests) and LS dev seed 2 (8 requests) are identical under the fixed generator (see the freeze record in the protocol) |

## 5. Measurement inventory relevant to P4-C1

| Quantity | Source | Status |
|---|---|---|
| Cached tokens per request | Server log, aligned per request | Runtime-reported (exact, counted in tokens) |
| Arrival, dispatch, first-token and completion times | Client wall clock and stream | Measured |
| Cache store budget | Engine log (`desired_gib = 1.75`) | Runtime-reported |
| Store footprint and residency | Model B | Estimated (validated against the server) |
| Eviction events | No runtime counter known | To be audited in Phase E |
| GPU in-use memory and utilisation | IOKit performance statistics (sampler) | Measured, as the OS reports it |
| Thermal | OS thermal state only | Measured as an OS indicator. Never treated as proof of throttling |

## 6. Plan

| Phase | Output | LM Studio needed |
|---|---|---|
| A | This audit, plus the protocol frozen after the development smoke | Smoke only |
| B | Predictors and development replay. Held-out prediction evaluation on P4-C1 FIFO runs → `reports/P4C1_contention_prediction.md` | No (offline) |
| C/D | Five evaluation sessions → `reports/P4C1_scheduling_results.md` | Yes |
| E | Profiler → `reports/P4C1_resource_profiler.md` | Partly (idle overhead run without models) |
| F | Offloading-cost validation → `reports/P4C1_offloading_cost_validation.md` | Models unloaded (isolated) |
| Design | Update `docs/DEVICE_ADAPTIVE_KV_TIERING.md` | No |

Not started: RL, a full adaptive controller, cross-device experiments, any runtime fork.
