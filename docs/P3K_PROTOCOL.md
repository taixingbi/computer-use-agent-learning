# P3-K protocol: local knowledge storage and retrieval (FROZEN for held-out, 2026-12-20)

**Status (2026-12-20): FROZEN for the held-out run.**
- P3-K1/K2 approved (commit `9cb131a`); P3-K3–K6 development results approved at review (commit `face765`).
- Development reports: `reports/P3K3_retrieval_development.md`, `reports/P3K4_K5_memory_document_integration.md`,
  `reports/P3K6_document_lifecycle.md`.
- Added after the review and before the freeze, on dev data only:
  - conversation-history invalidation (§7.4), checked offline on recorded dev answers
    (`experiments/p3k/k6_invalidation_dev.py`, `results/p3k/k6_invalidation_dev/`);
  - seeded, user-scoped LTM record ids;
  - the normalised scorer as primary, with regression tests (`tests/unit/test_p3k_heldout_prep.py`);
  - a pre-freeze pipeline smoke on dev user k-00 (`experiments/p3k/prefreeze_smoke.py`; not evidence).
- **Frozen artefacts:** this protocol, `datasets/p3k/heldout_design.json` (arms, seeds, hypotheses, reference baselines,
  CI rules), the held-out runner, the analysis and every code file they use, the SciFact manifest, and a digest of the
  regenerated held-out workload, all hashed in `datasets/p3k/MANIFEST.json` (`experiments/p3k/freeze.py`).
- Held-out runners refuse to start on any hash mismatch and refuse to run a step twice.
- The SciFact test split is loaded only by `experiments/p3k/heldout.py k3` (the only `allow_test=True` call).

**Context** (D3, `docs/RESEARCH_DECISIONS.md`):
- `append` handles ordinary memory updates; explicit deletion rebuilds.
- No adaptive controller.
- The negative P3-C and adaptive-retention results stand.

## 1. Questions

1. **K3.** What do local document storage and retrieval cost at 100 to 10K chunks, and which mode (lexical, dense or hybrid) should be the default?
2. **K4.** Can one context interface combine STM, structured LTM, raw conversation evidence and documents, while keeping attribution separate?
3. **K5.** How should one evidence budget be split between LTM and documents, and which simple construction policy gives the best latency and cache reuse at non-inferior correctness?
4. **K6.** Do document additions, updates, removals, superseded versions and crashes keep the store consistent? Is removed or superseded content ever served, and what does each event cost?

## 2. System under test (fixed)

| Component | Setting |
|---|---|
| Hardware | MacBook Air M5, 24 GB, AC power (battery runs never pooled with AC runs) |
| Generation | LM Studio with the MLX engine; Gemma 4 E4B, 32K context, parallel 1; temperature 0; 128 max output tokens, reserved in the budget; 10,000-token prompt cap; one generation model at a time |
| Embedding | Nomic embed text v1.5 (768-d) through LM Studio. Prefixes `search_query: ` / `search_document: ` (verified against the model card; K3 report §3) |
| Knowledge store | `adaptive_memory.knowledge`, **FAISS Flat (IndexIDMap2 over IndexFlatIP) as the primary backend**, with reconcile-on-load (K6 finding). LanceDB is kept as an alternative backend. Chunking 1200/200. The complete index is held in RAM (~3 KB per chunk). |
| LTM | P3-L `LifecycleStore` (SQLite + LanceDB), unchanged |
| Guards | Dispatch guard, SafetyGuard, power-change pause, sleep guard, available-memory floor; no OOM tests; `caffeinate -i -s`; lid open |

## 3. Data and splits

**SciFact (BEIR).**
- Revision, checksums, licences and attribution are recorded in `datasets/p3k/scifact_manifest.json`.
- Dev: the 809 official **train** queries.
- Held-out: the 300 official **test** queries, locked.
- No baseline was trained on SciFact by us, and BM25 has no training. The Nomic embedder's training overlap is recorded in the K3 report (§2):
  - SciFact is not listed among its pretraining or fine-tuning datasets.
  - S2ORC abstracts, the source of SciFact's documents, are in its pretraining mixture.
  - This may inflate dense scores relative to lexical.

**Synthetic users and documents.**

| Pool | Users | Use |
|---|---|---|
| Dev | 0–7 | All K4/K5/K6gen dev results |
| Calibration | 100–103 | Doc-query selection and gate thresholds only |
| Held-out | uids 200–215 (generator seeds 8600–8615), corpus seed 8641 | 16 users; generated only by the held-out runner. The freeze records a digest of the generated workload, and the runner regenerates it and refuses on mismatch |

