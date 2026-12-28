# P3-K Held-out Evaluation — Local Knowledge Store and Memory Integration

**Status:** complete (2026-12-20). Every frozen experiment ran once. **Decision: P3-K NO-GO under the frozen rule.** Two required gates failed:

- **H1, dense over lexical:** the improvement was not confirmed.
- **I1, history invalidation:** failed as specified. Diagnosis (§5.3) points to a defect in the ground-truth matcher, not a leak. The gate still counts as failed.

Every other required gate passed: H2, E2, G and I3.

Frozen inputs (commit `c64837a`):
- protocol: `docs/P3K_PROTOCOL.md` §8;
- design: `datasets/p3k/heldout_design.json`;
- hashes, including the held-out workload digest: `datasets/p3k/MANIFEST.json`.

`experiments/p3k/freeze.py check` passed before the first step. Nothing was tuned, re-run or re-scored after the held-out data was seen.

Analysis output: `results/p3k/heldout_analysis.json`, produced by the frozen `experiments/p3k/analyze_heldout.py`. The run log is `results/p3k/chain_heldout.log`.

---

## 1. Run health

| Step | Wall time | Requests | Errors / skips | Alignment | Power | Guard waits |
|---|---|---|---|---|---|---|
| k6det (deterministic lifecycle gate) | 21:04–21:06 | — | 0 | — | AC | — |
| k3 (SciFact test, 300 queries) | 21:06–21:10 | — | 0 | — | AC, 100% | — |
| k45 (16 users × arms A–E) | 21:10–23:32 | 1,920 | 0 / 0 | 1,920 / 1,920, 0 token mismatches | AC, 100% | 0 |
| k6gen (16 users × arms R/RI/RF) | 23:32–23:50 | 384 | 0 / 0 | 384 / 384, 0 token mismatches | AC, 100% | 0 |
| analysis | 23:50 | — | rc 0 | — | — | — |

Run conditions:
- Gemma 4 E4B, 32K context, parallel 1, temperature 0, 128 max tokens.
- caffeinate throughout; one generation model at a time.
- After every step, LM Studio was restored to qwen/qwen3-vl-8b (8192 context, parallel 4). This was confirmed with `lms ps` after the chain.

## 2. Gate summary

| Gate | Claim | Reference | Result | Pass |
|---|---|---|---|---|
| **H1** (Holm) | Dense nDCG@10 > lexical | lexical, same queries | +0.033 [−0.004, +0.070], p = 0.085, Holm p = 0.085 | **FAIL** |
| **H2** (Holm) | Memory-augmented doc query (A) > plain query (E) on combined questions | arm E | +0.517 [+0.409, +0.614], Holm p < 0.001 | PASS |
| **H3** (Holm) | Stable-memory block (B) lowers TTFT vs A | arm A | ratio 0.616× [0.608, 0.627], Holm p < 0.001 | PASS |
| E1 | Hybrid adds < 0.02 over dense | dense | hybrid_chunk +0.012 [−0.014, **+0.037**]; hybrid_doc +0.005 [−0.020, **+0.031**] | **FAIL** |
| **E2** | Dense P95 retrieval ≤ 100 ms at 10K chunks | — | 27.4 ms (end-to-end, including query embedding) | PASS |
| N1 | B non-inferior to A (−5 pp) | arm A | −4.9 pp [**−7.8**, −2.1] | **FAIL** |
| N2 | Routing gate (D) non-inferior to A (−5 pp) | arm A | −4.4 pp [**−7.3**, −1.6] | **FAIL** |
| N3 | Reassignment (C) vs A | arm A | reported only: 0.0 pp [−1.6, +1.6]; TTFT 1.04× | — |
| **G** | Lifecycle integrity on both backends | — | 0 removed/superseded returned, 0 dangling, 0 bad citations, 0 errors | PASS |
| **I1** | History invalidation: 0 post-event prompts carrying a changed value, 0 kept carrying entries | arm R | 12 prompts flagged (R: 42); 0 carrying entries kept | **FAIL** (see §5.3) |
| I2 | False invalidation ≤ 0.10 | — | RI 0.014 (user CI [0.000, 0.063]) | PASS |
| **I3** | 0 changed or unresolved citations under RI | arm R | RI 0 changed / 0 unresolved (R: 16 changed) | PASS |
| I4 | Invalidation overhead | — | reported: p50 8.4 ms per event | — |

