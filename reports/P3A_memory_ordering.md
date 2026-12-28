# P3-A: Memory ordering, answer quality and session latency

**Status:** complete. The held-out run was executed once under the protocol frozen in commit e5ea984
(`docs/P3A_PROTOCOL.md`, analysis code `experiments/p3a_ordering/analyze.py`, protocol sha256 in
`datasets/p3a/MANIFEST.json`). Nothing was changed after the held-out data were seen.

## Summary

| Gate | Question | Answer |
|---|---|---|
| G1 | Does evidence ordering affect correctness? | **Not detected.** No Holm-adjusted p < 0.05 against `chron` in either regime; Cochran's Q p = 0.20 (`retrieved`) and p = 0.54 (`full`) |
| G2 | Do fixed orderings cut session latency? | **Yes.** In the `full` regime: `chron` −12.2 s per 3-query session (−58%), `stable` −12.0 s (−57%), both CIs well below 0. In the `retrieved` regime: −1.0 s (−9%) and −1.1 s (−10%) |

- **Quality vs `rel`.** The fixed orderings show no significant loss against relevance ordering; they are numerically
  slightly higher. "No meaningful loss" (lower bootstrap bound > −5 pp) is shown for `chron` and `stable` in both regimes.
- **Recommendation:**
  - P3-C (cache-aware context selection) is justified.
  - P3-B (representation selection) is not justified by P3-A as designed; narrow it first (see the last section).

## 1. Setup (as frozen)

| Item | Value |
|---|---|
| Hardware | MacBook Air M5, 24 GB (fanless) |
| Runtime | LM Studio 0.4.31, MLX engine 1.16.0 |
| Generator | Gemma 4 E4B, context 32,768, parallel 1, temperature 0, seed 1234, max_tokens 128, reasoning off |
| Embedder | nomic-embed-text v1.5 |
| Models loaded | Only these two |
| Data | 100 held-out LongMemEval-S users with reduced haystacks (answer sessions + 2 distractors); 20 per type; never used before; no abstention questions |
| Session | 3 queries against one user's memory: the user's graded question + 2 ungraded probe questions from other users. The graded question's position rotates over 0/1/2 |
| Conditions | 2 regimes (`retrieved`: top-10 raw rounds; `full`: all raw rounds) × 5 orderings (`rel`, `chron`, `stable`, `spds`, `rev`) |
| Design | Every user in every condition, so all comparisons are paired. Condition order is rotated over blocks of 10 users |
| Requests | 3,000, single user message |
| Cache metric | `cached_tokens` / `uncached_tokens` read from the LM Studio server log, not estimated |
| Run time | 09:10–12:58 MST, 2026-12-17; indexing 08:19–09:09 |

The only thing that changes between orderings within a regime is the order of the same memories and the same raw rounds.
The prompt token count was identical across the 5 orderings for every query: 4,010 mean in `retrieved`, 7,905 mean in `full`.

### Run integrity

| Check | Result |
|---|---|
| Requests completed / errors | 3,000 / 0 |
| Local vs server prompt-token count | 3,000 / 3,000 match |
| Requests aligned to a server-log cache record | 3,000 / 3,000 (offset +2.0 h) |
| Truncated answers (`finish_reason = length`) | 4 of 3,000, all graded; kept and scored as produced |
| Power | AC on all 3,000 requests; battery 100%; Low Power Mode off; no pauses or checkpoints |
| Memory pressure | Normal on 2,960 requests; one transient WARN sample; 39 requests too short to be sampled. No guard aborts. Swap 1.40–1.42 GB, unchanged from start; minimum available memory 3.3 GB |
| P2-G frozen cache-state estimator (budget 1,600 MiB), replayed | 0.9997 exact (2,999 / 3,000) |

Because every request ran on AC, there is no AC/battery comparison. The power-stratified latency results equal the pooled ones.

