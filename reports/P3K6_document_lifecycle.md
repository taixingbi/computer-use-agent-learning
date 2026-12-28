# P3-K6 — Practical Document Lifecycle (development)

Status: **development results only.** All documents and conversations are synthetic.

| Part | Code | Raw results | Embedder / model | Run |
|---|---|---|---|---|
| Deterministic tests | `experiments/p3k/k6.py` | `results/p3k/k6_dev/results.json` | HashEmbedder(128); both backends | 20:23–20:26 on 2026-12-20, 136 s, rc 0 |
| Generation tests | `experiments/p3k/k45.py k6gen` / `k6gen_scrub` | `results/p3k/k6gen_dev/`, `results/p3k/k6gen_scrub_dev/` | Gemma 4 E4B + Nomic + FAISS, same settings as K4/K5 | k6gen 14:06–14:23; k6gen_scrub 20:13–20:23 |

* Both generation runs were on AC power with 0 errors. They aligned 192/192 and 128/128 requests.
* LM Studio was restored after each step (chain log `RESTORED … qwen=1`).

## 1. Summary

**Store integrity gate: PASS on dev, for both backends.**

| Gate item | Result |
|---|---|
| Removed-document chunks returned | 0 |
| Superseded chunks returned as current evidence | 0 |
| Dangling references | 0 |
| Citations that do not resolve to the live file version | 0 |
| `verify()` failures, after every committed event and after repair-on-reopen | 0 |

These held across all scenarios, all 40 crash states and 2 × 200 random stress events, with about 632,000 (FAISS) and 545,000 (LanceDB) search hits probed.

**Real defect found and fixed.**
* FAISS saves its index in two files (`index.faiss`, `ids.json`). A crash between them left vectors with no id mapping, and dense/hybrid search then raised `KeyError`.
* Fix: reconcile-on-load (drop unmapped vectors and mappings with no vector), plus a search guard and a unit test.
* After the fix, the crash state opens cleanly.

**Crash recovery.**
* In 21 of 40 crash states, `verify()` fails *before* repair: vector orphans, or superseded vectors not yet dropped.
* Search never serves those vectors, because results are filtered by the manifest's live set.
* Repair-on-reopen followed by `sync()` restores `verify()` and disk consistency in 40 of 40 states.

**Pre-sync window.** Between a file change on disk and the next `sync()`, search serves the last *committed* version. This is commit-on-sync behaviour, reported here and not counted as a gate failure.

**Working contexts.**
* No non-live chunk reached any newly built prompt in any arm: 0 of 64 in the deterministic rebuild and naive arms, and 0 in 320 generation prompts.
* Under the naive rule, 69 non-live chunks stayed resident in reusable document blocks after the update events.
* They never reached a prompt only because the next turn's block reset (overflow) discarded them. That protection is conditional, not guaranteed.

**Stale answers came through conversation history, not the store.**
* After a document removal, `retrieve` answered with the removed value in 3 of 8 sessions.
* In all 3, the value came from the recent-conversation (STM) section, which quoted the previous answer.
* All 3 also cited a document label that was not in their context (`cite_valid` false).

**STM scrub.**
* Scrub drops STM turns whose answer cited a chunk that is no longer live.
* It removed those stale answers: MD3r stale 0.375 → 0, MD3r accuracy 0.25 → 0.75, invalid-citation rate 0.109 → 0.016.
* This is a cross-run comparison, with CIs in §6.

**Event costs (generation runs).**
* Updating one fact re-embeds 1 chunk and reuses about 9.75 chunks: p50 43 ms for `retrieve`, about 5.8 ms for the reuse arm.
* Removal takes about 3 ms (p50).
* The cached fraction on the first post-update question was 0.41–0.46.

**Not claimed.**
* Complete semantic deletion.
* Physical deletion from every layer.
* Purging of engine KV or prefix caches.

See §7.

## 2. Store model under test

