import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/computer-use-agent-learning/official"))
import context_replay as c
from audit import faults
from history_arms import ARGS, CROSS, DRAG, SCROLL, complete, decide, failed, others, outcome, plan, told

MOVE = "Action: Scroll down.\n" + c.call("mouse_move", "coordinate", "[1, 2]")
TYPE, KEY = "Action: Type 'Pam' into it.\n" + c.call("type", "coordinate", "[1, 2]"), "Action: Press 'Enter' to go.\n" + c.call("key", "coordinate", "[1, 2]")
CLICK = "Action: Click it.\n" + c.call("left_click", "coordinate", "[1, 2]")


def test_states_are_new():
    assert not set(SCROLL) & set(c.FIRST + c.LATER + c.DEV) and len(set(SCROLL)) == 10 and len(set(ARGS)) == 11
    assert not {(t, s) for r, t, s in SCROLL if r == "b"} & ({("aggr", s) for s in (4, 9, 12, 16, 18, 21, 25)} | {("hard", s) for s in (2, 3, 6)})


def test_oracle_completes_the_call():
    assert "<parameter=text>\nPam\n" in complete("args", TYPE) and '["enter"]' in complete("args", KEY)
    assert not faults(complete("args", TYPE)) and not faults(complete("scroll", MOVE)) and complete("args", CLICK) == CLICK


def test_deployable_arms_never_claim_a_done_action():
    R = {1: CLICK, 2: TYPE, 3: CLICK, 4: KEY}
    assert failed("args", R) == [2, 4] and others("args", R) == [3, 1] and told("args", R)[2].endswith("Nothing was typed.")
    assert told("scroll", {1: MOVE})[1] == "Note: You announced a scroll, but the action you sent was mouse_move. The scroll was not carried out."


def test_outcome():
    row = lambda reply, label="other_action", **k: {"reply": reply, "label": label, "code": ["x"], "sent": [], "direction_ok": None, **k}
    assert outcome("args", row(TYPE)) == "fail" and outcome("args", row(complete("args", TYPE), sent=["type"])) == "good" and outcome("args", row(CLICK, sent=["left_click"])) == "other"
    assert outcome("scroll", row(MOVE, "mouse_move_only")) == "fail" and outcome("scroll", row("", "scroll", direction_ok=False)) == "wrong_direction"


def test_decision():
    T = lambda s, px, l: {("qwen3vl", "args", "S"): {"good": s, "fail": 10 - s}, ("qwen35", "scroll", "PX"): {"good": px, "fail": 10 - px}, ("qwen35", "scroll", "L"): {"good": l, "fail": 10 - l}}
    d = decide(T(9, 8, 1)); assert d["history effect beyond scrolls"] == "SUPPORTED" and d["qwen35 scroll PX"] == "FIX CANDIDATE" and d["qwen35 scroll F"] == "INCONCLUSIVE"
    assert decide(T(1, 8, 6))["qwen35 scroll PX"] == "INCONCLUSIVE" and decide(T(1, 2, 0))["qwen35 scroll PX"] == "NO-GO"
    assert len(list(plan("qwen35"))) == 72 and len(list(plan("qwen3vl"))) == 90
