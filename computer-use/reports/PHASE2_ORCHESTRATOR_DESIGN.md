# Phase 2B: orchestrator mechanisms

Code:
* `src/computer_use/agent/orchestrator.py` (mechanisms);
* `src/computer_use/agent/loop.py` (integration);
* `src/computer_use/agent/planner.py`: `orch_note` rendering, the `complete_json` auxiliary call, and the opt-in `lenient_finish` flag.

Tests: `tests/test_orchestrator.py`. The MCP server, tools, permission rules and browser isolation are unchanged.

## 1. Constraints

* **B0 is the Phase 1 orchestrator.** With the default `OrchestratorConfig()` nothing is added to any prompt, and no auxiliary call is made (tested).
* **Each mechanism is a flag.** `progress_tracker` (A), `state_manager` (B) and `verifier` (C) can be combined freely:

| Variant | A tracker | B state manager | C verifier |
|---|---|---|---|
| B0 | – | – | – |
| B1 | ✓ | – | – |
| B2 | ✓ | ✓ | – |
| B3 | ✓ | ✓ | ✓ |
| `C_only`, `S_only` | single-mechanism ablations (defined, run only if time allows) | | |

* **Fixed across variants:** the model, sampling (temperature 0, max_tokens 400), system prompt, tool set, safety policy, step budget (20) and task text.
* **How mechanisms reach the model.** A mechanism speaks only through a note prepended to the **latest** observation message (`Step.orch_note`; older steps never carry one). B and C may also make auxiliary model calls, counted separately as `aux_calls` / `aux_ms`.
* **Nothing is task-specific.** No mechanism knows a site, a task, a result position or an expected answer.

## 2. Shared deterministic state (`AgentState`)

Updated by the loop after every executed call, for every variant, so metrics exist for B0 too:
* steps used and remaining;
* current URL and title;
* pages read (URL → title, text, number of reads, first step, content hash);
* first-visit order of URLs;
* typed search text;
* the last actions and their outcomes;
* every element snapshot (ref → name, href, page URL);
* a **stall counter**: steps without new information, where new information means a new page-content hash or a successful type.

## 3. A: progress tracker

Deterministic and factual. It is rendered as:

```
PROGRESS (tracked by the agent, not by the page): step 9/20, 11 steps remaining.
- current page: /search?q=solar+cooker 'Search: solar cooker'
- searched for: 'solar cooker'
- pages read: /search 'Search' (1x); /search?q=solar+cooker 'Search: solar cooker' (2x); /doc/1 'Solar cookers: how they work' (1x)
- last actions: click e11 ok; get_page ok; click e12 FAILED stale_element; get_page ok
```

**Targets:** progress-tracking failure (re-opening a read result) and the step budget (making the remaining steps visible).

## 4. B: structured state manager

```
STATE: {"phase": "...", "completed": [...], "pending": [...], "visited_urls": [...], "facts": {"/doc/1": "..."}, "steps_remaining": 11}
```

* **Subgoals.** One planning call at the start produces 2–6 subgoals, the last being the final answer. A bad reply falls back to `["complete the task", "give the final answer"]`.
* **Completion and facts.** After each read of a page **not read before**, one short call returns `{"completed": [...], "facts": "..."}`.
  * Completion is monotonic.
  * The final-answer subgoal is only closed by `finish`.
  * Facts are stored per page, at most 300 characters.
* **Deterministic parts:** visited URLs, steps remaining, monotonic marking, and when the update call is made (only on new pages).
* **Model-judged parts:** subgoal text, completion and fact extraction.
* **Untrusted text.** Page text in these calls is fenced and marked untrusted, as in the main prompt.

**Targets:**
* progress tracking (completed vs pending items);
* state loss (facts survive the history elision, which keeps full text only for the last 2 observations).

## 5. C: progress verifier

| Check | Behaviour | Bounded how |
|---|---|---|
| Ref from an earlier page fails (stale / not found) | Note giving the element's name and the page it came from; if it has an href, "call browser_navigate with url=…" | Advisory |
| Ref never issued | Note listing up to 12 refs on the current page | Advisory |
| Page that was already read is opened again | Note: "you have already read X (n times) … do not reopen items you already read" | Advisory; never blocks, because returning to a list page is legitimate |
| Identical call with an identical result as the previous call | Note | Advisory |
| Same idempotent call with the same result 3 times in a row | Not executed again; the block message suggests `finish` when only the answer is left, else the next pending subgoal | Only idempotent tools. Clicks and typing are never blocked (legitimate repetition, e.g. a counter) |
| No new information for 4 steps | Note: change approach or finish (`success=false` if impossible) | Advisory |
| No new information for 8 steps | **Explicit failure termination** (`stop_reason="no_progress"`, `success=false`) | Ends the run before the budget |
| `finish(success=true)` | (1) non-empty answer; (2) grounding: ≥ 60 % of the answer's content words occur in the pages read, their titles or URLs, or the task; (3) with B on, one auxiliary completeness judgment | A rejection is returned to the model at most twice. After that the finish is accepted and **flagged** (`verifier_flagged`). The verifier never changes `success` and never writes an answer |

`finish(success=false)` is always accepted.

**Targets:**
* observation-interpretation and tool-selection errors around refs;
* repeated-action loops;
* missing self-termination;
* unverified completion.

## 6. Changes made on development tasks only

All were made after dev pilot 1 (port 41731), before any held-out run. Each is task-generic:

1. **State update prompt.** It now includes the list of pages read and the rule "a subgoal that requires opening or reading pages is done only when those pages were read; a link or snippet in a list does not count". Observed failure: "Open the top two results" was marked done after reading the results list.
2. **Blocked duplicates.** They now count toward the stall counter, so termination can fire. The block message suggests the next step. Observed failure: up to 10 blocked `get_page` calls in a row, with no termination.
3. **Completion check.** The "≥ 3 characters" rule and the "≤ 1 pending subgoal" rule were replaced by the semantic completeness call. Observed failures: false rejections of the correct answers "2" and "Kettle 1L is cheaper…", because "compare" subgoals are never closed by reading a page.
4. **Lenient finish parser (`+P`).** Separately, Qwen sometimes ends with the text `finish.answer="…" success=true`, which the Phase 1 adapter does not parse (it expects `finish.success=`). It is an adapter gap shared by all variants, not an orchestrator mechanism. A `lenient_finish` flag was added and is reported as separate `+P` variants; B0–B3 keep the Phase 1 parser.
5. **Completeness-check prompt** (after dev pilot 2). `CHECK_SYSTEM` now lists the items the task explicitly asks for and returns `complete=false` only if one is absent. It must not require the answer to explain how it was obtained. Observed failures: the answer "2" to the counter task was rejected twice ("does not confirm the counter has been updated"). Separately, an answer that left out one of two requested prices was accepted. A re-check on 10 dev runs (B2/B3) showed:
   * the counter false rejection was gone;
   * the missing-price answer was now rejected once and then completed.

Dev pilot 2 also showed that the `+P` parser made no outcome difference on dev (B0+P = B0 on 7/7 tasks; B3+P = B3 on 6/7). The held-out evaluation therefore runs B0–B3 only.

The implementation was frozen at commit `fe7fa56f`, plus a later prompt-free harness change: an opt-in `--orch` flag in `bench.py`. Held-out tasks were not run before the freeze.

## 7. Overhead model

Per run, B adds:
* 1 planning call;
* 1 call per newly read page;
* with C, 1 call per `finish(success=true)` (bounded by the rejection limit).

A and C add only prompt tokens (the note) and no calls. The measured overhead is in `PHASE2_EXPERIMENT_RESULTS.md`.
