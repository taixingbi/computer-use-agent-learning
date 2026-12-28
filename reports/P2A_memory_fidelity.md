# P2-A: Memory extraction fidelity

**Date:** 2026-12-16. All data is synthetic. The LLM is Gemma 4 E4B (MLX 4-bit) in LM Studio, frozen, with `reasoning_effort=none`, temperature 0 and seed 1234. Embeddings come from Nomic v1.5, the vector index is LanceDB, and SQLite is the source of truth. There were no paid APIs and no personal data. Reproduction commands are at the end.

## TL;DR

On the held-out test split of 16 dialogues and 182 questions:

| | M0 existing | M1 atomic | M2 struct+evidence | M3 struct+verify | M4 raw RAG | **M5 struct + raw fallback** |
|---|---|---|---|---|---|---|
| QA accuracy, strict rule (95% CI) | 0.896 (0.87–0.92) | 0.830 (0.78–0.88) | 0.879 (0.84–0.92) | 0.868 (0.84–0.90) | 0.879 (0.86–0.90) | **0.940 (0.91–0.97)** |
| Answerable / abstention accuracy | 0.881 / 1.00 | 0.844 / 0.73 | 0.863 / 1.00 | 0.850 / 1.00 | 0.900 / **0.73** | **0.931** / 1.00 |
| Forget questions answered without leaking | 6/6 | 0/6 | 6/6 | 6/6 | **0/6** | 6/6 |
| Gold-fact recall / precision | **0.901 / 0.891** | 0.875 / 0.825 | 0.885 / 0.842 | 0.875 / 0.854 | n/a | 0.875 / 0.854 |
| Preservation: number / date / entity | **1.00** / 0.56 / **0.96** | 0.94 / 0.81 / 0.85 | 0.94 / **0.91** / 0.90 | 0.88 / **0.91** / 0.88 | n/a | = M3 |
| Stale (superseded) memories still active | **3** | 5 | 10 | 8 | n/a | 8 |
| Raw turns still holding a forgotten value | n/a | n/a | 0 | 0 | **6 of 6** | 0 |
| Ingest: s/turn (median), LLM calls/turn | 3.7, 2.4 | 4.8, 2.6 | 5.9, 2.4 | 5.7, 2.4 | 0.02, 0 | = M3 |
| Answer: context tokens (mean), latency (median s) | 237, 1.11 | 405, 1.26 | 244, 1.15 | 246, 0.95 | 226, 1.17 | 399, 1.29 |

1. **Evidence-preserving memory (M5) is the most accurate method on held-out data.**
   - M5 vs M0: +4.4 points, dialogue-bootstrap 95% CI [+1.1, +7.9], but the exact McNemar test gives p = 0.15 (16 vs 8 discordant questions). The evidence is *suggestive*, not conclusive.
   - M5 vs M3 isolates the raw-evidence fallback: +7.1 points, 13 vs 0 discordant, p < 0.001.
   - M5 vs M4 (raw retrieval alone): +6.0 points, p = 0.052.
   - The fallback fired on 23.6% of questions. It costs about 1.7× context tokens and about +0.2 s median answer latency.
2. **Structured extraction alone (M2/M3) did not beat the existing pipeline on held-out data. This is a negative result.**
   - On dev, M2/M3 led M0 on recall (0.97 vs 0.92). On test they trail M0 (0.875–0.885 vs 0.901), with more stale memories (8–10 vs 3).
   - The one durable gain is **date preservation**: 0.91 vs 0.56, because relative dates are resolved in code.
   - The main regression is a design flaw found on test (§5, F1). It was **not fixed** on test data.
3. **M3's verification step added nothing.** On test it ran 1 repair in 172 turns, and its numbers match M2 within noise.
4. **M4 (raw RAG) cannot forget.**
   - It answered all 6 test forget questions with the forgotten name.
   - All 6 forgotten turns stayed retrievable.
   - Its abstention score fell to 0.73 (16/22). All 6 misses are the forget questions, which count as abstention questions.
   - On dev, M4 got every forget question right, only because the LLM obeyed the "please forget" turn when it was in context. Data from a single small split would have hidden this failure.
5. **Atomic extraction (M1) is worst overall.**
   - It over-fragments facts ("User has a dog (as of …)").
   - It copies decision-time annotations into memory text.
   - It leaks forgotten facts: 6 memories, and 0/6 forget questions answered correctly.

## 1. Datasets and splits

