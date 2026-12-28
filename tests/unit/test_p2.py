import json
from datetime import date

import pytest
from conftest import CFG, ScriptedLLM, decision, facts

from adaptive_memory.eval.facts import score_answer, score_answer_p1, score_store
from adaptive_memory.memory.dates import date_variants, resolve
from adaptive_memory.memory.deletion import byte_audit, hard_purge
from adaptive_memory.memory.embedder import HashEmbedder
from adaptive_memory.memory.p2_methods import EvidenceLayer, make_extractor, salient_items, uncovered, Record
from adaptive_memory.memory.pipeline import MemoryManager
from adaptive_memory.memory.store import SQLiteStore
from adaptive_memory.memory.vector import LanceIndex


# ------------------------------------------------------------- dates
@pytest.mark.parametrize("expr,ref,want", [
    ("next Friday", "2026-03-02", "2026-03-06"),   # P1 s11 gold
    ("tomorrow", "2026-12-31", "2027-01-01"),
    ("in 3 weeks", "2026-03-02", "2026-03-23"),
    ("two days ago", "2026-03-01", "2026-02-27"),
    ("this Sunday", "2026-01-27", "2026-02-01"),
    ("the day after tomorrow", "2026-02-27", "2026-03-01"),
    ("March 1, 2027", "2026-01-27", "2027-03-01"),
    ("in 10 days", "2026-02-25", "2026-03-07"),
])
def test_resolve(expr, ref, want):
    assert resolve(expr, date.fromisoformat(ref))["date"] == want


def test_resolve_unknown_returns_none():
    assert resolve("at some point", date(2026, 1, 1)) is None


def test_date_variants():
    v = date_variants("2026-03-06")
    assert "March 6" in v and "2026-03-06" in v and "6th of March" in v


# ------------------------------------------------------------- scoring
GOLD = [
    {"fid": "a", "category": "multi", "keys": [["Contoso"]], "value_keys": ["Contoso"], "numbers": [], "dates": [],
     "entities": ["Contoso"], "status": "current", "forgotten": False},
    {"fid": "b", "category": "numeric", "keys": [["1340"], ["rent"]], "value_keys": ["1340"], "numbers": ["1340"],
     "dates": [], "entities": [], "status": "current", "forgotten": False},
    {"fid": "c", "category": "conflict", "keys": [["Lyon"]], "value_keys": ["Lyon"], "numbers": [], "dates": [],
     "entities": ["Lyon"], "status": "superseded", "forgotten": False},
    {"fid": "d", "category": "forget", "keys": [["Mateo"]], "value_keys": ["Mateo"], "numbers": [], "dates": [],
     "entities": ["Mateo"], "status": "current", "forgotten": True},
]


def test_score_store_precision_recall_stale_leak():
    s = score_store(["User works at Contoso", "User's rent is about 1300 euros", "User lives in Lyon",
                     "User's therapist is Dr. Mateo", "User likes jazz"], GOLD)
    assert s["recalled"] == {"a": True, "b": False}
    assert s["recall"] == 0.5 and s["supported"] == 1 and s["stale"] == 1 and s["forgotten_leak_memories"] == 1
    assert s["unsupported"] == 2 and s["precision"] == 0.2   # wrong number => unsupported
    assert s["preservation"]["number"] == (0, 1)   # 1300 != 1340: numeric loss detected


def test_strict_answer_rejects_abstention_on_answerable():
    q = {"q": "Do I drink soda?", "expect_any": [["no", "not", "n't"]], "forbid": []}
    assert score_answer_p1("I don't know.", q)[0] is True       # P1 rule false positive, preserved for comparability
    assert score_answer("I don't know.", q)[0] is False
    assert score_answer("No, you quit soda.", q)[0] is True


# ------------------------------------------------------------- verification coverage
def test_salient_and_uncovered():
    it = salient_items("I work as a nurse at Contoso and my sister Yuki lives in Braga.", None)
    assert set(it["proper_nouns"]) == {"Contoso", "Yuki", "Braga"}
    recs = [Record(statement="User works at Contoso", attribute="employer", value="Contoso", value_type="entity",
                   polarity="positive", evidence="nurse at Contoso")]
    miss = uncovered(it, recs, [])
    assert any("Yuki" in m for m in miss) and any("Braga" in m for m in miss)


