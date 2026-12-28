# P3-K3 — Retrieval development on BEIR SciFact (dev split only)

Date: 2026-12-20. Commit base: `9cb131a`. Machine: MacBook Air M5, 24 GB, on AC power throughout (guard records 100% at
start and end). Code: `experiments/p3k/k3.py`. Raw data: `results/p3k/k3_dev/results.json`, `rows_<level>.jsonl`
(one row per query with per-mode metrics and timings). Run: 12:35–12:39, wall time 251 s, rc 0. LM Studio was
restored afterwards (chain log line `RESTORED k3 qwen=1`).

**What was not done.** The official SciFact **test** split was not loaded. `datasets/scifact.load("test")` raises
unless `allow_test=True`, and no code passes that flag. All numbers here come from the 809 official **train** queries,
which serve as the development set.

## 1. Summary

| | lexical (BM25) | dense (Nomic + FAISS) | hybrid_doc | hybrid_chunk |
|---|---|---|---|---|
| nDCG@10, full corpus (8,626 chunks, 809 queries) | 0.662 | **0.718** | 0.721 | 0.721 |
| Warm end-to-end P95 (ms) | 9.5 | 26.4 | 33.8 | 33.7 |

- **Selected default: `dense`.** The best mode is hybrid_chunk. Dense is 0.003 nDCG@10 below it (95% CI −0.012 to +0.018), which is inside the draft margin of 0.02. Dense is also cheaper: there is no BM25 pass, its P95 is 7 ms lower, and it needs no BM25 index in RAM. Hybrid was not preferred automatically, as instructed.
- **Dense beats lexical clearly:** +0.056 nDCG@10 (CI +0.035 to +0.076, sign-flip p < 0.001).
- **Every mode meets the 100 ms P95 limit by a wide margin.** Dense end-to-end time is mostly query embedding: about 18 ms of about 20 ms at P50. The FAISS search itself takes 1.7 ms (P50) to 2.7 ms (P95).
- **The upper CI bound for hybrid over dense (+0.018) is below the margin (0.02).** The development data therefore support "no practically relevant gain from hybrid" here, not merely "no significant gain". This is one development split. The held-out test must confirm it before anything is claimed.

## 2. Dataset, licence, checksums, attribution

Source: Hugging Face BEIR redistribution, downloaded 2026-12-20. The full record is in
`datasets/p3k/scifact_manifest.json`. `scifact.verify()` re-checks every SHA-256 before each use.

| Item | Value |
|---|---|
| `BeIR/scifact` revision | `b3b5335604bf5ee3c4447671af975ea25143d4f5` (last modified 2026-04-09) |
| `BeIR/scifact-qrels` revision | `2938d17dc3b09882fdb8c12bbbe2e2dc0e75a029` (last modified 2022-10-23) |
| corpus.parquet sha256 | `243324b3…dc4f45` (4,469,916 B) |
| queries.parquet sha256 | `1c37956c…2a9034` |
| qrels train / test sha256 | `a53f2114…1acf1d` / `0864bb98…21284c` |
| Counts | 5,183 abstracts; 1,109 queries; train: 809 queries and 919 qrels; test: 300 queries and 339 qrels; binary relevance; no query overlap between train and test |
| Licences | Claims and annotations CC BY 4.0. Abstracts ODC-By 1.0 (from S2ORC). Upstream code Apache 2.0. BEIR redistribution CC BY-SA 4.0. |
| Attribution | Wadden et al., *Fact or Fiction: Verifying Scientific Claims*, EMNLP 2020. Thakur et al., *BEIR*, NeurIPS 2021 Datasets and Benchmarks. |
| Redistribution | The data files are not committed (`data/` is git-ignored). Only the manifest and derived metrics are committed. |

**Was any baseline trained on SciFact or related data?**
- **BM25:** implemented in this repository, with no training.
- **nomic-embed-text-v1.5:**
  - SciFact is not listed among its pretraining or fine-tuning datasets (arXiv 2402.01613, Table 3 and Appendix B, Table 7), but the report does not state any explicit exclusion or decontamination.
  - S2ORC title–abstract and related pairs **are** in the weakly supervised pretraining mixture. SciFact's abstracts come from S2ORC, so the *documents* (not the claims or labels) may have been seen during pretraining.
  - The fine-tuning data include other BEIR training sets: MS MARCO, NQ, NLI, FEVER and HotpotQA.
  - The report describes v1; we assume the same applies to v1.5.

  The dense scores may therefore be optimistic compared with a truly unseen corpus. This is a limitation of the comparison, not a defect found in it.