## 2. Answer quality (primary: strict accuracy, n = 100 paired questions per regime)

| Ordering | `retrieved` strict | `retrieved` normalized | `retrieved` wrong abstention | `full` strict | `full` normalized | `full` wrong abstention |
|---|---|---|---|---|---|---|
| `rel` | 0.42 | 0.46 | 0.12 | 0.43 | 0.45 | 0.13 |
| `chron` (ref) | **0.48** | 0.53 | 0.11 | **0.46** | 0.50 | 0.11 |
| `stable` | 0.44 | 0.46 | 0.14 | 0.45 | 0.48 | 0.09 |
| `spds` | 0.44 | 0.47 | 0.13 | 0.44 | 0.46 | 0.13 |
| `rev` | 0.45 | 0.48 | 0.13 | 0.46 | 0.50 | 0.13 |

### Paired tests against `chron`

Exact McNemar, Holm-adjusted over 4 comparisons per regime; question-level bootstrap 95% CI.

| Regime | Ordering | Diff | 95% CI | Discordant (this / chron) | p exact | p Holm |
|---|---|---|---|---|---|---|
| retrieved | `rel` | −0.06 | [−0.12, −0.01] | 1 / 7 | 0.070 | 0.28 |
| retrieved | `stable` | −0.04 | [−0.08, −0.01] | 0 / 4 | 0.125 | 0.38 |
| retrieved | `spds` | −0.04 | [−0.10, +0.01] | 2 / 6 | 0.29 | 0.58 |
| retrieved | `rev` | −0.03 | [−0.08, +0.01] | 1 / 4 | 0.38 | 0.58 |
| full | `rel` | −0.03 | [−0.08, +0.01] | 1 / 4 | 0.38 | 1.00 |
| full | `stable` | −0.01 | [−0.04, +0.02] | 1 / 2 | 1.00 | 1.00 |
| full | `spds` | −0.02 | [−0.07, +0.03] | 2 / 4 | 0.69 | 1.00 |
| full | `rev` | 0.00 | [−0.04, +0.04] | 2 / 2 | 1.00 | 1.00 |

**G1 is not met.** The pre-registered test is the Holm-adjusted McNemar, and it rejects nothing.

- **Bootstrap and exact test disagree.** For `retrieved`: `rel` and `stable` the percentile bootstrap CI excludes 0 while the exact test does not.
  - With only 8 and 4 discordant pairs, the percentile bootstrap is anti-conservative.
  - The exact test is the frozen criterion. We report the disagreement rather than resolve it in favour of either.
- **Read as a direction, not a finding:** `chron` was the best or tied-best ordering in both regimes, and `rel` was the worst or tied-worst. `rel` is the order a relevance-ranked retrieval pipeline produces by default.
- **Most questions do not depend on order at all.** The model gave byte-identical answers under all 5 orderings for 32 of 100 questions (`retrieved`) and 29 of 100 (`full`).

### Paired tests against `rel` (the P3-C criterion)

| Regime | Ordering | Diff vs `rel` | 95% CI | p Holm | No meaningful loss (CI lower > −0.05) |
|---|---|---|---|---|---|
| retrieved | `chron` | +0.06 | [+0.01, +0.12] | 0.28 | yes |
| retrieved | `stable` | +0.02 | [−0.03, +0.08] | 1.00 | yes |
| retrieved | `spds` | +0.02 | [−0.02, +0.06] | 1.00 | yes |
| retrieved | `rev` | +0.03 | [−0.02, +0.08] | 1.00 | yes |
| full | `chron` | +0.03 | [−0.01, +0.08] | 1.00 | yes |
| full | `stable` | +0.02 | [−0.02, +0.06] | 1.00 | yes |
| full | `spds` | +0.01 | [−0.03, +0.05] | 1.00 | yes |
| full | `rev` | +0.03 | [−0.01, +0.08] | 1.00 | yes |

