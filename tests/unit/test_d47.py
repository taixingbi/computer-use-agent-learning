import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/computer-use-agent-learning/official"))
from format_replay import classify
from history_replay import amount, corrected, decide, unsent

CALL = "<tool_call>\n<function=computer_use>\n<parameter=action>\n%s\n</parameter>\n</function>\n</tool_call>"
MOVE = "\n\nAction: Move the mouse to the center of the board area and scroll down three scroll units to view more.\n\n" + CALL % "mouse_move"


def test_scroll_version_adds_a_valid_call():
    s = corrected(MOVE, "S"); assert s.startswith(MOVE) and not unsent(s)
    assert classify(s, ["pyautogui.scroll(-3)"])["scroll_valid"] == 1 and "\n-3\n" in s


def test_text_version_keeps_the_call_and_drops_the_claim():
    assert corrected(MOVE, "T") == "\n\nAction: Move the mouse to the center of the board area.\n\n" + CALL % "mouse_move"
    x = "Action: Scroll down in the calendar view to reveal more time slots and see the daily schedule.\n\n" + CALL % "mouse_move"
    assert corrected(x, "T").startswith("Action: Move the mouse to the calendar view.\n\n")


def test_other_replies_stay():
    for x in ("Action: Click on it.\n" + CALL % "left_click", "Action: Scroll down.\n" + CALL % "scroll"):
        assert all(corrected(x, a) == x for a in "RST")
    assert corrected(MOVE, "R") == MOVE


def test_amount():
    assert amount("scroll down by 30 units") == -30 and amount("scroll upward to view") == 5 and amount("scroll down five scroll units") == -5


def test_decision():
    rows = lambda **n: [{"arm": a, "pass": 1, "label": "scroll" if i < n[a] else "mouse_move_only"} for a in "RST" for i in range(10)]
    assert decide(rows(R=0, S=9, T=1)) == {"S": "SUPPORTED", "T": "NOT SUPPORTED"}
    assert decide(rows(R=0, S=4, T=0))["S"] == "INCONCLUSIVE" and decide(rows(R=0, S=9, T=9)[:-1])["S"] == "INCONCLUSIVE"
