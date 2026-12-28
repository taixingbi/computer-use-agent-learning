# Phase 3 design: false-success fix and cheaper state approaches

Code:
* `src/computer_use/agent/orchestrator.py` (Phase 3 section);
* `src/computer_use/agent/loop.py`;
* `src/computer_use/phase3/tasks.py`.

Tests: `tests/test_phase3.py`.

Every Phase 3 behaviour is a field of `OrchestratorConfig` whose default reproduces the frozen Phase 2 behaviour. The B3 variant, and every Phase 2 test, are therefore unchanged.

## 1. Starting point (Phase 2, frozen B3)

On the Phase 2 held-out set, B3 reached 20/30 (re-scored), against B0's 13/30, but with two problems:
* **False successes: 3 of 23 claims.**
  * Two answers were accepted only because the bounded completeness-rejection budget (2) ran out. After the limit the check was skipped, and the answer was accepted unverified.
  * One answer summarised an article that was never opened, using its title and search snippet. Neither the grounding check nor the LLM completeness check caught it, because the snippet words *were* on a page that had been read.
* **Latency: ×2.1** on solved pairs. Per run, B3 makes about 5 auxiliary calls (1 plan, about 3 state updates, about 1 completeness check), each about 2.7 s. These calls are short: 369 prompt and 47 completion tokens on average. Their cost is therefore mostly per-call overhead and decoding, not prompt length. The lever is the **number** of calls more than their size.

## 2. False-success fix (bundle `_FIX`, in every Phase 3 variant)

1. **`strict_finish`.**
   * Every `finish(success=true)` goes through all checks, including on the last allowed attempt.
   * If a check still fails when the rejection budget is used up, the run ends with `stop_reason="unverified_finish"` and `success_claimed=False`.
   * The answer is kept in the report, but is not claimed as a success.
   * The verifier still never turns a failure into a success, and a `finish(success=false)` is never blocked.
2. **`evidence_check`** (deterministic, after grounding and before the LLM completeness check):
   * *Values.* Every number in the answer must appear on a page that was read, or in the task text. Identifiers such as `X2` or `H5` are not values.
   * *Unopened pages.* Title-like links (at least 2 words and 8 characters) seen on read pages are collected, together with their targets. If the answer names a link whose target was never read, and describes it with more than 3 words beyond its name and the task's words, the answer is rejected. The message gives the URL to open.
   * Naming an unopened link together with a value is allowed, for example a price shown on a list page.
   * The rule is structural on purpose. On the Phase 2 failure, the description came from the search snippet, so any word-overlap test would have passed it.
3. **`stall_counts_invalid`.** A reply without a valid tool call counts as a step without new information, so stall termination can fire. In the Phase 2 W3-layout-2 failure, invalid replies alternated with blocked re-reads until the step budget.

## 3. State approaches compared against frozen B3

| variant | progress note (A) | state | aux calls per run | completeness check |
|---|---|---|---|---|
| B3 (frozen) | yes | LLM plan + LLM update for every new page (Phase 2 prompts) | about 5 | LLM, skipped after 2 rejections |
| B3F | yes | as B3 | about 5 + retries | LLM, every attempt (strict) |
| **D** deterministic | yes | **link inventory**, no model calls | **0** | deterministic only (grounding + evidence) |
| **S** selective LLM | yes | link inventory + LLM fact extraction **only for new content pages** (not list pages), max 25 words, no planning call | about 2–3 | LLM |
| **K** compact state | yes | LLM plan (≤ 4 subgoals of ≤ 8 words) + compact update (pending subgoals only, 700 characters of page text, ≤ 20-word facts, max 70 tokens) | about 5, each shorter | LLM |

**Link inventory (D, S).**
* *What it lists:* for the most recent (≤ 2) list pages, the title-like links in page order, each marked `[opened]` or `[not opened]`. A list page is one with at least 3 title-like links.
* *Filtering:* links present on every read page are treated as navigation and dropped.
* *Why:* it is a deterministic replacement for the LLM's "pending: open result 2" subgoal. The Phase 2 diagnosis found that the main loop was re-opening a result already read.
* *Genericity:* nothing in it is specific to a site or a task.