**Nomic input format** (verified on the model card): queries are embedded as `search_query: <text>` and documents as `search_document: <text>`. The chunk text embedded is `title | section` plus a newline and the chunk text. The section is dropped when it equals the title, so the text never reads "T | T". LM Studio loads the model at a context of 2048. Chunks are at most 1,200 characters, well under that limit.

## 3. Method

- **Documents:** each SciFact abstract is written as `{id}.md` containing `# title` and the text. They are ingested by the P3-K2 pipeline with default chunk parameters (max 1,200 chars, min 200, paragraph-aware, overlap of one unit capped at max/4). The full corpus gives 8,626 chunks.
- **Document-level evaluation with the official labels:**
  - each mode retrieves its top 100 chunks;
  - the chunk ranking becomes a document ranking by each document's best chunk rank, so each document appears once;
  - nDCG@10, Recall@5, Recall@10 and MRR@10 are computed over documents, using binary qrels.
- **Modes:**
  - `lexical`: in-repo BM25 (k1 1.2, b 0.75; no stemming).
  - `dense`: Nomic, then a FAISS IndexFlatIP over L2-normalised vectors.
  - `hybrid_doc`: reciprocal-rank fusion (k = 60) of the two *document* rankings.
  - `hybrid_chunk`: RRF of the two *chunk* rankings, then aggregated to documents.
- **Scale levels (real documents):**
  - The 100, 1K and 5K levels are subsets. Train queries are added in a fixed shuffled order (seed 8511) while their relevant documents fit within 30% of the chunk target. The rest is filled with documents that are not relevant to any train query (seed 8521 + target).
  - "Full" is the whole corpus with all 809 queries.
  - "10000" is the full corpus plus 128 synthetic filler documents (1,388 chunks, seed 8531). These are distractors only and never relevant.
- **Random-vector scaling is kept separate.** It is the P3-K1/K2 smoke result (`results/p3k/dev_smoke`, report §5a): at 10K random vectors, FAISS took 0.41 ms per search against 3.8 ms for LanceDB. Those vectors had no text and their timings measure index mechanics only. They are not mixed with the real-document levels here.
- **Timing:**
  - Each level is evaluated in a fresh worker process.
  - "Warm" excludes each level's first query, which is reported separately as `cold_e2e_ms`.
  - Query embedding is timed per query through LM Studio, with no cache.
  - End-to-end time is query embedding plus search plus aggregation (plus fusion for hybrid).
- **Statistics:**
  - Paired per-query differences, 5,000 bootstrap resamples (seed 0) for the 95% CI, and a Monte Carlo sign-flip test with 10,000 resamples.
  - Five comparisons, unadjusted. With Holm correction over these five, the significant/non-significant split is unchanged: p ≈ 1e-4 against p ≥ 0.67.
- **Selection rule** (draft protocol §4, unchanged since before the run):
  - modes with warm end-to-end P95 ≤ 100 ms are eligible;
  - the best is the one with the highest full-level dev nDCG@10;
  - among modes within 0.02 of the best, the cheapest wins (lexical < dense < hybrid).

## 4. Quality by level