# ------------------------------------------------------------- structured extraction + evidence + cascade
def rec(statement, value, vt="entity", te=None, ev=None, kind="fact", pol="positive", attr="x"):
    return {"statement": statement, "attribute": attr, "value": value, "value_type": vt, "polarity": pol,
            "time_expression": te, "evidence": ev or statement, "kind": kind}


@pytest.fixture
def m2(tmp_path):
    def make(method="M2"):
        llm = ScriptedLLM()
        store = SQLiteStore(tmp_path / "m.sqlite")
        emb = HashEmbedder(64)
        ev = EvidenceLayer(store, LanceIndex(tmp_path / "lance", 64, table="raw"), emb)
        counters = {}
        mm = MemoryManager(store, LanceIndex(tmp_path / "lance", 64), emb, llm, {**CFG, "canonical_write": True, "noop_guard": True},
                           extractor=make_extractor(method, llm, 1, counters), on_write=ev.on_write,
                           on_delete=ev.on_delete)
        return mm, llm, ev, counters
    return make


def ingest(mm, ev, text, day, turn=0):
    rid = ev.add_raw_turn("u", "s", turn, day, "user", text)
    ev.current_turn = {"raw_turn_id": rid, "text": text}
    return mm.add_turn("u", "s", turn, [{"role": "user", "content": text}], session_date=day)


def test_m2_code_date_resolution_canonical_write_and_evidence(m2):
    mm, llm, ev, _ = m2()
    llm.push({"records": [rec("User has a dentist appointment next Friday", "dentist appointment", "date",
                              te="next Friday", ev="My dentist appointment is next Friday")]},
             decision("ADD", text="User has an appointment soon"))           # paraphrase must be ignored
    ops = ingest(mm, ev, "My dentist appointment is next Friday.", "2026-03-02")
    r = mm.store.get(ops[0].memory_id)
    assert "2026-03-06" in r.text and "soon" not in r.text and r.event_time == "2026-03-06"
    e = ev.evidence_for(r.id)
    assert e["evidence_verified"] == 1 and e["raw_turn_id"]


def test_m2_unverifiable_evidence_flagged(m2):
    mm, llm, ev, _ = m2()
    llm.push({"records": [rec("User likes tea", "tea", ev="I adore green tea")]}, decision("ADD", text="x"))
    ops = ingest(mm, ev, "I like tea.", "2026-01-01")
    assert ev.evidence_for(ops[0].memory_id)["evidence_verified"] == 0


def test_m3_repair_call_when_items_uncovered(m2):
    mm, llm, ev, counters = m2("M3")
    llm.push({"records": [rec("User works at Contoso", "Contoso")]},
             {"records": [rec("User's sister Yuki lives in Braga", "Braga", "location")]},
             decision("ADD", text="a"), decision("ADD", text="b"))
    ops = ingest(mm, ev, "I work at Contoso and my sister Yuki lives in Braga.", "2026-01-01")
    assert counters["verify_repairs"] == 1 and len(ops) == 2
    assert "Yuki" in llm.calls[1]["messages"][1]["content"]


def test_m3_no_repair_when_covered(m2):
    mm, llm, ev, counters = m2("M3")
    llm.push({"records": [rec("User's cat is named Miso", "Miso")]}, decision("ADD", text="a"))
    ingest(mm, ev, "My cat is called Miso.", "2026-01-01")
    assert counters.get("verify_repairs", 0) == 0


