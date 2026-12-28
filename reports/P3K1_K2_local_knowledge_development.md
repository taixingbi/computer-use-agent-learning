# P3-K1/K2: local knowledge store, development

**Outcome.** The lightweight document knowledge store is implemented, tested and smoke-measured on dev synthetic documents. The project stops at the P3-K development gate for review.

**What exists.**
- A separate local store, with personal long-term memory unchanged. It holds the original files, JSONL chunks, a persistent FAISS index and a JSON manifest.
- TXT, Markdown and text-PDF ingestion: discovery, extraction, chunking, local embedding, incremental sync, duplicate detection, update with embedding reuse, removal, and citations.
- Lexical, dense and hybrid retrieval.

**Tests.** 25 unit tests and 2 integration tests (both backends) pass; the full suite is 245 tests.

**Storage decision.** FAISS flat, in RAM, for documents. LanceDB was evaluated first, as asked: at 10K vectors it is about 9× slower to search and uses about 3× the footprint (§5). LanceDB stays the LTM index, unchanged.

**Run conditions.** MacBook Air M5 (24 GB), AC power, battery 100% throughout. Only the embedding model was loaded in LM Studio: Nomic v1.5, 84 MB, no generation model. The smoke took 37 s of wall time. LM Studio was restored afterwards.

**Scope.** This is a development smoke, not the P3-K3 matrix. No held-out data exists.

## 1. P3-L closed (research decision D3)

Recorded in `docs/RESEARCH_DECISIONS.md` (D3):
- **Outcomes:**
  - G-L1 NO-GO;
  - G-L2 GO (`append`);
  - G-L5 GO;
  - the LongMemEval checks passed but were uninformative, because extraction coverage was insufficient;
  - the adaptive retention policies are rejected;
  - `stable` and `hybrid` remain the baselines.
- **Operating rules:**
  - `append` (with budget compaction where needed) handles ordinary memory updates;
  - explicit deletion is never handled by `append` alone, and deletion and integrity override cache reuse.
- **Open issues preserved:** alias and semantic deletion; history loss under `append`; knowledge-time reasoning; extraction coverage.

No P3-L optimisation round was started.

## 2. What was inspected and reused

| Existing component | Use in P3-K |
|---|---|
| `memory/embedder.py` `NomicEmbedder` (LM Studio, task prefixes) | Reused unchanged for documents and queries |
| `memory/embedder.py` `HashEmbedder` | Reused for unit and integration tests (no model needed) |
| `memory/vector.py` `LanceIndex` / LanceDB | Evaluated as the document index (`LanceFlat` backend); LTM's use is unchanged |
| `runtime/resource_monitor.py` (`proc_mem`, `vm_stats`), `runtime/monitor.py` (`power_record`) | Footprint, available memory and power guard |
| `llm/client.py` `LMStudioClient`, `configs/*.yaml` | Embedding endpoint and model config |
| `memory/store.py` (SQLite LTM), `memory/lifecycle.py` | **Not touched.** The knowledge store does not import them (unit-tested) |

**New dependencies** (local wheels; no service):
- `faiss-cpu` 1.16.1, for the vector index;
- `pypdf` 7.4.2, for PDF text.

BM25 and the chunker are implemented in-repo; no other new dependency was added.

## 3. Implementation (`src/adaptive_memory/knowledge/`)

| File | Content |
|---|---|
| `extract.py` | Discovery (hidden files and symlinks skipped; deterministic order) and extraction. PDFs are read per page; a PDF without a text layer becomes `no_text`, never guessed. |
| `chunk.py` | Paragraph-aware chunks (max 1200, min 200 characters) that never cross a page or heading. Sentence splits for long paragraphs; small overlap (≤ ¼ chunk); exact character offsets; Markdown section paths. |
| `lexical.py` | In-memory BM25, incremental add/remove equal to a full rebuild |
| `vectors.py` | `FaissFlat` (`IndexIDMap2`/`IndexFlatIP`, atomic save) and `LanceFlat`; one interface; deletion semantics documented per backend |
| `store.py` | `KnowledgeStore` (manifest, chunk log, commit order, sync batches, duplicate promotion, fail-closed updates, embedding reuse, live-set filtering, `verify` / `repair` / `compact`, citations) |
| `pdfgen.py` | Minimal text-PDF writer for synthetic test documents |
| `datasets/synth_docs.py` | Deterministic synthetic technical corpus: 10 planted facts per document, lexical and paraphrased questions, gold chunks |

The design and the guarantees are in `docs/P3K_ARCHITECTURE.md`. The K3–K6 plan is in `docs/P3K_PROTOCOL.md`.

