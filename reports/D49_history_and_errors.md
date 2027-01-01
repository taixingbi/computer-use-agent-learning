# D49: a faulty history keeps errors going, in two models and for more than scrolls

2027-01-01. Recorded states asked again without the virtual machine. No statement about completed tasks. Protocol, fixed before any reply: `research/computer-use-agent-learning/docs/D49_PROTOCOL.md`. The plan for D49 was cut off, so the thresholds are ours. Data: `results/official/d49/`. Follows D46 to D48.

## 1. Result

- **The history effect goes beyond scrolls: SUPPORTED.** Qwen3-VL-8B types without giving a text and presses keys without naming one. With its earlier failed calls completed in the history, the next call was complete in 11 of 11 states, against 0 of 11 as recorded.
- **One deployable repair is a FIX CANDIDATE for both models:** leave failed steps out of the history **and** put a worked example in the prompt (PX). Neither half is enough alone.
- **Telling the model that a step failed does not help** (F: 0 of 21), as in D45.

Correctly sent actions in states after earlier failures:

| | Qwen 3.5 9B, scroll not sent (10 states) | Qwen3-VL-8B, text or key missing (11 states) |
|---|---|---|
| O: as recorded | 0 | 0 |
| X: example in the prompt | 0 of 17 (D48) | 1 |
| F: line "was not carried out" after each failed step | 0 | 0 |
| P: failed steps left out | 2 | 0 |
| **PX: failed steps left out + example** | **7** | **11, but only 2 different requests** |
| L: as many other steps left out + example (control) | 0 | 0 |
| S: failed calls completed (oracle, diagnosis only) | 16 of 17 (D47, D48) | **11** |

## 2. How strong is this?

- **The 11 states of Qwen3-VL-8B come from 2 runs** that repeat the same word. In PX and P the failed steps disappear, so the requests become the same: one per run. "11 of 11" for PX therefore stands for **two cases**. For S the eleven requests differ in length, but not in situation.
- **Qwen 3.5 reaches the threshold exactly** (7 of 10, 70% asked). In the other three states it chose another action; the old failure did not come back in any of the ten.
- **The control matters.** L has the same example and a history of similar length, but keeps the failed steps: 0 of 21. So neither a shorter history nor the example explains PX.
- The ten scroll states come from four runs of four tasks.

## 3. Why both halves are needed

Leaving the failed steps out takes the run back to the point before the first failure. Without an example the model then makes the same first mistake again (P: 2 of 21). The example prevents the first mistake (D48: 5 of 6; here 2 of 2 in Qwen3-VL), but is ignored once mistakes stand in the history (X). So the two models behave alike: **their own earlier calls outweigh the prompt, the written rule and the message about the failure.**

It follows that an example present from the first step might be enough, because the history then may never go wrong. This was not tested; it needs whole runs.

## 4. Side effects of the example

The example for Qwen 3.5 (click, then Ctrl+A) changes 3 of 13 check states for the worse by the rule; 2 were allowed, so **it counts as harmful**. In detail:

| State | Before | With the example |
|---|---|---|
| `cua_only-f011` step 23 | ends with the false claim of success | goes on |
| `retrieval-f032` step 14 | waits, the first of 12 waits in a row | clicks an icon |
| `contradiction-f024` step 21 | scrolls up as announced | scrolls down |

The first two may be improvements; the third is a real error. Of three scrolls announced as "up", one goes up with the example and two without.

## 5. Smaller observations, description only

- **Drags** (one run, 3 states): PX sends the drag in 2 of 3. The completed history (S) gives another action in 3 of 3.
- **Scrolls in Qwen3-VL-8B** with the histories of Qwen 3.5: the failure appears in 1 of 6. The model mostly chooses another action, so this says little.

## 6. Oracle and deployable

S shows calls that never ran that way and cannot be used in an agent. F, P and PX recognise a failed step from the reply itself (announced but not sent, or argument missing) and never show an action as done that was not.

## 7. Engineering or research?

- **Engineering:** the missing arguments are a mismatch between Qwen3-VL-8B and the official XML format. JSON calls already solve that (D43). PX is a repair of the agent.
- **Possibly general:** wrong calls in the history outweigh instructions, examples and failure messages in the prompt, in two models and two kinds of failure. Both models are from one family, at 4 bits and temperature 0. Related work was not searched for this report, so nothing is said about novelty.

## 8. Run, deviations, limits

- 162 of 162 replies, 13:03-14:16, highest heat level 2. No safety stop.
- 25 of 26 recorded replies came back word for word (without the cross-model states).
- For conditions that leave steps out, and for the D43 and D44 runs, the first screen is a similar picture, not the original.
- "Correctly sent" means a complete call in the announced direction. With the example, Qwen3-VL-8B searches for other words than before ("hotel" instead of "Dinoco"); whether that is better is not judged.
- One pass, the next reply only.

## 9. Next

The open question is whether PX, or the example from the start, leads to more completed steps and tasks in whole runs in the VM. Two things come first: an example that does not turn directions around, and the missing text of the plan for D50 and D51. Nothing is approved here. No training. D41 to D48 keep their decisions.
