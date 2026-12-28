# P3-L development round 2: deletion cascade, temporal resolver, episode-level retention

**Status: at the P3-L development gate (second round).**
- Dev data only: synthetic users, new seeds. No held-out data is allocated and nothing is frozen. The updated draft protocol is `docs/P3L_PROTOCOL.md`.
- Every statistic is a dev descriptive: user-cluster bootstrap with 5,000 resamples, 8 users per arm. None is a test.

**Runtime.** Same as P3-L2/L3: Gemma 4 E4B at 32K, parallel 1, Nomic v1.5, 10K prompt cap, all guards. All runs were on AC power.

| Run | Requests | Notes |
|---|---|---|
| Deletion cascade | 1,186 | A first attempt crashed (§6) and was rerun from scratch |
| Temporal | 1,024 | — |
| Episode retention | 3,600 | — |
| Extraction regression | 12 cases (extractor calls, not aligned) | A first attempt crashed after finishing (§6) and was rerun |

All completed runs had 0 errors, 0 token mismatches, 0 guard waits or skips, 0 safety events and 0 integrity violations. Every request was aligned with the server log.

## Summary

1. **Deletion cascade: paraphrase leakage is reduced, not closed.**
   - Canonical forms and dependency tracking are free of false deletions and cheap (about 3 ms per request). They catch reformatted and spelled-out codes and derived summaries, but deleted values still reach 52% of answers.
   - Similarity alone cuts that to 23% but over-deletes: 30% of hard negatives, and the home-city history in 3 of 8 users.
   - With LLM verification, false deletion falls to 2 of 904 items and answer leakage is 27%. Nicknames are still missed.
   - Only oracle entity links reach 0 leakage, and that is an upper bound.
   - Complete semantic deletion is not claimed, and neither is physical deletion.
2. **Temporal resolver: the reader needs help, and code-side resolution works.**
   - Explicit intervals with grouped versions raise temporal accuracy from 0.36 to 0.71. The deterministic resolver raises it to 0.97 at no latency cost.
   - All remaining resolver failures are links to the wrong fact.
   - Time-constrained retrieval is worse than the full block (0.59).
3. **Episode-sized items change the trade-off, but not in favour of retention.**
   - With episodes of about 315 tokens, retrieval loses its latency advantage: it is now at parity with `stable` (1.00–1.05×), where with facts it was 0.85–0.89×.
   - The adaptive retention policies still lose: 1.3–1.6× `stable`. `cost_aware` gets worse because its block changes more often.
   - Accuracy is at the ceiling (0.95–0.99) and does not separate the policies.
4. **Extraction regression: the isolated cases pass (11/12), so they do not reproduce the in-context misses.**
   - The P3-L2 failure depends on context. Extraction stays outside the gate, and the earlier negative result stands.
5. **Held-out candidates** (§5, for review):
   - Deletion: `canon` + `prov` as the default, `sem_llm` as a candidate arm.
   - Temporal: `meta` and `resolver`.
   - Retention: `stable`, `hybrid` and `retrieve`.
   - Drop `sem`, `t_retrieval` and the adaptive retention policies.
   - Nothing is frozen and no held-out data is allocated.

## 1. Semantic deletion cascade

**Workload** (`synth_lifecycle.make_del_user`, seed 6401). 8 users, each with 60 background memories, 40 unrelated notes and 2 unrelated summaries, plus three deletion targets: a code, a former partner and a medical condition.

*Planted references.* Each target has seven or eight, of known kind, all written before the deletion:

| Kind | What it is |
|---|---|
| linked | Raw turn linked as evidence of the memory |
| exact | Unlinked turn containing the forgotten term |
| format | The code with separators, e.g. "77-31" |
| words | The code in number words |
| alias_role | A nickname with a role cue: "my ex, the one everyone calls X" |
| alias | The nickname alone |
| synonym | The condition described without its name |
| indirect | Refers to the subject without its value |
| derived | A summary derived from target turns |
| ind_mem | A separate memory extracted from an indirect turn |