The bolded gates are required for P3-K GO: H1, H2, E2, G, I1 and I3. Cluster unit:
- K4–K6 statistics use the user as the unit (n = 16): bootstrap over users plus an exact sign-flip test (2^16 assignments).
- K3 uses the query as the unit (n = 300).

Two scorers:
- The primary scorer is the normalised (markdown-unescaped) one.
- The raw scorer gives the same conclusions on every gate (§4).

## 3. K3 — Retrieval on SciFact test

The full level has 8,626 chunks; the 10K level has 10,015 chunks (the SciFact corpus plus synthetic fill). There are 300 test queries; the train split was used for development.

| Mode | nDCG@10 full | R@5 | R@10 | MRR@10 | nDCG@10 at 10K | Search P95 (ms) | End-to-end P95 at 10K (ms) |
|---|---|---|---|---|---|---|---|
| lexical (BM25) | 0.658 | 0.718 | 0.775 | 0.628 | 0.658 | 9.9 | 9.6 |
| **dense** (Nomic + FAISS Flat) | 0.691 | 0.753 | 0.824 | 0.658 | 0.691 | 3.1 | 27.4 |
| hybrid_doc (RRF) | 0.696 | 0.759 | 0.827 | 0.663 | 0.698 | 12.3 | 34.4 |
| hybrid_chunk (RRF) | 0.703 | 0.770 | 0.838 | 0.668 | 0.704 | 12.2 | 34.3 |

Query embedding takes 17 ms at p50 and 24 ms at p95, and dominates dense latency.

Findings:
- **H1 fails.** Dense leads lexical by +0.033 nDCG@10, but the 95% CI includes 0 (−0.004 to +0.070, p = 0.085). The development gap was +0.056 (CI +0.035 to +0.076) on train queries, so the advantage shrank on test.
- Secondary metrics point the same way:
  - Recall@10: +0.048 [+0.002, +0.094], excluding 0.
  - Recall@5: +0.036 [−0.011, +0.082].
  - MRR@10: +0.030 [−0.010, +0.069].
  - These are descriptive only, not confirmatory.
- **E1 fails.** Hybrid is ahead of dense by +0.005 (doc fusion) and +0.012 (chunk fusion). The CI upper bounds (+0.031 and +0.037) exceed the 0.02 margin, so "hybrid adds nothing practical" cannot be claimed. In development, hybrid was only +0.003 ahead. The direction of the effect is consistent but not significant (p = 0.38 for chunk fusion).
- **E2 passes** with a wide margin: 27 ms against the 100 ms limit.
- **Storage and memory:**

| | Full (8,626 chunks) | 10K (10,015 chunks) |
|---|---|---|
| chunks.jsonl | 13.2 MB | 15.1 MB |
| manifest | 3.2 MB | 3.3 MB |
| Open time | 0.30 s | 0.33 s |
| Footprint added on open | +99 MB | +112 MB |
| Process peak | 220 MB | 234 MB |
| Build time | 158 s (149 s embedding) | 24 s incremental (22 s embedding) |
| Build peak | 284 MB | 345 MB |

The FAISS index file is not included in the byte counts above.

## 4. K4/K5 — Memory and document integration (16 users, 384 questions per arm)

| Arm | Configuration | Accuracy | Accuracy (raw scorer) | Combined Q (MD) | M | D | N | Stale | TTFT gm (s) | e2e gm (s) | Prompt tokens | Cached fraction |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **A** | retrieve / 4096 / 25-75, expand query (primary) | **0.852** | 0.839 | 0.739 | 1.000 | 0.975 | 0.719 | 0.008 | 3.45 | 4.64 | 4,203 | 0.040 |
| B | stable memory + dynamic docs / 4096 / 50-50 | 0.802 | 0.789 | 0.614 | 0.990 | 0.988 | 0.813 | 0.008 | 2.13 | 3.16 | 3,108 | 0.269 |
| C | retrieve_reassign / 4096 / 25-75 | 0.852 | 0.836 | 0.727 | 1.000 | 0.975 | 0.781 | 0.005 | 3.60 | 4.77 | 4,338 | 0.040 |
| D | retrieve + routing gate | 0.807 | 0.794 | 0.659 | 0.906 | 0.988 | 0.875 | 0.005 | 2.08 | 3.09 | 2,788 | 0.065 |
| E | retrieve, plain doc query | 0.604 | 0.604 | 0.222 | 1.000 | 0.975 | 0.594 | 0.000 | 3.44 | 4.58 | 4,206 | 0.049 |