## 4. Tests

**Unit tests** (`tests/unit/test_p3k_knowledge.py`, 25):
- extraction of all three formats, and the no-text PDF;
- chunk size, headings, pages, offsets and hard splits;
- BM25 incremental vs rebuild, and tokenisation of identifiers;
- both backends: add, remove, persist, get;
- ingestion and citations;
- updates where the old version is never returned in any mode, and unchanged chunks reuse their vectors;
- remove and reopen;
- a no-op second sync with zero embedding calls;
- duplicate detection and promotion;
- fail-closed `no_text` and `error` updates;
- an **injected crash between index save and manifest write**: only orphans result, and repair on open fixes them;
- stale index entries never returned;
- compaction removing superseded text from the chunk log and old LanceDB versions;
- refusal to open with a mismatched embedder or chunk parameters;
- manifest and chunk provenance fields;
- the synthetic corpus: gold for every question, deterministic;
- no import of personal memory.

**Integration test** (`tests/integration/test_p3k_store_lifecycle.py`, both backends):
- 12 synthetic documents, then:
  - add, update one fact, remove;
  - conflicting versions across two documents (both retrievable, each with its own provenance);
  - repeated, switched and returned queries (identical results);
  - a duplicate, reopen, then compact.

## 5. Dev smoke measurements (`results/p3k/dev_smoke/results.json`)

**Setup.**
- Synthetic corpora at two levels:
  - 10 documents giving 116 chunks;
  - 93 documents giving 1,013 chunks;
  - formats Markdown, TXT and PDF (about 60/25/15).
- 100 queries per level: 50 lexical and 50 paraphrased (seeds 8101/8102/8201).
- Every measurement that reports a footprint ran in a fresh subprocess.

**Terms.**
- **"Cold"** means application-cold: the first query after the store is opened in a new process.
- **OS page cache:** its residency was measured with `mincore()` before every load and was 1.0 everywhere, because the files had just been written. **Every load below is therefore OS-warm.** No OS-cold number is claimed.

### 5a. Index mechanics (random unit vectors, 768-d, k = 10; no model)

This section measures storage, load and search costs only. It says nothing about retrieval quality.

| Vectors | Backend | Disk | Build (add) | Remove 1% + persist | Load | Load footprint | After 200 searches | Search P50 / P95 |
|---|---|---|---|---|---|---|---|---|
| 100 | FAISS | 0.34 MB | 0.3 ms | 0.5 ms | 0.2 ms | +0.0 MB | +1.4 MB | 0.05 / 0.06 ms |
| 100 | LanceDB | 0.34 MB | 6.7 ms | 1.9 ms | 2.8 ms | +1.1 MB | +3.2 MB | 0.56 / 0.59 ms |
| 1,000 | FAISS | 3.09 MB | 0.7 ms | 1.0 ms | 0.6 ms | +3.2 MB | +4.8 MB | 0.08 / 0.09 ms |
| 1,000 | LanceDB | 3.11 MB | 21 ms | 2.0 ms | 3.3 ms | +6.9 MB | +15.1 MB | 0.72 / 0.78 ms |
| 5,000 | FAISS | 15.4 MB | 3.1 ms | 5.0 ms | 2.6 ms | +15.4 MB | +16.8 MB | 0.22 / 0.23 ms |
| 5,000 | LanceDB | 15.4 MB | 92 ms | 2.6 ms | 8.7 ms | +30.6 MB | +73.4 MB | 2.58 / 2.74 ms |
| 10,000 | FAISS | 30.7 MB | 7.9 ms | 5.8 ms | 5.2 ms | +31.3 MB | +32.5 MB | 0.41 / 0.43 ms |
| 10,000 | LanceDB | 30.8 MB | 208 ms | 2.4 ms | 8.6 ms | +89.2 MB | +126.0 MB | 3.77 / 4.00 ms |

**RAM versus disk.**
- The FAISS flat index is fully resident: its footprint is about equal to the raw vector bytes.
- Loading with FAISS's mmap flag gave the same footprint (31.3 MB at 10K), so **no memory saving is available** from mmap for this index type.
- LanceDB's runtime footprint exceeded the raw vector size at every level.
- FAISS's first search after load took 1.1–1.6 ms, against a warm P50 of 0.05–0.41 ms.

### 5b. Store sizes and build (real Nomic embeddings)