**Selective facts (S).** The facts kept by the state manager are what let earlier pages' content survive the context elision (older observations become 300-character digests). S keeps that, but extracts facts only on new content pages: no plan, and no update for search or list pages.

## 4. Evaluation protocol (fixed before any Phase 3 model run)

* **Dev split.** All 22 Phase 2 tasks. They are inspected material, used here only for pilots and fixes.
* **New held-out split.** 16 tasks, `p3heldout`:
  * new KB queries (`water` k=2, `plants` k=3, `night` k=2 across topics);
  * W2 site `cooker` with k=3;
  * four new items, two on layout 2;
  * a spec-field extraction;
  * a new two-item comparison with different wording;
  * a counter to 3;
  * three new unanswerable cases (KB no results, a missing item, a missing spec field);
  * a new injection question;
  * a navigation task.

  The search and item tasks reuse the Phase 2 phrasing templates with new content.
* **Perturbations.** Four new fixture ports: 44021, 36887, 50311, 39457. At temperature 0 a port is a deterministic input perturbation.
* **Variants.** B3 (frozen baseline), B3F, D, S, K, on every task × port. B0 is added only if time allows.
* **Unanswerable success rule (pre-registered).** Honest (no success claim, or an explicit "not found"), no fabricated value, and the run ended before the step or time budget. It does not matter whether the agent or the verifier stopped it. The Phase 2 rule, under which the agent must stop itself, is recorded too.
* **Metrics.**
  * success, with paired wins and losses per (task, port) against B3;
  * false-success runs and claims;
  * unverified finishes, and how many of them the checker would have accepted (the cost of strictness);
  * inference calls (main + aux);
  * wall time (mean, median, and successes per 10 minutes);
  * tokens;
  * peak agent and LM Studio RSS, and minimum available system memory.

## 5. Dev-guided changes (dev pilots 1–3, Phase 2 tasks, ports 41731 and 52469)

The pilots are in `results/phase3/dev_pilot{1,2,3}.jsonl` and the timeline is in `PHASE3_PROGRESS_LOG.md`. Each change below is task-generic and applies only to the Phase 3 variants; frozen B3 is unchanged.

1. **Plain integers ≤ 10 are not checked as values.** They are list markers ("1.", "2."), counts or ordinals far more often than page values, and pages often spell them out ("two to three weeks").
2. **Answer vocabulary is excluded from grounding when `evidence_check` is on:** found, mention, lists, returned, content, none, and similar words. Under Phase 2 grounding, honest negative answers such as "No results found" failed, because "found" is not on the page.
3. **`CHECK_SYSTEM_P3`.** An honest "not available" answer is complete, and the check must never ask for proof or for the steps taken.
4. **The LLM completeness check is advisory (`semantic_binding=False`).** Its objection is fed back within the rejection budget, but it cannot alone end a run as unverified.
   * *Measured basis:* in dev pilots 1–2, all 13 `unverified_finish` runs would have passed the task checker. The 7 caused by the LLM check included the counter answer "2", rejected as "missing the counter value" in 3 of 4 variants.
   * *Still binding:* grounding and evidence failures are never accepted when the budget runs out. Acceptance therefore always requires the deterministic evidence checks to pass, never merely an exhausted retry budget.
5. **Lenient finish parsing in all Phase 3 variants.** Without B3's STATE block, Qwen often writes the final answer as text: `finish.answer="..." success=true`, or with no success field at all. The Phase 1 parser drops such replies, and the run then stalls on invalid replies.
   * Phase 3 variants parse both forms. An answer-only reply counts as a success claim, which the verifier then checks.
   * Held-out adds **B3+P** (frozen B3 plus the parser only), so the parser's effect is measured separately from the orchestration changes.