The generator is `src/adaptive_memory/datasets/synth_fidelity.py`. Manifests with sha256 hashes are in `datasets/p2a/MANIFEST.json`.

| Split | Seed | Template | Dialogues | Utterances | Gold facts | Questions |
|---|---|---|---|---|---|---|
| dev | 1000 | A | 8 | 86 | 107 | 91 |
| test (held out) | 9000 | **B: different phrasings** | 16 | 172 | 214 | 182 |

- **Dialogue structure.** Each dialogue has 3 dated sessions. Values (names, cities, employers, pets and so on) are drawn without replacement within a dialogue, from split-specific pools.
- **Fact categories:**
  - atomic;
  - multi: 4 facts in one utterance;
  - absolute date;
  - relative date ("next Thursday", "in 10 days", "this Sunday");
  - numeric;
  - location;
  - negation;
  - preference;
  - conflict: an old value then a new one, e.g. a move;
  - forget: "please forget my therapist", in every third dialogue.
- **Questions.** Questions cover every category. Each dialogue also has an unanswerable "blood type" question (abstention) and a forget question, which is answerable only by abstaining or by not naming the person.
- **The P1 scenarios were not used for tuning.** They were only re-scored (§6).
- **Separation.** All prompt and code changes were made after looking at **dev only**. The test split was run **exactly once**, as `results/p2a/test_final`, after the changes were frozen.

## 2. Methods

| | Extraction | Write | Retrieval at answer time |
|---|---|---|---|
| M0 | P1 pipeline unchanged (fact list, then LLM ADD/UPDATE/DELETE/NOOP decision) | LLM decision text | top-8 memories, 1024-token budget |
| M1 | "Atomic" prompt: one attribute per fact, the LLM resolves dates itself | P1 decision | as M0 |
| M2 | 8-field records: statement, attribute, value, value_type, polarity, *verbatim* time expression, *verbatim* evidence quote, kind. Dates are resolved **in code** (`memory/dates.py`) | P1 decision, but the stored text is the extracted statement (*canonical write*); an evidence link (raw turn id + quote, verified as a substring) | as M0 |
| M3 | M2 plus a deterministic coverage check over numbers, capitalised names, temporal expressions and negation cues in the user message. Missing items trigger one repair call | as M2 | as M0 |
| M4 | none: every raw turn is stored and embedded | n/a | top-8 raw turns, 1024 tokens |
| M5 | = M3 store | = M3 | M3 answer; if it abstains, answer again from top-8 raw turns (deleted turns excluded) |

- **Deletion.** M2, M3 and M5 cascade a DELETE to the memory's raw evidence and to unlinked raw turns that mention the value (`EvidenceLayer.on_delete`). See `reports/P2_deletion_audit.md`.
- **Answer prompts.**
  - M0–M3 use the unchanged P1 `ANSWER_SYSTEM`.
  - M4 and the M5 fallback use the same prompt plus one line: "If two memories conflict, trust the one recorded most recently."
  - The answer prompts were not tuned on dev.

### 2.1 Dev-derived changes (frozen before the test run)

The first dev run (`results/p2a/dev_dev1`) showed four M2/M3 failure modes. They were fixed in code behind `p2_methods.DEV_FIXES`, and each fix has a unit test in `tests/unit/test_p2.py::test_devfix_*`.

1. **Date scan.** The extractor sometimes left `time_expression` null while the statement still said "in 3 weeks". When that happens, the code now resolves the date from the evidence or the statement.
2. **Replace the relative phrase.** "next Tuesday (date: 2026-05-05)" let the answer model echo "next Tuesday". The phrase is now replaced: "on 2026-05-05".
3. **NOOP guard.** The decision LLM sometimes NOOPed a new negated fact ("does not drink soda"). If no candidate memory contains the extracted value, the NOOP is turned into ADD.
4. **Digits kept.** "Anouk is twelve years old" lost the user's "12". Numbers from the verbatim evidence that are missing from the statement are now appended.

| Dev split (8 dialogues, 91 questions) | M2 | M3 | M5 |
|---|---|---|---|
| dev1, before the fixes: QA / recall / precision | 0.901 / 0.969 / 0.951 | 0.923 / 0.969 / 0.951 | 0.934 / 0.969 / 0.951 |
| dev2, after the fixes (`dev_dev2_fixes`) | 0.989 / 1.000 / 1.000 | 0.989 / 1.000 / 1.000 | 0.989 / 1.000 / 1.000 |

