# D48 to D51: eight hours on action history and reliability, summary

January 1, 2027, 11:25 to 18:37. Model: Qwen 3.5 9B (4-bit) with the official MyPCBench agent on a MacBook Air M5, 24 GB; second model in D49: Qwen3-VL-8B. No training, no paid service. **No official scores.**

## Final decision: ENGINEERING FIX ONLY

The agent should get the prompt text tested in D50: one example with two calls in one reply, and one sentence on the sign of the scroll amount. It removes a failure that made up 25 of the original agent's 85 steps today. **No finished task and no general research claim follow from it.** No training. D41 to D49 stay as decided.

| | Question | Result |
|---|---|---|
| D48 | Does a prompt example make the model scroll? | INCONCLUSIVE: 5 of 6 at the first scroll, 0 of 7 after earlier failures |
| D49 | Does a faulty history cause other failures too? | SUPPORTED in recorded states, two models; repair a candidate |
| D49 addendum | Does the repair hold in new states? | **Not released:** 9 of 17 (12 needed), 1 wrong direction in 10 |
| D50 | Does it help on whole tasks? | B not run. C (example only): unsent actions 25 → 0, tasks solved 0 and 0. **ENGINEERING FIX ONLY** |
| D51 | Is the local judge validated against people? | **PENDING**, no human labels. Against Claude's verdicts the judge wrongly passes 6 of 7 again |

## The seven questions

**1. Does the effect of a faulty history go beyond scrolls?** In recorded states, yes: with Qwen3-VL-8B, missing text and key arguments go on as well, and end when the earlier calls are completed (11 of 11 against 0 of 11). These are two runs, not eleven confirmations. It was not tested in whole runs.

**2. Is the combined repair better than the original agent?** Unknown. It missed its entry test and was not run. The example alone is clearly better at sending actions.

**3. Do better actions lead to finished tasks?** Not here. 0 of 4 in both versions, rubric items 1 and 0 of 21. Once the scroll arrives, other weaknesses decide: repeated plans, orientation in the application, no record of what was found.

**4. New errors, or lost context?** In the example-only runs: one scroll in the wrong direction, corrected at once; no unintended change of data. Removing failed steps lost no notes in the recorded runs, but made the model choose another action in 8 of 17 states; 2 of these were poor.

**5. Is it mainly a matter of format?** Yes. The official prompt asks for one action per reply, scrolling needs two, and the sign of the amount is not explained. One example with two calls removes the failure as long as nothing has gone wrong yet. What is not only format: after the first failure, the instruction and the example no longer help (0 of 17), and neither does a plain message that the step failed (0 of 25 in D45, 0 of 21 in D49). Only a changed history does.

**6. Is there a broader research contribution?** Not at present, see below.

**7. What is missing before SFT or GRPO?** (a) A baseline that solves some tasks: with 0 of 18 runs of the unassisted agent solved so far (D44, D45, D50) there is no reward signal. (b) A failure that remains after the prompt and interface are right; the one found here did not. (c) A validated measure of success: human labels are missing, the judge is unusable. (d) The same finding in a second model family and at full precision.

## Related work: what is known, what may be new

Searched for about ten minutes; no complete review. Read in the parts that matter, partly through summaries.

| Work | What it shows | What it leaves open for our case |
|---|---|---|
| [How Language Model Hallucinations Can Snowball](https://arxiv.org/abs/2305.13534) (2023) | models stay consistent with their own early mistakes | text answers, no actions |
| [The Illusion of Diminishing Returns](https://arxiv.org/abs/2509.09677) (ICLR 2026) | wrong own results in the history lower later accuracy; thinking models were **not** affected | synthetic task |
| [Do LLMs Benefit From Their Own Words?](https://arxiv.org/abs/2602.24287) (2026; search summary only) | leaving out earlier replies can improve quality | chat |
| [PruneTIR](https://arxiv.org/abs/2605.09931) (May 2026) | **removes failed tool calls** and asks again from before the error; AIME24 62 to 73% | code interpreter |
| [When Local GUI Agents Lose Control](https://arxiv.org/abs/2608.25777) (v3 December 2026) | **same model, Qwen3.5-9B**: control across steps lifts OSWorld from 36 to 45% | no comparison of histories; unsent actions not mentioned |
| [The Cost of Failure](https://arxiv.org/abs/2611.35727) (November 2026) | **controlled: failed turns lower success, removing them raises it** | no computer use; failures the environment reports |

**Established, no claim possible:** own errors in the context continue; removing failed calls helps; examples in the prompt set the format.

**Perhaps new, small:** the failure is *silent*. The reply announces an action it does not send, nothing reports an error, and the history then reads as if it had happened. A later example, instruction or message does not stop it, in a model that thinks before acting. We found no report of this for computer-use agents. It rests on one model family at 4 bits and one agent's format, and it has no effect on tasks yet. It also misled the local judge in one run (D51). **That is an observation worth a note, not a contribution.**

## Time, runs and deviations

| | |
|---|---|
| D48 | 119 replies, 60 min |
| D49 | 162 replies, 73 min |
| Waiting for the rest of the plan | 14:17 to 15:48 |
| D49 addendum | 35 replies, 15:51 to 16:11; 11 more minutes passed before it was noticed as finished |
| D50 | 7 replies as pre-check, 8 runs with 185 steps, 16:26 to 18:17 |
| D51 | alongside; local judge on 8 runs, 18:17 to 18:34 |

- **Plan cut off:** the D49 thresholds were set here, before the rest arrived.
- **B not run, C run instead:** decided by a limit set here, stricter than the plan's own wording, which spoke only of the wrong-direction problem. That problem was largely solved. Another limit might have let B through. It was not changed after the result.
- **Four pairs instead of five to seven:** a run takes about 15 minutes, and the limit for the fifth pair passed one minute before the fourth ended.
- **D51 alongside D50** instead of after it, to leave more time for pairs.
- Small errors on the way, all without effect on results: a wrong setting in `prewarm.py` at the first try, and a count of source runs in the protocol (8 instead of 9).

## Next, nothing approved

1. Put the text into the agent used here (`CONTEXT=example`) and keep the original as control.
2. Before more repairs: give runs more steps (the official limit is 100) on two or three tasks, to find out whether any task can be solved at all.
3. Human labels for 72 + 42 rubric items.
4. Only if an aim beyond repair is wanted: the silent failure in a second model family.

Tests: 824 of 824 passed. Four tests of the recovery harness failed in a first round, because they stop at heat level 2 and the judge was computing; they passed on the cooled machine. Machine state at the end: VM off, LM Studio back to `qwen/qwen3-vl-8b` (context 8192, 4 parallel), no process of this project left.
