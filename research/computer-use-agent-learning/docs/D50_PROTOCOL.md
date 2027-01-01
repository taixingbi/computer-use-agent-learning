# D50 protocol: does the combined intervention help on whole tasks?

January 1, 2027. Part 1 is fixed before any reply of the regression check, part 2 before any D50 run. D41 to D49 stay as decided; the D49 thresholds are not changed.

## Part 1: regression check (addendum to D49)

**What went wrong.** D48's scroll example turned 3 of 3 upward scrolls down. D49's example (click, then Ctrl+A) turned 1 of 2 that were right before. Looking again at the saved data:
- The official tool description of the amount is only "Scroll amount.". **The sign is never explained.**
- The unchanged agent already gets it wrong: in `retrieval-f032` (D45) it announced "scroll up" twice and sent -5 and -10.

So the model guesses the sign, and any example can tip the guess.

**Revised intervention, frozen** (`official/clean_history.py`):
1. Example E of D49, unchanged. It contains no scroll, so there is no direction or amount to copy.
2. One new sentence: "For the scroll action, positive pixels scroll up and negative pixels scroll down." A fact about the tool, for both directions.
3. Removal is narrower than in D49: a step is left out only if it announced a scroll, drag or multi-click that was not sent **and nothing but a pointer movement was sent**. In D44 and D45 that is 91 of 99 such steps without cut-off replies; three "triple-clicks" that ran as double-clicks stay, because something was executed.
4. Nothing is written into the history and nothing is rewritten. The full record, the runner's log and a request log are kept. The newest screen and the task text are always in the request. With a step, the screen *before* it is left out; the screen after it stays unless the next step failed too.

**States** (`official/regress.py`), Qwen 3.5 9B, temperature 0, one pass. Recorded in D45, never used in a prompt or history test:
- 7 that announce a scroll up (also asked with the D49 version, to see what the sentence changes), 10 that announce a scroll down;
- 8 ordinary steps without a scroll;
- reported separately, used before: the 3 check states in which the official agent sent a scroll.

The 17 come from 8 runs, and many within a run are almost the same situation.

**Rule.** The intervention goes into the VM only if (a) at least 70% of the 17 new scroll states give a scroll not against the announced direction, (b) at most 1 scroll in all N replies goes the wrong way, and (c) at most 1 of the 8 ordinary steps is harmed (unusable reply, announced and not sent, wrong direction). Otherwise no VM runs with it. At most 30 minutes.

**Noted at 16:03, while part 1 was running; nothing changed.** VM checks done: scroll up and down, typing and Enter arrive. Bank: one first call to the bank application creates two travel bookings (-2,257 and -918), which is exactly the jump seen in D44 and D45; a second round of calls to all applications changes nothing. The snapshot was taken after these calls.

## Part 2: whole tasks in the VM

Fixed before any D50 run. Takes place only if part 1 allows it.

**Question.** Does leaving failed steps out of the history, plus the example, improve whole tasks compared with the original agent?

**Conditions.** Same model, prompt builder, parser, action format and settings; only `CONTEXT` differs.
- **A** (`CONTEXT=original`): the agent as in D45 without feedback, with the terminal repair.
- **B** (`CONTEXT=clean`): A plus the frozen intervention of part 1.
- C (example only) is not planned: whole pairs come first. The feedback line of D45 is not repeated. The oracle correction of D47 is never used.

**Settings as in D45:** Qwen 3.5 9B (4-bit), `qwen_cuabash`, greedy, 25 steps, at most 1,800 s, 8 s before each screenshot, 8 screenshots, 2,048 output tokens, context 16,384, date in the prompt fixed to the VM's date. Every run starts from the same snapshot.

**Snapshot.** As in D45 (`settle.sh`), and the official runner's first calls to every application are made once *before* the snapshot (`prewarm.py`), so that the bookings they start are no longer mistaken for the agent's work. Checked by comparing databases; if the bank still changes by itself, balances are not used for any verdict. Scrolling, typing and key presses are checked first with calls built by the official parser (`actions.py`).

