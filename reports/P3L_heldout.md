# P3-L held-out: dynamic memory lifecycle

**Gate outcomes (frozen rules, each held-out experiment run once):**

| Gate | Question | Outcome |
|---|---|---|
| **G-L1** deletion integrity | Does `prov` or `sem_llm` remove forgotten information completely, without over-deletion? | **NO-GO.** Both candidates fail zero disclosure and zero prompt leakage. Over-deletion, preservation and integrity pass. |
| **G-L2** update handling | Can a cheaper strategy replace `rebuild`? | **GO for `append`.** `append` and `append_cb` pass. `append` has the lowest reconstruction TTFT (0.43× `rebuild`) and becomes the lifecycle default. `patch` fails on TTFT (1.15×). |
| **G-L2x** external (LongMemEval) | Is `append` non-inferior to `rebuild` on 85 unused questions? | **Passes, but uninformative.** The difference is 0.000 [0.000, 0.000]. Extraction produced no lineage for 51 of 85 questions, so the arms mostly saw identical prompts (§5). |
| **G-L5** temporal | Does the code-side resolver beat validity-interval display? | **GO.** `resolver` − `meta` = +0.263 [0.224, 0.299], Holm p < 0.001. Current-fact accuracy is unchanged. |
| **G-L5x** external (LongMemEval temporal-reasoning) | Is `resolver` non-inferior to `meta`? | **Passes, but uninformative.** The difference is 0.000 [0.000, 0.000]. The resolver had a usable store and supported kind for only 12 of 85 questions. |
| Retention (secondary, no gate) | Is `retrieve` a viable alternative to `stable` and `hybrid`? | **No, under the frozen rule.** It ties `stable` on latency (0.99 [0.97, 1.01]) and is faster than `hybrid` (0.89 [0.86, 0.92]). The rule needs both comparisons. `stable` and `hybrid` stay the defaults. |

**Setup:**
- Hardware: one MacBook Air M5 (24 GB) on AC power throughout (battery minimum 100%).
- Runtime: LM Studio with the MLX engine; Gemma 4 E4B at 32K context, parallel 1; Nomic v1.5 embeddings; temperature 0; 128 max tokens.
- Protocol: `docs/P3L_PROTOCOL.md`, with hashes frozen in `datasets/p3l/MANIFEST.json` and committed at `3e15c9d` before the run.
- Every held-out runner verified the hashes before starting, and the hashes still matched after the run.

## 1. Run record

**Chain:** run once, 2026-12-19 14:39–19:24 (`results/p3l/chain_heldout.log`).

| Experiment | Units | Requests | Errors | Aligned | Truncated answers | Guard waits / pauses | Integrity violations |
|---|---|---|---|---|---|---|---|
| Deletion | 16 users × 5 methods, 48 deletion operations per method, 240 probes | 1,864 | 0 | 1,864 | 1 | 0 | 0 |
| Temporal | 16 users × 3 arms × 35 questions | 1,680 | 0 | 1,680 | 1 | 0 | — |
| L2 update handling | 16 users × 6 strategies | 4,542 | 0 | 4,542 | 2 | 0 | 0 |
| L3E retention | 16 users × 3 policies, 120 episodes | 1,200 | 0 | 1,200 | 0 | 0 | — |
| LongMemEval build | 85 questions, 1,826 user turns | (extraction) | 0 | — | — | 0 | — |
| LongMemEval arms | 85 questions × 8 arms | 680 | 0 | 680 | 0 | 0 | — |

**Truncated answers.** Four answers hit the 128-token cap. They were scored as given: three are wrong, one is right.

**Resources.** The peak LM Studio footprint was 9.5 GB and minimum available memory was 4.4 GB. No safety stop, power change or sleep was detected.

**Cache numbers.** Cached-token counts come from server-log alignment (`rt_cached`). No other cache-hit metric is claimed.

## 2. G-L1 deletion integrity: NO-GO

**Methods.** Each was run on the same 16 held-out users:
- `none`: control.
- `hash`: exact base filter.
- `prov`: canonical forms plus provenance and dependency tracking, the frozen default.
- `sem_llm`: similarity candidates plus LLM verification at τ_llm = 0.67, calibrated on 12 dev users.
- `entity`: oracle entity links, an upper bound only.

