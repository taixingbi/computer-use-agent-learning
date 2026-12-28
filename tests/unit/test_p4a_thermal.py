"""Unit tests for the thermal-soak runner helpers and analysis (docs/P4A_THERMAL_PROTOCOL.md); synthetic rows only."""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "p4a"))
import analyze_thermal as T  # noqa: E402


def _schedule(order, k):
    out, b = [], 0
    for s, c in enumerate(order):
        for _ in range(k):
            out.append((b, s, c)); b += 1
    return out


def _rows(drift_per_min=0.0, b_effect=1.0, first=1.0, gap_recovery=None):
    """Synthetic probes on the protocol schedule: 6 per block, 50 s of work per block, gaps 10/60 s."""
    rows, t, act = [], 0.0, 0.0
    for b, s, c in _schedule("ABBABAAB", 3):
        t += 10 if c == "A" else 60
        for pos in range(1, 7):
            pk = 0.5 * math.exp(drift_per_min * t / 60) * (b_effect if c == "B" else 1.0)
            if pos == 1:
                pk *= first
            if pos == 2 and gap_recovery and b > 0:
                pk *= gap_recovery[c]
            rows.append({"block": b, "seg": s, "cond": c, "pos": pos, "pk": pk, "elapsed_s": t, "cum_active_s": act})
            t += 8; act += 5
    return rows


def test_decide():
    assert T.decide(1.10, [1.02, 1.2], "increase") == "present"
    assert T.decide(1.01, [0.97, 1.04], "increase") == "absent"
    assert T.decide(1.04, [1.01, 1.08], "increase") == "inconclusive"
    assert T.decide(0.90, [0.85, 0.97], "decrease") == "present"
    assert T.decide(0.99, [0.96, 1.02], "decrease") == "absent"
    assert T.decide(None, None, "increase") == "insufficient data"


def test_m1_recovers_drift_and_condition():
    rows = [r for r in _rows(drift_per_min=0.01, b_effect=0.9) if r["pos"] >= 2]
    D1, D2, r2, _ = T.m1(rows)
    assert abs(D1 - math.exp(0.3)) < 1e-6 and abs(D2 - 0.9) < 1e-6 and r2 > 0.99


def test_first_of_block_and_recovery():
    rows = _rows(first=1.2, gap_recovery={"A": 1.0, "B": 0.9})
    assert abs(T.first_F(rows) - 1.2) < 0.02
    G = T.recovery_G(rows)
    assert abs(G - 0.9) < 1e-6
    rec = T.recovery(rows)
    assert len(rec) == 23 and all(b > 0 for b in rec)
    ci = T.boot_block_values(rec, T.G_stat, strata=True, nb=500)
    assert ci[0] <= G <= ci[1]


def test_cluster_boot_ci_contains_estimate():
    import random
    rng = random.Random(3)
    rows = [dict(r, pk=r["pk"] * math.exp(rng.gauss(0, 0.03))) for r in _rows(drift_per_min=0.01) if r["pos"] >= 2]
    D1 = T.m1(rows)[0]
    ci = T.cluster_boot(rows, lambda s: T.m1(s)[0], nb=300)
    assert ci[0] <= D1 <= ci[1]
    assert T.decide(D1, ci, "increase") == "present"


def test_runner_schedule_and_clock():
    import importlib.util
    spec = importlib.util.spec_from_file_location("p4a_thermal_soak", ROOT / "experiments" / "p4a" / "thermal_soak.py")
    TS = importlib.util.module_from_spec(spec); spec.loader.exec_module(TS)
    sch = TS.schedule("ABBABAAB", 3)
    assert len(sch) == 24 and sum(c == "A" for *_, c in sch) == 12
    assert [c for _, s, c in sch][::3] == list("ABBABAAB")
    clk = TS.Clock()
    t = clk.before(100.0); assert t == {"elapsed_s": 0.0, "cum_active_s": 0.0, "since_prev_s": None}
    clk.after(100.0, 103.0)
    t = clk.before(113.0); assert t["elapsed_s"] == 13.0 and t["cum_active_s"] == 3.0 and t["since_prev_s"] == 10.0
