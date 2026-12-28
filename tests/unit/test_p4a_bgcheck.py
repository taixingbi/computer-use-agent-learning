"""Unit tests for the background-check analysis (docs/P4A_BGCHECK_PROTOCOL.md section 4); synthetic rows only."""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "p4a"))
import analyze_bg as BG  # noqa: E402


def _rows(ratio_by_user, n=6):
    rows = []
    for u, rr in ratio_by_user.items():
        for qi in range(n):
            base = 2.0 + 0.1 * qi
            rows.append({"user": u, "qi": qi, "qid": "MD1", "cond": "A", "block_pos": 1 + (qi >= n // 2) * 3, "x": base})
            rows.append({"user": u, "qi": qi, "qid": "MD1", "cond": "B", "block_pos": 2 + (qi >= n // 2), "x": base * rr})
    return rows


def test_pairs_by_position_not_repeated_qid():
    bu = BG.paired(_rows({"k-04": 1.1}), "x")
    assert len(bu["k-04"]) == 6
    assert all(abs(x - math.log(1.1)) < 1e-9 for x in bu["k-04"])


def test_decision_rules():
    assert BG.decide(BG.ratio_block(_rows({u: 1.10 for u in "abcd"}), "x")) == "effect present (dev)"
    assert BG.decide(BG.ratio_block(_rows({u: 1.00 for u in "abcd"}), "x")) == "no practical effect"
    # large mean effect but one user below 1 -> not "present"
    assert BG.decide(BG.ratio_block(_rows({"a": 1.3, "b": 1.3, "c": 1.3, "d": 0.98}), "x")) == "inconclusive"


def test_ols_recovers_condition_effect():
    o = BG.ols(_rows({u: 1.2 for u in "abcd"}), "x")
    assert abs(o["cond_B"]["ratio"] - 1.2) < 1e-6
