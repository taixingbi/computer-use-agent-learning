# P4 research closure: cache- and resource-aware memory management for on-device personal LLMs (P4-D0 → P4-D6)

**Date:** 2026-12-25, after D23. This document closes the P4-D experimental line for Paper A. It runs no experiment and changes no frozen report.

**Companion documents:**
- `reports/P4_CLAIM_EVIDENCE_MATRIX.md`: claim by claim.
- `reports/P4_PAPER_READINESS.md`: what to write.

## 1. The question and the answer

**Question.** Can an adaptive, resource-aware controller of KV state and memory make multi-session on-device LLM serving safer or faster than simple static configuration, on Apple Silicon under MLX? The question was asked as P4-D0 → P4-D5's sequence of user briefs.

**Answer, on the evidence of seven pre-registered phases and two models:**

- **No adaptive component tested earned its place.**
  - Revisit prediction had real but weak signal (P4-D0), and no decision value (P4-D1).
  - OS-signal reaction was not specific (P4-D1). A specific detector exists (P4-D2), but reacting to it was no better than a fixed budget (P4-D2).
  - Pressure-triggered clearing never fires on self-inflicted growth (P4-D3).
  - Adaptive KV control was either unnecessary (P4-D5: entry rule false on gemma) or failed for the same structural reason (P4-D6: D2R never saw Qwen's KV growth).
- **The risk was elsewhere, and static means handle most of it.**
  - The MLX allocator's freed-buffer pool is the dominant self-inflicted risk on both models. `set_cache_limit(512 MiB)` before load bounds it (P4-D3, P4-D4, P4-D6).
  - Verified offload beats recompute on both models (P4-D5, P4-D6).
  - Verification is necessary and sufficient for restore correctness on both models (P4-D0 → P4-D6).
- **What the second model changed.**
  - On a full-attention 8B model (Qwen3-VL-8B, 9× gemma's KV per token), live KV *is* material: C4 reverses.
  - No static KV policy survived the co-tenant blocks within the pre-registered margin. With 5.5 GB of weights and a 1.36 GB prefill reserve, the device has no room for a 1.5–2 GiB co-tenant whatever the KV policy.
  - The binding levers there are **admission and model choice**, not dynamic control.

## 2. Phase ledger

| Phase | Decision | One-line result |
|---|---|---|
| P4-D0 (D16) | prediction GO (modest); cache control GO; controller CONDITIONAL GO; recovery GO | Mechanism works; prediction weak (PR-AUC 0.142 vs 0.106); verified restore 1.9–4.5% of recompute |
| P4-D1 (D17) | prediction NO-GO; incremental persistence CONDITIONAL GO; real control NO-GO; recovery GO | No decision value from prediction; OS signal not specific under inference |
| P4-D2 (D18) | detection GO; reaction NO-GO; recovery NO-GO by frozen E5 code only | Specific detector (0 false triggers, 18/18); reacting no better than fixed (P95 1.35 [1.01, 1.68]) |
| P4-D3 (D19) | allocator characterisation CONDITIONAL GO; clearing NO-GO; overall NO-GO | Allocator pool is the real risk; detector blind to it; static limit 0/3 trips (exploratory) |
| P4-D4 (D20) | all GO; limit 512 MiB | Limit ≤ 1 GiB: 0/12 trips vs 4/4 default, at no measured cost |
| P4-D5 (D21) | KV scaling NO-GO; static CONDITIONAL GO; adaptive NO-GO; overall NO-GO | gemma KV ≤ 0.99 GB; OFF512 sufficient; **dynamic-controller line closed** |
| P4-D6 (D23) | A1 NO-GO as coded; KV scaling CONDITIONAL GO; static NO-GO; adaptive NO-GO; recovery GO; overall INCONCLUSIVE as coded | Qwen: allocator bound replicates; KV material (C4 reverses); D2R blind to KV growth; verification replicates |

## 3. Closure by research thread

| Thread | Status | Closing evidence | What would reopen it |
|---|---|---|---|
| **Predictive memory control** | **Closed (negative)** | D16, D17: weak signal, no decision value; oracle headroom 6–34% documented | Personal-device traces with a predictor that reaches the oracle's precision (≥ 0.8 at useful recall). Not authorized |
| **Memory-pressure detection** | **Closed (positive as a detector, negative as a controller input)** | D18 detection GO; D19 and D23: an outside-in signal cannot see an inside-out threat | None within P4 |
| **Reactive KV management** | **Closed (negative)** | D18, D21, D23 | A device or workload where *external* pressure is the dominant risk and KV is a large lever. Neither occurred on either model |
| **Static MLX allocator bounding** | **Closed (positive)** | D19 (exploratory), D20 (confirmed), D23 (bound replicates on Q) | Optional narrowly scoped validation: the A1 survival test on Q under the P4-D4 guard criterion (§5) |
| **KV persistence and verified recovery** | **Closed for Paper A (positive)**. Carried forward as the starting point of Paper B | D16–D18, D21, D23: 0 silent wrong under verification in every phase; unverified controls wrong in every phase | — (Paper B extends it to agent task state) |
| **Active memory and prefill spikes** | **Open as engineering, closed as research** | D20 (limit does not bound active memory); D21 (transients set the minima on gemma); D23 (fixed footprint + reserve exclude co-tenants on Q) | Static levers never tested: prefill chunk size, last-position-only logits, admission or deferral of long prompts. Engineering follow-ups, not controller research |

**The dynamic-controller line is formally closed.**
- D21 closed it for gemma.
- D23 confirms it on a second model: the only adaptive policy permitted, D2R, failed for the structural reason already identified in D19.
- No result in P4-D0 → P4-D6 supports building a new adaptive memory controller.

## 4. What is not concluded
- That no adaptive controller could help. Only the designs tested failed. Each design is named in the matrix.
- That KV never matters on-device. It matters on Qwen.
- Anything about other devices, other runtimes, the LM Studio server path under the cache limit, continuous batching, or real user content.
- That static management is *sufficient* on full-attention 8B models. P4-D6 static is NO-GO.

## 5. Residual open items (for the project lead)
1. **A1 survival on Qwen (optional, narrowly scoped).** P4-D6 could not test C2's survival claim because the Δ5 projection is stricter than the P4-D4 guard. A re-run of the P4-D4 W1 check on Qwen with the P4-D4 criterion would settle it: guard only, which is how gemma was judged. It needs:
   - a new pre-registration;
   - an explicit safety decision, because without Δ5 a request can briefly push headroom toward the 4 GiB guard. P4-D3 saw swap onset near 3.1 GB.

   Estimated cost: about 1 GB of writes and under 1 h. **Not authorized; not run.**
2. **Static follow-ups** (prefill chunking, logits, admission). Engineering, not Paper A evidence.
3. **Paper-readiness blockers B2–B4** (related work, figures, scrubbed artifact) remain open (`reports/P4_PAPER_READINESS.md`).

## 6. Reproducibility record
- **Protocols:** `docs/P4D0_PROTOCOL.md` … `docs/P4D6_PROTOCOL.md`, each committed before its data, with dated amendments.
- **Frozen hashes:** `results/p4d*/frozen.json`, re-verified before every analysis.
- **Code:** `experiments/p4d0/` … `experiments/p4d6/`. Later phases reuse earlier files unchanged, with any differences applied at run time.
- **Write ledgers and safety references:** `results/p4d*/write_ledger.jsonl`, `swap_ref_mb.txt`.
- **Environment:** MLX 0.32.5 in the LM Studio engine Python (`app-mlx-generate-mac26-arm64@45`); models `gemma-4-E4B` 4-bit and `Qwen3-VL-8B-Instruct-MLX-4bit`. The path layout is machine-specific; the release artifact needs an environment recipe (B4).
