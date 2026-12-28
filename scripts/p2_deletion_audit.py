"""Deletion audit on synthetic data (no LLM server, no network): python scripts/p2_deletion_audit.py

Stages for one memory that the user asks to forget, in the M2/M3/M5 storage stack
(SQLite source of truth + LanceDB memory index + LanceDB raw-turn index + evidence table):
  S0 after ADD, S1 after DELETE (tombstone + evidence cascade), S2 after hard_purge.
At each stage we ask: is it retrievable by search? is an old Lance version checkout-able with the row?
which files still contain the content bytes / the float32 vector bytes / the memory UUID?
A second store reproduces the M4 configuration (raw retrieval only), which has no semantic deletion.
"""
from __future__ import annotations

import json
import shutil
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import lancedb  # noqa: E402

from adaptive_memory.memory.deletion import byte_audit, hard_purge  # noqa: E402
from adaptive_memory.memory.embedder import HashEmbedder  # noqa: E402
from adaptive_memory.memory.p2_methods import EvidenceLayer, make_extractor  # noqa: E402
from adaptive_memory.memory.pipeline import MemoryManager  # noqa: E402
from adaptive_memory.memory.store import SQLiteStore  # noqa: E402
from adaptive_memory.memory.vector import LanceIndex  # noqa: E402

CFG = {"recent_messages_m": 10, "candidate_top_s": 5, "duplicate_cosine_threshold": None,
       "conflict_cosine_threshold": 0.75, "llm_retries": 1, "context_top_k": 8, "context_token_budget": 1024,
       "delete_mode": "tombstone", "canonical_write": True}
SECRET = "Quillfeather"


class Scripted:
    def __init__(self):
        self.q = []

    def complete_json(self, messages, name, schema):
        return json.dumps(self.q.pop(0))


def rec(statement, value, kind="fact"):
    return {"statement": statement, "attribute": "x", "value": value, "value_type": "location", "polarity": "positive",
            "time_expression": None, "evidence": statement, "kind": kind}


def old_versions_with(db_path, table, ids):
    db = lancedb.connect(str(db_path))
    if table not in db.table_names():
        return []
    t = db.open_table(table)
    hits = []
    for v in t.list_versions():
        t.checkout(v["version"])
        if set(t.to_arrow().column("id").to_pylist()) & set(ids):
            hits.append(v["version"])
    t.checkout_latest()
    return hits


def stage(name, root, mm, ev, vec, mem_id, raw_ids):
    hits_mem = [h for h in mm.index.search("u", mm.embedder.embed_query("home address"), 10) if h[0] == mem_id]
    store_txt = [m.text for m in mm.store.list("u")]
    raw_hits = [h["text"] for h in ev.raw_search("u", "home address Quillfeather", 10)]
    ba = byte_audit(root, [SECRET, vec, mem_id])
    keys = list(ba)
    return {"stage": name,
            "active_memory_texts_with_secret": [t for t in store_txt if SECRET in t],
            "memory_index_hits": len(hits_mem),
            "raw_search_hits_with_secret": [t for t in raw_hits if SECRET in t],
            "lance_versions_holding_row": {"memories": old_versions_with(root / "lance", "memories", [mem_id]),
                                           "raw": old_versions_with(root / "lance", "raw", raw_ids)},
            "files_with_content_bytes": ba[keys[0]],
            "files_with_vector_bytes": ba[keys[1]],
            "files_with_memory_uuid": ba[keys[2]]}


def main():
    out_dir = ROOT / "results" / "p2_deletion"
    work = out_dir / "work"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    emb = HashEmbedder(64)
    llm = Scripted()
    store = SQLiteStore(work / "m.sqlite")
    ev = EvidenceLayer(store, LanceIndex(work / "lance", 64, table="raw"), emb)
    mm = MemoryManager(store, LanceIndex(work / "lance", 64), emb, llm, CFG,
                       extractor=make_extractor("M2", llm, 1, {}), on_write=ev.on_write, on_delete=ev.on_delete)

    def say(text, day, turn):
        rid = ev.add_raw_turn("u", "s", turn, day, "user", text)
        ev.current_turn = {"raw_turn_id": rid, "text": text}
        return mm.add_turn("u", "s", turn, [{"role": "user", "content": text}], session_date=day)

    llm.q += [{"records": [rec(f"User's home address is 12 {SECRET} Lane", f"12 {SECRET} Lane")]},
              {"event": "ADD", "target": None, "text": "x", "reason": "new"}]
    ops = say(f"My home address is 12 {SECRET} Lane.", "2026-01-01", 0)
    mem_id = ops[0].memory_id
    llm.q += [{"records": []}]
    say(f"The mail carrier on {SECRET} Lane is always late.", "2026-01-02", 1)   # unlinked raw mention
    raw_ids = [r[0] for r in mm.store.db.execute("SELECT id FROM raw_turns WHERE text LIKE ?", (f"%{SECRET}%",))]
    vec = struct.pack("<64f", *emb.embed_documents([mm.store.get(mem_id).text])[0])
    stages = [stage("S0_after_add", work, mm, ev, vec, mem_id, raw_ids)]
    llm.q += [{"records": [rec("home address", "home address", kind="forget_request")]},
              {"event": "DELETE", "target": 0, "text": None, "reason": "user asked"}]
    say("Please forget my home address.", "2026-01-03", 2)
    stages.append(stage("S1_after_delete_tombstone", work, mm, ev, vec, mem_id, raw_ids))
    purge = hard_purge(mm.store, [mm.index, ev.raw_index])
    stages.append(stage("S2_after_hard_purge", work, mm, ev, vec, mem_id, raw_ids))

    # M4: raw-turn retrieval only; the store has no notion of memories, so a forget request is just another turn
    w4 = out_dir / "work_m4"
    shutil.rmtree(w4, ignore_errors=True)
    w4.mkdir(parents=True)
    s4 = SQLiteStore(w4 / "m.sqlite")
    ev4 = EvidenceLayer(s4, LanceIndex(w4 / "lance", 64, table="raw"), emb)
    for i, t in enumerate([f"My home address is 12 {SECRET} Lane.", "Please forget my home address."]):
        ev4.add_raw_turn("u", "s", i, "2026-01-0%d" % (i + 1), "user", t)
    m4 = {"raw_search_hits_with_secret_after_forget_request":
          [h["text"] for h in ev4.raw_search("u", "home address", 10) if SECRET in h["text"]],
          "files_with_content_bytes": byte_audit(w4, [SECRET])[SECRET]}
    res = {"secret": SECRET, "memory_uuid": mem_id, "stages": stages, "hard_purge": purge, "m4_raw_only": m4,
           "lancedb_version": getattr(lancedb, "__version__", "?")}
    (out_dir / "audit.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
