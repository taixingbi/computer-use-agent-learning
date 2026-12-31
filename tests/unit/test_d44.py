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
