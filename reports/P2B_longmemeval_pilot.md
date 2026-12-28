# P2-B: LongMemEval pilot (100 questions)

**Date:** 2026-12-16.
- **Model:** Gemma 4 E4B, frozen, MLX 4-bit, in LM Studio; temperature 0, seed 1234, `reasoning_effort=none`, max 128 output tokens.
- **Retrieval:** Nomic v1.5 embeddings in LanceDB.
- **Scoring:** deterministic only; no paid APIs and no LLM judge.
- **Raw data:** `results/p2b/pilot/` (`index.jsonl`, `answers.jsonl`, `summary.json`, `summary_conditions.csv`, `paired.json`, `pareto_quality_vs_latency.png`, `human_label_template.csv`).

> **These are not official LongMemEval numbers.** The official metric uses a GPT-4o judge with type-specific prompts. We use a deterministic string scorer and a *reduced* haystack. The numbers below must not be compared with published LongMemEval results.

## TL;DR

| Condition | Answerable, strict (95% CI), n=70 | Answerable, lenient | Abstention acc., n=30 | False abstention | Evidence recall (any / all) | Context tokens (median) | TTFT median / p90 (s) | E2E median (s) |
|---|---|---|---|---|---|---|---|---|
| No memory | 0.000 | 0.000 | 1.000 | 1.00 | n/a | 4 | 0.35 / 0.38 | 0.35 |
| Recent history (4K tokens) | 0.243 (0.14–0.34) | 0.286 | 0.933 | 0.57 | 0.90 / 0.41 | 4,020 | 3.35 / 3.48 | 3.43 |
| Raw-round RAG (k=10) | 0.414 (0.30–0.53) | 0.486 | 0.967 | 0.26 | 1.00 / 0.97 | 4,007 | 3.32 / 3.49 | 3.49 |
| Structured memory (k=15) | 0.300 (0.20–0.40) | 0.357 | 0.967 | 0.39 | 0.89 / 0.77 | **261** | **0.51 / 0.63** | **0.59** |
| **Structured + raw-evidence fallback** | **0.457 (0.34–0.57)** | **0.543** | 0.933 | **0.13** | 1.00 / 0.93 | 3,160 | 2.78 / 4.01 | 3.39 |
| Oracle evidence (reference) | 0.400 (0.29–0.51) | 0.457 | 1.000 | 0.31 | 1.00 / 1.00 | 6,256 | 5.05 / 7.85 | 5.26 |
| Raw RAG over the *full* S haystack | 0.386 (0.27–0.50) | 0.457 | 0.967 | 0.34 | 0.94 / 0.81 | 3,709 | 2.79 / 3.34 | 3.08 |

All conditions: 0 errors, peak memory-pressure level 1 (normal), minimum available memory 3.6–5.5 GB.

1. **Structured memory with a raw-evidence fallback answered the most questions.** It scores +4.3 points over raw RAG (McNemar p = 0.45, *not significant*) and +15.7 points over structured memory alone (11 vs 0 discordant questions, p = 0.001). The fallback fires on 56% of questions. This reproduces the P2-A finding: **raw evidence recovers what extraction loses.**
2. **Structured memory alone is the cheapest condition** (about 15× fewer context tokens, about 6× lower TTFT than RAG), **but it is 11 points worse than RAG** (p = 0.096). The pattern by type is clear:
   - single-session-assistant: 0/9, because user turns only are extracted, by design;
   - knowledge-update: it often returns the *old* value (append-only memory: "37 coins" vs gold 38, "1250 followers" vs 1300, "three bikes" vs 4).
3. **Oracle evidence scored no better than RAG** (0.400 vs 0.414, p = 1.0) and abstained on 22 of 70 answerable questions. The frozen 4B reader, not retrieval, is the main bottleneck: multi-session aggregation reached 0.11 lenient accuracy even with oracle sessions.
4. **Abstention accuracy is high because the model abstains easily, not because it calibrates well.** False-abstention rates are 0.13–0.57. Abstention and answerable results must always be read together.
5. **Retrieval is not the bottleneck on the reduced haystack.** RAG puts an evidence session in context for 100% of questions and *all* evidence sessions for 97%, yet answers only 41% correctly. Over the full haystack (median 249 rounds), all-evidence recall drops to 0.81, and accuracy drops by 2.9 points (not significant).

