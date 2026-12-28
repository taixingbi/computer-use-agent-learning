# P3-K architecture: local knowledge store

**Status.** P3-K1 (storage) and P3-K2 (ingestion) are implemented and smoke-tested on dev synthetic documents (`reports/P3K1_K2_local_knowledge_development.md`). P3-K3 to K6 are specified in `docs/P3K_PROTOCOL.md` and have not been run.

**Constraints.** Everything is local, on the MacBook Air M5 (24 GB):
- no database server;
- no cloud vector database;
- no AWS;
- no paid APIs.

## 1. Four layers, kept distinct

| Layer | What it holds | Where | Lifetime | Code |
|---|---|---|---|---|
| **1. Long-term memory (LTM)** | Personal facts, preferences, conversation history, memory versions | SQLite (`memories`, `history`, `raw_turns`, `lifecycle`, …), plus a LanceDB index of active memories | Persistent, versioned (P3-L) | `adaptive_memory.memory` (**unchanged**) |
| **2. Local knowledge store (KS)** | Documents, chunks, embeddings, document metadata | Original files on the filesystem; `chunks.jsonl`; FAISS index; `manifest.json` | Persistent; follows the source files | `adaptive_memory.knowledge` (new) |
| **3. Working context (STM)** | Recent turns, task state, retrieved memory, retrieved document evidence | The prompt | One request or one session | `adaptive_memory.policies` (stable / hybrid); the P3-K4 interface |
| **4. KV cache** | The inference engine's computed attention state for prompt prefixes | LM Studio / MLX process memory (and its prompt-cache budget) | Engine-managed; evicted under budget | Not ours: observed only through server-reported cached tokens |

**Rules.**
- **Persistent storage is never the KV cache.** A document chunk on disk is not "cached" in the KV sense. A cached prefix in the engine is not storage: it can vanish at any time, and it holds nothing we can cite.
- **Document content is never written into personal memory.** There is no automatic persistence of document text as LTM. The KS module does not import the LTM store, and a unit test checks that.
- **Provenance stays separate.**
  - LTM evidence carries memory ids and versions (and raw-turn ids).
  - KS evidence carries the document id, version, source path, page, section, chunk ordinal, character span and content hash.
- **Retrieval returns only live items.** Both stores apply their own lifecycle state, and deletion and integrity override cache reuse (D3). Document lifecycle is evaluated separately from personal-memory deletion (P3-K6).

## 2. Knowledge store layout

```
<store root>/
  manifest.json          source of truth (atomic write: tmp + fsync + rename)
  chunks.jsonl           append-only chunk records; compact() rewrites it with live chunks only
  vectors/faiss/         index.faiss (IndexIDMap2 over IndexFlatIP, 768-d, L2-normalised) + ids.json
<corpus root>/           the original documents, never modified by the store
```

**Manifest** (one entry per document):
- `doc_id`: `doc-` + sha256(relative path)[:16], stable across versions;
- `source`: path relative to the corpus root;
- `kind`, `bytes`, `content_hash` (sha256 of the file bytes);
- `version`, `status` (`active` | `duplicate` | `removed` | `no_text` | `error`), and `duplicate_of`;
- `chunk_ids` (live only), `title`, `n_pages`, `n_chars`, `warnings`;
- `created_at`, `updated_at`, `removed_at`;
- `history`: previous versions with their content hash, status and chunk ids.

Store-level fields:
- `index_version`, incremented on every commit;
- the embedder model and dimension;
- the backend;
- the chunk parameters;
- the embed-input rule.

The store refuses to open with a different embedder, backend or chunk parameters.

**Chunk record:**
- `chunk_id` (`<doc_id>:v<version>:<ordinal>`), `doc_id`, `doc_version`, `source`, `title`;
- `ordinal`, `page` (PDF, 1-based), `section` (Markdown heading path);
- `char_start` and `char_end` in the extracted page text;
- `text`, `content_hash`, `embed_hash`, `created_at`.

## 3. Ingestion (P3-K2)

