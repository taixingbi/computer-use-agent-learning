"""P4-B-V design and analysis helpers (synthetic data only)."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


D = _load("p4bv_design_t", ROOT / "experiments/p4bv/design.py")
AN = _load("p4bv_an_t", ROOT / "experiments/p4bv/analyze.py")
from adaptive_memory.runtime.cache_state import key_hex  # noqa: E402


def test_models_fixed():
    assert D.MODELS["A"]["budget_mib"] == 1600.0 and D.MODELS["B"]["budget_mib"] == 1792.0
    assert {k: v for k, v in D.MODELS["A"].items() if k != "budget_mib"} == {k: v for k, v in D.MODELS["B"].items() if k != "budget_mib"}


def test_plan_deterministic_within_budget_and_matches_frozen_file():
    pl = D.plan()
    assert pl == D.plan() and len(pl) == D.N_SESSIONS
    assert all(sum(x["est_s"] for x in s) <= D.SESSION_BUDGET_S for s in pl)
    frozen = json.loads((ROOT / "results/p4bv/frozen_predictions.json").read_text())
    assert frozen["plan"] == json.loads(json.dumps(pl))
    assert frozen["estimator_code_sha256_16"] == D.code_hash()
    runs = [(x["tag"], x["rep"]) for s in pl for x in s if "ISO" not in x["tag"]]
    assert len(runs) == len(set(runs)) == sum(D.reps(c) for c in D.GRID + D.BOUNDARY)


def test_zipf_orders_fresh_and_rr_fixed():
    old = _load("p4b_feas_t", ROOT / "experiments/p4b/feasibility.py").pattern("ZIPF", 8)
    assert D.seq(8, "ZIPF", 1) != old and D.seq(8, "ZIPF", 1) != D.seq(8, "ZIPF", 2)
    assert D.seq(4, "RR", 1) == [0, 1, 2, 3] * 4


def test_band():
    assert AN.band(1.0) == "resident" and AN.band(0.95) == "resident" and AN.band(0.93) == "between"
    assert AN.band(0.90) == "lost" and AN.band(None) is None


def test_replay_restarts_after_each_reset():
    ids = list(range(1000, 1000 + 4101))
    r = lambda t: {"wall_start": t, "ck": key_hex(ids), "kind": "session"}
    rows = [r(1.0), r(2.0), r(11.0), r(12.0)]
    ph = [{"phase": "RESET", "kind": "end", "t": 10.0}]
    AN.segment_and_replay(rows, ph)
    assert [x["seg"] for x in rows] == [0, 0, 1, 1]
    assert rows[0]["pred_A"] == 0 and rows[1]["pred_A"] > 0          # cached within a segment
    assert rows[2]["pred_A"] == 0 and rows[2]["pred_B"] == 0         # empty again after the reset


def test_ratio_ci_and_within():
    v, ci = AN.ratio_ci([1.2] * 6, [1.0] * 6)
    assert abs(v - 1.2) < 1e-9 and ci[0] == ci[1]
    assert AN.within([0.97, 1.03]) and not AN.within([0.94, 1.0]) and not AN.within(None)


def test_acc_chunk_level():
    rr = [{"rt_cached": 3840, "pred_A": 0, "pred_B": 3840}, {"rt_cached": 3845, "pred_A": 3840, "pred_B": 3840}]
    assert AN.acc(rr, "A") == 0.5 and AN.acc(rr, "B") == 1.0
