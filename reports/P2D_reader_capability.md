# P2-D: Reader capability on the LongMemEval pilot (Gemma 4 E4B vs Qwen3-VL-8B)

**Question.** Why does the LongMemEval pilot score low (P2-B oracle strict accuracy 0.40)? Is the cause reader capability, prompt construction, evidence formatting, or scoring?

**Short answer.** Mainly reader capability, then evidence formatting. Scoring plays a smaller part, and prompt wording does not help.

- **Reader capability.** On identical oracle evidence and the identical prompt, Qwen3-VL-8B answers 0.571 of answerable questions against Gemma's 0.400: +0.17, discordant 12/0, exact McNemar p = 0.0005. The gain is largest on multi-session aggregation (8/19 vs 2/19).
- **Evidence formatting.** Giving only the answer-bearing turns (about 240 tokens instead of 6.4K) raises Gemma to 0.486 and cuts its incorrect abstentions from 31% to 6%.
- **Prompt wording.** A prompt that encourages answering *hurts* Gemma (0.186, p = 0.001), and its effect on Qwen is not significant (+0.04, p = 0.45).
- **Scoring.** The strict scorer misses some correct answers (lenient minus strict is 0.07–0.14). The blinded human-annotation file is ready but unlabelled, so the size of the scoring error is not established.

**Claim discipline.** These are local strict / normalized / lenient string scores, **not** official LongMemEval (GPT-4-judge) scores. No human labels were fabricated. n = 70 answerable plus 30 abstention questions, from the frozen 100-question pilot. The results are exploratory.

## Setup

| Item | Value |
|---|---|
| Questions | P2-B pilot: 100 questions from `datasets/longmemeval/pilot_ids.json` (70 answerable, 30 abstention) |
| Evidence | LongMemEval oracle sessions in date order, cut at 14K Gemma tokens. 0 truncations in base |
| Conditions | **base**: exactly the P2-B oracle prompt and format (system rule "reply exactly: I don't know"), max 128 tokens. **encourage**: system prompt that asks for a best answer when the evidence supports one, max 256 tokens. **turns**: only the `has_answer` turns, with session dates |
| Readers | google/gemma-4-e4b (MLX 4-bit) and qwen/qwen3-vl-8b (MLX 4-bit), each loaded alone with `-c 32768 --parallel 1`. Temperature 0, seed 1234, `reasoning_effort: none`. The Nomic embedder is the only other model |
| Device | MacBook Air M5, 24 GB, AC (100 W). Memory pressure stayed at level 1 throughout; 0 safety aborts; runs under `caffeinate -i -s` |
| Reproducibility | Gemma base vs the P2-B oracle run: 91/100 identical answers, 100/100 identical strict scores |
| Statistics | paired exact McNemar on the same questions; 95% bootstrap CIs over questions |

## Oracle results (answerable n = 70; abstention n = 30)

| Reader | Condition | Strict (95% CI) | Normalized | Lenient | Incorrect abstention | Correct abstention | Median TTFT (s) | Median E2E (s) | Median prompt tokens |
|---|---|---|---|---|---|---|---|---|---|
| Gemma 4 E4B | base | 0.400 [0.29, 0.51] | 0.386 | 0.471 | 0.314 | 1.000 | 4.65 | 4.92 | 6,362 |
| Gemma 4 E4B | encourage | 0.186 [0.10, 0.29] | 0.214 | 0.229 | 0.529 | 0.933 | 4.63 | 5.43 | 6,401 |
| Gemma 4 E4B | turns | 0.486 [0.37, 0.60] | 0.500 | 0.629 | 0.057 | 0.967 | 0.40 | 0.70 | 238 |
| Qwen3-VL-8B | base | **0.571** [0.46, 0.69] | 0.586 | 0.657 | 0.200 | 0.900 | 13.41 | 13.54 | 6,121 |
| Qwen3-VL-8B | encourage | 0.614 [0.50, 0.73] | 0.643 | 0.714 | 0.100 | 0.833 | 13.47 | 13.79 | 6,160 |
| Qwen3-VL-8B | turns | 0.614 [0.50, 0.73] | 0.671 | 0.757 | 0.100 | 0.967 | 0.58 | 0.61 | 232 |

Notes on the table:

- **Prompt tokens** are counted by each model's own tokenizer, so Qwen's count differs from Gemma's for the same text.
- **TTFT** is client-observed streaming TTFT. It includes the output-dependent server holdback found in P2-C §5, so it overstates true first-token latency for short answers by up to about 0.4 s.
- **E2E** is not affected by holdback. It is the primary latency figure here.
- **Decode** speed (median TPOT, outputs ≥ 8 tokens) was 31–44 ms for both readers; see `summary.csv`.

### Paired comparisons (strict, answerable)

| Comparison | Difference | Discordant (a only / b only) | p |
|---|---|---|---|
| Qwen base − Gemma base | **+0.171** | 12 / 0 | 0.0005 |
| Qwen turns − Gemma turns | +0.129 | 11 / 2 | 0.023 |
| Qwen encourage − Gemma encourage | +0.429 | 30 / 0 | <0.001 |
| Gemma encourage − Gemma base | **−0.214** | 3 / 18 | 0.001 |
| Gemma turns − Gemma base | +0.086 | 7 / 1 | 0.070 (normalized: +0.114, p = 0.021) |
| Qwen encourage − Qwen base | +0.043 | 5 / 2 | 0.45 |
| Qwen turns − Qwen base | +0.043 | 8 / 5 | 0.58 |

### By question type (strict correct / n, base and turns)