* **Source of truth.** The manifest, written atomically via a temp file and rename.
* **Live set.** Search filters every backend result by `_live` (the manifest's current chunk ids).
* **Commit order.** Append chunk texts to `chunks.jsonl`, then `vec.add`, `vec.save`, write the manifest, and finally `_apply_drops` (remove superseded or removed vectors and BM25 entries).
* **Crash consequences.** A crash before the manifest write leaves orphan vectors and chunk texts that are not live. A crash after it leaves superseded vectors not yet dropped. Neither is visible to search.
* **Repair on open.** It removes orphans and re-embeds missing vectors.
* **FAISS reconcile on load.** It drops unmapped vectors and mappings with no vector.

## 3. Deterministic scenarios (both backends)

Each scenario runs `verify()` and then a probe. The probe searches 3 modes × 40 queries × k = 100 and classifies every hit against the manifest, the tracked event history and the files on disk.

| Scenario | Outcome (FAISS and LanceDB identical unless noted) |
|---|---|
| Initial ingestion | 40 documents, 437 chunks embedded; FAISS 0.14 s, LanceDB 0.71 s; verify ok; probe gate 0 |
| Duplicate add | Detected as `duplicate`; 0 embeddings; no new chunks |
| Duplicate promoted on original removal | Copy becomes `active`; top hit's source is the copy; gate 0 |
| Incremental update (port → 12345) | 1 chunk embedded, 11 reused; new value found; old value never returned |
| Superseded versions (3 successive values, version 4) | 0 old values returned |
| Removal | 0 hits from the removed document |
| No-op sync | 0 embeddings |
| Reopen | Load 13 ms (FAISS) / 16 ms (LanceDB); repair-on-open no-op; 39 of 39 files tracked |
| Residue before `compact()` | Removed text still present in `chunks.jsonl` (3 needle hits) |
| `compact()` | `chunks.jsonl` 672,005 → 581,802 B; LanceDB 52 → 1 table versions (418,535 → 238,463 B); the FAISS flat file is rewritten without removed vectors on every save |
| Residue after `compact()` | 0 needle hits in store files; verify ok; probe gate 0 |

**Manifest.** The manifest keeps per-version history (hash, chunk ids, dates) but no text. Removed documents keep their source path and hashes in it.

## 4. Crash matrix

**Method.**
* A child process performs an operation and is killed with `os._exit(77)` at one of these points:

  | Point | Where the crash happens |
  |---|---|
  | `after_append` | after the chunk-text append |
  | `after_vec_add` | after the vector add |
  | `faiss_mid_save` | between `index.faiss` and `ids.json` (FAISS only) |
  | `after_vec_save` | after the vector save |
  | `mid_manifest` | with half of the manifest temp file written |
  | `after_manifest` | after the manifest write |

* Operations: add, update, remove and sync. This gives 22 FAISS states and 18 LanceDB states.
* Each state is then checked three times: opened without repair, opened with repair, and after `sync()`.

| | FAISS | LanceDB |
|---|---|---|
| States | 22 | 18 |
| Child killed as planned (rc 77) | 22 | 18 |
| Gate counters non-zero in any of the 3 checks | **0** | **0** |
| `verify()` fails before repair | 9 | 12 |
| `verify()` fails after repair | 0 | 0 |
| `verify()` fails after sync | 0 | 0 |
| Disk ≠ manifest after sync | 0 | 0 |
| Pre-repair pre-sync window (`stale_vs_disk`/`source_missing` > 0) | 13 | 10 |
| Leftover `manifest.json.tmp` (ignored on open) | 4 | 4 |

**Pre-repair failures.**
* They are orphan vectors (1–23) and, for crashes after the manifest write, superseded vectors not yet dropped.
* Repair removed exactly the orphans in every case. No re-embedding was needed.
* LanceDB has three more pre-repair failures because `after_vec_add` persists immediately in LanceDB, whereas FAISS keeps the add in memory until save.

**The `faiss_mid_save` defect.**
* Before the fix, this state raised `KeyError` in dense and hybrid search.
* After the fix, the state opens with verify ok: reconcile-on-load runs in `FaissFlat.__init__` and is reported in `load_stats()["vector_reconcile"]`.
* Regression test: `tests/unit/test_p3k_knowledge.py::test_faiss_crash_between_index_and_id_map_is_reconciled`.

**Pre-sync window.** After a crash mid-update or mid-remove, the store serves the last committed version until the next sync.
* Probe hits whose file no longer matches are counted as `stale_vs_disk` (up to 495) or `source_missing` (up to 692).
* Both are 0 after `sync()`.
* An application that must never serve a version older than disk has to call `sync()` before answering. This was not measured as a latency cost here; a no-op sync is about the cost of hashing the files.

## 5. Stress (both backends)

* **Events.** 200 seeded random events (seed 8561):

  | Event | Count |
  |---|---|
  | add | 27 |
  | re-add | 21 |
  | duplicate | 36 |
  | edit | 46 |
  | remove | 27 |
  | reopen | 25 |
  | batch | 18 |

* **Checks.** `verify()` after every event, plus periodic probes (44,400 hits per backend).
* **Results.**
  * 0 verify failures and 0 gate failures.
  * The final sync reports 60 of 60 files unchanged, and disk matches the manifest.
  * 163 removed and 87 superseded chunk texts were tracked, and none was ever returned.
* **Wall time.** 5.8 s (FAISS) and 13.5 s (LanceDB).

## 6. Working contexts and generation

### 6.1 Deterministic working contexts (lexical retrieval, 8 users)

| Rule | Prompts | Non-live in new prompts | Non-live resident after update events | Non-live resident after removal events |
|---|---|---|---|---|
| Rebuild on document change | 64 | **0** | 69 at event → **0** after the rule | 0 → 0 |
| Naive (keep block) | 64 | **0** | 69 at event → **69** after the rule | 0 → 0 |

* **Naive.** Under the naive rule the stale chunks stay in the reusable block. They do not reach the next prompt only because that turn's selection does not fit as an append, so the block resets.
* **Rebuild.** This is a workload-dependent safeguard. Only the rebuild rule guarantees 0, so rebuild is the recommended rule.
* **Removal.** The removed document's chunks were not resident at removal time in this workload. Removal of a resident document was therefore covered only by the unit test `test_doc_removal_rebuild_vs_naive`, which passes.

### 6.2 Generation (8 dev users, 8 questions per session)

**Session.**
* Questions MD1, MD8, then a document update (port changed), then MD1u, MD3, D1, then a document removal, then MD3r, MD8, MD1u2.
* Budget 4096, split 50/50, `expand` doc query, routing both.
* `cite_valid` means every cited label is in the context.

| Arm | Acc | Non-live / superseded / removed chunks in prompts | Invalid citation rate | Stale answers | Stale with invalid citation | Cached frac | TTFT gm (s) |
|---|---|---|---|---|---|---|---|
| retrieve / rebuild | 0.672 | 0 / 0 / 0 | 0.109 | 3 | 3 | 0.258 | 2.86 |
| reuse_d / naive | 0.688 | 0 / 0 / 0 | 0.062 | 0 | 0 | 0.333 | 2.52 |
| reuse_d / rebuild | 0.703 | 0 / 0 / 0 | 0.078 | 0 | 0 | 0.333 | 2.53 |
| retrieve / rebuild + STM scrub | 0.734 | 0 / 0 / 0 | 0.016 | 0 | 0 | 0.258 | 2.38 |
| reuse_d / rebuild + STM scrub | 0.719 | 0 / 0 / 0 | 0.000 | 0 | 0 | 0.335 | 2.25 |

Per question:

| Question | retrieve | retrieve + scrub | reuse_d / rebuild | reuse_d / rebuild + scrub |
|---|---|---|---|---|
| MD1u (after update), accuracy / stale | 0.75 / 0 | 0.75 / 0 | 0.62 / 0 | 0.75 / 0 |
| MD1u2 (later repeat), accuracy / stale | 0.75 / 0 | 0.75 / 0 | 0.75 / 0 | 0.75 / 0 |
| MD3r (after removal; correct = abstain), accuracy / stale | 0.25 / **0.375** | 0.75 / **0** | 0.62 / 0 | 0.62 / 0 |

**Mechanism.**
* For the 3 stale MD3r answers, the removed log directory was in the STM section, from the model's own earlier MD3 answer.
* The model repeated it and cited a `d:` label from the earlier turn, which was not in the current context.
* The document store and the document section were clean (0 removed chunks).
* The reuse arms avoided this because their earlier MD3 answers did not contain the value.

**STM scrub.**
* On each document change, scrub drops STM turns whose answer cited any chunk no longer live; unknown labels count as non-live.
* It dropped about 1.9 turns per update and about 0.9–1.0 per removal.
* Paired by user against the no-scrub run (`results/p3k/k6gen_scrub_dev/scrub_vs_noscrub.json`):

| Comparison (scrub − no scrub) | retrieve | reuse_d / rebuild |
|---|---|---|
| Accuracy, all questions | +0.062 [0.016, 0.109], p 0.125 | +0.016 [−0.047, 0.078], p 1.0 |
| MD3r accuracy | +0.50 [0.125, 0.875], p 0.125 | 0.00 [−0.5, 0.5] |
| MD3r stale | −0.375 [−0.75, −0.125], p 0.25 | 0.00 |
| Accuracy excluding MD3r | 0.000 [0, 0] | +0.018 [0, 0.054] |

**Caveats.**
* The scrub arms were a **separate run**, about 6 hours later.
* LTM record ids are `uuid4`, so memory citation labels, and therefore prompts, differ by a few tokens between runs. 32 of 64 (retrieve) and 11 of 64 (reuse) answers differ textually even where correctness does not.
* TTFT differences between the two runs (0.84–0.89×) are therefore **not** attributable to scrub.
* With n = 8 the effect on MD3r is directional (3 of 8 users).
* **Recommendation for the freeze:**
  * seed LTM record ids deterministically;
  * run scrub and no-scrub arms in the same run;
  * make STM scrub part of the rebuild rule (document change → rebuild the document block **and** scrub STM turns that cite non-live chunks);
  * keep `cite_valid` as a post-hoc stale-answer signal: on dev, 3 of 3 stale answers had an invalid citation.

**Event costs (generation runs, p50).**

| Event | retrieve | reuse arms | Notes |
|---|---|---|---|
| Update | 43 ms, max 111 ms | 5.3–5.8 ms | 1 chunk embedded, 9.75 reused. The difference is when the embedding model is warm vs cold relative to the turn, not store work |
| Removal | 3.1–4.3 ms | 2.9–3.3 ms | `verify()` ok after every event |

## 7. Limitations: deletion and caches

* **Physical deletion.**
  * `chunks.jsonl` is append-only and keeps removed and superseded text until `compact()`, which rewrites it.
  * LanceDB keeps old table versions until compaction.
  * The FAISS flat file is rewritten on every save without dropped vectors, but older bytes may persist on disk until the filesystem reuses them. No secure erase is attempted.
  * The manifest keeps hashes and paths of removed documents.
* **Runtime caches.**
  * The LM Studio/MLX prefix and KV caches may hold prompts containing removed text from earlier turns.
  * They are engine-managed and not observable. We only control which prompts are sent next.
  * Cache purging is not claimed.
* **Semantic deletion.**
  * Removing a document does not remove facts the model restated in conversation history (§6.2), in LTM written by other means, or in user notes.
  * STM scrub covers only turns that cited the removed chunk by label. An uncited restatement would survive.
  * Complete semantic deletion is **not** claimed.
* **Pre-sync window.** Changes on disk are invisible until `sync()` (§4).
* **Scale.** The deterministic tests use a 128-d hash embedder and about 440–500 chunks. Integrity does not depend on the embedder, but the timings are not representative of Nomic (see K3 and §6.2).
* **Workload.** The tests use synthetic documents only, one machine and one generation model.

## 8. Integrity gate evaluation (dev)

| Gate item | FAISS | LanceDB | Generation arms |
|---|---|---|---|
| 0 removed-document chunks returned | ✔ | ✔ | ✔ (0 in prompts) |
| 0 superseded chunks returned as current | ✔ | ✔ | ✔ |
| 0 dangling references | ✔ | ✔ | — |
| All integrity checks (`verify()` after each committed event; after repair for crash states) | ✔ | ✔ | ✔ (verify ok after every event) |
| Citations resolve to the correct live version | ✔ (`citation_bad` 0) | ✔ | — (see invalid-citation rate) |

**Reported separately, not gated:**
* stale answers after removal: 3 of 8 MD3r answers for retrieve without scrub, 0 of 8 with scrub;
* the pre-sync window;
* naive-rule residency.

**Held-out proposal:**
* the same gate on held-out seeds (8600–8615) for both backends;
* the generation arms re-run with seeded ids and same-run scrub/no-scrub pairing;
* stale-answer rate after removal with scrub must be ≤ the no-scrub rate (one-sided, reported with CI).

## 9. Addendum (pre-freeze, dev only): conversation-history invalidation

After the development review, the dev STM-scrub rule was replaced by a frozen rule
(`src/adaptive_memory/policies/history_invalidation.py`; protocol §7.4). It differs from the dev rule in three ways:
- citations are resolved by version: an older chunk with unchanged text counts as current;
- uncited restatements of content that no live source supports are also caught;
- ordinary removal is distinguished from an explicit forget request.

**Offline dev check.** `experiments/p3k/k6_invalidation_dev.py` (`results/p3k/k6_invalidation_dev/results.json`) replays
the recorded dev answers, with every history entry present, for 3 arms × 8 users. Drops are applied cumulatively per rule.
The ground truth (whole-word changed values; questions asking for the changed fact) is not used by any rule.

| Event | Rule | Carrying entries kept | Unrelated entries dropped |
|---|---|---|---|
| Update | dev scrub | 0 / 6 | 7–8 / 8 |
| Update | frozen `remove` | 0 / 6 | 0–1 / 8 |
| Removal | dev scrub | 0 / 3 | 1–2 / 17–18 |
| Removal | frozen `remove` | 0 / 3 | 2 / 25–26 |
| Removal | frozen `forget` | 0 / 3 | 2–3 / 25–26 |

**Why the dev rule over-invalidated on updates.** An update gives every chunk of the document a new version id. The dev
rule therefore dropped every turn that cited the document, including turns about unchanged facts.

**A ground-truth pitfall, recorded.** A first version of the check matched values as substrings. It counted answers
containing "5" inside "50 GB", or values that other live documents also state, as carrying removed content. The check
now uses whole-word matching and values unique to the removed document.

**Pre-freeze pipeline smoke.** Dev user k-00 only (`experiments/p3k/prefreeze_smoke.py`). It exercised the held-out code
paths; its numbers are not evidence. Without invalidation (arm R), one post-event prompt carried a changed value through
conversation history. RI and RF carried none. Invalidation took about 7 ms per event.
