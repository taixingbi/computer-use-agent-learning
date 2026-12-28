"""P4-C: trace generator, policies and plan (pure code, no LM Studio)."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


D = _load("p4c_design_test", ROOT / "experiments/p4c/design.py")


def R(rid, sid, arr, n=8197, keys=None):
    return D.Req(rid, sid, arr, 8192, 0, n, keys or [f"{sid}-{i}" for i in range(31)])


class FakeEst:
    def __init__(self, resident):
        self.resident = resident

    def predict_keys(self, keys):
        return 7936 if keys and keys[0].split("-")[0] in self.resident else 0


def test_traces_deterministic_and_independent_of_policy():
    a, b = D.make_trace("HC8C", 9001), D.make_trace("HC8C", 9001)
    assert a == b
    assert [q["sid"] for q in a["requests"][:7]] == [0, 1, 2, 3, 4, 5, 0]
    arr = [q["arr"] for q in a["requests"]]
    assert arr == sorted(arr) and arr[0] == 0.0
    assert len(a["requests"]) == 24
    z = D.make_trace("NC8Z", 9201)
    assert all(0 <= q["sid"] < 5 for q in z["requests"])


def test_eval_seeds_disjoint_from_dev_and_plan_complete():
    seeds = [s for v in D.EVAL_SEEDS.values() for s in v]
    assert len(seeds) == len(set(seeds)) and min(seeds) > 20
    plan = D.eval_plan()
    hc = [x for v in plan.values() for x in v if x["workload"] == "HC8C"]
    assert len(hc) == 6 and len({tuple(x["order"]) for x in hc}) == 6        # all six policy orders
    for w in ("LC4", "NC8Z", "MIXC"):
        o = [x["order"] for v in plan.values() for x in v if x["workload"] == w]
        assert len(o) == 2 and o[1] == o[0][::-1]                              # mirrored orders


def test_fifo_picks_oldest():
    st = D.SchedState("FIFO", 3)
    q = [R(0, 0, 0.0), R(1, 1, 1.0), R(2, 2, 2.0)]
    pick, info = D.choose(q, 5.0, st, FakeEst({"1"}))
    assert pick.rid == 0 and not info["differs_from_fifo"] and not info["override"]


def test_ca_prefers_predicted_hit_and_logs_difference():
    st = D.SchedState("CA", 3)
    q = [R(0, 0, 0.0), R(1, 1, 1.0), R(2, 2, 2.0)]
    pick, info = D.choose(q, 5.0, st, FakeEst({"2"}))
    assert pick.rid == 2 and info["differs_from_fifo"] and info["pred_cached"] == 7936


def test_ca_respects_session_order():
    st = D.SchedState("CA", 2)
    # session 1's second request must not overtake its first even if the estimator would favour it
    q = [R(0, 0, 0.0), R(1, 1, 1.0), R(2, 1, 2.0, keys=["0-x"])]
    pick, info = D.choose(q, 3.0, st, FakeEst({"0"}))
    assert pick.rid == 0 and info["n_heads"] == 2


def test_override_serves_oldest_late_request():
    for pol in ("CA", "RR"):
        st = D.SchedState(pol, 3)
        q = [R(0, 0, 0.0), R(1, 1, 1.0), R(2, 2, 25.0)]
        pick, info = D.choose(q, D.W_MAX_S + 1.5, st, FakeEst({"2"}))
        assert pick.rid == 0 and info["override"]


def test_rr_cycles_sessions():
    st = D.SchedState("RR", 3)
    st.last_sid = 0
    q = [R(0, 0, 0.0), R(1, 2, 0.5), R(2, 1, 1.0)]
    pick, _ = D.choose(q, 2.0, st, None)
    assert pick.sid == 1 and st.last_sid == 1


def test_simulator_no_dispatch_before_arrival():
    tr = D.make_trace("MIXC", 3)
    for p in D.POLICIES:
        done = D.simulate(tr, p, tok_seed=3)
        assert len(done) == 24 and all(d["dispatch"] >= d["arr"] - 1e-9 for d in done)
        # per-session order preserved
        for s in {d["sid"] for d in done}:
            rids = [d["rid"] for d in sorted(done, key=lambda d: d["dispatch"]) if d["sid"] == s]
            assert rids == sorted(rids)


def test_code_hash_stable():
    assert D.code_hash() == D.code_hash() and len(D.code_hash()) == 16
