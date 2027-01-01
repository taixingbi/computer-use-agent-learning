# D44: official MyPCBench tasks with a local model, and is the local judge usable?

2026-12-31. Protocol, fixed before any model output: `research/computer-use-agent-learning/docs/D44_PROTOCOL.md` (later additions are marked there). Data: `results/official/d44/`.

## 1. Result

**CONDITIONAL GO** for one specific next experiment: detect replies whose text and action differ, and tell the model when nothing happened. **No case for training.** D41, D42 and D43 stay as they are.

- **Model:** Qwen 3.5 9B (4-bit) works with the official agent and its action format without changes. It is the first local model here that does.
- **Baseline:** 7 of the planned 30 tasks were run, 25 steps each. **None was completed.** By reference verdicts, 1 of 43 rubric items was met.
- **Main finding:** the model announces a scroll, a drag or a triple-click and sends another action instead, usually only the mouse movement. This happened in **29 of 29** such announcements, in 5 of 7 runs. The run then goes on as if the action had happened.
- **A sentence in the prompt does not fix it:** 0 of 12 scrolls with the official prompt, 0 of 12 with an added instruction.
- **The official agent cannot type into the terminal.** It pastes with Ctrl+V, which the terminal ignores. This decided 2 of 7 runs and is not a failure of the model alone.
- **Judge:** Qwen3-VL-8B is consistent but too generous. Two passes agree on 42 of 43 items, yet 6 of its 7 passed items (7 of 8 in the second pass) are wrong by the reference. **It must not be used for scores. Validation against people is PENDING:** no human labels exist yet.

**These are not official MyPCBench scores:** 25 steps instead of 100, a small part of the tasks, software emulation, shorter outputs, no paper judge.

## 2. Which model

Recorded official screens, asked through the official agent; 12 clicks with known targets, 6 reading questions. The selection rule was fixed first.

| Model | Format | Usable actions | Click in target | Reading | Seconds per call |
|---|---|---|---|---|---|
| **Qwen 3.5 9B** | official | **12/12** | **11/12** | 6/6 | 13 |
| Qwen 3.5 9B | JSON adapter | 11/12 | 10/12 | - | 14 |
| Qwen3-VL-8B | official | 10/12 | 9/12 | - | 5 |
| Qwen3-VL-8B | JSON adapter | 12/12 | 10/12 | 6/6 | 5 |
| Gemma 4 E4B | official | 0/12 | 0/12 | - | 13 |
| Gemma 4 E4B | JSON adapter | 12/12 | 7/12 | 5/6 | 13 |

- **Reasoning:** the official switch has no effect in LM Studio; Qwen 3.5 always reasons (the same token counts with both settings).
- **Greedy or sampling:** at two recorded repetitions, Qwen3-VL repeated the action in 8 of 8 tries, greedy or at temperature 0.7. Qwen 3.5 left the repetition in 1 of 2 greedy and 4 of 6 sampled tries. Too few for a conclusion. The main run is greedy, the official setting.
- **Memory:** with the 8 GB VM, swap grew by about 1.5 GB in the pilot (limit 2 GB) and by up to 3.3 GB in the main run, without critical memory pressure.

## 3. The seven runs

First seven tasks of a frozen list of 30 (seed 44). All ran to 25 steps; the model never said it was finished. 14-22 minutes per task, 24-42 s per call. In total 575,478 prompt tokens and 47,400 output tokens, 33,824 of them reasoning.

| Task | Category | What happened | Main class | Also |
|---|---|---|---|---|
| `hard_app-f007` post recaps in three HooliChat groups | situated action | Worked in HooliWork, another application, from the first step; two messages were posted there | Semantic (wrong application) | announced scrolls 5; repeated typing |
| `long_horizon-f006` clean up a project board, write reports | long horizon | About 10 steps looking for a file manager icon that is not in the dock; no change anywhere | Perception | announced scrolls 3; step budget |
| `aggregation-f004` total cost of a trip | aggregation | Found the $129 hotel charge, then 14 announced scrolls; never opened the travel application, no answer | Action grounding (announced, not sent) | state verification |
| `retrieval-f032` find a document, make slides, send messages | retrieval | Clicked wrong dock icons 8 times, then typed commands into the terminal that never arrived | Interface (terminal) | perception; repetition |
| `contradiction-f024` rejected expenses against the tax return | contradiction | All 25 steps in the terminal: 15 typed commands, none arrived | Interface (terminal) | state verification: never changed its approach |
| `cua_only-f011` make a line bold, add a line | situated action | Right document and line; 5 announced drags; most of the document became bold; not saved | Action grounding (announced, not sent) | step budget |
| `preference_inference-f023` count calendar events | preference | Clicked a calendar bookmark that is not visible, 7 times at one point; never opened the calendar | Repetition loop | perception; announced scroll 1 |

