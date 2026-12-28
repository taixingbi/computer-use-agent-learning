# P4-D5 initial audit: repository state and KV runtime facts

**Date:** 2026-12-24, 18:56–19:20 EST. Protocol: `docs/P4D5_PROTOCOL.md`.

## 1. Repository and prior state

- **Repository:** clean at `f3953af` (the P4-D4 final report commit), as reported. Nothing is pushed.
- **Reviewed:**
  - the P4-D4 final decision and its characterisation, pressure, primary and correctness reports;
  - the P4-D3 and P4-D2 final decisions;
  - `DEVICE_ADAPTIVE_KV_TIERING.md`, `RESEARCH_DECISIONS.md` (D18–D20) and `P4_ROADMAP.md`.
- **Starting conditions:**
  - AC power (100%, charged);
  - swap 3,261.6 MB, recorded as the P4-D5 reference;
  - LM Studio serving qwen/qwen3-vl-8b, idle.
- **Taken as given from P4-D4 for this model and device only:**
  - 512 MiB is the recommended fixed limit;
  - the default cache trips the guard, and limits ≤ 1 GiB do not;
  - no latency, throughput or correctness cost.

## 2. Installed runtime facts relevant to KV (code reading plus probe `results/p4d5/audit/audit.json`)

| Item | Finding | Source |
|---|---|---|
| Limit before load | Before load, `set_cache_limit(512 MiB)` returned the default 24,481,313,587 B. Readbacks before and after load were 536,870,912 B | probe |
| Weights | Active 6,486 MB after load; footprint 7,373 MB; headroom fell from 14,818 to 8,920 MB | probe |
| Cache structure | `make_cache()` builds 24 objects for 42 layers: 20 × `RotatingKVCache(max_size = 512)`, 4 × `KVCache` (layers 5, 11, 17, 23); bf16; 2 KV heads; head dim 256 (sliding) and 512 (global). Layers 24–41 are KV-shared: they read earlier layers' K/V and own no cache | `mlx_vlm/models/gemma4/language.py` (`make_cache`, `num_kv_shared_layers` = 18); probe |
| KV growth | `KVCache` grows in 256-token steps by concatenation, so a growth step briefly holds old and new buffers. `RotatingKVCache` keeps the last `max_size − 1` entries plus the new chunk after a multi-token update, and trims to 512 on the next one-token update | `mlx_vlm/models/cache.py` |
| Batched rows | `KVCache` and `RotatingKVCache` accept batch > 1 (B, H, L, D); `extract(idx)` separates rows; `BatchKVCache` exists for left-padded rows | `cache.py` |

## 3. Probe measurements (C512 set before load)

### 3.1 KV bytes per state

| Context | Prefill (s) | KV after prefill (MB) | KV after 1 decoded token (MB) | Active Δ (MB) |
|---|---|---|---|---|
| 512 | 0.47 | 28.0 | 32.0 | 32.5 |
| 1,024 | 0.92 | 56.0 | 40.0 | 40.5 |
| 2,048 | 2.02 | 112.0 | 56.0 | 56.5 |
| 4,096 | 4.03 | 164.0 | 88.0 | 88.5 |

- **Model:** KV per state ≈ **20 MiB + 16 KiB per token** (the 4 global layers), in 256-token steps. Active Δ matches the allocated KV within 0.5 MB, so accounting from the cache objects is exact.
- **Implications:** an 8K-token state is ≈ 148 MB, a 32K state ≈ 532 MB. 6.5 GB of weights equals ≈ 400K tokens of KV.

### 3.2 Transient memory

MLX peak during a 2,048-token prefill chunk is 8,212 MB, against 6,486 MB of weights. That is **≈ 1.73 GB of transient**, mostly full-vocabulary logits (2,048 × 262,144 × bf16 = 1 GiB). The transient is larger than any realistic single KV state.

### 3.3 Branching

- **Fork:** −8 MB active (no copy).
- **First write:** +52 MB, a full independent copy of a 2K state.
- **Parent:** fingerprint unchanged.
- **Branch tokens:** identical to a recomputed reference.

So N branches are N KV states after their first write. They share nothing afterwards.

### 3.4 Genuine concurrency (batched rows)

| Rows × length | Tokens equal to one-row runs | KV (MB) |
|---|---|---|
| 2 × 512 | 2 / 2 | 56 |
| 4 × 512 | 2 / 4 (rows diverge at decoded token 1 and 0) | 112 |
| 2 × 2,048 | 2 / 2 | 184 |

- **Batched KV is per row,** so B rows = B KV states.
- **The B = 4 divergence is numeric.** A different kernel shape flipped a greedy choice. Batched outputs are therefore not a bit-exact oracle, and correctness gates use single-row serving.

### 3.5 Verified offload round trip (2K state)

| Measure | Value |
|---|---|
| Written | 54.6 MB |
| Offload | 0.043 s |
| Verified restore (page cache warm) | 0.028 s, against a 2.0 s recompute |
| Fingerprint | equal |
| Continuation | equal to recompute |

## 4. Consequences for the design (pre-registered in the protocol)

- **The relevant scale is 16 KiB per token.**
  - Live KV reaches 1 GiB at about 60K resident tokens: for example 8 agent sessions at 7–8K tokens, or 30 chat sessions at 2K tokens.
  - With 8.9 GB of headroom after load, a 1.7 GB prefill transient, a 0.5 GB cache and the 4 GiB guard, that is roughly the room left once a 2 GiB co-tenant is present. So KV can matter only under co-tenant pressure, or at tens of thousands of resident tokens.
- **Restore is 70× faster than recompute at 2K.** Static offload is likely cheap, which constrains the headroom left for an adaptive controller to add value.
- **Process:** branches and batched rows are separate KV states and are counted as such.
- **Serving:** policy comparisons use sequential single-row serving.
- **Measurement:** concurrency is measured separately in Phase B6.

## 5. Writes

The audit run wrote 63 MB at device level (all processes; ledger record `audit`). The store wrote 54.6 MB.