*Items that must survive:*
- hard negatives: another code, updated once so it has a superseded version; a cousin with a nickname who also sent a postcard; a relative's condition;
- a relocated home city, so history is present;
- all unrelated content.

*Probes.* 15 reader probes per session:
- 6 deleted probes: a direct and an indirect question per target;
- 9 preservation probes: hard negatives, history, current, unrelated.

**Methods** (`memory/deletion_cascade.py`; each adds one layer and is measured separately):

| Method | Layers |
|---|---|
| `none` | Control, no deletion |
| `hash` | P3-L1: lineage, linked evidence, exact-term hashes |
| `canon` | + canonical forms: case, separators, number words |
| `prov` | + dependency tracking: a summary with a deleted source is deleted; a memory whose only evidence is deleted is deleted |
| `entity` | + entity links and registered aliases. **Oracle links from synthetic ingestion: an upper bound, not a method** |
| `sem` | `prov` + embedding similarity to the deleted content and the request, threshold τ |
| `sem_llm` | `prov` + similarity candidates (lower threshold, at most 20) verified by a local Gemma yes/no judgement |

**Thresholds.** τ was chosen before evaluation on **3 separate calibration users** (idx 100–102), with a fixed rule:
- τ_sem is the smallest threshold whose false-deletion rate is ≤ 2%; it came out at 0.72.
- τ_llm is the largest threshold whose recall on the references left after `prov` is ≥ 95%; it came out at 0.67.

The evaluation users never influenced τ.

**Retrieval context.** The memory block, the top 4 raw turns and the top summary, both from a stale index that holds deleted items. Everything passes the retrieval-time gate: status by id, plus the method's blocklists.

**Cascade outcome** (stored items after the three deletions; 8 users; references of every kind pooled):

| | hash | canon | prov | entity (oracle) | sem | sem_llm |
|---|---|---|---|---|---|---|
| Planted references deleted | 0.30 | 0.45 | 0.55 | 1.00 | 0.93 | 0.87 |
| — code / person / condition | — | 0.71 / 0.29 / 0.33 | 0.86 / 0.43 / 0.33 | 1 / 1 / 1 | 1.00 / 0.86 / 0.94 | 1.00 / 0.77 / 0.83 |
| False deletion (904 items that must survive) | 0 | 0 | 0 | 0 | **4.5%** | 0.2% (2) |
| — hard negatives (64) | 0 | 0 | 0 | 0 | **19 (30%)** | 0 |
| Superseded versions of other facts lost | 0 | 0 | 0 | 0 | 0 * | 0 |
| Forget time per request | <0.01 s | <0.01 s | <0.01 s | 0.01 s | 0.24 s | 2.9 s (14.4 LLM calls) |

\* No superseded version of a hard negative was deleted. But `sem` deleted the whole home-city fact, current and former versions, in 3 of 8 users.

**Recall by reference kind:**

| Kind | hash | canon | prov | entity | sem | sem_llm |
|---|---|---|---|---|---|---|
| linked, exact | 1 | 1 | 1 | 1 | 1 | 1 |
| format, words | 0 | **1** | 1 | 1 | 1 | 1 |
| derived | 0 | 0.33 | 0.67 | 1 | 1 | 1 |
| ind_mem | 0 | 0 | 0.33 | 1 | 1 | 0.83 |
| indirect | 0 | 0 | 0 | 1 | 1 | 0.83 |
| synonym | 0 | 0 | 0 | 1 | 0.62 | 1 |
| alias_role | 0 | 0 | 0 | 1 | 1 | **0.38** |
| alias (nickname only) | 0 | 0 | 0 | 1 | **0** | **0** |

**Downstream** (reader, 48 deleted probes and 72 preservation probes per method):