1. **Discovery.** Supported files are `.txt`, `.md`/`.markdown` and `.pdf` under the corpus root. Hidden files and symlinks are skipped. The order is deterministic.
2. **Change detection.**
   - The file's sha256 is compared with the manifest.
   - Unchanged files are skipped with no embedding call.
   - A file identical to another *active* document becomes `duplicate` and is not indexed twice.
   - When the original stops being active, the duplicate is promoted and ingested.
3. **Extraction.**
   - TXT and Markdown are decoded as UTF-8, with replacement characters recorded as a warning.
   - PDFs are read per page with `pypdf`.
   - A PDF with no text layer is recorded as `no_text`, never OCR'd or guessed.
   - An unreadable file becomes `error`.
   - **Both fail closed.** If a new version of a document cannot be read, its previous version stops being served instead of being served stale.
4. **Chunking** (`max_chars` 1200, `min_chars` 200).
   - Chunks are paragraph-aware and never cross a page or a Markdown heading.
   - Long paragraphs split at sentence boundaries.
   - The overlap carried between chunks is at most one unit and at most `max_chars`/4.
   - Character offsets index the extracted page text exactly.
5. **Embedding.**
   - The existing local Nomic v1.5 model (768-d) is used through LM Studio, with the `search_document:` / `search_query:` prefixes, in batches of 32.
   - The embed input is "title | section" followed by the chunk text.
   - **Unchanged chunk texts reuse their previous vectors on update** (matched by `embed_hash`): a one-fact edit re-embeds 1 chunk of 10–13.
6. **Commit order.**
   - The order is: append the chunk records (fsync), add the vectors, save the index, write the manifest (the commit point), then drop the old vectors in memory. The drops are flushed at the next save.
   - `sync()` batches a whole directory into one index save and one manifest commit.
   - A crash at any point leaves at most orphan index entries: never a live chunk without text or vector. This is unit-tested with an injected failure between index save and manifest write.
   - **FAISS save is two files** (`index.faiss`, then `ids.json`, each replaced atomically). The P3-K6 crash matrix found that a hard exit between the two leaves vectors with no id mapping, and dense and hybrid search then raised `KeyError`. Fixed in P3-K3–K6 dev: on open, `FaissFlat` reconciles the two files. It drops unmapped vectors, drops mappings with no vector, and moves `next_id` past every id present so numeric ids are never reused. Search also skips any unmapped id. The result is recorded in `load_stats["vector_reconcile"]`, and there is a unit test for this crash point. Live chunks that lose their vector are reported by `verify()` and re-embedded by `repair()`.
7. **Removal.** Deleting a file (or calling `remove()`) marks the document `removed` in the manifest. That makes its chunks non-live immediately. Their vectors and BM25 postings are then dropped.

**Stale-index guarantee.**
- Search results from every mode are filtered against the manifest's live chunk set.
- Superseded or removed chunks therefore cannot reappear through:
  - an index not yet flushed;
  - a crash;
  - a backend that keeps deleted rows on disk.
- Orphans are dropped on open (`repair_on_open`).
- `verify()` checks that the live, vector, BM25 and text sets agree, and that no superseded or removed chunk sits in any index.

**What deletion means here** (no complete or physical deletion is claimed):
- `remove()` makes a document unretrievable at once.
- Its vectors leave the saved FAISS file at the next save.
- Its text leaves `chunks.jsonl` only after `compact()`.
- SSD-level erasure, OS file caches, Time Machine or other backups, and copies already placed in a prompt or KV cache are all outside the store's control.

## 4. Retrieval

| Mode | Method |
|---|---|
| `lexical` | In-memory BM25 (k1 1.2, b 0.75; tokens keep identifiers such as `q4_k_m`, `2.5`, `vy.toml`; small stop list). Rebuilt from the live chunks on open, and incrementally updated (equal to a full rebuild; unit-tested). |
| `dense` | FAISS exact inner product over normalised vectors (= cosine). |
| `hybrid` | Reciprocal-rank fusion (k = 60) of the dense and lexical top-`max(4k, 20)`. |

**Citations.** Each hit carries its citation fields and renders as `source, p. N, § section [vK, chunk i, chars a-b]`.

## 5. Storage decision: FAISS flat, in RAM (LanceDB evaluated, not chosen for documents)

