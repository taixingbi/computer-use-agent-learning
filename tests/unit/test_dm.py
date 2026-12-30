"""Decision study: families, solver, grading, shortcuts, code sandbox. No model, no network."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "research", "computer-use-agent-learning"))
from cual.env import Env, grade  # noqa: E402
from dm import families as F  # noqa: E402

FAMS = list(F.FAMILIES)


@pytest.mark.parametrize("fam", FAMS)
def test_unique_solution_is_executable_and_readable(fam):
    for s in range(60):
        d = F.make(fam, s)
        g, t = d.solve(), d.task()
        assert all(d.grade(g).values())
        e = Env(t)
        for n, a in t.gold:
            r = e.call(n, a)
            assert not (isinstance(r, dict) and r.get("ok") is False), (n, a, r)
        assert all(grade(e).values()) and set(t.needs) <= e.seen and d.read(e) == g
        assert not grade(Env(t))["best"]


@pytest.mark.parametrize("fam", FAMS)
def test_every_other_decision_fails_and_is_graded_the_same_when_executed(fam):
    d = F.make(fam, 7)
    g, t = d.solve(), d.task()
    others = [c for c in d.cands if c != g] or [{**g, k: "2027-01-01"} for k in g]
    for c in others[:80]:
        assert not d.grade(c)["best"]
        e = Env(t)
        for n, a in d.act(c):
            e.call(n, a)
        assert not all(grade(e).values())
    assert not any(d.grade("nonsense").values()) and not any(d.grade(frozenset(["zz"])).values())


@pytest.mark.parametrize("fam", FAMS)
def test_position_does_not_reveal_the_answer(fam):
    pos = [min(list(F.make(fam, s).state[c]).index(k) for k in F.make(fam, s).solve()) for s in range(60) for c in [F.make(fam, s).needs[0][0]]]
    if fam in ("q_ride", "q_grocery"):
        assert max(pos.count(p) for p in set(pos)) < 24


def test_rules_and_facts_do_not_state_the_answer():
    for fam in FAMS:
        d = F.make(fam, 1)
        assert all(k not in " ".join(d.rules).split() for k in d.state[d.needs[0][0]]) and "gold" not in " ".join(d.facts())


from dm import run as R, sandbox  # noqa: E402


class Fake:
    model = "fake"

    def __init__(self, *texts):
        self.t, self.msgs = list(texts), []

    def chat(self, msgs, **k):
        self.msgs.append(msgs)
        return {"text": self.t.pop(0), "calls": [], "finish": "stop", "pt": 1, "ct": 1, "s": 0}


def test_parse():
    assert R.parse('x ["r1"] DECISION: ["r2"]', "a list") == ["r2"] and R.parse("**DECISION:** r3", "a list") == ["r3"] and R.parse("DECISION: {'t1': '2027-01-02'}", "an object") == {"t1": "2027-01-02"}
    assert R.parse("nothing here", "a list") is None and R.parse('DECISION: {"ids": ["b1","b2"]}', "a list") == ["b1", "b2"] and R.parse('DECISION:\n```json\n["r1"]\n```', "a list") == ["r1"]


@pytest.mark.parametrize("fam", FAMS)
def test_decision_arms(fam):
    d = F.make(fam, 2)
    g = d.solve()
    good = "DECISION: " + json.dumps(g if isinstance(g, dict) else sorted(g))
    for arm in "FRP":
        assert R.decide(Fake(good), d, arm, 0, 0, 10)["ok"]
    assert not R.decide(Fake("DECISION: []"), d, "F", 0, 0, 10)["ok"]
    m = Fake("DECISION: []", good)
    assert R.decide(m, d, "FB", 0, 0, 10)["ok"] and "NOT met" in m.msgs[1][-1]["content"] and "met" not in R.ask(d, "F")[0]["content"]
    assert ("written out" in R.ask(d, "R")[1]["content"]) and "written out" not in R.ask(d, "F")[1]["content"]
    r = R.decide(Fake("```python\ndef solve(records):\n    return " + repr(g if isinstance(g, dict) else sorted(g)) + "\n```"), d, "C", 0, 0, 10)
    assert r["ok"], r["error"]


def test_sandbox_blocks(tmp_path):
    w = lambda b: "```python\n" + b + "\n```"
    assert "allowed" in sandbox.run(w("import os\ndef solve(records):\n    return []"), {})[1]
    assert "allowed" in sandbox.run(w("def solve(records):\n    return open('/etc/hosts').read()"), {})[1]
    assert sandbox.run(w("def solve(records):\n    while True: pass"), {})[1] == "timeout"
    assert sandbox.run(w("def solve(records):\n    return {k for k in records['a']}"), {"a": {"x": 1}}) == (["x"], None)


from dm import lenient, lenient_code, pick  # noqa: E402,F401


def test_lenient_plan_reader():
    a = {"name": "booking_make", "args": {"option_id": "r5"}}
    for t in (json.dumps({"calls": [a]}), json.dumps([a]), json.dumps([{"calls": [a]}]), "text\n```json\n" + json.dumps([a]) + "\n```"):
        assert lenient.calls(t) == [("booking_make", {"option_id": "r5"})]
    assert lenient.calls("no plan") == []


def test_second_reading_of_programs_only_changes_iteration():
    d = F.make("q_ride", 0)
    g = sorted(d.solve())[0]
    text = f"```python\ndef solve(records):\n    return [o['id'] for o in records['options'] if o['id'] == '{g}']\n```"
    assert not R.decide(Fake(text), d, "C", 0, 0, 10)["ok"]
    assert lenient_code.second({"task": "q_ride:0", "text": text}) == (True, None)


def test_pick():
    r = lambda t, ok, arm="F": {"task": t, "arm": arm, "model": "m", "ok": ok}
    one, bad = pick.pick([r("q_ride:2", False), r("q_ride:1", False), r("q_bills:1", True), r("q_gifts:0", False, "P")], "m")
    assert one[0] == "q_ride:1" and "q_bills:0" in one and bad == ["q_ride:1", "q_ride:2"]
