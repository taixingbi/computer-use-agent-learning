# P4-D6 Phase A audit: Qwen3-VL-8B under the 512 MiB allocator limit

**Protocol:** `docs/P4D6_PROTOCOL.md` §3 (pre-registered at `bed77a8`; frozen at `f1db64a`). **Data:** `results/p4d6/audit/audit.json`. **Setting:** Qwen3-VL-8B-Instruct MLX 4-bit, text path only; MLX 0.32.5; MacBook Air M5, 24 GB; AC power. **Single model, single device:** nothing here generalises beyond them.

## Results

| Question | Answer (measured) |
|---|---|
| Limit before load | `set_cache_limit` read back 536,870,912 B before and after the model was loaded |
| Cache structure | 36 cache objects, all plain `KVCache` (every layer owns KV; no sliding window, no KV sharing); bf16, 8 KV heads × 128 |
| KV bytes per state | 72 / 144 / 288 / 576 MB at 512 / 1K / 2K / 4K tokens right after prefill; +36 MB after the first decoded token (256-token allocation steps). Frozen fit (D2): **36 MiB + 144 KiB per token**, which matches the config-based expectation of the protocol exactly. gemma-4-E4B: 20 MiB + 16 KiB per token (P4-D5) |
| Weights (MLX active after load) | 5,494 MB (gemma: 6,486 MB) |
| Headroom after load, H₀ | 9,239 MB |
| 2K-chunk prefill transient, T₂ₖ | 1,362 MB (MLX peak − active before; includes the 288 MB state). gemma: ≈ 1.73 GB |
| OFF-H budget (D3 rule) | B_H = max(512, 256·⌊(9,239 − 1,362 − 512 − 2,048 − 4,096)/256⌋) = **1,024 MiB**, so OFF-H runs. The same rule gives 512 MiB on the gemma numbers (unit test) |
| Branch | a fork costs 0 bytes; the first write copies the parent (+316 MB at 2K); parent fingerprint unchanged; branch tokens equal a recomputed reference |
| Batched rows | B = 2 runs and is measured in Phase B6. One of two 2K rows diverged at decoded token 1 (a different kernel shape; seen on gemma too) |
| Verified offload / restore (2K) | 303 MB written; offload 0.19 s; restore 0.12 s (warm); fingerprint equal; continuation equal to recompute. Delta round trip (base + 1 delta, 55 MB) also bit-exact |
| D7 fix | `recompute` bumps the state version on the real store |
| Weights | fingerprint unchanged |

## Process record
- **Attempt 1 failed** before any measurement: Qwen3-VL's `LanguageModel` has no `make_cache()`. It wrote 25 MB, which is in the ledger. mlx_vlm's own fallback, one `KVCache` per layer, was attached to the class (Amendment 1 item 1). The audit was then rerun.
- **Writes:** 0.37 GB for the successful audit, 0.39 GB for Phase A in total.
