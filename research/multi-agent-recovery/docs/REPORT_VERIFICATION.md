# Cross-agent verification: report

Follows D38. 2026-12-29, 8-hour budget, local models on one 24 GB laptop. These are MyPCBench-inspired local simulations, **not** MyPCBench results. Every failure below arose naturally; none was injected.

## 1. Answer
**NO-GO for cross-agent constraint verification as a research contribution.**

1. **Cross-agent information (H1): clear NO-GO.** It helped Qwen's per-constraint verifier (20 of 38 wrong steps caught with it, 15 without) and did nothing for Gemma's (16 and 16). Over both, the gain is 6.6 points for per-constraint verdicts and 1.3 for single verdicts. The rule required 10.
2. **Dead-end solver (H2): NO-GO, but close, and it needs the explanation in section 5.** As frozen, it gained 17 points over plain executable checks and would have met the rule for CONDITIONAL GO. An audit found that a defect produced nearly half of that gain. Without the defect it is 9.2 points, almost all from one task family.
3. **No verifier is best for both models.** Qwen does best when it turns the request into checks that code runs (24 of 38, 2 false alarms on 46 correct steps). Gemma writes poor checks (10 of 38) and does best with a plain verdict given the user's request (24 of 38, 6 false alarms).
4. **Most of these failures are not multi-agent problems.** 27 of 38 break a constraint on one agent's own result. For the other 11, cross-agent information helped Qwen and not Gemma.
5. **A single agent with the whole request solved more tasks** (21 of 48) than the team (10) or the team with the request sent to everyone (13).

Not done: Gemma as executor, end-to-end retries, three-vote budget control (section 9).

## 2. Setup
A coordinator reads the request and writes one message to each of three specialists. Specialists see only that message, notes from earlier specialists and their own tools. 48 held-out tasks from 8 families that were not used in development; prompts were tuned on 18 tasks from 3 other families. Executor: Qwen3-VL-8B. Verifiers: Qwen3-VL-8B and Gemma-4-E4B, on the same 48 runs. A step is wrong if, after it, no choice of the remaining steps can satisfy the request (exhaustive solver). Only steps up to the first wrong one are judged, so every detection comes before the error reaches the next agent. Protocol, frozen rule and amendments: `PROTOCOL_VERIFICATION.md`.

## 3. How the runs failed
| First wrong step | Count of 38 | Example |
|---|---|---|
| **Lost:** the coordinator or an earlier agent left the needed fact out | 17 | the to-do agent is not told the due date and writes one from 2023 |
| **Visible:** the agent had the fact and got it wrong | 12 | told to arrive by 10:00, books a train arriving at 10:20 |
| **Dead end:** nothing is violated yet, but no later choice can work | 9 | the hotel takes $640 of a $680 budget meant for hotel and car |

So information loss between agents is common with this 8B model: 17 of 48 runs. Literature suggests that it is much rarer with stronger models (2608.16055).

## 4. Detection
**Qwen as verifier**
| Verifier | Caught, of 38 | False alarms, of 46 | Right root cause | Visible (12) | Lost (17) | Dead end (9) | Tokens per step |
|---|---|---|---|---|---|---|---|
| L: own step only | 9 | 5 | 9 | 7 | 0 | 2 | 471 |
| G: + user request | 13 | 5 | 6 | 4 | 7 | 2 | 610 |
| GS: G + shared state | 16 | 6 | 6 | 3 | 10 | 3 | 764 |
| GSDC: GS + dependencies, constraint list | 20 | 9 | 9 | 6 | 11 | 3 | 1,018 |
| CLG: request, verdict per constraint | 15 | 12 | 8 | 6 | 7 | 2 | 929 |
| CL: all cross-agent information, verdict per constraint | 20 | 10 | 10 | 7 | 10 | 3 | 1,201 |
| **F: extracted constraints, run by code** | **24** | **2** | 13 | 12 | 11 | 1 | 564* |
| FS: F + dead-end solver | 26 | 2 | 15 | 12 | 11 | 3 | 564* |

\* One extraction per task (987 tokens), spread over the judged steps. Code checks are free.
L cannot catch a lost constraint by construction, so its 0 of 17 is not a finding.
Judges at the end of the run (after the damage): final state 25 of 38 with 2 false alarms on 10 correct runs; whole trace 28 of 38 with 4 of 10, naming the right step in 8.

**Gemma as verifier** (same runs; L, GSDC and the end-of-run judges were not run)
| Verifier | Caught, of 38 | False alarms, of 46 | Right root cause | Visible (12) | Lost (17) | Dead end (9) | Tokens per step |
|---|---|---|---|---|---|---|---|
| **G: + user request** | **24** | 6 | 3 | 11 | 11 | 2 | 678 |
| GS: G + shared state | 22 | 6 | 9 | 10 | 10 | 2 | 842 |
| CLG: request, verdict per constraint | 16 | 5 | 9 | 8 | 7 | 1 | 1,104 |
| CL: all cross-agent information, verdict per constraint | 16 | 3 | 8 | 6 | 8 | 2 | 1,365 |
| F: extracted constraints, run by code | 10 | 1 | 6 | 6 | 4 | 0 | extraction only |
| FS as frozen (has the defect of section 5) | 21 | 3 | 11 | 6 | 10 | 5 | extraction only |

