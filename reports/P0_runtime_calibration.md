# P0: Runtime Calibration Report

- **Date:** 2026-12-15
- **Full-sweep run_id:** `20261215T204003`
- **Status:** ✅ **PASS.** The full sweep finished with 240/240 measured requests, 0 errors, and 0 safety aborts.

## 1. Environment (measured; see `results/p0/environment.json`)

| Item | Value |
|---|---|
| Host | MacBook Air, Apple M5 (4 performance + 6 efficiency cores), 24 GB (25,769,803,776 B) unified memory, macOS 26.7.3 (25G342) |
| Power | **On battery for the whole run** (86% → 66%). No thermal or performance warning was recorded by `pmset -g therm` at any request |
| Runtime | LM Studio, MLX engine `mlx-llm-mac-arm64-apple-metal-nax-advsimd@1.16.0` (selected); OpenAI-compatible API at `127.0.0.1:1234/v1` |
| Primary model | `google/gemma-4-e4b` = `lmstudio-community/gemma-4-E4B-it-MLX-4bit`; 6,829,300,498 B of safetensors |
| Quantization (actual) | **Mixed precision.** The default is 4-bit affine, group size 64. **126 tensor overrides are 8-bit**: the gate/up/down MLP projections of all 42 layers. config.json sha256 prefix `8b2b956fab049146` |
| Architecture | gemma4: 42 layers, hidden 2560, 2 KV heads, head_dim 256, **sliding_window 512**, max positions 131,072 |
| Loaded context | **32,768** tokens, parallel = 1. Loaded by us with `lms load -c 32768 --parallel 1` |
| Embedding | `text-embedding-nomic-embed-text-v1.5`, GGUF **Q4_K_M** (84 MB, bundled), 768-d, 2048-token context. Latency: median 8.0 ms for a single text, 0.16 s for a batch of 32 |
| Secondary | `qwen/qwen3-vl-8b` = `Qwen3-VL-8B-Instruct-MLX-4bit` (uniform 4-bit, g64, 5.76 GB). It was **unloaded during measurement** (see §5) |
| Client | Python 3.12.16, httpx streaming (SSE), `time.perf_counter` |

## 2. Verification (`results/p0/verify.json`)

| Check | Result |
|---|---|
| Model discovery (`/v1/models` and `/api/v0/models`) | ✅ All 3 models listed, with quantization, arch, and loaded context |
| Generation (primary and secondary) | ✅ Both replied `READY` |
| Streaming with usage (`stream_options.include_usage`) | ✅ TTFT, TPOT, and server token counts were captured |
| Embeddings | ✅ 768-d vectors |
| Token accounting | ✅ Server `prompt_tokens` = local Gemma tokenizer count + **9** (a constant chat-template overhead, verified on 3 probes) |

**Finding: thinking is on by default.** LM Studio enables Gemma 4 *thinking* by default. Without a parameter, the template adds 7 extra prompt tokens and the model spends output on `reasoning_content`; in one probe, 58 of 60 output tokens were reasoning. `reasoning_effort: "none"` disables it. `chat_template_kwargs.enable_thinking=false` and `reasoning.effort` had **no effect**. All measurements use `reasoning_effort="none"`, and 0 of 246 requests produced reasoning tokens.

## 3. Method

- **Prompts.** Prompts are synthetic maintenance-log sentences, generated deterministically from a seed. They are built with the model's own `tokenizer.json`, read-only from the LM Studio model directory, to hit an exact token target. **The server-reported `usage.prompt_tokens` equalled the target for 246 of 246 requests.** Every number below uses server-reported token counts, never character estimates.
- **Decoding.** Temperature 0, top_p 1, seed 1234, `max_tokens` 128, `reasoning_effort` "none", streaming.
- **Output length.** The cap is fixed at 128 tokens. The prompt asks for an open-ended list, but **the model sometimes emits EOS early.** The fraction of requests that reached 128 tokens ranged from 0.30 to 1.00 per cell (see `finish_length_frac`). TPOT is normalized per token; E2E is reported as measured and is therefore partly confounded by output length.
- **Metrics.**
  - TTFT = request sent → first streamed token. With thinking off, this is the first content token.
  - TPOT = (last token − first token) / (completion_tokens − 1), using the server's token count.
  - E2E = request sent → `[DONE]`.
  - Prefill throughput = prompt_tokens / TTFT (an upper-bound proxy, because TTFT also includes HTTP and the first decode step).
