"""D44: the frozen sample, the click probe and the blinded labelling page."""
import json, sys
from pathlib import Path

ROOT = Path(__file__).parents[2]; OFF = ROOT / "research/computer-use-agent-learning/official"
sys.path.insert(0, str(OFF))
import annotate, probe, sample  # noqa: E402


def test_manifest_is_the_seeded_draw_and_every_prefix_is_mixed():
    M = json.loads((ROOT / "results/official/d44/manifest.json").read_text()); T = M["tasks"]
    assert M["seed"] == sample.SEED and len(T) == 30 == len({t["id"] for t in T}) and not {t["id"] for t in T} & sample.USED
    for cat, n in sample.QUOTA.items(): assert sum(t["category"] == cat for t in T) == n
    assert len({t["category"] for t in T[:8]}) >= 6


def test_draw_ignores_input_order():
    tasks = [{"id": f"{c}-{i}", "category": c} for c in sample.QUOTA for i in range(12)]
    assert sample.draw(tasks) == sample.draw(tasks[::-1])


def test_click_position_and_repeat():
    assert probe.clicked(["pyautogui.click(12, 34)"]) == (12, 34) == probe.clicked(["pyautogui.doubleClick(x=12, y=34)"])
    assert probe.clicked(["pyautogui.press()"]) is None and not probe.inside(None, [0, 0, 9, 9]) and probe.inside((5, 5), [0, 0, 9, 9])
    assert probe.same(["pyautogui.click(10, 10)"], ["pyautogui.click(14, 9)"]) and not probe.same(["pyautogui.click(10, 10)"], ["WAIT"])


def test_agreement_counts_errors_in_both_directions():
    key = {str(i): ["b", "t", f"R{i}"] for i in range(5)}
    human = dict(zip("01234", ({"verdict": v} for v in ("met", "met", "not_met", "not_met", "cannot_tell"))))
    r = annotate.agree(human, key, {("b", "t", f"R{i}"): v for i, v in enumerate((True, False, True, False, True))})
    assert (r["items"], r["left_out"], r["agree"], r["false_pass"], r["false_fail"], r["kappa"]) == (4, 1, 2, 1, 1, 0)


def test_labelling_page_never_reads_the_judge():
    src = (OFF / "annotate.py").read_text(); build = src[src.index("def build"):src.index("def kappa")]
    assert "osworld_full_traj_result" not in build and "rubric_judge_result" not in build


def test_state_comparison_separates_agent_and_background():
    import statediff as s
    old = {("a", "t"): {i: {"id": i, "v": i, "seen": "x"} for i in range(6)}}
    bg = {i: {"id": i, "v": i, "seen": "y"} for i in range(6)}                       # every row restamped
    one = {("a", "t"): {**bg, 9: {"id": 9, "v": "timer"}}}
    two = {("a", "t"): {**bg, 9: {"id": 9, "v": "timer"}, 10: {"id": 10, "v": "agent"}, 1: {"id": 1, "v": 77, "seen": "y"}}}
    a, b = s.without_background([s.diff(old, one), s.diff(old, two)])
    assert a == {} and [r["v"] for r in b["a", "t"]["added"]] == ["agent"] and b["a", "t"]["changed"] == {1: {"v": (1, 77)}}


def test_announced_scroll_without_a_scroll_action():
    import scrolltest as t
    call = "<tool_call>\n<function=computer_use>\n<parameter=action>\n%s\n</parameter>\n</function>\n</tool_call>"
    assert t.says_only("Action: move and scroll down\n" + call % "mouse_move")
    assert not t.says_only("Action: scroll down\n" + call % "scroll") and not t.says_only("Action: move\n" + call % "mouse_move")
    assert t.scrolls(["pyautogui.moveTo(1, 1)", "pyautogui.scroll(-5)"]) and not t.scrolls(["pyautogui.moveTo(1, 1)"])


def test_mismatch_counts_only_clear_announcements():
    import mismatch as m
    call = "\n<tool_call>\n<function=computer_use>\n<parameter=action>\n%s\n</parameter>\n</function>\n</tool_call>"
    assert m.check("Action: Drag from A to B" + call % "mouse_move") == [("drag", ["mouse_move"], False)]
    assert m.check("Action: Drag from A to B" + call % "left_click_drag")[0][2] and m.check("Action: Triple-click it" + call % "double_click")[0][2] is False
    assert m.check("Action: Click the scroll bar" + call % "left_click") == [] == m.check("Action: Click it" + call % "left_click")


def test_judge_check_separates_wrong_passes_from_wrong_fails():
    import judge_check as j
    ref = {"t": {"R1": [0, "state"], "R2": [1, "record"], "R3": [0, "record", "unsure"]}}
    r = j.against(ref, {("t", "R1"): True, ("t", "R2"): False, ("t", "R3"): True})
    assert r["all"] == {"items": 3, "agree": 0, "wrongly_passed": 2, "wrongly_failed": 1, "passed_by_judge": 2}
    assert r["state_only"]["wrongly_passed"] == 1 == r["without_unsure"]["wrongly_passed"]
