# P3-C protocol: cache-aware adaptive context selection (fixed resource limits)

Status: approved by research decision D1 (`docs/RESEARCH_DECISIONS.md`). This protocol is frozen before the held-out run; sha256 values are in `datasets/p3c/MANIFEST.json` (key `frozen`), and the held-out runner refuses to start if any frozen file differs.

## Question

For a personal assistant with long-term memory, does a deterministic **cache-aware adaptive controller** answer a realistic multi-turn workload faster than the strongest fixed context strategies, without losing answer quality and without breaking the fixed resource limits?

## Environment

| Item | Value |
|---|---|
| Device | MacBook Air M5, 24 GB |
| Runtime | LM Studio, MLX engine |
| Models | `google/gemma-4-e4b` at 32,768 context, parallel 1 (the only generation model), plus the Nomic embedder for query embeddings |
| Decoding | temperature 0, seed 1234, max_tokens 128, reasoning off |
| Run conditions | `caffeinate -i -s`; existing SafetyGuard and battery policy; power recorded on every request |

## Step 1: calibration fixes (development data only; `experiments/p3c/calib.py`, output `results/p3c/calibration.json`)

| Item | Data | Rule |
|---|---|---|
| Cache capacity per loaded context | New capacity runs at 8K, 16K and 32K: prime A, k equal-size distinct prompts, probe A; max_tokens 128 | RecordLRU budget = median of the exact-match argmax set per context. Check on the P3-R dev R4 traces at 32K |
| Cached-prefix TTFT | P3-R dev R3 + R4. Validated on the capacity runs | Frozen P2-G model plus an additive term for cached requests: d0 + d1·C/1e3 + d2·U/1e3 |
| Memory cost | P3-R held-out R3 measurement (as reported) | Transient = 794 MB + 112 MB per 1K prompt tokens. Retained, not refitted |
| Prompt-length limit | Derived | Largest P (multiple of 500, ≤ 16,000) with 5,000 − 1.25 × transient(P) ≥ 2,600 MB, which gives **10,000 tokens**. Preflight requires ≥ 5,000 MB available |
| Dispatch guard (all strategies) | Available memory read once before each request | available − 1.25 × transient(P) ≥ 2,600 MB. Otherwise the adaptive controller tries smaller candidates; anything still infeasible waits 5 s (up to 3 times), then the turn is skipped and logged |

Live resource readings are *not* controller inputs beyond this coarse guard (P3-R G-R1). The frozen P2-G and P3-R artifacts are read, never modified.

## Workload (`experiments/p3c/prepare.py`)

**Personas.** A persona pools 4 LongMemEval-S users into one person's long-term memory:
- their reduced haystacks (raw rounds, each ≤ 400 tokens);
- their structured memories (≤ 60 per user, P2-B pipeline).

Grouping rule: every session of every member is dated on or before every member's question date, so no memory comes from the future. A persona holds about 20–35K tokens of raw history, well above the prompt cap, so selection is necessary.

**Pools** (disjoint):

| Split | Pool | Personas | Units |
|---|---|---|---|
| Dev | The 100 P3-A held-out users (indexed in P3-A; development only here) | 16 | 8 single + 4 interleaved pairs |
| Held-out | LongMemEval held-out ids used in no earlier phase (270 eligible; preference and abstention excluded); indexed for P3-C | 24 | 12 single + 6 interleaved pairs |

**Turn script** (members A–D ordered by question date):

| Turn | Question | Kind |
|---|---|---|
| 1 | A | first |
| 2 | A | repeat (repeated question) |
| 3 | B | first (topic change) |
| 4 | C | first (topic change) |
| 5 | A | return (returning topic) |
| 6 | D | first |
| 7 | B | return |
| 8 | C | return |
| 9 | D | return |
| 10 | A | return |

