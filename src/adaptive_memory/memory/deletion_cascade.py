"""P3-L dev: deletion cascade beyond exact terms (dev only; nothing here is frozen).

`LifecycleStore.forget` (P3-L1) deletes every version of a lineage, its linked raw evidence and any raw turn that
contains a forgotten term (exact token sequence, hashed). P3-L2 measured that paraphrased references bypass it
(spelled-out codes, nicknames). This module adds layers, each switchable so that every layer is measured separately:

  canon     canonical representations: case, punctuation, digit separators and number words ("seven seven three
            one", "77-31", "7 7 3 1" -> "7731"). Hashes of canonical forms are blocked like exact terms.
  prov      provenance / dependency tracking: a derived item (summary) whose sources include a deleted item is
            deleted; a memory whose ONLY evidence is deleted raw turns is deleted. Recorded by the system when it
            writes the item, so no oracle is needed.
  entity    entity identifiers and aliases: every item linked to the deleted lineage's entity is deleted, and the
            entity's registered aliases are blocked. In the synthetic workloads the links come from ORACLE
            ingestion, so this layer is an upper bound for what an entity linker could provide.
  sem       semantic similarity: items whose embedding is within cosine threshold tau of the deleted content (all
            versions of the lineage, its linked evidence and the deletion request) are deleted.
  sem_llm   similarity candidates (lower threshold) verified by a local LLM yes/no judgement.

What is deleted is LOGICAL: status 'deleted' in SQLite (purge is LifecycleStore's `purge` / `hard_purge`). Copies
outside SQLite (an old vector-index version) are blocked at retrieval time by `allowed`, which checks the item's
status by id and the text against the exact and canonical blocklists. Nothing here deletes KV-cache entries.

Deletion vs update: only `forget` cascades. Updates (supersession) never trigger it, and superseded versions of OTHER
lineages are only deleted if a layer matches them, which is measured as false deletion.

Limits (measured in the dev report, not assumed away):
  * the blocklists match token sequences, so a paraphrase without a shared canonical form (a synonym, a role
    reference such as "my ex") is only caught by prov / entity / sem / sem_llm;
  * sem and sem_llm need the deleted text in clear at forget time (transiently, in memory) to build the query;
    nothing derived from it is stored afterwards, so content written AFTER the forget is only checked by the
    blocklists (no retrieval-time semantic filter);
  * a similarity threshold trades missed references against false deletion of unrelated content.
"""
from __future__ import annotations

import hashlib
import re
import time
import uuid

from .lifecycle import LifecycleStore, tokens
from .store import now_iso

METHODS = ["none", "hash", "canon", "prov", "entity", "sem", "sem_llm"]
LAYERS = {"none": set(), "hash": set(), "canon": {"canon"}, "prov": {"canon", "prov"},
          "entity": {"canon", "prov", "entity"}, "sem": {"canon", "prov", "sem"}, "sem_llm": {"canon", "prov", "sem_llm"}}

CASCADE_SQL = """
CREATE TABLE IF NOT EXISTS forgotten_canon (
  user_id TEXT NOT NULL, lineage_id TEXT, term_hash TEXT NOT NULL, n_tokens INTEGER NOT NULL, ts TEXT NOT NULL,
  source TEXT);
CREATE TABLE IF NOT EXISTS derived (
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, kind TEXT, text TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
  created_at TEXT, deleted_at TEXT, delete_reason TEXT);
CREATE TABLE IF NOT EXISTS derived_from (derived_id TEXT NOT NULL, source_kind TEXT NOT NULL, source_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS entity_link (user_id TEXT NOT NULL, item_kind TEXT NOT NULL, item_id TEXT NOT NULL,
  entity_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS entity_alias (user_id TEXT NOT NULL, entity_id TEXT NOT NULL, alias_hash TEXT NOT NULL,
  n_tokens INTEGER NOT NULL);
"""

NUMW = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
        "seven": "7", "eight": "8", "nine": "9"}


def canon_tokens(text: str) -> list[str]:
    """Lower-case word tokens; number words -> digits; adjacent digit groups merged ("77-31" -> "7731")."""
    out: list[str] = []
    for t in tokens(re.sub(r"(?<=\d),(?=\d{3})", "", text or "")):
        t = NUMW.get(t, t)
        if t.isdigit() and out and out[-1].isdigit():
            out[-1] += t
        else:
            out.append(t)
    return out


