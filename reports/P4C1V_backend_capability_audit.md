# P4-C1-V programmable KV-cache backend audit

**Decision (protocol §9.4): CONDITIONAL GO.**

**What works.** An installed backend, the llama.cpp server that LM Studio already ships, explicitly saves, restores and erases per-slot KV state through a documented API, with no fork:
- restored outputs were token-identical in 15/15 repetitions;
- every restore read a verified-cold file (15/15, `mincore`);
- restore cost 1.6–6.7% of recompute;
- slots were isolated.

**Two GO criteria fail:**
1. **Memory reclamation is not observable at the process level.** Erasing a slot frees capacity *inside* llama.cpp's preallocated KV pool. The process footprint does not shrink (0 MB in 15/15).
2. **The test model is not the study model.** The API was exercised with a 0.5B GGUF. The study's model (Gemma 4 E4B) is installed only as MLX weights, so this backend cannot serve it without a GGUF conversion or download (not done).

**Data and code:**
- `results/p4c1v/backend/` (`audit_probe.json`, `poc.json`, `pool.json`, `restore_check.json`);
- `experiments/p4c1v/kv_backend.py` and `run_backend.sh`.

## 1. What was tested, and how

**Backend:**
- **Binary:** `llama-server` from LM Studio's llama.cpp engine extension 2.87.0 (version 1.1.1-dev, commit 0980447), already installed.
- **Process:** run as a separate, temporary process on a local port, from its own directory, with LM Studio's models unloaded.
- **Restore:** LM Studio was restored to qwen 8192 / parallel 4 afterwards (checked).

No runtime file was modified, nothing was built, and nothing was forked.

**Model:** Qwen2.5-0.5B-Instruct Q4_K_M.
- 491 MB, public, SHA-256 equal to the publisher's.
- Kept in a scratch directory, not in LM Studio's model folder.
- The only download of the phase (protocol §10).

**Server settings:**

| Setting | Value | Why |
|---|---|---|
| `-c` / `-np` | 16384 / 2 | 2 slots of 8,192 tokens each |
| `--cache-ram` | 0 | Disables llama.cpp's own RAM prompt cache, so that "recompute" is a real prefill |
| `--slot-save-path` | Scratch directory | Enables the slot API |
| Model offload | `-ngl 99` | All layers on the Metal GPU |

**Procedure:**
- Prefixes of 1,024, 2,048 and 4,096 tokens, 5 repetitions each after a discarded warm-up.
- Greedy decoding, 16 tokens; `n_probs` 1.
- Before every restore, the state file's pages were dropped from the OS page cache with the P4-C1 method (`msync` invalidate on our own mapping) and verified non-resident with `mincore`.

**Comparisons.** Absolute latencies here belong to a 0.5B model on llama.cpp. They are **not comparable** with the Gemma/MLX numbers of P4-C1. Only within-backend ratios are interpreted.

## 2. API capabilities (observed, not only documented)

| Capability | Interface | Observed |
|---|---|---|
| **Explicit save** | `POST /slots/{id}?action=save {"filename"}` | Returns `n_saved` (tokens), `n_written` (bytes) and `save_ms`. One file per call, in `--slot-save-path` |
| **Explicit restore** | `POST /slots/{id}?action=restore {"filename"}` | Returns `n_restored`, `n_read` and `restore_ms`. The next request on that slot evaluated **1** prompt token (`prompt_n` = 1) instead of the full prefix |
| **Explicit release** | `POST /slots/{id}?action=erase` | Returns `n_erased`. The next request re-evaluates the whole prompt |
| **Slot isolation** | `--parallel N`, `id_slot` per request | Slot 1's output was identical before and after every save, erase and restore of slot 0: 15/15, each with `prompt_n` = 1 |
| **Slot listing** | `GET /slots` | `id`, `is_processing`, `n_ctx`, `speculative`. **No per-slot cached-token count or bytes in this build.** `tokens_cached` is reported per completion |
| **Configurable capacity** | `-c`, `--parallel`, `--kv-unified` / `--kv-unified-per-slot`, `--cache-ram`, `--cache-type-k/v` | `n_ctx` per slot 8,192, as configured |
| **Implicit eviction** | The shared unified pool (`--kv-unified`) | See §4 |
| **OS memory reclamation** | None at runtime | The KV buffer is allocated at load. Erase frees slot cells, not memory |

**API level vs implementation.**
- The API exposes *slot* state as opaque files. The format is internal to llama.cpp and tied to the model and build.
- Capacity is a fixed number of token cells set at start. There is no runtime resize.
- Memory is reclaimed only by restarting the server with a smaller context.

## 3. Proof-of-concept measurements (5 repetitions per size, medians)

| Prefix | Recompute (prefill) | Save | State file | Restore (cold, verified) | Restore ÷ recompute | Identical tokens | Max \|Δ logprob\| | Memory reclaimed on erase |
|---|---|---|---|---|---|---|---|---|
| 1,024 tokens | 115 ms | 4.4 ms | 12.8 MB | 1.8 ms | 0.016 | 5/5 | 0.004 | 0 MB |
| 2,048 tokens | 250 ms | 3.3 ms | 25.4 MB | 16.7 ms | 0.067 | 5/5 | 0.004 | 0 MB |
| 4,096 tokens | 586 ms | 7.1 ms | 50.6 MB | 21.9 ms | 0.037 | 5/5 | 0.008 | 0 MB |