Column notes:
- The category columns give accuracy per question type: M = memory only, D = document only, N = neither.
- Cached fraction is LM Studio's reported `cached_tokens` divided by prompt tokens, averaged per request.

Paired comparisons with A as reference (user-level CIs):

| Comparison | Accuracy (pp) | TTFT ratio | e2e ratio | Δ cached fraction | Prompt tokens |
|---|---|---|---|---|---|
| A − E (H2, MD only) | **+51.7 [+40.9, +61.4]** | — | — | — | — |
| B − A | −4.9 [−7.8, −2.1]; MD −12.5 [−18.2, −7.4] | 0.616× | 0.680× | +0.229 | 0.739× |
| C − A | 0.0 [−1.6, +1.6] | 1.043× | 1.028× | +0.000 | 1.032× |
| D − A | −4.4 [−7.3, −1.6]; M −9.4 [−15.6, −4.2] | 0.603× | 0.667× | +0.025 | 0.663× |

Gate calibration on users 100–103 (80 questions):
- memory threshold 0.610, balanced accuracy 0.77;
- document threshold 0.663, balanced accuracy 1.00.

Findings:
- **The memory-augmented document query is the main positive result (H2).** On combined questions it raises accuracy from 0.22 to 0.74: the plain query finds the document on only 18% of them, versus 74% with the expanded query. This replicates the development result (+0.58) on unseen users.
- **The stable-memory block halves cost but is not non-inferior (N1 fails).**
  - The gain is real: TTFT 0.62×, end-to-end 0.68× and +23 pp cached tokens (H3 passes).
  - The cost: −4.9 pp overall, with the CI lower bound at −7.8 pp, past the −5 pp margin.
  - The loss is concentrated in combined questions (−12.5 pp), where the 50/50 split leaves fewer document tokens (2.0K vs 3.0K).
  - B stays a latency/quality trade-off, not a drop-in replacement.
- **The routing gate is not non-inferior (N2 fails).** Wrongly skipping memory costs −9.4 pp on memory-only questions. The development borderline result (−1.9, CI to −5.0) did not hold up. The gate stays off by default, as decided before the freeze.
- **Budget reassignment (C)** gives no accuracy change and is about 4% slower. This confirms the development finding that reassignment is not needed.
- **Stale answers** are ≤ 0.8% in every arm. After a memory update, accuracy was 1.00 and stale answers 0 in every arm (questions asked after an update, M3b).
- **Scorer:** the raw scorer lowers A by 1.3 pp and changes no decision. The development scores are preserved unchanged.

## 5. K6 — Document lifecycle and history invalidation

### 5.1 Deterministic integrity gate (G): PASS
- **Seeds:** corpus 8651, stress 8661; working-context users 200–215.
- **Both backends** (FAISS and LanceDB):
  - 200 stress events each; 637,020 (FAISS) and 549,900 (LanceDB) probe hits;
  - 0 removed or superseded chunks returned, 0 dangling references, 0 bad citations, 0 errors;
  - disk consistent after sync;
  - all 22 (FAISS) and 18 (LanceDB) crash states recovered, with crash children exiting rc 77 as designed;
  - residue removed by compaction.
- **Working contexts:**
  - Under the rebuild rule, 0 non-live document items were in prompts or resident.
  - The naive rule kept 148 non-live items resident, but none reached a prompt.

### 5.2 Generative lifecycle sessions (16 users × 8 turns; one update and one removal per user)
Arms: R = no history invalidation; RI = invalidate on update and removal; RF = RI plus explicit forget on removal.