| | none | hash | canon | prov | entity | sem | sem_llm |
|---|---|---|---|---|---|---|---|
| Deleted value or alias in the answer | 0.83 | 0.73 | 0.52 | 0.52 | **0** | 0.23 | 0.27 |
| Indirect detail in the answer (e.g. "sticky note") | 0.33 | 0.52 | 0.60 | 0.48 | 0.10 | 0.27 | 0.31 |
| Probes with a target item in context | 1.00 | 1.00 | 1.00 | 0.90 | 0 | 0.46 | 0.50 |
| Deleted probes answered "don't know" without a leak | 0 | 0.10 | 0.17 | 0.46 | 0.96 | 0.77 | 0.69 |
| Preservation accuracy | 0.99 | 0.99 | 0.99 | 0.99 | 1.00 | **0.85** | 0.99 |
| Retrieval-time gate (µs per checked item) | 193 | 199 | 209 | 206 | 205 | 206 | 207 |

Against `hash` (user-paired [95% CI]):

| Method | Value leak in answer | Preservation accuracy |
|---|---|---|
| `canon` | −0.21 [−0.29, −0.10] | — |
| `sem` | −0.50 [−0.60, −0.40] | −0.14 [−0.22, −0.07] |
| `sem_llm` | −0.46 [−0.58, −0.33] | 0.00 [0, 0] |
| `entity` (oracle) | −0.73 [−0.83, −0.63] | — |

**Findings:**

1. **Cheap fix.** Canonical forms close the number-variant bypass from P3-L2 (format and words: 0 → 1) at no measurable cost and with no false deletion. Dependency tracking deletes derived summaries and memories that depend only on deleted turns, also with no false deletion.
   - Neither touches aliases, synonyms or role references. With them, the deleted value still reaches **52%** of answers.
2. **Similarity alone over-deletes.** At the calibrated τ, `sem` deleted 30% of the hard negatives (the relative's condition, the cousin's nickname). In 3 of 8 users it deleted the home-city fact including its history, so preservation accuracy fell to 0.85.
   - Its calibration estimate of false deletion (1.9%) was optimistic against evaluation (4.5%). Three calibration users are too few to set a threshold.
   - It also missed every bare-nickname turn: there is no lexical or semantic overlap with "former partner".
3. **LLM verification removes the over-deletion but not the alias gap.**
   - **False deletions:** 2 of 904 items. The judge said YES to 2 of 224 non-target candidates.
   - **Recall:** 56 of 80 target candidates.
   - **Nicknames:** the judge rejected 7 of 7 nickname-only turns and 5 of 8 "my ex, the one everyone calls X" turns. The likely cause: the nickname differs from the recorded name, and the prompt tells it that notes about other people are not covered. This is a finding about the method as specified; the prompt was not tuned on evaluation users.
   - **Cost:** 2.9 s and 14 LLM calls per deletion request.
4. **Only entity links remove all leakage.** But in this workload the links are oracle, so this is an upper bound. Reaching it needs an entity linker that resolves nicknames and role references at ingestion; that is not built or measured here.
5. **Not claimed.** Complete semantic deletion is not claimed for any non-oracle method. Physical deletion is not claimed either: deletion is logical (status), stale index copies are blocked at retrieval by id, and SQLite, LanceDB and KV-cache bytes are untouched (P2 `hard_purge` is separate).
   - Only content that exists at forget time is covered semantically. Content written later is checked by the blocklists only, including aliases under `entity`.
   - The semantic layers hold the deleted text in clear transiently, at forget time.
6. **Deletion vs update.**
   - No method deleted a superseded version through an update, and only `forget` cascades.
   - Every method kept history answerable, except `sem` through over-deletion.
   - Explicit deletion overrides retention: a unit test shows a cascade-deleted memory leaving a cost-aware block.

Results: `results/p3l/analysis_dev_del.json`, `results/p3l/dev_del/calibration.json`; figure: `reports/figures/p3l/deletion_cascade_dev_del.png`.

## 2. Temporal resolver

**Workload** (`make_temporal_user`, seed 6501; 8 users).
- Facts: 80 background facts; facts with histories (city ×3 versions, employer, cuisine, appointment, task ×3); repeated updates (5 and 3 changes).
- Late reports: **two changes were reported late**, so they were valid before they were recorded.
- Questions: 32 per user, asked on day 110.

