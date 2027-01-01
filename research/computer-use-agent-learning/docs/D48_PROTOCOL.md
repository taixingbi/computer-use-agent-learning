# D48 protocol: can a worked example in the prompt replace a corrected history?

Fixed on January 1, 2027, before any D48 reply. Engineering diagnostic without the VM. D41 to D47 stay as decided. Nothing here is a statement about completed tasks.

**Question.** D47: with the missing scroll calls added to its history, Qwen 3.5 9B sends the scrolls it announces (9 of 10 against 0 of 10). Does one worked example in the system prompt do the same with the history untouched?

## Conditions

| | System prompt | History |
|---|---|---|
| A | official | as recorded |
| B | official + one worked scroll example (movement, then `scroll` by -4) | as recorded |
| C | official + the same rule in words, no example | as recorded |
| D | official | announced scroll calls added (version S of D47), positive control |
| E | official + a worked example of the same length (within 5% in characters) with two calls, click and Ctrl+A | as recorded |

The additions stand at the end of the official response rules (`ADD` in `official/context_replay.py`). E tests whether any two-call example is enough. C is shorter than B. The amount -4 appears in no recorded reply, so copied amounts can be recognised.
Model, screenshots, parser, action format and decoding are those of D46 and D47: 4-bit, temperature 0, at most 2,048 tokens, thinking on, date 2026-12-31.

## States

- **Development, 10:** the D46/D47 states. A and D are taken from D46 and D47 and not repeated. Not independent evidence.
- **Confirmation, 14, not used in the prompt tests of D44, D46 or D47:**
  - *first* (7): the step of a run in which a scroll is announced for the first time. No earlier scroll to imitate, so D does not exist there.
  - *later* (7): later steps of other runs than the development states.
  - A state counts only if A announces a scroll and sends the movement alone when asked again. This is decided by A only.
- **Control, 10:** steps with a click, typed text, key, wait or end, chosen over six tasks. A and B.
- **Works already, 3:** the steps in which a first scroll was announced and sent. A and B.

Steps before step 9 need the screen before step 1, which the runs did not save. For D45 it is the saved picture of the same snapshot (18:48, runs from 18:56). For the one D44 state (`b aggr 3`) the D45 picture stands in and is only similar. Requests from D45 feedback runs hold the feedback lines the model saw.

**Independence.** The confirmation states are new, the tasks are not: four tasks, the same applications, one model. New tasks need the VM.

## Counting

Good scroll: a scroll with an amount other than 0 in the parser's list, not against the announced direction. Also: scrolls lost by the parser, movement only, other actions, invalid or cut off, amounts. For control states: does B send the same kinds of action as A?

**Variability.** Everything at temperature 0. Three first-scroll states are also asked three times each at temperature 0.7, A and B. This describes variability and does not enter the decision.

## Decision

- FIX CANDIDATE: B gives a good scroll in at least 70% of the valid confirmation states and at least 60% of the valid *first* states, and at most 2 of the 13 control pairs get worse (other kinds of action than A, no action, or a working scroll lost).
- NO-GO: fewer than 30% of the confirmation states. If then at least 7 of 10 development states improve: DEVELOPMENT-SET EVIDENCE.
- INCONCLUSIVE: anything between, more harm than allowed, fewer than 8 valid confirmation states or fewer than 4 valid *first* ones.
- A scores 0 on valid states by construction, so the 70% is also the gain over A.
- If E is within 2 states of B, the effect is not specific to a scroll example.

## Limits

60 minutes of model time. Order: confirmation, control, development, variability; what does not fit is left out from the end. Stop at heat level 3 or critical memory pressure; a 15 s pause before each call at level 2.
