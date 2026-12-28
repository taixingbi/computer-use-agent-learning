# Paper A: read-only audit for the Qwen3-VL restore-position issue found in Paper B R1

**Date:** 2026-12-25. **Mode:** read-only. No Paper A code, results or reports were changed.

**Trigger:** R1 amendment 0 (`docs/AGENT_RECOVERY_R1_PROTOCOL.md` section 10).

## 1. The mechanism
In mlx-vlm 0.8.3, `qwen3_vl/language.py` (`LanguageModel.__call__`) behaves as follows when no `position_ids` argument is passed:

- **The model instance has never run an offset-0 forward** (`_rope_deltas` is None). The next forward recomputes positions from 0 for its input, even when the cache already holds tokens. This happens, for example, in a new process after a KV restore. Positions are then wrong.
- **Any earlier forward has set `_rope_deltas`.** It is 0 for text. Offset > 0 forwards then use `offset + _rope_deltas`, which is correct. Nothing in Paper A resets these fields: there is no image input and no `generate` call.

Only Qwen3-VL is affected. Gemma-4 uses a different model class.

## 2. Findings
- **No Paper A Qwen restore is affected.**
  - **Only one Qwen MLX experiment.** P4-D6 is the only Paper A experiment that ran Qwen3-VL in MLX: `env6.patch()` sets the model directory.
  - **Same model instance throughout.** In P4-D6, every restore and every forward after a restore runs in the same process and model instance. Each of them follows earlier offset-0 prefills. The sites checked are `audit6.py` (one `load()`), `fault6.py` → `p4d5/fault5.py`, `scale6.py` → `p4d5/scale5.py` (warm-up, then B1–B6, then B7) and `pol6.py` → `p4d5/pol5.py` (warm-up).
- **The cross-process restore tests used Gemma.** These are `p4d1/persist_tests.py` and `persist_part2.py`, and Gemma is unaffected. P4-C1-V used llama.cpp, not mlx-vlm.
- **The evidence agrees.** I re-read the result files:
  - `results/p4d6/audit/audit.json`: `continuation_equal_recompute` is true and `fp_equal` is 2/2;
  - `results/p4d6/fault/fault.json`: 18/18 fault cases have `continuation_equal_reference` true;
  - the verification-off control changed tokens in 1/3 runs, as reported;
  - P4-D6 B7: post-restore continuation equal at 1K, 2K and 4K.

  Wrong positions would almost certainly have changed these greedy continuations.
- **Restore latency claims** (for example the cold-restore speed-up) and **KV fingerprint claims** cannot depend on positions.

## 3. Conclusion and correction process
- **No Paper A claim needs correction.** These were checked and are unaffected: `CLAIMS_TABLE.md` (`qwen_faults` 18/18, `qwen_phaseC_D_restores_silent`, `qwen_cold_restore_speedup_x`), `P4D6_final_decision.md` "Recovery GO", `P4D6_scaling.md` B7, and `paper/paper_a_draft.md` (P4-D6 18/18, 56/56, the 3/3 control).
- **No correction process is proposed.**
- **Recommended manuscript caveat** (for approval, not applied). A one-sentence note that cross-process restore with mlx-vlm's Qwen3-VL wrapper requires explicit position ids, and that all of Paper A's Qwen restores were in-process.

Method: a delegated read-only code and result review. The key evidence was re-checked directly: position_ids is used only in Paper B code; the model directories; and the result fields above.