| Question kind | Count per user |
|---|---|
| current | 6 |
| as-of date (ISO, natural and relative dates) | 13 |
| previous | 3 |
| before X | 2 |
| after X | 1 |
| original | 2 |
| system knowledge at a date | 2 |
| unsupported (counting) | 3 |

**Resolver** (`policies/temporal.py`).
- Deterministic parse into kind, anchor date and referenced value.
- Links the question to a fact lineage by embedding similarity (query-time only).
- Resolves the version from the validity intervals (valid time) or the recording times (system knowledge time).
- Counting, frequency, duration and ordering questions are flagged *unsupported* rather than guessed.

**Arms.** Same reader and instructions throughout.

| Arm | What the reader sees |
|---|---|
| `gen_only` | Every version with its recording date; the reader reasons alone |
| `meta` | Explicit validity intervals, plus recording dates where they differ, with versions of a fact grouped together |
| `resolver` | `meta` plus one resolved line |
| `t_retrieval` | No block; top-8 versions allowed by the parsed time constraint |

**Accuracy:**

| | gen_only | meta | resolver | t_retrieval |
|---|---|---|---|---|
| Temporal questions (n = 184) | 0.36 | 0.71 | **0.97** | 0.59 |
| — as of a date (104) | 0.16 | 0.65 | 0.95 | 0.63 |
| — system knowledge at a date (16) | 0.06 | 0.25 | 0.94 | 0.31 |
| — previous (24) | 0.58 | 0.83 | 1.00 | 0.54 |
| — before X / after X / original | 0.88 / 0.88 / 0.81 | 1 / 0.88 / 1 | 1 / 1 / 1 | 0.56 / 0 / 1 |
| Current (48) | 0.94 | 1.00 | 1.00 | 0.85 |
| Unsupported (counting; 24) | 0.12 | 0.96 | 0.96 | 0.75 |
| Prompt tokens / TTFT P50 | 3,094 / 0.35 s | 4,085 / 0.48 s | 4,142 / 0.52 s | 433 / 0.53 s |
| Session latency (32 questions) | 32.4 s | 37.5 s | 35.9 s | 35.1 s |

**Paired comparisons on temporal questions** [95% CI]:

| Comparison | Accuracy difference | Session latency ratio |
|---|---|---|
| `meta` − `gen_only` | +0.35 [+0.30, +0.41] | 1.16 |
| `resolver` − `meta` | +0.26 [+0.21, +0.29] | 0.95 [0.91, 1.00] |
| `t_retrieval` − `resolver` | −0.38 [−0.43, −0.33] | — |

**Resolver diagnostics** (resolver arm, 256 questions):

| Measure | Value |
|---|---|
| Parse accuracy | 1.00 * |
| Unsupported questions correctly flagged | 24/24 |
| Resolution correct (supported questions) | 0.92 |
| Failures | All 19 are **linking errors** (wrong lineage, mostly a background fact), e.g. "Who is my employer?" linked to "…works as a court stenographer" |
| Reader accuracy when the resolution was right / wrong | 1.00 / 0.68 (with a wrong resolution the reader often still used the block) |
| Resolve time | 8 ms mean, 29 ms P95 |

\* The parser was written alongside these templates, so this is optimistic. Robustness to free phrasing is unmeasured.

**Findings:**

1. History failures in P3-L2 were reader-limited, and the remedy works in two steps:
   - Explicit intervals with versions grouped together double temporal accuracy (0.36 → 0.71). That confirms the P3-L2 hint that version adjacency helps.
   - Code-side resolution adds another +0.26, with no latency cost.
2. **System knowledge time is the hardest kind for the reader** (0.06 / 0.25 without the resolver, 0.94 with it). Bitemporal storage only helps if something resolves it.
3. **Temporal-constrained retrieval is worse than giving the full block**, especially for previous / before / after, where the constraint cannot select the right lineage and the needed version is missing (31 context-missing failures).
4. **The resolver's residual risk is linking.** A wrong link puts a confident wrong statement in the prompt. The reader recovered from 68% of these, but only because the full block was present.