| Level | Source | `chunks.jsonl` | FAISS vectors | Manifest | Build total | Of which embedding | Extract | Chunk | Index | Build peak footprint |
|---|---|---|---|---|---|---|---|---|---|---|
| 116 chunks | 104 KB | 154 KB | 361 KB | 9 KB | 1.55 s | 1.44 s | 0.08 s | 0.001 s | 0.015 s | 133 MB |
| 1,013 chunks | 935 KB | 1,378 KB | 3,157 KB | 80 KB | 13.3 s | 12.8 s | 0.19 s | 0.012 s | 0.16 s | 150 MB |

**Findings.**
- **Throughput.** Embedding throughput was about 79 chunks per second (12.7 ms per chunk), and embedding is 96% of the build time.
- **Disk size.** The store on disk is about 5× the source: chunk overlap and metadata give about 1.5× in the chunk log, and the float32 vectors about 3.4×.
- **LanceDB store.** Built from the same cached vectors, its `vectors/` directory was 3.59 MB against 3.16 MB for FAISS.
- **Process footprint.** The peak footprints (130–150 MB) are mostly the Python process with numpy, FAISS, LanceDB and pyarrow imported. The store's own share is the deltas in §5c.

### 5c. Opening the store in a fresh process (application-cold, OS-warm)

| Level | Backend | Open total | Manifest | Chunk texts | Vectors | BM25 rebuild | Footprint after open | After 300 queries |
|---|---|---|---|---|---|---|---|---|
| 116 | FAISS | 2.9 ms | 0.1 ms | 0.3 ms | 0.2 ms | 2.3 ms | +0.7 MB | +2.6 MB |
| 116 | LanceDB | 5.8 ms | 0.1 ms | 0.3 ms | 3.0 ms | 2.3 ms | +2.6 MB | +6.7 MB |
| 1,013 | FAISS | 24 ms | 0.3 ms | 2.7 ms | 0.6 ms | 20.3 ms | +10.8 MB | +12.6 MB |
| 1,013 | LanceDB | 33 ms | 0.3 ms | 2.7 ms | 9.3 ms | 20.8 ms | +13.3 MB | +18.7 MB |

**The BM25 rebuild dominates open time** (about 20 µs per chunk). A linear extrapolation to 10K chunks is about 0.2 s; it will be measured in K3.

### 5d. Retrieval (100 queries per level, k = 10; identical for both backends, since both are exact)

| Level | Mode | R@1 | R@5 | R@10 | MRR@10 | R@5 lexical Q | R@5 paraphrase Q | Search P50 / P95 (FAISS) | Search P50 / P95 (LanceDB) | End-to-end P50 / P95 incl. query embedding (FAISS) |
|---|---|---|---|---|---|---|---|---|---|---|
| 116 | lexical | 0.56 | 0.83 | 0.96 | 0.67 | 0.98 | 0.68 | 0.04 / 0.06 ms | 0.04 / 0.06 ms | 0.0 / 0.1 ms |
| 116 | dense | 0.71 | 0.95 | 1.00 | 0.81 | 0.98 | 0.92 | 0.24 / 0.41 ms | 3.5 / 4.3 ms | 10.3 / 19.9 ms |
| 116 | hybrid | 0.65 | 0.93 | 1.00 | 0.77 | 0.98 | 0.88 | 0.61 / 0.91 ms | 5.3 / 6.1 ms | 18.5 / 19.8 ms |
| 1,013 | lexical | 0.54 | 0.77 | 0.98 | 0.65 | 0.96 | 0.58 | 0.28 / 0.46 ms | 0.28 / 0.46 ms | 0.3 / 0.5 ms |
| 1,013 | dense | 0.73 | 0.96 | 1.00 | 0.82 | 0.98 | 0.94 | 0.41 / 0.75 ms | 4.1 / 8.1 ms | 10.9 / 19.8 ms |
| 1,013 | hybrid | 0.59 | 0.94 | 1.00 | 0.72 | 0.98 | 0.90 | 2.2 / 3.6 ms | 6.8 / 9.8 ms | 21.1 / 25.5 ms |

**Findings.**
- **Query embedding dominates retrieval latency.** It takes 10–19 ms per query through LM Studio, against under 1 ms for a FAISS search at 1K chunks.
  - The query-embedding times fall into two clusters, near 10 ms and near 18 ms. The cause was not investigated.
  - The first query after open took 18–27 ms to embed.
- **Lexical retrieval** is strong on lexical questions (R@5 0.96–0.98) and weak on paraphrases (0.58–0.68).
- **Dense retrieval** is the best mode on this corpus.
- **Hybrid (RRF) scores below dense** (R@1 0.59 vs 0.73 at 1K). The lexical list pulls in hard negatives: other systems' documents share the attribute vocabulary.
  - This is a property of this synthetic corpus and of RRF without weighting.
  - Nothing was tuned. K3 decides the default mode under the protocol's rule, including the public benchmark.

