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


def agent(mode, log):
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
    h.install(Inner, log, mode); return Inner()


def test_live_record_stays_complete_and_newest_screen_is_shown(tmp_path):
    for mode in ("original", "example", "clean"):
        clean = mode == "clean"; I = agent(mode, tmp_path / f"{mode}.jsonl"); I.queue = [CLICK, MOVE, MOVE, BOTH]
        for s in ("s0", "s1", "s2", "s3"): I.predict("t", s)
        assert I.responses == [CLICK, MOVE, MOVE, BOTH] and I.screenshots == ["s0", "s1", "s2", "s3"] and I.folded_prefix_k == 2
        said = [m["content"][0]["text"] for m in I.seen]; assert said[-1] == "s3"
        assert said[1:] == (["s0", CLICK, "s3"] if clean else ["old", CLICK, "old", MOVE, "s2", MOVE, "s3"]) and (h.TEXT in said[0]) == (mode != "original")
        L = [json.loads(x) for x in (tmp_path / f"{mode}.jsonl").read_text().splitlines()]
        assert [r["reply"] for r in L] == I.responses and L[-1]["failed_steps"] == [2, 3] and L[-1]["left_out"] == ([2, 3] if clean else [])


def test_regression_states_are_new():
    new = set(g.UP + g.DOWN + g.PLAIN); assert len(new) == 25 and not new & set(c.FIRST + c.LATER + c.DEV + c.CONTROL + c.WORKS + a.SCROLL + a.DRAG) and not any(s[0] == "b" for s in new)


def test_regression_rule():
    row = lambda s, arm="N", **k: {"set": s, "arm": arm, "label": "scroll", "direction_ok": True, "reply": BOTH, "sent": ["scroll"], "recorded_sent": ["scroll"], **k}
    R = lambda bad, wrong: [row("up")] * (17 - bad - wrong) + [row("down", label="other_action")] * bad + [row("up", direction_ok=False)] * wrong + [row("plain")] * 8
    assert g.decide(R(5, 0))["deploy"] is True and g.decide(R(6, 0))["deploy"] is False and g.decide(R(0, 2))["deploy"] is False and g.decide(R(0, 0)[:20])["deploy"] == "INCOMPLETE"


def test_pair_measures_and_decision(tmp_path):
    import paired as p
    def run(c, t, replies):
        d = tmp_path / c / t; d.mkdir(parents=True); w = lambda f, rows: f.write_text("".join(json.dumps(r) + "\n" for r in rows))
        w(d / "traj.jsonl", [{"step_num": i + 1, "response": v} for i, v in enumerate(replies)]); (d / "result.txt").write_text("0")
        w(d.with_suffix(".context"), [{"reply": v, "parsed": ["pyautogui.scroll(-3)"] if v == BOTH else ["x"], "request": i, "left_out": []} for i, v in enumerate(replies)])
        w(d.with_suffix(".effect"), [{"no_effect": v == MOVE, "same_screen": False} for v in replies]); w(d.with_suffix(".usage"), [{"finish": "stop", "prompt_tokens": 1, "completion_tokens": 1, "s": 1}] * len(replies)); return p.measure(d)
    M = {c: {t: run(c, t, v) for t in "abc"} for c, v in (("original", [MOVE] * 4 + [CLICK]), ("clean", [MOVE, BOTH, BOTH, CLICK, CLICK]))}
    a, b = M["original"]["a"], M["clean"]["a"]
    assert (a["announced_not_sent"], a["valid_actions"], a["failure_after_failure"], a["longest_same_call"]) == (4, 1, [3, 4], 4) and (b["scrolls_sent"], b["valid_actions"]) == (2, 4)
    V = lambda n, false=False: {c: {t: {"items": [[c == "clean" and i < n, ""] for i in range(2)], "false_claim": false and c == "clean", "unintended": []} for t in "abc"} for c in M}
    assert [p.decide(M, V(n))["verdict"] for n in (0, 1, 2)] == ["ENGINEERING FIX ONLY", "CONDITIONAL GO", "GO"] and p.decide(M, V(0, True))["verdict"] == "NO-GO"
    assert p.decide({"original": M["clean"], "clean": M["original"]}, V(1))["verdict"] == "BLOCKED" and p.sign_flip([-3, -2, -1, -1, -4]) == 2 / 32
