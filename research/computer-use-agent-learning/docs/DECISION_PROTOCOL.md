# Protocol: decision-making with complete information

Follow-up to D41, which stays as it is. No task here is a MyPCBench task and no number is a MyPCBench result.

Frozen: 2026-12-30 09:06, by the commit that adds this line, before any run on seeds 0-3 of the new families. Before that, 7 replies on seed 900 were read to check formats only; they exposed two defects in arm `C` (records without `id`, unclear file access), both fixed.

## 1. Question
When a computer-use agent has all the information it needs, does it pick the correct action? If not, is this a gap that training could plausibly close?

## 2. Tasks
Six new families (`dm/families.py`), none used before. Each is modelled on a type of request found in the official MyPCBench task list, with new data and code grading:

| Family | Decision | Main demands |
|---|---|---|
| `q_ride` | one of 5-7 airport rides | time chain across mail, calendar, notes; superseded mail; seats; price |
| `q_cancel` | which of 6 bookings to cancel | day counts, refund bands, fee, threshold |
| `q_grocery` | one of 4-6 deliveries | window length, calendar, conditional promotion, budget |
| `q_plan` | finish dates of 4 tasks | dependencies, working days, absence |
| `q_gifts` | 3 of 12 products | corrected budget, delivery time, best combination |
| `q_bills` | which of 6 bills to pay | already paid, payday, minimum balance, least late fees |

The right decision is unique and comes from exhaustive search (for `q_plan`: from direct calculation). Wrong options are near misses. Simple shortcuts (cheapest, first, best each, greedy, whole set) were measured on 200 seeds before any run: at most 16% correct, most 0%.

## 3. Arms

| Name in the plan | Code | What the model gets |
|---|---|---|
| B0 original agent | `B0` | tools only; must find the facts and act |
| B1 all facts | `F` | all facts, one reply with the decision. **Main measure** |
| | `O1` | all facts, but it acts through tools |
| B2 facts and constraints | `R` | `F` plus the constraints written out with their values. The list is written by us, so this is a diagnosis (understanding the rules or calculating with them), not a deployable fix |
| B3 solver | `C` | all facts; the model writes a search program, which is executed in a sandbox |
| | reference | our own solver: 100% by construction, needs hand-written code per family, so it decides nothing |
| Oracle | `O2` | the correct actions; carries them out through tools |
| Added: simple prompting | `P` | `F` plus a generic instruction to check every candidate |

Failures are separated as follows. **Information:** `B0` fails, `O1` succeeds. **Decision:** `F` fails. **Acting:** `F` succeeds, `O1` fails. **Execution:** `O2` fails.

## 4. Reasoning setting
Gemma is run with its reasoning mode on in all main arms; the earlier study had it off. The comparison on and off uses the earlier study's tasks (arm `DEC`, seeds 0-1, and `O1` if time allows). Qwen3-VL-8B-Instruct has no such mode; it is asked to think step by step. Replies cut off by the length limit are counted as failures and reported.

## 5. Learning signal
Arm `F`, 4 samples per task at temperature 0.7 (8 if time allows; the gate always uses the first 4), on one task per family: the lowest seed that failed at temperature 0, or seed 0 if none failed. A group is **mixed** if some samples are right and some wrong. Second attempts: `FB` (told which checks failed) against `AG` (only told to check again), because a second attempt alone may help. The reward is tested by carrying out decisions in the environment, by shortcut answers, and by reading a sample of correct replies for wrong reasoning.

## 6. Decision rule
Fixed before any run on the new families.

| Gate | Condition |
|---|---|
| G1 deficiency | `F` at most 70% correct in **both** models, and at least 3 families in which **both** models fail at least half of the tasks |
| G2 not solved simply | In both models, neither `P` nor `C` closes half of the distance between `F` and 100% |
| G3 signal | At least 30% of the sampled groups are mixed in both models, and the reward passes the checks of section 5 |
| G4 gap | The literature leaves a plausible open question |

**GO:** all four. **CONDITIONAL GO:** G1 and G2 hold, but G3 or G4 is incomplete or only partly met. **NO-GO:** G1 or G2 fails, which includes a deficiency found in only one model, one that disappears with reasoning on, and one that simple prompting or model-written code solves in either model.

**Sizes, set from the speed measured in the format check, before the freeze** (Gemma needs about 2,100 tokens or 45 seconds of server time per decision). In order of priority, the same for both models: `F` on seeds 0-2 (18 tasks); `P` and `C` on seeds 0-1 (12 tasks); samples (24 runs); `R`, `O2`, `O1`, `B0` on seeds 0-1; then seed 2 of `P` and `C`. Blocks for this study: until 09:16, 09:56-10:31 and 11:11-11:46. What does not fit is reported as not run. "At least half of the tasks" of a family means 2 of 3. G2 compares only tasks that both arms completed.

## 7. Limits accepted in advance
One temperature-0 run per task and arm, structured tools instead of screens, four seeds per family at most, 4-bit models. The server is shared with another project in blocks of 40 and 35 minutes, so the number of seeds is set by speed and reported. If an arm is incomplete, the comparison uses only tasks completed by both arms.

## 8. Deviations
**D1 (10:08, during Qwen's block, after 12 of its 18 `F` runs).** Four of Qwen's `F` replies ran into the 4,500-token limit while repeating themselves; all replies that ended by themselves had at most 2,182 tokens. To save shared server time, Qwen's limit is 3,000 tokens in every later arm. `F` keeps 4,500. Cut-off replies stay failures, as frozen; results without them are shown separately and decide nothing. The switch stopped one `F` run (`q_bills:2`), which was repeated with the lower limit.
**D2 (10:32, before the last block).** G1 can no longer pass: at most two families (`q_ride`, `q_bills`) can still have both models failing 2 of 3 tasks, and three are needed. The last block (about 35 minutes) therefore no longer follows the frozen order, which would have spent it on Gemma's `P` and `C`. It covers what has not been measured at all: (1) Gemma: the seven missing `F` runs, then `O2` and `R` on seed 0, then samples for the families that Gemma failed; (2) Qwen: samples for all six families, then `O2` and `R` on seed 0. This choice cannot change the decision. G2 stays incomplete for Gemma, and G3 is judged on fewer tasks for Gemma; neither will be reported as passed.