def canon_hash(term: str) -> tuple[str, int]:
    t = canon_tokens(term)
    return hashlib.sha256(" ".join(t).encode()).hexdigest(), len(t)


def _windows_hit(toks, blk) -> bool:
    for n in {n for _, n in blk}:
        for i in range(len(toks) - n + 1):
            if (hashlib.sha256(" ".join(toks[i:i + n]).encode()).hexdigest(), n) in blk:
                return True
    return False


def cos(a, b):
    num = sum(x * y for x, y in zip(a, b))
    da = sum(x * x for x in a) ** 0.5
    db = sum(y * y for y in b) ** 0.5
    return num / ((da * db) or 1.0)


class CascadeStore(LifecycleStore):
    def __init__(self, path):
        super().__init__(path)
        self.db.executescript(CASCADE_SQL)
        self.db.commit()
        self._cblk: dict[str, set] = {}

    # ------------------------------------------------------------------ writes (ingestion)
    def add_derived(self, user_id, text, sources: list[tuple[str, str]], kind="summary", created_at=None) -> str:
        did = uuid.uuid4().hex
        self.db.execute("INSERT INTO derived (id,user_id,kind,text,status,created_at) VALUES (?,?,?,?, 'active', ?)",
                        (did, user_id, kind, text, created_at or now_iso()))
        for sk, sid in sources:
            self.db.execute("INSERT INTO derived_from (derived_id,source_kind,source_id) VALUES (?,?,?)", (did, sk, sid))
        self.db.commit()
        return did

    def link_entity(self, user_id, item_kind, item_id, entity_id):
        self.db.execute("INSERT INTO entity_link (user_id,item_kind,item_id,entity_id) VALUES (?,?,?,?)",
                        (user_id, item_kind, item_id, entity_id))
        self.db.commit()

    def register_alias(self, user_id, entity_id, alias):
        h, n = canon_hash(alias)
        self.db.execute("INSERT INTO entity_alias (user_id,entity_id,alias_hash,n_tokens) VALUES (?,?,?,?)",
                        (user_id, entity_id, h, n))
        self.db.commit()

    # ------------------------------------------------------------------ reads
    def derived(self, user_id, include_deleted=False) -> list[dict]:
        q = "SELECT * FROM derived WHERE user_id=?" + ("" if include_deleted else " AND status='active'")
        return [dict(r) for r in self.db.execute(q + " ORDER BY created_at", (user_id,))]

    def item_status(self, kind, iid) -> str:
        if kind == "raw":
            r = self.db.execute("SELECT status FROM raw_turns WHERE id=?", (iid,)).fetchone()
        elif kind == "derived":
            r = self.db.execute("SELECT status FROM derived WHERE id=?", (iid,)).fetchone()
        else:
            r = self.db.execute("SELECT status FROM memories WHERE id=?", (iid,)).fetchone()
        return r[0] if r else "missing"

    def _canon_blocked(self, user_id):
        if user_id not in self._cblk:
            self._cblk[user_id] = {(r[0], r[1]) for r in self.db.execute(
                "SELECT term_hash, n_tokens FROM forgotten_canon WHERE user_id=?", (user_id,))}
        return self._cblk[user_id]

    def content_blocked(self, user_id, text, canon=True) -> bool:
        if self._contains_blocked(user_id, text):
            return True
        blk = self._canon_blocked(user_id) if canon else set()
        return bool(blk) and _windows_hit(canon_tokens(text), blk)

    def allowed(self, user_id, kind, iid, text, canon=True) -> bool:
        """Retrieval-time gate for any stored copy: status by id (covers stale index copies) and content."""
        if iid is not None and self.item_status(kind, iid) != "active" and not (
                kind == "mem" and self.item_status(kind, iid) == "superseded"):
            return False
        return not self.content_blocked(user_id, text, canon)

    # ------------------------------------------------------------------ deletion helpers
    def _del_raw(self, ids, reason, ts):
        for rid in ids:
            self.db.execute("UPDATE raw_turns SET status='deleted', deleted_at=?, delete_reason=? WHERE id=? "
                            "AND status='active'", (ts, reason, rid))

    def _del_derived(self, ids, reason, ts):
        for did in ids:
            self.db.execute("UPDATE derived SET status='deleted', deleted_at=?, delete_reason=? WHERE id=? "
                            "AND status='active'", (ts, reason, did))

    def _del_lineages(self, user_id, lineages, reason, ts):
        for lin in lineages:
            self.db.execute("UPDATE memories SET status='deleted', deleted_at=?, delete_reason=?, updated_at=? "
                            "WHERE lineage_id=? AND user_id=? AND status!='deleted'", (ts, reason, ts, lin, user_id))
            self.log(user_id, "FORGET", lin, reason=reason, decided_by="cascade", commit=False)

    def _block_canon(self, user_id, lineage_id, terms, ts, source):
        for t in terms:
            h, n = canon_hash(t)
            if n:
                self.db.execute("INSERT INTO forgotten_canon (user_id,lineage_id,term_hash,n_tokens,ts,source) "
                                "VALUES (?,?,?,?,?,?)", (user_id, lineage_id, h, n, ts, source))
        self._cblk.pop(user_id, None)

    def _items(self, user_id, exclude_lineage=None):
        """All non-deleted stored items: ('raw'|'derived'|'mem', id, lineage or None, text)."""
        out = [("raw", r["id"], None, r["text"]) for r in self.raw(user_id)]
        out += [("derived", d["id"], None, d["text"]) for d in self.derived(user_id)]
        out += [("mem", f.id, f.lineage_id, f.text) for f in self._facts(user_id, "AND status!='deleted'")
                if f.lineage_id != exclude_lineage]
        return out

    def _delete(self, user_id, hits, reason, ts):
        raw = [i for k, i, _, _ in hits if k == "raw"]
        der = [i for k, i, _, _ in hits if k == "derived"]
        lins = {lin for k, _, lin, _ in hits if k == "mem"}
        self._del_raw(raw, reason, ts)
        self._del_derived(der, reason, ts)
        self._del_lineages(user_id, lins, reason, ts)
        return {"raw": len(raw), "derived": len(der), "lineages": len(lins)}

    def _dependencies(self, user_id, ts) -> dict:
        """Fixpoint: derived items with a deleted source; memories whose every evidence turn is deleted."""
        n = {"derived": 0, "lineages": 0}
        while True:
            dead = [r[0] for r in self.db.execute(
                "SELECT DISTINCT d.id FROM derived d JOIN derived_from f ON f.derived_id=d.id "
                "LEFT JOIN raw_turns r ON f.source_kind='raw' AND r.id=f.source_id "
                "LEFT JOIN memories m ON f.source_kind='mem' AND m.id=f.source_id "
                "LEFT JOIN derived s ON f.source_kind='derived' AND s.id=f.source_id "
                "WHERE d.user_id=? AND d.status='active' AND "
                "(r.status='deleted' OR m.status='deleted' OR s.status='deleted')", (user_id,))]
            lins = [r[0] for r in self.db.execute(
                "SELECT m.lineage_id FROM memories m JOIN memory_evidence e ON e.memory_id=m.id "
                "JOIN raw_turns r ON r.id=e.raw_turn_id WHERE m.user_id=? AND m.status!='deleted' "
                "GROUP BY m.lineage_id HAVING SUM(r.status!='deleted')=0", (user_id,))]
            if not dead and not lins:
                return n
            self._del_derived(dead, "cascade:dependency", ts)
            self._del_lineages(user_id, lins, "cascade:dependency", ts)
            n["derived"] += len(dead)
            n["lineages"] += len(lins)

    # ------------------------------------------------------------------ the cascade
    def forget_cascade(self, user_id, *, lineage_id, terms, request, method, emb=None, judge=None,
                       tau=None, tau_llm=None, max_candidates=20, ts=None, scored_out=None) -> dict:
        """Explicit deletion under `method` (see METHODS). `emb(texts)->vectors`, `judge(context, text)->bool`.
        Returns a report with per-layer counts and costs. Uses only the store and the request."""
        layers = LAYERS[method]
        ts = ts or now_iso()
        rep = {"method": method, "layers": sorted(layers), "t_s": {}, "llm_calls": 0, "deleted": {}}
        if method == "none":
            return rep
        # what the deletion is about (held only for the duration of this call)
        versions = self.db.execute("SELECT m.id, m.text, l.value FROM memories m LEFT JOIN lifecycle l ON l.memory_id=m.id "
                                   "WHERE m.lineage_id=? AND m.user_id=?", (lineage_id, user_id)).fetchall()
        ev_ids = [r[0] for r in self.db.execute(
            "SELECT raw_turn_id FROM memory_evidence WHERE memory_id IN (%s)" % ",".join("?" * len(versions)),
            [v[0] for v in versions])] if versions else []
        ev_txt = [r[0] for r in self.db.execute("SELECT text FROM raw_turns WHERE id IN (%s)" % ",".join("?" * len(ev_ids)),
                                                ev_ids)] if ev_ids else []
        about = [v[1] for v in versions] + ev_txt + [request]
        entities = {r[0] for r in self.db.execute(
            "SELECT entity_id FROM entity_link WHERE user_id=? AND item_kind='mem' AND item_id IN (%s)"
            % ",".join("?" * len(versions)), [user_id, *[v[0] for v in versions]])} if versions else set()

        t0 = time.perf_counter()
        rep["deleted"]["base"] = self.forget(user_id, lineage_id=lineage_id, terms=terms, reason="user_request", ts=ts)
        rep["t_s"]["base"] = time.perf_counter() - t0

        if "canon" in layers:
            t0 = time.perf_counter()
            block = list(terms) + [v[2] for v in versions if v[2]]
            self._block_canon(user_id, lineage_id, block, ts, "terms")
            hits = [it for it in self._items(user_id) if it[0] != "mem" and self.content_blocked(user_id, it[3])]
            rep["deleted"]["canon"] = self._delete(user_id, hits, "cascade:canon", ts)
            rep["t_s"]["canon"] = time.perf_counter() - t0
        if "entity" in layers and entities:
            t0 = time.perf_counter()
            q = ",".join("?" * len(entities))
            linked = self.db.execute(f"SELECT item_kind, item_id FROM entity_link WHERE user_id=? AND entity_id IN ({q})",
                                     (user_id, *entities)).fetchall()
            hits = []
            for k, iid in linked:
                if self.item_status(k, iid) == "deleted":
                    continue
                lin = self.get(iid).lineage_id if k == "mem" and self.get(iid) else None
                hits.append((k, iid, lin, None))
            al = self.db.execute(f"SELECT alias_hash, n_tokens FROM entity_alias WHERE user_id=? AND entity_id IN ({q})",
                                 (user_id, *entities)).fetchall()
            for h, n in al:
                self.db.execute("INSERT INTO forgotten_canon (user_id,lineage_id,term_hash,n_tokens,ts,source) "
                                "VALUES (?,?,?,?,?, 'alias')", (user_id, lineage_id, h, n, ts))
            self._cblk.pop(user_id, None)
            hits += [it for it in self._items(user_id) if it[0] != "mem" and self.content_blocked(user_id, it[3])]
            rep["deleted"]["entity"] = self._delete(user_id, hits, "cascade:entity", ts)
            rep["t_s"]["entity"] = time.perf_counter() - t0
        if "sem" in layers or "sem_llm" in layers:
            t0 = time.perf_counter()
            items = self._items(user_id)
            qv = emb(about)
            iv = emb([it[3] for it in items])
            scored = sorted(((max(cos(v, x) for x in qv), it) for it, v in zip(items, iv)), key=lambda z: -z[0])
            rep["t_s"]["embed_score"] = time.perf_counter() - t0
            rep["n_scored"] = len(scored)
            if scored_out is not None:
                scored_out.extend((it[0], it[1], sc) for sc, it in scored)
            if "sem" in layers:
                hits = [it for s, it in scored if s >= tau]
            else:
                cand = [it for s, it in scored if s >= tau_llm][:max_candidates]
                rep["n_candidates"] = len(cand)
                t1 = time.perf_counter()
                ctx = {"request": request, "records": [v[1] for v in versions]}
                hits = []
                for it in cand:
                    rep["llm_calls"] += 1
                    if judge(ctx, it[3]):
                        hits.append(it)
                rep["t_s"]["llm_verify"] = time.perf_counter() - t1
            rep["deleted"]["sem"] = self._delete(user_id, hits, "cascade:semantic", ts)
            rep["t_s"]["sem_total"] = time.perf_counter() - t0
        if "prov" in layers:
            t0 = time.perf_counter()
            rep["deleted"]["dependency"] = self._dependencies(user_id, ts)
            rep["t_s"]["dependency"] = time.perf_counter() - t0
        self.db.commit()
        return rep


JUDGE_PROMPT = (
    "The user asked their assistant to forget something, and everything that refers to it.\n"
    "Deletion request: {request}\nDeleted record(s):\n{records}\n\n"
    "Does the note below refer to, mention or reveal any of that, directly, by a nickname, in other words or "
    "indirectly? Notes about other people or other things are not covered. Answer only YES or NO.\n\nNote: {text}")