| Type | Gemma base | Gemma turns | Qwen base | Qwen turns |
|---|---|---|---|---|
| multi-session | 2/19 (10 abstained) | 3/19 | 8/19 (5 abstained) | **11/19** |
| temporal-reasoning | 5/20 (10 abstained) | 9/20 | 7/20 (8 abstained) | 10/20 |
| knowledge-update | 6/12 | 7/12 | 8/12 | 7/12 |
| single-session (user + assistant) | 15/19 | 15/19 | 18/19 | 16/19 |

### Representative oracle failures (Gemma base; full lists in `answers_*.jsonl`)

- **Aggregation abstention (multi-session).** "How much did I spend on each coffee mug?" Gold: $12. Gemma: "The context does not state…". The information is spread across sessions.
- **Aggregation error.** Gold $140 (car cover plus spray). Gemma quoted the parts and did not add them up. A goals-plus-assists question: Gemma listed 3 goals and 2 assists, gold 5.
- **Knowledge update: stale value chosen.** Gold "6:00 pm". Gemma answered "7:00 pm", the earlier value. Gold 38 coins, Gemma 37.
- **Temporal ordering.** Gemma picked the wrong first event (e.g. "The Crown" vs "Game of Thrones"), or abstained when both dates were present.
- **Scorer false negatives.** "You went with your parents…" (gold "my parents") and "1:10 ratio" phrasings fail strict matching but pass lenient. Lenient matching also accepts some wrong answers, which is why the human labels are needed.
- **Qwen's own failure mode.** Qwen answers some unanswerable questions ("Harvard University", "14 years", "5 tomato plants"), so its correct-abstention rate is 0.90 against Gemma's 1.00.

## Extension: Raw RAG and Structured + Raw Fallback with Qwen

The oracle gain was meaningful, so the same P2-B pilot index, retrieval and prompts (`--index-from pilot`) were re-answered with Qwen. Only the reader changed. Results are in `results/p2b/pilot_qwen/` and `results/p2d/pilot/extension_rag_struct.json`.

| Condition | Gemma strict | Qwen strict | Qwen only / Gemma only | p | Correct abstention (G / Q) | Median E2E (G / Q, s) |
|---|---|---|---|---|---|---|
| Raw RAG | 0.414 | 0.529 | 11 / 3 | 0.057 | 0.97 / 0.90 | 3.50 / 9.48 |
| Structured | 0.300 | 0.329 | 6 / 4 | 0.75 | 0.97 / 0.87 | 0.59 / 0.75 |
| Structured + Raw Fallback | 0.457 | 0.543 | 10 / 4 | 0.18 | 0.93 / 0.80 | 3.52 / 6.91 * |
| Oracle (P2-D base) | 0.400 | 0.571 | 12 / 0 | 0.0005 | 1.00 / 0.90 | 4.97 / 13.58 |

\* Struct + fallback E2E includes both requests when the fallback fires. The fallback rate was 0.56 for Gemma and 0.52 for Qwen.

**Interpretation.**

- The stronger reader helps most when its context holds whole raw sessions (oracle, RAG).
- It does **not** help structured memory (+0.03, n.s.). There, the bottleneck is what the extracted memories contain, not the reader. Struct recall was diagnosed in P2-B, where the P1 extractor misses event details.
- Struct + fallback with Qwen (0.543) roughly matches Qwen RAG (0.529). As with Gemma, the fallback rescues recall at a latency cost.

## Cost of the stronger reader (same device)

- **Prefill.** Qwen is about 2.7–2.9× slower than Gemma on 6K-token contexts: median E2E 13.5 s vs 4.9 s on oracle evidence, 9.5 s vs 3.5 s on RAG. On short structured contexts the gap shrinks to 0.75 s vs 0.59 s.
- **Memory.** Qwen is 5.78 GB loaded vs 6.86 GB for Gemma. Pressure stayed at level 1 for both. (Gemma at 32K context showed idle WARN-level pressure earlier in P2, recorded in safety events; Qwen did not in this run.)
- **Answer vs abstention trade-off.** Qwen answers more, which also means it answers some unanswerable questions.

## Conclusions for the P2 gate

1. Low LongMemEval accuracy is mostly a **reader capability** limit on multi-session aggregation and temporal reasoning. **Evidence volume and formatting** is second: concise answer-bearing turns help both readers, and Gemma most. Encouraging prompts do not fix it and harm Gemma's abstention calibration. Scoring adds noise of roughly 0.07–0.14, pending human labels.
2. Reader choice is a real **quality–latency axis** for P3 on this device: Qwen gains about +0.11 to +0.17 on raw-evidence conditions at about 2.7× the prefill cost. That suits a hardware-aware selector, but only once P2-F shows how the trade-off moves across devices.
3. Structured memory's weakness is **upstream of the reader** (extraction recall). A better reader does not fix it.

## Artifacts

- `results/p2d/pilot/`: `answers_{google_gemma-4-e4b,qwen_qwen3-vl-8b}.jsonl`, meta, `summary.{json,csv}`, `paired.json`, `pareto_reader.png`, `extension_rag_struct.json`
- **Human annotation:** `annotation_blinded.csv` (600 rows, shuffled with seed 4242; model and condition hidden; label columns empty) and `annotation_key.csv`, kept separate. No labels have been entered.
- Smoke runs: `results/p2d/smoke/`, `results/p2b/pilot_qwen_smoke/`; consoles `results/p2d/console_{gemma,qwen}.log`, `results/p2b/console_pilot_qwen.log`
- Code: `scripts/p2d_reader.py`, `scripts/p2d_analyze.py`, `scripts/p2b_longmemeval.py --model --index-from`
