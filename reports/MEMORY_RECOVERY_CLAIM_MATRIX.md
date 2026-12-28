# Memory Recovery (Paper B) — claim-to-evidence matrix

**Date:** 2026-12-25. Companion to `reports/MEMORY_RECOVERY_FINAL_CLOSURE.md`.

**Status labels:**
- **E (established):** measured under a frozen protocol; the scope is stated in the claim itself.
- **L (limited):** supported, but with a material qualification.
- **H (hypothesis):** not tested.
- **X (not claimable):** must not be claimed.

Every claim's scope is Qwen3-VL-8B 4-bit, MLX, one MacBook Air M5 (24 GB), synthetic tasks.

| # | Claim | Status | Evidence | Qualification |
|---|---|---|---|---|
| M1 | The harness's end-to-end oracle detects duplicate side effects and lost committed work, independently of final state | E | R1 E1 78/78 + tamper; E3 39/39; C4; `reports/R1_validation.md` §2 | Lost-work counting is signature-based (kv:2 artifact) |
| M2 | Journal + idempotency keys + reconciliation (B5/B6) recovered 243/243 with 0 duplicates across 8 kill points and 3 memory-fault kinds | E | `results/r2/analysis.json`; `reports/R2_results.md` §2 | Effectively-once with respect to the mock targets under A1–A5; agent-process crashes only |
| M3 | Baselines without keys (B2–B4) duplicate in about 31% of faults, concentrated in scenario (b) and mid-prefill crashes; restart and naive replay (B0/B1) in about 65% | E | R2 by-point tables | Rates depend on the fault mix of the schedule |
| M4 | The agent claims success in every duplicate episode (overclaim = duplicates) | E | R2 overclaim counts | Consistent with prior work (A11); not new |
| M5 | Verified KV restore recovers about 3.4× faster than recompute at about 4.5K tokens (4.5 s vs 15.4 s median) and needs about 1 GB less transient memory (679 vs 1,698 MB peak rise) | E | R2 memory schedule; M1–M3 calibration | One context length; restore-vs-recompute advantages are known qualitatively (Paper A related work) |
| M6 | At short contexts (≤ about 370 tokens), recovery time is dominated by process restart and model load (2.3–2.7 s for every baseline) | E | R2 kill schedule | Includes about 0.6–1.0 s of model load from page cache |
| M7 | Per-step KV checkpointing costs 147,456 B/token, about 0.33–0.38 GB of SSD writes per episode here | E | R1 E6; R2 ledger (204.49 GB) | Device bytes include all processes |
| M8 | Resume after a mid-decode crash is token-identical to the uninterrupted run, for both restore and recompute | L | R1 E5, n = 3 | Greedy decoding, short contexts |
| M9 | Recovery-induced memory re-faults were rare (projected 3/1,722; B5 0/252) | L | R2 §4 | **Projections, not OS events**; the memory stress was milder than planned (closure §3.1) |
| M10 | No OS memory-pressure event, swap growth or guard trip occurred in any R1/R2 run | E | R2 §4; ledgers | Safety outcome, not a research finding |
| M11 | The registered kill criterion fired, so a resource-aware recovery controller has no contribution to make under the tested conditions | E | D27; `analysis.json` kill_criterion | The conditions were milder than planned |
| M12 | B5 is a novel recovery algorithm | **X** | — | B5 is prior art (P1-B3, A11) used as the substrate |
| M13 | Recompute-based recovery is safe under severe memory pressure | **X** | — | Not tested (closure §3.1) |
| M14 | A correctly calibrated, tighter co-tenant would make recompute re-fault more often than restore | H | R1 E2f n = 2 (suggestive only) | Requires a new pre-registration |
| M15 | Mid-prefill crashes behave like "result received, not yet durable" | E | R2 by-point (12/27 duplicates for B2–B4); code path (observe before durable_ack) | A property of this harness's step ordering |
| M16 | A damaged KV checkpoint restored without verification produces a visible failure (garbage tokens), not a silent wrong action | L | R1 E2llm; R2 control 9/9 not completed | 64 flipped bytes; other corruption patterns are untested |
