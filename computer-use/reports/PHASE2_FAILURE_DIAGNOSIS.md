# Phase 2A: diagnosis of the W2 (search-and-summarize) failures

Scope: the 9 Phase 1 W2 runs of qwen/qwen3-vl-8b, all ending at the 20-step budget.
* v1: 3 runs in `results/bench_llm_v1.json`;
* v2: 3 runs in `results/bench_llm_v2.json`;
* v3: 3 runs in `results/bench_llm_v3_w2_reverted.json`.

The Phase 1 evidence files are unchanged.

## 1. Method

The Phase 1 traces record, for each step, the tool, the arguments (typed text redacted to its length), ok, and the error kind. They do **not** contain the observations or the model's messages. Three methods fill that gap:

1. **Deterministic replay** (`computer_use.phase2.replay`). Each recorded call sequence is re-executed through the unchanged agent loop, including its auto-restore and auto-re-read behaviour, against the same fixture site.
   * Element refs and page content are deterministic, so the replay rebuilds what every observation contained and which element each `ref` pointed to.
   * **Fidelity: 180/180 steps** reproduce the recorded ok / error kind (`results/phase2/w2_replay.json`).
2. **Prompt reconstruction and decision probes** (`computer_use.phase2.probe`). From the replayed history, the exact messages the model received are rebuilt, and the model is asked again at chosen decision points.
   * At temperature 0, **8/8 probed decisions reproduced the recorded decision exactly** (`results/phase2/probe_v2_run0.json`, v2 run 0).
   * The rebuilt prompts can therefore be treated as what the model saw.
3. **Counterfactual probes.** The same decision points were re-asked with one extra note added to the latest observation (results in §5).

## 2. First finding: 9 runs, 3 behaviours

Within each harness version the three trials are **identical step for step**. That holds for every action, every ref and every error.

* At temperature 0 the model is deterministic for identical input.
* Within one benchmark invocation the fixture site keeps the same port, so the input is identical.
* The nine failures are therefore **three distinct behaviours** (v1, v2, v3), not nine independent samples. Phase 1's "0/9" is better read as 0/3 distinct.

The port matters. In Phase 2, B0 was re-run with the same code and the same prompts on a different port, and its trajectory **diverged at step 10** (clicked "Home" instead of navigating back to the results). The URL digits in the prompt changed one greedy decision.

Consequence for Phase 2: each repeat uses a fixed, recorded port. Same port means an exactly reproducible run; different ports act as independent perturbations ("seeds").

## 3. Reconstructed traces

Notation:
* `R` = `browser_get_page`; paths are relative to the fixture site.
* Result 1 is `/doc/1` ("Solar cookers: how they work") and result 2 is `/doc/3` ("Solar cooker safety"). Both must be opened.

| Version (runs) | Reconstructed sequence (20 steps) |
|---|---|
| v1 (3 identical) | navigate /search → R → type query → click Search → R → **click result 1 → /doc/1** → R → click `e1` = "Home" *from the search page two snapshots back* (**stale**) → R → click Home (on /doc/1) → navigate /search → R → type query again → click Search → R → **click result 1 again** → R → click `e33` (**never issued**) → R → click Home |
| v2 (3 identical) | navigate /search → R → type → click Search → R → **click result 1** → R → click `e12` = **"Solar cooker safety" (result 2) from the results page it has left** (**stale**) → R (auto) → navigate back to results → R → **click result 1 again** → R → click `e28` (**never issued**) → R → navigate back → R → **click result 1 again** → R → click `e39` (**never issued**) |
| v3 (3 identical) | Same as v2. The extra system-prompt rule ("refs belong to the page they were read from; use browser_navigate with the URL") and full hrefs did not change any decision. |

## 4. Per-failure analysis

