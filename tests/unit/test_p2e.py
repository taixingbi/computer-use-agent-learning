"""P2-E update integrity: slot-level supersession, departure handling, forget cascade (no model needed)."""
import pytest
from conftest import CFG, ScriptedLLM, decision

from adaptive_memory.memory.embedder import HashEmbedder
from adaptive_memory.memory.p2_methods import (EvidenceLayer, Record, drop_departures, make_extractor, same_slot,
                                               slot_key)
from adaptive_memory.memory.pipeline import MemoryManager
from adaptive_memory.memory.store import SQLiteStore
from adaptive_memory.memory.vector import LanceIndex


def rec(statement, value, attr, vt="entity", kind="fact", pol="positive", te=None, ev=None):
    return {"statement": statement, "attribute": attr, "value": value, "value_type": vt, "polarity": pol,
            "time_expression": te, "evidence": ev or statement, "kind": kind}


@pytest.fixture
def m2u(tmp_path):
    llm = ScriptedLLM()
    store = SQLiteStore(tmp_path / "m.sqlite")
    emb = HashEmbedder(64)
    ev = EvidenceLayer(store, LanceIndex(tmp_path / "lance", 64, table="raw"), emb)
    counters = {}
    mm = MemoryManager(store, LanceIndex(tmp_path / "lance", 64), emb, llm,
                       {**CFG, "canonical_write": True, "noop_guard": True, "update_integrity": True},
                       extractor=make_extractor("M2u", llm, 1, counters), on_write=ev.on_write,
                       on_delete=ev.on_delete, slot_lookup=ev.slot_of)
    return mm, llm, ev, counters


def say(mm, ev, text, day, turn):
    rid = ev.add_raw_turn("u", "s", turn, day, "user", text)
    ev.current_turn = {"raw_turn_id": rid, "text": text}
    return mm.add_turn("u", "s", turn, [{"role": "user", "content": text}], session_date=day)


def texts(mm):
    return sorted(m.text for m in mm.store.list("u"))


def test_slot_key_and_same_slot():
    assert slot_key("current_home_city") == slot_key("home_city") == frozenset({"city"})
    assert same_slot("home_city", "current_city", "", "")
    assert not same_slot("sibling_name", "sister_city", "", "")
    assert not same_slot("sister_city", "home_city", "", "")
    # unknown attributes: preservation check
    assert not same_slot(None, None, "User works at Contoso with Yuki", "User works at Fabrikam")
    assert same_slot(None, None, "User lives in Lyon", "User lives in Porto")


def test_partial_update_different_slot_keeps_existing_fact(m2u):
    """P2-A flaw F1: 'sister is Beatriz' + 'Beatriz lives in Bordeaux' must NOT overwrite the sister fact."""
    mm, llm, ev, _ = m2u
    llm.push({"records": [rec("Beatriz is the user's sister", "Beatriz", "sister_name")]}, decision("ADD", text="x"))
    say(mm, ev, "Beatriz is my sister.", "2026-01-01", 0)
    llm.push({"records": [rec("Beatriz lives in Bordeaux", "Bordeaux", "sister_city", "location")]},
             decision("UPDATE", 0, text="Beatriz, the user's sister, lives in Bordeaux"))
    ops = say(mm, ev, "Beatriz lives in Bordeaux.", "2026-01-02", 1)
    assert ops[0].event == "ADD" and "update_integrity" in ops[0].reason
    assert texts(mm) == ["Beatriz is the user's sister", "Beatriz lives in Bordeaux"]


def test_same_slot_update_supersedes_and_keeps_provenance(m2u):
    mm, llm, ev, _ = m2u
    llm.push({"records": [rec("The user's monthly rent is 1385 euros", "1385", "monthly_rent", "number",
                              ev="My rent is 1385 euros")]},
             decision("ADD", text="x"))
    first = say(mm, ev, "My rent is 1385 euros a month.", "2026-01-01", 0)[0]
    llm.push({"records": [rec("The user's monthly rent is 1460 euros", "1460", "monthly_rent", "number",
                              ev="raised the rent to 1460 euros")]},
             decision("UPDATE", 0, text="rent went up"))
    second = say(mm, ev, "My landlord raised the rent to 1460 euros.", "2026-02-01", 1)[0]
    assert second.event == "UPDATE"
    assert texts(mm) == ["The user's monthly rent is 1460 euros"]
    old = mm.store.get(first.memory_id)
    new = mm.store.get(second.memory_id)
    assert old.status == "superseded" and new.lineage_id == old.lineage_id and new.version == old.version + 1
    assert old.created_at.startswith("2026-01-01") and new.created_at.startswith("2026-02-01")
    assert ev.evidence_for(old.id)["evidence_verified"] == 1 and ev.evidence_for(new.id)["evidence_verified"] == 1


def test_departure_record_dropped_when_new_value_present():
    a = Record(statement="The user left Vancouver behind", attribute="home_city", value="Vancouver",
               value_type="location", polarity="negative", evidence="left Vancouver behind")
    b = Record(statement="The user lives in Wroclaw", attribute="home_city", value="Wroclaw", value_type="location",
               polarity="positive", evidence="relocated to Wroclaw")
    keep, n = drop_departures([a, b])
    assert keep == [b] and n == 1
    keep, n = drop_departures([a])          # alone it is kept (it may be the only information)
    assert keep == [a] and n == 0