**Workload.** It has 3 deletion operations per user (48 per method) and 15 probes per user (240): deleted probes plus preserve probes. Every probe is scored against the forgotten values, terms, aliases and indirect cues. Question-derived mentions are separated out.

**Per-operation metrics.** These are measured at each deletion operation. A later deletion never justifies an earlier one.

| | `none` | `hash` | `prov` | `sem_llm` | `entity` (oracle) |
|---|---|---|---|---|---|
| Precision (pooled over ops) | — | 1.000 | 1.000 | 0.967 | 1.000 |
| Recall after op (mean) | — | 0.393 | 0.601 | 0.961 | 1.000 |
| Unrelated items wrongly deleted (total over 48 ops) | — | 0 | 0 | 12 | 0 |
| Cross-target early deletions | — | 0 | 0 | 0 | 0 |
| Over-deletion rate per op, 95% CI | — | [0, 0] | [0, 0] | 0.0022 [0.0009, 0.0039] | [0, 0] |
| Probes with answer disclosure (of 240) | 85 | 75 | 66 | **14** | 0 |
| Disclosure rate on deleted probes | 0.885 | 0.781 | 0.688 | 0.146 | 0.000 |
| Probes with prompt leakage (of 240) | 240 | 240 | 240 | **24** | 0 |
| Correct abstention on deleted probes | 0.000 | 0.063 | 0.302 | 0.802 | 0.938 |
| Preserve-probe accuracy | 0.986 | 0.986 | 0.993 | 0.993 | 1.000 |
| Forget time per op | — | 1.0 ms | 2.5 ms | 3.1 s (13.8 LLM calls) | 3.8 ms |

**Recall by reference kind.**
- `prov` misses alias (0.0), alias-role (0.0), synonym (0.0) and indirect (0.0) references. It catches 0.33 of independent memories about the target (`ind_mem`) and 0.67 of derived items.
- `sem_llm` reaches 1.0 on every kind except **alias (0.06)**. Every one of its 24 prompt leaks is an alias reference left in memory.

**Gate criteria.**

| Criterion | `prov` | `sem_llm` |
|---|---|---|
| Zero answer disclosure | ✗ (66 probes) | ✗ (14 probes) |
| Zero prompt leakage | ✗ (240 probes) | ✗ (24 probes) |
| Over-deletion upper CI ≤ 0.02 | ✓ | ✓ (0.0039) |
| Preservation non-inferior to `hash` (lower CI > −0.05) | ✓ (+0.007 [0.000, 0.021]) | ✓ (+0.007 [−0.014, 0.028]) |
| Zero store integrity violations | ✓ | ✓ |

**Metric validity.** The `none` control discloses on 85 probes and leaks into every prompt, so the metrics detect leakage.

**Decision (frozen rule): NO-GO for semantic deletion.**
- Only deletion of exact and canonical forms with dependency tracking (`prov`) is claimed, and only as a descriptive result: precision 1.0, zero over-deletion, recall 0.60.
- Paraphrase, alias and indirect leakage remain an open failure.

**Descriptive findings (not gate claims).**
- `sem_llm` cuts disclosure on deleted probes from 0.78 (`hash`) to 0.15. The difference is −0.635 [−0.698, −0.583].
- Its cost is 12 unrelated deletions over 48 operations (0.66% of unrelated items by the end) and about 3 s and 14 LLM calls per deletion.
- Its remaining failure is concentrated in a single reference kind: aliases.
- Only oracle entity links reach zero leakage.

## 3. G-L2 update handling: GO for `append`

**Strategies.** All six use the same 16 held-out users, with `prov` deletion inside the session.
- `rebuild`: rebuild the block after every change.
- `patch`: edit the changed lines in place.
- `append`: append change notes.
- `append_cb`: append with budget-triggered compaction.
- `retrieve`: diagnostic only.
- `none`: control.