The dev2 numbers are **tuned on dev** and must not be read as generalisation. The test split shows how little of the gain carried over (§3). The one remaining dev2 miss is a scorer limitation: the answer "twelve" vs gold "12" (§7).

## 3. Held-out test results (`results/p2a/test_final`)

All methods ran in **one process, interleaved per dialogue**, so latency comparisons *within* this run are fair. Run details:
- Power: AC, but the adapter supplies only 8 W (see Limitations). Battery went from 66% to 36% over the run.
- No thermal warnings.
- Wall time: 1.74 h.

| Category recall (gold facts) | M0 | M1 | M2 | M3 |
|---|---|---|---|---|
| atomic | 1.00 | 0.69 | 1.00 | 1.00 |
| multi (4 facts per utterance) | 1.00 | 0.97 | 0.88 | 0.89 |
| date | 1.00 | 1.00 | 1.00 | 1.00 |
| **relative date** | **0.13** | 0.63 | **0.81** | **0.81** |
| numeric | 1.00 | 0.94 | 0.94 | 0.88 |
| **location** | 0.94 | 1.00 | **0.56** | **0.56** |
| negation | 0.88 | 0.56 | 1.00 | 1.00 |
| preference | 1.00 | 1.00 | 1.00 | 1.00 |
| conflict (current value) | 0.88 | 0.81 | 0.81 | 0.69 |

### Paired comparisons (`results/p2a/test_final/paired.json`, 182 paired questions)

| Comparison | Δ accuracy | 95% CI (dialogue bootstrap) | Discordant (A only / B only) | Exact McNemar p |
|---|---|---|---|---|
| M5 − M0 | +0.044 | [+0.011, +0.079] | 16 / 8 | 0.15 |
| M5 − M4 | +0.060 | [+0.028, +0.092] | 19 / 8 | 0.052 |
| M5 − M3 (effect of the fallback) | +0.071 | [+0.043, +0.100] | 13 / 0 | <0.001 |
| M2 − M0 | −0.016 | [−0.055, +0.022] | 15 / 18 | 0.73 |
| M3 − M0 | −0.027 | [−0.060, +0.006] | 15 / 20 | 0.50 |
| M4 − M0 | −0.016 | [−0.054, +0.022] | 5 / 8 | 0.58 |
| M1 − M0 | −0.066 | [−0.125, 0.000] | 12 / 24 | 0.065 |

### Figures
- `results/p2a/test_final/pareto_quality_vs_cost.png`: QA accuracy vs ingest time per turn, and vs answer latency.
- `results/p2a/test_final/fact_preservation.png`: recall, precision, and number/date/entity preservation.
- The same figures exist for both dev runs.

## 4. Original P1 scoring alongside the strict scoring

- **P1 rule.** The rule was kept bit-for-bit as `eval/facts.py::score_answer_p1`.
- **Strict rule.** The P2 rule adds one condition, declared **before** any P2 run: *an abstaining answer to an answerable question is wrong*. The reason is that "I don't know" contains "n't" and so satisfied negation questions under the P1 rule.
- **Both columns are reported in `summary_methods.csv`.** On test, the rules differ only for M0 (0.907 P1 vs 0.896 strict) and M1 (0.868 vs 0.830).

## 5. Failure taxonomy (test split; examples are verbatim from `failure_examples.json` and `raw.jsonl`)

