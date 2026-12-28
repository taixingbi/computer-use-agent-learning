# P3-L1: Memory lifecycle infrastructure and dev smoke test

**Status: at the P3-L development gate.**
- The infrastructure is implemented and unit-tested.
- A dev-only smoke test ran end to end with the model.
- The lifecycle protocol is a draft and is **not frozen**. No held-out data has been allocated or run.

The smoke numbers below come from 2 synthetic users and are pipeline checks, not evidence.

The P3-C NO-GO is accepted as decision D2 (`docs/RESEARCH_DECISIONS.md`); P3-C2 is not run.

## 1. What existed and what was added

**Reused unchanged:**
- From P1 and P2, the `SQLiteStore`: the `memories` table (with `lineage_id`, `version`, status `active`/`superseded`/`deleted`, `supersedes`/`superseded_by`, source fields) and the `history` audit table.
- The P2 `raw_turns` and `memory_evidence` tables.
- `deletion.hard_purge` for byte-level purging.

None of these files was modified.

**Added:**

| File | Content |
|---|---|
| `src/adaptive_memory/memory/lifecycle.py` | `LifecycleStore(SQLiteStore)`, which adds three tables. `lifecycle` holds the slot, value, `valid_from`/`valid_to` in valid time, and `recorded_at` in transaction time. `forgotten` holds hashes of forgotten terms only. `provenance` records each request's context items with their status at use. |
| `src/adaptive_memory/policies/lifecycle_context.py` | The working-context ledger, `stale_lines` (the logical validity check), and the `rebuild`, `patch`, `append` and `retrieve` strategies, plus a `none` negative control. Also `common_prefix`, the predicted divergence point. |
| `src/adaptive_memory/datasets/synth_lifecycle.py` | The synthetic lifecycle generator, dev pools only. Pools are disjoint from P2-A and P2-E apart from generic animal kinds. |
| `tests/unit/test_p3l_lifecycle.py` | 20 tests |
| `experiments/p3l/smoke.py`, `experiments/p3l/analyze_smoke.py` | Dev smoke runner and descriptive summary |
| `docs/P3L_PROTOCOL.md` | Lifecycle protocol (draft) |
| `datasets/p3l/lme_eligibility.json` | Eligibility of the LongMemEval ids that remain unused |

**Lifecycle semantics.** Full detail is in protocol §2.
- **Updates.** An update creates a new version in the same lineage and closes the previous version's validity interval. A same-value assertion is a NOOP, and an update dated before the current version is rejected.
- **Historical facts.** Superseded versions are historical: retrievable by valid time (`as_of`) or by slot history, and never shown as current. `known_at` answers what the system believed at a given transaction time.
- **Deletion.** `forget` deletes every version of the lineage, so deleted history is not historical memory. It also blocks forgotten terms by hash and cascades to linked raw turns and to raw turns containing a forgotten term.
- **Raw-fallback gate.** `raw_allowed` and `filter_raw` check both a turn's status and its content, so a copy of the raw text held elsewhere, such as an old vector-index version, is still filtered.
- **Integrity invariants.** `integrity()` checks four: at most one active version per lineage, no partially deleted lineage, no overlapping validity intervals, and no active raw turn containing a forgotten term.

**Unit tests (20; full suite 146 passed):**
- versioning and lineage;
- NOOP on a same-value update;
- rejection of an update dated before the current version;
- valid time versus transaction time;
- three versions without overlapping intervals;
- partial update keeps the other slots;
- forget deletes every version and blocks history;
- superseded is not deleted;
- raw fallback cannot restore a forgotten fact (linked, unlinked and out-of-store copies);
- the blocklist stores hashes, not terms;
- purge removes the text from the SQLite dump;
- provenance records status at the time of use;
- logical invalidation is detected;
- each strategy restores validity (×3);
- the `none` control keeps its violations;
- `append` preserves the prefix while `patch` and `rebuild` diverge at the changed line;
- `retrieve` excludes deleted versions and includes marked history;
- the new tables are additive.

## 2. Dev smoke test (`results/p3l/dev_smoke/`, `results/p3l/summary_dev_smoke.json`)

**Setup.**
- 2 synthetic users (seed 6101), each with about 63 initial facts and 16 more added during the session.
- Changes: 2 relocations, a job change, an appointment reschedule, a preference change, 2 task-status changes, and 1 deletion with a linked and an unlinked raw mention.
- 17 questions per session × 5 policies = 170 requests.
- Gemma 4 E4B at 32K context, Nomic v1.5, AC power, the 10K cap and all guards.
- Oracle extraction: store operations are given, not extracted by an LLM.

**Run health.**
- 170 of 170 requests completed and were aligned with the server log, with 0 errors and 0 prompt-token mismatches.
- No guard skips, no safety events, and store integrity was clean in all 10 sessions.
- Peak model footprint was 9.25 GB, and minimum available memory 5,307 MB.