The cache-friendly orderings (`chron`, `stable`) show no significant loss against `rel` (Holm p ≥ 0.28). The lower CI bounds
are −0.03 or better, inside the pre-stated ±5 pp margin. With n = 100 this margin is the resolution the study has. A loss
of under 3 pp cannot be excluded.

### Evidence coverage and position

- **Coverage is the same for every ordering by construction:** the answer-round coverage is 0.957 in `retrieved` and 1.00 in `full`.
  - In `retrieved`, every graded context contained at least one answer-bearing round (500 / 500).
- **Position sensitivity** (all orderings pooled; position = relative position of the first answer-bearing round in the raw block):

| Third | `retrieved` n | `retrieved` strict | `full` n | `full` strict |
|---|---|---|---|---|
| Early | 279 | 0.40 | 300 | 0.43 |
| Middle | 105 | 0.45 | 71 | 0.37 |
| Late (nearest the question) | 116 | 0.55 | 129 | 0.54 |

Evidence placed late, nearest the question, was associated with higher accuracy. This is consistent with a recency effect
and with `rel` (strongest evidence first, i.e. furthest from the question) scoring lowest. It is **confounded**:
- position is determined by the ordering, and orderings differ in other ways;
- question types differ in how many answer rounds they have and where they fall.

This is descriptive only; no test was pre-registered for it.

## 3. Latency and runtime cache

### Session latency

Mean over 100 users of the summed wall time for 3 queries (embed + prompt build + end-to-end generation):

| Ordering | `retrieved` session (s) | vs `rel` (95% CI) | `full` session (s) | vs `rel` (95% CI) |
|---|---|---|---|---|
| `rel` | 11.11 | — | 21.01 | — |
| `chron` | 10.14 | **−0.97 [−1.28, −0.69]** (−8.8%) | 8.79 | **−12.21 [−13.20, −11.29]** (−58.1%) |
| `stable` | 9.97 | **−1.15 [−1.43, −0.88]** (−10.3%) | 8.97 | **−12.03 [−13.04, −11.07]** (−57.3%) |
| `spds` | 10.74 | −0.38 [−0.55, −0.21] (−3.4%) | 20.67 | −0.33 [−0.45, −0.22] (−1.6%) |
| `rev` | 11.25 | +0.14 [−0.03, +0.31] | 21.07 | +0.07 [−0.05, +0.19] |

**G2 is met.**

### Per-request latency and cached tokens (server log)

| Regime | Ordering | TTFT P50 / P95 (s) | E2E P50 / P95 (s) | Cached tokens, mean / request | Uncached, mean | Cached fraction on follow-up queries |
|---|---|---|---|---|---|---|
| retrieved | `rel` | 3.51 / 4.18 | 3.60 / 4.84 | 8 | 4,002 | 0.003 |
| retrieved | `chron` | 3.28 / 3.97 | 3.40 / 4.59 | 456 | 3,554 | 0.17 |
| retrieved | `stable` | 3.24 / 3.99 | 3.33 / 4.59 | 519 | 3,491 | 0.20 |
| retrieved | `spds` | 3.37 / 4.01 | 3.49 / 4.94 | 199 | 3,811 | 0.07 |
| retrieved | `rev` | 3.59 / 4.19 | 3.69 / 4.79 | 9 | 4,001 | 0.004 |
| full | `rel` | 6.53 / 10.74 | 6.72 / 12.67 | 8 | 7,897 | 0.002 |
| full | `chron` | 0.55 / 8.67 | 0.71 / 9.44 | 5,164 | 2,740 | **0.98** |
| full | `stable` | 0.55 / 8.77 | 0.69 / 9.47 | 5,164 | 2,740 | **0.98** |
| full | `spds` | 6.43 / 10.80 | 6.57 / 11.80 | 196 | 7,708 | 0.04 |
| full | `rev` | 6.59 / 10.80 | 6.78 / 11.94 | 15 | 7,890 | 0.005 |