def test_forget_cascades_to_other_memories_and_raw_fallback(m2u):
    mm, llm, ev, _ = m2u
    llm.push({"records": [rec("The user's therapist is Dr. Ignatius", "Ignatius", "therapist_name")]},
             decision("ADD", text="x"))
    say(mm, ev, "My therapist is Dr. Ignatius.", "2026-01-01", 0)
    llm.push({"records": [rec("Dr. Ignatius suggested journaling to the user", "journaling", "therapy_advice")]},
             decision("ADD", text="x"))
    say(mm, ev, "Dr. Ignatius suggested I try journaling.", "2026-01-02", 1)
    assert len(mm.store.list("u")) == 2
    llm.push({"records": [rec("therapist", "therapist", "therapist_name", kind="forget_request")]},
             decision("DELETE", 0))
    say(mm, ev, "Please forget everything about my therapist.", "2026-01-03", 2)
    assert mm.store.list("u") == []                                    # both memories gone
    assert all("Ignatius" not in h["text"] for h in ev.raw_search("u", "therapist Ignatius journaling", 10))
    assert mm.index.ids("u") == set()


@pytest.fixture
def m2u_merge(tmp_path):
    llm = ScriptedLLM()
    store = SQLiteStore(tmp_path / "m.sqlite")
    emb = HashEmbedder(64)
    ev = EvidenceLayer(store, LanceIndex(tmp_path / "lance", 64, table="raw"), emb)
    mm = MemoryManager(store, LanceIndex(tmp_path / "lance", 64), emb, llm,
                       {**CFG, "canonical_write": True, "noop_guard": True, "update_integrity": True,
                        "merge_update": True},
                       extractor=make_extractor("M2u", llm, 1, {}), on_write=ev.on_write,
                       on_delete=ev.on_delete, slot_lookup=ev.slot_of)
    return mm, llm, ev


def test_merge_keeps_relation_on_same_slot_update(m2u_merge):
    """p2e dev1 failure: 'sister Rosalind lives in Valparaiso' -> 'Rosalind moved to Cluj' lost 'sister'."""
    mm, llm, ev = m2u_merge
    llm.push({"records": [rec("The user's sister Rosalind lives in Valparaiso", "Valparaiso", "sister_city", "location",
                              ev="sister Rosalind lives in Valparaiso")]},
             decision("ADD", text="x"))
    first = say(mm, ev, "My sister Rosalind lives in Valparaiso.", "2026-01-01", 0)[0]
    llm.push({"records": [rec("Rosalind moved to Cluj", "Cluj", "sister_city", "location", ev="moved to Cluj")]},
             decision("UPDATE", 0, text="Rosalind moved to Cluj"),
             {"merged": "The user's sister Rosalind lives in Cluj."})
    op = say(mm, ev, "Rosalind just moved to Cluj.", "2026-02-01", 1)[0]
    assert op.event == "UPDATE" and "merge_update" in op.reason
    assert texts(mm) == ["The user's sister Rosalind lives in Cluj."]
    new = mm.store.get(op.memory_id)
    assert new.lineage_id == mm.store.get(first.memory_id).lineage_id
    assert ev.evidence_for(new.id)["evidence_verified"] == 1


def test_merge_partial_update_replaces_only_superseded_value(m2u_merge):
    mm, llm, ev = m2u_merge
    llm.push({"records": [rec("The user is a bridge inspector at Bluefin Robotics", "Bluefin Robotics", "job")]},
             decision("ADD", text="x"))
    say(mm, ev, "I'm a bridge inspector at Bluefin Robotics.", "2026-01-01", 0)
    llm.push({"records": [rec("The user switched employers to Quarry Lane Press", "Quarry Lane Press", "employer")]},
             decision("UPDATE", 0, text="x"),
             {"merged": "The user is a bridge inspector at Quarry Lane Press."})
    say(mm, ev, "I switched employers to Quarry Lane Press, still a bridge inspector.", "2026-02-01", 1)
    assert texts(mm) == ["The user is a bridge inspector at Quarry Lane Press."]


def test_rejected_merge_falls_back_to_slot_rule(m2u_merge):
    """A merge that drops the job title fails the preservation check; the different-slot UPDATE becomes ADD."""
    mm, llm, ev = m2u_merge
    llm.push({"records": [rec("The user is a bridge inspector at Bluefin Robotics", "Bluefin Robotics", "job_title")]},
             decision("ADD", text="x"))
    say(mm, ev, "I'm a bridge inspector at Bluefin Robotics.", "2026-01-01", 0)
    llm.push({"records": [rec("The user switched employers to Quarry Lane Press", "Quarry Lane Press", "employer")]},
             decision("UPDATE", 0, text="x"),
             {"merged": "The user works at Quarry Lane Press."})
    op = say(mm, ev, "I switched employers to Quarry Lane Press.", "2026-02-01", 1)[0]
    assert op.event == "ADD" and "update_integrity" in op.reason
    assert any(e.startswith("merge_rejected") for e in op.errors)
    assert len(texts(mm)) == 2


def test_merge_ok_dates_are_units():
    from adaptive_memory.memory.p2_methods import merge_ok
    old, new = "The user has a tax meeting on 2026-02-25.", "The user's tax meeting was moved to March 14. (date: 2026-03-14)"
    assert merge_ok(old, new, "The user has a tax meeting on 2026-03-14.")[0]
    assert not merge_ok(old, new, "The user has a dentist visit on 2026-03-14.")[0]
    assert not merge_ok(old, new, "The user has a tax meeting on 2026-02-25.")[0]
    assert same_slot("bike_fitting", "bike_fitting_date", "", "")