**Tasks, in this order.** Chosen from the frozen D44 list by type, before any D50 run; each has state or facts that can be checked without a model.

| | Task | Why | Order |
|---|---|---|---|
| 1 | `aggregation-f004` trip cost | failed in D44 and D45, many unsent scrolls | A, B |
| 2 | `situated_action-f011` pay $500 to the card | never run, control without need to scroll, fully checkable in the bank | B, A |
| 3 | `cua_only-f002` walk through the tax return | never run, long forms | A, B |
| 4 | `long_horizon-f006` project board | failed in D44 and D45 | B, A |
| 5 | `retrieval-f029` W-2 figures | never run | A, B |

Only complete pairs count. No run starts after 18:30, no pair after 18:10. A run hit by a technical fault may be repeated once; both are reported.

**Primary measures**
1. Verified success: every rubric item met, by databases, files and the recorded final answer. Verdicts are Claude's, not blind and not human labels; the evidence is listed per item.
2. Valid action rate: steps whose reply reached the parser as a complete action *and* sent what it announced.
3. Ineffective action rate: as in D45 (announced and not sent, or the screen did not change; waiting exempt), steps 1-24.
4. Application data changed by the run, compared with the snapshot.

**Secondary:** the same failure directly after a failure; longest run of one identical call; claims of success that are false; steps, tokens and time; unintended changes; the two tasks without need to scroll; steps left out of requests; scrolls against the announced direction.

**Decision.** *Action level passes* if over the complete pairs B has at most half of A's announced-and-not-sent steps, with at least 10 in A, and not a higher ineffective rate. *Harm*: a task solved by A and not by B, more false claims of success in B, or an unintended change of data in B only.

| Verdict | Condition |
|---|---|
| GO | action level passes, B solves at least 2 tasks more than A, no harm |
| CONDITIONAL GO | action level passes, B solves at least 1 task more or meets at least 3 rubric items more, no harm |
| ENGINEERING FIX ONLY | action level passes without that gain |
| NO-GO | action level fails, or harm outweighs the gain |
| BLOCKED | fewer than 3 complete pairs, or fewer than 10 such steps in A |

With 3 to 5 pairs no statistical claim about tasks is possible: with 5 pairs, even five wins in a row give p = 0.06 (two-sided sign test). Per-pair results are shown, steps are never treated as independent.

**These are not official MyPCBench scores.** Stops: heat level 3, critical memory pressure. Everything ends by 19:25.

## Result of part 1, and part 3: diagnosis instead (fixed January 1, 2027, 16:23, before any reply of part 3)

**Part 1 failed, so condition B does not go into the VM.** (a) 9 of 17 good, 12 needed: **missed**. (b) 1 wrong direction in 10 scrolls: met. (c) 0 of 8 ordinary steps harmed: met. In the other 8 of the 17 the model chose another valid action; the old failure came back in none. Rule (a) counts such replies as not good, and that is not changed afterwards. Part 2 does not take place.

**Part 3 tests condition C of the user's plan (static prompt example) against A.** Question: D46 to D49 say that the first unsent scroll brings about the later ones. If the prompt text gets the first scroll right, does the failure stay away over a whole run? C is the text of `clean_history.TEXT` only; **no step is ever left out of the history** (`CONTEXT=example`). It was not the plan to run it first; it is run because B is blocked. **A result for C says nothing about B.** The same text was part of every reply that met (b) and (c).

**Pre-check, 7 replies:** the first announced scrolls of D48 (used before, so this is a safety check and no evidence), history as recorded. C goes into the VM only if at least 4 scroll properly and none goes the wrong way.

**Runs.** Everything from part 2 stays: settings, snapshot, tasks, measures, decision table with C in place of B, stop times except these: no pair starts after 18:15, no run after 18:35. Order: C takes the place of B (A C, C A, A C, C A, A C). The verdict is named "C: ..." and is a diagnosis; the overall decision is made in the final report.

**Pre-check, 16:26:** 6 of 7 proper, none in the wrong direction (`results/official/d50/first.jsonl`). C is released; runs start at 16:26.