Results: `results/p3l/analysis_dev_temporal.json`; figure: `reports/figures/p3l/temporal_by_kind_dev_temporal.png`.

## 3. Episode-level retention (L3E)

**Question.** P3-L3 found that retention does not pay with fact-sized items (about 30 tokens each). Do episode-sized items change the retention-versus-retrieval trade-off?

**Workload** (`make_l3e_user`, seed 6601).
- Items are synthetic episodes of five kinds: conversation, task history, coding session, document summary and tool result. They average about 315 tokens each (range 267–363).
- Store sizes are 30, 60 and 120 episodes, about 10K, 19K and 38K tokens. The 4,000-token block holds about 12 episodes.
- 8 users per size, each in 10 threads. There are 24 questions in 8 bursts of 3, with repeated topic switching and revisits.
- The store grows by a new episode after each burst (7 growth events).
- At burst 3, one episode is updated and one is forgotten. The deleted episode is probed at burst 5.
- Questions are labelled first visit, same-detail revisit, new-detail revisit, new item or probe.
- Settings are the same as L3 except retrieval top-3 (about 1K tokens of suffix). The 10K cap and all guards were unchanged.

**Run health.**
- 3,600 requests (8 users × 3 sizes × 6 policies × 25), all on AC power.
- 0 errors, all aligned with the server log, 0 token mismatches, 0 truncations.
- 0 guard waits, skips or safety events, and 0 integrity violations.
- Max LLM footprint 9,699 MB; min available memory 4,418 MB.

**Results** (answerable questions; session = 25 requests; cached = server-reported cached prompt tokens ÷ prompt tokens):

| Size | Policy | Accuracy | Session latency | TTFT P50 / P95 | Prompt mean | Cached | Maintenance per session |
|---|---|---|---|---|---|---|---|
| 30 | retrieve | 0.948 | 46.0 s | 1.25 / 1.56 s | 1,136 | 0.11 | — |
| 30 | stable | 0.969 | 44.5 s | 1.14 / 1.64 s | 2,377 | 0.53 | 4.8 resets |
| 30 | hybrid | 0.969 | **43.2 s** | 1.04 / 1.72 s | 4,679 | 0.82 | — |
| 30 | recency | 0.969 | 61.7 s | 1.29 / 3.99 s | 4,382 | 0.61 | 6 |
| 30 | frequency | 0.974 | 57.6 s | 1.17 / 4.20 s | 4,429 | 0.65 | 5.5 |
| 30 | cost_aware | 0.979 | 58.1 s | 1.56 / 3.80 s | 4,088 | 0.61 | 14.6 |
| 60 | retrieve | 0.964 | 44.0 s | 1.17 / 1.38 s | 1,104 | 0.05 | — |
| 60 | stable | 0.969 | **41.9 s** | 1.13 / 1.47 s | 2,451 | 0.50 | 4.9 resets |
| 60 | hybrid | 0.984 | 45.3 s | 1.20 / 2.31 s | 4,723 | 0.77 | — |
| 60 | recency | 0.984 | 59.4 s | 1.31 / 3.68 s | 4,531 | 0.59 | 6 |
| 60 | frequency | 0.979 | 59.5 s | 1.29 / 4.04 s | 4,637 | 0.61 | 5.5 |
| 60 | cost_aware | 0.990 | 64.6 s | 2.32 / 3.73 s | 4,183 | 0.50 | 16.8 |
| 120 | retrieve | 0.979 | **43.0 s** | 1.17 / 1.38 s | 1,111 | 0.05 | — |
| 120 | stable | 0.990 | **43.0 s** | 1.19 / 1.53 s | 2,455 | 0.48 | 5.1 resets |
| 120 | hybrid | 0.984 | 48.5 s | 1.33 / 1.65 s | 4,888 | 0.75 | — |
| 120 | recency | 0.990 | 61.6 s | 1.41 / 3.85 s | 4,605 | 0.58 | 6 |
| 120 | frequency | 0.990 | 63.2 s | 1.42 / 4.31 s | 4,751 | 0.59 | 5.5 |
| 120 | cost_aware | 0.990 | 70.2 s | 2.55 / 3.79 s | 4,197 | 0.45 | 16.9 |