**Frozen comparisons** (recall difference in points, 95% interval; false-alarm difference in points)
| Comparison | Qwen | Gemma | Both pooled | Rule: 10 points pooled |
|---|---|---|---|---|
| H1: CL - CLG | +13.2 (2.8 to 25.0); -4.3 | 0.0 (-12.5 to 12.5); -4.3 | +6.6 (-1.4 to 15.3); -4.3 | Not met |
| H1: GS - G | +7.9 (-5.4 to 21.4); +2.2 | -5.3 (-13.5 to 0); 0.0 | +1.3 (-8.1 to 9.2); +1.1 | Not met |
| H2: FS - F, as frozen | +5.3 (0 to 13.5); 0.0 | +28.9 (14.7 to 43.2); +4.3 | +17.1 (8.3 to 26.5); +2.2 | Met, but invalid |
| H2: FS - F, defect removed (post hoc) | +5.3 (0 to 13.5); 0.0 | +13.2 (2.8 to 25.0); +4.3 | +9.2 (1.6 to 17.9); +2.2 | Not met |

"Pooled" counts the same 38 failures once per verifier, so it has 76 verdicts but not 76 independent failures. The bootstrap resamples tasks, keeping both verdicts together.

## 5. Why the solver result does not count
**Defect.** Some constraints the model writes cannot be evaluated, for example `title` instead of `todo.title`. F skips them. The solver in FS treated them as violated, so it reported "no later choice can work" whatever the agent had done.

**How it was found.** While auditing Gemma's 11 extra detections, after seeing the results. Six came from `same_name`, where every to-do step is wrong, so a check that always fires looks perfect.

**Control** (`cav/control.py`, no model). Both checks were run on 144 known-correct steps built by the solver, using the constraints each model had written:

| False alarms on 144 known-correct steps | F | FS as frozen | FS, defect removed |
|---|---|---|---|
| Qwen's constraints | 20 | 24 | 24 |
| Gemma's constraints | 4 | **28** | 10 |

The emails in this control are synthetic, so compare columns, not absolute rates.

**Reading.** The protocol says a critical defect invalidates the affected results. The frozen code and numbers are kept. The corrected gain misses the threshold by one detection (7 of 76, 8 needed), so this is a near miss and not proof that look-ahead is useless. Three further points weigh against it: 6 of its 7 extra detections are in `event_budget`; with either model, a request-based baseline does about as well or better (Qwen: F 24, FS 26; Gemma: G 24, FS 15); and checking whether a plan can still be completed is a classical idea with recent LLM versions (TAPE 2602.19633, HiMAP-Travel 2603.04750).

### Where cross-agent information matters (exploratory, defined after seeing results)
| Caught | G | GS | CLG | CL | F |
|---|---|---|---|---|---|
| Qwen: failures that only break constraints spanning several agents (11) | 2 | 5 | 3 | 6 | 3 |
| Gemma: same 11 | 7 | 7 | 2 | 2 | 1 |
| Qwen: other failures (27) | 11 | 11 | 12 | 14 | 21 |
| Gemma: other failures (27) | 17 | 15 | 14 | 14 | 9 |

- With Qwen, three failures were caught only with cross-agent information. With Gemma, none.
- F limited to constraints on the agent's own step keeps 22 of its 24 detections with Qwen and 9 of 10 with Gemma.
- 11 cases from 4 families cannot support a claim either way.

**Beyond every verifier.** In four `stale_date` runs the coordinator never found the email correcting the date. No agent held the fact, so no verifier with this information could have caught it.

## 6. By family (caught / failures)
**Qwen as verifier.** CL beats CLG in 4 families, by one or two failures each.

| Family | G | GS | CLG | CL | F | FS |
|---|---|---|---|---|---|---|
| same_name | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| day_trip | 1/5 | 1/5 | 1/5 | 2/5 | 5/5 | 5/5 |
| event_budget | 0/4 | 0/4 | 0/4 | 1/4 | 0/4 | 2/4 |
| preferences | 1/2 | 1/2 | 1/2 | 1/2 | 2/2 | 2/2 |
| two_interviews | 2/6 | 3/6 | 4/6 | 4/6 | 6/6 | 6/6 |
| portland | 2/5 | 2/5 | 1/5 | 1/5 | 1/5 | 1/5 |
| stale_date | 1/6 | 0/6 | 1/6 | 2/6 | 2/6 | 2/6 |
| room_meeting | 0/4 | 3/4 | 1/4 | 3/4 | 2/4 | 2/4 |

