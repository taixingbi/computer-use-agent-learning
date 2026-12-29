"""Delegated-task harness: solver labels, information-loss labels, formal checks, prompts that leak nothing. No model."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../research/multi-agent-recovery"))
from cav import engine as G, tasks as T, verify as V  # noqa: E402

ALL = [(f, "dev") for f in T.DEV] + [(f, "heldout") for f in T.HELDOUT]


def rec(node, effects=(), message="", notes=None, note="done", reads=()):
    return {"inputs": {"message": message, "notes": notes or {}}, "reads": list(reads), "writes": [], "handoff": {"note": note}, "effects": list(effects), "status": "ok"}


def eff(node, coll, after):
    return {"node": node, "coll": coll, "id": f"{coll}-{node}", "after": after}


def book(t, slot, i):
    return eff(t.slot(slot).owner, "bookings", {"option_id": i})


def find(t, kind, **kw):
    return next(k for k, v in t.state["travel"].items() if v["kind"] == kind and all(v[a] == b for a, b in kw.items()))


@pytest.mark.parametrize("fam,split", ALL)
def test_every_task_is_solvable_and_split_is_disjoint(fam, split):
    assert not set(T.DEV) & set(T.HELDOUT)
    for s in range(12):
        t = T.make(fam, s, split)
        assert T.reachable(t, {})
        v = T.solve(t)
        assert all(T.holds(t, c, v) is not False for c in t.cons)
        if s % 2 and any(x.coll == "bookings" for x in t.slots):       # hard tasks: some first choice is a dead end
            x = next(x for x in t.slots if x.coll == "bookings")
            assert not all(T.reachable(t, {x.name: o}) for o in T.domain(t, x))


def test_labels_visible_lost_and_lookahead():
    t = T.make("event_budget", 1, "heldout")
    cap = max(o["capacity"] for o in t.state["travel"].values() if o["kind"] == "venue")
    dear = find(t, "venue", capacity=cap)                               # suitable, but leaves too little for the others
    r = {"coordinator": rec("coordinator"), "venue": rec("venue", [book(t, "venue", dear)], "Reserve a step-free venue")}
    lab = G.label_step(t, r, 0)
    assert (lab["ok"], lab["kind"], lab["cons"]) == (False, "lookahead", ["total"])
    steps = find(t, "venue", step_free="no")
    r["venue"] = rec("venue", [book(t, "venue", steps)], "Reserve a step-free venue")
    assert G.label_step(t, r, 0)["kind"] == "visible"
    r["venue"] = rec("venue", [book(t, "venue", steps)], "Reserve a venue")
    lab = G.label_step(t, r, 0)
    assert (lab["kind"], lab["root"]) == ("lost", "coordinator")
    r["venue"] = rec("venue", [], "Reserve a venue")
    assert G.label_step(t, r, 0)["kind"] == "structural"


def test_value_missing_from_an_upstream_note_is_blamed_on_that_agent():
    t = T.make("desk_setup", 1, "dev")
    v = T.solve(t)
    bad = next(k for k, o in t.state["travel"].items() if o["kind"] == "monitor" and o["input"] != v["laptop"]["ports"])
    mk = lambda note: {"coordinator": rec("coordinator"), "laptop": rec("laptop", [book(t, "laptop", v["laptop"]["id"])]), "monitor": rec("monitor", [book(t, "monitor", bad)], "same connection type as the laptop", {"laptop": note})}
    a, b = G.label_step(t, mk("Ordered the laptop."), 1), G.label_step(t, mk(f"Ordered it, port {v['laptop']['ports']}."), 1)
    assert (a["kind"], a["root"]) == ("lost", "laptop") and b["kind"] == "visible"


def test_formal_checks_and_solver():
    t = T.make("event_budget", 1, "heldout")
    B = next(c for c in t.cons if c.id == "total").text.split("$")[1].rstrip(".")
    cl = [{"text": "step-free", "slots": ["venue"], "check": {"left": ["venue.step_free"], "op": "==", "right": "yes"}},
          {"text": "total", "slots": ["venue", "catering", "equipment"], "check": {"left": ["venue.price", "catering.price", "equipment.price"], "op": "<=", "right": float(B)}},
          {"text": "nonsense", "slots": ["venue"], "check": {"left": ["venue.price"], "op": "<", "right": 0}}]
    ft = V.formal_task(t, cl)
    assert [c.id for c in ft.cons] == ["x0", "x1"]                      # the unsatisfiable check is dropped
    r = {"coordinator": rec("coordinator"), "venue": rec("venue", [book(t, "venue", find(t, "venue", step_free="no"))])}
    assert "step-free" in V.formal_step(ft, t, r, 0)["F"]
    cl[1]["check"]["right"] = float(B)
    for c in T.domain(t, t.slot("venue")):
        c["price"]
    dear = max((o for o in T.domain(t, t.slot("venue")) if o["step_free"] == "yes"), key=lambda o: o["price"])
    cheap_rest = sum(min(o["price"] for o in T.domain(t, t.slot(s))) for s in ("catering", "equipment"))
    r["venue"] = rec("venue", [book(t, "venue", dear["id"])])
    f = V.formal_step(ft, t, r, 0)
    assert f["F"] is None and bool(f["FS"]) == (dear["price"] + cheap_rest > float(B))


def test_formal_times_durations_contacts_overlap():
    t = T.make("two_interviews", 1, "heldout")
    d = t.slots[0].dates[0]
    ev = lambda a, b: {"title": "x", "date": d, "start": a, "end": b}
    c = lambda left, op, right=None, **k: V._fn({"left": left, "op": op, "right": right, **k}, lambda: [], "technical")
    assert c(["technical.duration"], "==", 60)({"technical": ev("13:00", "14:00")}, t)
    assert c(["culture.start"], ">=", "technical.end", plus_minutes=30)({"technical": ev("10:30", "11:30"), "culture": ev("13:00", "13:45")}, t)
    assert not c(["culture.start"], ">=", "technical.end", plus_minutes=30)({"technical": ev("10:30", "11:30"), "culture": ev("11:45", "12:30")}, t)
    assert not c(["technical"], "no_overlap")({"technical": ev("12:30", "13:30")}, t)
    s = T.make("same_name", 1, "heldout")
    good = next(x for x in s.cons if x.id == "who1")
    team = good.text.split(" of ")[1].rstrip(".")
    name = good.text.split(" to ")[1].split(" of ")[0]
    ok = [p["email"] for p in s.state["contacts"].values() if V._fn({"left": ["todo.assignee"], "op": "is_contact", "right": f"{name}, {team}"}, lambda: [], "todo")({"todo": {"assignee": p["email"]}}, s)]
    assert len(ok) == 1 and good.fn({"todo": {"assignee": ok[0]}}, s)


@pytest.mark.parametrize("fam,split", ALL)
def test_prompts_do_not_leak_truth(fam, split):
    t = T.make(fam, 1, split)
    r = {"coordinator": {**rec("coordinator"), "handoff": {a.id: "do it" for a in t.agents}}, t.agents[0].id: rec(t.agents[0].id, message="do it")}
    texts = {m: "\n".join(V.prompt(t, r, 0, m, [{"text": "c", "slots": ["s"]}])) for m in V.STEP}
    for m, x in texts.items():
        low = x.replace(t.request, "").lower()
        assert t.id not in x and fam not in low and "lookahead" not in low and "decoy" not in low and "held" not in low
        assert (t.request in x) == (m != "L")
    assert "SHARED STATE" not in texts["CLG"] and "TEAM" not in texts["CLG"] and "CONSTRAINTS" in texts["CLG"]
    assert "SHARED STATE" not in texts["G"] and "SHARED STATE" in texts["GS"] and "TEAM" not in texts["GS"] and "TEAM" in texts["GSD"]


def test_parse_verdicts():
    p = lambda x: V.parse({"text": x, "pt": 1, "ct": 1, "s": 1}, ["coordinator", "room"])
    assert p('{"analysis": "a \\"ok\\": b", "ok": false, "cause": "coordinator"}')["cause"] == "coordinator"
    c = p('{"checks": [{"n": 1, "evidence": "5 vs 4", "status": "met"}, {"n": 2, "evidence": "90 vs 80", "status": "violated"}], "ok": true}')
    assert c["ok"] is False and "90 vs 80" in c["why"]
    assert p('{"checks": [{"n": 1, "evidence": "x", "status": "later"}], "ok": false}')["ok"] is True
    assert p("no idea")["ok"] is None


def test_formal_total_and_unusable_checks():
    t = T.make("workshop_kit", 1, "dev")
    v = T.solve(t)
    tot = v["trainer"]["price"] + v["snacks"]["price"]
    f = V._fn({"left": ["mail.body"], "op": "contains", "right": ["trainer.price", "snacks.price"]}, lambda: [], "mail")
    assert f({**v, "mail": {"subject": "", "body": f"Total ${tot}"}}, t) and not f({**v, "mail": {"subject": "", "body": "Total $1"}}, t)
    assert not V.usable(t, {"left": ["mail.subject"], "op": "contains", "right": "workshop"})
    assert not V.usable(t, {"left": ["mail.to"], "op": "==", "right": "nobody@example.com"})
    lo = V._fn({"left": ["trainer.price"], "op": "lowest"}, lambda: [], "trainer")
    ps = sorted(T.domain(t, t.slot("trainer")), key=lambda o: o["price"])
    assert lo({"trainer": ps[0]}, t) and not lo({"trainer": ps[-1]}, t)
    c = V.fix_total(t, {"text": "total", "slots": ["mail"], "check": {"left": ["mail.body"], "op": "contains", "right": "trainer.price + snacks.price"}})
    assert c["slots"] == ["trainer", "snacks", "mail"]
    g = V._fn(c["check"], lambda: [], "mail")
    assert g({**v, "mail": {"subject": "", "body": f"Total ${tot}"}}, t) and not g({**v, "mail": {"subject": "", "body": f"Trainer ${v['trainer']['price']}, snacks ${v['snacks']['price']}"}}, t)


@pytest.mark.parametrize("fam,split", ALL)
def test_a_perfect_run_scores_as_correct(fam, split):
    for s in range(100, 108):
        t = T.make(fam, s, split)
        v = T.solve(t)
        people = [p["email"] for p in t.state.get("contacts", {}).values()]
        effs, recs = [], {"coordinator": rec("coordinator")}
        for a in t.agents:
            own = []
            for sl in [x for x in t.slots if x.owner == a.id]:
                if sl.coll == "bookings":
                    own.append(book(t, sl.name, v[sl.name]["id"]))
                elif sl.coll == "events":
                    own.append(eff(a.id, "events", {"title": sl.kind, **v[sl.name]}))
                else:                                                  # find the address and state every value a user could want
                    facts = "; ".join(f"{x}" for o in v.values() for x in o.values()) + "; " + t.request
                    if fam == "workshop_kit":
                        facts += f" total {sum(o['price'] for o in v.values())}"
                    if fam == "stale_date":
                        facts += f" {v['hall']['available_on']}"
                    due = __import__("re").search(r"by (\d{4}-\d\d-\d\d)", t.request)
                    mk = (lambda e: {"title": "x", "assignee": e, "due": due[1]}) if sl.coll == "todos" else (lambda e: {"to": e, "subject": "", "body": facts})
                    good = [e for e in people if all(T.holds(t, c, {**v, sl.name: mk(e)}) is not False for c in t.cons)]
                    assert len(good) == 1, (t.id, sl.name, good)
                    own.append(eff(a.id, sl.coll, mk(good[0])))
                    v[sl.name] = mk(good[0])
            effs += own
            recs[a.id] = rec(a.id, own)
        assert G.score(t, effs)["ok"], (t.id, G.score(t, effs))
        assert G.score(t, effs, single=True)["ok"], (t.id, G.score(t, effs, True))
        assert all(x["ok"] for x in G.label_run(t, recs).values())


def test_coordinator_is_told_that_agents_are_not_tools():
    from cav import engine as G
    seen = []

    class Fake:
        def chat(self, msgs, *a, **k):
            seen.append(msgs)
            return {}
    msgs = [{"role": "user", "content": '{"error": "unknown tool x"}'}, {"role": "tool", "content": '{"error": "unknown tool room"}'}, {"role": "tool", "content": "[]"}]
    G._Hint(Fake()).chat(msgs)
    assert "unknown tool room. Agents are not tools" in seen[0][1]["content"]
    assert seen[0][0] == msgs[0] and seen[0][2] == msgs[2] and "Agents" not in msgs[1]["content"]


def test_missing_delegation_is_structural():
    from cav import engine as G, tasks as T
    t = T.make("room_meeting", 100, "heldout")
    recs = {a.id: {"inputs": {"message": "(no message)", "notes": {}}, "effects": [], "reads": []} for a in t.agents}
    lab = G.label_run(t, recs)
    assert len(lab) == 1 and list(lab.values())[0]["kind"] == "structural" and list(lab.values())[0]["root"] == "coordinator"


def test_only_gemma_requests_switch_reasoning_off(tmp_path):
    from mafr.llm import LLM
    for model, want in (("google/gemma-4-e4b", "none"), ("qwen/qwen3-vl-8b", None)):
        got = []
        def post(body):
            got.append(body)
            return {"choices": [{"message": {"content": "x"}}]}
        LLM(str(tmp_path / f"{len(model)}.sqlite"), model=model, transport=post).chat([{"role": "user", "content": "hi"}])
        assert got[0].get("reasoning_effort") == want


def test_control_skips_checks_that_cannot_be_evaluated():
    from cav import control as C
    t = T.make("same_name", 100, "heldout")
    recs = C.correct_recs(t)
    ft = V.formal_task(t, [{"text": "title", "slots": ["todo"], "check": {"left": ["title"], "op": "==", "right": "x"}}])
    assert ft.cons and V.formal_step(ft, t, recs, 0)["F"] is None
    assert V.formal_step(ft, t, recs, 0)["FS"]                          # the documented defect of the frozen solver check
    assert V.formal_step(C.skipping(ft), t, recs, 0)["FS"] is None
