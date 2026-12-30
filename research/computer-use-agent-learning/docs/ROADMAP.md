# Roadmap: single-agent computer use

**State: NO-GO for training (D41, D42; 2026-12-30).** See `REPORT.md` and `DECISION_REPORT.md`. Nothing below is approved or started.

**Settled by D42:** the hypothesis left open by D41, "still wrong with every fact supplied", was tested on six new families. It holds strongly for Qwen, weakly for Gemma with reasoning on, and not in the same families.

1. **Do not train** on decision-making as a general gap of small models. There is no evidence for it.
2. **Cheap fixes first, no training:** sampling instead of greedy decoding for Qwen (7 of its 14 failures are repetition loops); reasoning on for Gemma; a ready-made calculator and constraint checker as a tool, instead of asking the model to write a program.
3. **Only if a new question needs it:** complete the missing runs (`B0`, `O1` and feedback in both models; `P` and `C` for Gemma), about 2 hours of server time. They cannot reverse D42.
4. **Before any reward is used for training:** at least 10 candidates per task that meet all constraints, and checks of intermediate values, because answers were sometimes right for wrong reasons.
5. **Official benchmark:** MyPCBench on a Linux KVM machine with an approved judge budget, or iOSWorld after installing the iOS Simulator. More useful than another simulated study.

**Reopen training only if** a deficiency appears in at least two models with suitable reasoning settings, in the same families, on an official benchmark, and survives step 2.
