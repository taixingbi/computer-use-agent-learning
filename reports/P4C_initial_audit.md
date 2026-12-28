# P4-C initial audit

**Date:** 2026-12-22, 15:40 EST. Read-only audit carried out before any P4-C code or protocol was written.

## Repository state

- **HEAD:** `f7a0693` (P4-B-V results; D12). The working tree was clean.
- **Last frozen results:** P4-B-V capacity validation and drift diagnosis. These are kept unchanged, as are all earlier protocols, reports, raw data and decisions D1–D12.
- **Roadmap note.** `docs/P4_ROADMAP.md` gave "P4-C" to cross-component contention. The user's P4-C brief (2026-12-22) reassigns P4-C to contention-aware scheduling and a KV-offloading feasibility study. This is recorded in D13. The cross-component study moves to a later phase; it is not dropped.

## Runtime

| Item | Value | Evidence |
|---|---|---|
| Machine | MacBook Air, Apple M5, 24 GB unified memory, macOS 26.7.3 | `sw_vers` |
| Runtime | LM Studio, MLX backend `mlx-llm-mac-arm64-apple-metal-advsimd-1.16.0` | `~/.lmstudio/extensions/backends/` |
| Engine packages | vendored `mlx_engine` (`app-mlx-generate-mac26-arm64@45`); `mlx` 0.32.5; `mlx_vlm` 0.8.3; `mlx_lm` 0.31.4.dev132 | dist-info directories |
| Experiment model | `google/gemma-4-e4b`, context 32,768, parallel 1, with the Nomic embedder loaded (the validated P4-B/P4-B-V configuration) | `experiments/p4b/run.py: EXPECTED_RUNTIME` |
| Configuration to restore | `qwen/qwen3-vl-8b`, context 8,192, parallel 4 (loaded at audit time) | `lms ps` |
| Dispatch cap | 10,000 prompt tokens (P3-C dispatch guard, `limits.fits`) | unchanged |

## How cached tokens are measured

- The server log line `Prompt cache restore: cached_tokens=… uncached_tokens=…` is written by `mlx_engine/.../prompt_cache/coordinator.py` once per request.
- The log files are in `~/.lmstudio/server-logs`.
- `adaptive_memory.runtime.lms_cache_log.annotate` aligns each client request to exactly one restore line. The result is `rt_cached`.
- **Classification:** measured, per request, after the fact. Cached tokens are not available to a client at decision time.
- The 2-minute `VLM prompt cache disk usage` line gives store-level usage and lifetime eviction counters. Per P4-B-V, these cannot substitute for per-request residency.

## Capacity and footprint estimation

- `adaptive_memory.runtime.cache_state.RecordLRUEstimator` is a record-level LRU of the engine's prompt-cache store:
  - each 256-token chunk has a 4 MiB KV record and a 10 MiB rotating (sliding-window) record;
  - the sliding window covers 2 chunks.
- **Model B** is this estimator with a 1,792 MiB budget. P4-B-V validated it on fresh data: 643/643 revisits.
- P4-C registers B as its only, fixed capacity model. It is never refitted.
- Footprint per prefix: about 434 MiB at 8K and 210 MiB at 4K. This puts the cliffs at 4→5 sessions (8K) and 8→9 sessions (4K).

## Prompt-cache architecture (source reading; relevant to both parts of P4-C)

The engine source in `mlx_engine/model_kit/batched_vision/prompt_cache/` shows **two tiers**:

| Tier | What it holds | Where |
|---|---|---|
| **Hot entry** | One in-memory prompt cache: the last request's KV state | Unified memory |
| **Disk store** (`TemporarySafetensorBlobStore`) | Per-chunk KV and rotating-window state, **serialized with `mx.save_safetensors`** | One unlinked temporary file under `/tmp` (internal SSD, APFS data volume) |

- **Disk store mechanics.** Records are written with `os.pwrite` and read back with `os.pread`, then `mx.load` and `Cache.from_state`.
- **Store budget.** One `max_kv_size` worth of records (1.75 GiB for a 32K load), capped at a quarter of free disk. Eviction is LRU. The store's lifetime is one model load.
- **Restore selection.** On each request the coordinator plans a hot restore and a disk restore and loads whichever covers more tokens. The restored prefix is not prefilled again: `cached_tokens` counts it.

Consequences:
1. **Every cross-session revisit measured in P4-B and P4-B-V was a restore of serialized KV tensors from this disk store** (possibly served from the OS page cache). The hot tier serves only a request that directly follows the same prefix.
2. **"KV cache offloading to SSD" already exists inside the runtime.** It is internal and automatic, with no client API to export, import, pin or evict. The feasibility question therefore changes from "is it possible?" to:
   - what does it cost;
   - is it controllable;
   - can an isolated proof of concept reproduce and time it explicitly?

   See `reports/P4C_offloading_capability_audit.md`.

## Scheduling support

- **Existing infrastructure.** `experiments/p4b/run.py: Session` provides:
  - guards before every request (SafetyGuard, power, thermal, swap, error rate, elapsed cap);
  - one request in flight;
  - non-streamed `max_tokens = 1` probes (TTFT without stream holdback);
  - end-of-block sentinel;
  - cache reset by reload;
  - per-run server-log verification and checkpoints;
  - no overwrite of an existing session.
- **Missing.** There is no queue, arrival process or dispatch policy.
- **Plan.** P4-C adds a queue runner, `experiments/p4c/run.py`:
  - logical arrivals at fixed offsets from the run start;
  - prompts derived only from (trace, session, turn);
  - one synchronous dispatch at a time through `Session.one()`.

  Arrival times therefore cannot depend on scheduler speed. Every probe already includes a fixed 1.05 s settle after the response (used for the sampler's after-window and log alignment). That settle is part of every policy's service time and is kept.

## Safety guards carried forward unchanged

Per request:
- AC-power and battery policy (preflight);
- SafetyGuard memory and pressure checks;
- thermal-critical, and thermal-serious twice;
- swap growth over 512 MB;
- error count and failure rate;
- system-sleep detection;
- the 10K dispatch cap.

Per session:
- a 45-minute elapsed cap;
- cool start and cool baseline;
- runtime-configuration check at start and after every reset;
- LM Studio restored by the chain script on exit (trap).
