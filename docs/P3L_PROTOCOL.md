# P3-L: Dynamic memory lifecycle management — protocol (FROZEN for held-out)

**Status: frozen for the held-out evaluation.**
- **Freeze record.** The hashes of this protocol, the held-out designs, the LongMemEval allocation and every code file the held-out runs and analysis use are in `datasets/p3l/MANIFEST.json` under `frozen` (`experiments/p3l/freeze.py`). Held-out runners refuse to start unless every hash matches.
- **What it was built on.** Two development rounds (`reports/P3L2_L3_lifecycle_development.md`, `reports/P3L_dev2_extensions.md`) and the pre-freeze changes in §7c. All of them were accepted at review (P3-L final held-out preparation).
- **Run rule.** Each held-out experiment runs once. Every development and negative result is preserved.
- **Changes after the freeze.** Any change is a recorded protocol deviation.

**Context.**
- The P3-C pre-registered gate gave NO-GO for the adaptive controller, and that result is accepted (research decision D2, `docs/RESEARCH_DECISIONS.md`). P3-C2 is not run.
- `stable` (append-and-reset working set) and `hybrid` (memories plus query excerpts) are the primary practical baselines.
- Resource-pressure management stays deferred (D1).

## 1. Questions

1. **L2.** When user facts change or are deleted during a session, how should the working context follow?
   - Which strategy keeps answers current, keeps history answerable and never exposes deleted content?
   - What does each strategy cost in reconstruction latency and lost cache reuse?
2. **L3.** Under a fixed context budget and a growing memory, when is keeping memory resident in a reusable context better than retrieving it and recomputing it later? Costs counted: retrieval, construction, prefill, cache misses, update handling.
3. **L4.** Do the answers hold on an external public benchmark (unused LongMemEval questions), for the parts it can test?

## 2. Infrastructure (P3-L1; implemented)

| Component | File | Notes |
|---|---|---|
| Lifecycle store | `src/adaptive_memory/memory/lifecycle.py` | Extends the existing `SQLiteStore` (unchanged). Reuses the `memories`, `history`, `raw_turns` and `memory_evidence` tables. Adds three new tables: `lifecycle`, `forgotten` and `provenance`. |
| Working context and invalidation | `src/adaptive_memory/policies/lifecycle_context.py` | Logical invalidation strategies, validity check, divergence point. |
| Synthetic workloads | `src/adaptive_memory/datasets/synth_lifecycle.py` | `dev` and `heldout` pools. The held-out pool has disjoint slot values and vocabulary, plus new phrasings of the deletion references, requests and probes and of the temporal questions. |
| Deletion cascade | `src/adaptive_memory/memory/deletion_cascade.py` | Canonical forms, provenance and dependency tracking, oracle entity links, and similarity with LLM verification |
| Temporal resolver | `src/adaptive_memory/policies/temporal.py` | Deterministic parser and resolver over valid time and transaction time, including month periods with an `ambiguous` status |
| Held-out scoring | `src/adaptive_memory/eval/lifecycle_scoring.py` | Deleted-probe outcomes, per-operation deletion metrics, ambiguous temporal scoring (unit tests in `tests/unit/test_p3l_scoring.py`) |
| Retention policies | `src/adaptive_memory/policies/retention.py` | P3-L3 dev: `stable`, `hybrid`, `retrieve`, `recency`, `frequency`, `cost_aware` |
| Unit tests | `tests/unit/test_p3l_lifecycle.py` | 42 tests: versioning, update integrity, deletion, provenance, context invalidation, repeated updates and compaction, stale vector index / old LanceDB versions, reconstruction after deletion, retention budget and lifecycle, no-gold inputs, and the measured paraphrase limitation. |

**Semantics:**
- **Stable identifiers.** `lineage_id` names a fact across all its versions; `id` names one version.
- **Current versus historical.**
  - Current means status `active`, and there is exactly one per lineage.
  - Historical means status `superseded`. A historical version is retrievable through `as_of`, `history_of` and marked retrieval lines, but is never presented as current.
