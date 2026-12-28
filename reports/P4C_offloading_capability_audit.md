# P4-C: KV-cache offloading capability audit

**Date:** 2026-12-22. Source reading of the installed runtime, plus live process inspection during the P4-C smoke. Nothing in the runtime was modified.

## Versions

| Component | Version / location |
|---|---|
| LM Studio MLX backend (in use) | `mlx-llm-mac-arm64-apple-metal-nax-advsimd-1.16.0` (`llm_engine_mlx_amphibian.node`) |
| Python engine (in use) | `vendor/_amphibian/app-mlx-generate-mac26-arm64@45`, Python 3.11.9. The process maps 39 files from this build and none from `mac14@46` |
| Packages | `mlx` 0.32.5, `mlx_vlm` 0.8.3, `mlx_lm` 0.31.4.dev132, vendored `mlx_engine` |
| Model | `lmstudio-community/gemma-4-E4B-it-MLX-4bit`, loaded as `google/gemma-4-e4b` with 32K context, parallel 1 |
| OS / disk | macOS 26.7.3; `/tmp` → `/private/tmp` on the internal SSD (APFS data volume, 683 GiB free) |

## What the runtime stores, and where

Source: `mlx_engine/model_kit/batched_vision/prompt_cache/`.

1. **Hot tier** (`coordinator.py`, `_HotPromptCacheEntry`). A single in-memory prompt cache: the previous request's KV state. It serves a request only when that request extends the immediately preceding prompt.
2. **Disk tier** (`cache_store.py`, `blob_store.py: TemporarySafetensorBlobStore`):
   - After prefill, each 256-token chunk's cache state is snapshotted as records:
     - a KV-delta record for the global-attention layers;
     - a rotating-delta record for the sliding-window layers;
     - opaque checkpoints for other cache types.
   - **Serialization:** `mx.save_safetensors` writes the actual MLX arrays (keys and values).
   - **Storage:** `os.pwrite` into one `tempfile.TemporaryFile(dir="/tmp")`. Exact-size extents, free-list reuse, `ftruncate` at the tail.
   - **Budget** (`disk_budget.py`): a provisional min(30 GiB, free/4), then a final budget of one `max_kv_size` worth of KV (1.75 GiB at 32K), still capped at free/4. Below 10 GiB free, the disk tier is disabled.
   - **Eviction:** LRU over records.
   - **Lifetime:** one model load; cleaned up on unload or process exit.
3. **Restore** (`coordinator._restore_best_prefix`):
   - for each request, plan a hot restore and a disk restore, and load whichever serves more tokens;
   - disk restore reads each record with `os.pread`, then `mx.load(..., format="safetensors")`, then `Cache.from_state(state, meta_state)`, assembles per-layer caches and calls `mx.eval`;
   - the restored prefix is not prefilled: `cached_tokens` is logged, and prefill covers only the rest.

**Live evidence.** During the P4-C smoke, the engine process held an open descriptor to a 352 MB file `/private/tmp/tmp…`, the blob store (`lsof`). Store usage and eviction counters also appear in the server log (`VLM prompt cache disk usage …`).

## Answers to the audit questions

| # | Question | Answer | Evidence |
|---|---|---|---|
| 1 | Can actual KV-cache blocks be exported? | **Yes, inside the engine.** Per-chunk KV arrays are snapshotted. **Not through any LM Studio API**: the REST/OpenAI endpoints and `lms` CLI have no export call | `cache_store.prepare_save`, `records.py` |
| 2 | Can they be serialized to disk? | **Yes; the runtime does it automatically for every prompt** (safetensors records in a temporary file on the internal SSD) | `blob_store.put`, live `lsof` |
| 3 | Can they be restored into a compatible runtime context? | **Yes:** `from_state` into the model's cache classes, assembled per layer | `blob_store._load_record_from_file`, `assemble_prompt_cache_chunks` |
| 4 | Is restored KV used without recomputing the prefix? | **Yes.** `cached_tokens` covers the restored prefix, and TTFT drops from 2.10 s to 0.28 s (4K) and from 4.21 s to 0.33 s (8K) (P4-B-V) | `coordinator.py` log line; P4-B-V |
| 5 | Is there a supported API or existing implementation? | **An implementation, yes; a client API, no.** Clients cannot pin, evict, export, import or size the store; it is internal and automatic. Within Python, `mlx_lm.models.cache.save_prompt_cache` / `load_prompt_cache` and the cache classes' `state` / `from_state` are public library APIs | source |
| 6 | Would a different backend be required? | **For explicit control, yes, or a minimal extension.** For measuring offload cost, no: the engine's own Python environment can run an isolated proof of concept with the same library calls | §Feasibility |

**Category check** (only the last row counts as KV offloading):

| Category | Present? |
|---|---|
| Prompt-text persistence | Not used here |
| Conversation-history persistence | Not used here |
| Disk prompt-cache metadata | The record index is kept in memory; the blobs are tensors |
| OS swap | Separate. Swap growth ≤ 81 MB in P4-B-V; not part of the mechanism |
| **Serialized KV tensors and cache state** | **Yes: the blob store holds them** |

## Consequences

1. **Every cross-session "cached revisit" in P4-B and P4-B-V was a restore from serialized KV on the SSD-backed store.** The data may have been served from the OS page cache, which shares unified memory. The capacity cliff that P4-B-V validated is the cliff of this disk store's LRU budget (1,792 MiB), not of GPU memory.
2. **On this runtime, offloading to SSD is the default caching path, not an optimization still to be built.** The open questions are:
   - its standalone cost (write, read and deserialize versus recompute);
   - whether bypassing the page cache changes it;
   - control: which prefixes to keep, and with what budget.
3. **Control is the blocker for a device-adaptive controller, not capability.** The minimal extension would be:
   - per-request telemetry of hot versus disk restore and the restore time;
   - pin and evict by prefix hash;
   - a configurable store budget;
   - optionally, export and import of a record chain to a named file, for persistence across model loads.

   An alternative backend with explicit slot save and restore exists: llama.cpp server `--slot-save-path` with `/slots/{id}?action=save|restore`. It would need its own audit and calibration on this device. Migration is not part of P4-C.

## Feasibility test

The engine's public library calls make an isolated proof of concept possible without modifying the backend:
- prefill;
- export with `state` / `meta_state` and `mx.save_safetensors`;
- fsync;
- read through and around the page cache;
- `from_state`;
- suffix decode and comparison.

Script: `experiments/p4c/offload_poc.py`. Results: `reports/P4C_offloading_feasibility.md`.
