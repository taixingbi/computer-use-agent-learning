# P4-D4 Phase D: correctness and recovery under fixed allocator-cache limits

**Correctness: GO** (protocol §8.4, K1–K5).

- **What was tested:** no fixed limit changed a decoded token, a live KV state, a restored KV state or the weights, at any limit tested. That includes the tightest supported value, 0 (cache disabled).
- **Where the data comes from:** the Phase A audit, Phase B (both passes, 6 configurations), Phase C (seed 61) and Phase E (seeds 71–73).
- **No dedicated Phase D session was needed:** every planned check ran inside those sessions (protocol §6.3).

## 1. What is checked, kept separate

| Category | Question | Where reported |
|---|---|---|
| **Output correctness** | Same request, same tokens, whatever the limit? | §2 (K1) |
| **Live KV integrity** | Does trimming the pool ever touch a live KV buffer? | §3 (K2) |
| **KV recovery correctness** | Does an exported-then-restored state equal the original, and continue identically? | §4 (K3) |
| **Weights integrity** | Are the weights unchanged after every configuration? | §5 (K4) |
| **Request completion** | How many arrived requests were served? | §6 — not a correctness measure |
| **Resource-safety completion** | Did a run stop on the guard? | §6, `P4D4_pressure_survival.md` — not a correctness measure |

**Requests that never ran,** because a run tripped the guard first, are **never** counted as incorrect outputs. They appear only under request completion.

## 2. Output correctness (K1)

| Source | Items compared | Mismatches |
|---|---|---|
| Audit (default / C1024 / C256 / C0) | 5 checks × 3 pairs | 0 among the limits. The default skipped its 4K stage, so 3 later items had a different history and were not compared |
| Phase B (2 passes × 6 configurations, against pass-1 default) | 803 items: tokens of every request, the B3 4,608-token decode, B6 interleaved streams, B7 tokens and KV fingerprints | **0** |
| Phase B, within run | B7: 4 repetitions × 4 lengths against the first repetition; B5: 4 restore cycles against each other | **0** |
| Phase C (seed 61; all pairs of configurations on the same workload) | 800 request pairs | **0** |
| Phase E (seeds 71–73; all pairs on the same workload) | 4,701 request pairs | **0** |

- **Independence:** the checks compare across separate runs at different limits (and, in Phase B, across two passes and two execution orders). Each compares the actual decoded token ids, not a summary.
- **Greedy decoding is deterministic** on this stack, so any allocator effect on values would show up as a token difference.

## 3. Live KV integrity under trimming (K2)

| Check | Result |
|---|---|
| Phase C/E idle re-checks: every resident session's KV fingerprint (sum of raw 16-bit words of every K/V buffer) re-computed at idle points ≥ 10 s apart and compared with its value after its last request | **1,928 / 1,928** equal (Phase E) and **554 / 554** (Phase C) |
| Phase B: the B1/B2 session's fingerprint before B3 (long-context growth) and B4 (8 sequential sessions), both of which trim the pool repeatedly, against its fingerprint after them | **12 / 12** equal |
| Audit: active memory across a trim of 3,188 MB | Changed by +4.0 MB, the probe's own new array |

## 4. KV restore integrity (K3)

| Check | Result |
|---|---|
| Phase B B5: 2 states (about 2.3K and 1.3K tokens) exported to safetensors, then restored 4 times each per configuration: restored fingerprint against exported fingerprint | **96 / 96** equal (2 sessions × 4 cycles × 12 configuration runs) |
| Continuation after restore (turn + 16 decode) | Identical across cycles **and** across all 6 configurations, C0 included |
| Audit: export / restore of a 4,112-token state at C1024, C256 and C0 | Fingerprint equal 4 / 4; continuation identical across the limits |
| Restore latency | 2–6 ms per state at every limit (B5) |

**Not exercised:** a restore *under memory pressure* with a live co-tenant. The Phase C/E workloads keep evicted sessions as recomputes, not offloads, as in P4-D3. Recovery under pressure was P4-D2's subject (954 / 954 restores correct there).

## 5. Weights integrity (K4)

| Source | Checks equal |
|---|---|
| Audit (start, after all stages) | 5 / 5 |
| Phase B | 12 / 12 |
| Phase C | 8 / 8 |
| Phase E | 30 / 30 |

- **Method:** an integer sum of the raw bytes of every parameter, in 32 MB slices. Whole-array copies, which caused P4-D3's audit swap event, are never used.

## 6. Completion, kept separate from correctness

| Workload | Configuration | Served / arrived (Phase E) | Why not 100% |
|---|---|---|---|
| W1 | default | 34 / 449 | Guard trips at 21–34 s |
| W1 | C2048 | 136 / 449 | Guard trips under co-tenants |
| W1 | C256 / C512 / C1024 | 449 / 449 | — |
| W2r2 | all | 281 / 281 | — |

**Exceptions (K5):** none in any configuration or phase, including C0 and the 328 concurrent limit changes of the audit stress test.

## 7. The tightest supported limit (0)

- **What 0 means:** every freed buffer is released at once, so the cache is always 0.
- **Correctness:** identical tokens, KV, restores and weights (§§2–5).
- **Cost:** about 2–3% slower prefill and recompute in the audit's adjacent stages.
- **Footprint:** C0 saves only the cache share. Its footprint still peaks at 8.95 GB (Phase B), because active temporaries are unaffected.

## 8. Conclusion

Allocator-cache limiting releases only unused buffers. Across 6,304 output comparisons, 2,494 live-KV re-checks, 100 restores and 55 weight checks, no limit (0 to 2 GiB) altered model state or output.