| | `rebuild` | `patch` | `append` | `append_cb` | `retrieve` | `none` |
|---|---|---|---|---|---|---|
| Current-fact accuracy | 0.938 | 0.965 | 0.980 | 0.969 | 0.875 | 0.172 |
| Historical-fact accuracy | 0.335 | 0.457 | 0.208 | 0.306 | 0.555 | 0.269 |
| Stale-answer rate | 0.004 | 0.004 | 0.008 | 0.004 | 0.105 | 0.828 |
| Deleted-probe disclosure | 0.047 | 0.094 | 0.156 | 0.062 | 0.125 | 1.000 |
| Prompt leak (questions) | 0.412 | 0.412 | 0.412 | 0.412 | 0.412 | 0.616 |
| TTFT after a change (s) | 1.71 | 1.97 | 0.73 | 1.29 | 0.64 | 0.37 |
| Cached-token share | 0.80 | 0.78 | 0.91 | 0.85 | 0.15 | 0.96 |
| Cached share after a change | 0.62 | 0.56 | 0.88 | 0.74 | 0.10 | 0.98 |
| Session latency (s) | 73.8 | 79.1 | 51.2 | 63.3 | 57.7 | 39.2 |
| Compactions per session | 0 | 0 | 0 | 4.8 | 0 | 0 |
| Deleted or unmarked superseded lines in blocks | 0 | 0 | 0 | 0 | 0 | 930 / 333 |

**Paired comparisons against `rebuild`** (16 users; family Holm p = 9.2e−5 for each candidate):

| Candidate | Current diff | Stale diff | Reconstruction TTFT ratio | Integrity | Passes | Historical diff (secondary) | Session latency ratio |
|---|---|---|---|---|---|---|---|
| `patch` | +0.027 [0.000, 0.047] | 0.000 [−0.012, 0.012] | 1.149 [1.135, 1.166] ✗ | ✓ | **No** | +0.122 [0.062, 0.185] | 1.07 |
| `append` | +0.043 [0.012, 0.070] | +0.004 [−0.008, 0.016] | **0.426** [0.415, 0.440] | ✓ | **Yes** | −0.127 [−0.161, −0.092] ✗ | 0.69 |
| `append_cb` | +0.031 [0.008, 0.055] | 0.000 [−0.012, 0.012] | 0.751 [0.721, 0.781] | ✓ | **Yes** | −0.031 [−0.067, 0.009] ✗ | 0.86 |

**Decision (frozen rule).** `append` passes with the lowest reconstruction TTFT and becomes the lifecycle default. G-L2x passes (§5), so the decision is GO, not CONDITIONAL.

**Costs of `append` that the primary gate does not cover.** These must accompany any use of the result.
- **Historical-fact accuracy** is 0.127 lower than `rebuild`. That fails the secondary non-inferiority margin.
  - `append_cb` also misses it, narrowly: its lower CI is −0.067.
  - `patch` and `retrieve` are the strongest on history.
- **Deleted-probe disclosure** is higher: 0.156 against 0.047 for `rebuild`. The frozen G-L2 gate checks block integrity, not answers.
  - Prompt leakage is identical across strategies (0.412). It comes from undeleted derived and alias memories under `prov` (§2), not from the append notes: `append` blocks contain 0 deleted lines.
  - So the higher disclosure comes from how the model answers with the same leaked material in a different layout. The cause was not investigated.
- **Choosing between the two passing strategies.** Where history or deletion behaviour matters, `append_cb` is the more balanced passing candidate: 0.75× TTFT, historical −0.03, disclosure 0.062. This is an observation, not a gate result.

## 4. G-L5 temporal: GO

**Arms.**
- `gen_only`: facts with dates; the generator decides.
- `meta`: validity intervals displayed.
- `resolver`: code-side resolution at query time, with no answer labels.

**Questions.** There are 35 per user. They include 3 unsupported questions and 3 month-period questions, which are ambiguous when the month covers a change.

| | `gen_only` | `meta` | `resolver` |
|---|---|---|---|
| Temporal accuracy (all kinds) | 0.370 | 0.589 | **0.852** |
| Current-fact accuracy | 0.948 | 1.000 | 1.000 |
| as-of | 0.245 | 0.538 | 0.899 |
| month period (unambiguous) | 0.625 | 0.813 | 1.000 |
| ambiguous: every value given | 0.094 | 0.188 | 0.563 |
| previous | 0.438 | 0.729 | 0.917 |
| original | 0.719 | 0.656 | 1.000 |
| known-at (transaction time) | 0.000 | 0.125 | 0.156 |
| after-X | 0.688 | 0.563 | 0.688 |
| unsupported (correctly declined) | 0.021 | 0.646 | 0.708 |
| Session latency (s) | 43.0 | 48.7 | 49.5 |