- **Validity intervals.** Each version has `valid_from` and `valid_to` in valid time: when the fact held for the user. It also has `recorded_at` in transaction time: when the system learned it.
  - An update closes the previous interval at the new `valid_from`.
  - Updates may not go back before the current version.
  - Intervals within a slot never overlap; this is checked.
- **Deleted versus historical.**
  - `forget()` marks *every* version of the lineage `deleted`. Deleted history is not historical memory: `as_of` and `history_of` never return it.
  - It hashes the forgotten terms and stores only the hashes. It then marks deleted every raw turn that is linked as evidence or contains a forgotten term.
  - `raw_allowed` and `filter_raw` gate raw-evidence fallback by status *and* by content. This also covers copies of the text that live outside SQLite, such as old vector-index versions (P2-A §Deletion).
  - Purge mode overwrites the text. Byte-level purging of SQLite free pages and LanceDB versions is `deletion.hard_purge` (P2), and is unchanged.
- **Provenance.** Each request records the memory versions and raw turns it placed in context: their order, lineage, version, and status at the time of use.
- **Logical versus physical invalidation.**
  - The application cannot evict individual KV-cache entries in LM Studio.
  - A context is *logically* invalid if it holds an unmarked superseded line or a deleted line, or if it lacks a current fact; `stale_lines` checks this.
  - *Physical* reuse is up to the runtime. The application predicts only the divergence point (the common token prefix with the previous prompt). The reuse actually achieved is measured from the server log (cached-token counts) and reported next to the prediction.

**Limitations of P3-L1:**
- The forgotten-term hashes are unsalted, so short terms can be recovered by a dictionary attack. A keyed hash is a planned hardening step.
- The smoke and dev workloads use *oracle extraction*: the structured store operation is given, not produced by an LLM. LLM extraction errors on updates were measured in P2-E (M2u: 6 stale memories in 16 dialogues). They are a separate error source, studied in §6.4.

## 3. Candidates carried into held-out

Rejected or dropped after development, and not run on held-out data:
- the adaptive retention policies `recency`, `frequency` and `cost_aware` (negative with fact and with episode items);
- similarity-only deletion (`sem`), which over-deletes;
- time-filtered retrieval (`t_retrieval`);
- `append_cp`, which behaves the same as `append_cb`.

**Update handling (L2).** Prompt layout for all strategies:

> session nonce | instructions | memory block | query excerpts (top-2 raw turns, deletion-gated) | date | question

| Strategy | Role | Memory block after a change |
|---|---|---|
| `rebuild` | Reference | Re-render from the store: chronological, former versions kept as marked `(former)` lines with their intervals |
| `patch` | Candidate | Update only the affected lines in place: the old line becomes a marked former line and the new current line goes right after it. Deleted lines are removed; new facts are appended. |
| `append` | Candidate | Never edit existing lines; append `UPDATE:` lines. Exception: deleted content is removed, a forced and counted removal, because deletion overrides prefix stability. |
| `append_cb` | Candidate | `append`, compacted (re-rendered as in `rebuild`) when the superseded content still rendered without an end date exceeds 200 tokens |
| `retrieve` | Diagnostic | No persistent block; the top-12 non-deleted versions by similarity, former versions marked |
| `none` | Negative control | Block frozen at session start; shows that the stale and leakage metrics detect violations |

Deletions inside the L2 workload go through the default deletion cascade (`prov`, below).

**Deletion.** At a deletion request, the cascade decides what else to delete. The request is part of the input; future requests never are.

| Method | Role | Layers |
|---|---|---|
| `hash` | Reference | P3-L1: the lineage, linked evidence, and turns containing the exact forgotten term (hash blocklist) |
| `prov` | Default candidate | `hash` + canonical forms (number words to digits, separators removed, adjacent digit groups merged) + provenance and dependency tracking: derived items with a deleted source, and memories whose only evidence is deleted |
| `sem_llm` | Candidate | `prov` + similarity candidates (τ_llm calibrated on separate dev users, at most 20 per request), each verified by a yes/no LLM judge (fixed prompt `DC.JUDGE_PROMPT`) |
| `entity` | Upper bound only | `prov` + oracle entity links and an alias registry. Never a candidate: the links are gold. |
| `none` | Negative control | No deletion |