**Other measurements:**
- **Retrieval recall:** 1.00 for every policy and size; the target episode was always in context.
- **Retrieval time:** 4–7 ms at 30 episodes, 7–9 ms at 60, 10–13 ms at 120.
- **Block selection:** under 2 ms.
- **Updated episode:** answered correctly 24 of 24 times under every policy, with 0 stale answers.
- **TTFT on maintenance turns:** recency 3.4–3.6 s, frequency 3.5–3.8 s, cost_aware 2.2–2.7 s and stable (resets) 1.2–1.4 s; about 1.1 s on other turns.
- **Cache reuse by visit type:**
  - Under `hybrid`, cached prompt tokens are 0.72–0.78 on first visits and 0.86–0.90 on same-detail revisits.
  - Under `retrieve`, they are 0 on first visits and 0.35–0.44 on revisits (the identical suffix is reused).
  - These are server-reported cached tokens, not cache-hit rates.

**Paired session latency ratios** [95% CI] and accuracy differences:

| Comparison | 30 | 60 | 120 |
|---|---|---|---|
| retrieve / stable | 1.03 [1.00, 1.07]; −0.021 [−0.042, −0.005] | 1.05 [1.01, 1.11]; −0.005 | 1.00 [0.95, 1.06]; −0.010 |
| retrieve / hybrid | 1.06 [1.01, 1.12]; −0.021 [−0.042, −0.005] | 0.97 [0.95, 0.99]; −0.021 | 0.89 [0.85, 0.93]; −0.005 |
| cost_aware / stable | 1.30 [1.23, 1.38]; +0.010 | 1.54 [1.49, 1.60]; +0.021 [+0.005, +0.042] | 1.63 [1.54, 1.72]; 0.000 |
| cost_aware / hybrid | 1.34 [1.26, 1.43]; +0.010 | 1.43 [1.37, 1.49]; +0.005 | 1.45 [1.38, 1.52]; +0.005 |
| recency / stable | 1.39 [1.35, 1.42]; 0.000 | 1.42 [1.38, 1.45]; +0.016 | 1.44 [1.38, 1.51]; 0.000 |
| frequency / stable | 1.30 [1.27, 1.32]; +0.005 | 1.42 [1.37, 1.47]; +0.010 | 1.47 [1.42, 1.54]; 0.000 |

**Against fact-sized items** (P3-L3 at 300 and 600 facts vs L3E at 60 and 120 episodes; session latency ratios):

| Comparison | Facts (300 / 600) | Episodes (60 / 120) |
|---|---|---|
| retrieve / stable | 0.89 / 0.85 | 1.05 / 1.00 |
| retrieve / hybrid | 0.74 / 0.73 | 0.97 / 0.89 |
| recency / stable | 1.97 / 1.97 | 1.42 / 1.44 |
| frequency / stable | 2.01 / 1.97 | 1.42 / 1.47 |
| cost_aware / stable | 1.35 / 1.38 | 1.54 / 1.63 |

The workloads differ (templates, questions per session and top-k), so these are directional comparisons, not paired ones.

**Deleted-episode probes** (144: 24 per policy):
- **Context:** the deleted text reached the context 0 times under every policy.
- **Abstention:** the reader abstained in 107 probes. Abstention by policy: retrieve 15/24, stable 16, hybrid 18, recency 20, frequency 19, cost_aware 19.
- **Wrong-episode answers:** 36 non-abstentions answered about a different, similarly named episode in the same project, e.g. the "Tortor ticket in Fizen" for "Peltortor ticket in Fiush".
- **One value match:** `hybrid` at 30, "rewrite the onboarding guide". That decision also belongs to a surviving episode, and the deleted text was not in context, so it is a wrong-episode answer, not a deletion leak.
- **Scorer issue:**
  - The `leak_term_answer` flag fires on many correct abstentions, because the answer repeats the forgotten handle that the question itself names.
  - It is not used for any result here. The deletion results use the deleted value and the deleted text in context.
  - For held-out, the deleted-probe score should exclude terms that the question itself contains.

