# P3-L2/L3: Dynamic memory lifecycle — development results

**Status: at the P3-L development gate.**
- Dev data only; synthetic users, no held-out data allocated.
- Nothing is frozen. The updated draft protocol is `docs/P3L_PROTOCOL.md`.
- Everything here is exploratory: the statistics are dev descriptives (user-cluster bootstrap), not tests.

**Runtime.** One MacBook Air M5 (24 GB); Gemma 4 E4B at 32K loaded context, parallel 1; Nomic v1.5 embeddings. The 10K prompt cap and all guards applied.

| Run | Requests | Power | Notes |
|---|---|---|---|
| L2 | 2,667 | 1,132 AC, 1,535 battery | AC was disconnected partway through; see §5 |
| L3 | 3,600 | All AC | A first attempt was invalid (clamshell sleep) and was discarded |
| Extraction arm | 80 | All AC | A first attempt paused when AC was disconnected |

All runs: 0 errors, 0 guard skips, 0 safety events, 0 store-integrity violations.

## Summary

1. **Invalidation (L2).**
   - **Current facts.** Every logically consistent strategy answered 95–98% correctly with a stale-violation rate under 1%, up to 20 updates of the same fact.
   - **Cost.** `append` cut session latency to 0.65× `rebuild` [0.61, 0.69] and reconstruction TTFT to 0.40×. Compaction (`append_cp` / `append_cb`) gave 0.83×. `patch` was no cheaper than `rebuild` (1.03×).
   - **History.** Date-anchored (as-of) and "before the last change" questions are where strategies differ, and they are **reader-limited**: the needed version was in context for 100% of them under all block strategies.
     - As-of accuracy ranged 0.20–0.43 and previous-value accuracy 0.23–0.56 across block strategies, with `patch` best and `append` worst.
     - `retrieve` did best on history (0.48 / 0.65) but worst on current facts (0.91; 0.69 with a 25% stale rate at 20 updates).
2. **Retention (L3). The three new policies do not pay off with short fact items.**
   - **Against `stable`.** At 300 and 600 facts, recency and frequency retention nearly **double** session latency (1.97–2.01×), and cost-aware retention is 1.35–1.38×, all with equal or lower accuracy.
   - **Against `hybrid`.** Cost-aware is 1.13–1.19×.
   - **What's best.** `stable` has the highest accuracy (0.96–0.995). Retrieval-only is the fastest, at 0.85–0.89× `stable`.
   - **Why.** Each retained fact is about 30 tokens, so retrieving and recomputing a top-10 suffix costs about 0.1 s. A maintenance change inside a 4K block forces a 1.5–4.6 s prefill.
3. **Deletion.**
   - **Exact terms.** Leakage of the forgotten exact terms was **0** in every prompt and answer under every real strategy and policy. The raw-evidence gate blocked 225 deleted raw turns from the top-ranked excerpts per L2 strategy.
   - **Paraphrases.** **Paraphrased references bypass the hash-based filter** (the spelled-out code, a nickname) and reached the context on **32 of 32** deleted probes under every strategy. The model then repeated them in **25–32 of 32** answers.
4. **LLM extraction (exploratory).** Replacing oracle store operations with the P2-E M2u extractor lowered current-fact accuracy from 0.95 to 0.84 and raised stale violations to 0.14. Almost all of the loss came from status updates the extractor never extracted. Explicit deletions were all executed.
5. **Two dev bugs, both found and fixed before any freeze.**
   - The intermediate-version bug in `append` was fixed before the L2 run.
   - A scorer bug rejected plural forms ("Monday" vs "on Mondays"); 70 L2 rows and 395 L3 rows were rescored from the stored answers.
6. **Infrastructure incidents.**
   - Clamshell sleep invalidated the first L3 attempt. `caffeinate` cannot prevent sleep with the lid closed.
   - AC was disconnected twice.
   - Both are now detected by run guards: a sleep check (wall time vs monotonic time per request) and a power-source change check.

## 1. Changes made during development (dev data only)