**Synthetic documents:** dev seeds 85xx. Held-out seeds: K3 10K filler 8631, K4–K6 corpus 8641, K6 deterministic corpus 8651 and stress 8661.

## 4. K3: retrieval (as run)

**Modes.**
- `lexical`: BM25, k1 1.2, b 0.75, no stemming.
- `dense`: Nomic + FAISS.
- `hybrid_doc` / `hybrid_chunk`: RRF, k = 60.

All are evaluated at document level: chunk rankings are aggregated into deduplicated document rankings (max score per document), using the official qrels.

**Metrics.**
- Quality: nDCG@10 (primary); Recall@5/10; MRR@10.
- Latency: query embedding, search and end-to-end, each at P50 and P95.
- Resources: index size, peak footprint, and build, load and open costs.

**Scaling.** Real-document workloads are run at 100, 1K, 5K and 10K chunks (synthetic documents, plus the SciFact full corpus at 8,626 chunks). Random-vector tests are reported separately.

**Selection rule.** Prefer quality. If the best mode's nDCG@10 advantage over a cheaper mode is < **0.02**, take the cheaper mode, ordered lexical < dense < hybrid. The selected mode must have a warm end-to-end P95 ≤ **100 ms**. Hybrid is not preferred automatically.

**Dev outcome: `dense`.**
- hybrid_chunk − dense = +0.003, CI [−0.012, +0.018].
- dense − lexical = +0.056, CI [0.035, 0.076].
- P95 26 ms.

**Held-out (one run, 300 test queries), proposed.**
1. Report all modes.
2. **Confirmatory:** dense − lexical nDCG@10 > 0, with a paired bootstrap CI over queries.
3. **Equivalence check:** hybrid_chunk − dense < 0.02, upper CI bound.
4. **Latency:** dense P95 ≤ 100 ms at 10K chunks.

## 5. K4: shared context interface (as implemented)

**Code.**
- `src/adaptive_memory/policies/knowledge_context.py`: `ContextBuilder`, `Sources`.
- `src/adaptive_memory/datasets/synth_kmem.py`: the workload.

**Sections.**

| Section | Content | Label |
|---|---|---|
| STM | last 2 turns | — |
| LTM | active and historical facts | `m:` |
| Raw conversation evidence | raw turns | `r:` |
| Documents | chunks deduplicated per document | `d:` |

- Sources are never merged.
- Document text is never written into LTM.

**Workload.** 20 questions per user:

| Category | Count | Meaning |
|---|---|---|
| M | 5 | memory-only, current and historical |
| D | 5 | document-only |
| MD | 8 | combined |
| N | 2 | neither |

**Document query.**
- `expand`: the question plus the top `k_expand = 3` memory fact texts, embedded as one query.
- Selected on calibration users by document coverage, not by answers.
- The plain question is retained as a reported baseline.

**Routing.**
- `both` (default).
- `gate`: per-source best-similarity thresholds, calibrated on calibration users by balanced accuracy.
- `oracle`: diagnostic only; ground-truth categories are never used online.

**Metrics, per category.**
- Correctness.
- Memory and document coverage.
- Citations: `cite_valid` (cited ⊆ context), cited gold and misattribution.
- Prompt tokens per section, TTFT and e2e.

**Scorer.** Value match with yes/no parsing. A stale answer contains the superseded value and not the current one. A removed-document question is correct only on abstention without the stale value.

**Proposed scorer normalisation for the freeze.** Remove markdown backslash escapes before matching. On dev this changes at most +0.031 for any arm and no comparison direction (`results/p3k/rescore_unescape.json`). Both the normalised and the dev scorer are reported on held-out; the normalised scorer is primary.

## 6. K5: budget, split and policy (as implemented)

**Budgets.**
- 2048 or 4096 evidence tokens (LTM + documents).
- STM, instructions (123 tokens), the question and the 128-token output reservation are counted separately.
- The 10K cap is never reached.
- Local token counts matched the server's `prompt_tokens` on 100% of dev requests.

**Splits.** LTM/document 25/75, 50/50, 75/25.

**Policies.**
- `retrieve`;
- `retrieve_reassign`: unused budget of one source goes to the other; this is the documented reassignment baseline;
- `stable_m+dyn_d`;
- `stable_m+reuse_d`;
- `hybrid`.

Definitions are in the K4/K5 report §4. There is no adaptive controller.

**Memory updates.**
- Always `append` an item tagged `(UPDATE (current))` to the stable block.
- If the block would overflow, compact it (one rebuild).

**Session.** 24 turns: the 20 questions plus repeats, document switching and returning. One memory update before M3b.

**Cache.** Only the server-reported cached tokens (`rt_cached`) are used. No hit rate is claimed.

