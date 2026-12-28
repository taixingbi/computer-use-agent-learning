# P3-K4 / P3-K5 — Memory and Document Integration (development)

Status: **development results only.** No SciFact test queries and no held-out synthetic pool were used.
All conversations and documents are synthetic. Model: Gemma 4 E4B (LM Studio, MLX), 32K context, parallel 1,
temperature 0, 128 max output tokens. Embeddings: Nomic v1.5 (`search_query:` / `search_document:` prefixes).
Document backend: FAISS Flat (K3 selection: dense). Raw data: `results/p3k/k4_dev/`, `results/p3k/k5_dev/`,
`results/p3k/k4_docquery/`; analysis: `analysis.json` in each directory; runner `experiments/p3k/k45.py`,
analysis `experiments/p3k/analyze_k45.py`.

Statistics: the user is the unit (8 dev users). Paired differences are per user, with 5,000-resample bootstrap 95% CIs
and an exact sign-flip p-value (2^8 assignments, so the smallest possible p is 0.0078). Holm correction is applied within each family. Latency figures are ratios of geometric means.
With n = 8, the CIs are wide and the p-values coarse, so the results are directional.

## 1. Summary

* **The plain document query fails on combined questions.** Retrieving documents with the bare question gave
  0.06 accuracy on memory+document (MD) questions, because the question rarely names the document the memory points to.
  A two-stage query (the question plus the top 3 memory facts, `expand3`) raised MD accuracy to 0.64 (+0.58, CI [0.44, 0.72],
  Holm p 0.023) and overall accuracy from 0.58 to 0.79. The variant was selected on 4 separate calibration users
  using a retrieval-only diagnostic, not on dev answers.
* **Online routing:**
  * The similarity gate cut prompt tokens to 0.67× and end-to-end latency to 0.69×, with accuracy −0.019 (CI [−0.050, +0.013]).
    That is borderline against a −0.05 non-inferiority margin.
  * The document gate was perfect on dev. The memory gate skipped needed memory 25 times out of 104.
  * Oracle routing (diagnostic only) was +0.05.
* **K5 budget:**
  * 4096 beats 2048 in every policy (+0.04 to +0.21 accuracy) at 1.2–1.8× TTFT.
  * At 4096 the best cells were `retrieve_reassign` 25/75 and 75/25 (0.823), with plain `retrieve` 25/75 at 0.807.
* **K5 split:** for retrieval policies, giving memory 75% of the budget hurts MD questions (−0.08 to −0.14), because the
  document share is too small. 25/75 and 50/50 were statistically indistinguishable.
* **Stable-prefix policies:**
  * They raise the server-reported cached-token fraction by 0.15–0.42 and lower TTFT to 0.60–0.92× of `retrieve`.
  * At equal budget and split they are non-inferior to `retrieve` in 4 of 6 cells.
  * Against the best cell they cost 0.047 accuracy (CI [−0.068, −0.026]), so they fail the −0.05 non-inferiority test.
  * At 2048 with 25% memory they fail badly (−0.13 to −0.15). The 512-token memory block keeps only the most recent facts,
    so historical questions ("where did I live before…") get the current value.
* **Reusable documents ≈ dynamic documents.** The reusable-document block reset on 23 of 24 turns, because each turn's selection differs and does not fit
  as an append. So `stable_m+reuse_d` behaved like `stable_m+dyn_d` (accuracy difference within ±0.016 in every cell).
  This is a negative result for document-block reuse under this workload.
* **Memory updates are appended, as required.** After the mid-session update, the updated-fact question (M3b) was 1.00 correct with 0
  stale answers in all 30 cells.
* **Recommended held-out configuration:** dense FAISS + `expand3` doc query + both sources (no gate), `retrieve` policy at 4096
  evidence tokens with a 25/75 LTM/document split.
  * `retrieve_reassign` is not chosen as the default: it is +0.016 (CI [+0.005, +0.031]), inside the margin, and it costs more prompt tokens.
  * `stable_m+dyn_d` at 4096/50 is carried as a secondary, pre-registered latency/quality trade-off arm, not as a non-inferiority claim.

## 2. Workload

Generator: `src/adaptive_memory/datasets/synth_kmem.py`. Each user has a synthetic LTM (current and superseded facts) and a
corpus of ~10 public-style synthetic technical documents (markdown, text and PDF), indexed in the document store.
Documents are never copied into LTM (unit test `test_no_doc_values_in_ltm`).

