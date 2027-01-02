import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/computer-use-agent-learning/official"))
import context_replay as c, progress as p, watch as w

CLICK = "Action: Click it.\n" + c.call("left_click", "coordinate", "[1, 2]")


def test_stuck_needs_same_call_and_same_screen():
    assert w.stuck(["a"] * 15, {k: True for k in range(1, 15)}) == 15 and w.stuck(["a"] * 15, {k: k != 14 for k in range(1, 15)}) == 0
    assert w.stuck(["b", "a", "a", "a"], {1: True, 2: True, 3: True}) == 3 and w.stuck(["a", "b"], {1: True}) == 0 and w.stuck([], {}) == 0 and w.stuck(["", ""], {1: True}) == 0


def png(x, size=40):
    Image = pytest.importorskip("PIL.Image"); import io
    im = Image.new("RGB", (1280, 800), "white"); im.paste((0, 0, 0), (x, 100, x + size, 100 + size)); b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()


def test_pointer_is_no_new_screen():
    a, b, d = p.small(png(100, 16)), p.small(png(600, 16)), p.small(png(600, 300))
    assert p.seen(b, [a]) and not p.seen(d, [a, b])


def test_quarters():
    C = [{"reply": CLICK, "parsed": ["x"]}] * 30; U = [{"finish": "stop", "prompt_tokens": 1, "completion_tokens": 2, "s": 1}] * 30; E = [{"step": k, "no_effect": True} for k in range(1, 30)]
    q = p.quarters(C, E, U, {1: png(100, 300), 2: png(100, 300), 30: png(700, 300)})
    assert [x["n"] for x in q] == [25, 5] and q[0]["call_sent_before"] == 24 and q[1]["call_sent_before"] == 5 and (q[0]["new_screens"], q[1]["new_screens"]) == (1, 1) and q[1]["checked"] == 4


def test_decision():
    r = lambda step, n=100, **k: {"steps": n, "ended_by_itself": False, "valid": True, "milestones": [{"name": "m", "rubric": True, "step": step}], **k}
    v = lambda *x: p.decide({str(i): y for i, y in enumerate(x)})["verdict"]
    assert v(r(60), r(26)) == "STEP BUDGET SIGNAL" and v(r(25), r(None)) == "CAPABILITY BOTTLENECK" and v(r(60), r(10)) == "MIXED" and v(r(60), r(3, 40)) == "INCONCLUSIVE"
    assert v(r(60), r(3, 40, ended_by_itself=True)) == "MIXED" and v(r(1, valid=False)) == "BLOCKED"