- **Prefix conditions.** The prefix cache was **not** controlled or observed directly, so we make no "cold cache" claim.
  - `unique_prefix`: every request starts with a fresh random nonce, followed by different filler. No prefix can be reused. Model weights, the process, and OS caches are warm.
  - `warm_prefix`: one discarded priming request, then 20 identical requests. Prefix reuse is *possible*. That it happened is **inferred from TTFT only**, because LM Studio reports no cached-token count.
- **Repetitions.** 20 measured requests per (length, condition), plus 1 prime per warm cell. Requests ran sequentially with a 1 s gap. Each length ran its unique block first, then its warm block.
- **Monitoring.** Sampling every 0.25 s, without root: `kern.memorystatus_vm_pressure_level`, `vm.swapusage`, `vm_stat` wired and compressor memory, psutil CPU and available memory, LM Studio process-tree RSS, and `pmset` power and thermal state.
- **Safety guard.** The guard aborts if pressure goes above WARN, if WARN lasts longer than 30 s, if available memory drops below 10%, or if swap grows by more than 2 GB. It also skips any length where target + 128 + 256 tokens exceeds the loaded context.

## 4. Results (`results/p0/summary_full.csv`, raw: `results/p0/raw_full.jsonl`)

Medians over n=20; p90 in parentheses.

| Input tokens | Condition | TTFT s | TPOT ms | E2E s | Output tokens (median) | Prefill tok/s |
|---|---|---|---|---|---|---|
| 512 | unique | 0.668 (0.705) | 35.3 | 4.75 (5.27) | 112 | 766 |
| 512 | warm | 0.568 (0.599) | 35.5 | 5.08 (5.33) | 128 | — |
| 1024 | unique | 0.954 (0.971) | 35.9 | 4.31 (5.69) | 93.5 | 1073 |
| 1024 | warm | 0.612 (0.617) | 36.6 | 5.26 (5.30) | 128 | — |
| 2048 | unique | 1.687 (1.757) | 35.3 | 4.50 (6.79) | 80.5 | 1214 |
| 2048 | warm | 0.626 (0.637) | 39.0 | 5.58 (5.72) | 128 | — |
| 4096 | unique | 3.368 (3.534) | 40.6 | 7.22 (8.61) | 93.5 | 1216 |
| 4096 | warm | 0.631 (0.657) | 33.8* | 2.52 (2.60) | 57* | — |
| 8192 | unique | 6.724 (6.887) | 41.9 | 11.98 (12.17) | 128 | 1218 |
| 8192 | warm | 0.675 (0.720) | 42.8 | 6.11 (6.54) | 128 | — |
| 16384 | unique | **13.989** (14.277) | 42.4 | **16.73** (19.84) | 62 | 1171 |
| 16384 | warm | **0.785** (0.830) | 46.8 | 6.74 (6.97) | 128 | — |

\* The warm 4096-token prompt is a single fixed prompt. At temperature 0 it deterministically produced 57 tokens before EOS, so its TPOT and E2E are not comparable to the other cells.

Figures (in `results/p0/figures/`):
- `ttft_full.png`
- `tpot_full.png`
- `e2e_full.png`
- `prefill_full.png`
- `system_memory_full.png`

### Key observations

1. **Prefill is linear and dominates long-context latency.**
   - With no prefix reuse, the median TTFT over 2048–16384 tokens fits TTFT ≈ −0.16 s + 0.859 ms × tokens. That is about **1,160–1,220 tok/s** of effective prefill, flat from 2k to 16k.
   - This matches Gemma 4's 512-token sliding-window attention on most layers. We did not verify the per-layer pattern beyond `config.json`.
   - Below 2k tokens, a fixed overhead of roughly 0.5 s dominates.