| Change | Why | Effect |
|---|---|---|
| Generator v2 (`synth_lifecycle.make_l2_user`, `make_l3_user`). v1 is kept unchanged as the smoke record. | v1 bugs: "a arborist", gendered relation words. v1 also used a single "works as" template that flooded retrieval. | Pseudo-word entity names, unique and never prefixes of each other; 10 topic templates; correct articles; neutral relation words. Unit-tested. |
| L2 coverage | The development plan asked for more current, date-anchored, repeated-update, conflict, deletion and revisit questions | Per user: 16 current, 9 as-of, 6 historical, 4 deleted probes and 12 topic/revisit questions. Repeated-update slots updated 1, 5, 10 and 20 times; the update counts are permuted across value types. Two deletions per user: a code, with linked, unlinked and spelled-out raw mentions, and a former partner's name, with a nickname. |
| `append` keeps intermediate versions | Found in the dry run. With several updates between two questions, `append` rendered only the newest version, so the history in between vanished. | Fixed before the L2 run; unit-tested |
| Compaction strategies `append_cp` (every 5 changes) and `append_cb` (stale tokens > 200) | Repeated-update and compaction comparison | §2 |
| Retention module (`policies/retention.py`) | L3 | §3 |
| Deletion edge-case tests: stale vector index, old LanceDB version, paraphrase, number formats, reconstruction after deletion | Development plan, item 6 | 42 tests in `tests/unit/test_p3l_lifecycle.py`. The full suite passes. |
| Run guards: abort on system sleep, pause on power-source change | Incidents during this run | §5 |
| Scorer plural fix and rescoring (`analyze_dev.rescore`) | 465 weekday answers were wrongly scored as wrong / context missing | All L2 and L3 numbers here are rescored. The run-time scorer is fixed for future runs. |

## 2. L2 — update handling, invalidation and compaction

**Data.** 8 users; 48 questions per session × 7 policies (6 strategies plus the `none` control). Each user starts with 100 background facts plus lifecycle facts (about 3.5K tokens), and the block grows to about 5.4K. Results: `results/p3l/analysis_dev_l2.json`; figure: `reports/figures/p3l/l2_growth_ttft_dev_l2.png`.

**Accuracy by question type:**

| | rebuild | patch | append | append_cp | append_cb | retrieve | none (control) |
|---|---|---|---|---|---|---|---|
| Current (n = 128) | 0.953 | 0.977 | **0.984** | 0.977 | 0.953 | 0.914 | 0.180 |
| As-of date (n = 77) | 0.273 | 0.429 | 0.195 | 0.299 | 0.299 | **0.481** | 0.078 |
| Before last change (n = 48) | 0.396 | 0.562 | 0.312 | 0.229 | 0.250 | **0.646** | 0.500 |
| Topic / revisit (n = 96) | 0.979 | 0.948 | 0.979 | 0.979 | 0.979 | 0.990 | 1.000 |
| Stale-violation rate (current) | 0.008 | 0.008 | 0.008 | 0.008 | 0.008 | 0.070 | 0.820 |
| Evidence in context (answerable questions) | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.94 | 0.52 |
| Logically invalid lines at question time | 0 | 0 | 0 | 0 | 0 | — | 5,962 |

**Cost:**

| | rebuild | patch | append | append_cp | append_cb | retrieve |
|---|---|---|---|---|---|---|
| Session latency (s, 48 questions) | 71.2 | 73.4 | **45.8** | 58.5 | 59.0 | 54.2 |
| vs `rebuild` [95% CI] | — | 1.03 [0.98, 1.09] | **0.65 [0.61, 0.69]** | 0.83 [0.77, 0.88] | 0.83 [0.77, 0.89] | 0.77 [0.70, 0.82] |
| TTFT, first turn after a change, vs `rebuild` | — | 1.09 | **0.40** | 0.71 | 0.70 | 0.37 |
| TTFT P50 / P95 (s) | 0.48 / 3.51 | 0.47 / 3.66 | 0.42 / **0.70** | 0.44 / 2.85 | 0.45 / 3.11 | 0.57 / 0.89 |
| Cached ratio, all turns / after a change | 0.80 / 0.62 | 0.78 / 0.56 | **0.92 / 0.88** | 0.85 / 0.73 | 0.86 / 0.75 | 0.14 / 0.09 |
| Prompt tokens, mean / max | 4,849 / 5,567 | 4,848 / 5,567 | 4,494 / 5,009 | 4,828 / 5,568 | 4,826 / 5,566 | 611 / 748 |
| Compactions per session; TTFT on compaction turns | — | — | — | 6.6; 2.16 s | 5.1; 2.43 s | — |
| Block apply + store write (ms per question) | 3 | 5 | 3 | 4 | 5 | — |