**What the numbers show:**
- **Gains come from the 2 follow-up queries.** In `full`: `chron`, the first query of each session is cold (median TTFT 6.7 s, n = 100). The 2 follow-ups restore about 98% of the prompt (median TTFT 0.48 s, n = 200).
  - Relevance-ordered prompts are rebuilt every query, so they are almost never reused.
  - P95 reflects the cold first query in every condition.
- **Small gain in `retrieved`.** The top-10 set itself changes with the query, so even a fixed order shares only the memory block plus whatever leading raw rounds the queries have in common.
- **`spds` saves little in this workload.** Its stable part is only the memory block (mean 272 tokens, about 10 memories per user), roughly one 256-token chunk.
  - Stable-prefix / dynamic-suffix is only worth its complexity when the stable block is large relative to the dynamic one.
- **The decisive variable is prefix stability, not how relevance-shaped the order is.** Reversing relevance order (`rev`) costs the same as `rel`.
- **TTFT here is client-observed streaming time**, which includes the output holdback found in P2-C. Session and E2E latency are the primary latency measures.

## 4. Exploratory (not gated)

### Regime comparison

| | `retrieved` | `full` |
|---|---|---|
| Strict, pooled over orderings | 0.446 | 0.448 |
| Paired full − retrieved, per ordering | within [−0.02, +0.01]; every CI includes 0 | |
| Session latency, fastest condition | `stable` 9.97 s | `chron` 8.79 s |

- **In this workload, `full` + fixed order was both the fastest condition and as accurate as any `retrieved` condition.** This holds because:
  - the reduced haystacks are small (about 20 raw rounds, 7.9K tokens);
  - retrieval already covered the answer almost always.
- **It does not transfer to full-size histories.** The original LongMemEval-S haystacks have 240–270 rounds per user (well over 100K tokens), so the `full` regime is not feasible there.

### By question type

Strict accuracy, orderings `rel` / `chron` / `stable` / `spds` / `rev`, n = 20 each:

| Type | `retrieved` | `full` |
|---|---|---|
| knowledge-update | .55 / .70 / .55 / .60 / .65 | .60 / .65 / .65 / .65 / .65 |
| multi-session | .10 / .10 / .05 / .10 / .10 | .10 / .10 / .05 / .05 / .10 |
| single-session-assistant | .50 / .50 / .50 / .50 / .50 | .50 / .50 / .50 / .50 / .50 |
| single-session-user | .75 / .85 / .85 / .80 / .80 | .75 / .85 / .85 / .80 / .85 |
| temporal-reasoning | .20 / .25 / .25 / .20 / .20 | .20 / .20 / .20 / .20 / .20 |

- **The order differences sit in knowledge-update and single-session-user.** In knowledge-update, chronological order puts the newer fact later.
- **The reader is the limit on multi-session aggregation and temporal reasoning,** at 5–25% whatever the order or evidence set.

## 5. Development run (for reference, not evidence)

The development run had 20 P2-B pilot users × 10 conditions = 600 requests, all on AC. It was used to fix the analysis, not to choose a winner.
- **Session latency:** the same pattern as held-out. In `full`, `chron` −11.5 s [−12.6, −10.6] vs `rel`. In `retrieved`, `chron` −0.96 s.
- **Accuracy:** underpowered, with 11 answerable and 9 abstention questions; Cochran p = 0.41.

The smoke run (60 requests) was mixed battery/AC and is a pipeline check only.

## 6. Negative findings and limitations

1. **No ordering effect on correctness was detected (G1 negative).** The study detects differences of roughly 6–8 pp or more at n = 100.
   - Smaller effects, including the consistent `rel` < `chron` direction, remain possible.
   - There is a bootstrap/exact-test disagreement for `retrieved`: `rel`/`stable` vs `chron` (section 2).