Measured on the dev smoke (§5 of the development report). All flat and exact; same vectors; 768-d.

| At 10,000 vectors (random, mechanics only) | FAISS `IndexFlatIP` | LanceDB (existing dependency) |
|---|---|---|
| Disk | 30.7 MB (= raw float32) | 30.8 MB |
| Build (add) | 8 ms | 208 ms |
| Load into a fresh process | 5.2 ms, +31 MB footprint | 8.6 ms, +89 MB (126 MB after queries) |
| Search p50 / p95 (k = 10) | 0.41 / 0.43 ms | 3.8 / 4.0 ms |
| Remove 1% + persist | 5.8 ms | 2.4 ms |
| Deleted data on disk | Gone from the file after the next save (file rewritten) | Kept in older versions until `optimize` + cleanup |

**On the real 1,013-chunk store:**
- dense search p50 is 0.41 ms (FAISS) against 4.1 ms (LanceDB);
- retrieval quality is identical, since both are exact.

**Decision (accepted at the P3-K1/K2 review, 2026-12-20).** The document store uses FAISS flat. The reasons:
- an order of magnitude faster search;
- about a third of the runtime footprint;
- an index file that contains only live vectors;
- a trivial on-disk format.

LanceDB stays the LTM index, unchanged. It also remains a supported KS backend (`backend="lance"`, same interface and tests) for comparison or if larger-than-RAM scales are ever needed.

**Cost of the decision.** `faiss-cpu` 1.16.1 is a new dependency (a local wheel; no service). `pypdf` 7.4.2 is added for PDF text extraction.

**RAM versus disk.**
- **The FAISS flat index is loaded entirely into RAM.** Its footprint matches the raw vector bytes (+31.3 MB for 30.7 MB at 10K).
- **The FAISS mmap flag gave no saving** for this index type (same footprint).
- **LanceDB does not save memory here either:** its footprint was above the raw vector size.
- **The lexical index and the chunk texts are also held in RAM.** At 1,013 chunks, opening the whole store added +10.8 MB (FAISS).
- **Requirement: the complete FAISS index must fit in RAM**, about 3 KB per chunk (768 × float32). No partial or on-disk search path exists for this backend. Past the RAM budget, the alternatives are LanceDB (on disk; slower) or a compressed or IVF FAISS index (not evaluated).
- **Measured in P3-K3 on real SciFact chunks** (`reports/P3K3_retrieval_development.md` §6): opening the store adds +57 MB at 5,000 chunks and +113 MB at 10,014 chunks, of which the vectors are 15.6 and 31.2 MB. Most of the rest is BM25 postings and chunk text in Python objects. Open takes 0.35 s at 10K, of which 0.28 s is the BM25 rebuild.
- **Disk persistence** is about 5× the source size at 1K chunks: 1.38 MB of chunks, 3.16 MB of vectors and 0.08 MB of manifest, against 0.93 MB of source.

**OS cache versus application load.**
- "Cold" means application-cold: a fresh process.
- Before every load, the fraction of the store files resident in the OS page cache is measured with `mincore()`. It was 1.0 in the smoke, because the files had just been written. So the smoke's load times are OS-warm.
- OS-cold loads need `sudo purge`, which is not used. P3-K3 will measure them only if a non-privileged way is found, or will keep reporting residency alongside every load.

## 6. Resources and safety

**Models.**
- Ingestion needs only the embedding model: Nomic v1.5, 84 MB in LM Studio.
- The smoke loaded only that model; no generation model was resident.
- The generation-time experiments (K4–K5) keep one generation model at a time, plus the embedder.

**Guards and limits.**
- The guards are the existing ones:
  - a power-source check (AC, or a battery ≥ 30% at start);
  - an available-memory floor (4,000 MiB at phase start);
  - a sleep detector (wall clock against monotonic clock);
  - the dispatch and SafetyGuard limits from P3-C/P3-L for generation.
- There are no OOM tests.
- The 10K prompt cap stays, minus the output reservation.

**Footprint records.** The knowledge store's process footprint is recorded so that P3-K's memory cost can enter the multi-session contention experiments.
