"""Multi-agent recovery harness (research/multi-agent-recovery): CPU-only, no model. A scripted perfect agent stands in."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "research", "multi-agent-recovery"))
from mafr import detect, engine as E, mock, tasks as T  # noqa: E402
from mafr.world import norm  # noqa: E402

TASKS = T.suite("dev") + T.suite("heldout")


@pytest.fixture(autouse=True)
def perfect_agent(monkeypatch):
    mock.install(monkeypatch.setattr)


def clean(t):
    return E.run_workflow(None, t)


@pytest.mark.parametrize("t", TASKS, ids=lambda t: t.id)
def test_clean_run_is_correct_and_unflagged(t):
    recs, w = clean(t)
    gh, ge = E.gold_run(t)
    assert E.score(t, w, ge)["ok"] and E.wrong_nodes(t, recs, gh, ge) == []
    assert all(r["local_ok"] for r in recs.values())
    assert {n.id: detect.det_node(t, n, recs[n.id]) for n in t.nodes} == {n.id: {} for n in t.nodes}


@pytest.mark.parametrize("k", E.FAULTS)
def test_faults_fire_and_oracle_recovery_restores(k):
    fired = 0
    for t in TASKS:
        c, _ = clean(t)
        f = E.plan_fault(t, c, k)
        if f is None:
            continue
        gh, ge = E.gold_run(t)
        recs, w = E.run_workflow(None, t, f)
        if E.score(t, w, ge)["ok"]:
            continue                                        # a fault may be masked (value not used by a decision)
        fired += 1
        for s in ("full", "suffix", "verified"):
            new, w2, cost = E.recover(None, t, recs, f["node"], s)
            assert E.score(t, w2, ge)["ok"], (t.id, f, s)
        full, ver = (E.recover(None, t, recs, f["node"], s)[2]["rerun"] for s in ("full", "verified"))
        assert set(ver) <= set(full) and f["node"] in ver
        assert set(E.wrong_nodes(t, recs, gh, ge)) <= set(ver) | {f["node"]}
    assert fired >= 5, (k, fired)


def test_recovery_with_no_change_keeps_state_and_reuses_everything_else():
    for t in TASKS:
        recs, w = clean(t)
        for n in t.nodes:
            _, w2, c = E.recover(None, t, recs, n.id, "verified")
            assert c["rerun"] == [n.id] and c["residue"] == 0 and norm(w2.s) == norm(w.s)


def test_declared_closure_misses_shared_state_dependency():
    t = T.make("release_coordination", 900, "x")
    recs, _ = clean(t)
    assert E.descendants(t, recs, "board", False) == {"board"}
    assert {"calendar", "docs", "announce", "mail"} <= E.descendants(t, recs, "board", True)


def test_incomplete_overwrite_restores_old_value():
    t = T.make("release_coordination", 900, "x")
    f = {"kind": "stale_state", "node": "board", "effect": 0}
    recs, w = E.run_workflow(None, t, f)
    assert w.s["board"]["release_version"] == t.state["board"]["release_version"]
    assert "readback" in detect.det_node(t, t.node("board"), recs["board"])


def test_identical_released_effect_is_deduplicated():
    t = T.make("gift_purchase", 900, "x")
    recs, _ = clean(t)
    c = E.recover(None, t, recs, "intake", "full")[2]
    assert c["deduped"] == 2 and c["residue"] == 0


def test_probe_repairs_from_any_wrong_diagnosis_but_early_cutoff_does_not():
    t = T.make("client_visit", 900, "x")
    c, _ = clean(t)
    f = {"kind": "handoff_wrong", "node": "schedule", "field": "start", "old": c["schedule"]["handoff"]["start"], "new": "16:00"}
    recs, w = E.run_workflow(None, t, f)
    ge = E.gold_run(t)[1]
    assert not E.score(t, w, ge)["ok"]
    assert not E.score(t, E.recover(None, t, recs, "intake", "verified")[1], ge)["ok"]      # right output reproduced: stops
    assert E.score(t, E.recover(None, t, recs, "intake", "provenance")[1], ge)["ok"]
    for n in t.nodes:
        assert E.score(t, E.probe(None, t, recs, n.id)[1], ge)["ok"], n.id


def test_text_tool_calls_are_parsed():
    f = E.text_calls
    assert f('The cap is $60.\n\nsubmit\n{"thought": "x {y}", "v": 60}', ["submit"]) == [{"name": "submit", "args": '{"thought": "x {y}", "v": 60}'}]
    assert f('submit({"v": 1})', ["submit"])[0]["args"] == '{"v": 1}'
    assert f("I will submit the result later.", ["submit"]) == []
    assert f('submit {"v": ', ["submit"]) == []
    assert f('mail_send {"to": "a"}', ["submit"]) == []


def test_message_dates_and_times_in_words():
    g = {"coll": "posts", "fields": {"channel": "general"}, "contains": ["2027-03-19", "13:00"]}
    ok = lambda text: E.match(g, {"coll": "posts", "id": "p", "after": {"channel": "general", "text": text}})
    assert ok("On March 19, 2027 at 1:00 PM") and ok("19 Mar 2027, 13:00") and ok("2027-03-19 13:00") and ok("March 19th at 1 pm")
    assert not ok("On March 18, 2027 at 1:00 PM") and not ok("March 19, 2027 at 1:00 AM") and not ok("March 19, 2026 at 13:00")
