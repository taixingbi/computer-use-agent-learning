"""LanceDB vector index. Holds ONLY active memories; SQLite remains the source of truth."""
from __future__ import annotations

from pathlib import Path

import lancedb
import pyarrow as pa


def _q(s: str) -> str:
    return s.replace("'", "''")


class LanceIndex:
    TABLE = "memories"

    def __init__(self, path: str | Path, dim: int, table: str | None = None):
        self.dim = dim
        if table:
            self.TABLE = table
        self.db = lancedb.connect(str(path))
        schema = pa.schema([pa.field("id", pa.string()), pa.field("user_id", pa.string()),
                            pa.field("vector", pa.list_(pa.float32(), dim))])
        if self.TABLE in self.db.table_names():
            self.tbl = self.db.open_table(self.TABLE)
        else:
            self.tbl = self.db.create_table(self.TABLE, schema=schema)

    def upsert(self, mem_id: str, user_id: str, vector: list[float]):
        if len(vector) != self.dim:
            raise ValueError(f"vector dim {len(vector)} != {self.dim}")
        self.tbl.delete(f"id = '{_q(mem_id)}'")
        self.tbl.add([{"id": mem_id, "user_id": user_id, "vector": vector}])

    def remove(self, mem_id: str):
        self.tbl.delete(f"id = '{_q(mem_id)}'")

    def ids(self, user_id: str | None = None) -> set[str]:
        df = self.tbl.to_arrow()
        if user_id is not None:
            return {i for i, u in zip(df["id"].to_pylist(), df["user_id"].to_pylist()) if u == user_id}
        return set(df["id"].to_pylist())

    def search(self, user_id: str, vector: list[float], k: int) -> list[tuple[str, float]]:
        """Return [(id, cosine_similarity)] for the user's active memories."""
        if self.tbl.count_rows() == 0:
            return []
        rows = (self.tbl.search(vector).metric("cosine").where(f"user_id = '{_q(user_id)}'", prefilter=True)
                .limit(k).to_list())
        return [(r["id"], 1.0 - float(r["_distance"])) for r in rows]