| level | docs (synthetic) | chunks | queries | mode | nDCG@10 | R@5 | R@10 | MRR@10 |
|---|---|---|---|---|---|---|---|---|
| 100 | 67 (0) | 100 | 35 | lexical | 0.865 | 0.857 | 0.914 | 0.850 |
| | | | | dense | **0.986** | 1.000 | 1.000 | 0.981 |
| | | | | hybrid_doc | 0.900 | 0.914 | 0.971 | 0.878 |
| | | | | hybrid_chunk | 0.900 | 0.914 | 0.971 | 0.878 |
| 1000 | 608 (0) | 1,001 | 299 | lexical | 0.806 | 0.857 | 0.893 | 0.779 |
| | | | | dense | 0.848 | 0.894 | 0.920 | 0.825 |
| | | | | hybrid_doc | 0.863 | 0.886 | 0.930 | 0.843 |
| | | | | hybrid_chunk | **0.864** | 0.890 | 0.933 | 0.842 |
| 5000 | 3,010 (0) | 5,000 | 809 | lexical | 0.697 | 0.766 | 0.810 | 0.667 |
| | | | | dense | 0.759 | 0.818 | 0.857 | 0.735 |
| | | | | hybrid_doc | **0.761** | 0.822 | 0.861 | 0.736 |
| | | | | hybrid_chunk | 0.760 | 0.821 | 0.866 | 0.733 |
| full | 5,183 (0) | 8,626 | 809 | lexical | 0.662 | 0.716 | 0.788 | 0.629 |
| | | | | dense | 0.718 | 0.779 | 0.833 | 0.687 |
| | | | | hybrid_doc | 0.721 | 0.785 | 0.837 | 0.690 |
| | | | | hybrid_chunk | **0.721** | 0.786 | 0.839 | 0.690 |
| 10000 | 5,311 (128) | 10,014 | 809 | lexical | 0.662 | 0.716 | 0.787 | 0.629 |
| | | | | dense | 0.718 | 0.779 | 0.833 | 0.687 |
| | | | | hybrid_doc | 0.720 | 0.785 | 0.837 | 0.689 |
| | | | | hybrid_chunk | **0.721** | 0.785 | 0.838 | 0.690 |

Paired differences in nDCG@10 at the full level (the selection level):

| comparison | Δ | 95% CI | sign-flip p |
|---|---|---|---|
| dense − lexical | +0.056 | [+0.035, +0.076] | < 0.001 |
| hybrid_doc − dense | +0.003 | [−0.012, +0.018] | 0.71 |
| hybrid_chunk − dense | +0.003 | [−0.012, +0.018] | 0.67 |
| hybrid_doc − lexical | +0.058 | [+0.044, +0.073] | < 0.001 |
| hybrid_doc − hybrid_chunk | −0.000 | [−0.005, +0.004] | 0.89 |

**Reading:**
- **Quality across levels is not a scaling curve.** Each subset has its own query set and distractors, and the small subsets are easier. Only comparisons between modes *within* a level are valid.
- **Hybrid hurts at 100 chunks:** it scores 0.900 against 0.986 for dense, because the weaker lexical ranking pulls good dense ranks down. From 1K upwards hybrid is level with or slightly ahead of dense. The largest gap, +0.016 at 1K, is still below 0.02.
- **The two fusion points (document vs chunk) are indistinguishable.**
- **The 128 off-domain synthetic filler documents do not change quality** (full vs 10000). They are easy distractors, so this is not evidence of robustness to in-domain growth.
- **Our BM25 is not the BEIR BM25 baseline.** It has no stemming, a simple stop list, our tokenizer and our chunking. The published BEIR BM25 (Elasticsearch) figures for SciFact are on the *test* split with whole documents, and our numbers must not be compared with them.

## 5. Latency (warm; ms)

| level | lexical search P50/P95 | dense search P50/P95 | query embedding P50/P95 | dense e2e P50/P95 | hybrid_chunk e2e P50/P95 | cold dense e2e |
|---|---|---|---|---|---|---|
| 100 | 0.1 / 0.1 | 0.2 / 0.5 | 9.2 / 11.7 | 9.5 / 12.2 | 9.6 / 12.4 | — |
| 1000 | 0.6 / 1.5 | 0.8 / 1.0 | 18.4 / 20.9 | 19.2 / 21.8 | 20.0 / 22.7 | — |
| 5000 | 3.1 / 6.8 | 1.5 / 2.3 | 19.2 / 22.6 | 20.8 / 24.2 | 24.3 / 29.5 | — |
| full | 3.7 / 9.5 | 1.7 / 2.7 | 18.4 / 24.2 | 20.2 / 26.4 | 23.9 / 33.7 | 28.6 |
| 10000 | 4.4 / 10.9 | 2.2 / 3.3 | 19.2 / 22.3 | 21.5 / 24.6 | 26.0 / 33.6 | — |

- **FAISS flat search grows slowly with size:** 2.2 ms P50 at 10K chunks.
- **BM25 grows faster.** Our pure-Python BM25 takes 4.4 ms P50 and 10.9 ms P95 at 10K. It is the reason hybrid costs more than dense, and it is the fastest-growing cost.
- **Query embedding is the floor for dense, at about 18–19 ms.** It does not depend on index size. The 100-level value (9 ms) is lower, probably because those 35 queries are shorter on average; we did not investigate.
- The cold first query added 2–9 ms.
- **What these timings cover:** LM Studio had only the embedding model loaded. Concurrency with a generation model was not part of K3. K4/K5 measure retrieval inside the full pipeline.

