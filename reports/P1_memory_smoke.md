# P1: Persistent Memory Infrastructure, Smoke Report

**Date:** 2026-12-15. **Status:** ✅ The infrastructure gate **passes**. ⚠️ Extraction quality has known weaknesses, listed in §5.

This is a **Mem0-inspired** pipeline. It is **not** a faithful reproduction of Mem0: the Mem0 prompts are unpublished, and our deviations are listed in `docs/RELATED_WORK.md` §1.

## 1. What was built

```
turn ─▶ FactExtraction (LLM, JSON schema) ─▶ per fact:
          exact-normalized-hash duplicate? ─yes─▶ NOOP (no LLM call)
          ─▶ candidate retrieval (LanceDB top-s=10, ACTIVE only, re-checked against SQLite)
          ─▶ Decision (LLM, JSON schema): ADD | UPDATE | DELETE | NOOP, target = integer index
          ─▶ semantic validation (target in range; forget_request ≠ ADD/UPDATE) ─fail─▶ retry with error ─fail─▶ NOOP fallback
          ─▶ transactional apply (SQLite tx + LanceDB; on error rollback + reconcile index)
          ─▶ history log (event, old/new text, fact, reason, session, turn, conflict flag, decided_by)
```

| Requirement | Implementation |
|---|---|
| Structured JSON + schema validation | LM Studio `response_format: json_schema` (strict) on the server, plus Pydantic v2 re-validation on the client (`memory/schemas.py`) |
| SQLite metadata | `memories` table (status, lineage_id, version, provenance) and an append-only `history` table (`memory/store.py`) |
| LanceDB vector retrieval | Cosine search, prefiltered by user; the index holds **active memories only** (`memory/vector.py`) |
| Nomic embedding | `nomic-embed-text-v1.5` with the required `search_query:` / `search_document:` prefixes, 768-d |
| Provenance | `source_session`, `source_turn`, `source_excerpt` (user text), `created_at` = session date, `decided_by`, and the LLM's `reason` |
| Timestamps and versions | UPDATE writes a **new row** with version+1 that `supersedes` the old one. The old row becomes `superseded` (with `superseded_by`) and is kept for audit |
| Duplicate detection | Deterministic exact normalized-hash match (no LLM), plus an LLM NOOP for paraphrases. Cosine-threshold dedupe is implemented but **disabled** (see §4) |
| Conflict detection | Candidates with cosine ≥ 0.75 are flagged "HIGH SIMILARITY – check for duplicate or conflict" in the decision prompt. Every UPDATE/DELETE that a `fact` triggers is logged with `conflict=1` |
| Persistence across sessions | Each session opens a **new** `MemoryManager` from disk; recall uses yet another fresh instance |
| Context construction | top-k=8 active memories, with a token budget of 1024 counted by the **Gemma tokenizer**. Each line shows the record date and event date |
| Explicit deletion semantics | A `forget_request` fact kind and an API `forget()`. **Tombstone** (default) sets status `deleted`, removes the vector, and never retrieves the memory again. **Purge** mode also overwrites the text of the whole version lineage and its history rows. Superseded and deleted memories are **never** placed in context (enforced in two places: the vector index and the SQLite status check) |
| LLM failure handling | Invalid JSON, schema violations, hallucinated targets, transport errors, and truncation (`finish_reason=length`) each get one retry with error feedback, then a **safe NOOP fallback** with no partial writes. A write failure triggers a rollback and an index reconcile |

## 2. Unit tests (`results/p1/unit_tests.txt`)

**37 / 37 pass in 1.1 s.** The tests are deterministic and need no model: a scripted mock LLM, a hash embedder, and temporary SQLite and LanceDB stores. They cover:
- every operation: ADD, UPDATE (supersede and reindex), DELETE (tombstone, purge), and NOOP (from the LLM and from exact dedupe)
- multi-fact turns
- integer candidate IDs (no UUID leakage)
- context exclusion of superseded and deleted memories
- cross-session persistence, user isolation, and the context budget
- **mocked LLM failures:**
  - invalid JSON followed by a successful retry
  - extraction failing twice, which writes nothing
  - schema violations, which fall back to NOOP
  - a hallucinated target index, which is rejected and retried
  - a forget request that tries to ADD, which is rejected
  - transport timeouts
  - truncated output
  - a vector-store failure during apply, which is rolled back and reconciled
- the client: streaming timing that uses server token counts, and HTTP errors
- token-exact prompt construction

## 3. Integration: 20 synthetic scenarios (`tests/integration/scenarios.json`)

**Setup.**
- All conversations are invented. No real personal data was used.
- Models: Gemma 4 E4B (temperature 0, seed 1234, thinking off) and Nomic.
- 10 categories × 2 scenarios.
- 37 gold-annotated ingest turns and 22 questions.