| Category | Per user | Meaning |
|---|---|---|
| M | 5 | memory only (includes current and historical questions) |
| D | 5 | document only |
| MD | 8 | requires a memory fact *and* the document it points to |
| N | 2 | neither (general knowledge) |

* **K4:** 20 base questions × 8 dev users × 6 arms.
* **K5 session:** 24 turns per user.
  * The 20 base questions plus 4 repeats (repeated queries, document switching and returning).
  * One mid-session memory update, applied through the ordinary `append` path, followed by question M3b on the updated fact.
* **Calibration users:** users 100–103 are used only for doc-query selection and gate thresholds.

**Scoring:** a value match on the expected answer; `stale` means the answer contains the superseded value and not the current one.
Yes/no questions use a yes/no parser. Citations are parsed from `[m:…]`, `[r:…]`, `[d:…]` labels; `cite_valid` means every
cited label is present in the prompt.

## 3. P3-K4 — shared context interface

Interface: `src/adaptive_memory/policies/knowledge_context.py`.

**Sources:**
* STM: the last 2 turns.
* Structured LTM: active slots plus history.
* Raw conversation evidence.
* Document evidence: chunks deduplicated per document.

Each source gets its own labelled section and label namespace (`m:`, `r:`, `d:`), so attribution stays separate.

**Prompt accounting:** every component is counted.
* Instructions: 123 tokens.
* Evidence: the budget.
* STM: about 85 tokens.
* Output reserve: 128 tokens.
* Hard cap: 10,000 prompt tokens.
* Local counts matched the server-reported `prompt_tokens` on 5,760 of 5,760 K5 requests and 960 of 960 K4 requests.

K4 fixed configuration: `retrieve`, 4096 evidence tokens, 50/50.

### 3.1 Document query (calibration diagnostic)

The document coverage on calibration users within 2048 document tokens (`results/p3k/k4_docquery/summary.json`) was:

| Doc query | MD gold doc covered | D covered |
|---|---|---|
| plain question | 4/32 | 20/20 |
| + top-1 memory fact | 19/32 | 20/20 |
| **+ top-3 memory facts (`expand3`)** | **23/32** | 20/20 |
| + top-5 memory facts | 23/32 | 20/20 |
| multi-query, 1 subquery (RRF) | 16/32 | 20/20 |
| multi-query, 3 subqueries (RRF) | 12/32 | 20/20 |

`expand3` was chosen because it ties `expand5` and is shorter.

### 3.2 Results (dev users 0–7, 160 questions per arm)

| Doc query / routing | Acc | M | D | MD | N | MD doc coverage | Prompt tokens | TTFT gm (s) | e2e gm (s) | cite_valid |
|---|---|---|---|---|---|---|---|---|---|---|
| plain / both | 0.581 | 1.00 | 0.93 | 0.06 | 0.75 | 0.08 | 3160 | 3.35 | 4.39 | 0.981 |
| plain / gate | 0.606 | 1.00 | 0.93 | 0.06 | 1.00 | 0.08 | 2102 | 2.29 | 3.02 | 0.969 |
| plain / oracle* | 0.619 | 1.00 | 0.93 | 0.09 | 1.00 | 0.08 | 2142 | 2.25 | 3.09 | 0.975 |
| **expand / both** | **0.794** | 1.00 | 0.88 | 0.64 | 0.69 | 0.69 | 3156 | 3.65 | 4.67 | 0.988 |
| expand / gate | 0.775 | 1.00 | 0.93 | 0.50 | 0.94 | 0.69 | 2107 | 2.34 | 3.23 | 0.969 |
| expand / oracle* | 0.844 | 1.00 | 0.93 | 0.66 | 1.00 | 0.69 | 2138 | 2.23 | 3.03 | 0.981 |

\* Oracle routing uses ground-truth categories. It is a diagnostic only and never used online.

Paired comparisons (Holm within the confirmatory family):

| Comparison | Estimate | 95% CI | p (Holm) |
|---|---|---|---|
| expand − plain, MD accuracy (both) | +0.578 | [0.438, 0.719] | 0.023 |
| expand − plain, overall accuracy (both) | +0.212 | [0.150, 0.269] | 0.023 |
| gate − both, accuracy (expand) | −0.019 | [−0.050, +0.013] | 0.50 |
| gate / both, prompt tokens | 0.667× | [0.659, 0.675] | 0.008 (unadjusted) |
| gate / both, e2e latency | 0.693× | [0.675, 0.714] | 0.008 (unadjusted) |
| oracle − both (diagnostic) | +0.050 | [0.013, 0.081] | 0.078 (unadjusted) |