| | rebuild | patch | append | retrieve | none (control) |
|---|---|---|---|---|---|
| Current-fact accuracy (18) | 1.00 | 1.00 | 1.00 | 0.89 | 0.28 |
| Historical (2) / as-of (2) | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / **0.50** | 1.00 / 1.00 | 1.00 / 0.00 |
| Deleted probes correct (4) | 4 | 4 | 4 | 4 | 0 |
| Stale-violation rate | 0 | 0 | 0 | 0.056 | 0.72 |
| Deleted leakage, answer / prompt | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 4 / 18 |
| Raw top-k items blocked by the lifecycle gate | 11 | 11 | 11 | 11 | 11 |
| Prompt tokens, mean | 2,328 | 2,329 | 2,280 | 522 | 1,928 |
| Cached ratio, all turns | 0.65 | 0.61 | **0.79** | 0.04 | 0.88 |
| Cached ratio, first turn after a change | 0.16 | 0.02 | **0.67** | 0.08 | 0.93 |
| TTFT, first turn after a change (s) | 1.13 | 1.32 | **0.61** | 0.43 | 0.30 |
| TTFT, unchanged turns (s) | 0.42 | 0.43 | 0.44 | 0.48 | 0.41 |
| TTFT P50 / P95 (s) | 0.37 / 1.32 | 0.37 / 1.41 | 0.38 / 1.32 | 0.47 / 0.57 | 0.32 / 0.72 |
| Session latency (s, per user) | 14.0 | 15.3 | 12.0 | 12.9 | 10.4 |
| Block apply + retrieval (s per question) | 0.016 | 0.019 | 0.015 | 0.062 | 0.014 |

**What the smoke shows (pipeline level only):**
1. **The metrics detect violations.** The `none` control (a block frozen at session start) produced stale answers on 72% of current-fact questions. Deleted content was in the prompt on 18 requests and was given in 4 answers. Under every real strategy, both leakage counts are 0.
2. **The raw-fallback gate is exercised.** On 11 occasions per policy, a deleted raw turn ranked in the top-2 excerpts by similarity and was blocked. Without the gate, those turns would have reached the prompt.
3. **Logical versus physical reuse looks as expected.**
   - On the first turn after a change, `patch` and `rebuild` lose most of the cached prefix (2–16% cached), because the change sits inside the block.
   - `append` keeps 67% cached and roughly halves reconstruction TTFT.
   - The predicted divergence point differs from the measured cached tokens by about 90–150 tokens (MAE). That matches the runtime's 256-token cache granularity; the prediction is an upper bound on reuse, not a measurement.
4. **The first trade-off signal is n = 1 and not evidence.** `append` got one of two as-of-date questions wrong. Its UPDATE lines carry a start date but the earlier line carries no end date, and the model misread the timeline. `patch` and `rebuild` mark former versions with an explicit `[from A to B] (former)` interval and answered both. The dev run should test whether this holds up.
5. **`retrieve`'s cost profile.** It uses the shortest prompts (about 520 tokens) and has the flattest TTFT. Its two current-fact misses were both on "Who is my employer?" and both were retrieval-recall failures. Twelve background "X works as a Y" facts filled the top-12 memory slots, and the current employer line was not retrieved.
   - User 00 abstained.
   - User 01 got only the marked `(former)` employer line plus a raw excerpt naming the old employer, and answered with the stale value. Marking a line as former did not stop a stale answer when the current version was missing.

   The distractor density is partly a generator artefact, and the dev generator will vary it on purpose. The generator also has a grammar bug ("a arborist") and assigns relation words to names regardless of gender. Both get fixed before the dev run. At this memory size (about 2.3K tokens), resident memory is not expensive. The L3 retention question only becomes meaningful when the store outgrows the cap, which the dev grid will do (100, 300 and 600 facts).

**Smoke limitations:**
- Two users, one seed, oracle extraction, a small store (about 2.3K tokens) and strategies run back to back.
- No statistics.
- The question set has 2 historical and 2 as-of questions per policy, so the per-category rates are not meaningful.

## 3. LongMemEval eligibility (`datasets/p3l/lme_eligibility.json`)

- **Unused ids.** 204 of the 400 held-out ids have never been referenced by any experiment dataset or result file. The spent P3-C held-out pool (96 ids) is excluded.
- **Eligible under the P3-C rule.** 174 ids (no preference, no abstention), giving 34 four-user personas that meet the date rule.
- **Lifecycle-relevant types.** 27 knowledge-update and 58 temporal-reasoning.
- **Allocation.** None yet; the split is allocated at the freeze.
- **What the benchmark can test.** Current-value and time-anchored accuracy only. It has no deletion events and no stale annotations.

## 4. Development gate: what is needed before freezing

1. **Dev run (L2).** 8 synthetic users, all strategies and the control. More historical and as-of questions per user, to test the interval-marking issue in `append`. A variant of `append` whose UPDATE lines state the replaced value and the interval is a candidate dev change.
2. **Extend the generator for L3.** Store size grid of 100, 300 and 600 facts (beyond the 10K cap), revisit intervals and interleaving. Implement the `recency`, `frequency` and `cost_aware` retention policies next to `stable`, `hybrid` and `topk`.
3. **Oracle vs LLM extraction arm.** P2-E M2u on the same synthetic dialogues, reported only.
4. **Then freeze:**
   - the protocol, analysis code, settings and held-out synthetic pools (a new seed and template);
   - the LongMemEval split allocation;
   - all with hashes.

   After that, run each held-out set once.

LM Studio was restored afterwards to `qwen/qwen3-vl-8b`, 8K context, parallel 4. No frozen artifacts were modified, and nothing was pushed.
