"""Persistent local vector indexes behind one interface: FAISS flat (inner product) and LanceDB (reused).

Vectors are L2-normalised before they reach an index, so inner product = cosine similarity in both backends. Both
are exact (flat scan); no approximate index is used at P3-K scales (<= 10K chunks), so backend differences are
storage/IO/runtime differences, not recall differences.

Deletion semantics differ and are reported, never glossed over:
  faiss  remove_ids drops the vectors from the in-memory index; `save()` rewrites the file atomically, so the saved
         index no longer contains them (the old file is unlinked; SSD block reuse is not controlled or claimed).
  lance  delete() writes a deletion vector; the rows stay in older table versions/fragments on disk until
         `compact()` (optimize + cleanup of old versions) runs.
"""
from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path

import numpy as np


def normalize(v) -> np.ndarray:
    a = np.asarray(v, dtype=np.float32)
    if a.ndim == 1:
        a = a[None, :]
    n = np.linalg.norm(a, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return a / n


def dir_bytes(path: Path) -> int:
    path = Path(path)
    if path.is_file():
        return path.stat().st_size
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file()) if path.exists() else 0


def _atomic_write_text(path: Path, text: str):
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class FaissFlat:
    name = "faiss"

    def __init__(self, path: str | Path, dim: int, mmap: bool = False):
        import faiss
        self.faiss, self.path, self.dim = faiss, Path(path), dim
        self.path.mkdir(parents=True, exist_ok=True)
        self.f_index, self.f_ids = self.path / "index.faiss", self.path / "ids.json"
        self.mmap = mmap
        if self.f_index.exists():
            flags = faiss.IO_FLAG_MMAP | faiss.IO_FLAG_READ_ONLY if mmap else 0
            self.index = faiss.read_index(str(self.f_index), flags)
            meta = json.loads(self.f_ids.read_text())
            self.i2s = {int(k): v for k, v in meta["ids"].items()}
            self.next_id = meta["next_id"]
        else:
            self.index = faiss.IndexIDMap2(faiss.IndexFlatIP(dim))
            self.i2s, self.next_id = {}, 0
        self.s2i = {v: k for k, v in self.i2s.items()}
        self.reconciled = self._reconcile() if self.f_index.exists() else {}

    def _reconcile(self) -> dict:
        """index.faiss and ids.json are replaced one after the other; a crash between the two leaves vectors without a
        mapping (or mappings without vectors). Drop both kinds (repair re-embeds live chunks that lost their vector)
        and move next_id past every id present, so numeric ids are never reused (found by the P3-K6 crash matrix)."""
        present = set(self.faiss.vector_to_array(self.index.id_map).tolist()) if self.index.ntotal else set()
        unmapped = sorted(present - set(self.i2s))
        stale = [n for n in self.i2s if n not in present]
        for n in stale:
            self.s2i.pop(self.i2s.pop(n), None)
        if unmapped and not self.mmap:
            self.index.remove_ids(np.asarray(unmapped, dtype=np.int64))
        self.next_id = max([self.next_id, *[n + 1 for n in present]])
        return {"unmapped_vectors": len(unmapped), "mappings_without_vector": len(stale)}

    def __len__(self):
        return self.index.ntotal

    def ids(self) -> set[str]:
        return set(self.s2i)

    def add(self, ids: list[str], vecs) -> None:
        if not ids:
            return
        self.remove([i for i in ids if i in self.s2i])
        v = normalize(vecs)
        if v.shape[1] != self.dim:
            raise ValueError(f"vector dim {v.shape[1]} != {self.dim}")
        nums = np.arange(self.next_id, self.next_id + len(ids), dtype=np.int64)
        self.next_id += len(ids)
        self.index.add_with_ids(v, nums)
        for s, n in zip(ids, nums.tolist()):
            self.i2s[n], self.s2i[s] = s, n

    def remove(self, ids: list[str]) -> int:
        nums = [self.s2i.pop(s) for s in ids if s in self.s2i]
        for n in nums:
            self.i2s.pop(n, None)
        if nums:
            self.index.remove_ids(np.asarray(nums, dtype=np.int64))
        return len(nums)

    def get(self, ids: list[str]) -> dict[str, np.ndarray]:
        return {s: self.index.reconstruct(self.s2i[s]) for s in ids if s in self.s2i}

    def search(self, q, k: int) -> list[tuple[str, float]]:
        if self.index.ntotal == 0:
            return []
        D, I = self.index.search(normalize(q), min(k, self.index.ntotal))
        return [(self.i2s[int(i)], float(d)) for d, i in zip(D[0], I[0]) if i >= 0 and int(i) in self.i2s]

    def save(self) -> None:
        tmp = self.f_index.with_suffix(".faiss.tmp")
        self.faiss.write_index(self.index, str(tmp))
        fd = os.open(tmp, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, self.f_index)
        _atomic_write_text(self.f_ids, json.dumps({"ids": {str(k): v for k, v in self.i2s.items()},
                                                   "next_id": self.next_id}))

    def compact(self) -> dict:
        return {"note": "flat index file is rewritten without removed vectors on every save"}

    def files(self) -> list[Path]:
        return [p for p in (self.f_index, self.f_ids) if p.exists()]