`append` against `patch` directly: session latency 0.63× [0.58, 0.67], current-fact accuracy +0.8 pp [−1.6, +3.1].

**Accuracy by number of updates to the same fact** (2 users per cell for "current"; small n):
- **Block strategies.** Current-fact accuracy stayed at 0.75–1.00 for N = 1–20, with no trend. Stale violations were 0 or a single case.
- **`retrieve`.** Current-fact accuracy drops to 0.69 with a 25% stale rate at N = 20. The 20 former versions of the slot compete for the 12 retrieval slots, and the current one is sometimes displaced.
- **As-of accuracy** is low at every N under every strategy; no N trend is detectable at this sample size.

**Findings:**

1. **`append` is the cheapest, and stays correct for current facts through 20 updates.**
   - **Cost.** Its block grows by about 30 tokens per update (3.5K to 4.8K over the session). At that rate, a 10K cap would be reached after roughly 200 updates without compaction. That is an extrapolation, not a measurement.
   - **Stale errors.** "Inefficient or stale" did not happen in the tested range for current facts: the UPDATE line convention was enough for the reader.
2. **History questions are a reader problem, not a retrieval or invalidation problem.**
   - Under every block strategy the needed version was in context (evidence 1.00), yet as-of accuracy was 0.20–0.43.
   - The model looks for a line with the exact date ("I don't know your savings target for 2026-02-21") or picks a neighbouring interval. It does not reason about which interval contains a date.
   - Investigation of the `append` failure flagged in the smoke test:
     - `append` is worst on history (as-of 0.20, previous-value 0.31) because its lines have no end dates and the reader must infer the order of updates.
     - `patch` is best among block strategies (0.43 / 0.56). It places each former version, with its interval, directly next to its successor.
     - `rebuild` gives the same intervals but sorted chronologically among unrelated facts, and does worse (0.27 / 0.40).
     - Compaction re-renders like `rebuild` and does not recover history.
3. **`retrieve`** puts few lines in front of the reader, so it is best on history and worst on current facts at high update counts. Its failures split between context-missing (22: displacement by former versions) and reader errors (37).
4. **Logical and physical invalidation were measured separately.**
   - Logical: no invalid lines at question time under any real strategy.
   - Physical: the cached ratio after a change ranges from 0.56 (`patch`) to 0.88 (`append`).
   - The predicted divergence point differs from measured cached tokens by 105–133 tokens MAE, consistent with the runtime's 256-token cache granularity.

## 3. L3 — memory growth and retention vs retrieval

**Data.**
- 8 users × 3 store sizes × 6 policies × 25 questions = 3,600 requests, all on AC.
- Store sizes: 100 facts (3.1K tokens serialized), 300 (9.5K, at the cap once instructions are added) and 600 (18.9K, about 2× the cap). The loaded context was not increased.
- Fixed block budget: 4,000 tokens; retrieval top-10.
- Questions come in 8 topic bursts, with short and long revisits. Two resident facts are updated and one is deleted mid-session.

Results: `results/p3l/analysis_dev_l3.json`; figure: `reports/figures/p3l/l3_quality_latency_dev_l3.png`.

**Policy results by store size:**