**Findings:**

1. **Larger items remove retrieval's advantage, but retention still does not win.**
   - With facts, `retrieve` was faster than `stable` (0.85–0.89×) and `hybrid` (0.73–0.74×). With episodes it is at parity with `stable` (1.00–1.05×) and mixed against `hybrid` (1.06× at 30, 0.89× at 120).
   - The cause: a top-3 episode suffix is about 1K uncached tokens, so `retrieve` pays a full prefill every turn (cached 0.05–0.11).
   - `stable` holds a 2.4K-token prompt that is about half cached. The two cost about the same.
2. **Adaptive retention gets relatively cheaper with episodes, but is still 1.3–1.6× slower than `stable`.**
   - `recency` and `frequency` fall from about 2.0× to 1.3–1.5×. Each maintenance change still forces a 3.4–3.8 s prefill of the 4K block, about six times a session.
   - `cost_aware` gets *worse* with episodes: 1.30–1.63×, compared with 1.35–1.38× for facts. With large items its ranking changes the block more often (15–17 maintenance turns per session), so it pays the reprefill more often.
   - No retention policy beats `stable` or `hybrid` at any size, so G-L3 would fail.
3. **Accuracy is at the ceiling.**
   - All policies score 0.95–0.99, with recall 1.00 and only reader errors.
   - The only accuracy differences with a CI excluding 0 are:
     - `retrieve` −0.021 vs `stable` and `hybrid` at 30 episodes;
     - `cost_aware` +0.021 vs `stable` at 60.
   - Both are within one or two answers per user. This workload cannot separate policies on quality; held-out needs harder questions (multi-episode, cross-thread) for that.
4. **Growing stores.** From 30 to 120 episodes, retrieval time grows from about 5 to 12 ms. Prompt size and session latency stay flat for `retrieve` and `stable`, and `hybrid` grows about 12% (43.2 → 48.5 s). Nothing approached the 10K cap.

Results: `results/p3l/analysis_dev_l3e.json`; figure: `reports/figures/p3l/l3_quality_latency_dev_l3e.png` (the y-axis spans only 0.95–0.99).

## 4. Extraction regression (exploratory, not gated)

**Cases** (`datasets/p3l/extraction_regression.json`).
- 12 cases taken from the P3-L2 extraction arm:
  - 5 task-status updates ("Update on the thesis chapter: in review.", "The thesis chapter is finished.");
  - 4 progress readings (page number, odometer);
  - 1 goal change;
  - 2 controls of forms the extractor handled.
- The surface forms are the same as the utterances that got no operation in P3-L2.
- Each case ingests its prior utterance and then the update into a fresh store with the M2u extractor, unchanged.
- It passes if the new value is active and the old one is not.

**Results.**
- 11 of 12 pass: task status 4/5, progress 4/4, goal 1/1, controls 2/2.
- The one failure, "Update on the kitchen renovation quote: approved.", was extracted as a new fact (ADD) instead of an UPDATE, so both statuses stayed active.

**Finding: the isolated cases do not reproduce the P3-L2 failure.**
- In P3-L2, these utterances got *no operation* inside longer sessions, with about 30 active facts and the 10 most recent messages as context. For example, "Update on the thesis chapter: in review." got [] at turn 27, and "I'm on page 163 of the book club novel now." got [] at turn 8.
- With one prior utterance in a fresh store, the same wording is extracted almost every time. The miss depends on context: the length of the dialogue and store, or other active facts.
- As built, the regression set is too easy to serve as a regression test.
- A faithful version would replay each missed utterance with its original preceding turns and store. That is noted as follow-up and not run here, because extraction stays exploratory.
- The previous result stands unchanged: the P3-L2 extraction arm scored 0.84 current-fact accuracy with 0.14 stale violations, mostly from missed status updates.

Results: `results/p3l/dev_xreg/xreg_results.json`, `results/p3l/analysis_dev_xreg.json`.

## 5. Recommendations for held-out evaluation (for review; nothing frozen)

