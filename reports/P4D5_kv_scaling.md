# P4-D5 Phase B: KV and active-memory scaling under a 512 MiB allocator cache

**Run:** 2026-12-24, 19:08–19:21 EST, one engine session (`results/p4d5/scale/scale.json`, script `experiments/p4d5/scale5.py`). Protocol §5 (pre-registered at `b4f3ea7` before this run was inspected). Descriptive phase: no gates.

## 1. Conditions

| Item | Value |
|---|---|
| Model and limit | gemma-4-E4B 4-bit; `set_cache_limit(512 MiB)` before load (readback 536,870,912 B) |
| After load | active 6,486 MB (weights), footprint 7,374 MB, headroom 9,705 MB |
| Thermal pressure level | 0 → 2 within the first segment; 2 ("heavy") for most of the session. Service times late in the session are ~40% above early ones (B1 8K prefill 9.3 s; B7 8K prefill 13.2 s), as in P4-D4 |
| Safety | no guard trip; minimum headroom 5,597 MB; swap never grew (3,262 → 3,238 MB); pressure level ≤ 1. Footprint max 11.3 GB, active max 9.9 GB (inside 32K prefill), cache max 828 MB (one buffer over the limit, as in P4-D4) |
| Correctness | weights fingerprint unchanged; restores fingerprint-equal (§7) |
| Writes | 810 MB device level (store 625 MB) |

## 2. One state against context length (B1)

| Context (tokens) | Prefill (s) | Live KV after prefill (MB) | Live KV after decoding (MB) | Active (MB) | Peak during prefill (MB) | Transient over weights (GB) | Decode (tok/s) |
|---|---|---|---|---|---|---|---|
| 1,024 | 0.96 | 56 | 40 | 6,526 | 7,485 | 1.00 | 23.4 |
| 2,048 | 2.07 | 112 | 56 | 6,542 | 8,212 | 1.73 | 23.3 |
| 4,096 | 4.37 | 164 | 88 | 6,574 | 8,212 | 1.73 | 23.3 |
| 8,192 | 9.30 | 228 | 152 | 6,638 | 8,402 | 1.92 | 21.8 |
| 16,384 | 20.69 | 356 | 280 | 6,766 | 8,802 | 2.32 | 18.8 |
| 32,768 | 48.98 | 612 | 536 | 7,022 | 9,602 | 3.12 | 17.3 |

- **Live KV follows the Phase A model exactly:** 20 MiB + 16 KiB per token after the first decoded token. The sliding layers add a 76 MB surplus right after a 2,048-token prefill chunk.
- **At 32K tokens** one state's KV is 536 MB: 8% of the weights. The prefill transient is 3.1 GB, 5.8× the KV it produces.
- **Prefill time is the binding cost of context, not memory:** 49 s at 32K tokens.
- **Decode slows 26%** from 1K to 32K tokens.

## 3. Many resident states (B2: 2K "chat" states; B3: 8K "agent" states)