### 5e. Incremental operations (on the opened store, each persisted)

| Level | Operation | Time | Detail | Correctness check |
|---|---|---|---|---|
| 116 | Add one document | 0.23 s | 11 chunks embedded (0.23 s) | Verify ok |
| 116 | Update one fact | 0.024 s | 1 of 13 chunks re-embedded, 12 reused | 0 hits with the old value (3 modes) |
| 116 | Remove one document | 0.004 s | 10 chunks | 0 hits from the removed document (3 modes) |
| 1,013 | Add one document | 0.26 s | 11 chunks | Verify ok |
| 1,013 | Update one fact | 0.034 s | 1 of 10 re-embedded, 9 reused | 0 stale hits |
| 1,013 | Remove one document | 0.005 s | 10 chunks | 0 hits |

`verify()` was ok after every operation for both backends: no orphans, nothing missing, and no superseded or removed chunk in any index.

## 6. Failures, fixes and deviations (all during development, dev data only)

**Store and chunker bugs** (found and fixed during development, before the smoke run):
1. **Batch commit not written.** Inside `sync()`, deferred commits did not mark the store dirty, so the manifest was never written (a reopen saw an empty store). Fixed, and covered by the reopen tests.
2. **Crash ordering in batch mode.** Old vectors were dropped in memory before the batch-end index save. A crash between that save and the manifest write could have left live chunks without vectors.
   - Fixed: the in-memory live set now filters results immediately, and physical drops happen only after the commit point.
   - The first version of the crash test simulated the wrong point (after the commit). It was rewritten to inject the failure exactly between index save and manifest write.
3. **Over-large overlap.** Whole paragraphs were carried as overlap; overlap is now capped at a quarter of the chunk size.
4. **BM25 identifier tokens.** The tokeniser split identifiers such as `q4_k_m` at underscores; they are now kept whole.

**Smoke harness issues:**
5. **First smoke attempt crashed.** The pipeline phase failed in the LanceDB build at the 116-chunk level: the embedding cache had been saved as a pickled object array, which numpy correctly refuses to load.
   - Fixed by storing the keys as a string array.
   - The pipeline phase was rerun. The mechanics results from the first attempt were kept, because the fix did not touch that code.
   - The second run overwrote the first attempt's console log. The run script now appends.
   - LM Studio was restored after both attempts.
6. **Measurement fix.** The backend libraries are now imported before the baseline footprint is read, so library load is not counted as index load. The first readings included FAISS's import (+11 MB at 1K) and were discarded before the reported run.

## 7. Limitations

- **Synthetic corpus.** It is template-generated by the same author as the code: 10 facts per system, shared filler vocabulary. Recall values show the pipeline works and how the modes compare on this corpus. They are not real-world retrieval quality; that is what the proposed public benchmark is for (protocol §3).
- **Small scale.** The real-embedding levels stop at about 1K chunks. 5K and 10K were measured only for index mechanics with random vectors. K3 adds them under its validate-then-grow rule.
- **OS cache.** Loads were OS-warm (residency 1.0); no OS-cold measurement is claimed.
- **Embedding latency.** It includes LM Studio's HTTP path. Its bimodal distribution is unexplained.
- **Deletion.** Removal makes a document unretrievable at once and removes its vectors from the saved FAISS file at the next save. Its text leaves the chunk log only on `compact()`. No physical or SSD-level deletion is claimed, and nothing outside the store (OS caches, backups, prompts already sent, the KV cache) is covered.
- **Footprint coverage.** Only the store process was measured. The LM Studio embedding worker was not separately measured (the model is 84 MB on disk).

## 8. At the development gate: items for review

1. **Storage decision.** Accept FAISS flat (in RAM) for documents, with LanceDB kept for LTM and as an alternative backend.
2. **D-pub.** Approve a public benchmark (proposed: BEIR SciFact, licence to be checked) for K3 quality, or stay synthetic-only.
3. **Draft thresholds.** Confirm or adjust them:
   - the K3 mode rule (Recall@5, with P95 ≤ 100 ms);
   - the K4 per-user question mix;
   - the K5 budget split (2K memory / 4K documents);
   - the K6 integrity gate.
4. **Next step.** Proceed to the K3 dev round: 100 → 1K → 5K → 10K real chunks, then K4–K6 dev, then the freeze.

Nothing past this gate has been run. No held-out data has been allocated. Nothing has been pushed.