**Scoring.** The three measures are deliberately kept separate:
- **Operation accuracy (per turn).** The *set* of non-NOOP operation types must equal an allowed gold alternative. For example, UPDATE ≡ {ADD, DELETE}, and NOOP means "store unchanged".
- **State accuracy (per scenario).** The final store must satisfy required-active, required-inactive, forbidden-active, and count checks.
- **Answer accuracy (per question).** A deterministic string match on the answer, which must also avoid forbidden strings. For abstention questions, the answer must abstain. There is **no LLM judge**.

### Results (`results/p1/summary_p1.json`)

| Metric | Value |
|---|---|
| **Operation accuracy** (turns) | **36/37 = 97.3%** |
| **State accuracy** (scenarios) | **19/20 = 95%** |
| **Answer accuracy** (questions) | **20/22 = 90.9%** |
| – abstention questions (5) | 5/5 = 100% |
| – non-abstention questions (17) | 15/17 = 88.2% |
| **End-to-end scenario pass** (all three correct) | **16/20 = 80%** |
| Fallbacks / retries | 0 / 0 (all 93 LLM outputs were schema-valid on the first attempt) |
| Repeatability | A second full run was **identical**: 37/37 turns and 22/22 answers matched byte-for-byte (`results/p1/run1`, `run2`) |

| Category | Op acc | State acc | Answer acc |
|---|---|---|---|
| fact_extraction | 1.00 | 1.00 | 1.00 |
| new_facts | 1.00 | 1.00 | **0.67** |
| duplicate | 1.00 | 1.00 | 1.00 |
| updated_fact | 1.00 | 1.00 | 1.00 |
| conflicting_fact | **0.75** | **0.50** | 1.00 |
| temporal | 1.00 | 1.00 | **0.50** |
| cross_session | 1.00 | 1.00 | 1.00 |
| explicit_deletion | 1.00 | 1.00 | 1.00 |
| missing_evidence | 1.00 | 1.00 | 1.00 |
| irrelevant | 1.00 | 1.00 | 1.00 |

### Observed operations
- 28 ADD, 2 UPDATE, 3 DELETE, and 2 NOOP.
  - DELETE: 2 explicit forget requests, plus 1 "no longer uses FitHub", which together with an ADD forms a valid update.
  - NOOP: 1 decided by the LLM (paraphrased duplicate), and 1 by exact-hash dedupe.
- Both explicit deletions removed the memory from the index and from context. Both questions about deleted facts then abstained, and the deleted names (Elm, Hale) never appeared in answers.
- Neither irrelevant-chat scenario stored world knowledge ("Canberra") or coding Q&A.

### Cost (local, measured client-side)
- **Ingest.** 3.4 s per turn median (p90 5.1 s, max 7.0 s), which is 1 extraction call plus about 1 decision call per fact.
- **LLM call latency (median):**
  - Extraction: 1.43 s (315 prompt / 29 completion tokens).
  - Decision: 1.96 s (249 / 42 tokens).
  - Answer: 1.07 s (136 / 21 tokens).
- **Context.** A median of 26 Gemma tokens (max 103), against a 1024 budget. The memory stores in these scenarios are tiny, so the context-budget logic was barely exercised.
- **Wall time.** 150 s for all 20 scenarios.

## 4. Duplicate-threshold calibration (`results/p1/dedupe_threshold_calibration.txt`)

Before the run, we measured Nomic query↔document cosine on hand-made pairs:
- true paraphrase duplicates: **0.79–0.91**
- genuine updates of the same attribute: **0.72–0.89** (e.g., "Priya lives in Toronto" → "Vancouver" = 0.889)

**The two distributions overlap, so no cosine threshold separates "same fact" from "changed fact".** A cosine-only dedupe would silently swallow updates. It is therefore disabled (`duplicate_cosine_threshold: null`). Paraphrase dedupe is left to the LLM decision, which handled s05 correctly. This evidence comes from 9 pairs only, which is enough to reject the shortcut but not to characterize the distributions.

## 5. Failures (all four are genuine; none is a scoring artifact)

| Scenario | Failure | Root cause | Stage |
|---|---|---|---|
| s04 | "When is Jordan's birthday?" → "I don't know." | Extraction kept "partner is named Jordan" but **dropped "birthday April 3"**. The abstention was correct given the store, but recall failed | extraction (lossy) |
| s09 | The correction was stored as ADD, not UPDATE | Session A extraction kept "sister named Priya" and **dropped "lives in Toronto"**, so there was nothing to update | extraction (lossy) |
| s10 | The state check expected the "2pm" detail | UPDATE was correct, but the rewrite paraphrased **"after 2pm" → "in the afternoon"** | decision (lossy rewrite) |
| s11 | "On what date is my dentist appointment?" → "next Friday." | Extraction **did not resolve the relative date** (`event_time=null`), even though the prompt instructs ISO resolution and supplies the conversation date | extraction (temporal) |