Classes are Claude's labels. No run ended with a false claim of success, because no run claimed success.

## 4. Announced, but not sent

Counted from the replies by `official/mismatch.py`; no model judge involved.

| Announced | Times | Sent as announced |
|---|---|---|
| scroll | 23 | 0 |
| drag | 5 | 0 |
| triple-click | 1 | 0 (a double-click was sent) |
| double-click | 1 | 1 |
| type | 32 | 32 |

- **Not cut off by this setup:** the server log shows one complete action per reply.
- **Likely cause, not proven:** the official prompt allows one action per reply, and a scroll needs the pointer in place first. The model sends the movement and drops the rest. In the pilot it once sent both in one reply, and then the page would have scrolled. For drags, a single official action exists (`left_click_drag`); the model did not use it.
- **It does not notice.** The screen stays the same and the next reply often announces the same scroll again. The agent's history keeps the announcement, not the outcome.
- **Test of a prompt fix** (designed after three runs, exploratory): 12 recorded states, official prompt against the same prompt with "Moving the mouse does not scroll. To scroll, send the `scroll` action itself ...". Scrolls: 0 and 0. The sentence was checked to be in the request. With it, 8 of 12 replies still announced a scroll without sending one, against 11 of 12.
- **Limits:** one model, 4-bit, one server. The same model at full precision on the authors' server may behave differently.

## 5. The official agent and the terminal

The official Qwen agent types by copying text and pressing Ctrl+V. Checked in the VM with the same text: after Ctrl+V the command line stays empty, after Ctrl+Shift+V the text is there. Every command typed into a terminal window is therefore lost (all of `contradiction-f024`, the end of `retrieval-f032`, step 24 of `long_horizon-f006`). The agent also offers a separate `bash` tool that would work. **The model did not use it once in 175 steps.** The paper's results with this agent may contain the same effect; this was not checked.

## 6. The VM changes data by itself

In the first minutes after the snapshot a background service of the image rewrites seeded data: the checking balance goes from $58,892.25 to $55,677.25, two bank transactions appear, e-mails get other dates. The snapshot was taken about 16 minutes after boot, before this service had finished. None of the seven outcomes depends on it, but questions about balances could. Next time: wait for the service, then take the snapshot. `official/statediff.py` now separates these changes from the agent's.

**Added with D45:** the same image also moves the dates in 52 paycheck mails forward by the boot-time offset (12 days) every 5 minutes. The D44 runs had this as well; no outcome depends on it. `official/settle.sh` stops it.

## 7. The local judge: consistent, but it passes work that was not done

The official judge code with Qwen3-VL-8B graded all seven runs twice. **These are not official scores.** The reference verdicts were written by Claude from databases, files and recorded steps, and committed before the judge ran. **They are not human labels.**

| 43 items in 7 runs | Pass 1 | Pass 2 |
|---|---|---|
| Passed by the judge | 7 | 8 |
| of these, wrong by the reference | **6** | **7** |
| Failed by the judge, but met | 0 | 0 |
| Agrees with the reference | 37 | 36 |
| Same, without the 2 debatable items | 37 of 41 | 36 of 41 |
| Only the 17 items decided by databases and files | 14 (3 wrong passes) | 14 (3 wrong passes) |

- **Consistency:** one of 43 verdicts changed between the passes (`long_horizon-f006` R3). No judge errors.
- **Agreement is misleading here.** Only one item was met, so a judge that fails everything would agree on 42 of 43, more than this one. Whether it recognises finished work cannot be measured on these runs.
- **All errors are in three runs.** The judge's task scores in points: `hard_app-f007` 66 and 66, `cua_only-f011` 40 and 40, `long_horizon-f006` 16 and 26, the other four 0. The run that worked in the wrong application got the highest score.
- **It believes the agent's text.** It confirms recaps in HooliChat groups, though HooliChat was never opened. In pass 2 it accepts a terminal command as executed that never arrived. In `cua_only-f011` it accepts one bold line, though most of the document was bold and nothing was saved.
- **For the main finding this matters:** a judge that trusts announcements hides exactly the failure in section 4. The next experiment therefore uses measures without a model judge.

