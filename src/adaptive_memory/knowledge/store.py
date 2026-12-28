"""Local document knowledge store: files on disk -> chunks (JSONL) -> embeddings (FAISS or LanceDB) + BM25.

Layout under `root`:
  manifest.json      source of truth: documents, versions, status, live chunk ids, index version (atomic writes)
  chunks.jsonl       append-only chunk records (text + provenance); superseded/removed records stay until compact()
  vectors/<backend>  persistent vector index (vectors/faiss/index.faiss + ids.json, or a LanceDB table)
BM25 is in memory and rebuilt from the live chunks on open.

Integrity rule: the manifest's live chunk set is the only thing that makes a chunk retrievable. Every search result is
filtered against it, so a superseded or removed chunk cannot reappear through a stale index, a crash between index
save and manifest commit, or a backend that keeps deleted rows on disk. Index entries that are not live ("orphans")
are dropped on open and by repair(); live chunks missing from an index are re-embedded by repair().

Write order per commit: append chunk records (fsync) -> add vectors -> save index -> write manifest (commit point) ->
drop the old/removed vectors in memory (flushed at the next save or close). A crash at any point leaves at worst
orphans, never a live chunk without its text.

Document content is never written to personal long-term memory; this module does not import it.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from .chunk import ChunkParams, chunk
from .extract import ExtractionError, discover, extract, file_sha256
from .lexical import BM25
from .vectors import BACKENDS, _atomic_write_text, dir_bytes

SCHEMA = 1


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


@dataclass
class Hit:
    chunk_id: str
    doc_id: str
    doc_version: int
    source: str
    title: str
    page: int | None
    section: str
    ordinal: int
    char_start: int
    char_end: int
    text: str
    score: float
    rank: int
    mode: str
    content_hash: str

    def citation(self) -> str:
        loc = [self.source]
        if self.page is not None:
            loc.append(f"p. {self.page}")
        if self.section:
            loc.append(f"§ {self.section}")
        return f"{', '.join(loc)} [v{self.doc_version}, chunk {self.ordinal}, chars {self.char_start}-{self.char_end}]"

    def as_dict(self):
        return {**asdict(self), "citation": self.citation()}


class KnowledgeStore:
    def __init__(self, root: str | Path, embedder, corpus_root: str | Path, backend: str = "faiss",
                 params: ChunkParams = ChunkParams(), embed_batch: int = 32, repair_on_open: bool = True,
                 backend_kw: dict | None = None):
        t0 = time.perf_counter()
        self.root, self.corpus = Path(root), Path(corpus_root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.embedder, self.params, self.embed_batch = embedder, params, embed_batch
        self.f_manifest, self.f_chunks = self.root / "manifest.json", self.root / "chunks.jsonl"
        emb_name = getattr(embedder, "model", type(embedder).__name__)
        if self.f_manifest.exists():
            self.m = json.loads(self.f_manifest.read_text())
            if self.m["embedder"] != {"model": emb_name, "dim": embedder.dim}:
                raise ValueError(f"store was built with embedder {self.m['embedder']}, not {emb_name}/{embedder.dim}")
            if self.m["backend"] != backend:
                raise ValueError(f"store uses backend {self.m['backend']}, not {backend}")
            if self.m["chunk_params"] != params.as_dict():
                raise ValueError(f"store uses chunk params {self.m['chunk_params']}")
        else:
            self.m = {"schema": SCHEMA, "created_at": now_iso(), "updated_at": now_iso(), "index_version": 0,
                      "embedder": {"model": emb_name, "dim": embedder.dim}, "backend": backend,
                      "chunk_params": params.as_dict(), "embed_input": "title | section + newline + chunk text",
                      "docs": {}}
        t1 = time.perf_counter()
        live = self._live = self.live_ids()
        self.chunks: dict[str, dict] = {}
        if self.f_chunks.exists():
            with open(self.f_chunks) as f:
                for line in f:
                    r = json.loads(line)
                    if r["chunk_id"] in live:
                        self.chunks[r["chunk_id"]] = r
        t2 = time.perf_counter()
        self.vec = BACKENDS[backend](self.root / "vectors" / backend, embedder.dim, **(backend_kw or {}))
        t3 = time.perf_counter()
        self.bm25 = BM25()
        for cid, r in self.chunks.items():
            self.bm25.add(cid, self._index_text(r))
        t4 = time.perf_counter()
        self._dirty, self._defer, self._pending = False, 0, []
        self._by_hash = {d["content_hash"]: d["doc_id"] for d in self.m["docs"].values() if d["status"] == "active"}
        self.load_stats = {"manifest_s": t1 - t0, "chunks_s": t2 - t1, "vectors_s": t3 - t2, "bm25_s": t4 - t3,
                           "total_s": t4 - t0, "n_live": len(live),
                           "vector_reconcile": getattr(self.vec, "reconciled", {})}
        if repair_on_open:
            self.load_stats["repair_on_open"] = self.repair(embed_missing=False)

    # ------------------------------------------------------------------ state
    def live_ids(self) -> set[str]:
        return {c for d in self.m["docs"].values() if d["status"] == "active" for c in d["chunk_ids"]}

    def doc_by_source(self, rel: str) -> dict | None:
        did = self.doc_id(rel)
        return self.m["docs"].get(did)

    @staticmethod
    def doc_id(rel: str) -> str:
        return "doc-" + sha256(rel)[:16]

    def rel(self, path: str | Path) -> str:
        return Path(path).resolve().relative_to(self.corpus).as_posix()

    @staticmethod
    def _index_text(r: dict) -> str:
        sec = r.get("section") if r.get("section") != r.get("title") else None     # no "T | T" duplication
        head = " | ".join(x for x in (r.get("title"), sec) if x)
        return f"{head}\n{r['text']}" if head else r["text"]

    # ------------------------------------------------------------------ persistence
    def _append_chunks(self, recs: list[dict]):
        with open(self.f_chunks, "a") as f:
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def _commit(self):
        """Persist the index, then the manifest (the commit point)."""
        if self._defer:
            self._dirty = True
            return
        self.vec.save()
        self.m["index_version"] += 1
        self.m["updated_at"] = now_iso()
        _atomic_write_text(self.f_manifest, json.dumps(self.m, indent=1, ensure_ascii=False))
        self._dirty = False

    def flush(self):
        """Persist removals that were applied in memory after the last commit."""
        self.vec.save()
        self._dirty = False

    @contextmanager
    def batch(self):
        """Defer index saves and the manifest commit to the end of a batch (one save for a whole sync)."""
        self._defer += 1
        try:
            yield self
        finally:
            self._defer -= 1
            if not self._defer:
                if self._dirty:
                    self._commit()
                self._apply_drops()

    def close(self):
        if self._dirty:
            self._commit()
        self.flush()

    # ------------------------------------------------------------------ embedding
    def _embed(self, texts: list[str], stats: dict) -> np.ndarray:
        out = []
        t = time.perf_counter()
        for s in range(0, len(texts), self.embed_batch):
            out += self.embedder.embed_documents(texts[s:s + self.embed_batch])
        stats["embed_s"] = stats.get("embed_s", 0.0) + time.perf_counter() - t
        stats["embedded"] = stats.get("embedded", 0) + len(texts)
        return np.asarray(out, dtype=np.float32).reshape(len(texts), self.embedder.dim)

    # ------------------------------------------------------------------ ingestion
    def ingest_file(self, path: str | Path) -> dict:
        path = Path(path)
        rel = self.rel(path)
        did = self.doc_id(rel)
        st: dict = {"source": rel, "doc_id": did}
        t0 = time.perf_counter()
        content_hash = file_sha256(path)
        st["hash_s"] = time.perf_counter() - t0
        old = self.m["docs"].get(did)
        if old and old["status"] in ("active", "duplicate") and old["content_hash"] == content_hash:
            return {**st, "event": "unchanged"}
        dup_id = self._by_hash.get(content_hash)
        dup = self.m["docs"][dup_id] if dup_id and dup_id != did else None
        ts = now_iso()
        base = {"doc_id": did, "source": rel, "kind": path.suffix.lower().lstrip("."), "bytes": path.stat().st_size,
                "content_hash": content_hash, "created_at": old["created_at"] if old else ts, "updated_at": ts,
                "version": (old["version"] + 1) if old else 1, "history": list(old["history"]) if old else []}
        old_live = list(old["chunk_ids"]) if old and old["status"] == "active" else []
        if dup is not None:
            doc = {**base, "status": "duplicate", "duplicate_of": dup["doc_id"], "chunk_ids": [], "title": dup["title"]}
            self._finish_doc(doc, old, old_live, ts, "duplicate")
            return {**st, "event": "duplicate", "duplicate_of": dup["source"]}
        t1 = time.perf_counter()
        try:
            ex = extract(path)
        except ExtractionError as e:
            doc = {**base, "status": "error", "error": str(e)[:300], "chunk_ids": [], "title": path.stem}
            self._finish_doc(doc, old, old_live, ts, "error")
            return {**st, "event": "error", "error": str(e)[:300]}
        st["extract_s"] = time.perf_counter() - t1
        if "no_text" in ex.warnings:
            doc = {**base, "status": "no_text", "chunk_ids": [], "title": ex.title, "n_pages": len(ex.pages)}
            self._finish_doc(doc, old, old_live, ts, "no_text")
            return {**st, "event": "no_text"}
        t2 = time.perf_counter()
        specs = chunk(ex, self.params)
        st["chunk_s"] = time.perf_counter() - t2
        recs = []
        for c in specs:
            r = {"chunk_id": f"{did}:v{base['version']}:{c.ordinal}", "doc_id": did, "doc_version": base["version"],
                 "source": rel, "title": ex.title, "ordinal": c.ordinal, "page": c.page, "section": c.section,
                 "char_start": c.char_start, "char_end": c.char_end, "text": c.text, "content_hash": content_hash,
                 "created_at": ts}
            r["embed_hash"] = sha256(self._index_text(r))
            recs.append(r)
        # reuse embeddings of unchanged chunk texts from the previous version
        reuse: dict[str, np.ndarray] = {}
        if old_live:
            prev = {self.chunks[c]["embed_hash"]: c for c in old_live if c in self.chunks}
            got = self.vec.get([prev[r["embed_hash"]] for r in recs if r["embed_hash"] in prev])
            reuse = {self.chunks[c]["embed_hash"]: v for c, v in got.items()}
        need = [r for r in recs if r["embed_hash"] not in reuse]
        vecs = self._embed([self._index_text(r) for r in need], st) if need else np.zeros((0, self.embedder.dim))
        emb = {r["chunk_id"]: v for r, v in zip(need, vecs)}
        for r in recs:
            if r["chunk_id"] not in emb:
                emb[r["chunk_id"]] = reuse[r["embed_hash"]]
        st["reused_embeddings"] = len(recs) - len(need)
        t3 = time.perf_counter()
        self._append_chunks(recs)
        self.vec.add([r["chunk_id"] for r in recs], np.stack([emb[r["chunk_id"]] for r in recs]) if recs
                     else np.zeros((0, self.embedder.dim), dtype=np.float32))
        for r in recs:
            self.chunks[r["chunk_id"]] = r
            self.bm25.add(r["chunk_id"], self._index_text(r))
        st["index_s"] = time.perf_counter() - t3
        doc = {**base, "status": "active", "chunk_ids": [r["chunk_id"] for r in recs], "title": ex.title,
               "n_pages": len(ex.pages), "n_chars": sum(len(p.text) for p in ex.pages), "warnings": ex.warnings}
        t4 = time.perf_counter()
        self._finish_doc(doc, old, old_live, ts, "updated" if old else "added")
        st["commit_s"] = time.perf_counter() - t4
        return {**st, "event": "updated" if old else "added", "n_chunks": len(recs), "version": base["version"]}

    def _finish_doc(self, doc: dict, old: dict | None, old_live: list[str], ts: str, event: str):
        if old:
            doc["history"].append({"version": old["version"], "content_hash": old["content_hash"],
                                   "status": old["status"], "chunk_ids": old["chunk_ids"], "until": ts})
        self.m["docs"][doc["doc_id"]] = doc
        # in memory: searches stop returning old chunks at once (incremental; equals live_ids(), unit-tested)
        self._live.difference_update(old["chunk_ids"] if old else ())
        self._live.update(doc["chunk_ids"] if doc["status"] == "active" else ())
        if old and old["status"] == "active" and self._by_hash.get(old["content_hash"]) == old["doc_id"]:
            del self._by_hash[old["content_hash"]]
        if doc["status"] == "active":
            self._by_hash[doc["content_hash"]] = doc["doc_id"]
        self._pending += old_live
        self._commit()                                   # commit point: index saved, then manifest (deferred in a batch)
        if not self._defer:
            self._apply_drops()                          # only now drop the old vectors (flushed at next save)
        if old and old["status"] == "active" and doc["status"] != "active":
            self._promote_duplicates(old["doc_id"])

    def _apply_drops(self):
        cids, self._pending = [c for c in self._pending if c not in self._live], []
        if not cids:
            return
        self.vec.remove(cids)
        for c in cids:
            r = self.chunks.pop(c, None)
            self.bm25.remove(c, self._index_text(r) if r else None)
        self._dirty = True

    def _promote_duplicates(self, doc_id: str):
        """A duplicate whose original stopped being active is ingested in its own right."""
        for d in [d for d in self.m["docs"].values() if d["status"] == "duplicate" and d.get("duplicate_of") == doc_id]:
            p = self.corpus / d["source"]
            if p.exists():
                d["status"], d["content_hash"] = "pending", ""          # force a real ingest
                self.ingest_file(p)

    def remove(self, doc: str) -> dict:
        """Remove a document (doc id or source path relative to the corpus root)."""
        did = doc if doc in self.m["docs"] else self.doc_id(doc)
        d = self.m["docs"].get(did)
        if d is None or d["status"] == "removed":
            return {"doc_id": did, "event": "absent"}
        t0 = time.perf_counter()
        ts = now_iso()
        old_live = list(d["chunk_ids"]) if d["status"] == "active" else []
        new = {**d, "status": "removed", "chunk_ids": [], "updated_at": ts, "removed_at": ts,
               "history": list(d["history"])}
        self._finish_doc(new, d, old_live, ts, "removed")
        return {"doc_id": did, "source": d["source"], "event": "removed", "n_chunks": len(old_live),
                "remove_s": time.perf_counter() - t0}

    def sync(self) -> dict:
        """Bring the store in line with the corpus directory: add/update changed files, remove vanished ones."""
        t0 = time.perf_counter()
        events, rows = {}, []
        with self.batch():
            seen = set()
            for p in discover(self.corpus):
                r = self.ingest_file(p)
                seen.add(r["doc_id"])
                rows.append(r)
                events[r["event"]] = events.get(r["event"], 0) + 1
            for did, d in list(self.m["docs"].items()):
                if did not in seen and d["status"] != "removed":
                    r = self.remove(did)
                    rows.append(r)
                    events["removed"] = events.get("removed", 0) + 1
        t_commit = time.perf_counter()
        self.flush()
        keys = ("hash_s", "extract_s", "chunk_s", "embed_s", "index_s")
        return {"events": events, "rows": rows, "total_s": time.perf_counter() - t0,
                "flush_s": time.perf_counter() - t_commit, **{k: sum(r.get(k, 0.0) for r in rows) for k in keys},
                "embedded": sum(r.get("embedded", 0) for r in rows),
                "reused_embeddings": sum(r.get("reused_embeddings", 0) for r in rows)}

    # ------------------------------------------------------------------ retrieval
    def _hit(self, cid: str, score: float, rank: int, mode: str) -> Hit:
        r = self.chunks[cid]
        return Hit(cid, r["doc_id"], r["doc_version"], r["source"], r["title"], r["page"], r["section"],
                   r["ordinal"], r["char_start"], r["char_end"], r["text"], score, rank, mode, r["content_hash"])

    def dense(self, qvec, k: int) -> list[tuple[str, float]]:
        extra = max(0, len(self.vec) - len(self._live))           # not-live entries are filtered out
        res = self.vec.search(qvec, k + extra)
        return [(c, s) for c, s in res if c in self._live][:k]

    def lexical(self, query: str, k: int) -> list[tuple[str, float]]:
        return self.bm25.search(query, k, allowed=self._live)

    def search(self, query: str, k: int = 5, mode: str = "hybrid", qvec=None, rrf_k: int = 60,
               depth: int | None = None) -> list[Hit]:
        """mode: dense | lexical | hybrid (reciprocal-rank fusion of dense and lexical top-`depth`)."""
        if mode == "lexical":
            res = self.lexical(query, k)
        else:
            if qvec is None:
                qvec = self.embedder.embed_query(query)
            if mode == "dense":
                res = self.dense(qvec, k)
            elif mode == "hybrid":
                depth = depth or max(4 * k, 20)
                fused: dict[str, float] = {}
                for lst in (self.dense(qvec, depth), self.lexical(query, depth)):
                    for i, (c, _) in enumerate(lst):
                        fused[c] = fused.get(c, 0.0) + 1.0 / (rrf_k + i + 1)
                res = sorted(fused.items(), key=lambda x: (-x[1], x[0]))[:k]
            else:
                raise ValueError(mode)
        return [self._hit(c, s, i + 1, mode) for i, (c, s) in enumerate(res)]

    # ------------------------------------------------------------------ integrity and maintenance
    def verify(self) -> dict:
        live = self.live_ids()
        vids, bids = self.vec.ids(), self.bm25.ids()
        removed = {c for d in self.m["docs"].values() for h in d["history"] for c in h["chunk_ids"]} - live
        out = {"live": len(live), "chunks_missing_text": len(live - set(self.chunks)),
               "vectors_missing": len(live - vids), "vector_orphans": len(vids - live),
               "bm25_missing": len(live - bids), "bm25_orphans": len(bids - live),
               "superseded_or_removed_in_vectors": len(removed & vids),
               "superseded_or_removed_in_bm25": len(removed & bids)}
        out["ok"] = not any(v for k, v in out.items() if k != "live")
        return out

    def repair(self, embed_missing: bool = True) -> dict:
        live = self._live = self.live_ids()
        orphans = sorted(self.vec.ids() - live)
        n_or = self.vec.remove(orphans)
        for c in self.bm25.ids() - live:
            self.bm25.remove(c)
        vids = self.vec.ids()
        missing = [c for c in live if c not in vids and c in self.chunks]
        st: dict = {}
        if missing and embed_missing:
            self.vec.add(missing, self._embed([self._index_text(self.chunks[c]) for c in missing], st))
        bids = self.bm25.ids()
        for c in live:
            if c in self.chunks and c not in bids:
                self.bm25.add(c, self._index_text(self.chunks[c]))
        if n_or or (missing and embed_missing):
            self.flush()
        return {"orphans_removed": n_or, "missing_vectors": len(missing),
                "re_embedded": len(missing) if embed_missing else 0}

    def compact(self) -> dict:
        """Rewrite chunks.jsonl with live chunks only, and compact the vector backend (physical cleanup of THESE
        files only; SSD-level erasure and copies elsewhere, e.g. OS caches or backups, are out of scope)."""
        before = self.f_chunks.stat().st_size if self.f_chunks.exists() else 0
        live = self.live_ids()
        tmp = self.f_chunks.with_suffix(".jsonl.tmp")
        with open(tmp, "w") as f:
            for c in sorted(live):
                if c in self.chunks:
                    f.write(json.dumps(self.chunks[c], ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.f_chunks)
        self.flush()
        return {"chunks_bytes_before": before, "chunks_bytes_after": self.f_chunks.stat().st_size,
                "vectors": self.vec.compact()}

    def stats(self) -> dict:
        docs = self.m["docs"].values()
        by: dict[str, int] = {}
        for d in docs:
            by[d["status"]] = by.get(d["status"], 0) + 1
        src = sum(d["bytes"] for d in docs if d["status"] == "active")
        return {"docs": by, "live_chunks": len(self.chunks), "source_bytes_active": src,
                "chunks_jsonl_bytes": self.f_chunks.stat().st_size if self.f_chunks.exists() else 0,
                "manifest_bytes": self.f_manifest.stat().st_size if self.f_manifest.exists() else 0,
                "vector_bytes": dir_bytes(self.root / "vectors" / self.m["backend"]),
                "live_text_chars": sum(len(r["text"]) for r in self.chunks.values()),
                "index_version": self.m["index_version"]}
