# Single-agent computer use: failure analysis and post-training opportunities

Does a small local model, used as a single computer-use agent, have a capability gap that training could fix? This track measures where two local models fail on simulated multi-application tasks, what is missing when they fail, and whether cheap changes already close the gap. No model is trained.

**Result: NO-GO for post-training.** First study (D41): the two models fail for different reasons; `docs/REPORT.md`. Follow-up (D42): with every fact supplied, Gemma decides 13 of 18 new tasks correctly and Qwen 4 of 18, but they do not fail in the same families; `docs/DECISION_REPORT.md`. Both have incomplete runs. On official tasks (D44), Qwen 3.5 9B completed none of 7 and never carried out the scrolls and drags it announced; `reports/D44_official_baseline.md` in the root folder. Telling it so did not help (D45, NO-GO); `reports/D45_action_feedback.md`. Nor did another format rule in the prompt (D46, NO-GO); `reports/D46_action_format_diagnostic.md`. Correct examples in its history did (D47); `reports/D47_corrected_history.md`. An example in the prompt works only before the first failure (D48, INCONCLUSIVE); `reports/D48_prompt_example.md`. Failed steps left out plus an example was a fix candidate (D49); `reports/D49_history_and_errors.md`, but missed its entry test for whole runs; `reports/D49_ADDENDUM_regression_check.md`. The example alone ends the unsent actions in four whole tasks (25 to 0), yet solves none (D50, ENGINEERING FIX ONLY); `reports/D50_end_to_end.md`. Nor do up to 100 steps (D52, MIXED: three tasks, none completed); `reports/D52_long_horizon_capability.md`. Next steps: `docs/ROADMAP.md`.

- `docs/PROTOCOL.md`: questions, tasks, arms, decision rule (frozen before held-out runs)
- `docs/LITERATURE_BENCHMARKS.md`, `docs/LITERATURE_LEARNING.md`: benchmarks and prior art
- `docs/BENCHMARK_COMPATIBILITY.md`: what can run on this machine (corrected by D43)
- `docs/PHASE0_ASSET_AUDIT.md`: what was reused, with source commits
- `cual/`: `env` (applications and grading), `tasks` (13 families), `agent` (agent and arms), `attribute` (failure labels), `learn` (demonstrations and lessons), `run`, `analyze`, `mixed` (learning signal), `gui` (same tasks in a real browser)
- `docs/DECISION_PROTOCOL.md` and `dm/`: the follow-up. `families` (six families with solver), `run`, `sandbox` (runs model-written programs), `analyze`, `reward`, `lenient`, `lenient_code`, `pick`

- `docs/OFFICIAL_MYPCBENCH.md` and `official/`: the official MyPCBench on this Mac without KVM (D43). `boot.sh` (virtual machine), `run.sh`, `batch.sh` (official runner), `alias_run.py` (labelled adapters), `judge_local.sh`, `statediff.py`, `pick.py`, `save.py`, `stub.py`. Trajectories: `results/official/`
- D44, first tasks of a frozen sample: `docs/D44_PROTOCOL.md`; in `official/`: `sample.py` (frozen list), `probe.py` (model check), `mismatch.py` (announced, but not sent), `scrolltest.py`, `judge_check.py`, `annotate.py` (labelling page for people). Data: `results/official/d44/`
- D45, feedback on actions without effect: `docs/D45_PROTOCOL.md`; in `official/`: `feedback.py` (check and feedback line), `reaction.py` (what follows such a step), `settle.sh` (stops the date drift of the VM image). Data: `results/official/d45/`
- D46, format rule in the prompt: `docs/D46_PROTOCOL.md`; in `official/`: `format_replay.py` (replay of recorded states, parser check), `history.py` (does the first scroll decide the later ones). Data: `results/official/d46/`
- D47, corrected history: `docs/D47_PROTOCOL.md`; in `official/`: `history_replay.py`. Data: `results/official/d47/`
- D48, example in the prompt: `docs/D48_PROTOCOL.md`; in `official/`: `context_replay.py`. Data: `results/official/d48/`
- D49, history and other failures, two models: `docs/D49_PROTOCOL.md`; in `official/`: `audit.py` (failures in the recorded runs), `history_arms.py`. Data: `results/official/d49/`
- D50, whole tasks with a prompt example: `docs/D50_PROTOCOL.md`; in `official/`: `clean_history.py` (the intervention), `regress.py` (entry test), `prewarm.py`, `actions.py` (VM checks), `paired.py`, `export.py`. Data: `results/official/d50/`
- D51, labelling for people: `official/annotate.py`. Summary of D48 to D51: `reports/D48_D51_SUMMARY.md`
- D52, up to 100 steps: `docs/D52_PROTOCOL.md`; in `official/`: `watch.py` (application data at steps 25, 50, 75; ends stuck runs), `progress.py` (counts per quarter, decision rule). Data: `results/official/d52/`