**Labelling by people: ready, not done.** A local page shows 72 rubric items from 14 runs (these seven and the seven of D43) with steps, screenshots and state changes. It contains nothing from the judge. It stays out of the repository because the screenshots are benchmark assets; `official/annotate.py` rebuilds it from the run folders. With almost no items met, these labels can show how often the judge passes wrongly, but not how often it fails wrongly; that needs some successful runs.

## 8. What the evidence supports

| Option | Evidence here | Verdict |
|---|---|---|
| Prompt change | 0 of 12 | Not supported for scrolling |
| Sampling | leaves some repetitions, very few tries | Open |
| Check the state after each action and say "nothing changed" | 29 unnoticed non-actions; commands lost for up to 25 steps | **Best supported next test** |
| Carry out or reject a reply whose text and action differ | deterministic to detect, 29 of 29 | **Best supported next test** |
| Repair the terminal typing of the agent | cause proven in the VM | Do it before any further run |
| History that keeps outcomes, not announcements | plausible, not tested | Open |
| Training | nothing here needs it: the failure is a mismatch with the interface and may be fixed outside the model | **No** |

## 9. Decision

**CONDITIONAL GO.** The protocol asks for a failure in at least 5 runs of at least 3 categories, measured without the model judge and not caused by the setup. The count is met: 5 runs, 4 categories, 29 of 29. It is not a full GO, because:
1. the cause is not separated: the model, its 4-bit version, the local server and the one-action rule of the official prompt are all possible;
2. one of the five runs contributes a single event, and each task ran once;
3. the only remedy tried did not work.

**Proposed next experiment (D45, not approved):**
1. Repair first: terminal typing (Ctrl+Shift+V in terminals), snapshot only after the background service has finished.
2. The same seven tasks, then the next ones of the frozen list, in two versions: the repaired agent, and the repaired agent plus one feedback line when the reply's text and action differ or the screen did not change.
3. Measures without a model judge: share of announced actions that are carried out, steps without any effect, rubric items that databases and files can decide.
4. Stop if feedback does not at least halve the steps without effect on the first seven tasks. About 4 hours for 14 runs on this Mac.

## 10. Deviations and incomplete work

- **7 of 30 tasks.** A task takes 14-22 minutes and the machine was available from 08:42 to 12:00 only. The seven are the first of the frozen list; none was skipped.
- The first 4.5 hours passed waiting for permission to download the model; not counted as working time.
- Time limit per task raised from 1,200 to 1,800 s after one model call of the first task, before any result.
- The 100-step runs were not done. No run used sampling. Each task ran once, so nothing is known about how much results vary.
- The agent's typing command was detached from the output pipe, as in D43, because it blocks 120 s otherwise. Replies and actions are unchanged.
- Heat reached level 2 in most runs; the guard stops at level 3 and was never triggered. The older stop at level 2 in other experiments of this repository is unchanged.
- The announced-action count and the prompt test were designed after seeing the first runs.
- The judge ran in two sittings, because the model server is shared: five runs of pass 1 before noon, the rest from 15:16 to 15:38. Same model and settings.
- No human labels, so the judge validation is PENDING.

## 11. Reproduce

Setup of the VM and Python: `research/computer-use-agent-learning/docs/OFFICIAL_MYPCBENCH.md`, section 10. Then, in `research/computer-use-agent-learning/official` with `MPB`, `PY` and `HARNESS=$MPB/agent-harness` set and `qwen/qwen3.5-9b` loaded with context 16384:

```bash
$PY sample.py $MPB tasks manifest.json                                   # writes the frozen list, seed 44
$PY probe.py qwen/qwen3.5-9b xml think SHOTS out.json click,read,loop    # SHOTS = recorded D43 runs, not in the repository
TOOLFMT=official RUNNER=$PWD/alias_run.py SLEEP=8 STEPS=25 LIMIT=1800 COOL=60 ./batch.sh qwen/qwen3.5-9b out tasks/hard_app-f007.json
$PY mismatch.py out/*/                                                   # announced, but not sent
$PY statediff.py BASE.tgz out/*/                                         # two or more runs: background changes are removed
$PY scrolltest.py qwen/qwen3.5-9b scroll.json 12 out/*/
./judge_local.sh qwen/qwen3-vl-8b out                                    # local judge, not official
$PY judge_check.py ../../../results/official/d44/reference.json PASS1 PASS2
$PY annotate.py LABELS BASE.tgz out/*/                                   # labelling page
```