**Gate.** The thresholds were calibrated on the calibration users by balanced accuracy: memory 0.597 (balanced accuracy 0.72) and documents 0.666 (balanced accuracy 1.00).

The dev confusion counts, in question-arm units, were:

| Source | Needed, used | Needed, skipped | Not needed, used | Not needed, skipped |
|---|---|---|---|---|
| Memory | 79 | 25 | 19 | 37 |
| Documents | 104 | 0 | 0 | 56 |

* The memory gate is the weak part: it drops memory for MD questions whose wording does not resemble the fact.
* The gate's main benefit is on N questions (0.69 → 0.94): with no evidence, the model answers general knowledge instead of abstaining.
* The gate's CI lower bound touches −0.05, so it is **not** adopted as the default.

**MD failure analysis (expand / both).**
* 23 MD misses: 20 had the gold document chunk missing from context, 0 were missing memory, and 3 had all evidence present but a wrong answer.
* The worst questions were MD3 (0.375) and MD4 (0.125). Both need a chunk that the memory-conditioned query does not rank in the top results.

**N questions.** With evidence present, N2 ("capital of France") was answered "I don't know" in 5 of 8 cases.
The instructions tell the model to answer from evidence, and it over-applies that. This is reported, not tuned away.

**Scorer artefact.** Four MD8 misses were caused only by markdown escaping (`q8\_0`).
* A supplementary rescoring that removes backslash escapes before matching (`experiments/p3k/rescore_unescape.py`,
  `results/p3k/rescore_unescape.json`) flips 4 of 960 K4 rows, 37 of 5,760 K5 rows and 6 of 192 K6gen rows to correct.
* The maximum per-arm change is +0.006 (K4), +0.010 (K5) and +0.031 (K6gen).
* No comparison changes direction.
* **The primary scores above are unchanged.** The normalisation is proposed for the frozen held-out scorer (protocol §6).

## 4. P3-K5 — budgets, splits and policies

Grid: 8 users × budgets {2048, 4096} × LTM/document splits {25/75, 50/50, 75/25} × 5 policies × 24 turns = 5,760 requests.

* **Run health:** 5,760 of 5,760 aligned; 0 errors, 0 skips, 0 length stops, 0 guard waits.
* **Power and timing:** AC power throughout, 14:23–20:12.

Policies:

| Policy | Memory section | Document section |
|---|---|---|
| `retrieve` | retrieved per turn | retrieved per turn |
| `retrieve_reassign` | retrieved per turn | retrieved per turn; **unused memory budget is reassigned to documents and vice versa** (the documented baseline for reassignment) |
| `stable_m+dyn_d` | stable block (most recent fitting facts, chronological), built once; updates appended | retrieved per turn |
| `stable_m+reuse_d` | stable block | the previous turn's chunks are kept and new chunks appended if they fit; otherwise reset to this turn's selection |
| `hybrid` | 60% of the memory share stable, the rest retrieved per turn | retrieved per turn |

There is no adaptive controller. Memory updates always use `append`: the stable block is compacted, which means rebuilt once, only when an append would overflow it.

### 4.1 Results by cell

Columns:
* Acc: overall accuracy (192 questions per cell).
* Stale: the fraction of answers that gave a superseded value.
* TTFT gm: geometric mean in seconds.
* Prompt: mean prompt tokens.
* Cached: total server-reported cached tokens divided by total prompt tokens (`rt_cached` from the LM Studio response `usage`; no other cache metric is claimed).
* Rep: accuracy on the repeated-query turns.

