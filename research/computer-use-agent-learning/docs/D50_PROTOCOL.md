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
