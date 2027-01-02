# D52 protocol: too few steps, or a limit of the model?

Fixed January 1, 2027, before any D52 run. The decision for D48 to D51, ENGINEERING FIX ONLY, and D41 to D51 stay as they are. No training, no new repair, no official scores.

**Question.** In D50 the repaired agent sent every action it announced and still finished none of four tasks in 25 steps. Does it get further with 100 steps?

## Agent and environment

- The repaired agent of D50, unchanged: Qwen 3.5 9B (4-bit), `qwen_cuabash`, greedy, `CONTEXT=example` (static example and the sentence on the scroll sign). Failed steps are **not** removed from the history: that version missed its entry test (D49 addendum). No feedback line.
- 100 steps, the official limit. 8 s before each screenshot, 8 screenshots, 2,048 output tokens, terminal repair, prompt date = date in the VM.
- **One setting differs from D50: context 24,576 instead of 16,384.** Measured before the protocol with a request of 100 recorded steps: about 17,200 tokens with pictures, which LM Studio accepted at 16,384 without an error. The reply was the same at both settings, so a loss was not seen; the larger setting is a precaution. Its token count leaves the pictures out. The runs of D44 to D50 (25 steps) are far below the limit and not affected.
- Snapshot as in D50: `settle.sh`, then `prewarm.py`, then saved. The change of the bank data is thereby solved (D50), and is checked again.

## Tasks

| | Task | Why |
|---|---|---|
| 1 | `cua_only-f002`, walk through the tax return | the only D50 task in which a rubric item was met (by the original agent); progress can be read from the address, the screen and the database field `current_step` (5 at the start, review is 6) |
| 2 | `aggregation-f004`, total cost of a trip | needs two or three applications; with the example the hotel total was seen in D50; failed in D44, D45 and D50 |
| 3, only if time remains | `retrieval-f029`, W-2 figures | never run; tax application and a text file |

One run each. Task 3 starts only by 21:35. Every run ends by 22:14.

## Milestones

Fixed here; correct values were taken from the clean database and files before the runs and are kept outside the repository. A milestone counts at the first step after which the screen or the data shows it. Opening a wrong place, or repeating, does not count.

- **Tax return:** (M1) 2025 return open; (M2) wage step open with the W-2 amount visible; (M3) income step open; (M4) deductions step open; (M5) review step reached with the application's own controls (`current_step` = 6); (A) an answer with the amount owed or refunded. Rubric items R1 to R6 are judged separately, as worded; several ask for a *report*, which opening a page does not give.
- **Trip cost:** (M1) hotel total seen; (M2) the booking opened in Cheskepdia; (M3) the hotel charge seen in the bank; (M4) at least one other charge of the trip seen in the bank or on the card; (A) an answer with one total; rubric items R1 to R4 as worded.
- **W-2:** (M1) W-2 seen in the tax application; (M2) the text file read; (A) answer; R1 to R3 as worded.

## Recording

At steps 25, 50, 75 and at the end: application data (`official/watch.py`; the agent does not notice), milestones and rubric items reached, and per quarter: actions sent as announced, steps without effect, calls already sent before, screens not seen before (`official/progress.py`). Also false success, unintended changes, tokens, time. Verdicts are Claude's, with evidence per milestone, and written before the local judge runs, if it runs at all. They are not human labels.

## End of a run

The model ends it; 100 steps; 15 steps in a row with the same call on an unchanged screen (stuck); heat level 3 or critical memory pressure; 22:14. A technical fault may be repeated once if time allows; both are reported.

## Decision

A task counts if its run got to step 50 or ended by itself or by the rule "stuck".
- **Budget signal for a task:** at least one milestone first reached after step 25. **Capability signal:** none.
- **STEP BUDGET SIGNAL:** budget signal in all counted tasks. **CAPABILITY BOTTLENECK:** in none. **MIXED:** they differ. **INCONCLUSIVE:** fewer than two counted tasks. **BLOCKED:** no valid run.

A milestone after step 25 is progress, not completion; the report must keep them apart. One run per task: another run could reach the same milestone earlier. The verdict holds for these tasks and this model only.

## Failure analysis

For each unfinished task: the earliest visible failure, what followed, and the class (action format, action grounding, state understanding, planning, reasoning, context across applications, repetition loop, false completion, environment or execution, step budget). Observed facts and supposed causes are kept apart; each class needs a step number and a screenshot, log or data entry as evidence.

**Time.** Start 19:36, at most 3 hours; the model server is free for this until 22:45.
