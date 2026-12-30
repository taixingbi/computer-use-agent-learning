# Roadmap: single-agent computer use

**State: NO-GO for training (D41, D42). CONDITIONAL GO for a small evaluation on the official MyPCBench (D43; 2026-12-30).** See `REPORT.md`, `DECISION_REPORT.md` and `OFFICIAL_MYPCBENCH.md`. Nothing below is approved or started.

**Settled by D42:** the hypothesis left open by D41, "still wrong with every fact supplied", was tested on six new families. It holds strongly for Qwen, weakly for Gemma with reasoning on, and not in the same families.

1. **Do not train** on decision-making as a general gap of small models. There is no evidence for it.
2. **Cheap fixes first, no training:** sampling instead of greedy decoding for Qwen (7 of its 14 failures are repetition loops); reasoning on for Gemma; a ready-made calculator and constraint checker as a tool, instead of asking the model to write a program.
3. **Only if a new question needs it:** complete the missing runs (`B0`, `O1` and feedback in both models; `P` and `C` for Gemma), about 2 hours of server time. They cannot reverse D42.
4. **Before any reward is used for training:** at least 10 candidates per task that meet all constraints, and checks of intermediate values, because answers were sometimes right for wrong reasons.
5. **Official benchmark: MyPCBench runs on this Mac** (D43). In this order, each step only if the one before succeeds:
   1. A model that fits the official agent. Qwen3-VL-8B needs a changed tool format. Try Qwen 3.5 9B, which the authors tested (6.5% perfect, 24.1% of rubric items), if it fits in memory next to the virtual machine.
   2. Judge: approve a small budget for the paper judge, or compare a local judge with human labels on at least 50 rubric items first. Without this there is no official score.
   3. Sample 30 tasks, fixed in advance, 25 steps each, about 5 hours per model. Report rubric rate and causes of failure; perfect tasks will be near zero.
   4. Test one cheap fix for repeated actions (stop and say "this action changed nothing"), because loops ended two of the three runs with a working format.
   The full 184 tasks at 100 steps need a Linux machine with KVM.

**Reopen training only if** a deficiency appears in at least two models with suitable reasoning settings, in the same families, on an official benchmark, and survives step 2.