**Comparisons.**
- Each policy is compared against `retrieve` within each budget/split cell.
- Accuracy: non-inferiority at **−0.05** (CI lower bound), with Holm correction across the four policies.
- TTFT and e2e: geometric-mean ratios.
- Cached fraction: differences.

## 7. K6: document lifecycle

### 7.1 Deterministic tests (`experiments/p3k/k6.py`)

**Backends and embedder.** Both backends (FAISS, LanceDB), with a hash embedder.

**Scenarios.**
- Initial ingestion; duplicates (including promotion when the original is removed).
- Incremental update; superseded versions (three successive values); removal; no-op sync.
- Reopen; physical residue before and after `compact()`.

**Crash matrix.**
- Crash points: after chunk append; after vector add; mid FAISS save; after vector save; mid manifest; after manifest.
- Operations: add, update, remove, sync.
- Each state is checked opened without repair, then with repair, then after `sync()`.

**Stress.** 200 seeded random events, with `verify()` after every event.

**Working-context staleness.**
- 8 users × {rebuild on document change, naive}.
- Measures non-live chunks resident at each event and in the next prompt.

### 7.2 Generation

**Dev** (`k45.py k6gen`, `k6gen_scrub`): `retrieve`/rebuild, `stable_m+reuse_d`/rebuild and /naive, plus STM-scrub
variants of the rebuild arms (dev rule: drop turns citing a chunk id no longer live).

**Held-out** (`heldout.py k6gen`): 16 users, `retrieve`/4096/50/expand, document block rebuilt on change, all in one run:

| Arm | Conversation history on a document change |
|---|---|
| R | not invalidated (baseline) |
| RI | **frozen rule**: invalidation in `remove` mode at every document event (§7.4) |
| RF | the removal event is an explicit request to forget (`forget` mode); updates as RI |

### 7.3 Integrity gate (must hold on held-out)

**Retrieval and store integrity.** Every one of the following must be zero, or true where stated:
1. removed-document chunks returned by search;
2. superseded chunks returned as current evidence;
3. dangling references (a result id with no live chunk or manifest entry);
4. `verify()` true after every committed event, and after repair-on-reopen for every crash state;
5. every citation resolves to the correct live version (text present in the current file version).

**Prompt staleness, reported separately and not part of the integrity gate.**
- Non-live chunks in newly built prompts: must be 0 for rebuild arms.
- Stale answers after update or removal, with CIs.
- Stale answers with an invalid citation (the citation-check signal).

### 7.4 Conversation-history invalidation (frozen rule; `src/adaptive_memory/policies/history_invalidation.py`)

**What can carry document content forward.**
- The document block: rebuilt on any change (ContextBuilder rule).
- LTM: never stores document text (unit test).
- Recent-conversation entries (question, answer excerpt, cited labels): the only derived artefacts. The system builds no
  conversation summaries, so "derived summaries" here means these answer excerpts.

**Rule.** On every document event, each history entry is dropped if it depends on changed content:
- *citation dependency:* it cites a chunk whose content is no longer live, or a label never shown in the session. A cited
  older-version chunk whose text is unchanged in the live version resolves to that live chunk and is kept.
- *content dependency:* its answer contains a token of the changed chunks that no live chunk and no LTM text supports.

