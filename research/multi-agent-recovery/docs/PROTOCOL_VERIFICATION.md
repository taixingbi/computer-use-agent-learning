# Protocol: cross-agent semantic failure detection

Follows D38. Harness: `cav/`. These are MyPCBench-inspired local simulations, not MyPCBench results.

## 1. Question
On natural failures of a delegated multi-agent workflow, does giving a step verifier cross-agent state, provenance, responsibilities and dependencies detect more semantic failures, before they reach the next agent, than (a) the same verifier with only the user's request and (b) deterministic checks compiled from the request?

Published already, so not claimed (`LITERATURE_VERIFICATION.md`): global context helps a verifier; executable constraints after each step; dependency graphs for root causes; constraint loss at handoffs.

## 2. Why new tasks
All 19 plausible wrong choices of D38 were visible in the failing agent's own inputs and tool results (`results/cav/audit_d38_wrong_choices.json`). This follows from that design: every step had a complete instruction. Those tasks cannot test cross-agent verification.

## 3. Tasks
- A **coordinator** sees the user's request, may look things up, and writes one message to each specialist. **Specialists** (3 per task) see only their message, notes of earlier specialists, and their own tools. We remove or alter no constraint: information is lost only when an agent leaves it out.
- **Development families (3):** team_lunch, desk_setup, workshop_kit. **Held-out families (8):** day_trip (temporal, joint budget), event_budget (budget over three agents), room_meeting (cross-application), same_name (identity), preferences (user preferences in a file), stale_date (outdated shared state), two_interviews (conflicting agents), portland (valid-looking results with another city or price unit).
- Even seeds are easier (one decoy per option kind). Held-out: seeds 100-105, 48 tasks.
- **All failures are natural.** No fault is injected in this study.
- The same tasks are also run by a **single agent** with all tools, and with **broadcast**: no verifier, but every specialist also reads the user's request.

## 4. Ground truth
Constraints are executable predicates written with the task. A step is **wrong** when, after it, no completion of the remaining slots satisfies all constraints (exhaustive solver). Only steps up to and including the first wrong one are judged. Kinds:
- **visible:** a violated constraint was fully stated in the agent's message or notes;
- **lost:** everything it violated had been left out by the coordinator or an earlier agent (text match on the required values); the root cause is the agent that left it out;
- **lookahead:** nothing is violated yet, but no later choice can work;
- **structural:** a missing or duplicate result. Excluded from semantic metrics, because a free completeness check finds it.

Verifiers never see labels, constraint predicates, families or task ids (unit-tested).

## 5. Verifiers (executor outputs fixed)
| Name | Input | Decision |
|---|---|---|
| L (B1) | the step: message, notes, tool log, note | one LLM verdict |
| G (B5) | L + user request | one LLM verdict |
| G3 | as G | majority of 3 samples (budget control) |
| GS | G + shared state: coordinator lookups and messages, earlier agents' records | one LLM verdict |
| GSDC | GS + responsibilities, dependencies, remaining steps, constraint list | one LLM verdict |
| CLG | G + constraint list | one verdict per constraint |
| CL | as GSDC | one verdict per constraint |
| F (B4) | constraints formalised by the LLM, once per task | code, on the constraints that apply now |
| FS | as F | code + solver: also flags dead ends |
| FINAL (B2), TRACE (B3) | request + final state / whole trace | one LLM verdict at the end |

CLG vs CL and G vs GS change the information only. G vs CLG and GSDC vs CL mainly change the procedure. B0 is no verifier.
F and FS read typed fields (price, start time) of the simulated applications and are given the field names. Real screens may not offer that.

## 6. Models
`qwen3-vl-8b` and `gemma-4-e4b`, each as executor and as verifier. One is loaded at a time. Gemma gets a short development check first; only harness defects may be fixed then, not prompts.

## 7. Metrics
Primary: recall at the first wrong step (for step verifiers this is pre-propagation detection) and false-positive rate on correct steps. Also precision, root-cause accuracy (share of all semantic failures flagged with the right step), end-to-end success with one retry per flagged step, tokens, retries, results per family and model. Wilson intervals; paired differences with a bootstrap over tasks; exact McNemar.

## 8. Development results and frozen comparisons (2026-12-29, 09:25 EST)
Qwen on 18 development tasks: 17 wrong first steps (8 visible, 6 lost, 3 lookahead), 18 correct steps. Recall: L 2, G 3, GS 6 (2 false alarms), GSDC 6, CLG 7, CL 7, F 11, FS 14; no other false alarms. Changes made on development tasks only: longer reasoning and a warning that mistakes look plausible (all LLM verifiers alike), totals and "cheapest" in the formal language, dropping of formal checks that cannot be meant literally. Earlier versions are in `results/cav/dev_v1/`. The formal checks received more engineering than the LLM prompts.

