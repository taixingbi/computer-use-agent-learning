# D44 protocol: official MyPCBench baseline (fixed 2026-12-31, before any D44 model output)

**Question.** How does a local model that fits the official agent do on a mixed sample of official tasks, where does it fail, and can a local judge be trusted?

**Time.** Eight hours of work. Started 04:03, waited 04:06-08:42 for the user's answer on a download; that wait is not counted, so the latest stop is 16:30. The machine is shared: until 12:00 it is reserved for this study, later only if the other project agrees.

## 1. Model pilot (`official/probe.py`, `official/probes.json`)
Recorded official screenshots, asked through the official agent class: 12 single clicks with known target boxes, 6 reading questions, 2 recorded repetitions (greedy once, temperature 0.7 three times). Candidates: Qwen3-VL-8B, Qwen 3.5 9B, Gemma 4 E4B, all 4-bit, context 16,384, one request at a time, VM running. Formats: official XML (agent unmodified) and the JSON adapter.

A configuration is eligible if all hold:
1. at least 11 of 12 click requests give an action that the official parser executes;
2. at least 9 of 12 clicks land in the target box;
3. median time per call at most 40 s;
4. memory: the kernel never reports critical pressure and swap grows by less than 2 GB.

Choice among eligible ones, in this order: official format without changes before JSON; more clicks in the box; faster. **Task scores play no part.** If none is eligible, the one with the most hits is used and this is reported. Decoding stays at the official temperature 0; sampling is only described.

## 2. Main run
- Tasks: `results/official/d44/manifest.json`, 30 tasks, seed 44 (`official/sample.py`), in this order. Whatever is finished when time ends is a prefix of the list. No task is skipped or repeated because of its result. A task hit by an infrastructure fault may be repeated once; both attempts are reported.
- Agent `qwen_cuabash` (screen and shell, as in the paper), 25 steps, 1,200 s per task, 8 s between action and screenshot, 8 screenshots, 2,048 output tokens. Clean snapshot before every task.
- 100-step runs, only if time remains after the judging: tasks 1 and 4 of the manifest, reported separately.
- Fixed typing: the detached clipboard call from D43 is used in every run, because the original blocks 120 s per typed text. This is a change to the agent's timing, not to its actions.

**None of this gives official scores:** fewer steps, emulation, shorter outputs, no paper judge.

## 3. Judging
Official judge code with Qwen3-VL-8B, last 8 screenshots, two passes, temperature as the judge code sets it. Reference: checks on application databases where the criterion can be decided from them, written without looking at the judge's verdicts. Human labels: the blinded package. Without them the judge is PENDING.

## 4. Failure classes
One main class per run, decided from actions, replies, screenshots and databases, with the step that shows it: perception, action grounding, action format, repetition loop (same action at least 5 times in a row), planning, semantic (did something else than asked), state verification, false completion, step budget, infrastructure. Further classes are noted as secondary. The labels are Claude's, not a human's.

## 5. Decision
- **GO**: a specific next experiment is supported by a failure that appears in at least 5 runs of at least 3 categories, not caused by the setup, and measured without the model judge.
- **CONDITIONAL GO**: such a pattern exists but in fewer runs, or its cause is not separated from the setup.
- **NO-GO**: no such pattern. **BLOCKED**: fewer than 5 valid runs.
Training is not a possible outcome of this study.

## 6. Changes after the start
- **09:18, before any task had finished:** time limit per task 1,800 s instead of 1,200 s. Calls take 30-60 s on real tasks, so the old limit would have stopped runs near step 20 and mixed up time and step limits. Reason: call times only, no result had been seen. The first task, stopped after its first call, starts again.
- **Pilot outcome:** Qwen 3.5 9B with the unmodified official format, by the rule in section 1. The switch for reasoning has no effect in LM Studio: both settings gave the same number of reasoning tokens.
- The machine is given back from 12:00 to 15:30; judging moves to 15:30-16:30.
- Between tasks the VM is paused for at most 60 s to cool; a run stops at heat level 3 or critical memory pressure.

## 7. Added after task 3: announced scrolls
In the first three runs Qwen 3.5 9B wrote "scroll" 22 times and sent only `mouse_move` each time. The server log shows that nothing was cut off. This test was designed after seeing that, so it is exploratory:
- States: every such step in the finished runs, at most 12, spread evenly. History and screens as recorded.
- Two variants, greedy: official prompt, and the same prompt plus one sentence (`HINT` in `official/scrolltest.py`), fixed before the first call.
- Measure: does the reply contain a scroll action? It does not show whether tasks would then succeed.
- The main run is not changed.
