# Roadmap: single-agent computer use

**State: NO-GO for training (D41, 2026-12-30).** See `REPORT.md`. Nothing below is approved or started.

1. **Finish the missing runs** (no new design; the server must be free for about 4 hours): Qwen B0 (`h_reschedule`) and B2-B6, seed 2, repeated samples in both models, RETRY, and Gemma with reasoning on. Finished runs are skipped. This completes the evidence; it cannot reverse G1.
2. **Test the new hypothesis on new families:** "still wrong with every fact supplied" as one pre-registered cause, at least 8 new families, 3 seeds, two models, and Gemma with reasoning on. The present held-out families are used up for this question.
3. **Remove what needs no training first:** argument checks, constrained decoding, a stop on repeated rejected calls, and a code tool the models actually use.
4. **Official benchmark:** iOSWorld after installing the iOS Simulator, or MyPCBench on an x86-64 KVM machine with an approved judge budget.
5. **Only if 2 passes, the gap survives 3, and at least 30% of task groups give mixed results:** compare decision-only training with full-episode training at equal budget on unseen families, then repeat the oracle ladder. Expect a negative result.

**Stop the track** if step 2 fails or step 3 closes half of the gap.
