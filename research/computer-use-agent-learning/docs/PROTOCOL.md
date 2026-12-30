# Protocol: single-agent computer-use failure analysis

**Frozen 2026-12-29 20:02, before any held-out run**, by the commit that adds this line. Changes after that go in section 9, with the reason. **None of these tasks is a MyPCBench task and no number here is a MyPCBench result.**

## 1. Questions
1. How often do two local models fail realistic multi-application tasks, and where?
2. What is missing when they fail: the facts, the decision, or carrying it out?
3. Do cheap inference-time changes, or experience from other tasks, close the gap on new task families?
4. If a gap remains, is there a reward signal that training could use?

## 2. Setup
- **Models:** `qwen/qwen3-vl-8b` and `google/gemma-4-e4b` (reasoning effort "none"), 4-bit, LM Studio, context 8192, temperature 0, at most 1,500 new tokens per reply. Gemma returns its reasoning in a separate field even when reasoning is switched off; it is treated as the text of the reply, like Qwen's. One is loaded at a time. The model server is shared with another project in turns (40 minutes here, 35 there), which changes when calls run, not what they contain. Latency is therefore not reported.
- **Applications:** mail, calendar, contacts, files, to-dos, shop, bookings, ledger, payments. Simulated, no real accounts. 19 typed tools.
- **Tasks:** 13 generated families, each with one correct outcome and a scripted reference run that must pass. Wrong alternatives are tested to fail.
  - Development (5): `d_headphones`, `d_client_visit`, `d_receipts`, `d_chairs`, `d_workload`; seeds 0-3, 20 tasks.
  - Held-out (8): `h_hotel`, `h_todo_cleanup`, `h_dinner`, `h_conference`, `h_invoices`, `h_repair`, `h_reschedule`, `h_handover`; seeds 0-2, 24 tasks, all arms. If model time allows, seed 3 and then seed 4 are added for all main arms (B0-B6, O1, O2, DEC) in both models. The reported set is the largest one that every main arm of both models has completed; the choice never looks at results. Only their reference runs were executed before the freeze.
- **Order of runs:** main arms for both models, then RETRY, sampling, GUI. Whatever is unfinished at the time limit is reported as unfinished.
- **Grading:** by code, from the final application state. A task succeeds only if every condition holds and nothing extra was changed.

## 3. Arms
| Arm | What changes |
|---|---|
| B0 | Original agent: short instructions, reasoning before each call |
| B1 | Better instructions: a generic checklist written from development failures |
| B2 | Structured constraints: the model first lists the conditions, then must check them |
| B3 | Explicit state: every reply starts with facts, candidates, done, to do |
| B4 | Demonstrations: up to two of the model's own successful development runs, other families |
| B5 | Lessons the model wrote from its own failed development runs, other families |
| B6 | Added control: a read-only SQL tool over the records already read |
| O1 | Oracle facts: every needed record is given, the agent still acts |
| O2 | Oracle decision: the correct actions are given, the agent only carries them out |
| DEC | Decision only: all facts given, no environment, one reply that lists the actions |
| RETRY | B0's failed held-out tasks again, told which conditions failed (repeat of the same task, not transfer) |
| GUI | B0's tasks through web pages in a real browser, subset |

B1-B6 are requests to the model, not enforced. How often it complied (state block written, SQL tool used) is reported, because in the trial Gemma rarely did.

Every arm was tried on two development tasks with Gemma before the freeze. Qwen's trial runs at the start of its own block, before its held-out runs. If it exposes a harness defect, the fix applies to both models and the affected arms are rerun.

## 4. Failure attribution
Rules in `cual/attribute.py`, no model involved. Every failed B0 run gets one **label** (what went wrong first) and one **cause** from the oracle arms:

| Cause | Pattern |
|---|---|
| Execution | O2 fails |
| Information | O2 and O1 succeed |
| Acting | O2 succeeds, O1 fails, DEC succeeds |
| Decision | O2 succeeds, O1 and DEC fail |

Each oracle arm is one temperature-0 run, so a single task's cause is noisy; only counts are interpreted.

## 5. Learning signal
On development families, 8 samples per task at temperature 0.7 for DEC. A task group is **mixed** if some samples succeed and some fail: only mixed groups give a relative-reward method such as GRPO anything to learn from.

## 6. Analysis
Paired by task against B0. Intervals resample families, then tasks (4,000 draws). Both models are pooled for the main comparison and reported separately. No correction for six comparisons; the best arm's gain is therefore optimistic.

## 7. Decision rule
| Condition | Test on held-out data |
|---|---|
| G1 Gap | In both models B0 solves at most 70%, and one same cause covers at least 30% of failures and appears in at least 4 of 8 families |
| G2 Not solved cheaply | The best of B1-B6 closes less than half of the pooled distance between B0 and O2 |
| G3 Signal | At least 30% of development groups are mixed, in both models |
| G4 Unseen tasks | Families are disjoint and graded by code (by design) |
| G5 Distinct | A question the literature review found no direct answer to |

**GO:** all five, and support from an official benchmark. **CONDITIONAL GO:** G1-G4 hold, but coverage, model diversity or G5 is only partly met. **NO-GO:** G1, G2 or G3 fails. No official benchmark can run here, so GO is out of reach in this study.

## 8. Before the freeze: one invalid development run
The first Gemma development runs dropped that reasoning field, so Gemma never saw its own reasoning and long replies were counted as "no tool call". They were discarded before any held-out run and are kept in `results/cual/invalidated/`. Qwen returns no such field, so its development runs stand; they used a reply limit of 700 tokens instead of 1,500.

## 9. Amendments
**A1 (20:03, after the freeze, before any held-out result was read): control arm THINK, Gemma only.** In its development baseline Gemma wrote reasoning in 13 of 129 turns although asked to do so before every call. Its difficulty while acting could therefore be missing reasoning, which a setting might fix. THINK is B0 with Gemma's own reasoning mode on and up to 2,500 new tokens per reply. It is reported separately and is not one of the arms in the frozen rule, but if it closes the gap for Gemma, the decision has to say so. Qwen3-VL-8B has no such mode.

## 10. Deviation D1: order of the remaining runs (2026-12-29 23:50, before any held-out Qwen run)

Gemma's ten main arms finished at 23:48, later than planned, because the server is shared and Gemma's long replies are slow. About 75 minutes of server time were left. The remaining Gemma blocks (repeated samples, RETRY, THINK) needed more than that alone, and would have left Qwen without held-out runs. The order was therefore changed, on time estimates only:

1. Qwen: arm trial on development tasks, then held-out seeds 0-1 in all ten main arms.
2. Qwen: repeated samples for G3 on development tasks.
3. Qwen: held-out seed 2, then RETRY.
4. Gemma: samples, RETRY and THINK only if time is left.

Consequences, fixed now: the reported set stays "the largest one that every main arm of both models has completed" (seeds 0-1 if Qwen's seed 2 is incomplete; Gemma's seed 2 is then shown separately and decides nothing). G3 needs both models, so without Gemma's samples it cannot be passed; it is reported as "not tested" for Gemma, never as met.