| # | Failure | Methods | Example | Count / effect |
|---|---|---|---|---|
| F1 | **Canonical write drops context on UPDATE.** M2/M3 store the newly extracted statement in place of the LLM's merged text | M2, M3, M5 | "Beatriz is the user's sister" + "Beatriz is based in Bordeaux" → UPDATE → stored as "Beatriz is based in Bordeaux". Then "Where does my sister live?" → "I don't know." | Location recall 0.56 vs 0.94 (M0). It was hidden on dev because template A's phrasing triggered fewer UPDATEs. |
| F2 | **A departure stored as a fact** keeps the old value active | M2, M3 (also M0, less often) | "Update: I've relocated to Wroclaw, left Vancouver behind." → ADD "The user left Vancouver behind." | Stale memories: 10 (M2), 8 (M3), 3 (M0) |
| F3 | **Relative dates stored unresolved** | M0, M4 | M0 memory: "User has a citizenship interview this Sunday." Answer: "This Sunday." | M0 date QA 0.56. The code-side resolver in M2/M3 raises it to 0.91 |
| F4 | **Wrong date arithmetic by the LLM** | M0, M1 | M0: "2026-03-06 is the date of your physio session" (gold 2026-02-21) | Several cases; the dates M2/M3 resolve in code had none |
| F5 | **Forgotten content is still retrievable** | M4, M1 | M4: "What is my therapist's name?" → "Dr. Mateo" (forgotten). M1 kept "User sees Dr. Mateo for therapy" | M4 0/6, M1 0/6 |
| F6 | **The answer model fails to infer from a correct memory** | all | A store with "The user moved from Cusco to Gdansk", asked "Which city do I live in now?" → "I don't know." | Conflict QA 0.69–0.88 |
| F7 | **Over-fragmentation and annotation copying** | M1 | "User has an employer (as of 2026-05-01). (recorded 2026-05-01, event 2026-05-01) (recorded …)" | M1 precision 0.83 |
| F8 | **Fallback answer echoes a relative phrase** | M5 | M5 fallback over raw turns → "next Thursday." | 2 of the remaining M5 date misses |
| F9 | **Scorer false negative** (scorer, not model) | all | "Anouk is twelve years old." vs gold "12" | 1 dev question per method; criteria not changed |

### Proposed fixes for P3 (not applied, because applying them would mean tuning on test)
- **F1:** apply the canonical write only on ADD. On UPDATE, merge the old and new statements in code.
- **F2:** add a `departure` kind, or attribute-level supersession.
- **F6:** use a slot-based answer context ("current home_city = Gdansk").
- These need a **fresh** synthetic split (seed ≠ 1000/9000, new template C) before any claim.

## 6. P1 scenarios under strict scoring (`results/p2a/p1_rescore_*`)

- **Method.** 39 gold atomic facts were written *after* P1 for the 20 P1 scenarios (`datasets/p1_gold_facts.json`), and the stored P1 run1 outputs were re-scored read-only. P1 artifacts were not modified.
- **Original P1 scores:** operation 0.973, state 0.95, answer 0.909.
- **Strict scores:**
  - fact recall 0.848 (28/33 current facts) and precision 0.92;
  - 0 stale memories and 0 leaks;
  - answer accuracy under the strict rule 0.909.
- **Missed facts:** the s04 birthday, the s10 "2pm", the s11 date, the s14 "October", and the s17 "beach".
- **Reading.** P1's operation and state accuracy overstated extraction fidelity: 5 of 33 facts were never stored. Every miss is a date, time or detail lost by paraphrase.

## 7. Limitations
- **Small synthetic test.** 16 dialogues and 182 questions; CIs are wide, and only M5 vs M3 is significant under McNemar. Synthetic templates are not real conversations: P2-B shows real passing mentions behave very differently.
- **String-match scoring.** Matching gold value variants catches exact values but rejects paraphrases ("twelve" vs "12") and accepts any answer that contains the value. It is deterministic; no LLM judge was used in P2-A.
- **One run per method; no seed repeats.** At temperature 0 with seed 1234 the outputs are near-deterministic, but not guaranteed to be.
- **Underpowered charger.** Latencies were measured on an 8 W adapter (the battery discharged under load). Cross-run latency is not comparable: dev2 ran about 1.6× (ingest) to 2× (answers) slower than dev1, with no thermal warning. Only within-run comparisons are used above.
- **Mid-run field addition.** `raw_forgotten_retained` was added to the runner after `dev_dev1` started. For that run it was computed post hoc from the saved stores (`raw_forgotten_retained_posthoc.json`, read-only).
- **Not a reproduction.** None of M0–M5 reproduces Mem0 or MemCon; they are "inspired by".

## Reproduce
```bash
PYTHONPATH=src python -m adaptive_memory.datasets.synth_fidelity        # regenerate the splits (verified byte-identical)
python scripts/p2a_fidelity.py --split dev  --tag dev1 --no-dev-fixes  # dev1 (before the fixes)
python scripts/p2a_fidelity.py --split dev  --tag dev2_fixes --methods M2,M3,M5
python scripts/p2a_fidelity.py --split test --tag final                # run once
python scripts/p2a_analyze.py results/p2a/test_final && python scripts/p2a_paired.py results/p2a/test_final
python scripts/p2a_posthoc_retained.py results/p2a/dev_dev1 dev
python scripts/p2a_rescore_p1.py
```
