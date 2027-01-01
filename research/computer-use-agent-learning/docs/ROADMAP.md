# Roadmap: single-agent computer use

**State: NO-GO for training (D41, D42). CONDITIONAL GO for a small evaluation on the official MyPCBench (D43). NO-GO for feedback on actions without effect (D45) and for another action format in the prompt (D46; 2027-01-01).** See `REPORT.md`, `DECISION_REPORT.md`, `OFFICIAL_MYPCBENCH.md`, `reports/D44_official_baseline.md` , `reports/D45_action_feedback.md` , `reports/D46_action_format_diagnostic.md` , `reports/D47_corrected_history.md` , `reports/D48_prompt_example.md` and `reports/D49_history_and_errors.md`. Nothing below is approved or started.

**Settled by D42:** the hypothesis left open by D41, "still wrong with every fact supplied", was tested on six new families. It holds strongly for Qwen, weakly for Gemma with reasoning on, and not in the same families.

1. **Do not train** on decision-making as a general gap of small models. There is no evidence for it.
2. **Cheap fixes first, no training:** sampling instead of greedy decoding for Qwen (7 of its 14 failures are repetition loops); reasoning on for Gemma; a ready-made calculator and constraint checker as a tool, instead of asking the model to write a program.
3. **Only if a new question needs it:** complete the missing runs (`B0`, `O1` and feedback in both models; `P` and `C` for Gemma), about 2 hours of server time. They cannot reverse D42.
4. **Before any reward is used for training:** at least 10 candidates per task that meet all constraints, and checks of intermediate values, because answers were sometimes right for wrong reasons.
5. **Official benchmark: MyPCBench runs on this Mac** (D43), and Qwen 3.5 9B fits the official agent unchanged (D44: 7 of 30 frozen tasks at 25 steps, none completed). In this order:
   1. Done in D45: terminal typing repaired (`TERMFIX=1`), date drift of the image stopped (`settle.sh`). The bank data still changes once after the snapshot, most likely through the official runner's own start (D48).
   2. **Feedback line: tested, NO-GO (D45).** 47 steps without effect with it, 42 without. **Other format rule in the prompt: tested, NO-GO (D46).** 0 scrolls in 30 replies; the parser is not the cause. **Corrected history: it scrolls in 9 of 10 states once earlier replies hold the scroll call, 0 of 10 if only the false claim is removed (D47).** Possible repair, not approved: the agent adds the announced scroll itself and records the completed reply; its effect on tasks needs runs in the VM. **One worked example in the prompt (D48, INCONCLUSIVE): 5 of 6 at the first scroll of a run, 0 of 7 after unsent ones, and scrolls up went down.** **Failed steps left out of the history plus an example (D49, FIX CANDIDATE): 7 of 10, and the same pattern for missing arguments in Qwen3-VL-8B.** Next, not approved: whole runs in the VM with this repair, after the example is corrected for directions.
   3. Judge: 72 rubric items are ready for a person to label (`official/annotate.py`). Without labels, or a budget for the paper judge, there is no valid score. The local Qwen3-VL-8B judge must not be used for scores.
   4. The remaining 23 tasks of the frozen list, 14-22 minutes each.
   The full 184 tasks at 100 steps need a Linux machine with KVM.

**Reopen training only if** a deficiency appears in at least two models with suitable reasoning settings, in the same families, on an official benchmark, and survives step 2.