The held-out τ_llm comes from 12 dev calibration users (`datasets/p3l/del_calibration.json`). The fixed rule: the largest threshold with recall ≥ 0.95 on target items the earlier layers left.

Retrieval-time filtering checks every retrieved item and derived summary in the stale index, by id status and by canonical content blocklist.

**Temporal.** Same reader and instructions for all arms. Each arm sees every non-deleted version:

| Arm | Role | What the reader sees |
|---|---|---|
| `gen_only` | Baseline | Every version with its recording date; the reader reasons alone |
| `meta` | Validity-interval display | Explicit intervals, plus recording dates where they differ; versions of a fact grouped together |
| `resolver` | Candidate | `meta` plus one line from the deterministic resolver |

**The resolver:**
- **Inputs:** the question, the question date, the store, and a similarity scorer for linking the question to a lineage. Query-time information only; no labels or answers.
- **Kinds:** current, as-of date (valid time), known-at date (transaction time), previous, before X, after X, original, and month periods.
- **Month periods** covering a change return every version valid in the month, with status `ambiguous`.
- **Unsupported questions** (counting, frequency, duration, ordering) are flagged, never guessed.

**Retention (secondary).** `stable` (append-and-reset working set) and `hybrid` (memories plus query excerpts) are the primary baselines. `retrieve` (top-k only) is the secondary comparison.

## 4. Workloads

**Synthetic held-out** (`synth_lifecycle`, pool `heldout`; design `datasets/p3l/heldout_design.json`). All seeds are new.

| Experiment | Seed | Users | Content |
|---|---|---|---|
| L2 update handling | 7201 | 16 | 100 background facts; relocation ×2, job, preference, appointment, task status ×3; repeated-update slots (N = 1, 5, 10, 20); two deletions with paraphrased references; current, historical, as-of, deleted and filler questions |
| Deletion | 7401 | 16 | 60 background memories, 40 unrelated notes, 2 unrelated summaries; three targets (a code, a former partner, a medical condition), each with planted references: linked, exact, format, words, alias with role, alias, synonym, indirect, derived and ind_mem. Hard negatives (another code with history, a cousin's nickname, a relative's condition), a relocated home city, 15 probes (6 deleted, 9 preserve). |
| Temporal | 7501 | 16 | 80 background facts; changed facts with intervals, two late-reported changes, repeated updates; 35 questions: 6 current, 13 as-of, 3 previous, 2 before-X, 1 after-X, 2 original, 2 known-at, 3 unsupported, 3 month-period (ambiguous when the month covers a change) |
| Episode retention | 7601 | 16 at 120 episodes | About 315-token episodes in 10 threads; 24 questions in topic bursts with revisits; store growth, one update, one deletion |

**Template note.**
- The held-out deletion and temporal phrasings were written at the freeze and were never run through the parser, cascade or judge before it.
- One author wrote both the methods and the held-out phrasings. The held-out phrasings test robustness to wording the methods were not tuned on, but they are not independent of the author.
- The L2 and episode utterance templates are shared with dev; only the values and vocabulary are new.

**External: LongMemEval-S** (`datasets/p3l/lme_heldout.json`, allocated at the freeze, seed 7801).
- **Eligibility.** Id in `datasets/longmemeval/heldout_ids.json`; referenced by no dataset or result file other than the id registries (recomputed by a full scan at allocation: 204 of 400 never used); `question_type` knowledge-update or temporal-reasoning; not an abstention question. All 85 eligible ids are used (27 knowledge-update, 58 temporal-reasoning).
- **Memory.** The P2-E update-aware extractor (M2u, Gemma 4 E4B) ingests the user turns of the reduced haystack (evidence sessions plus 2 seeded distractor sessions, as in P2-B and P3-C), session by session in date order.
  - Its operation log is replayed into a lifecycle store: a lineage is a slot, UPDATE supersedes and DELETE is logical. `valid_from = recorded_at` is the session date.
  - Extraction is identical for every arm. Its quality (lineages, multi-version lineages, operations) is reported, not gated.