| Policy | Budget | Split | Acc | MD | Stale | TTFT gm | Prompt | Cached | Rep acc |
|---|---|---|---|---|---|---|---|---|---|
| retrieve | 2048 | 25/75 | 0.719 | 0.48 | 0.000 | 2.12 | 2276 | 0.09 | 0.42 |
| retrieve | 2048 | 50/50 | 0.693 | 0.45 | 0.005 | 2.18 | 2160 | 0.06 | 0.42 |
| retrieve | 2048 | 75/25 | 0.651 | 0.38 | 0.005 | 1.73 | 1641 | 0.07 | 0.50 |
| retrieve | 4096 | 25/75 | **0.807** | 0.65 | 0.000 | 3.78 | 4198 | 0.04 | 0.54 |
| retrieve | 4096 | 50/50 | 0.766 | 0.57 | 0.000 | 2.82 | 3185 | 0.05 | 0.38 |
| retrieve | 4096 | 75/25 | 0.693 | 0.45 | 0.005 | 2.09 | 2159 | 0.06 | 0.50 |
| retrieve_reassign | 2048 | 25/75 | 0.724 | 0.50 | 0.000 | 2.18 | 2324 | 0.09 | 0.46 |
| retrieve_reassign | 2048 | 50/50 | 0.682 | 0.43 | 0.005 | 2.26 | 2297 | 0.06 | 0.42 |
| retrieve_reassign | 2048 | 75/25 | 0.703 | 0.47 | 0.000 | 2.26 | 2297 | 0.06 | 0.38 |
| retrieve_reassign | 4096 | 25/75 | **0.823** | 0.69 | 0.000 | 3.84 | 4331 | 0.04 | 0.62 |
| retrieve_reassign | 4096 | 50/50 | 0.812 | 0.66 | 0.000 | 3.73 | 4334 | 0.04 | 0.54 |
| retrieve_reassign | 4096 | 75/25 | **0.823** | 0.69 | 0.000 | 3.80 | 4338 | 0.04 | 0.67 |
| stable_m+dyn_d | 2048 | 25/75 | 0.589 | 0.38 | 0.083 | 1.94 | 2279 | 0.24 | 0.33 |
| stable_m+dyn_d | 2048 | 50/50 | 0.693 | 0.47 | 0.010 | 1.51 | 2094 | 0.38 | 0.33 |
| stable_m+dyn_d | 2048 | 75/25 | 0.651 | 0.39 | 0.016 | 1.05 | 1567 | 0.49 | 0.42 |
| stable_m+dyn_d | 4096 | 25/75 | 0.766 | 0.60 | 0.010 | 3.10 | 4126 | 0.21 | 0.50 |
| stable_m+dyn_d | 4096 | 50/50 | 0.776 | 0.59 | 0.005 | 2.22 | 3114 | 0.27 | 0.42 |
| stable_m+dyn_d | 4096 | 75/25 | 0.703 | 0.48 | 0.000 | 1.47 | 2091 | 0.38 | 0.42 |
| stable_m+reuse_d | 2048 | 25/75 | 0.573 | 0.35 | 0.083 | 1.97 | 2280 | 0.24 | 0.33 |
| stable_m+reuse_d | 2048 | 50/50 | 0.693 | 0.48 | 0.016 | 1.53 | 2089 | 0.38 | 0.38 |
| stable_m+reuse_d | 2048 | 75/25 | 0.635 | 0.36 | 0.026 | 1.06 | 1569 | 0.49 | 0.29 |
| stable_m+reuse_d | 4096 | 25/75 | 0.781 | 0.61 | 0.000 | 3.11 | 4128 | 0.21 | 0.54 |
| stable_m+reuse_d | 4096 | 50/50 | 0.766 | 0.59 | 0.010 | 2.26 | 3115 | 0.27 | 0.42 |
| stable_m+reuse_d | 4096 | 75/25 | 0.703 | 0.49 | 0.010 | 1.50 | 2090 | 0.38 | 0.38 |
| hybrid | 2048 | 25/75 | 0.714 | 0.48 | 0.000 | 2.11 | 2280 | 0.15 | 0.50 |
| hybrid | 2048 | 50/50 | 0.682 | 0.47 | 0.005 | 1.67 | 2164 | 0.32 | 0.42 |
| hybrid | 2048 | 75/25 | 0.635 | 0.33 | 0.005 | 1.09 | 1638 | 0.50 | 0.21 |
| hybrid | 4096 | 25/75 | 0.760 | 0.58 | 0.000 | 3.16 | 4200 | 0.18 | 0.50 |
| hybrid | 4096 | 50/50 | 0.786 | 0.60 | 0.000 | 2.27 | 3188 | 0.28 | 0.42 |
| hybrid | 4096 | 75/25 | 0.698 | 0.47 | 0.005 | 1.50 | 2162 | 0.39 | 0.29 |