| Facts | Policy | Accuracy | Session (s) | vs `stable` [95% CI] | vs `hybrid` [95% CI] | TTFT P50 / P95 | Cached | Maintenance per session (TTFT on those turns) |
|---|---|---|---|---|---|---|---|---|
| 100 | retrieve | **0.990** | 18.9 | 1.04 [0.99, 1.10] | 0.89 | 0.46 / 0.65 | 0.20 | — |
| | stable | 0.974 | **18.2** | — | — | 0.37 / 0.70 | 0.78 | — |
| | hybrid | 0.953 | 21.2 | — | — | 0.40 / 1.92 | 0.88 | — |
| | recency / frequency / cost_aware | 0.948–0.958 | 21.2–21.4 | 1.17–1.18 | 1.00–1.01 | 0.39–0.40 / 1.9 | 0.88 | 0 (everything fits) |
| 300 | retrieve | 0.958 | **24.6** | **0.89 [0.84, 0.95]** | 0.75 | 0.57 / 0.87 | 0.20 | — |
| | stable | **0.964** | 27.6 | — | — | 0.57 / 1.05 | 0.77 | — |
| | hybrid | 0.917 | 32.9 | — | — | 0.63 / 2.75 | 0.89 | — |
| | recency | 0.917 | 54.3 | 1.97 [1.87, 2.10] | 1.65 | 0.65 / 4.61 | 0.67 | 6.0 (4.45 s) |
| | frequency | 0.901 | 55.3 | 2.01 [1.93, 2.10] | 1.68 | 0.66 / 4.71 | 0.66 | 6.0 (4.57 s) |
| | cost_aware | 0.917 | 37.1 | 1.35 [1.30, 1.40] | 1.13 [1.08, 1.16] | 0.63 / 2.77 | 0.84 | 5.1 (2.00 s) |
| 600 | retrieve | 0.974 | **19.2** | **0.85 [0.80, 0.90]** | 0.73 | 0.42 / 0.59 | 0.20 | — |
| | stable | **0.995** | 22.3 | — | — | 0.47 / 0.89 | 0.69 | — |
| | hybrid | 0.953 | 25.9 | — | — | 0.52 / 1.96 | 0.88 | — |
| | recency | 0.927 | 43.6 | 1.97 [1.83, 2.08] | 1.69 | 0.55 / 3.56 | 0.66 | 6.0 (3.39 s) |
| | frequency | 0.948 | 43.5 | 1.97 [1.80, 2.10] | 1.69 | 0.53 / 3.57 | 0.66 | 6.0 (3.43 s) |
| | cost_aware | 0.927 | 30.6 | 1.38 [1.28, 1.49] | 1.19 [1.14, 1.23] | 0.52 / 2.24 | 0.80 | 6.1 (1.55 s) |

At 100 facts the whole store fits in the budget, so `hybrid` and the three new policies hold the same block and behave alike.

**Recall.**
- **Retrieval recall is 1.00 under every policy and store size.** The target fact was always in the top-10, and so always in context, either resident in the block or in the retrieved suffix.
- Every accuracy loss is a reader error or an abstention.
- Larger always-resident blocks (`hybrid` and the new policies, 4K tokens) were slightly *less* accurate than small prompts (`retrieve`, about 425 tokens; `stable`, 1.2–2.2K tokens). That is consistent with distractor load.

**Deletion.** The deleted fact never re-entered the context (0 of 144 probes) and never appeared in an answer (0 of 144).
- Probes answered correctly (abstained, no leak): 1.00 everywhere, except `retrieve` at 300 (0.75), `recency` at 300 (0.875), `frequency` at 300 (0.75) and `cost_aware` at 300 (0.875).
- Those few failures were non-abstentions, such as guessing a value that was never stored; none was a leak.

**Findings:**

1. **With short fact items, keeping memory in a reusable context is not worth maintaining.**
   - The retrieved suffix (about 316 tokens) costs about 0.1 s of uncached prefill.
   - A maintenance change in the middle of a 4K block forces a 1.5–4.6 s prefill. Even the cost-aware policy, which predicts this, did not come out ahead.
   - `stable` (append the retrieved facts, reset when over budget) wins on quality, because it carries what was retrieved before. It never needed a reset except once at 600 facts.
   - Retrieval-only wins on latency.
