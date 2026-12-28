"""Deletion hardening + byte-level audit.

Known gaps (measured in P2, see reports/P2A_memory_fidelity.md §Deletion):
  1. LanceDB keeps every table version; delete() only writes a new version. Old versions remain
     checkout()-able and the deleted row's bytes remain in data files until old versions are cleaned up.
  2. SQLite UPDATE/DELETE leaves old bytes in free pages (and the WAL/journal) unless secure_delete is on
     and the file is VACUUMed.
  3. Tombstone mode intentionally keeps text (audit). Only purge mode removes content.
  4. Vectors of deleted text are themselves derived personal data (embedding inversion is possible),
     so they must be removed from old LanceDB versions too.

hard_purge() closes all four for the stores we control. It cannot reach: OS-level copies (APFS
snapshots, Time Machine, swap, SSD remapped blocks), LM Studio server logs/caches, or anything already
sent into a prompt. Those are out of scope and listed as residual risks.
"""
from __future__ import annotations

import datetime
import os
import sqlite3
import warnings
from pathlib import Path


def sqlite_secure_purge(db: sqlite3.Connection) -> None:
    db.execute("PRAGMA secure_delete=ON")
    db.commit()
    db.execute("VACUUM")
    db.commit()


def lance_cleanup(index) -> dict:
    tbl = index.tbl
    before = len(tbl.list_versions())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tbl.optimize(cleanup_older_than=datetime.timedelta(0), delete_unverified=True)
    index.tbl = index.db.open_table(index.TABLE)
    return {"versions_before": before, "versions_after": len(index.tbl.list_versions())}


def purge_deleted_rows(store) -> int:
    """Overwrite text of deleted memories/raw turns (all lineage versions) and their history rows."""
    db = store.db
    n = 0
    for r in db.execute("SELECT DISTINCT lineage_id FROM memories WHERE status='deleted'").fetchall():
        ids = [x[0] for x in db.execute("SELECT id FROM memories WHERE lineage_id=?", (r[0],))]
        q = ",".join("?" * len(ids))
        db.execute(f"UPDATE memories SET text='[purged]', source_excerpt=NULL WHERE id IN ({q})", ids)
        db.execute(f"UPDATE history SET old_text='[purged]', new_text='[purged]', fact_text='[purged]' "
                   f"WHERE memory_id IN ({q})", ids)
        try:
            db.execute(f"UPDATE memory_evidence SET evidence_quote='[purged]', attrs=NULL WHERE memory_id IN ({q})", ids)
        except sqlite3.OperationalError:
            pass
        n += len(ids)
    try:
        db.execute("UPDATE raw_turns SET text='[purged]' WHERE status='deleted'")
    except sqlite3.OperationalError:
        pass
    db.commit()
    return n


def hard_purge(store, indexes: list) -> dict:
    n = purge_deleted_rows(store)
    sqlite_secure_purge(store.db)
    return {"purged_memory_rows": n, "lance": [lance_cleanup(ix) for ix in indexes]}


def byte_audit(root: str | Path, needles: list[str | bytes]) -> dict:
    """Return {needle: [files containing it]} for every file under root (incl. -wal/-journal)."""
    root = Path(root)
    out = {}
    blobs = {}
    for dp, _, fs in os.walk(root):
        for f in fs:
            p = Path(dp) / f
            try:
                blobs[str(p.relative_to(root))] = p.read_bytes()
            except OSError:
                continue
    for nd in needles:
        b = nd.encode() if isinstance(nd, str) else nd
        out[nd if isinstance(nd, str) else nd.hex()[:24]] = [k for k, v in blobs.items() if b in v]
    return out