## 1. Data, version, licence and protocol checks
- **Source.** The official repository is github.com/xiaowu0162/LongMemEval at commit `9e0b455f`, under the MIT licence (checked in the repo's LICENSE). Data comes from the cleaned 2025/09 HF release:
  - `longmemeval_s_cleaned.json`, sha256 `d6f21ea9…a442`;
  - `longmemeval_oracle.json`, sha256 `821a2034…620c`.
- **Storage.** Data lives in git-ignored `data/` and is not redistributed. The repository was read but none of its code was run.
- **Schema checks.**
  - There are 500 questions, and exactly 30 IDs end in `_abs`.
  - The S and oracle files list questions in different orders, so they are joined by `question_id`.
  - `answer_session_ids` of abstention questions point to *near-miss* sessions; for example, the user collected baseballs, not footballs.
  - S haystacks have a median of 48 sessions, about 490 turns and about 490k characters.
- **Official judge, for reference only.** GPT-4o with type-specific prompts:
  - temporal reasoning tolerates off-by-one;
  - knowledge-update accepts the updated value even if the old one is also mentioned;
  - preference questions use a rubric.
  - We did **not** run it (paid API).
- **Pilot split.** `datasets/longmemeval/PILOT_MANIFEST.json`, `pilot_ids.json`, `heldout_ids.json`; seed 2026, reproduced by `adaptive_memory.datasets.longmemeval.make_pilot`.
  - 100 questions: **all 30 abstention questions** plus 70 answerable, stratified as temporal-reasoning 20, multi-session 19, knowledge-update 12, single-session-user 10, single-session-assistant 9.
  - **single-session-preference is excluded.** Its gold answers are rubrics, which string scoring cannot evaluate.
  - The **held-out set** is the other 400 questions. It is untouched and has **0 abstention questions**, because all 30 are in the pilot. A final evaluation must therefore report abstention from the pilot only, or build abstention probes another way. This is a known limitation of putting every `_abs` question in the pilot as the plan required.

## 2. Conditions

| Condition | Context given to the model |
|---|---|
| No memory | the question only |
| Recent history | the most recent rounds of the reduced haystack (user + assistant), up to 4,096 tokens, ≤400 tokens per round |
| Raw conversation RAG | top-10 rounds by Nomic cosine over the reduced haystack, ≤400 tokens per round, in date order |
| Structured memory | top-15 extracted facts with their recording dates (see 2.1) |
| Structured + raw-evidence fallback | structured answer; if it abstains, the RAG answer. Composed post hoc from the two measured calls; latency = sum, TTFT = struct E2E + RAG TTFT, tokens = sum |
| Oracle evidence | all of the oracle file's evidence sessions, both roles, truncated at 14,000 tokens |
| RAG over the full S haystack | as RAG, but over every session of LongMemEval_S. This is a difficulty reference |

- **Reduced haystack** (a deviation from the official S protocol): the evidence sessions plus 2 seeded distractor sessions. Median: 4 sessions and 22 rounds per question.
- **Why reduce.** Running the extraction pipeline over all 48 sessions of 100 questions would take about 2,000 sessions × ~6 turns of LLM calls, roughly 15 h on this machine. The full-S RAG condition shows how much harder the real haystack is for retrieval.

### 2.1 Structured memory: what changed during the smoke, and why

Five questions (`results/p2b/smoke*`) were used to debug the index stage. **Every attempt is kept.**

| Attempt | Extractor | Result |
|---|---|---|
| v1 `smoke_v1_p2a_prompt` | P2-A 8-field schema, one call per session | 0 memories for 4/5 questions |
| v2 `smoke_v2_session_calls` | 8-field schema + "also extract events mentioned in passing" (`STRUCT_SYSTEM_EVENTS`), one call per session | 0 memories for 3/5 |
| v3 `smoke_v3_struct_per_turn` | v2 prompt, one call per user turn | 0 memories for 2/5. A probe showed it returned `[]` for turns such as "I decided to focus on collecting vintage cameras" |
| **final** | **P1 fact extractor** (`EXTRACT_SYSTEM`: text + kind + event_time), one call per user turn | 2–17 memories per question, 0 failures |

- **Finding.** On realistic text the **richer 8-field schema makes the 4B model under-extract**: it returns empty lists. On the clean synthetic P2-A utterances it did not. The P2-A structured-extraction results should not be expected to transfer.
- **What the final structured memory is.** It uses the P1 extractor, and it is **append-only**: exact-hash dedupe, no ADD/UPDATE/DELETE decision calls, dates taken from the LLM's `event_time`. Running decision calls would roughly double indexing cost.
- **Evidence links.** Each fact links to its source user turn (`source_excerpt`), so all 1,134 facts have verified evidence by construction.
- **Consequence.** Knowledge-update questions are disadvantaged, because old and new values coexist.
- **Not on held-out data.** These changes used pilot questions only.

## 3. Results by question type (lenient answerable accuracy; n per type in brackets)

| Type | Recent | RAG | Struct | Struct + fallback | Oracle | RAG full-S |
|---|---|---|---|---|---|---|
| single-session-user [10] | 0.40 | **0.80** | 0.70 | **0.80** | **0.80** | 0.70 |
| single-session-assistant [9] | 0.67 | 0.78 | **0.00** | 0.78 | **0.89** | 0.78 |
| knowledge-update [12] | 0.67 | 0.67 | 0.42 | 0.58 | 0.58 | **0.75** |
| temporal-reasoning [20] | 0.10 | 0.35 | 0.45 | **0.55** | 0.35 | 0.35 |
| multi-session [19] | 0.00 | 0.21 | 0.21 | **0.26** | 0.11 | 0.11 |

The per-type n is small (9–20), so this table only shows direction. Structured memory helps **temporal reasoning** (0.45–0.55 vs 0.35), where facts carry dates, and has no answer at all for assistant-side facts.

### Paired comparisons, answerable questions (`results/p2b/pilot/paired.json`)

| Comparison (strict) | Δ | Discordant | Exact McNemar p |
|---|---|---|---|
| Struct + fallback − RAG | +0.043 | 5 / 2 | 0.45 |
| Struct + fallback − Struct | +0.157 | 11 / 0 | 0.001 |
| RAG − Struct | +0.114 | 13 / 5 | 0.096 |
| Oracle − RAG | −0.014 | 3 / 4 | 1.00 |
| RAG − RAG full-S | +0.029 | 7 / 5 | 0.77 |
| RAG − Recent | +0.171 | 13 / 1 | 0.002 |

## 4. Cost

| | Per question (median) | Pilot total (100 questions) |
|---|---|---|
| Embed the reduced haystack (rounds) | 0.75 s (22 rounds) | 81 s |
| Embed the full S haystack (rounds) | 7.9 s (249 rounds) | 755 s |
| Structured extraction (LLM, per user turn) | 20.0 s, 22 calls, 7.6K prompt + 0.44K completion tokens | 2,123 s; 2,175 calls; 743K + 48K tokens |
| Memories stored | 10 | 1,134 |

Answer stage:
- Memory-pressure level stayed 1 (normal) throughout. No swap growth was flagged by the guard.
- Minimum available memory was lowest for the oracle condition (3.6 GB), the longest prompts.
- **Indexing cost is the price of structured memory.** It is about 26× the embedding-only cost on the reduced haystack. In exchange, structured-only answers are 6× faster at first token and use 15× fewer context tokens.

**TPOT note.** Median TPOT is about 25 ms for conditions that produce sentence-length answers. It is about 0.03 ms for conditions dominated by "I don't know." (3–5 tokens), because those chunks arrive almost together. TPOT is not meaningful for outputs of only a few tokens; see P2-C for the TPOT investigation.

## 5. Scoring, and judge validation
- **Strict rule.** The normalised gold answer must be contained in the prediction. For abstention questions, the prediction must match the abstention regex.
- **Lenient rule.** For numeric golds, numeric equality, with ±1 tolerance for temporal reasoning (mirroring the official off-by-one allowance). Otherwise, at least 50% recall of the gold's content tokens.
- **The lenient scorer produces false positives.** Examples:
  - "The context does not specify whether you participated in the charity gala or the charity b[ake sale]" was credited, through token overlap, with the gold "I participated in the charity bake sale first."
  - "You currently have three bikes, and … a new hybrid bike, bringing y[our total to 4]" was credited correctly, but only by luck.
- **Strict is the primary metric.**
- **No local LLM judge was used.** The plan requires any local judge to be validated against independent human labels first. `human_label_template.csv` holds 300 rows (RAG, struct + fallback and oracle × 100 questions) with an empty `HUMAN_LABEL` column. **These still need labelling by a human.** Labels produced by Claude would not count as independent. Until they exist, every number above is the deterministic scorer's.

## 6. Failure taxonomy (examples verbatim from `answers.jsonl`)

| # | Failure | Example | Where |
|---|---|---|---|
| B1 | Reader abstains despite the evidence being in context | oracle, multi-session "how many…" (gold 43) → "I don't know." | Oracle abstained on 22/70 answerable |
| B2 | Append-only memory returns the stale value | struct: "You have a collection of 37 pre-1920 American coins." (gold 38); "You have 1250 followers on Instagram." (gold 1300) | knowledge-update |
| B3 | Assistant-side facts never extracted | struct, single-session-assistant: 0/9 | by design: user turns only |
| B4 | Aggregation across sessions fails | struct: "You spent $60 on coffee mugs for coworkers, but it does not specify h[ow many]" (gold $12) | multi-session: ≤0.26 for every condition |
| B5 | Date arithmetic is wrong | struct: "It took 30 days for you to receive the new remote shutter release" (gold 5 days) | temporal / multi-session |
| B6 | Over-rich extraction schema returns nothing | v1–v3 smoke: `{"records": []}` for "I decided to focus on collecting vintage cameras" | §2.1 |
| B7 | Lenient scorer false positive | see §5 | scorer |

## 7. Limitations
- 70 answerable and 30 abstention questions; CIs are ±10–12 points. Single run (temperature 0).
- Reduced haystack for every condition except full-S RAG.
- Structured memory here is append-only, built with the P1 extractor (§2.1), and extracts user turns only.
- Deterministic scoring is not validated against human labels yet (§5).
- **Power.** Run on an **8 W USB adapter**: macOS reports "AC Power", but the battery drained from about 37% to 13% during the pilot. Timing is internally consistent within the run (all conditions interleaved per question) but may not match a properly powered machine.
- No claim of equivalence to official LongMemEval results is made or implied.

## Reproduce
```bash
python scripts/p2b_longmemeval.py index  --tag pilot     # --extractor p1 (default)
python scripts/p2b_longmemeval.py answer --tag pilot
python scripts/p2b_analyze.py results/p2b/pilot && python scripts/p2b_paired.py results/p2b/pilot
```