## 6. Resources

| level | chunks | build s | embedding s | vectors | chunks.jsonl | manifest | build peak | open s (of which BM25) | open Δ footprint | eval peak |
|---|---|---|---|---|---|---|---|---|---|---|
| 100 | 100 | 0.0 | cached | 0.3 MB | 0.2 MB | 0.04 MB | 208 MB | 0.00 (0.00) | +1 MB | 120 MB |
| 1000 | 1,001 | 0.2 | cached | 3.1 MB | 1.5 MB | 0.37 MB | 220 MB | 0.05 (0.05) | +13 MB | 132 MB |
| 5000 | 5,000 | 1.0 | cached | 15.6 MB | 7.7 MB | 1.85 MB | 284 MB | 0.18 (0.16) | +57 MB | 178 MB |
| full | 8,626 | 146.9 | **138.3 (measured)** | 26.9 MB | 13.2 MB | 3.19 MB | 284 MB | 0.30 (0.23) | +99 MB | 222 MB |
| 10000 | 10,014 | 20.3 | 17.9 (1,388 new chunks measured; 8,626 cached) | 31.2 MB | 15.1 MB | 3.30 MB | 346 MB | 0.35 (0.28) | +113 MB | 235 MB |

- **Embedding throughput, measured on the full build:** 8,626 chunks in 138.3 s, about 62 chunks/s (batch 32, via LM Studio). The subset builds reused cached vectors from the full build, so their build times measure indexing only.
- **Footprints:**
  - The values are worker-process `phys_footprint`, with library imports done before the baseline sample.
  - "Open Δ" is the increase from opening the store: the vectors, the live chunk texts and the in-memory BM25.
  - At 10K that increase is +113 MB, of which the FAISS index is about 31 MB. The rest is chunk text, BM25 postings and Python object overhead.
  - **The dominant RAM cost at 10K is the BM25 index and the chunk text, not the vectors.** The `dense` default could skip building BM25 at open, which would save part of the 0.28 s and an estimated few tens of MB. This has not been implemented or measured yet; it is recorded as an option.
- **All loads were from the OS page cache** (resident fraction 1.00 before open at every level). Open times are therefore *warm-file* times, not cold-disk times. A cold-disk load was not forced, because that would mean purging the page cache, which we avoid.
- **RAM requirement:** FAISS IndexFlatIP needs the complete index in RAM (768 × 4 B per vector, about 3 KB per chunk). FAISS's mmap flag gave no saving for this index type (K1/K2 §5a). At 10K chunks the knowledge store adds about 113 MB to the process. This is small next to the 24 GB machine and the 5–8 GB generation models. Scaling is linear, so about 1.1 GB would be expected at 100K chunks, but that was not measured.

## 7. Limitations

- **One development split.** The selection rests on train queries only. The test split is locked until the freeze.
- **The training overlap with S2ORC (§2) may inflate dense scores compared with lexical.**
- Our BM25 is not a tuned production BM25 (§4). A stemmed or Elasticsearch BM25 might narrow the dense–lexical gap.
- SciFact abstracts are short (most give 1–3 chunks), so the step that aggregates chunks into documents is barely exercised. The synthetic K4–K6 corpora have long multi-section documents.
- The 10K level is reached with off-domain synthetic filler. No in-domain corpus of 10K real chunks was available without adding a second dataset.
- Warm page cache only; one machine; no concurrent generation.

## 8. Recommendation for the held-out run (to be frozen in the protocol)

- **Retrieval default: `dense`** (Nomic v1.5 with search prefixes, FAISS IndexFlatIP, top 100 chunks aggregated to documents).
- **Margin:** keep nDCG@10 margin = 0.02 and P95 ≤ 100 ms as the final values. They were not changed after seeing the results.
- **Held-out confirmation:** one run on the 300 official test queries, full corpus, all four modes. Report the same paired comparisons. The decision is confirmed if dense stays within 0.02 of the best mode, judged by the point estimate under the unchanged rule. The CI is reported alongside.
- **Not to be re-tuned before the test run:** k1, b, the RRF k, CH = 100, and the chunk parameters.