The tasks in `cual/` and `dm/` are not official benchmark tasks. The runs in `results/official/` use official tasks, but their results are not official scores.

## Reproduce
```bash
.venv/bin/python -m pytest -q tests/unit/test_cual.py          # from the repository root; no model
cd research/computer-use-agent-learning
R=../../results/cual; P=../../.venv/bin/python; mkdir -p $R/rerun

# Analysis from the committed runs; no model
$P -m cual.analyze $R/heldout.jsonl $R/rerun/summary_all.json    # ignore its pooled values: the models ran different tasks
$P -m cual.sensitivity $R/heldout.jsonl $R/rerun/sensitivity.json
# samples.jsonl and retry.jsonl do not exist yet: those blocks did not run, so only arm compliance is reported
$P -m cual.mixed $R/samples.jsonl $R/heldout.jsonl $R/retry.jsonl $R/rerun/signal.json

# New runs: LM Studio on localhost:1234, one model loaded, context 8192, parallel 4
./swap.sh qwen/qwen3-vl-8b                                     # or google/gemma-4-e4b; unloads the other one
export MAFR_MODEL=qwen/qwen3-vl-8b
$P -m cual.run --split dev --seeds 0:4 --arms B0,DEC,O1,O2 --out $R/rerun/dev.jsonl
$P -m cual.run --learn $R/rerun/dev.jsonl --extra $R/rerun/experience.json --out $R/rerun/dev.jsonl
$P -m cual.run --split heldout --seeds 0:3 --arms B0,O1,O2,DEC,B1,B2,B3,B4,B5,B6 --extra $R/rerun/experience.json --out $R/rerun/heldout.jsonl
```
Expect 1-3 tasks a minute. Finished runs in an output file are skipped. The response cache is not committed.

### Follow-up study (D42)
```bash
.venv/bin/python -m pytest -q tests/unit/test_dm.py            # from the repository root; no model; macOS (sandbox-exec)
cd research/computer-use-agent-learning
O=../../results/dm; P=../../.venv/bin/python

# Analysis from the committed runs; no model
$P -m dm.analyze $O/runs.jsonl $O/samples.jsonl $O/reasoning.jsonl /tmp/summary.json
$P -m dm.reward $O/runs.jsonl $O/samples.jsonl /tmp/reward.json
$P -m dm.lenient ../../results/cual/heldout.jsonl $O/reasoning.jsonl     # reasoning on and off
$P -m dm.lenient_code $O/runs.jsonl                                      # runs the model-written programs again

# New runs: finished runs in the output are skipped. Nobody else may use the server: a request for the other model loads it too and can crash the first.
export MAFR_MODEL=google/gemma-4-e4b; ./swap.sh $MAFR_MODEL
$P -m dm.run --old --arms DEC --seeds 0:2 --effort on --cap 4500 --out $O/reasoning.jsonl
$P -m dm.run --arms F,P,C,R,O2,O1,B0 --seeds 0:3 --effort on --cap 4500 --out $O/runs.jsonl
export MAFR_MODEL=qwen/qwen3-vl-8b; ./swap.sh $MAFR_MODEL             # no --effort: this model has no switch
$P -m dm.run --arms F,P,C,R,O2,O1,B0 --seeds 0:3 --cap 3000 --out $O/runs.jsonl
```
Expect about 45 seconds of server time per Gemma decision.