**Stops.** Both segments stopped on the pre-registered projection: headroom − predicted growth − 1,800 MB < 5,120 MB.
- B2 stopped after **20** states (headroom 6,445 MB before state 21).
- B3 stopped after **11** states (5,597 MB right after the 11th state's prefill).

So the "8 and more only when safe" rule allowed 20 chat or 11 agent states with the model alone. There was no co-tenant.

**B2, 2K states:**

| States | Live KV (MB) | KV / active | Active (MB) | Footprint (MB) | Headroom (MB) |
|---|---|---|---|---|---|
| 1 | 56 | 0.9% | 6,542 | 8,039 | 8,926 |
| 2 | 112 | 1.7% | 6,599 | 8,096 | 8,920 |
| 4 | 224 | 3.3% | 6,712 | 8,209 | 8,809 |
| 8 | 448 | 6.5% | 6,938 | 8,435 | 8,605 |
| 16 | 896 | 12.1% | 7,390 | 8,887 | 8,104 |

**B3, 8K states:**

| States | Live KV (MB) | KV / active | KV / footprint | Headroom (MB) |
|---|---|---|---|---|
| 1 | 152 | 2.3% | 1.9% | 8,776 |
| 2 | 304 | 4.5% | 3.7% | 8,578 |
| 4 | 608 | 8.6% | 7.1% | 8,146 |
| 6 | 912 | 12.3% | 10.2% | 7,990 |
| 8 | 1,216 | 15.8% | 13.2% | 7,761 |
| 10 | 1,520 | 19.0% | 16.0% | 7,453 |
| 11 | 1,672 | 20.5% | 17.3% | 5,597 (in the wake of the 11th prefill) |

**Reading the tables.**
- Active memory = weights + live KV to within 1 MB at every count: no hidden per-state overhead.
- Headroom falls about one-for-one with live KV. The exception is the instant after a prefill. Inside the 11th 8K prefill the footprint read 10.1–10.6 GB, against 9.7 GB after it: the transient, not KV, set the minimum.
- **What is meaningful:** 1 GiB of live KV takes ≈ 60K resident tokens (7 agent states at 8K, or 19 chat states at 2K). Even 11 agent states (1.67 GB) stayed 1.5 GB above the guard with no co-tenant.

## 4. Repeated turns (B4)

One session, 512-token turns plus 32 decoded tokens, from 2.6K to 14.0K tokens (22 turns):

| Measure | Value |
|---|---|
| Live KV | 64 → 243 MB, linear, 16.4 KB per token |
| Turn TTFT | 0.59–0.75 s throughout (one 1.08 s outlier); grows ~20% over a 5× longer context |
| Decode | 1.42 → 1.64 s for 32 tokens |
| Headroom | 8,904 → 8,689 MB |

**A growing conversation costs time per turn, not memory:** each turn adds ≈ 8.7 MB of KV.

## 5. Branching agent tasks (B5)

| Measure | Value |
|---|---|
| Parent | 4K tokens, 88 MB |
| Each branch | 256 new + 32 decoded tokens. Fork = 0 bytes; first write = **+92.6 MB active, every time** (8 / 8): a full copy of the parent's state plus the new tokens |
| k = 1, 2, 4, 8 branches | 2, 3, 5, 9 states; live KV 180, 272, 456, 824 MB; active 6,667 → 7,315 MB |
| Branch TTFT | 0.27–0.33 s |
| Parent | fingerprint unchanged |

**Branches are independent KV states once written.** k branches of a P-token prefix cost k × (20 MiB + 16 KiB × P). There is no prefix sharing in this runtime.

## 6. Sequential vs genuinely concurrent inference (B6)

The batched run uses B rows in one cache (step 2048 / B per row), against B single requests one after another.

| L | B | Sequential wall (s) | Batched wall (s) | Throughput gain | Sequential TTFT mean / max (s) | Batched TTFT, all rows (s) | Extra active, batched (MB) | Peak, sequential / batched (MB) | Rows identical |
|---|---|---|---|---|---|---|---|---|---|
| 1K | 1 | 2.27 | 2.59 | 0.87 | 1.00 / 1.00 | 1.21 | 40 | 7,485 / 7,485 | 1 / 1 |
| 1K | 2 | 4.90 | 3.84 | 1.28 | 2.30 / 3.52 | 2.40 | 81 | 7,485 / 8,177 | 2 / 2 |
| 1K | 4 | 10.19 | 6.87 | 1.48 | 4.95 / 8.88 | 5.26 | 162 | 7,485 / 8,288 | 4 / 4 |
| 1K | 8 | 21.54 | 13.82 | 1.56 | 10.71 / 20.20 | 11.94 | 324 | 7,485 / 8,458 | 8 / 8 |
| 4K | 1 | 8.47 | 8.35 | 1.01 | 6.85 / 6.85 | 6.95 | 88 | 8,212 / 8,212 | 1 / 1 |
| 4K | 2 | 17.90 | 15.70 | 1.14 | 11.88 / 16.30 | 13.98 | 177 | 8,212 / 8,402 | 2 / 2 |
| 4K | 4 | 35.52 | 29.10 | 1.22 | 20.66 / 33.96 | 26.94 | 354 | 8,212 / 8,568 | 4 / 4 |
| 4K | 8 | not run | — | — | — | — | — | — | — |

The 4K × 8 case was refused by the projection.

**Measured:**
- **Throughput:** batching raises throughput by up to 1.56× (short prompts, B = 8) and 1.22× (4K, B = 4).
- **TTFT:** batching removes the sequential tail (max 20 → 12 s), but the mean first token is no earlier.
- **KV:** exactly B × one state's KV.
- **Peak:** up to ~1 GB higher at 1K × 8, from per-row activations and decode-time logits for B rows.
- **Correctness:** all rows' 32 tokens were identical to single-row runs here. In Phase A, 4 × 512 diverged in 2 rows: numerics, not a fault.

**Not measured:** a continuous-batching server; mlx_vlm exposes no serving loop here. Phase C keeps one sequential worker.

## 7. Restore vs recompute (B7)

Per length: one state offloaded in the P4-D1 full format (fsynced), then restored verified twice:
- warm;
- cold, after our own file's pages were dropped (residency 0 confirmed).

Then a full recompute from tokens.

| Context | Bytes written (MB) | Offload (s) | Restore warm (s) | Restore cold (s) | Recompute (s) | Recompute / cold restore | Fingerprint equal (warm, cold) | Continuation equal to recompute |
|---|---|---|---|---|---|---|---|---|
| 1,024 | 37.8 | 0.028 | 0.018 | 0.021 | 1.68 | 80× | yes, yes | yes |
| 2,048 | 54.6 | 0.038 | 0.028 | 0.029 | 3.37 | 116× | yes, yes | yes |
| 4,096 | 88.2 | 0.060 | 0.038 | 0.043 | 6.52 | 152× | yes, yes | **no** (recompute numerics) |
| 8,192 | 155.3 | 0.118 | 0.070 | 0.077 | 13.39 | 174× | yes, yes | yes |
| 16,384 | 289.5 | 0.182 | 0.116 | 0.137 | 31.14 | 227× | yes, yes | yes |

- **Recompute is never competitive** at any length ≥ 1K on this device. The ratio grows with length because prefill is superlinear and restore is linear in bytes.
- **The 4K mismatch:** the incremental state (two chunks + 4 decode steps) and the recomputed state (chunks over 4,100 tokens) are different computations. Restored states are bit-identical to what was offloaded.

**Cache reuse (hit vs miss), from B4 and B7:**

| Path | Cost |
|---|---|
| Hit (resident state, 512-token turn) | 0.6–0.75 s TTFT |
| Miss, offload | + 0.02–0.14 s (restore) |
| Miss, recompute | + 1.7–31 s |

## 8. What Phase B says about the research question

1. **Live KV is small next to active memory.**
   - Realistic regimes: up to 8 agent states at 8K, or 16 chat states at 2K. There, live KV is 0.9–1.2 GB: 12–16% of active memory, 10–13% of footprint.
   - Up to the safety stop, the process stayed far from the guard without a co-tenant.
2. **The largest memory swings are not KV.**
   - the prefill transient: 1.7 GB at 2K–4K chunks, 3.1 GB at 32K;
   - the bounded cache: 0.5 GB plus one buffer;
   - the weights: 6.5 GB, fixed.
3. **KV can matter only in combination.** Tens of thousands of resident tokens must coincide with a GB-scale co-tenant and a long prefill. Phase C tests exactly that, under the P4-D4 co-tenant schedule.
4. **Offload is cheap and recompute is expensive.** Any bounded static policy with verified offload pays ~0.1 s per miss. This leaves very little latency for an adaptive controller to recover. A recompute-based bound pays seconds per miss and is predicted to saturate the queue (§11a of the protocol).