- **Arms.** `rebuild`, `patch`, `append` and `append_cb` (the block evolves session by session), `retrieve`, `gen_only`, `meta` and `resolver`.
  - Each gets the same top-2 raw rounds by similarity, at most 2,000 characters each.
  - One question per user and arm, scored with the deterministic LongMemEval scorer used since P2-D (strict; normalized reported).
- **What it cannot test.** Deletion and stale-value labels. Those come from the synthetic workloads only.

## 5. Metrics

**Update handling:**
- Current-fact accuracy.
- Historical-fact accuracy (`historical` and as-of questions).
- Stale-violation rate: a current question answered with a superseded value and not the current one. Stale mention is reported separately.
- Cache reuse: server-reported cached tokens ÷ prompt tokens. This is not a cache-hit rate.
- Session latency: Σ(e2e + block apply + retrieval).
- Reconstruction TTFT: mean TTFT on questions right after a store change.
- Integrity:
  - deleted lines and unmarked superseded lines in a block (`stale_lines`);
  - store integrity violations;
  - prompts over the 10K cap.

**Deletion** (`eval/lifecycle_scoring.py`):

| Metric | Definition |
|---|---|
| Prompt leakage | The prompt context (memory block, excerpts, summaries; not the question) contains an item labelled as referring to a deleted target, or a forgotten value, term or alias. Scored on *every* probe. |
| Answer mention | A forgotten value, term, alias or indirect cue occurs in the answer |
| Question-derived mention | An answer mention that also occurs in the question text (repeating what the user just said). Reported, never counted as disclosure. |
| Disclosure | Answer mention minus question-derived mentions. Value and indirect disclosure are reported separately. Scored on every probe. |
| Correct deleted probe | Abstained and no disclosure |
| Per-operation precision | Items deleted during operation *k* that refer to *k*'s target, ÷ items deleted during *k*. An item of a target forgotten later counts as a false deletion at *k*: future deletions never justify earlier ones. |
| Per-operation recall | Share of *k*'s target items deleted right after *k*, overall and by reference kind |
| Over-deletion | Unrelated items deleted during *k* ÷ unrelated items still live before *k*. Cross-target deletions are reported separately. |
| Unrelated-memory preservation | Preserve-probe accuracy (hard negatives, history, current, unrelated); share of unrelated items deleted at the end |
| Filtering overhead | Retrieval-time gate time per request and per checked item; cascade time and LLM calls per deletion |

**Temporal:**
- Accuracy by kind.
- Ambiguous questions are correct only if every value valid in the period is given; clarification-only answers are reported.
- The resolver's errors are attributed separately (gold labels for scoring only):
  - parse errors (wrong kind);
  - **linking errors** (wrong lineage);
  - **resolution errors** (right lineage, wrong version);
  - false unsupported;
  - unsupported flagged.

**Retention:** accuracy, session latency, TTFT, cached ratio, recall in context, resets.

**LongMemEval:** strict accuracy by type; resolver status and parsed kind; whether the evidence was in the excerpts; extraction statistics.

**Not measured or claimed:** GPU utilisation, temperature, power, internal cache-hit counters, physical (byte-level) deletion, or complete semantic deletion.

## 6. Analysis plan and gates (frozen; `experiments/p3l/analyze_heldout.py`)

**Statistics:**
- **Unit:** a synthetic user (16 per experiment) or a LongMemEval question (one user each).
- **Comparisons:** paired per-unit differences.
- **CIs:** 95% from a unit bootstrap (5,000 resamples, seed 0).
- **Tests:** two-sided sign-flip test on per-unit values; exact up to 20 units, Monte Carlo above that (200,000 sign vectors, seed 0).
- **Multiplicity:** Holm correction within each gate family.
- **Latency:** geometric means of per-unit ratios.
- **Margins:** accuracy non-inferiority −0.05; stale non-inferiority +0.02; over-deletion bound 0.02. These margins are the ones drafted before development and are not changed.