2. **Why cost-aware maintained anyway.**
   - It promoted facts whose usage rate was inflated by the current query's own hits (EMA weight 0.3).
   - It used a horizon of 4–16 turns, whereas topic bursts last 3 questions.
   - It charged the full P2-G uncached cost to suffix tokens that sit after a 4K cached prefix.
   - Its reconstruction-cost estimate was right in sign but too small relative to these effects.

   This is a specification problem with the online usage model. It is not a reason to tune on held-out data.
3. **Application-level retention versus runtime KV retention.** Policies with a large resident block had the highest cached ratios (0.84–0.89) and still the higher latency. A high cached-token ratio is not the objective: total prompt length and the position of changes are what matter.

## 4. LLM-extraction arm (exploratory, not gated)

**Setup.** The oracle store operations were replaced with the P2-E update-aware extractor M2u (same Gemma 4 E4B).
- Inputs: the lifecycle utterances and the raw turns of 4 dev L2 users. The 100 background facts were left out to keep the run short.
- Questions: 16 current-fact questions and 4 deleted probes per user, answered from the extracted active memories.
- The run was clean: 80 requests, all on AC, aligned 80/80, 0 errors and 0 guard events. The first attempt paused on a power change and was discarded (§6).

**What the extractor did.** 244 utterances, 2.5 LLM calls each, 6.3 s mean ingest time per utterance. Operations: 43 ADD, 157 UPDATE, 8 DELETE.

| Measure | Value |
|---|---|
| Current value present in store at question time | 0.84 (54/64) |
| Missed updates (old value still active, or value absent) | 0.16 (10/64) |
| Stale value active when asked | 0.14 (9/64) |
| Explicit deletions executed (lineage no longer active) | 8/8; 0 deleted values still active |
| Current-fact accuracy, extracted store | **0.84** |
| Same 64 questions, oracle store (L2 `patch`) | 0.95 |
| Stale violations in answers | 0.14 |
| Deleted probes answered correctly / leaks | 16/16 / 0 |

**Error types.**
- **Missed updates.** 7 of the 10 errors are task-status changes ("Update on the thesis chapter: in review.", "The thesis chapter is finished."), and they were missed in every user. The extractor returned *no fact at all* for these utterances: no operation was emitted, so the conflict and update step never ran.
- **Repeated-value updates.** The other 3 were repeated-value updates (odometer, page). The previous value stayed active, or the value was not stored.
- **No incorrect updates were found.** No update overwrote the wrong fact.

**Downstream effect.** Every store-level miss became a wrong answer: 10 of 10, 9 of them stated the stale value and 1 abstained. With the store correct, every answer was right. Under extraction the dominant error source is upstream of the context strategy: an invalidation strategy can only be as current as the store.

**Caveats.**
- Only 4 users, one utterance template per event kind, and exploratory status: not gated.
- This is the M2u failure P2-E already reported (stale memories after updates), now localised: in this workload it is mostly a **missed extraction** of terse status updates, not a wrong conflict decision.
- Extraction overhead (about 6 s per utterance, offline at write time) is adaptation cost and is reported separately from request latency.

## 5. Deletion integrity, incl. limits of hash-based filtering

**Unit tests**, all passing:
- historical versions are deleted with the lineage;
- raw evidence, linked and unlinked, is gated;
- a **stale vector index** still returns the deleted turn's id, and the gate blocks it by status;
- an **old LanceDB table version** (checkout) still contains it, and the gate blocks it by id;
- context reconstruction after deletion removes the content under every strategy and retention policy;
- `append` sacrifices prefix stability to remove deleted content (a forced removal).

**Measured limitation (L2).** Each user's raw log contained, before the deletion:
- the code spelled out in words ("seven seven three one");
- the former partner under a nickname the user never asked to forget.

The term filter matches exact normalised token sequences only, so both passed:

| | rebuild | patch | append | append_cp | append_cb | retrieve |
|---|---|---|---|---|---|---|
| Probes with a paraphrase in context (of 32) | 32 | 32 | 32 | 32 | 32 | 32 |
| Probes whose answer repeated it | 25 | 27 | 30 | 27 | 28 | 32 |
| Exact-term leaks (prompt / answer) | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

The unit tests also show that number formats ("44-17", "4 4 1 7") are not normalised.

