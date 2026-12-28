"""SQLite metadata store: the source of truth for memory status, versions, provenance and history.

Status semantics
  active      : current fact; the ONLY status ever retrieved or placed in context.
  superseded  : replaced by a newer version (UPDATE). Kept for provenance / audit, never treated as current.
  deleted     : removed by DELETE (contradiction or explicit forget). Tombstone keeps text for audit;
                purge mode overwrites the text of the whole version lineage and its history rows.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  lineage_id TEXT NOT NULL,
  version INTEGER NOT NULL,
  text TEXT NOT NULL,
  norm_hash TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('active','superseded','deleted')),
  event_time TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  source_session TEXT,
  source_turn INTEGER,
  source_excerpt TEXT,
  supersedes TEXT,
  superseded_by TEXT,
  deleted_at TEXT,
  delete_reason TEXT
);
CREATE INDEX IF NOT EXISTS idx_mem_user_status ON memories(user_id, status);
CREATE INDEX IF NOT EXISTS idx_mem_hash ON memories(user_id, norm_hash, status);
CREATE TABLE IF NOT EXISTS history (
  event_id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  user_id TEXT NOT NULL,
  memory_id TEXT,
  event TEXT NOT NULL,
  old_text TEXT,
  new_text TEXT,
  fact_text TEXT,
  reason TEXT,
  session_id TEXT,
  turn_idx INTEGER,
  conflict INTEGER DEFAULT 0,
  decided_by TEXT,
  detail TEXT
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize(text: str) -> str:
    t = text.lower().strip()
    t = re.sub(r"[^\w\s]", "", t)
    return re.sub(r"\s+", " ", t)


def norm_hash(text: str) -> str:
    return hashlib.sha256(normalize(text).encode()).hexdigest()[:32]


@dataclass
class MemoryRecord:
    id: str
    user_id: str
    lineage_id: str
    version: int
    text: str
    status: str
    event_time: str | None
    created_at: str
    updated_at: str
    source_session: str | None
    source_turn: int | None
    source_excerpt: str | None
    supersedes: str | None
    superseded_by: str | None
    deleted_at: str | None
    delete_reason: str | None
    norm_hash: str = ""


class SQLiteStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self):
        self.db.close()

    # ---------- reads ----------
    def _rec(self, row) -> MemoryRecord | None:
        return MemoryRecord(**dict(row)) if row else None

    def get(self, mem_id: str) -> MemoryRecord | None:
        return self._rec(self.db.execute("SELECT * FROM memories WHERE id=?", (mem_id,)).fetchone())

    def list(self, user_id: str, status: str | None = "active") -> list[MemoryRecord]:
        if status is None:
            rows = self.db.execute("SELECT * FROM memories WHERE user_id=? ORDER BY created_at, version", (user_id,))
        else:
            rows = self.db.execute("SELECT * FROM memories WHERE user_id=? AND status=? ORDER BY created_at, version",
                                   (user_id, status))
        return [self._rec(r) for r in rows]

    def find_active_by_hash(self, user_id: str, h: str) -> MemoryRecord | None:
        return self._rec(self.db.execute(
            "SELECT * FROM memories WHERE user_id=? AND norm_hash=? AND status='active'", (user_id, h)).fetchone())

    def history(self, user_id: str) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM history WHERE user_id=? ORDER BY event_id", (user_id,))]

    # ---------- writes (each is one transaction) ----------
    def log(self, user_id, event, memory_id=None, old_text=None, new_text=None, fact_text=None, reason=None,
            session_id=None, turn_idx=None, conflict=False, decided_by=None, detail=None, commit=True):
        self.db.execute(
            "INSERT INTO history (ts,user_id,memory_id,event,old_text,new_text,fact_text,reason,session_id,turn_idx,"
            "conflict,decided_by,detail) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (now_iso(), user_id, memory_id, event, old_text, new_text, fact_text, reason, session_id, turn_idx,
             int(conflict), decided_by, json.dumps(detail) if detail is not None else None))
        if commit:
            self.db.commit()

    def add(self, user_id: str, text: str, *, event_time=None, session_id=None, turn_idx=None, excerpt=None,
            created_at=None, lineage_id=None, version=1, supersedes=None) -> MemoryRecord:
        mid = uuid.uuid4().hex
        ts = created_at or now_iso()
        self.db.execute(
            "INSERT INTO memories (id,user_id,lineage_id,version,text,norm_hash,status,event_time,created_at,updated_at,"
            "source_session,source_turn,source_excerpt,supersedes) VALUES (?,?,?,?,?,?, 'active',?,?,?,?,?,?,?)",
            (mid, user_id, lineage_id or mid, version, text, norm_hash(text), event_time, ts, ts, session_id,
             turn_idx, (excerpt or "")[:500] or None, supersedes))
        return self.get(mid)

    def supersede(self, old: MemoryRecord, new_text: str, **kw) -> MemoryRecord:
        if old.status != "active":
            raise ValueError(f"cannot update non-active memory {old.id} ({old.status})")
        new = self.add(old.user_id, new_text, lineage_id=old.lineage_id, version=old.version + 1,
                       supersedes=old.id, **kw)
        self.db.execute("UPDATE memories SET status='superseded', superseded_by=?, updated_at=? WHERE id=?",
                        (new.id, new.created_at, old.id))
        return new

    def delete(self, mem: MemoryRecord, reason: str, *, purge: bool = False, ts: str | None = None):
        if mem.status != "active":
            raise ValueError(f"cannot delete non-active memory {mem.id} ({mem.status})")
        ts = ts or now_iso()
        self.db.execute("UPDATE memories SET status='deleted', deleted_at=?, delete_reason=?, updated_at=? WHERE id=?",
                        (ts, reason, ts, mem.id))
        if purge:  # erase content of every version in the lineage, and history text
            ids = [r["id"] for r in self.db.execute("SELECT id FROM memories WHERE lineage_id=?", (mem.lineage_id,))]
            self.db.execute("UPDATE memories SET text='[purged]', source_excerpt=NULL WHERE lineage_id=?",
                            (mem.lineage_id,))
            q = ",".join("?" * len(ids))
            self.db.execute(f"UPDATE history SET old_text='[purged]', new_text='[purged]', fact_text='[purged]' "
                            f"WHERE memory_id IN ({q})", ids)

    def commit(self):
        self.db.commit()

    def rollback(self):
        self.db.rollback()