2. **Prefix reuse is very large and nearly length-independent.**
   - When the identical prompt is repeated, TTFT stays between 0.57 and 0.79 s for every length from 512 to 16,384 tokens: **17.8× lower than unique-prefix at 16k.**
   - This strongly suggests that LM Studio/MLX reuses the KV cache for a shared prefix. However, this is *inferred*. The cache state is not observable through the API, and we do not know its capacity or eviction policy.
3. **Decode cost grows only mildly with context.** TPOT rises from about 35 ms (28 tok/s) at 512 tokens to about 42–47 ms (21–24 tok/s) at 16k.
4. **Memory envelope with Gemma alone.**
   - Pressure level stayed at **1 (normal) for the entire 32-minute run**.
   - Minimum available memory (psutil) was 4.48 GB, at 16k unique-prefix.
   - Compressor memory grew from about 1.4 GB to 2.57 GB during the 16k blocks.
   - LM Studio process-tree RSS peaked at 1.15 GB. MLX weights and KV buffers are mostly not attributed to RSS.
5. **Implication for memory control.** For this model on this machine, each additional 1,000 tokens of *non-reusable* context costs about **0.86 s of TTFT**. Context that can be reused as a stable prefix costs almost nothing.
   - A memory controller should therefore treat "tokens appended after a stable cached prefix" and "tokens that break the prefix" as **different cost classes**.
   - This is a design input for P3/P4. Examples: put the system prompt and long-lived memories first in a stable order, and put volatile retrieved items last.

## 5. Failures, deviations and limitations (recorded, not hidden)

- **Aborted first smoke attempt.** With Gemma (32k context) **and** Qwen3-VL-8B both resident, the system entered pressure level 2 (WARN), and the guard aborted after WARN lasted more than 30 s.
  - The machine also had about 4.8 GB of swap in use, left over from the Gemma load spike, and about 16 GB of compressed pages.
  - TPOT in that state was about 36 ms, with WARN on every request.
  - The partial data is kept as `results/p0/aborted_attempt1_*`.
  - Remedy: the idle Qwen model was **unloaded** with `lms unload`. No model files were touched. After the run, the original runtime state was restored: Gemma unloaded, and Qwen reloaded at 8192 context with parallel 4.
  - **Consequence:** these numbers describe *Gemma alone*. Co-residency of both LLMs is **not safe** on this 24 GB machine under the current background load (Chrome, VS Code).
- **Battery power.** The entire run was on battery, at 86% → 66%. Performance on AC power may differ, and was **not measured**.
- **Thermal state.** The MacBook Air is fanless, and no throttling warning was reported. However, `pmset` thermal notes are coarse, and throttling *below* the warning level cannot be excluded without root.
- **Verification vs benchmark TPOT.** The verification probe ("Count from 1 to 10", 31 output tokens) measured TPOT at **16.1 ms**, while all benchmark cells measured about 35 ms, including the smoke run immediately afterwards.
  - The cause is **unexplained**. Candidates: output-content-dependent tokenization or chunking, or early-generation speed differences.
  - It should be investigated in P2 with output-length-controlled probes before TPOT is used as a cost-model input.
- **Output length is not forced.** LM Studio's OpenAI API offers no `ignore_eos`, so 0–70% of unique-prefix requests stopped before 128 tokens. E2E across cells is therefore partly confounded.
- **Unavailable metrics** (recorded as unavailable, not estimated):
  - GPU utilization, and GPU/CPU/ANE power and energy (`powermetrics` needs root).
  - KV-cache bytes, and prefix-cache hit counts (not exposed by the API).
  - Per-process Metal memory.
- **Background load.** Chrome and VS Code were running, and were not controlled. The same host conditions will not hold exactly across sessions.
- **Single session.** All 240 measurements come from one 32-minute session on one day. There are no between-session repeats.
- **Sequential order.** Within each length, all unique-prefix requests ran before all warm-prefix requests. Order and drift effects (battery dropping, compressor growing) are not counterbalanced.

## 6. Gate decision
P0 gate **passed**:
- exact token control
- the full 6-length × 20-rep × 2-condition sweep, with no errors and no unsafe pressure
- artifacts and runtime recorded
- unsupported metrics marked as unavailable

The 16,384-token point is safe with Gemma alone at a 32k loaded context. It is **not** safe with both LLMs resident.
