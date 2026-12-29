# Protocol

## 1. Question
Re-running the root step and its dependents is published prior art (`LITERATURE_AUDIT.md`: REVISE, Agent-Kernel, EDGAR; RETRO in 2010). With the fault location supplied, it matches a restart at lower cost. That is a replication target here, not a claim. The open part is the diagnosis:

- **Q1.** How does each recovery scope degrade when the diagnosed root is wrong?
- **Q2.** What do practical detectors and localizers achieve on *natural* failures, compared with injected ones?
- **Q3.** End to end, does selective recovery with a real diagnosis beat (a) a guarded full restart and (b) checking each handoff at once and retrying?

`probe` is not claimed as a new idea: DoVer and REFLECT already refute a diagnosis by re-execution and move on (`LITERATURE_AUDIT.md`, follow-up). It is an arm because the structural study showed that `verified` breaks when a correct ancestor is blamed. Three threats are tested directly: a faulty step may repeat its error, a correct step may change when resampled, and probing may repeat side effects.

## 2. Setup
- **Tasks.** 12 workflow templates over simulated mail, calendar, contacts, files, ledger, shop, travel, to-do, board and chat. 4 are development templates, 8 are held-out templates. Seeds create new worlds.
- **Agents.** One role agent per step, with its own tools and a typed handoff. Fixed decomposition, sequential execution. Model `qwen/qwen3-vl-8b` in LM Studio, native tool calls, temperature 0; every re-execution uses temperature 0.7.
- **Gold.** Each step has an executable specification of the right outcome *for the inputs it received*. The first step that breaks its own specification is the root cause. The gold is used only for scoring and oracle arms.
- **Success.** The final application state equals the gold state exactly, with nothing missing, extra or duplicated. Text messages are matched on recipient and required values.
- **Irreversible effects** (mail, orders, chat) are never undone. Identical re-sends are deduplicated in every arm, restart included. A wrong message already sent counts as `residue`.

## 3. Failures
- **Natural:** whatever the model gets wrong with nothing injected.
- **Injected,** once per run, only where the clean run is correct: `wrong_value` (another value the agent saw), `handoff_missing`, `handoff_wrong`, `stale_state` (acknowledged write lost), `tool_wrong_read`, `tool_silent_noop`, `incomplete` (last action skipped). Injected faults are transient: they do not recur on re-execution.

Natural and injected results are never pooled.

## 4. Detectors
`none`; `final` (LLM on the final state); `det` (schema, write contract, read-back, repeated read, grounding); `sem` (LLM on each handoff); `both` (`det` or `sem`); `trace` (LLM on the whole trace, names a step). The diagnosis is the first flagged step.

## 5. Recovery
| Arm | Re-executes |
|---|---|
| `full` | everything |
| `local` | the blamed step |
| `suffix` | the blamed step and all later steps (checkpoint) |
| `declared` | the blamed step and its handoff descendants |
| `provenance` | the same, plus observed reads of written records |
| `verified` | the blamed step, then only steps whose inputs or repeated reads changed (memoized replay, early cutoff) |
| `probe` | as `verified`, but an unchanged outcome refutes the diagnosis and the next suspect is tried |
| `fallback` | as `verified`, but an unchanged outcome of the blamed step falls back to `suffix` (simple baseline for `probe`) |
| online `det` / `both` | checks each step at once and retries it once, before anything downstream runs |
| oracle | `verified` from the true root, with the root's output replaced by the gold |

Every arm except `full` and online runs from **every** possible blamed step.

Costs are model calls, tokens and model seconds measured when a reply was first generated. Identical requests share one reply across arms (common random numbers), and each arm is charged for it.

## 6. Analysis
- Natural failures are the primary evidence for Q2 and Q3; injected faults are primary for Q1.
- Rates carry denominators and Wilson 95% intervals. Paired comparisons use exact McNemar tests. Seeds of one template are not independent, so per-template results are reported too.
- **Unnecessary steps** are re-executed steps whose outcome already matched the gold.

## 7. Decision rule (fixed before held-out runs)
- **GO:** on natural held-out failures, a selective arm with a *real* diagnosis has success no lower than `full`, costs at least 20% fewer tokens including detection, repairs at least 20% of the failed runs, **and** is not matched by an online check-and-retry arm on both.
- **CONDITIONAL GO:** that fails, but Q1 shows a large interaction between scope and diagnosis error (a success gap of at least 20 points between two standard scopes) that also appears with real diagnoses.
- **NO-GO:** neither.

The "repairs at least 20%" clause was added after the development pilot, before any held-out run: the pilot's natural failures were repeated on every re-execution, and matching a restart that repairs nothing is not a success.

## 8. Development pilot and freeze (2026-12-28, 20:50 EST)
Changes made on development templates only (seeds 100-103):
- **Room to reason.** Agents called a tool immediately, with no visible reasoning. Write tools and `submit` now take a short `thought` argument first; it is never executed or handed over. A longer, more explicit wording made the agent stop calling tools and was dropped. Earlier outputs are kept in `results/mafr/pilot_no_thought/`.
- **Verifier prompt.** `sem` was not told which result fields a step must return and rejected correct steps as incomplete. It now sees the field list.
- No detector rule, recovery arm or metric was changed.

Held-out plan, sized from the measured rate of about 30 model calls per minute:
- **Natural:** 8 held-out templates x seeds 900-907 = 64 tasks, with single-agent runs, all detectors and all recovery arms, one re-execution draw.
- **Injected:** the same tasks, 7 fault kinds, only where the clean run is correct; processed in seed order until a fixed deadline of 00:50 EST. Units not started by then are reported as not run.
- Nothing in `mafr/` that affects results changes after this point. Any harness defect found later is documented with its effect.

## 9. Amendment after a held-out run was seen (2026-12-28, 22:58 EST)
The first held-out natural run was stopped at 58 of 64 tasks and is **not used for any result** (`results/mafr/invalid_first_heldout/`). An audit of its failures against the raw replies found two harness defects:
1. **Dropped answers.** The model often wrote `submit {...}` as plain text instead of a native tool call. The harness ignored it, so finished steps, many of them correct, counted as "no handoff". A known tool name followed by one valid JSON object is now executed as a call, for multi-agent and single-agent runs alike.
2. **Over-strict message check.** Messages had to contain dates as `2027-03-19`; "March 19, 2027" was scored as wrong. Dates and 12-hour times in words are now recognised.

Both fixes are generic and unit-tested. Agents, prompts, tasks, tools, detectors, recovery arms, metrics and the decision rule are unchanged. The same tasks (seeds 900-907) are run again. **Consequence:** the held-out templates were no longer unseen when the harness was corrected, so these results are weaker evidence than a clean held-out run. Contact search is substring-only and often returns nothing for wordy queries; this was left as it is, because the resulting failures are real agent failures.

New cutoff for starting injected units: 01:05 EST.
