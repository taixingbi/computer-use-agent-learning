import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/computer-use-agent-learning/official"))
from context_replay import ADD, CONTROL, DEV, FIRST, LATER, WORKS, decide, plan
from format_replay import classify


def test_sets_do_not_overlap():
    S = FIRST + LATER + CONTROL + WORKS + DEV
    assert len(S) == len(set(S)) and len(FIRST) == len(LATER) == 7
    used_in_d44 = {("aggr", s) for s in (4, 9, 12, 16, 18, 21, 25)} | {("hard", s) for s in (2, 3, 6)} | {("long", 17), ("long", 20)}
    assert not {(t, s) for r, t, s in FIRST + LATER if r == "b"} & used_in_d44


def test_examples():
    assert abs(len(ADD["B"]) - len(ADD["E"])) / len(ADD["B"]) < .05
    assert classify(ADD["B"], ["pyautogui.scroll(-4)"])["label"] == "scroll" and "scroll" not in ADD["E"].lower()
    assert "<tool_call>" not in ADD["C"]


def test_a_comes_first_and_d_needs_a_history():
    P = list(plan(["confirm"])); seen = set()
    for w, s, a, _ in P:
        assert a == "A" or s in seen; seen.add(s); assert not (w == "first" and a == "D")


def rows(b_first, b_later, changed=0, dev=0):
    R = []
    add = lambda w, s, a, ok, **k: R.append({"set": w, "run": s[0], "task": s[1], "step": s[2], "arm": a, "label": "scroll" if ok else "mouse_move_only", "direction_ok": True, "sent": ["x"], "code": ["x"], **k})
    for w, S, n in (("first", FIRST, b_first), ("later", LATER, b_later)):
        for i, s in enumerate(S): add(w, s, "A", False); add(w, s, "B", i < n)
    for i, s in enumerate(CONTROL): add("control", s, "A", False); add("control", s, "B", False, **({"sent": ["scroll"]} if i < changed else {}))
    for i, s in enumerate(DEV): add("dev", s, "B", i < dev)
    return R


def test_decision():
    v = lambda *a, **k: decide(rows(*a, **k))["verdict"]
    assert v(6, 6) == "FIX CANDIDATE" and v(6, 6, changed=3) == "INCONCLUSIVE" and v(3, 7) == "INCONCLUSIVE"
    assert v(0, 1) == "NO-GO" and v(0, 1, dev=9) == "DEVELOPMENT-SET EVIDENCE"