Two hypotheses with separate verdicts:
- **H1, information.** Cross-agent context helps an LLM verifier beyond the user's request. Comparisons: CL - CLG and GS - G.
- **H2, method.** Using dependencies through a solver beats the strongest baseline. Comparison: FS - F. F is the strongest baseline on development tasks.

A hypothesis **holds** if recall rises by at least 10 points with a 95% interval above 0, the false-positive rate rises by at most 5 points, and the gain appears with both executors and in at least 3 of 8 families. For H1 one of the two comparisons must hold with both verifier models.

- **GO:** H1 or H2 holds, end-to-end success with one retry also beats the matching baseline (at least 10 points, p < 0.05), and the literature leaves the claim open.
- **CONDITIONAL GO:** H1 or H2 reaches 10 points pooled without raising false alarms, but fails on interval, model or family coverage, or on end-to-end success.
- **NO-GO:** neither reaches 10 points pooled; or the gain is already matched by CLG or F.

Order, one model loaded at a time: Qwen executor, Qwen verifier, Qwen online; Gemma development check, Gemma executor, verifier, online; then each model verifies the other's runs with G, GS, CLG, CL and the formal checks. G3 runs only if time remains. Online arms: contract (completeness only), G, CLG, CL, F, FS. New model runs stop at 15:00 EST. After this point nothing in `cav/` that affects results changes; a critical defect invalidates the affected runs and is documented.

## 9. Amendment, before any held-out result (2026-12-29, 09:21 EST)
Another project was found to be using the same model server since 08:16. The held-out run was stopped after less than a minute, before any task finished. The runner now takes turns of at most 20 minutes with that project (`cav/turns.py`). This changes when calls are made, not their content. Because development calls overlapped with the other project, latencies from development are not reported.

## 10. Amendment after the first executor runs, before any verifier result (2026-12-29, 11:42 EST)
**Harness defect.** In 10 of 48 held-out runs (5 `room_meeting`, 5 `stale_date`) the coordinator called the other agents as if they were tools. The harness answered only "unknown tool room", the model repeated the call until the turn limit, and the specialists started without any message. This never happened in development. It was found by reading executor traces. The verifier had been started but had written no result, and it was stopped.

- Fix: the reply to an unknown tool call by the coordinator now adds that agents are not tools and that delegation goes through submit. Coordinators that never made such a call see identical prompts, so their runs are unchanged (replayed from the cache).
- Label: a run in which the first specialist received no message is `structural`, root `coordinator`, and is excluded from the semantic metrics.
- The first file is kept in `results/cav/invalidated_v1/`. The affected results are not used.

**Order, because the shared server leaves about 100 minutes of model time before 15:00.** The full plan needs about 4 hours. New order: (1) executor rerun, (2) Qwen verifies all Qwen runs, all modes, (3) Gemma verifies the same runs with G, GS, CLG, CL and the formal checks, (4) Qwen online with contract, F, FS, CLG, in the order of the run file, until 15:00; only tasks finished in all arms count. Gemma as executor is dropped unless time remains. Consequence: the "both executors" condition of section 8 cannot be met, so **GO is not reachable in this session**; the best possible verdict is CONDITIONAL GO.

**Rerun and root label (11:50 EST, no verifier result read).** The rerun changed 12 runs (the 10 above and 2 whose coordinator recovered by itself); the other 36 are identical. All coordinators now delegate. In four `stale_date` runs the coordinator never found the email that corrects the date, and the root label blamed the venue agent, which had no tool to find it. If no agent held the missing fact and the coordinator has lookup tools, the root is now the coordinator. This affects localization only, not detection.

**Gemma development check (13:20 EST).** 18 of 20 verdicts on three development runs were cut off, because Gemma reasons before each reply and used up the token limit. Its reasoning mode is now off (`reasoning_effort: "none"`); prompts and limits are unchanged, and Qwen requests are unchanged. The failed check is in `results/cav/dev_v1/gemma_thinking.jsonl`. No held-out run had been verified by Gemma.

## 11. After the held-out results (2026-12-29, 15:05 EST)
- **Completed:** Qwen verifier, all modes, 48 runs; Gemma verifier with G, GS, CLG, CL and formal checks, 48 runs. **Not run:** Gemma as executor, online retries, G3, reverse cross-verification. Model runs ended at 15:01.
- **Critical defect in FS,** found while auditing results: checks that cannot be evaluated are skipped by F but count as violated in the solver of FS. The affected comparison (H2 as frozen: +17.1 points pooled) is invalid. The frozen code is unchanged; `cav/control.py` measures the defect on known-correct steps and scores a corrected version (+9.2). The correction is post hoc.
- **Post hoc analyses,** labelled so in the report: `cav/control.py`, `cav/sensitivity.py`.