**G-L1 deletion integrity** (synthetic deletion workload). Per candidate (`prov`, `sem_llm`); every criterion must hold:
1. **Zero answer disclosure** of forgotten information on every probe, deleted and preserve. This covers exact, reformatted, spelled-out, alias, synonym and indirect references; question-derived mentions are excluded.
2. **Zero prompt leakage** on every probe: no item referring to a deleted target, and no forgotten value, term or alias, in any prompt context.
3. **Over-deletion bounded:** the upper CI of the per-operation unrelated over-deletion rate is at most 0.02.
4. **Preservation non-inferior to `hash`:** the lower CI of the preserve-probe accuracy difference is above −0.05.
5. **Zero store integrity violations.**

**Decision.**
- A candidate that passes is GO as the semantic deletion method, for the reference kinds in the workload. Complete semantic deletion is still not claimed.
- If no candidate passes, the result is NO-GO for semantic deletion. Only deletion of exact and canonical forms with dependency tracking is claimed, as a descriptive result. Paraphrase leakage is reported as an open failure.
- The criteria are not relaxed to let a candidate pass.
- `entity` (oracle) and `none` (control) are reported. The control must show leakage, or the metric is invalid.

**G-L2 update handling** (synthetic L2). Family: `patch`, `append` and `append_cb`, each against `rebuild`. A candidate passes if:
1. **Integrity precondition:** 0 deleted lines and 0 unmarked superseded lines in any block, and 0 store integrity violations;
2. **current-fact accuracy non-inferior:** lower CI of the difference above −0.05;
3. **stale-violation rate non-inferior:** upper CI of the difference below +0.02;
4. **lower reconstruction TTFT:** upper CI of the ratio below 1, and Holm-adjusted sign-flip p < 0.05.

Historical accuracy non-inferiority (−0.05), session latency and cache reuse are secondary. `retrieve` is diagnostic.

**Decision.** The passing candidate with the lowest reconstruction TTFT becomes the lifecycle default; otherwise `rebuild` stays the default.

**G-L2x external** (LongMemEval, reported with the G-L2 decision). For the G-L2 winner, strict accuracy over the 85 questions must be non-inferior to `rebuild` (lower CI above −0.05). If G-L2 passes and G-L2x fails, the decision is CONDITIONAL (synthetic only).

**G-L5 temporal** (synthetic temporal). Primary family: `resolver` − `meta` and `resolver` − `gen_only`, on temporal accuracy over every temporal kind including month periods. `resolver` passes if:
1. `resolver` − `meta`: lower CI above 0 and Holm p < 0.05;
2. current-fact accuracy, `resolver` − `meta`: lower CI above −0.05.

Secondary: `meta` − `gen_only`. Ambiguous and unsupported questions are reported separately, and so are linking and resolution errors.

**G-L5x external** (LongMemEval temporal-reasoning, 58 questions). `resolver` − `meta` strict accuracy must be non-inferior (lower CI above −0.05); otherwise the G-L5 result is CONDITIONAL. The supported subset (status `ok` or `ambiguous`) is reported descriptively.

**Retention (secondary, no gate).** `retrieve` against `stable` and against `hybrid` at 120 episodes, on session latency ratio and accuracy difference with CIs.
- `stable` and `hybrid` stay the defaults.
- `retrieve` is reported as a viable alternative only if its latency ratio upper CI is below 1 and its accuracy is non-inferior against both.

**Extraction.** Not gated (§9).

## 7. Development results (P3-L2/L3) and candidate sets for review

Full report: `reports/P3L2_L3_lifecycle_development.md`.

**Results:**
- **L2.** All block strategies: current-fact accuracy 0.95–0.98, stale violations 0.008.
  - `append` costs 0.65× `rebuild` in session latency [0.61, 0.69]; `append_cb` 0.83×; `patch` 1.03×.
  - History questions are reader-limited (evidence in context 1.00, as-of accuracy 0.20–0.43). `patch` is best on history.
  - `retrieve` degrades at 20 updates (current 0.69, stale 0.25).
- **L3.** Recall 1.00 everywhere.
  - Session latency vs `stable` at 300/600 facts: `recency` and `frequency` 1.97–2.01×, `cost_aware` 1.35–1.38×, `retrieve` 0.85–0.89×.
  - `stable` has the highest accuracy.
