import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/computer-use-agent-learning/official"))
from format_replay import ONE, ORDER, STATES, classify, decide, edit


def call(*pars): return "<tool_call>\n<function=computer_use>\n" + "".join(f"<parameter={k}>\n{v}\n</parameter>\n" for k, v in pars) + "</function>\n</tool_call>"


SAY = "Action: Move the mouse to the list and scroll down.\n\n"
MOVE, SCROLL = call(("action", "mouse_move"), ("coordinate", "[500, 500]")), call(("action", "scroll"), ("pixels", "-5"))


def test_labels_separate_model_and_parser():
    f = lambda r, c, **k: classify(SAY + r, c, **k)["label"]
    assert f(MOVE, ["pyautogui.moveTo(1, 2)"]) == "mouse_move_only"
    assert f(MOVE + SCROLL, ["pyautogui.moveTo(1, 2)", "pyautogui.scroll(-5)"]) == "scroll"
    assert f(MOVE + SCROLL, ["pyautogui.moveTo(1, 2)"]) == "dropped_by_parser"
    assert f(call(("action", "scroll")), ["pyautogui.scroll(0)"]) == "invalid_scroll"      # no amount: accepted, but does nothing
    assert f("", []) == "invalid" and f("", [], finish="length") == "cut_off"
    assert f(call(("action", "left_click"), ("coordinate", "[1, 2]")), ["pyautogui.click(1, 2)"]) == "other_action"


def test_direction():
    assert classify(SAY + SCROLL, ["pyautogui.scroll(-5)"])["direction_ok"] is True
    assert classify(SAY + SCROLL, ["pyautogui.scroll(5)"])["direction_ok"] is False


def test_edits_change_only_their_lines():
    text = "x\n" + ONE + "y\n" + ORDER + "z"
    assert edit(text, "A") == text and edit(text, "B") != edit(text, "C") and edit(text, "C").startswith("x\n" + ONE)
    assert len(STATES) == len(set(STATES)) == 10 and all(s >= 9 for _, s in STATES)


def rows(**n): return [{"arm": a, "pass": 1, "label": "scroll" if i < n[a] else "mouse_move_only"} for a in "ABC" for i in range(10)]


def test_decision():
    assert decide(rows(A=0, B=8, C=2)) == "FIX CANDIDATE: B" and decide(rows(A=0, B=2, C=1)) == "NO-GO"
    assert decide(rows(A=0, B=5, C=0)) == "INCONCLUSIVE" and decide(rows(A=5, B=10, C=10)) == "INCONCLUSIVE"
    assert decide(rows(A=0, B=8, C=8)[:-1]) == "INCONCLUSIVE"
    dropped = rows(A=0, B=0, C=0)
    for r in dropped[:3]: r["label"] = "dropped_by_parser"
    assert decide(dropped) == "PARSER ISSUE"


def test_history_pattern():
    from history import pattern, totals
    r = [{"step_num": 1, "response": SAY + MOVE}, {"step_num": 2, "response": "Action: Click.\n" + MOVE}, {"step_num": 3, "response": SAY + MOVE + SCROLL}, {"step_num": 3, "response": SAY + MOVE + SCROLL}]
    assert pattern(r) == "mS" and totals(["mS", "SS", ""])["later_after_first_sent"] == [1, 1]