| | v1 (runs 1–3) | v2 (runs 4–6) | v3 (runs 7–9) |
|---|---|---|---|
| Workflow stage reached | Result 1 read; result 2 never reached | same | same |
| Last successful *progress* action | step 6–7: opened and read result 1 | same | same |
| Next action chosen by Qwen | click a ref from a page two snapshots back ("Home") | click result 2 **by its ref on the results page** while on result 1's page | same as v2 |
| Repeated / redundant actions | search repeated (2×); result 1 opened 2× | result 1 opened 3×; results page re-visited 2× | same as v2 |
| Tool errors | 1 stale ref, 1 never-issued ref | 1 stale ref, 2 never-issued refs | same as v2 |
| Missing or incorrect state | after leaving result 1, the history kept only `OK url=…` for older pages | a 300-character digest of result 1 was in context, yet result 1 was re-opened | same as v2 |
| Completion / termination | never called `finish` and never wrote text; ended at the step budget (0 invalid replies) | same | same |
| Prompt size | ≤ 3.65k tokens (context 8192) | ≤ 4.15k | ≤ 4.21k |

### Classification against the requested categories

| Category | Evidence | Verdict |
|---|---|---|
| 1. Tool selection failure | The model chose `browser_click` with a ref where `browser_navigate` with the visible href was needed. In v3 it did so even after being told explicitly. | **Contributing:** the wrong tool for crossing pages |
| 2. Task progress tracking failure | After returning to the results it re-opens result 1, in 3/3 distinct behaviours, 2–3 times per run. At decision 7 (v2) it *did* know result 2 was next. | **Primary for the loop** |
| 3. Observation interpretation failure | It acts on refs from a page it has left: v2/v3 at step 8 (intent correct, page wrong) and v1 at step 8. It invents refs (`e28`, `e33`, `e39`) that were never shown, apparently by extrapolating the numbering. | **Primary trigger:** the first error in every behaviour |
| 4. Repeated-action loop | A cycle of about 5 steps (back to results → result 1 → R → bad ref → R) repeats until the budget runs out | **Consequence** of 2 and 3 |
| 5. Completion verification failure | Result 1's content was read three times, but the model never attempted a partial answer or an explicit failure | **Present:** no self-termination |
| 6. Context truncation / state loss | No server-side truncation (max 4.2k of 8.2k tokens). The harness elides older observations (v1: URL only; v2/v3: a 300-character digest). v1 is consistent with state loss; v2/v3 re-open result 1 even with the digest present. | **Partial:** not sufficient to explain v2/v3 |

**Most likely mechanism.** It is a chain, not "memory" alone:
1. An observation-interpretation error: the model treats refs as stable across pages.
2. This produces a stale-ref error.
3. The loop's recovery returns it to the right place (the results page).
4. There a progress-tracking error makes it re-open the first result.
5. Hallucinated refs make each cycle fail again.
6. Nothing in the loop prompts a decision to stop, so the budget runs out.

## 5. Counterfactual probes: which missing information changes the decision

Rebuilt v2 run-0 prompts were used. One note was added to the latest observation; nothing else changed. Each cell is a single deterministic decision (n=1). These are diagnostic signals, not effect estimates.

| Decision point | Added note | Decision |
|---|---|---|
| 11 (back on the results page; recorded: re-open result 1, `e22`) | none | `click e22` (result 1, reproduced) |
| 11 | factual progress note: "pages read: /doc/1 'Solar cookers: how they work' (1x); search done; steps remaining" | **`click e23` (result 2)** |
| 11 | structured state: phase / completed / pending / visited_urls | **`click e23` (result 2)** |
| 11 | both | **`click e23` (result 2)** |
| 8 (after the stale error on result 2's old ref) | none | `browser_get_page` (reproduced) |
| 8 | verifier note: "e12 belongs to an earlier page ('Solar cooker safety' → URL); refs only work on their page; use browser_navigate with that URL" | **`browser_navigate(/doc/3)`** |
| 8 | verifier note + state | **`browser_navigate(/doc/3)`** |

This motivated three mechanisms:
* explicit progress or state information, against category 2;
* a ref-aware recovery suggestion carrying the target's URL, against categories 1 and 3;
* stall and completion handling, against categories 4 and 5.

The probes were run only on the development task (the original W2).

## 6. Limitations of this diagnosis

* Only three distinct behaviours exist, all on one task with one query. The mechanism chain could be specific to this site's link structure (results → article pages with no "next result" link).
* The probes show that one note can flip one decision. They do not show that the note is produced at the right time by an automatic mechanism, or that the flip carries through the rest of the run. Phase 2C tests that.
* Phase 1 traces do not contain the model's raw replies. The Phase 2 runner now records them (`llm_requests[].reply`).