**Notes on the table:**
- **Times:** client-side round trips. The server-reported times are within 0.3 ms.
- **After restore:** the follow-up request evaluated 1 prompt token in 5–6 ms in every repetition.
- **Correctness:** greedy tokens were identical in every repetition. Log-probabilities differed by ≤ 0.008. That is a numeric difference, not an exact bitwise match like the P4-C1 MLX test (Δlogit 0).
- **State size:** about 12.3 KB per token for this model.
- **SSD bytes written:** the process disk counter rose by the file size (12.2 / 24.2 / 48.2 MB). There is no extra write amplification per save.

**Repeated-save amplification:** the same 4K slot saved 5 times.
- 5 byte-identical 50.6 MB files.
- The process wrote 241 MB = **5.00 ×** one state.
- There is no deduplication or incremental save: every save writes the full state.

**Total writes for the backend tests:** about 0.75 GB written by the server process, well within the 10 GB budget. State files were deleted after the run.

## 4. Shared pool: implicit eviction

The pool test used 2 slots over one unified 8,192-token pool (`--kv-unified`):

| Step | Observed |
|---|---|
| Slot 0 prefills 5,000 tokens | `prompt_n` 5,000 (819 ms) |
| Slot 1 prefills 5,000 tokens while slot 0 is resident | Succeeds, with no error (`prompt_n` 5,000) |
| Slot 0 again | `prompt_n` 5,000: **slot 0 had been evicted silently** to make room |
| Slot 0 saved (61.7 MB) and erased; slot 1 prefill | `prompt_n` 5,000 (slot 1 had in turn been evicted by slot 0's re-prefill) |
| Slot 1 erased; slot 0 restored from file | `n_restored` 5,015 in 5.1 ms |
| Slot 0 again | `prompt_n` **1**, identical tokens |

**What this shows:**
- llama.cpp already performs EVICT on its own when a shared pool is full. The only signal is a full re-prefill (`prompt_n`, timing).
- An explicitly saved state can be restored *after* the runtime evicted it: an OFFLOAD that survives eviction.

**What this does not show:** that an explicit erase is needed to make room. Implicit eviction made room anyway. A controller on this backend would therefore choose *what to save before* the runtime evicts, not *whether* to evict.

## 5. The second backend: MLX library (installed engine Python; source audit plus P4-C1 measurements)

| Capability | Interface (source: `mlx_lm/models/cache.py`, `mlx.core`) | Evidence |
|---|---|---|
| Save / restore | `save_prompt_cache(file, cache)` / `load_prompt_cache(file)` (safetensors) | P4-C1: outputs identical 15/15 (Δlogit 0); 8K restore 22 ms cold, 48 ms aged |
| Release and reclaim | Drop the cache object, then `mx.clear_cache()`; `mx.get_active_memory()` | P4-C1: 112 / 164 / 228 MiB reclaimed at 2K / 4K / 8K. **Process-level reclamation is observable here** |
| Capacity | `mx.set_memory_limit`, `mx.set_cache_limit`, `mx.set_wired_limit` | Present in mlx 0.32.5. Not exercised |
| Trim | `trim_prompt_cache(cache, n)`, `can_trim_prompt_cache` | Present. Not exercised |
| Isolation | One cache object per session (library level) | By construction; not tested as a server |

This path serves the **study model** and reclaims memory. But it is a library, not a server.

**LM Studio's MLX engine** (`mlx_engine`) does not expose it:
- Its HTTP server handles only `/v1/chat/completions`.
- Its disk store's budget is computed internally (model-sized, capped at a quarter of free disk) with no client control. That confirms the P4-C audit.

Using the MLX path would mean writing a minimal serving loop around the library. That is not a runtime fork, but it is new code outside LM Studio.

## 6. Decision

| GO criterion (§9.4) | llama.cpp slot API | |
|---|---|---|
| Explicit save / restore / release via a documented API, no fork | yes | pass |
| ≥ 5 repetitions per size | 5 × 3 sizes | pass |
| Restored outputs identical in every repetition | 15/15 tokens | pass |
| Memory reclamation after release observable | **0 MB; pool cells only** | **fail** |
| Slot isolation | 15/15 | pass |
| Restore faster than recompute at the largest size | 21.9 ms vs 586 ms | pass |
| Configurable capacity | `-c`, `-np`, unified pool | pass |
| Usable with the study's main model | **no: Gemma 4 E4B is installed as MLX only** | condition |

**CONDITIONAL GO.**

**Observed:** explicit, correct, cheap and isolated KV save/restore/erase on an installed backend.

**Remaining blockers:**
1. **No OS-level memory release on llama.cpp.** Capacity is a fixed pool; only cells are freed.
2. **The study model on that backend** needs a GGUF.
3. **No per-slot residency query** in this build, beyond per-request `tokens_cached` and `prompt_n`.
4. **Implicit eviction is silent.**

On MLX, (1) and (2) are solved, but there is no server API.
