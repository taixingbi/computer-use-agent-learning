# D45 protocol: does telling the agent about actions without effect help? (fixed 2026-12-31, before any D45 model output)

**Question.** In D44 the model announced scrolls and drags it never sent, and went on after actions that changed nothing. Does one factual line of feedback reduce such steps?

**Approved by the user** on 2026-12-31. No training. No official scores: 25 steps, emulation, shorter outputs, changed agent.

## 1. Repairs, in both arms
1. **Terminal typing:** the agent pastes with Ctrl+Shift+V if a terminal has the focus, with Ctrl+V otherwise (`TERMFIX=1`).
2. **Snapshot:** taken only after the VM's background service has rewritten the seeded data and no database has changed for 5 minutes.
3. **Date:** the date in the prompt is fixed to the day of the snapshot, because the runs may pass midnight.

Everything else as in D44: Qwen 3.5 9B (4-bit), `qwen_cuabash`, official format, greedy, context 16,384, 25 steps, 1,800 s, 8 s before each screenshot, 8 screenshots, 2,048 output tokens, typing detached.

## 2. Arms
- **Control:** the repaired agent.
- **Feedback:** the same, plus one line next to the new screenshot (`official/feedback.py`), kept in the history. Facts only, no advice:
  - announced, but not sent: "You announced a scroll, but the action you sent was mouse_move. The scroll was not carried out."
  - same screen: "The screen did not change after your last action."

The wording is final; it is not tuned on results.

## 3. Tasks and order
The first seven tasks of the D44 list, each once per arm. The two runs of a task follow each other; control first for tasks 1, 3, 5, 7, feedback first for 2, 4, 6. Only complete pairs count. A run hit by an infrastructure fault may be repeated once; both are reported. A short trial on a task outside these seven checks the machinery first and is not a result.

## 4. Measures, all without a model judge
- **Primary: steps without effect.** A step counts if the reply announced a scroll, drag, triple-click or double-click that was not sent, or if the screen stayed the same. Clock bar and blinking text cursor are ignored (threshold set on D44 screenshots). Waiting and shell commands never count for the same screen. Steps 1-24 of each run: the check needs the next screen. By this count the D44 runs had 61 of 168.
- Both parts separately; announced actions that were sent; `bash` calls; completed tasks; claims of success.
- **Progress:** rubric items met by databases, files and recorded steps. Verdicts are Claude's and not blind to the arm.

## 5. Decision
Over the complete pairs, at least five:
- **NO-GO, stop:** the feedback arm has more than half as many steps without effect as the control arm.
- **GO** for the next tasks of the list: at most half, fewer in at least 4 tasks, and not fewer rubric items met.
- **CONDITIONAL GO:** at most half, but one of the other two conditions fails.
- **Inconclusive:** fewer than five pairs, or fewer than 20 such steps in the control arm.

Fewer steps without effect is not yet better work: without progress on the rubric items the report must say so.

## 6. Limits known in advance
One run per task and arm; greedy output still varies with screen timing. One model, one server. The tasks are those on which the problem was found.

## 7. Machine
Exclusive from 18:45 to about 00:15 by agreement with the other session. Stops at heat level 3 or critical memory pressure as in D44; VM paused up to 60 s between runs to cool.

## 8. Changes after the start
All made before any of the 14 runs.
- **Screen comparison (18:50).** Section 4 was set with the agent's own screenshots, on the wrong assumption that they do not contain the mouse pointer. They do, so a click without effect looked like a change. Both arms now compare QEMU's own picture, which has no pointer; the model still sees the agent's screenshot. Checked in the VM with seven known actions. The D44 count of 61 of 168 was made the old way and is therefore too low; it cannot be corrected from the recorded screenshots. Highlighting under the pointer still counts as a change.
- **Snapshot (18:48).** The data never settles by itself. The image's 5-minute service adds the boot-time date shift (12 days today) to 52 paycheck mails again on every run. `official/settle.sh` takes the extra shifts back and sets the script's own shift value to 0. After that a full service run only replaces two mails by identical ones with new ids. The timer stays on. Instead of 5 quiet minutes, one full service run was compared before and after.
- The first trial was stopped after about a minute because of the pointer; nothing of it is used.
- **Noted at 19:50, after the first pair; code unchanged.** (1) The check also counts an announced "Type ..." sent as another action, which section 4 does not name; totals without this kind are reported too. (2) Runs take about 25 minutes, so the end moves to about 01:00. The last task or two run after midnight, when the VM's clock may already show 1 January; both runs of a pair are then affected alike. The date in the prompt stays 31 December.
- **Found after the runs.** (1) The runs ended at 23:08, so none passed midnight. (2) The snapshot was not fully settled: in all 14 runs the bank balance and two bank transactions changed in the same way, as in D44. Comparing one service run before and after was too short to see it. (3) Replies without any action (5, all in one feedback run, cut off at 2,048 tokens) count as steps without effect.
