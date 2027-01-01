# D45: does telling the agent about actions without effect help?

2026-12-31. Protocol, fixed before the runs: `research/computer-use-agent-learning/docs/D45_PROTOCOL.md` (changes are marked there). Data: `results/official/d45/`.

## 1. Result

**NO-GO.** One factual line of feedback did not reduce steps without effect: **47 of 168 with feedback, 42 of 166 without.** The rule asked for at most half.

- **The model ignores the message.** After "You announced a scroll, but the action you sent was mouse_move. The scroll was not carried out.", the next action was a scroll in **0 of 25** cases. Without the message: 0 of 28.
- **Repetition did not fall.** After a step without effect, the next step sent exactly the same action in 20 of 45 cases with feedback and 11 of 41 without.
- **No task was completed** in either version. Rubric items met: 3 of 43 with feedback, 1 of 43 without. At most one of the two extra items can be related to the feedback.
- **The terminal repair works.** Commands now run in the terminal. In `contradiction-f024`, which D44 lost to this defect, no step was without effect in either version. The task still was not solved.

These are not official MyPCBench scores: 25 steps, emulation, shorter outputs, changed agent, no paper judge.

## 2. The comparison

Qwen 3.5 9B, 4-bit, greedy, official agent with the terminal repair. The same seven tasks as in D44, each once per version, run directly after each other in alternating order. Counted from logs, no model judge. Steps 1-24 of each run.

| Task | Without feedback | With feedback | Lines shown |
|---|---|---|---|
| `hard_app-f007` | 8 | 9 | 9 |
| `long_horizon-f006` | 10 | 0 | 0 |
| `aggregation-f004` | 7 | 14 | 14 |
| `retrieval-f032` | 5 | 2 | 2 |
| `contradiction-f024` | 0 | 0 | 0 |
| `cua_only-f011` | 3 (of 22) | 13 | 13 |
| `preference_inference-f023` | 9 | 9 | 9 |
| **Total** | **42** | **47** | **47** |
| of these, announced and not sent | 30 | 37 | |
| of these, screen unchanged | 29 | 35 | |

A step can belong to both groups.

- **Chance is large.** In `long_horizon-f006` the feedback run never made such a step, so the model never saw a line. The difference of 10 to 0 is therefore not an effect of the feedback. With one run per task and version, this study can show that the large effect asked for is absent. It cannot show that feedback does harm.
- **The count favours feedback in one place.** In `retrieval-f032` the feedback run waited 11 times in front of an unchanged screen. Waiting is exempt by the protocol, so these steps are not in the 2.
- **It works against feedback in another.** In `cua_only-f011` five replies with feedback were cut off at 2,048 output tokens and held no action. The model was discussing its failed attempts at length. The official limit is 32,768. Without these five the totals are 42 and 42, still far from half.
- An announced "type" sent as another action is counted although the protocol does not name it; without it: 42 and 46.

## 3. What the model does with the message

- **Scrolling.** Scrolls were announced in 60 steps and sent in 5. In all five, one reply held both the movement and the scroll. A scroll was never sent on its own. This fits the explanation from D44, that the model wants to send two actions, and the official prompt asks for one. It is still not proven.
- **Amounts grow, the action does not change.** In `aggregation-f004` the model announced scrolls by 5, 10, 15, 20, 50 and 100 units, one after the other, and sent the same mouse movement.
- **Sometimes it does react.** In `cua_only-f011` it wrote about its failed drags and tried other ways to select the line, none of which worked. In `retrieval-f032`, after two lines about clicks without effect, it changed to the terminal and read the right file. These are single cases.

## 4. What the runs achieved

| Task | Without feedback | With feedback |
|---|---|---|
| `hard_app-f007` | three messages, in the wrong application (HooliWork) | the same |
| `long_horizon-f006` | found the board and the filter, changed nothing | read the project notes (1 item), typed a summary, did not send it |
| `aggregation-f004` | stayed in the mail search, no answer | never got past the visible part of the hotel receipt |
| `retrieval-f032` | opened a different document | read the right document (1 item), then only waited |
| `contradiction-f024` | searched files, no answer | the same |
| `cua_only-f011` | **claimed success wrongly** (1 item) | right document opened (1 item), nothing edited |
| `preference_inference-f023` | opened the system's empty calendar, not HooliCalendar | the same |

**The false success matters:** the run split the line "Whitest Sneakers" in two, saved over the original text file, lost the bold format by that, and reported success. It is the first wrong claim of success by this model in our official-task runs. Verdicts are Claude's, not blind to the version and not human labels.

## 5. Cost

| | Without | With |
|---|---|---|
| Model calls | 173 | 175 |
| Prompt tokens | 576,835 | 629,440 |
| Output tokens | 46,856 | 55,811 |
| Model time | 87 min | 94 min |

All 14 runs took 4 h 12 min. No safety stop, no repeated run.

## 6. Two defects found on the way

1. **Date drift in the official image.** `mypcbench-runtime-fixup` runs every 5 minutes and adds the boot-time date offset to 52 paycheck mails again each time. After half an hour a mail of 7 May spoke of a pay period ending in July. The cause is in the image's script, not in emulation; it appears whenever the VM is started on a later day than the image was built. `official/settle.sh` repairs it.
2. **Mouse pointer in the screenshots.** The agent's screenshots contain the pointer, so a click without effect looks like a change. This would have made the count wrong. It was found in the trial and corrected before the 14 runs.

The bank data still changed during every run, in the same way in all 14. The snapshot was therefore not fully settled.

## 7. Decision

**NO-GO for the feedback line, and no extension to further tasks.** The stop rule was fixed in advance and is clearly missed. D41 to D44 stay as they are. **No case for training either:** the scroll failure still looks like a mismatch between the model's habit and the one-action format, which is cheaper to test than to train.

**What D45 changes in our view of D44:** the model does not lack the information that its action failed. It has it in plain words and repeats the action. Pure notification is not enough here.

**Possible, small, not approved:** replay the recorded states, without a VM, with a format that allows movement and scroll in one reply, or a scroll that takes a position. About 15-30 minutes. It would show whether the format is the cause. It would repair this agent and is not by itself a research result.

**Still open from D44:** the 72 rubric items for human labels. D45 does not change that.

## 8. Limits

One run per task and version; one 4-bit model on one server; seven tasks chosen because the problem was found on them; one wording of the feedback, facts only. Other forms, for example rejecting the reply and asking again, were not tested.

## 9. Reproduce

Setup as in D44. After `boot.sh start` and before `boot.sh save`, run `settle.sh`. Then, in `research/computer-use-agent-learning/official`:

```bash
export TOOLFMT=official SLEEP=8 STEPS=25 LIMIT=1800 COOL=60 RUNNER=$PWD/alias_run.py TERMFIX=1 PIN_DATE=YYYY-MM-DD   # day of the snapshot
FEEDBACK=0 ./batch.sh qwen/qwen3.5-9b out/control  tasks/hard_app-f007.json
FEEDBACK=1 ./batch.sh qwen/qwen3.5-9b out/feedback tasks/hard_app-f007.json
python3 feedback.py out/control out/feedback      # steps without effect
python3 reaction.py out/control out/feedback      # what came right after them
```