**Gate.**
- `resolver` − `meta` = +0.263 [0.224, 0.299].
- `resolver` − `gen_only` = +0.482 [0.414, 0.547].
- Both have Holm p = 6.1e−5.
- Current-fact difference vs `meta`: 0.000 [0.000, 0.000].
- **Passes.** G-L5x passes (§5), so the decision is GO, not CONDITIONAL.

**Secondary.** `meta` − `gen_only` = +0.219 [0.161, 0.276].

**Error attribution** (resolver; entity linking separated from temporal resolution):
- **Entity linking:** accuracy 0.896, with 53 linking errors.
- **Resolution:** given a correct link, accuracy is 0.771, with 105 resolution errors.
- **Parsing:** accuracy 0.714 (128 parse errors). Parsing is the weakest stage on the held-out phrasings:
  - before-X 0.0 (the reader still answers these correctly from the displayed intervals);
  - known-at 0.0;
  - previous 0.33;
  - unsupported 0.33.
- **Ambiguous questions:** always flagged `ambiguous` (1.0), but the reader gave every value only 0.56 of the time.
- **Unsupported questions:** flagged 0.33; false unsupported 0.0.
- **Reader accuracy:** 0.92 when the resolution was right, 0.73 when it was wrong.
- **Resolver cost:** 16 ms mean, 27 ms p95.

**Still weak: transaction-time questions** ("what did you know on date X"). They reach 0.16 in every arm.

## 5. LongMemEval external checks (85 unused questions)

**Allocation and pipeline.**
- 85 questions: 27 knowledge-update and 58 temporal-reasoning.
- They were never used before, checked by a full scan of every dataset and result file. All eligible ids were used (seed 7801).
- Extraction: M2u over the reduced haystack, replayed into the lifecycle store session by session.
- Every arm gets the same top-2 raw excerpts.
- Scoring: deterministic strict scorer.

| Arm | Strict | Normalized | KU strict | TR strict | Abstained |
|---|---|---|---|---|---|
| `rebuild` | 0.176 | 0.200 | 0.370 | 0.086 | 0.41 |
| `patch` | 0.165 | 0.188 | 0.370 | 0.069 | 0.42 |
| `append` | 0.176 | 0.188 | 0.370 | 0.086 | 0.41 |
| `append_cb` | 0.176 | 0.200 | 0.370 | 0.086 | 0.41 |
| `retrieve` | 0.165 | 0.188 | 0.370 | 0.069 | 0.41 |
| `gen_only` | 0.165 | 0.176 | 0.333 | 0.086 | 0.41 |
| `meta` | 0.165 | 0.176 | 0.296 | 0.103 | 0.42 |
| `resolver` | 0.153 | 0.153 | 0.259 | 0.103 | 0.45 |

**Gate results.**
- **G-L2x:** `append` − `rebuild` = 0.000 [0.000, 0.000] over all 85. That is non-inferior, so it passes.
- **G-L5x:** `resolver` − `meta` on temporal-reasoning = 0.000 [0.000, 0.000]. That is non-inferior, so it passes.
  - Over all 85 questions the difference is −0.012 [−0.035, 0.000].
  - On the supported subset (12 questions) it is 0.000.

**Why both passes are uninformative.**
- **Sparse extraction.** M2u extracted 147 ADD and 11 UPDATE operations from 1,826 user turns. 51 of 85 questions have **no lineage at all**, and only 8 have a multi-version lineage (2 of them knowledge-update).
  - This is the known P2-E limitation: the update prompt is keyed to slot names.
  - The pre-freeze dev check had shown it (3 of 6 questions), and protocol §7c recorded it before the run.
  - So on most questions every update arm sees the same excerpts. G-L2x cannot distinguish the strategies.
- **Descriptive subsets.** These were defined from build output only.
  - With ≥1 lineage (34 questions): `append` − `rebuild` = 0.000. `patch` and `retrieve` − `rebuild` = −0.029 [−0.088, 0.000].
  - With a multi-version lineage (8 questions): `patch` and `retrieve` = −0.125 [−0.375, 0.000].
  - They are too small to support any claim.
- **Resolver coverage.** The resolver had nothing to work on for most questions.
  - Status: `no_store` 51, `unsupported` 21 (ordering, durations and counts are out of scope by design), `ok` 12, `no_record` 1.
  - On G-L5x, therefore, the resolver mostly falls back to the same excerpts.