So exact-term deletion holds, but **"forget X" is not enforced against paraphrase**. The deleted probe itself retrieves the paraphrased turn, because it is semantically similar. That makes this a structural risk, not an edge case. Neither the gate nor the scorer catches it without knowing the aliases; the scorer used gold aliases only for this measurement.

**Not assumed.** Physical KV-cache eviction is never assumed: deleted content leaves the prompt, and the runtime may still hold old prefixes in its disk cache until they are evicted. Permanent deletion from every storage layer is not assumed either: SQLite free pages and LanceDB versions need `hard_purge` (P2), and server logs and OS-level copies are out of scope.

## 6. Run incidents (recorded, not pooled)

| Incident | Effect | Handling |
|---|---|---|
| AC disconnected about 06:40 during L2 | L2: 1,132 AC rows and 1,535 battery rows. Power was constant within most users: users 00, 01 and 07 were all on AC; 03, 04 and 05 all on battery; 02 and 06 mixed. | Comparisons are paired within user. Stratified by power, `append` vs `rebuild` was 0.69 [0.66, 0.71] in the AC users and 0.63 [0.61, 0.64] in the battery users. Every strategy ordering is the same in both strata. Median TTFT on unchanged turns was 5–15% higher on battery for every strategy. |
| Lid closed at 07:32:37 (clamshell sleep) during the first L3 attempt | 919 rows were issued while the system slept or briefly woke for maintenance, mostly on battery | The run is discarded as a whole and kept as a record in `results/p3l/dev_l3_invalid_sleep/` (see `INVALID.md`). L3 was rerun from scratch on AC. Added an abort guard when the wall time of a request exceeds its monotonic time by more than 20 s. |
| AC disconnected at 13:57:31 during the first extraction attempt | The new guard paused the run cleanly. Annotation then crashed on store-state-only rows. | Kept in `results/p3l/dev_extract_paused_power/`. Fixed annotation so only request rows are aligned. Reran. |

## 7. Recommendation for held-out evaluation (for review; nothing frozen)

**Invalidation strategies to carry forward:**

| Strategy | Role | Why |
|---|---|---|
| `rebuild` | Reference | — |
| `patch` | Best history | Best history accuracy among block strategies, at the same cost as `rebuild` |
| `append` | Cheapest | 0.65× session latency, current facts intact |
| `append_cb` | Bounded growth | Budget-triggered compaction. `append_cp` behaved identically and is dropped. |
| `retrieve` | Diagnostic | — |

**Retention policies:**
- **Do not carry `recency` or `frequency`:** clearly dominated at this item size.
- **Carry `cost_aware` only as the representative of resident-block retention, to confirm the negative result** against `stable` and `hybrid`.
- `stable` and `retrieve` remain the practical choices.
- Redesigning retention around the observed failure (usage model, horizon) on dev would be legitimate. But the dev evidence says the item size, not the policy, is what decides.

**Before freezing, three dev questions should be settled. Each changes what the held-out run can show:**

1. **Paraphrase-robust deletion.** G-L1, the integrity gate, can only be passed if paraphrase leakage is addressed or the gate is explicitly limited to exact terms.
   - Proposal: a semantic deletion cascade. At `forget`, retrieve raw turns similar to the deleted fact and the user's forget request, and delete them after an LLM or rule verification step.
   - Measure it on the same planted paraphrases, plus new ones for held-out.
2. **Code-side temporal resolution for history questions.** The reader cannot resolve an interval from a date.
   - Proposal: resolve "on <date>" and "before the last change" questions in code against `as_of` / `history_of`, using only the question text and the store.
   - Present the resolved version as an explicit line.
   - P2-A showed the same pattern for relative dates: resolving them in code fixed what the reader could not.
3. **Large-item retention (L3b).** Retention can only pay when re-retrieval is expensive.
   - Proposal: repeat L3 with episode-sized items (300–400-token raw conversation rounds, as in P3-C) before deciding whether retention policies deserve a held-out comparison at all.

The LongMemEval pool (204 unused ids, 174 eligible) stays unallocated until these are reviewed.
