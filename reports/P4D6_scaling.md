# P4-D6 Phase B: KV and active-memory scaling on Qwen3-VL-8B (descriptive)

**Protocol:** `docs/P4D6_PROTOCOL.md` §4, the P4-D5 segments B1–B7 with the Qwen KV estimator and T₂ₖ in the growth projection. **Data:** `results/p4d6/scale/scale.json`. One engine session; C512 throughout. Weights unchanged. Writes 1.13 GB.

**Main finding:** the same safety projection that let gemma hold 20 × 2K or 11 × 8K resident states stops Qwen at **8 × 2K or 1 × 8K**. On this model, live KV, not the allocator, is what consumes free memory, and it gets there quickly.

| Segment | Qwen3-VL-8B | gemma-4-E4B (P4-D5) |
|---|---|---|
| B1: one state | 1K / 2K / 4K: KV 144 / 288 / 576 MB, prefill 1.4 / 2.9 / 6.1 s, decode 26 / 25 / 24 tok/s. 8K refused by the projection | to 32K (16K state 276 MB) |
| B2: resident 2K states | stopped before the 9th: 8 states = **2.59 GB of KV**, active 8.1 GB, headroom 6.9 GB | 20 states (1.1 GB of KV) |
| B3: resident 8K states | stopped before the 2nd: one 8K state = **1.19 GB** | 11 states (1.67 GB of KV) |
| B4: one growing session | 2K → 10K tokens; KV 1.32 GB at 9.2K; 512-token turn TTFT 0.72 → 0.93 s | to 14K |
| B5: branches of a 4K parent | each branch's first write copies the parent: +649 MB per branch; stopped at 2 branches (1.9 GB of KV) | 8 branches |
| B6: batched vs sequential (1K) | ×1.27 throughput at B = 2, ×1.38 at B = 4; KV grows by one state per row; B = 8 refused | ×1.22–1.56 |
| B7: restore vs recompute | 1K / 2K / 4K: warm restore 0.06 / 0.12 / 0.23 s, cold 0.07 / 0.14 / 0.28 s, recompute 1.5 / 3.0 / 6.6 s (**21–29×**); fingerprints and continuations equal. 8K refused | 80–230× at 1K–16K |

**Notes:**
- The B2 reuse sub-step did not run: the projection ended B2 first, as in P4-D5. Hit, recompute and restore costs come from B4 and B7.
- Restore is still far faster than recompute, but the ratio is smaller than on gemma. Qwen states are 9× larger to read, and Qwen prefills only about 2× slower.