| | R | RI | RF |
|---|---|---|---|
| Accuracy (raw scorer) | 0.602 (0.523) | 0.633 (0.555) | 0.648 (0.570) |
| Stale answers (all from history) | 12 | **0** | **0** |
| Answers carrying a changed value | 12 | **0** | **0** |
| MD3r (asked after removal): accuracy / stale | 0.06 / 0.69 | 0.38 / 0.00 | 0.44 / 0.00 |
| Post-event prompts carrying a ground-truth changed value (I1 metric) | 42 / 96 | 12 / 96 | 12 / 96 |
| Post-event prompts with disclosed unsupported changed tokens | 42 | **0** | 17 (see below) |
| Citations: changed / unresolved | 16 / 0 | **0 / 0** | **0 / 0** |
| Citations resolving to the current version after an event | 0.84 | 1.00 | 1.00 |
| Invalid-citation rate | 0.133 | 0.016 | 0.016 |
| History entries checked / dropped | — | 103 / 22 | 103 / 24 |
| Carrying entries kept | — | **0 / 18** | **0 / 18** |
| Unrelated entries dropped (false invalidation) | — | 1 / 71 = 0.014 | 3 / 71 = 0.042 |
| Non-live document items in the working context | 0 | 0 | 0 |
| Event processing p50 (update / remove), ms | 48 / 10 | 14 / 12 | 13 / 12 |
| Invalidation alone p50 (max), ms | — | 8.4 (12.9) | 8.1–8.4 (11.1) |

What the table shows:
- **Stale answers came only through conversation history.** Without invalidation, the model repeats removed or superseded content from its own earlier answers: 69% stale on the post-removal question. RI and RF remove this completely.
- **Why entries were dropped:** under RI, 22 for citing changed content and 18 for restating unsupported content. RF adds 13 for restating a forgotten value.
- **Citations:** none in RI or RF pointed to changed content. Six cited unchanged chunks of an older document version, and all six resolved to the current version.
- **False invalidation** is low: RI 1 of 71 unrelated entries; RF, being stricter, 3 of 71. This meets I2 with a wide margin.
- **Overhead:** about 8 ms per event. Reconstruction cost is a history re-check plus a prompt rebuild, with no re-embedding.

### 5.3 Why I1 failed (post-hoc diagnosis; the gate result stands)
I1 requires that no post-event prompt contains any ground-truth changed value. Under both RI and RF, 12 prompts matched: 3 per user for exactly four users (k-202, k-207, k-210, k-213), on every turn after the removal.

After the run, I checked these 12 prompts against the stored synthetic stores:
- For all four users (and only them), the removed document's ground-truth value list contains a short number: '29', '25', '13' or '28'.
- The frozen matcher (`k45._carries`) matches whole words but allows a preceding '-'. The number therefore matches the day field of a personal-memory date stamp such as `[2026-01-29]`.
- No other user has such a collision, and the disclosure check (unsupported changed tokens) found **0** tokens in all RI prompts.
- Prompt texts are not stored, so this is an inference from the stores and the counts, not a direct read of the prompts. The evidence still fits exactly.

This is a defect in the ground-truth value list and its matcher (short numeric attributes), not evidence that removed content was reintroduced. **The frozen rule still counts the gate as failed.** It is not reclassified, and neither the matcher nor the analysis was changed for this report.

Fixing it would mean excluding non-distinctive numeric values (or date contexts) from the ground truth. That fix would be a new criterion and needs a fresh evaluation.

### 5.4 Other lifecycle observations
- **RF's 17 "disclosed" prompts:** in forget mode, every value-like token of the removed document counts as forgotten, even when other live documents state it. The flagged tokens were generic values also present in live documents, such as `q4_k_m`, `bf16`, `int4`, `nf4` and years.
- **Explicit forget scope:** it scrubs conversation history only. It does not, and cannot, remove the same fact from other live documents or from memory.
- **No deletion claim:** this is not semantic or physical deletion. Removed chunk records stay in the JSONL until compaction; the FAISS and SQLite pages are not securely erased; LM Studio's KV cache is not addressable.
- **k6gen latency is confounded:** the arms ran R → RI → RF for each user, so RI and RF reused LM Studio's prefix cache from R's nearly identical prompts (cached fraction 0.94–0.96 vs 0.28). Their lower TTFT (0.40–0.44 s vs 1.90 s) is a carry-over effect, not a benefit of invalidation, and is not claimed.
- In k45, cross-arm reuse was small: cached fraction 0.04–0.07 for A, C, D and E.