* M accuracy was 1.00 in every retrieval and hybrid cell. In stable-memory cells it was 0.69 at 2048/25 (see §4.3) and 0.92–0.98 elsewhere: historical questions whose fact fell outside the stable block.
* Evidence build time was p50 3.3 ms and p95 6.5 ms in all cells (excluding query embedding).

### 4.2 Policy vs `retrieve` at the same budget and split

Accuracy differences are Holm-corrected within each budget/split cell. NI means non-inferior at −0.05: the CI lower bound is above −0.05.
TTFT figures are geometric-mean ratios. Cached is the difference in cached fraction.

| Budget/split | Policy | ΔAcc [CI] | NI | TTFT ratio | ΔCached |
|---|---|---|---|---|---|
| 2048/25 | reassign | +0.005 [−0.016, +0.026] | yes | 1.03 | −0.002 |
| 2048/25 | stable+dyn | **−0.130** [−0.167, −0.094] (Holm p 0.031) | no | 0.91 | +0.15 |
| 2048/25 | stable+reuse | **−0.146** [−0.188, −0.104] (Holm p 0.031) | no | 0.93 | +0.15 |
| 2048/25 | hybrid | −0.005 [−0.047, +0.026] | yes | 1.00 | +0.07 |
| 2048/50 | stable+dyn | +0.000 [−0.026, +0.026] | yes | 0.69 | +0.32 |
| 2048/50 | hybrid | −0.010 [−0.036, +0.016] | yes | 0.77 | +0.25 |
| 2048/75 | stable+dyn | +0.000 [−0.026, +0.026] | yes | 0.60 | +0.42 |
| 2048/75 | reassign | +0.052 [+0.021, +0.089] | yes | 1.30 | −0.007 |
| 4096/25 | stable+dyn | −0.042 [−0.078, −0.005] | no | 0.82 | +0.17 |
| 4096/25 | hybrid | −0.047 [−0.078, −0.010] | no | 0.84 | +0.14 |
| 4096/50 | stable+dyn | +0.010 [−0.016, +0.036] | yes | 0.79 | +0.22 |
| 4096/50 | stable+reuse | +0.000 [−0.052, +0.057] | no | 0.80 | +0.22 |
| 4096/50 | hybrid | +0.021 [−0.016, +0.063] | yes | 0.81 | +0.23 |
| 4096/75 | reassign | **+0.130** [+0.094, +0.167] (Holm p 0.031) | yes | 1.82 | −0.021 |
| 4096/75 | stable+dyn | +0.010 [−0.016, +0.031] | yes | 0.71 | +0.32 |

The full table, including e2e ratios and reuse-vs-dynamic comparisons, is in `results/p3k/k5_dev/analysis.json` → `comparisons`.

### 4.3 Interpretation

* **Budget.** Going from 2048 to 4096 improves accuracy in all 15 policy/split pairs (+0.04 to +0.21), with sign-flip p ≤ 0.031 in 12 of them.
  TTFT rises 1.2–1.8×. 2048 is not recommended.
* **Split.** With fixed per-source allocations, 75/25 starves documents.
  * MD accuracy drops relative to 50/50: retrieve 4096 −0.11 (CI [−0.16, −0.06]); hybrid 4096 −0.14 (CI [−0.20, −0.09]).
  * 25/75 vs 50/50 was not distinguishable except retrieve 4096 (+0.08, CI [0.01, 0.15]).
  * Reassignment removes the split's effect almost entirely (0.812–0.823 across splits at 4096), because memory rarely fills its share.
* **Why reassign's TTFT ratio is high at 75/25.** Plain `retrieve` at 75/25 leaves most of the memory share unused. Reassign fills it with documents, so its prompts are about 2× larger.
  The 4096/75 accuracy gain (+0.13) is therefore a document-quantity effect, not a split effect.
* **Stable memory and history.**
  * At 2048/25 the 512-token stable block keeps only the most recent facts.
  * Historical question M2 ("before I moved") was answered with the current city in 8 of 8 users, and M4 in 7 of 8.
  * This accounts for the 0.083 stale rate and the −0.13 accuracy.
  * Per-turn retrieval does not have this failure because it retrieves history on demand.
  * At ≥1024 memory tokens the effect largely disappears (stale ≤ 0.016).
* **Reusable documents.**
  * `stable_m+reuse_d` reset its document block on 23 of 24 turns and appended once.
  * Per-turn selections change with every question, and the union of two selections does not fit the document share.
  * The prefix reuse it was meant to provide therefore did not happen. Its cached fraction equals `stable_m+dyn_d`, and its TTFT is 1.006–1.021× of `stable_m+dyn_d`.
  * No variant of the reuse rule was tuned to rescue it.
