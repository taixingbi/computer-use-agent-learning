import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/computer-use-agent-learning/official"))
import clean_history as h, context_replay as c, history_arms as a, regress as g

MOVE = "Action: Move the mouse to the middle and scroll down.\n" + c.call("mouse_move", "coordinate", "[1, 2]")
CLICK = "Action: Click it.\n" + c.call("left_click", "coordinate", "[1, 2]")
DOUBLE = "Action: Triple-click the word.\n" + c.call("double_click", "coordinate", "[1, 2]")
BOTH = MOVE + "\n" + c.call("scroll", "pixels", "-3")


def test_only_steps_without_any_executed_action_are_left_out():
    assert h.removable({1: CLICK, 2: MOVE, 3: DOUBLE, 4: BOTH, 5: MOVE}) == [2, 5]


def test_prompt_names_both_directions_and_gives_no_scroll_to_copy():
    assert "positive pixels scroll up and negative pixels scroll down" in h.TEXT and "scroll\n</parameter>" not in h.TEXT


def agent(clean, log):
    class Inner:
        image_max, fold_size = 2, 1
        def __init__(self): self.responses, self.reasonings, self.actions, self.screenshots, self.folded_prefix_k = [], [], [], [], 0
        def _update_folding_state(self, n):
            while n - self.folded_prefix_k > self.image_max: self.folded_prefix_k += self.fold_size
        def call_llm(self, p, m): self.seen = p["messages"]; return self.queue.pop(0)
        def predict(self, task, obs):
            self.screenshots.append(obs); self._update_folding_state(len(self.screenshots)); M = [{"role": "system", "content": [{"type": "text", "text": "S"}]}]
            for i, s in enumerate(self.screenshots):
                M.append({"role": "user", "content": [{"type": "text", "text": s if i >= self.folded_prefix_k else "old"}]})
                if i < len(self.responses): M.append({"role": "assistant", "content": [{"type": "text", "text": self.responses[i]}]})
            r = self.call_llm({"messages": M}, "m"); self.responses.append(r); self.reasonings.append(""); self.actions.append("x"); return r, ["code"]
    h.install(Inner, log, clean); return Inner()


def test_live_record_stays_complete_and_newest_screen_is_shown(tmp_path):
    for clean in (False, True):
        I = agent(clean, tmp_path / f"{clean}.jsonl"); I.queue = [CLICK, MOVE, MOVE, BOTH]
        for s in ("s0", "s1", "s2", "s3"): I.predict("t", s)
        assert I.responses == [CLICK, MOVE, MOVE, BOTH] and I.screenshots == ["s0", "s1", "s2", "s3"] and I.folded_prefix_k == 2
        said = [m["content"][0]["text"] for m in I.seen]; assert said[-1] == "s3"
        assert said[1:] == (["s0", CLICK, "s3"] if clean else ["old", CLICK, "old", MOVE, "s2", MOVE, "s3"]) and (h.TEXT in said[0]) == clean
        L = [json.loads(x) for x in (tmp_path / f"{clean}.jsonl").read_text().splitlines()]
        assert [r["reply"] for r in L] == I.responses and L[-1]["failed_steps"] == [2, 3] and L[-1]["left_out"] == ([2, 3] if clean else [])


def test_regression_states_are_new():
    new = set(g.UP + g.DOWN + g.PLAIN); assert len(new) == 25 and not new & set(c.FIRST + c.LATER + c.DEV + c.CONTROL + c.WORKS + a.SCROLL + a.DRAG) and not any(s[0] == "b" for s in new)
