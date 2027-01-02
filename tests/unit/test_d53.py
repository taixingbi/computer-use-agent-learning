import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/computer-use-agent-learning/official"))
import transition as t

R = "Action: Click the\n Save button.\n\n<tool_call>\n<function=computer_use>\n<parameter=action>\nleft_click\n</parameter>\n<parameter=coordinate>\n[3, 4]\n</parameter>\n</function>\n</tool_call>"


def test_reply_parts():
    assert t.intent(R) == "Click the Save button." and t.call(R) == "left_click coordinate=[3, 4]" and t.intent("no announcement") == ""


def test_verdict_needs_an_answer():
    assert t.worked('{"change": "x", "worked": false}') is False and t.worked('```json\n{"worked": True}```') is True and t.worked("it worked") is None


def test_rates():
    r = t.rates([(True, True), (True, False), (False, False), (False, True)])
    assert (r["precision"], r["recall"], r["fpr"], r["accuracy"]) == (.5, .5, .5, .5) and t.rates([(False, False)])["recall"] is None


def test_score_counts_wrong_steps_without_pixel_signal():
    P = [{"id": str(i), "run": "a" if i < 2 else "b", "set": "natural", "b1_same": i == 1} for i in range(4)] + [{"id": "k", "run": "a", "set": "known", "b1_same": True}]
    L = {"0": {"label": "ok"}, "1": {"label": "none"}, "2": {"label": "wrong"}, "3": {"label": "unclear"}}
    A = [{"id": p["id"], "model": "m", "B2": {"worked": p["id"] != "2", "s": 1, "in": 1, "out": 1}, "expect": {"s": 1, "in": 1, "out": 1}, "B4": {"worked": None, "s": 1, "in": 1, "out": 1}} for p in P]
    s = t.score(P, L, [A]); assert s["clear"] == 3 and s["wrong_missed_by_B1"]["n"] == 1 and s["checks"]["B1"]["recall"] == .5 and s["checks"]["B1"]["known_found"] == [1, 1]
    assert s["checks"]["B2 m"]["wrong_missed_by_B1_found"] == [1, 1] and s["checks"]["B4 m"]["unreadable"] == 5 and s["checks"]["B4 m"]["tokens_mean"] == 4