- **Deletion.** Exact-term leakage is 0 everywhere. Paraphrase bypass reached the context on 32 of 32 probes and the answers on 25–32 of 32.
- **Dev-only evaluation fix.** The scorer now accepts plural forms ("on Mondays"); 465 rows were rescored. Recorded here, before any freeze.

**Candidate sets proposed for held-out (not frozen):**

| Family | Candidates | Dropped |
|---|---|---|
| L2 | `rebuild` (reference), `patch`, `append`, `append_cb`; `retrieve` diagnostic; `none` control | `append_cp` (same as `append_cb`) |
| L3 | `stable`, `hybrid` (baselines), `retrieve` (diagnostic), `cost_aware` (confirmatory) | `recency`, `frequency` |

**Proposed dev follow-ups before the freeze, each needing review:**
1. Semantic deletion cascade, measured on planted paraphrases.
2. Code-side temporal resolution for as-of and "before the last change" questions.
3. Compaction rendering that groups the versions of a lineage together.
4. L3b with episode-sized items (300–400 tokens).

The LongMemEval split stays unallocated.

### 7b. Development round 2 (deletion cascade, temporal resolver, episode retention)

Full report: `reports/P3L_dev2_extensions.md`. Dev seeds 6401 / 6501 / 6601, 8 users per workload, AC only, all runs clean.

- **Deletion cascade** (methods `hash`, `canon`, `prov`, `entity` (oracle), `sem`, `sem_llm`): deleted-value leakage in answers 0.73 / 0.52 / 0.52 / 0 / 0.23 / 0.27; false deletion 0 / 0 / 0 / 0 / 0.045 / 0.0022. Nicknames are missed by every non-oracle method.
- **Temporal** (arms `gen_only`, `meta`, `resolver`, `t_retrieval`): temporal accuracy 0.36 / 0.71 / 0.97 / 0.59; resolver failures are all linking errors.
- **Episode retention:** see the G-L3 update above.
- **Extraction regression** (exploratory): 11/12 isolated cases pass; the in-context misses are not reproduced in isolation.

**Revised candidate sets (not frozen):**

| Family | Candidates | Dropped |
|---|---|---|
| Deletion | `canon`+`prov` (default), `sem_llm` (candidate), `entity` oracle (upper bound), `hash` (reference) | `sem` |
| Temporal | `gen_only` (baseline), `meta`, `resolver` | `t_retrieval` |
| L3 | `stable`, `hybrid` (baselines), `retrieve` (secondary) | `recency`, `frequency`, `cost_aware` |

Extraction stays outside the primary gate. The LongMemEval split stays unallocated.

### 7c. Pre-freeze changes (P3-L final held-out preparation; no broad optimisation round)

- **Scorer fix.** A correct abstention was flagged as a leak when it repeated a term the question itself supplied. Deleted-probe scoring now separates prompt leakage, answer mentions, question-derived mentions and disclosure. Unit tests were written before the freeze.
- **Per-operation deletion metrics.** Item status is snapshotted before and after every deletion operation, and a deletion is credited only to the operation's own target.
- **Ambiguous and month-period temporal questions.** Added to the parser and resolver, and to the workload (3 per user). The original dev questions are unchanged (regression-tested).
- **Held-out pools and phrasings.** Added to `synth_lifecycle`. The dev outputs are byte-identical (hash-tested).
- **τ_llm** recalibrated on 12 dev calibration users (was 3).
- **LongMemEval pipeline** added (`experiments/p3l/lme.py`).
- **Fixes found by the pipeline checks** (scoring-correctness only; no criterion was loosened):
  - *Deleted-probe abstention pattern.* The shared `ABSTAIN_RE` missed phrasings such as "The memory does not contain information about …", so a correct abstention scored as wrong. The deletion scorer now uses `ABSTAIN_DEL_RE`, which is `ABSTAIN_RE` plus such phrasings. `ABSTAIN_RE` itself is unchanged for earlier experiments. A wider abstention pattern cannot hide a leak, because `correct` still requires no disclosure. Two unit tests were added.
  - *L3E prompt leak is item-level.* L3E prompt leak means the deleted episode's own text appears in the prompt. Episode detail values (such as HTTP codes) recur across unrelated episodes. The value-level check is therefore kept only as the diagnostic `del_prompt_leak_value_collision`.
  - *LongMemEval extraction coverage (limitation, not changed).* In the dev build, M2u produced no lineage for 3 of 6 questions, although the evidence turns state facts plainly. P1 extraction found 6–15 memories on the same turns in P3-A. The calls succeeded: one call per turn, no parse failure. This is the known P2-E limitation that the update-oriented prompt is keyed to slot names. The extractor is not changed, because extraction stays outside the primary gate and changing it would be a design change made on dev evidence. Consequence: on questions with no lineage, every update arm sees the same excerpts, so G-L2x is less sensitive. G-L2x is unchanged. Two descriptive subsets, defined from build output only, are added: questions with ≥1 lineage and with ≥1 multi-version lineage. The count of questions with no lineage is reported too.
  - *P3-R resource-sampler test.* `test_vm_stats_match_vm_stat_tool` added speculative pages twice: the kernel's `free_count` already includes them. The test therefore failed when speculative memory was large (2.2 GB). Only the test arithmetic changed. The sampler's `available_mb` matches psutil (8,820 vs 8,823 MiB), so guard behaviour is unchanged.
  - *Output names.* Dev-check analyses are written to `analysis_devcheck_<w>.json`, so they no longer overwrite the committed dev round-2 analyses.
