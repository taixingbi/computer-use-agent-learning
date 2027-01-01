"""D45: checks for steps without effect, the feedback line and the terminal repair. No model, no VM."""
import io, json, sys
from pathlib import Path
import pytest

ROOT = Path(__file__).parents[2]; OFF = ROOT / "research/computer-use-agent-learning/official"
sys.path.insert(0, str(OFF))
import alias_run, feedback as f  # noqa: E402

Image = pytest.importorskip("PIL.Image")
CALL = "\n<tool_call>\n<function=computer_use>\n<parameter=action>\n%s\n</parameter>\n</function>\n</tool_call>"


def shot(*boxes):
    im = Image.new("RGB", (200, 150), "white")
    for b in boxes: im.paste((0, 0, 0), b)
    o = io.BytesIO(); im.save(o, "PNG"); return o.getvalue()


def test_clock_and_text_cursor_are_no_change_but_a_letter_is():
    same = lambda *b: f.same_screen(f.changed_box(shot(), shot(*b)))
    assert same() and same((90, 5, 120, 20)) and same((50, 60, 52, 80)) and same((50, 60, 60, 81))
    assert not same((50, 60, 70, 81)) and not same((50, 60, 52, 80), (150, 60, 152, 80))


def test_no_effect_and_its_line():
    a = f.assess("Action: Scroll down" + CALL % "mouse_move", shot(), shot())
    assert a["no_effect"] and "announced a scroll" in f.line(a) and "mouse_move" in f.line(a) and "did not change" in f.line(a) and "\n" not in f.line(a)
    b = f.assess("Action: Click it" + CALL % "left_click", shot(), shot((10, 40, 90, 90)))
    assert not b["no_effect"] and f.line(b) == ""
    c = f.assess("Action: Click it" + CALL % "left_click", shot(), shot())
    assert f.line(c) == "Note: The screen did not change after your last action."


def test_waiting_and_shell_need_no_visible_effect():
    assert not f.assess("Action: Wait" + CALL % "wait", shot(), shot())["no_effect"]
    assert not f.assess("<tool_call>\n<function=bash>\n<parameter=command>\nls\n</parameter>\n</function>\n</tool_call>", shot(), shot())["no_effect"]


class Agent:
    """Same message layout as the official agent."""
    def __init__(self): self.responses, self.seen = [], []
    def predict(self, instruction, obs):
        M = [{"role": "system", "content": []}]
        for i in range(len(self.responses) + 1):
            M.append({"role": "user", "content": [{"type": "text", "text": "<tool_response>\n"}, {"type": "text", "text": f"screen {i}"}, {"type": "text", "text": "\n</tool_response>"}]})
            if i < len(self.responses): M.append({"role": "assistant", "content": self.responses[i]})
        self.responses.append(self.call_llm({"messages": M}, "m")); return self.responses[-1], []
    def call_llm(self, payload, model): self.seen.append(payload["messages"]); return "Action: Scroll down" + CALL % "mouse_move"


@pytest.mark.parametrize("show", [True, False])
def test_note_sits_with_the_right_screen_and_stays(tmp_path, show):
    A = type("A", (Agent,), {}); log = tmp_path / "t.effect"; S = [shot(), shot(), shot((10, 40, 90, 90))]
    f.install(A, log, show, grab=lambda: S.pop(0)); a = A()      # the agent's own screenshot, with the pointer, is not compared
    for i in range(3): a.predict("x", {"screenshot": shot((20 * i, 60, 20 * i + 12, 80))})
    text = [[p["text"] for p in m["content"]] for m in a.seen[-1] if m["role"] == "user"]
    assert len(text[0]) == 3 and [any("Note:" in p for p in t) for t in text] == [False, show, show]
    if show: assert "Note:" in text[1][2] and text[1][-1] == "\n</tool_response>" and "did not change" in text[1][2] and "did not change" not in text[2][2]
    assert f.totals(log) == {"steps": 2, "no_effect": 2, "same_screen": 1, "announced_not_sent": 2, "shown": 2 * show}


def test_terminal_repair_is_valid_code_and_needs_the_official_line():
    code = alias_run.paste_in_terminal("import pyautogui\ntry:\n    pyautogui.hotkey('ctrl', 'v')\nexcept Exception:\n    pass")
    compile(code, "x", "exec"); assert "'shift'" in code and "_terminal()" in code
    with pytest.raises(AssertionError): alias_run.paste_in_terminal("print(1)")


def test_recorded_d44_runs_give_the_known_announcements():
    n = 0
    for p in (ROOT / "results/official/d44/base25").glob("*/traj.jsonl"):
        for x in p.read_text().splitlines(): n += any(not ok for _, _, ok in f.check(json.loads(x)["response"]))
    assert n == 29


def test_reaction_looks_at_the_step_after():
    import reaction
    e = lambda n, bad, sent, miss=(): {"step": n, "no_effect": bad, "sent": sent, "announced_not_sent": list(miss)}
    r = reaction.react([e(1, True, ["mouse_move"], ["scroll"]), e(2, True, ["mouse_move"], ["scroll"]), e(3, False, ["scroll"]), e(4, True, ["left_click"])], {1: "a", 2: "a", 3: "b", 4: "c"})
    assert r == {"no_effect": 2, "next_no_effect": 1, "next_same_call": 1, "scroll_not_sent": 2, "then_scroll_sent": 1, "then_announced_again": 1}


def test_published_counts_match_the_logs():
    D = ROOT / "results/official/d45"
    n = {a: sum(f.totals(p)["no_effect"] for p in (D / a).glob("*.effect")) for a in ("control", "feedback")}
    assert n == {"control": 42, "feedback": 47} and all(len(list((D / a).glob("*.effect"))) == 7 for a in n)