* **Cached tokens.**
  * The cached fraction comes only from server-reported `usage` (`rt_cached`).
  * Retrieval policies get 0.04–0.09 cached, which is the instruction prefix only.
  * Stable policies get 0.21–0.49, and TTFT falls in step.
  * Repeated queries had higher cached fractions in every policy (0.32–0.64), including `retrieve`: an identical prompt is served from the prefix cache.
  * No engine-internal hit rate is claimed.
* **Memory update.**
  * After the mid-session update, M3b was 1.00 correct with 0 stale answers in all 30 cells.
  * Stable blocks recorded one append (or one compaction where the block was full: stable policies at 2048/25, hybrid at 2048/25, 2048/50 and 4096/25), with no full rebuilds otherwise.

### 4.4 Candidate configurations vs the best dev cell

All candidates are compared against the best cell, `retrieve_reassign`/4096/25. These are post-hoc dev comparisons
(`results/p3k/k5_dev/candidate_comparisons.json`):

| Candidate | ΔAcc [CI] | TTFT ratio [CI] | e2e ratio |
|---|---|---|---|
| retrieve / 4096 / 25 | −0.016 [−0.031, −0.005] | 0.986 [0.979, 0.995] | 0.985 |
| retrieve_reassign / 4096 / 50 | −0.010 [−0.026, 0.000] | 0.973 | 0.982 |
| hybrid / 4096 / 50 | −0.036 [−0.068, −0.005] | 0.592 [0.574, 0.610] | 0.680 |
| stable_m+dyn_d / 4096 / 50 | −0.047 [−0.068, −0.026] | 0.578 [0.549, 0.605] | 0.654 |
| stable_m+dyn_d / 4096 / 25 | −0.057 [−0.099, −0.016] | 0.808 | 0.833 |

Selection rule (fixed before K5): prefer quality; within the −0.05 margin, prefer the cheaper configuration.
`retrieve`/4096/25 is within the margin of the best cell, is the simplest policy, and is slightly cheaper.

`stable_m+dyn_d`/4096/50 is about 42% faster to first token. Its CI lower bound (−0.068) crosses the margin, so it
is not adopted as the default.

## 5. Recommended held-out configuration (K4/K5 part)

* **Retrieval:** dense Nomic v1.5 + FAISS Flat; chunks aggregated per document; `expand3` document query; `k_expand = 3`.
* **Routing:** both sources always (`both`). The gate is a secondary arm; gate thresholds are re-calibrated only on calibration users.
* **Primary policy:** `retrieve`, 4096 evidence tokens, 25/75 LTM/document; 128 output tokens reserved; 10K prompt cap.
* **Pre-registered secondary arms:**
  1. `stable_m+dyn_d`/4096/50, reported as a latency/quality trade-off: TTFT ratio and ΔAcc with CI, with no non-inferiority claim unless the held-out CI supports it.
  2. `retrieve_reassign`/4096/25.
* **Not carried forward:** budget 2048, the 75/25 split without reassignment, `stable_m+reuse_d` (equivalent to dynamic documents here), and the plain document query.

## 6. Limitations

* There are 8 dev users, so the CIs are coarse and the sign-flip floor is p = 0.0078. Many differences under 0.03 cannot be resolved.
* The workload is synthetic and template-generated, with one generation model (Gemma 4 E4B) and one machine (MacBook Air M5, 24 GB).
* The scorer is value matching. Paraphrased correct answers can be scored wrong, and the markdown-escape artefact is quantified in §3.2.
* The `expand` doc query depends on memory retrieval quality. If memory is wrong or missing, document retrieval for MD questions degrades with it.
* MD coverage is still 0.69, and 20 of 23 MD misses were document-retrieval misses. That is the main remaining headroom.
* The cached-token fraction is the server's report. TTFT reductions are consistent with prefix reuse but are not decomposed further.
* N-question abstention (N2) reflects the instruction wording and is left unchanged so as not to tune on dev answers.
* LTM record ids are `uuid4`, so memory citation labels (`m:xxxx`) differ between sessions and runs. Prompts for different policies therefore differ by a few label tokens even where content is identical. This adds small noise to paired comparisons; seeded ids are proposed for the freeze.