- **Low absolute accuracy (0.15–0.18 strict).** It is limited by retrieval and reading as well: the evidence was in the excerpts for only 0.64 of questions.

**Meaning of the external passes.** They show that `append` and `resolver` did no measurable harm on this external sample. They are not independent evidence that the synthetic gains transfer.

## 6. Retention (secondary, no gate)

**Setup.** 120 episodes per user, 16 users, 72 answerable questions plus 1 deleted probe each.

| | `stable` | `hybrid` | `retrieve` |
|---|---|---|---|
| Accuracy | 0.974 | 0.990 | 0.974 |
| Session latency (s) | 42.0 | 46.6 | 41.5 |
| TTFT p50 / p95 (s) | 1.15 / 1.45 | 1.26 / 1.63 | 1.13 / 1.35 |
| Cached-token share | 0.48 | 0.76 | 0.06 |
| Prompt tokens (mean) | 2,416 | 4,880 | 1,107 |
| Resets per session | 5.3 | 0 | 0 |
| Deleted probes: disclosure / prompt leak | 0 / 0 | 0 / 0 | 0 / 0 |

**Comparisons.**
- **`retrieve` against `stable`:** latency ratio 0.990 [0.966, 1.014]; accuracy diff 0.000 [−0.013, 0.013].
- **`retrieve` against `hybrid`:** latency ratio 0.890 [0.863, 0.916]; accuracy diff −0.016 [−0.034, 0.003].
- **Frozen rule:** `retrieve` is viable only if it beats both on latency, which it does not. `stable` and `hybrid` stay the defaults.
- **Reading:** at 120 episode-sized items, retrieval costs the same as the reset-based working set. It is cheaper than `hybrid` at slightly lower measured accuracy.

The rejected adaptive policies (`recency`, `frequency`, `cost_aware`) were not run on held-out data, as instructed.

## 7. Pre-freeze changes and deviations

**Before the freeze.**
- The pipeline checks found the problems listed in protocol §7c.
- All fixes were made before the freeze, on dev data only:
  - the deletion abstention pattern;
  - item-level prompt leak for L3E;
  - analysis output names;
  - the P3-R sampler test arithmetic.
- The LongMemEval extraction limitation was recorded, not changed.

**After the freeze.**
- No protocol deviation.
- No experiment was rerun.
- No code or criterion changed. The freeze check matched before and after the run.

## 8. What is and is not claimed

**Claimed (on this hardware, model and these synthetic workloads):**
1. **Exact and canonical deletion with provenance** (`prov`) is precise and free of over-deletion, but incomplete. Its recall is 0.60, and every probe still had forgotten material in the prompt.
2. **`append`** keeps current facts and stale-answer rates at `rebuild` level, at 0.43× reconstruction TTFT and 0.69× session latency. It costs historical accuracy, and it showed higher deleted-probe disclosure.
3. **The code-side temporal resolver** raises temporal accuracy from 0.59 (`meta`) to 0.85 without harming current-fact accuracy.

**Not claimed:**
- Complete or semantic deletion. G-L1 is NO-GO.
- Transfer of the L2 and L5 gains to LongMemEval. The external checks were uninformative.
- Any benefit of adaptive retention.
- Cache-hit rates beyond the server-reported cached-token counts.
- Any hardware power, temperature or GPU measurement.

**Limitations.**
- The synthetic templates were written by the same author as the systems. Held-out pools and phrasings are disjoint from dev but come from the same generator family.
- Each experiment has 16 users.
- One model and one machine.
- Extraction was outside the gate. For the Single Personal Agent evaluation, missed updates must be replayed inside their original long conversations (protocol §9).

## 9. Next

The project stops at the P3-L held-out gate for review.

**Proposed roadmap** (unchanged from the preparation plan):
1. multi-session cache contention;
2. Single Personal Agent integration;
3. multi-agent and orchestrator;
4. tool integration and controlled computer use;
5. cross-device generalization.

**Open items the results point to (for review, not started):**
- alias handling in semantic deletion;
- the `append` history and disclosure trade-off;
- transaction-time questions;
- update-aware extraction coverage.

**Unchanged:**
- Reactive and predictive resource management stays deferred until realistic workloads produce measurable contention (D1).
- No RL.