- Every turn is graded against its member's gold answer.
- The prompt carries the growing conversation (all earlier questions and the model's own answers).
- Each turn's current date is its question's date.
- First-time questions on a new topic need evidence from long-term memory that is not in the working context.
- **Interleaved units:** two personas alternate turns (P1 Q1 P2 Q2 …, 20 requests). Both share one server cache, as one assistant serving two sessions would.
- **Generation:** realistic multi-token answers (max_tokens 128).

## Strategies (`src/adaptive_memory/policies/context_selection.py`)

Prompt section order is the same for all strategies: instructions | memories | stable excerpts | conversation so far | query excerpts | current date | question.

| Strategy | Content |
|---|---|
| `topk` | Fixed top-k retrieval: query excerpts = the top-10 raw rounds |
| `full` | Fixed full-evidence chronological: memories + all raw rounds in date order. Over the cap, the most recent rounds that fit, chosen once per session (a fixed prefix) |
| `compact` | Structured memories only |
| `hybrid` | Memories + the top-5 raw rounds as query excerpts |
| `stable` | Memories + an append-only working set (each turn appends the query's top-5 rounds not yet in it). It restarts from the top-5 when over the cap |
| `adaptive` | Candidates {topk, hybrid, extend, reset, full}, filtered as below; ties go to more evidence |

The `adaptive` controller:
- keeps only candidates that meet the **evidence requirement** (all of the query's top-5 raw rounds are in the prompt) and the **fixed resource limits**;
- scores each remaining candidate with a **one-step lookahead objective**: predicted TTFT of this turn plus the expected TTFT of the next turn;
  - TTFT comes from the calibrated cache-state estimator (its own replay of what it sent) and the corrected cost model, with an online drift scale on uncached work;
  - the expectation is over "next question reuses evidence already seen" vs "needs new evidence", weighted by the session's observed reuse rate (prior 0.5);
- picks the lowest objective. Retrieval overhead is the same for every candidate, so it is not part of the score.

Inputs available online: the question, its retrieval ranking, the persona's memory, the session's own earlier questions and answers, and the controller's own request history. Items carry no gold labels; ground truth and future requests are never inputs (unit-tested).

**Run order.** Each unit runs every strategy in a seeded random order, each with a fresh nonce (no cross-strategy cache reuse). The model is loaded fresh at the start of a split.

## Metrics

| Group | Measures |
|---|---|
| Quality | Strict accuracy (LongMemEval scorer); normalized accuracy; evidence coverage (share of the asked member's answer rounds present); incorrect abstention |
| Latency | TTFT P50/P95; E2E P50/P95; session latency = Σ(retrieval + selection + E2E) over a persona's 10 turns; retrieval overhead |
| Cache | Server-reported cached-token ratio; estimator exact match (calibrated vs the 1,600 MiB P2-G budget); cost-model MAE (frozen vs corrected); adaptive decision mix |
| Resources | Peak LLM footprint per request; minimum available memory; dispatch-guard waits and skips; SafetyGuard aborts; prompts above the cap |
| Integrity | Items from outside the persona, or dated after the current turn |

## Analysis and gate (`experiments/p3c/analyze.py`, frozen)

**Unit of analysis.** A persona session. Clusters for inference are units: a single persona, or an interleaved pair.

**Primary comparisons:** adaptive vs `full` and adaptive vs `topk`.

| Measure | Statistic | Test |
|---|---|---|
| Session latency | Geometric-mean ratio, with a unit-cluster bootstrap 95% CI (5,000 resamples) | Exact sign-flip on unit means of the log ratio; Holm over the 2 baselines |
| Accuracy | Mean paired difference, with a unit-cluster bootstrap 95% CI | Non-inferiority margin −5 pp |

**Gate** (revised after the dev run, before the freeze; see "Changes after the dev run"):

| Criterion | Met if |
|---|---|
| C1 vs `topk` (quality-matched retrieval) | Latency ratio upper CI < 1 and Holm p < 0.05, **and** accuracy difference lower CI > −0.05 |
| C2 vs `full` (fixed full-evidence chronological) | Accuracy difference lower CI > 0, **and** latency ratio upper CI ≤ 1.10 |
| C3 safety | No SafetyGuard abort, no prompt above the cap, no integrity violation (all strategies) |

Holm is applied over the 2 latency tests.

**Decision rules (exhaustive):**
- C3 fails: **NO-GO**.
- C3 holds, C1 and C2 hold: **GO**.
- C3 holds, exactly one of C1 and C2 holds: **CONDITIONAL GO**.
- C3 holds, neither C1 nor C2 holds: **NO-GO for the adaptive controller**; keep the best fixed strategy.

**Secondary (not gated):**
- adaptive vs `compact`, `hybrid` and `stable`;
- single vs interleaved;
- by turn kind;
- estimator and cost-model accuracy;
- footprint and overhead.

## Changes after the dev run (before the freeze)

The dev run (16 personas, 960 requests, `results/p3c/dev`) was clean: no errors, skips, integrity violations or prompts over the cap. It exposed two problems, and both were fixed before the freeze.

**1. The controller design.** With the per-turn objective (this turn's predicted TTFT only), the controller chose `hybrid` on 158 of 160 turns.
- Building a reusable working set costs slightly more on the turn it is built, so a per-turn minimiser never builds one.
- Its sessions were slower than `stable` and `full`: session latency 25.1 s vs 17.7 s and 16.3 s.
- **Fix:** the one-step lookahead objective above. It was checked once on the dev personas (`results/p3c/dev_v2`, adaptive only; compared with the dev fixed strategies in `results/p3c/dev_v2c`):

| Measure | Result |
|---|---|
| Session latency | 15.9 s |
| Accuracy | 0.431 (`hybrid` 0.438, `full` 0.325, `topk` 0.406) |
| Choices | reset 111, extend 49 |

No other controller parameter was tuned. k, r, the tie rule, the history reserve and drift were fixed before dev (`results/p3c/controller_settings.json`).

**2. The gate.** The draft gate required adaptive to be faster than *both* `full` and `topk` (latency upper CI < 1, Holm p < 0.05), and non-inferior on accuracy to both (−5 pp).
- On dev, `full` is fast *because* it leaves out most of the evidence: coverage 0.36, accuracy 0.325.
- Under that rule, any strategy that drops evidence wins on latency.
- The gate was therefore re-stated as above: faster than the quality-matched retrieval baseline (`topk`), and more accurate than `full` at non-inferior latency.
- The 1.10 latency margin is a conventional non-inferiority margin. On dev it is *not* met (upper CI 1.105).

**Dev outcomes:**

| Gate | Revised controller | Original per-turn controller |
|---|---|---|
| Draft gate | C1 fails (vs `full`: 0.99 [0.91, 1.11]); C2 holds | C1 fails; C2 holds |
| Revised gate | C1 holds (vs `topk` 0.45 [0.43, 0.48]); C2 fails on the latency margin, so CONDITIONAL GO | C1 holds; C2 fails |

The analysis code reports the draft gate alongside the revised one.

**Other dev observations:**
- Cold-prefill TTFT slowed by about 30% under sustained load once the prompt cache was full (capacity runs).
- The cost model's cold MAE stays about 0.55 s; the online drift scale reduces the controller's own prediction error to about 0.11 s.

## Run rules

1. Smoke (2 units × 2 strategies), then the dev run.
2. Fix the analysis and the controller settings on dev (`results/p3c/controller_settings.json`).
3. Freeze the following, recording each sha256 in the manifest:
   - this protocol;
   - the held-out design;
   - the calibration;
   - the controller settings;
   - the analysis code, the runner and the controller code.
4. Index the held-out users.
5. Run held-out once.
6. Keep aborted runs, partial sessions, skipped turns and safety events.
7. Restore LM Studio afterwards to `qwen/qwen3-vl-8b` at 8,192 context, parallel 4.