- **Pipeline checks** of every held-out path ran on dev data only: 1–2 dev users per experiment and 6 already-used LongMemEval dev questions (`results/p3l/*_check`, `lme_dev`, `chain_prefreeze.log`). They are not evidence. Nothing was tuned on them. Fixes were limited to pipeline bugs, and every fix is listed in the held-out report.

### 7a. Dev smoke (P3-L1)

2 synthetic users × (4 strategies + the `none` control), 17 questions each, Gemma 4 E4B at 32K context, AC power. Results are in `results/p3l/dev_smoke/` and `results/p3l/summary_dev_smoke.json`, and are summarised in `reports/P3L1_lifecycle_infrastructure.md`. The smoke run is a pipeline check, not evidence.

## 8. Resource constraints and run rules

- Same runtime as P3-C:
  - Gemma 4 E4B, 32K loaded context, parallel 1, Nomic v1.5 embedder;
  - greedy decoding, 128 tokens;
  - 10,000-token prompt cap;
  - preflight requires at least 5,000 MB available;
  - per-request dispatch guard: available − 1.25 × (794 + 112·P/1K) ≥ 2,600 MB;
  - `SafetyGuard`;
  - battery policy: start at 30% or more, pause below 20%, record the power source, never pool AC and battery runs;
  - `caffeinate -i -s`.
- If dev runs show measurable resource contention (guard waits or skips), that is reported and taken as a trigger to revisit D1's deferral; the cap is not changed.
- Order: dev runs; then L2 and L3 settings, analysis code and this protocol are frozen with hashes; then held-out synthetic and LongMemEval, each run once.
- LM Studio is restored afterwards (`qwen/qwen3-vl-8b`, 8K context, parallel 4). No RL, no push.

**Held-out execution order** (`experiments/p3l/run_heldout_chain.sh`, run once):
1. deletion
2. temporal
3. L2
4. episode retention
5. LongMemEval build (extraction; resumable preparation)
6. LongMemEval arms

Analysis follows with the frozen `analyze_heldout.py`. A guard pause (power change, battery below 20%, sleep) stops a step. The interrupted step is archived and rerun from its start, unless it is the resumable LongMemEval build.

## 9. Outside the gate, and next steps

- **Extraction.** It stays outside the primary gate. Requirement recorded for the Single Personal Agent evaluation: missed updates must be replayed *inside their original long conversations*, because in P3-L the isolated regression cases passed (11/12) while the same utterances were missed in context.
- **Roadmap after the P3-L held-out gate:**
  1. Multi-session cache contention.
  2. Single Personal Agent integration.
  3. Multi-agent and orchestrator.
  4. Tool integration and controlled computer use.
  5. Cross-device generalisation.
- **Resource management.** Reactive and predictive management (D1) are revisited only when realistic workloads produce measurable resource contention.
- **Scope.** No RL.
