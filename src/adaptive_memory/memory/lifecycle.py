"""P3-L1: memory lifecycle on top of the existing SQLite store (store.SQLiteStore + P2 raw_turns).

Reused unchanged: the `memories` table (id, lineage_id, version, status active/superseded/deleted, supersedes /
superseded_by, created_at, event_time, source_*), the `history` audit table and the P2 `raw_turns` table.
Added here (new tables only; existing columns and semantics are untouched):

  lifecycle   per memory version: slot, value, valid_from / valid_to (VALID time: when the fact held for the user)
              and recorded_at (TRANSACTION time: when the system learned it). Bitemporal on purpose: "where did I
              live in March" is a valid-time question; "what did the assistant believe on Monday" is a
              transaction-time question.
  forgotten   explicit deletions. Stores only unsalted SHA-256 hashes of normalized forgotten terms plus their
              token length, never the terms themselves, so the blocklist does not re-store deleted content in clear (short terms such as
              a city name remain guessable by dictionary attack; a keyed hash is a later hardening step).
  provenance  which memory versions / raw turns were placed in which request's context, at which position, and
              their status at the time of use.

Status vocabulary (identifiers are stable: `lineage_id` identifies a fact across versions, `id` one version):
  current     status 'active' (exactly one per lineage, unless the lineage is deleted).
  historical  status 'superseded': a past version. Still retrievable for historical questions (as_of / history),
              never presented as current.
  deleted     status 'deleted' on EVERY version of the lineage. Never retrievable by any API here, and raw turns
              containing a forgotten term are blocked from raw-evidence fallback (`raw_allowed`, `filter_raw`).
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass

from .store import MemoryRecord, SQLiteStore, now_iso

RAW_SQL = """
CREATE TABLE IF NOT EXISTS raw_turns (
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, session_id TEXT, turn_idx INTEGER, date TEXT, role TEXT,
  text TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active', deleted_at TEXT, delete_reason TEXT);
CREATE TABLE IF NOT EXISTS memory_evidence (
  memory_id TEXT NOT NULL, raw_turn_id TEXT, evidence_quote TEXT, evidence_verified INTEGER, attrs TEXT);
"""  # identical to p2_methods.EVIDENCE_SCHEMA_SQL (kept here to avoid importing the LLM pipeline)

LIFECYCLE_SQL = """
CREATE TABLE IF NOT EXISTS lifecycle (
  memory_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, slot TEXT, value TEXT,
  valid_from TEXT NOT NULL, valid_to TEXT, recorded_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_lc_user_slot ON lifecycle(user_id, slot);
CREATE TABLE IF NOT EXISTS forgotten (
  user_id TEXT NOT NULL, lineage_id TEXT, term_hash TEXT NOT NULL, n_tokens INTEGER NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS provenance (
  request_id TEXT NOT NULL, user_id TEXT NOT NULL, position INTEGER NOT NULL, kind TEXT NOT NULL,
  item_id TEXT NOT NULL, lineage_id TEXT, version INTEGER, status_at_use TEXT, ts TEXT NOT NULL);
"""

_TOK = re.compile(r"\w+", re.UNICODE)


def tokens(text: str) -> list[str]:
    return _TOK.findall(text.lower())


def term_hash(term: str) -> tuple[str, int]:
    t = tokens(term)
    return hashlib.sha256(" ".join(t).encode()).hexdigest(), len(t)


@dataclass
class Fact:
    """A memory version with its lifecycle fields."""
    rec: MemoryRecord
    slot: str | None
    value: str | None
    valid_from: str
    valid_to: str | None
    recorded_at: str

    @property
    def id(self):
        return self.rec.id

    @property
    def lineage_id(self):
        return self.rec.lineage_id

    @property
    def version(self):
        return self.rec.version

    @property
    def status(self):
        return self.rec.status

    @property
    def text(self):
        return self.rec.text

    def holds_at(self, t: str) -> bool:
        return self.valid_from <= t and (self.valid_to is None or t < self.valid_to)


class LifecycleStore(SQLiteStore):
    def __init__(self, path):
        super().__init__(path)
        self.db.executescript(RAW_SQL + LIFECYCLE_SQL)
        self.db.commit()
        self._blk: dict[str, set[tuple[str, int]]] = {}

    # ------------------------------------------------------------------ writes
    def _lc(self, rec, slot, value, valid_from, recorded_at):
        self.db.execute("INSERT INTO lifecycle (memory_id,user_id,slot,value,valid_from,valid_to,recorded_at) "
                        "VALUES (?,?,?,?,?,NULL,?)", (rec.id, rec.user_id, slot, value, valid_from, recorded_at))

    def active_slot(self, user_id: str, slot: str) -> Fact | None:
        r = self.db.execute("SELECT m.id FROM memories m JOIN lifecycle l ON l.memory_id=m.id "
                            "WHERE m.user_id=? AND l.slot=? AND m.status='active'", (user_id, slot)).fetchone()
        return self.fact(r[0]) if r else None

    def assert_fact(self, user_id: str, text: str, *, slot: str | None, value: str | None, valid_from: str,
                    recorded_at: str | None = None, session_id=None, turn_idx=None, excerpt=None) -> tuple[Fact, str]:
        """Record a fact. With a slot: same value -> NOOP; different value -> new version that supersedes the
        current one and closes its validity interval at `valid_from`. Returns (fact, event)."""
        ts = recorded_at or now_iso()
        cur = self.active_slot(user_id, slot) if slot else None
        if cur is not None and cur.value is not None and value is not None and _same(cur.value, value):
            return cur, "NOOP"
        if cur is not None:
            if valid_from < cur.valid_from:
                raise ValueError(f"update valid_from {valid_from} precedes current version {cur.valid_from}")
            new = self.supersede(cur.rec, text, event_time=valid_from, session_id=session_id, turn_idx=turn_idx,
                                 excerpt=excerpt, created_at=ts)
            self.db.execute("UPDATE lifecycle SET valid_to=? WHERE memory_id=?", (valid_from, cur.id))
            self._lc(new, slot, value, valid_from, ts)
            self.log(user_id, "UPDATE", new.id, old_text=cur.text, new_text=text, session_id=session_id,
                     turn_idx=turn_idx, decided_by="lifecycle", commit=False)
            ev = "UPDATE"
        else:
            new = self.add(user_id, text, event_time=valid_from, session_id=session_id, turn_idx=turn_idx,
                           excerpt=excerpt, created_at=ts)
            self._lc(new, slot, value, valid_from, ts)
            self.log(user_id, "ADD", new.id, new_text=text, session_id=session_id, turn_idx=turn_idx,
                     decided_by="lifecycle", commit=False)
            ev = "ADD"
        self.db.commit()
        return self.fact(new.id), ev

    def add_raw(self, user_id: str, text: str, *, session_id=None, turn_idx=None, date=None, role="user") -> str:
        rid = uuid.uuid4().hex
        self.db.execute("INSERT INTO raw_turns (id,user_id,session_id,turn_idx,date,role,text) VALUES (?,?,?,?,?,?,?)",
                        (rid, user_id, session_id, turn_idx, date, role, text))
        self.db.commit()
        return rid

    def link_evidence(self, memory_id: str, raw_turn_id: str, quote: str | None = None):
        self.db.execute("INSERT INTO memory_evidence (memory_id,raw_turn_id,evidence_quote,evidence_verified) "
                        "VALUES (?,?,?,1)", (memory_id, raw_turn_id, quote))
        self.db.commit()

    def forget(self, user_id: str, *, lineage_id: str | None = None, terms: list[str] = (), reason="user_request",
               ts: str | None = None, purge: bool = False) -> dict:
        """Explicit deletion. Deletes EVERY version of the lineage (historical versions too), blocks the given
        terms and every deleted version's slot value from raw fallback, and marks linked or matching raw turns
        deleted. Distinct from supersession: a superseded fact is history; a forgotten fact is gone."""
        ts = ts or now_iso()
        block = list(terms)
        ids = []
        if lineage_id:
            rows = self.db.execute("SELECT m.id, l.value FROM memories m LEFT JOIN lifecycle l ON l.memory_id=m.id "
                                   "WHERE m.lineage_id=? AND m.user_id=?", (lineage_id, user_id)).fetchall()
            ids = [r[0] for r in rows]
            block += [r[1] for r in rows if r[1]]
            q = ",".join("?" * len(ids))
            self.db.execute(f"UPDATE memories SET status='deleted', deleted_at=?, delete_reason=?, updated_at=? "
                            f"WHERE id IN ({q})", (ts, reason, ts, *ids))
            self.log(user_id, "FORGET", lineage_id, reason=reason, decided_by="lifecycle",
                     detail={"versions": len(ids)}, commit=False)
        for t in block:
            h, n = term_hash(t)
            if n:
                self.db.execute("INSERT INTO forgotten (user_id,lineage_id,term_hash,n_tokens,ts) VALUES (?,?,?,?,?)",
                                (user_id, lineage_id, h, n, ts))
        self._blk.pop(user_id, None)
        # cascade to raw evidence: linked turns + any turn containing a blocked term
        n_raw = 0
        linked = set()
        if ids:
            q = ",".join("?" * len(ids))
            linked = {r[0] for r in self.db.execute(f"SELECT raw_turn_id FROM memory_evidence WHERE memory_id IN ({q})",
                                                    ids) if r[0]}
        for rid, text in self.db.execute("SELECT id, text FROM raw_turns WHERE user_id=? AND status='active'",
                                         (user_id,)).fetchall():
            if rid in linked or self._contains_blocked(user_id, text):
                self.db.execute("UPDATE raw_turns SET status='deleted', deleted_at=?, delete_reason=? WHERE id=?",
                                (ts, reason, rid))
                n_raw += 1
        if purge and ids:
            q = ",".join("?" * len(ids))
            self.db.execute(f"UPDATE memories SET text='[purged]', source_excerpt=NULL WHERE id IN ({q})", ids)
            self.db.execute(f"UPDATE lifecycle SET value=NULL WHERE memory_id IN ({q})", ids)
            self.db.execute(f"UPDATE history SET old_text='[purged]', new_text='[purged]', fact_text='[purged]' "
                            f"WHERE memory_id IN ({q})", ids)
            self.db.execute("UPDATE raw_turns SET text='[purged]' WHERE user_id=? AND status='deleted'", (user_id,))
        self.db.commit()
        return {"versions_deleted": len(ids), "raw_deleted": n_raw, "terms_blocked": len(block)}

    def record_provenance(self, request_id: str, user_id: str, items: list[tuple[str, str]]):
        """items: [(kind 'mem'|'raw', id)] in prompt order. Status is captured at use time."""
        ts = now_iso()
        for pos, (kind, iid) in enumerate(items):
            lin = ver = None
            if kind == "mem":
                r = self.get(iid)
                lin, ver, st = (r.lineage_id, r.version, r.status) if r else (None, None, "missing")
            else:
                row = self.db.execute("SELECT status FROM raw_turns WHERE id=?", (iid,)).fetchone()
                st = row[0] if row else "missing"
            self.db.execute("INSERT INTO provenance (request_id,user_id,position,kind,item_id,lineage_id,version,"
                            "status_at_use,ts) VALUES (?,?,?,?,?,?,?,?,?)",
                            (request_id, user_id, pos, kind, iid, lin, ver, st, ts))
        self.db.commit()

    # ------------------------------------------------------------------ reads
    def fact(self, mem_id: str) -> Fact | None:
        rec = self.get(mem_id)
        if rec is None:
            return None
        lc = self.db.execute("SELECT slot,value,valid_from,valid_to,recorded_at FROM lifecycle WHERE memory_id=?",
                             (mem_id,)).fetchone()
        if lc is None:  # legacy memory written without lifecycle fields: valid from its event/creation time
            return Fact(rec, None, None, rec.event_time or rec.created_at, None, rec.created_at)
        return Fact(rec, *lc)

    def _facts(self, user_id, where="", args=()):
        rows = self.db.execute(f"SELECT id FROM memories WHERE user_id=? {where} ORDER BY created_at, version",
                               (user_id, *args))
        return [self.fact(r[0]) for r in rows]

    def current(self, user_id: str) -> list[Fact]:
        return self._facts(user_id, "AND status='active'")

    def as_of(self, user_id: str, t: str) -> list[Fact]:
        """Facts that held at valid time t (current or historical). Deleted lineages never appear."""
        return [f for f in self._facts(user_id, "AND status!='deleted'") if f.holds_at(t)]

    def known_at(self, user_id: str, t: str) -> list[Fact]:
        """What the store believed at transaction time t (recorded by t and not yet superseded by t)."""
        out = []
        for f in self._facts(user_id, "AND status!='deleted'"):
            if f.recorded_at > t:
                continue
            nxt = self.get(f.rec.superseded_by) if f.rec.superseded_by else None
            if nxt is None or nxt.created_at > t:
                out.append(f)
        return out

    def history_of(self, user_id: str, slot: str) -> list[Fact]:
        """All non-deleted versions of a slot, oldest first."""
        rows = self.db.execute("SELECT m.id FROM memories m JOIN lifecycle l ON l.memory_id=m.id WHERE m.user_id=? "
                               "AND l.slot=? AND m.status!='deleted' ORDER BY m.version", (user_id, slot))
        return [self.fact(r[0]) for r in rows]

    def raw(self, user_id: str, include_deleted=False) -> list[dict]:
        q = "SELECT * FROM raw_turns WHERE user_id=?" + ("" if include_deleted else " AND status='active'")
        return [dict(r) for r in self.db.execute(q + " ORDER BY date, turn_idx", (user_id,))]

    def _blocked(self, user_id):
        if user_id not in self._blk:
            self._blk[user_id] = {(r[0], r[1]) for r in self.db.execute(
                "SELECT term_hash, n_tokens FROM forgotten WHERE user_id=?", (user_id,))}
        return self._blk[user_id]

    def _contains_blocked(self, user_id, text) -> bool:
        blk = self._blocked(user_id)
        if not blk:
            return False
        toks = tokens(text)
        for n in {n for _, n in blk}:
            for i in range(len(toks) - n + 1):
                if (hashlib.sha256(" ".join(toks[i:i + n]).encode()).hexdigest(), n) in blk:
                    return True
        return False

    def raw_allowed(self, user_id: str, raw_id: str | None = None, text: str | None = None) -> bool:
        """Gate for raw-evidence fallback: the turn must be active and must not contain a forgotten term.
        The text check also covers copies of raw text held outside SQLite (e.g. an old vector-index version)."""
        if raw_id is not None:
            row = self.db.execute("SELECT status, text FROM raw_turns WHERE id=?", (raw_id,)).fetchone()
            if row is None or row[0] != "active":
                return False
            text = row[1] if text is None else text
        return not (text and self._contains_blocked(user_id, text))

    def filter_raw(self, user_id: str, items: list[tuple[str | None, str]]) -> list[int]:
        """Indices of (raw_id, text) items that may be shown."""
        return [i for i, (rid, t) in enumerate(items) if self.raw_allowed(user_id, rid, t)]

    def text_leaks(self, user_id: str, text: str) -> bool:
        """True if text contains any forgotten term (evaluation and defense-in-depth check)."""
        return self._contains_blocked(user_id, text)

    def provenance(self, request_id: str) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM provenance WHERE request_id=? ORDER BY position",
                                                 (request_id,))]

    def integrity(self, user_id: str) -> dict:
        """Invariants: <=1 active version per lineage; deleted lineages have no non-deleted version; validity
        intervals of a slot do not overlap; no active raw turn contains a forgotten term."""
        bad = {}
        bad["multi_active"] = [r[0] for r in self.db.execute(
            "SELECT lineage_id FROM memories WHERE user_id=? AND status='active' GROUP BY lineage_id HAVING COUNT(*)>1",
            (user_id,))]
        bad["partial_delete"] = [r[0] for r in self.db.execute(
            "SELECT lineage_id FROM memories WHERE user_id=? GROUP BY lineage_id "
            "HAVING SUM(status='deleted')>0 AND SUM(status!='deleted')>0", (user_id,))]
        overl = []
        slots = [r[0] for r in self.db.execute("SELECT DISTINCT slot FROM lifecycle WHERE user_id=? AND slot IS NOT NULL",
                                               (user_id,))]
        for s in slots:
            h = self.history_of(user_id, s)
            for a, b in zip(h, h[1:]):
                if a.valid_to is None or a.valid_to > b.valid_from:
                    overl.append(s)
        bad["overlap"] = overl
        bad["raw_leak"] = [r["id"] for r in self.raw(user_id) if self._contains_blocked(user_id, r["text"])]
        return {k: v for k, v in bad.items() if v}


def _same(a: str, b: str) -> bool:
    return tokens(a) == tokens(b)


def dumps_fact(f: Fact) -> str:
    return json.dumps({"id": f.id, "lineage": f.lineage_id, "v": f.version, "status": f.status, "slot": f.slot,
                       "valid_from": f.valid_from, "valid_to": f.valid_to})
