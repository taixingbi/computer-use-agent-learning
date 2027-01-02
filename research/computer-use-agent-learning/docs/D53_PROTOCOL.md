# D53 protocol: do natural steps go wrong in a way simple checks miss?

Written 2027-01-02, before the sample was drawn, labelled or shown to a verifier. Changes are marked at the end.

## Why only this question

A comparison of execution status, pixel difference, VLM check and expected-effect check on **made-up** failures is published: Preflight-bench (arXiv 2610.39282) has 3,600 outcomes labelled from page state; pixel change finds 90% and a 4B model 100% of the failures, without false alarms. Structured read-back under injected failures was measured in `browser-agent-lab`, Phase 5C. Neither is repeated. Left open there: **natural** failures in a desktop agent, above all steps that change the screen but not as intended. The pilot tests whether these exist in a number that matters, before any method is proposed.

## Material

Recorded runs only, no virtual machine: D45 control (7 tasks), D50 with the example (4), D52 (3); 14 runs, Qwen 3.5 9B. A pair is the screenshot after step k-1, the reply of step k, and the screenshot after step k.

- **Natural set:** 6 pairs per run drawn at random (seed 53), 84 in all. Steps whose announced action was not sent are left out: that failure is known, counted and repaired (D50). So are waiting, shell calls and the final report, which promise no visible effect.
- **Known failures:** 30 pairs at random (seed 53) from D45 (both versions) and D50 original in which the announced action was not sent. They need no judgement: what was announced cannot have happened by that action. Used for recall only, always reported apart.

## Labels

By Claude, from both screenshots, the announced action and the place of the click, **before any verifier runs**. Not human labels. They describe what the screen shows (observation state), not the application's true state; the recordings hold the databases only at the end of a run.

| label | meaning |
|---|---|
| ok | the announced effect is visible |
| none | nothing relevant changed |
| wrong | the screen changed, but the announced effect did not occur (other element, other page, error page) |
| unclear | cannot be told from the two pictures |

`none` and `wrong` are failures. `unclear` is left out of precision and recall and counted. Separately noted: `vain`, the step did what it announced but could not help, because the announced thing was already true or was a wrong idea. That is a planning error, not a failed transition.

## Checks compared

| | sees | says failed if |
|---|---|---|
| B0 | execution status | the call raised an error |
| B1 | logged pixel difference without mouse pointer and clock bar (D45) | nothing changed |
| B2 | model: both pictures, announced action | the model says so |
| B3 | structured state (accessibility tree, DOM) | **not run:** the recordings hold none |
| B4 | model, two calls: first the expected effect from the picture before and the announced action only; then both pictures and that expectation | the model says so |

Models: Qwen3-VL-8B, and Qwen 3.5 9B if time allows; local, temperature 0. Measured: precision, recall, false positive and negative rate, accuracy, seconds and tokens per check. Intervals resample runs, not steps.

## Link to false completion

For every false report of success in these runs and in D50 original: did the false claim rest on a step that failed unnoticed? **Not blind:** the D45, D50 and D52 reports were read before.

## Rule

- **G0 novelty:** the comparison, and the cure it would lead to, are not already published.
- **G1 frequency:** `wrong` steps that B1 misses are at least 5% of the clear natural pairs and occur in at least 3 of the 14 runs.
- **G2 open problem:** for these, the better of B2 and B4 finds less than 70%, or raises more than 10% false alarms.
- **G3 relevance:** at least half of the false reports of success rest on a step that failed unnoticed.

All four: GO. G0, G1 and G3, with G2 undecided: CONDITIONAL GO. G1 and G3 but not G2: ENGINEERING FIX ONLY. G0 or G3 fails: NO-GO. Material unusable: BLOCKED. Thresholds are ours. With 84 pairs, 5% is 4 or 5 steps, so G1 is a coarse test, and recall on `wrong` steps will be uncertain.

No recovery, no training, no new benchmark run.