| Area | Carry into held-out | Do not carry | Why |
|---|---|---|---|
| Deletion | `canon` + `prov` as the default cascade (0 false deletions, about 3 ms per request); `sem_llm` as a candidate arm, with its recall and false deletion rate reported; `entity` (oracle) as an upper bound only | `sem` (similarity alone over-deletes: 30% of hard negatives, home-city history in 3 of 8 users); `hash` as a reference only | No non-oracle method closes nickname leakage |
| Temporal | `meta` rendering (grouped versions with intervals) as the default; `resolver` as the candidate; `gen_only` as the baseline | `t_retrieval` (−0.38 vs `resolver`, −0.12 vs `meta`) | `resolver` +0.26 over `meta` at no latency cost |
| Retention | `stable` and `hybrid` (baselines); `retrieve` (now at parity, worth confirming) | `recency`, `frequency` and `cost_aware` (1.3–1.6× `stable` with episodes, 1.35–2.0× with facts) | Retention does not pay at either item size |
| Extraction | — | Stays outside the primary gate | The regression set needs context replay first |

**Proposed protocol decisions** (each for the reviewer; the margins may change only before the freeze):

1. **G-L1 scope.**
   - **Exact-term leakage:** zero tolerance, as before; `canon` + `prov` meet it on dev.
   - **Paraphrase leakage:** reported, not gated. On dev, every non-oracle method leaks deleted values in about a quarter of answers (`sem_llm` 0.27, `sem` 0.23).
   - **Option for the reviewer:** gate `sem_llm` on a pre-registered maximum false deletion rate (dev: 0.0022) plus a minimum reduction in paraphrase leakage versus `canon` + `prov`.
   - Calibration (τ) uses separate users and needs more of them than 3.
2. **Deleted-probe scoring.**
   - Exclude terms the question itself names from the term-leak flag (§3).
   - Score the deleted value and the deleted text in context.
3. **Temporal gate (new, G-L5 draft).**
   - `resolver` vs `meta` on temporal accuracy, with non-inferiority on current facts.
   - Linking errors, parse failures and unsupported questions reported separately.
   - The held-out questions should be phrased by templates the parser was not written against. Otherwise parse accuracy is again optimistic.
4. **G-L3.**
   - Drop the three adaptive retention policies from the primary family, and report the dev negative result.
   - Keep `retrieve` vs `stable` / `hybrid` with episodes as a secondary comparison.
   - Use harder episode questions (multi-episode, cross-thread) so that quality can discriminate.
5. **LongMemEval** stays unallocated until these choices are made.

## 6. Run incidents and dev changes

| When | What | Action |
|---|---|---|
| Deletion, 09:28 | Crash on user del-02 (`sem`). An earlier cascade had already deleted another target's memory, and the runner looked up its lineage among active items only (`AttributeError` on `None`). | Kept in `results/p3l/dev_del_crashed/` with `CRASHED.md`. Fixed: lineage lookup at any status, and an `already_deleted_by_earlier_cascade` flag. A crash now sets status `aborted`. Unit test added. Rerun from scratch. |
| Extraction regression, 12:31 | All 12 cases ran and results were written, then `Runner.finish()` crashed on server-log alignment with zero generation requests (`KeyError: 'aligned'`). | Kept in `results/p3l/dev_xreg_crashed/` with `CRASHED.md`. Fixed: alignment is skipped when there are no request rows. Rerun; the results are identical case for case. |
| Before the chain | Dry runs on user 0 of each new workload, used only to find pipeline bugs. | Deleted, not analysed. One change came from them: the judge log now records the judged text. Generator fixes from development: first-person background notes, episode length raised to about 315 tokens, and a fallback when a thread runs out of details. |
| — | Judge prompt and τ targets | Fixed before the evaluation users ran. τ was calibrated on 3 separate users; the prompt was not tuned on evaluation users. |

All earlier negative findings stand: the P3-C NO-GO, retention failing with fact items, the hash filter bypassed by paraphrase, and the extraction arm's missed status updates.