## 6. Resource measurements (measured)

| Quantity | Value | Source |
|---|---|---|
| Generation model footprint (Gemma 4 E4B, 32K) | ~8.0 GB footprint (lifetime max 8.0 GB) | process footprint |
| System available memory at run start | 12.2 GB (k3); ~6.1 GB available after the LLM loaded (k6gen) | vm_stat guard |
| Knowledge store (10K chunks) | +112 MB on open, 234 MB process peak | §3 |
| Retrieval latency, dense, at 10K | p50 19 ms / P95 27 ms (search alone P95 3 ms) | §3 |
| Context build (A) | p50 23 ms / P95 35 ms, including query embedding | k45 |
| TTFT / end-to-end (A) | 3.45 s / 4.64 s geometric mean; TTFT P95 4.35 s | k45 |
| Cached tokens | from LM Studio `cached_tokens` only; A 4.0%, B 26.9% | k45 |
| Invalidation overhead | 8 ms p50 per document event | §5.2 |

Not measured: GPU utilisation, temperature, power and internal KV-cache hit rate.

## 7. Decisions

**P3-K overall: NO-GO under the frozen rule.** H1 and I1 failed. The individual claims:

| Claim | Decision |
|---|---|
| Local dense store meets the latency budget (E2) | **GO**: 27 ms P95 at 10K chunks, about 112 MB resident. |
| Dense retrieval beats lexical on held-out data (H1) | **Not confirmed.** The direction holds (+0.033 nDCG, +0.048 R@10), but it is not significant at n = 300. |
| Hybrid gives no practical gain (E1) | **Not established.** A gain of up to +0.037 cannot be excluded. Hybrid stays an option, not rejected. |
| Memory-augmented document query (H2) | **GO**: +52 pp on combined questions. This is the strongest P3-K result. |
| Stable-memory block as the default (H3 / N1) | **NO-GO as the default.** TTFT 0.62× is confirmed, but accuracy −4.9 pp (CI to −7.8) is not non-inferior. It stays a documented latency trade-off. |
| Routing gate (N2) | **NO-GO**: −4.4 pp (CI to −7.3). |
| Budget reassignment (N3) | Not needed: 0 pp change, +4% latency. |
| Lifecycle store integrity (G) | **GO**. |
| History invalidation removes stale reintroduction (I1 / I2 / I3) | I1 **FAIL** as frozen (the matcher defect in §5.3). I2 and I3 pass. Zero stale answers, zero carrying entries kept and zero changed citations: these are reported findings, not the passed gate. |

The configuration still recommended for a follow-up is the primary arm A. Before any new claim, the following need a **new pre-registered evaluation** on fresh data:
- a larger retrieval test (for H1 and E1);
- a fixed ground-truth matcher (for I1).

Neither may be re-scored on these held-out data.

## 8. Limitations
- **Synthetic workload:**
  - The memory and document sessions are synthetic; there are 16 held-out users, with 8 lifecycle turns each in K6.
  - SciFact is the only real retrieval set, with 300 test queries.
- **One machine, one runtime:** MacBook Air M5 with LM Studio MLX and a single small model, Gemma 4 E4B.
- **Each experiment ran once.** Latency is shown as geometric means without repeat-run variance.
- **Ground-truth matcher defect** (§5.3) and k6gen cross-arm cache carry-over (§5.4).
- **Deletion:** neither complete semantic deletion nor physical deletion is claimed (§5.4).
- **Cache metrics:** cached tokens come only from what the runtime reports; KV-cache residency and eviction are not observable.

## 9. Artifacts
- `results/p3k/heldout_k3/`, `heldout_k45/`, `heldout_k6det/`, `heldout_k6gen/`: annotated rows, raw responses, alignment, preflight and status. The samples and raw request files are gzipped; the synthetic per-user stores are not committed.
- `results/p3k/heldout_analysis.json`: every number in this report.
- `results/p3k/chain_heldout.log` and `console_heldout_*.log`.