**Pattern.** All failures are information loss at the 4B model's extraction or rewrite step. Retrieval, storage, deletion, persistence, and validation all behaved correctly. s03 also stored "started cello lessons *this week*", an unresolved relative time that the test did not penalize.

**We did not tune prompts on these 20 scenarios,** to avoid overfitting the smoke set. Fixes belong in P2, with a separate dev set:
- a deterministic relative-date resolver (`dateparser`-style) before or after extraction
- an extraction-completeness check, i.e., re-asking for any noun phrase or number present in the user turn but absent from the facts
- "preserve exact values" constraints on UPDATE rewrites

## 6. Limitations of this smoke test

- **Small n.** 20 scenarios, 37 turns, and 22 questions. Every percentage has a wide CI; for example, 20/22 has a 95% Wilson CI of about 72–97%. These are smoke results, not benchmark results.
- **Coarse operation metric.** Scoring compares the *set* of operation types, not the content. s04 scored "operation correct" (ADD) although the ADD lost information. The state metric is also substring-based, and its s09 check passed although Toronto was never stored. **Operation and state accuracy therefore overstate quality.** P2 should score per-fact content against gold fact lists.
- **Easy distribution.** The scenarios were written by the authors, are short, and each has a single attribute. There are no long histories, no multi-hop questions, and no distractor stores at scale; only s20 has 4 competing memories.
- **Single model and config.** Only Gemma 4 E4B was used; Qwen3-VL-8B was not exercised in P1. The temperature-0 runs are deterministic, so the repeatability check confirms determinism, not robustness. Seeds or temperature were not varied.
- **No real LLM failures occurred.** The failure-handling paths are verified only by the mocked unit tests. Injecting failures against the live server is planned for P2.
- **Exact-hash duplicate detection is case- and punctuation-insensitive only.** Paraphrases rely on the LLM.
- **Deletion scope.** Tombstone mode intentionally retains deleted text in SQLite for audit. Erasure that satisfies privacy requirements needs `delete_mode: purge`, which is unit-tested but was not run in integration. Purge also does not scrub LanceDB's on-disk version history; older table versions may retain vectors until compaction or cleanup. **This is an open item.**
- **SQLite and LanceDB consistency.** It is best-effort, not atomic: rollback plus reconcile is tested, but a process crash between the two commits is not.

## 7. Gate decision
The P1 infrastructure gate **passes**:
- all four operations work, with versioning, provenance, persistence, and deletion semantics
- schema validation and failure fallbacks are unit-tested
- 20 synthetic scenarios ran end to end, deterministically
- operation, state, and answer accuracy are reported separately

Extraction fidelity, especially temporal resolution and compound facts, is the first quality bottleneck to address. Address it in P2 under proper evaluation, not by tuning on this set.

---

## GO / NO-GO recommendation for P2

**GO, with conditions.**

**Rationale.**
- The platform is reproducible: exact token control, deterministic memory runs, and raw JSONL for every request.
- It is safe: memory-pressure guard, and no unsafe events with a single LLM.
- It is functionally complete for P1.
- The P0 cost model shows that prefill dominates at about 0.86 s per 1k non-reusable tokens, and that prefix reuse cuts TTFT about 18× at 16k. This gives P3/P4 a measurable resource signal to optimize, which is the project's central hypothesis.

**Conditions before or within P2:**
1. **Single-LLM residency.** Run with only Gemma resident, unless an experiment explicitly studies pressure. Use co-residency only under the safety guard, as a controlled failure-injection condition.
2. **Local judge only.** Do not use the official LongMemEval GPT-4o judge (no paid APIs). Report retrieval Recall/NDCG and string-match accuracy. Any local judge must be validated against ≥100 hand labels, and its results labeled as not comparable to published numbers.
3. **Content-level metrics.** Replace the operation-*type* metric with per-fact content scoring against gold facts. Add a held-out dev set for extraction prompt work. Do not tune on the P1 smoke set or on benchmark test splits.
4. **Fix the two extraction defects** (temporal resolution, compound-fact loss) on the dev set, and re-measure.
5. **Resolve the open measurement issues:** the TPOT discrepancy between verification (16 ms) and benchmark (35 ms), and AC vs battery power. Add output-length-controlled decode probes.
6. **Keep LongMemEval_S evaluation retrieval-based.** Full-context on S (~115k tokens) is infeasible here, extrapolating to ≥100 s of prefill. Use the oracle variant for full-context baselines.

**First P2 step:** download LongMemEval (cleaned, MIT) and a LOCOMO copy into git-ignored `data/`. Run the P1 pipeline and a naive RAG baseline on a stratified 100-question LongMemEval subset (including all 30 `_abs` questions), reporting Recall@k, string-match QA, and the per-query P0 cost metrics. Only after that baseline exists should failure injection begin.