class LanceFlat:
    """The repository's existing vector store (LanceDB), reused as a document index with brute-force search."""
    name = "lance"
    TABLE = "chunks"

    def __init__(self, path: str | Path, dim: int):
        import lancedb
        import pyarrow as pa
        self.path, self.dim = Path(path), dim
        self.db = lancedb.connect(str(self.path))
        names = self.db.list_tables() if hasattr(self.db, "list_tables") else self.db.table_names()
        names = getattr(names, "tables", names)
        if self.TABLE in names:
            self.tbl = self.db.open_table(self.TABLE)
        else:
            schema = pa.schema([pa.field("id", pa.string()), pa.field("vector", pa.list_(pa.float32(), dim))])
            self.tbl = self.db.create_table(self.TABLE, schema=schema)
        self._ids = set(self.tbl.to_arrow().column("id").to_pylist())

    def __len__(self):
        return len(self._ids)

    def ids(self) -> set[str]:
        return set(self._ids)

    @staticmethod
    def _in(ids):
        return "id IN (" + ", ".join("'" + i.replace("'", "''") + "'" for i in ids) + ")"

    def add(self, ids: list[str], vecs) -> None:
        if not ids:
            return
        self.remove([i for i in ids if i in self._ids])
        v = normalize(vecs)
        self.tbl.add([{"id": i, "vector": row.tolist()} for i, row in zip(ids, v)])
        self._ids |= set(ids)

    def remove(self, ids: list[str]) -> int:
        ids = [i for i in ids if i in self._ids]
        for s in range(0, len(ids), 500):
            self.tbl.delete(self._in(ids[s:s + 500]))
        self._ids -= set(ids)
        return len(ids)

    def get(self, ids: list[str]) -> dict[str, np.ndarray]:
        want = [i for i in ids if i in self._ids]
        if not want:
            return {}
        t = self.tbl.search().where(self._in(want)).limit(len(want)).to_arrow()
        return {i: np.asarray(v, dtype=np.float32) for i, v in zip(t.column("id").to_pylist(),
                                                                    t.column("vector").to_pylist())}

    def search(self, q, k: int) -> list[tuple[str, float]]:
        if not self._ids:
            return []
        rows = self.tbl.search(normalize(q)[0].tolist()).metric("dot").limit(min(k, len(self._ids))).to_list()
        # lance "dot" distance is 1 - dot for normalised vectors
        return [(r["id"], 1.0 - float(r["_distance"])) for r in rows]

    def save(self) -> None:
        pass                                   # every add/delete is already a committed table version

    def compact(self) -> dict:
        before = dir_bytes(self.path)
        n_ver = len(self.tbl.list_versions())
        self.tbl.optimize(cleanup_older_than=timedelta(seconds=0))
        return {"bytes_before": before, "bytes_after": dir_bytes(self.path), "versions_before": n_ver,
                "versions_after": len(self.tbl.list_versions())}

    def files(self) -> list[Path]:
        return [p for p in self.path.rglob("*") if p.is_file()]


BACKENDS = {"faiss": FaissFlat, "lance": LanceFlat}