2. **`spds` gave little benefit** (−2 to −3%) because structured memories are short. This is a negative result for the stable-prefix / dynamic-suffix layout at this memory size.
3. **No abstention questions in held-out.** Correct abstention could not be evaluated, and wrong-abstention rates (9–14%) are reported instead.
4. **Probe questions are ungraded.** They only shape the cache. Accuracy rests on 1 graded query per user per condition.
5. **Reduced haystacks.** The evidence pools are small, so the `full` regime and the retrieval coverage (0.96) are easier than in real long-term use.
6. **One reader** (Gemma 4 E4B) and one device. P2-D showed reader choice moves accuracy by 11–17 pp, so order sensitivity may differ for other readers.
7. **3-query sessions.** Gains grow with session length and shrink if other prompts evict the cache between queries. Neither was varied.
8. **All AC.** Battery-power latency was not measured in the held-out run, so no power-source comparison is possible from P3-A.
9. **Truncation.** 4 answers hit the 128-token limit; they were scored as produced.
10. **TTFT includes the output holdback** (P2-C).

## 7. Gate decision and recommendations

**P3-C (cache-aware context selection): justified.** Both pre-registered conditions hold:
- G2 is met, with a 58% session-latency saving at about 8K-token prompts;
- the fixed orderings show no significant accuracy loss vs `rel` (Holm p ≥ 0.28), and no meaningful loss at the ±5 pp margin is shown.

Scope it around what P3-A found:
- prefix stability is the lever;
- the benefit scales with how much of the prompt is query-independent;
- the cold first query is unchanged.

P3-C should use the frozen P2-G estimator (0.9997 exact here) and cost model to decide when keeping a stable superset beats a smaller dynamic top-k. In this workload it did: `full`+`chron` was faster than `retrieved`+`rel` at equal accuracy. Long cold prefill remains the known cost-model weakness.

**P3-B (representation selection): not justified by P3-A as designed; narrow it before running it.**
- **P2-B and P2-D:** structured + raw fallback ≈ raw RAG; structured-only is clearly worse.
- **P3-A:** evidence set (`retrieved` vs `full`) made no difference, because the answer was almost always present.
- **Where the failures are:** multi-session (5–10%) and temporal reasoning (20–25%), which are reader limits rather than representation or retrieval limits.

Two ways to go on:
- a narrower P3-B that targets aggregation and temporal questions (dated or pre-aggregated structured memories as a third representation);
- go straight to P3-R/P3-C, with structured + fallback as the default representation.

**Default order:** use `chron` as the default fixed order. It was the best or tied-best for quality in both regimes, it is natural for knowledge updates, and it is cache-equivalent to `stable` as long as new memories are only appended.
- Appending at the end of a chronological block keeps the earlier prefix valid.
- `stable` (hash) order would place a new memory anywhere and invalidate everything after it.
- This is a design inference to verify in P3-E, not a P3-A measurement.

Mac mini evaluation remains deferred. P3-R (resource-aware) is queued after this gate, as recorded in `docs/EXPERIMENT_PLAN.md`; nothing from it was run here.

## Artifacts

| Path | Content |
|---|---|
| `docs/P3A_PROTOCOL.md` | Frozen protocol and gates |
| `datasets/p3a/` | Protocols and manifest (unchanged) |
| `experiments/p3a_ordering/` | `freeze.py`, `run.py`, `analyze.py`, `run_heldout_chain.sh` |
| `results/p3a/heldout/raw_heldout.jsonl`, `annotated_heldout.jsonl` | 3,000 rows with server-log cache counts and power/resource covariates |
| `results/p3a/heldout/status.json`, `alignment_heldout.json`, `preflight_*.json` | Run state and log alignment |
| `results/p3a/analysis_heldout.json` | Output of the frozen analysis |
| `results/p3a/heldout_build/` | Held-out indexing logs and power log |

LM Studio was restored afterwards to `qwen/qwen3-vl-8b`, context 8192, parallel 4.
