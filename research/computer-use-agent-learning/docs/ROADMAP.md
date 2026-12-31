# Roadmap: single-agent computer use

**State: NO-GO for training (D41, D42). CONDITIONAL GO for a small evaluation on the official MyPCBench (D43) and for one test of action feedback on it (D44; 2026-12-31).** See `REPORT.md`, `DECISION_REPORT.md`, `OFFICIAL_MYPCBENCH.md` and `reports/D44_official_baseline.md`. Nothing below is approved or started.

**Settled by D42:** the hypothesis left open by D41, "still wrong with every fact supplied", was tested on six new families. It holds strongly for Qwen, weakly for Gemma with reasoning on, and not in the same families.

1. **Do not train** on decision-making as a general gap of small models. There is no evidence for it.
2. **Cheap fixes first, no training:** sampling instead of greedy decoding for Qwen (7 of its 14 failures are repetition loops); reasoning on for Gemma; a ready-made calculator and constraint checker as a tool, instead of asking the model to write a program.
3. **Only if a new question needs it:** complete the missing runs (`B0`, `O1` and feedback in both models; `P` and `C` for Gemma), about 2 hours of server time. They cannot reverse D42.
4. **Before any reward is used for training:** at least 10 candidates per task that meet all constraints, and checks of intermediate values, because answers were sometimes right for wrong reasons.
5. **Official benchmark: MyPCBench runs on this Mac** (D43), and Qwen 3.5 9B fits the official agent unchanged (D44: 7 of 30 frozen tasks at 25 steps, none completed). In this order:
   1. Repair before any further run: typing into terminals (the official agent's Ctrl+V does nothing there), snapshot only after the VM's background service has finished.
   2. **D45, proposed:** one feedback line when a reply announces one action and sends another, or when the screen did not change. Same seven tasks with and without it, then the next ones of the frozen list. Measures without a model judge. About 4 hours for 14 runs. A sentence in the prompt was tried and did not help (0 of 12).
   3. Judge: 72 rubric items are ready for a person to label (`official/annotate.py`). Without labels, or a budget for the paper judge, there is no valid score. The local Qwen3-VL-8B judge must not be used for scores.
   4. The remaining 23 tasks of the frozen list, 14-22 minutes each.
   The full 184 tasks at 100 steps need a Linux machine with KVM.

**Reopen training only if** a deficiency appears in at least two models with suitable reasoning settings, in the same families, on an official benchmark, and survives step 2.