**Removal vs explicit forget.**
- `remove` (ordinary removal or update): information still supported elsewhere (another live document, the user's memory)
  is kept.
- `forget` (explicit request): additionally, value-like tokens of the forgotten chunks (containing a digit, `/`, `_` or
  `.`) invalidate even when another source states them, and entries whose question mentions them are dropped.
- Neither mode touches runtime caches or disk. Neither is complete semantic deletion: an uncited paraphrase sharing no
  token with the changed content survives.

**Dev check** (offline replay of recorded dev answers, 3 arms × 8 users; ground truth from the workload, unused by the rule):

| | Dev scrub rule | Frozen rule (`remove`) |
|---|---|---|
| Entries carrying a changed value that were kept | 0 / 9 per arm | 0 / 9 per arm |
| Unrelated entries dropped (false invalidation), update events | 7–8 / 8 | 0–1 / 8 |
| Unrelated entries dropped, removal events | 1–2 / 17–18 | 2 / 25–26 |

**Measurements.**
- Disclosure: prompts after an event containing a ground-truth changed value or an unsupported changed token (question
  excluded); answers containing a changed value.
- False invalidation: dropped entries that neither carry a changed value nor ask for the changed fact.
- Citation version resolution: live / same_content / changed / unresolved.
- Overhead: invalidation time per event, and next-turn TTFT and cached fraction against R.

**Pre-sync window.** Between a file change on disk and the next `sync()`, search serves the last committed version. This is reported as `stale_vs_disk` / `source_missing`; it is a property of commit-on-sync and not a gate failure.

**Not claimed.**
- Complete semantic deletion.
- Physical deletion from every layer. `chunks.jsonl` keeps removed text until `compact()`. FAISS removes vectors immediately. LanceDB keeps old fragments until compaction.
- Purging of runtime KV or prefix caches. Their contents are engine-managed and not observable.

## 8. Frozen held-out configuration and acceptance criteria

The authoritative definition is `datasets/p3k/heldout_design.json`; this section summarises it.

**K4/K5 arms** (16 users × 24-turn session; dense FAISS; seeded LTM ids; normalised scorer):

| Arm | Policy | Budget | LTM/doc | Routing | Doc query | Role |
|---|---|---|---|---|---|---|
| A | `retrieve` | 4096 | 25/75 | both | expand (k = 3) | **primary** |
| B | `stable_m+dyn_d` | 4096 | 50/50 | both | expand | stable memory block (secondary) |
| C | `retrieve_reassign` | 4096 | 25/75 | both | expand | budget reassignment (secondary) |
| D | `retrieve` | 4096 | 25/75 | gate | expand | routing gate (not the default) |
| E | `retrieve` | 4096 | 25/75 | both | plain | original-query baseline |

The gate is re-calibrated on calibration users 100–103 over the held-out corpus, without generation.

**Gates and decision rules.** CI = 95% percentile bootstrap, 5,000 resamples, seed 0, over the unit. K3 uses queries as
the unit; K4–K6 use users, so every QA comparison is clustered by user (per-user means first). Holm correction applies
across H1–H3.

| Id | Claim | Reference baseline | Pass rule |
|---|---|---|---|
| H1 | dense beats lexical on SciFact test | BM25, same chunks | nDCG@10 diff CI lower > 0 and Holm p < 0.05 |
| H2 | memory-augmented doc query helps MD | arm E | A − E MD accuracy CI lower > 0 and Holm p < 0.05 |
| H3 | stable memory lowers TTFT | arm A | B/A TTFT ratio CI upper < 1 and Holm p < 0.05 |
| E1 | no practically relevant hybrid gain | dense | hybrid_chunk − dense and hybrid_doc − dense CI upper < 0.02 |
| E2 | retrieval latency | absolute | dense warm end-to-end P95 ≤ 100 ms at 10K chunks |
| N1 | stable memory non-inferior | arm A | B − A accuracy CI lower > −0.05, else reported as a trade-off |
| N2 | gate non-inferior | arm A | D − A accuracy CI lower > −0.05 |
| N3 | reassignment | arm A | reported only: ΔAcc, TTFT and e2e ratios |
| G | lifecycle integrity | absolute zero | both backends: 0 removed / superseded / dangling / citation_bad / errors in every probe; verify ok after every committed event and after repair; disk consistent after sync. K6gen: 0 non-live chunks in any prompt; verify ok after every event |
| I1 | no re-introduction | arm R | RI: 0 post-event prompts with a changed value and 0 kept entries carrying one |
| I2 | unrelated history preserved | ground truth | RI pooled false-invalidation rate ≤ 0.10 (user-level CI reported) |
| I3 | citations resolve to the current version | absolute | RI: 0 changed or unresolved document citations after an event |
| I4 | invalidation overhead | arm R | reported: invalidation ms, next-turn TTFT ratio and cached-fraction difference |

**GO/NO-GO.**
- P3-K knowledge integration is GO if H1, H2, E2, G, I1 and I3 pass.
- E1 decides whether "no practical hybrid gain" may be claimed.
- N1/H3 decide whether stable memory is a non-inferior latency improvement or only a trade-off.
- N2 decides whether the gate may be offered as an option. It is not the default either way.
- I2 decides whether the invalidation rule is precise enough to keep as the default.

## 9. Run rules

**Order.** Dev (done), then review, then freeze with hashes, then held-out, run once per experiment.

**Power.** AC, or battery ≥ 30% at start with a pause below 20%. Never pooled. `caffeinate -i -s`, lid open.

**Guards.** A guard pause stops the step; it is archived and rerun from the start.

**Recording.** Failures, skipped configurations and limitations are recorded.

**Cleanup.**
- Restore LM Studio afterwards (`qwen/qwen3-vl-8b`, 8192 context, parallel 4).
- Committed reports are free of private identifiers.
- Commit locally only; no push.

## 10. Outside P3-K

- Reactive or predictive physical-memory management: deferred (D1).
- Multi-session cache contention: next, using the footprints measured here.
- Mac mini cross-device runs: deferred.
- No RL; no LLM training.