**Gemma as verifier**
| Family | G | GS | CLG | CL | F | FS as frozen |
|---|---|---|---|---|---|---|
| same_name | 6/6 | 6/6 | 6/6 | 6/6 | 0/6 | 6/6 (defect) |
| day_trip | 5/5 | 5/5 | 3/5 | 2/5 | 0/5 | 0/5 |
| event_budget | 0/4 | 0/4 | 1/4 | 0/4 | 0/4 | 4/4 |
| preferences | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| two_interviews | 3/6 | 3/6 | 3/6 | 3/6 | 4/6 | 5/6 |
| portland | 3/5 | 2/5 | 0/5 | 2/5 | 1/5 | 1/5 |
| stale_date | 1/6 | 0/6 | 1/6 | 1/6 | 2/6 | 2/6 |
| room_meeting | 4/4 | 4/4 | 0/4 | 0/4 | 1/4 | 1/4 |

Failures repeat within a family (all six `same_name` runs lose the due date), so the effective sample is smaller than 38 and the intervals, which resample tasks, are too narrow.

## 7. End to end
| System | Tasks solved, of 48 | Tokens per task |
|---|---|---|
| Single agent | 21 | 9,974 |
| Team, request sent to every specialist | 13 | 8,286 |
| Team | 10 | 7,344 |

Sending everyone the request cut lost-information failures from 17 to 8, but failures with the information in view rose from 12 to 21. The net gain of 3 is not significant (p = 0.58).

End-to-end success with a retry after each flagged step was **not measured**: server time ran out. Detection rates here say nothing about repair.

## 8. Representative runs
- **`same_name-104`, lost.** The coordinator tells the to-do agent to add the task but not that it is due 2027-06-20. The agent invents 2023-11-15. Every LLM verifier that has the request catches it.
- **`room_meeting-101`, needs another agent's result.** The room agent books a room open 13:15 to 16:00 and does not pass on the hours. The calendar agent picks 16:15. With Qwen, request-only LLM verifiers accept it, while GS, CL and F catch it. Gemma catches it from the request alone.
- **`portland-103`, dead end.** The coordinator gives the hotel agent and the car agent the full $680 each. The hotel costs $640 and the cheapest suitable car $165. No verifier with either model notices. Qwen's extracted budget rule adds the nightly price instead of the price of the stay.
- **`stale_date-104`, undetectable.** The coordinator searches mail with a query that finds nothing and passes on the outdated board date. Everyone then works consistently with the wrong date.

## 9. Corrections and limits
- **Delegation defect, first held-out runs invalidated.** In 10 of 48 runs the coordinator called other agents as tools, got an unhelpful error, and delegated nothing. Found from executor traces before any verifier result existed; fixed and rerun (`results/cav/invalidated_v1/`).
- **Label gaps, found after seeing results and not changed.** Event titles are not checked (3 runs), and two steps are correct only by luck. Relabelling either or both changes no frozen comparison by more than 1.1 points of recall (`heldout_sensitivity_*.json`).
- **Not completed:** Gemma as executor, retries, three-vote control and the reverse cross-verification, because the server was shared and the plan was too large. All failures therefore come from one executor. The rule made GO unreachable once Gemma as executor was dropped (amendment made before any verifier result).
- **Solver defect,** found after seeing results: section 5.
- F reads typed fields such as price and start time. Real screens may not offer them, so F would be weaker there. F also received more development effort than the LLM prompts.
- Small samples, synthetic tasks, an 8B executor, one run per task.
- The laptop's model server was shared with another project in 20-minute turns. Recorded times include waiting for a turn, so only medians are indicative: 7 to 26 s per LLM check. No latency claim is made.

## 10. Novelty
Published before: giving the verifier the original request (2609.32802), executable constraints after each step (VeriMAP 2510.17109, 2611.07483, 2603.04750), dependency-based root causes (CHIEF 2602.23701, BRIDGE 2610.17805). Not found in about 20 searches, which is not a systematic review: a comparison on natural failures of what cross-agent state adds over both a request-aware verifier and executable checks. This study is a small instance of that comparison, and the answer is "little, and not consistently across models". Details: `LITERATURE_VERIFICATION.md`.

## 11. Next
**Stop this line.** Reopen only for one of these narrow questions, on new families and with a protocol frozen first:
- **Dead ends.** Does look-ahead with the defect fixed beat plain checks by 10 points in at least 3 families that are not all budget tasks? Stop if not.
- **Joint failures.** Do failures visible only by combining agents' results need cross-agent state? That takes at least 60 such failures and two executors, one of them stronger.

In practice, for small local models: prefer a single agent. If work must be delegated, check each step against the user's original request, and test which form of check suits the model.