def test_forget_cascade_removes_raw_evidence(m2):
    mm, llm, ev, _ = m2()
    llm.push({"records": [rec("User's therapist is Dr. Mateo", "Mateo")]}, decision("ADD", text="t"))
    ingest(mm, ev, "My therapist is Dr. Mateo.", "2026-01-01", 0)
    llm.push({"records": []})
    ingest(mm, ev, "Dr. Mateo said I'm doing well.", "2026-01-02", 1)   # unlinked raw mention
    llm.push({"records": [rec("therapist", "therapist", kind="forget_request")]}, decision("DELETE", 0))
    ingest(mm, ev, "Please forget everything about my therapist.", "2026-01-03", 2)
    assert mm.store.list("u") == []
    assert all("Mateo" not in h["text"] for h in ev.raw_search("u", "therapist Mateo", 10))
    n_del = mm.store.db.execute("SELECT COUNT(*) FROM raw_turns WHERE status='deleted'").fetchone()[0]
    assert n_del == 2


def test_hard_purge_removes_bytes_from_sqlite_and_lance_history(m2, tmp_path):
    mm, llm, ev, _ = m2()
    llm.push({"records": [rec("User's home address is 12 Quillfeather Lane", "12 Quillfeather Lane", "location")]},
             decision("ADD", text="a"))
    ingest(mm, ev, "My home address is 12 Quillfeather Lane.", "2026-01-01")
    import struct
    mem_text = mm.store.list("u")[0].text
    vec = struct.pack(f"<{64}f", *HashEmbedder(64).embed_documents([mem_text])[0])
    llm.push({"records": [rec("home address", "home address", kind="forget_request")]}, decision("DELETE", 0))
    ingest(mm, ev, "Forget my home address.", "2026-01-02", 1)
    before = byte_audit(tmp_path, ["Quillfeather", vec])
    assert all(before.values())                        # gap reproduced: text + vector bytes survive deletion
    hard_purge(mm.store, [mm.index, ev.raw_index])
    after = byte_audit(tmp_path, ["Quillfeather", vec])
    assert not any(after.values()), after              # content and vector bytes gone
    # residual (documented, not content): the random memory UUID stays as tombstone key and in Lance delete predicates


# ------------------------------------------------------------- dev-derived fixes (P2-A dev run dev1)
def test_devfix_resolves_date_when_time_expression_missing_and_rewrites_relative(m2):
    mm, llm, ev, _ = m2()
    llm.push({"records": [rec("The user's car service is in 3 weeks", "car service", "date", te=None,
                              ev="My car service is in 3 weeks")]}, decision("ADD", text="x"))
    ops = ingest(mm, ev, "My car service is in 3 weeks.", "2026-05-08")
    t = mm.store.get(ops[0].memory_id).text
    assert "2026-05-29" in t and "in 3 weeks" not in t


def test_devfix_relative_phrase_replaced_not_appended(m2):
    mm, llm, ev, _ = m2()
    llm.push({"records": [rec("The user has a job interview next Tuesday", "job interview", "date", te="next Tuesday")]},
             decision("ADD", text="x"))
    ops = ingest(mm, ev, "My job interview is next Tuesday.", "2026-04-28")
    t = mm.store.get(ops[0].memory_id).text
    assert "next Tuesday" not in t and "2026-05-05" in t


def test_devfix_noop_guard_adds_uncovered_fact_but_keeps_true_duplicates(m2):
    mm, llm, ev, _ = m2()
    llm.push({"records": [rec("The user does not drink soda anymore", "soda", pol="negative")]},
             decision("NOOP", reason="lifestyle"))
    ops = ingest(mm, ev, "I don't drink soda anymore.", "2026-01-01")
    assert ops[0].event == "ADD" and "noop_guard" in ops[0].reason
    llm.push({"records": [rec("User does not drink soda", "soda", pol="negative")]}, decision("NOOP", reason="dup"))
    ops = ingest(mm, ev, "No soda for me.", "2026-01-02", 1)
    assert ops[0].event == "NOOP"


def test_devfix_keeps_digits_from_evidence(m2):
    mm, llm, ev, _ = m2()
    llm.push({"records": [rec("Anouk is twelve years old", "twelve", "number", ev="My daughter Anouk just turned 12")]},
             decision("ADD", text="x"))
    ops = ingest(mm, ev, "My daughter Anouk just turned 12.", "2026-02-06")
    assert "12" in mm.store.get(ops[0].memory_id).text
