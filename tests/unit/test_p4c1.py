"""P4-C1: contention predictors, contention-gated scheduling, invariants, leakage and trace reproducibility."""
import copy
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


D = _load("p4c1_design_t", ROOT / "experiments/p4c1/design.py")
PE = _load("p4c1_pe_t", ROOT / "experiments/p4c1/predict_eval.py")
A = _load("p4c1_an_t", ROOT / "experiments/p4c1/analyze.py")


def reqs(workload="HS", seed=1, n=None):
    tr = D.make_trace(workload, seed)
    if n:
        tr["requests"] = tr["requests"][:n]
    return tr, D.sim_requests(tr, tok_seed=seed)


def test_traces_deterministic_and_identical_across_policies():
    for wl in D.WORKLOADS:
        assert D.make_trace(wl, 5) == D.make_trace(wl, 5)
        assert D.make_trace(wl, 5) != D.make_trace(wl, 6)
        assert len(D.make_trace(wl, 5)["requests"]) == D.WORKLOADS[wl]["n"]
    tr = D.make_trace("HS", 3)
    a = [(d["rid"], d["arr"]) for d in sorted(D.simulate(tr, "FIFO", 3), key=lambda d: d["rid"])]
    b = [(d["rid"], d["arr"]) for d in sorted(D.simulate(tr, "CG", 3), key=lambda d: d["rid"])]
    assert a == b                                   # same requests at the same arrival offsets for every policy


def test_p4c_policies_unchanged():
    tr, rq = reqs("HS", 2, 12)
    for p in ("FIFO", "RR", "CA"):
        st0, st1 = D.C0.SchedState(p, 6), D.SchedState(p, 6)
        e0, e1 = D.estimator(), D.estimator()
        q0, q1 = list(rq[:5]), list(rq[:5])
        for _ in range(5):
            a, _ = D.C0.choose(q0, 30.0, st0, e0)
            b, _ = D.choose(q1, 30.0, st1, e1)
            assert a.rid == b.rid
            q0.remove(a); q1.remove(b); e0.observe_keys(a.keys); e1.observe_keys(b.keys)


def test_static_gate_threshold():
    _, rq = reqs("LS", 1)
    h = D.History()
    assert D.predict("static", rq[:8], D.estimator(), h, 0.0)["flag"] is False        # 4 x 4K fits
    _, rq = reqs("HS", 1)
    h = D.History()
    assert D.predict("static", rq[:6], D.estimator(), h, 0.0)["flag"] is True         # 6 x 8K does not


def test_queue_gate_needs_residency_loss_not_just_a_queue():
    _, rq = reqs("LS", 1)
    est = D.estimator()
    for q in rq[:6]:
        est.observe_keys(q.keys)
    g = D.predict("queue", rq[6:12], est, D.History(), 0.0)
    assert len(rq[6:12]) >= 2 and g["flag"] is False     # non-empty queue, nothing would be evicted


def test_queue_gate_fires_when_fifo_evicts_a_queued_resident_prefix():
    _, rq = reqs("HS", 1)
    by_sid = {}
    for q in rq:
        by_sid.setdefault(q.sid, []).append(q)
    est = D.estimator()
    for s in range(4):                                   # sessions 0-3 resident (4 x 434 MiB fits 1,792)
        est.observe_keys(by_sid[s][0].keys)
    queue = [by_sid[4][0], by_sid[5][0], by_sid[0][1]]    # two misses ahead of a resident revisit
    queue[0].arr, queue[1].arr, queue[2].arr = 1.0, 1.1, 1.2
    assert est.predict_keys(queue[2].keys) > 0
    g = D.predict("queue", queue, est, D.History(), 2.0)
    assert g["flag"] is True and g["queued_loss_tokens"] > 0


def test_no_future_leakage_and_estimator_not_mutated():
    tr, rq = reqs("HS", 4)
    est = D.estimator()
    for q in rq[:3]:
        est.observe_keys(q.keys)
    snap = copy.deepcopy(est.lru)
    st = D.SchedState("CG", 6)
    queue = rq[3:7]
    pick1, info1 = D.choose(list(queue), 50.0, st, est)
    assert est.lru == snap                               # prediction works on a copy
    st2 = D.SchedState("CG", 6)
    pick2, info2 = D.choose(list(queue), 50.0, st2, copy.deepcopy(est))   # later arrivals are not inputs at all
    assert pick1.rid == pick2.rid and info1["gate"]["flag"] == info2["gate"]["flag"]
    assert pick1 in queue


def test_cg_equals_fifo_when_gate_off():
    for seed in range(1, 6):
        tr = D.make_trace("LS", seed)
        f = [d["rid"] for d in D.simulate(tr, "FIFO", seed)]
        g = D.simulate(tr, "CG", seed)
        assert [d["rid"] for d in g] == f
        assert not any(d["gate"] for d in g)


def test_cg_waiting_override_and_bypass_bound():
    _, rq = reqs("HS", 1)
    st = D.SchedState("CG", 6)
    est = D.estimator()
    old = D.Req(999, 5, 0.0, 8192, 0, rq[0].n_tokens, rq[0].keys)
    pick, info = D.choose([old] + rq[1:3], D.W_MAX_S + 0.1, st, est)
    assert pick.rid == 999 and info["reason"] == "override_wait"
    st = D.SchedState("CG", 6)
    st.bypass[rq[0].rid] = D.B_MAX
    q = [rq[0], rq[1]]
    pick, info = D.choose(q, 1.0, st, est)
    assert pick.rid == rq[0].rid and info["reason"] in ("override_bypass", "override_wait")


@pytest.mark.parametrize("wl", ["HS", "NZ", "MN", "HO"])
def test_simulated_invariants(wl):
    for seed in range(1, 8):
        tr = D.make_trace(wl, seed)
        for p in D.POLICIES:
            done = D.simulate(tr, p, seed)
            last = {}
            for d in sorted(done, key=lambda d: d["dispatch"]):
                q = tr["requests"][d["rid"]]
                assert q["turn"] > last.get(q["sid"], -1)    # per-session FIFO
                last[q["sid"]] = q["turn"]
                assert d["dispatch"] >= d["arr"] - 1e-9       # never dispatched before arrival
            if p == "FIFO":
                assert not any(d["differs"] for d in done)


def test_starvation_bounded_in_simulation():
    for seed in range(1, 11):
        tr = D.make_trace("HS", seed)
        f = {d["rid"]: d["wait"] for d in D.simulate(tr, "FIFO", seed)}
        g = D.simulate(tr, "CG", seed)
        assert sum(1 for d in g if d["wait"] - f[d["rid"]] > D.W_MAX_S + 20) == 0


def test_eval_plan_frozen():
    plan = D.eval_plan()
    assert sorted(plan) == [1, 2, 3, 4, 5]
    seen = [(x["workload"], x["seed"]) for v in plan.values() for x in v]
    assert len(seen) == len(set(seen)) == sum(len(v) for v in D.EVAL_SEEDS.values())
    for o in D.ORDERS:
        assert sorted(o) == sorted(D.POLICIES)
    for pos in range(4):                                  # Latin square
        assert sorted(o[pos] for o in D.ORDERS) == sorted(D.POLICIES)
    assert all(s >= 9000 for v in D.EVAL_SEEDS.values() for s in v)    # dev seeds are 1-20


def test_labels_use_server_counts_only():
    r = {"revisit": True, "rt_cached": 7936, "expected_reusable": 7936}
    assert PE.is_event(r) is False
    assert PE.is_event({**r, "rt_cached": 0}) is True
    assert PE.is_event({**r, "rt_cached": None}) is None
    assert PE.is_event({"revisit": False, "rt_cached": 0, "expected_reusable": 0}) is False


def test_confusion_and_spearman():
    recs = [{"k": True, "Y": True}, {"k": True, "Y": False}, {"k": False, "Y": True}, {"k": False, "Y": False}]
    c = PE.confusion(recs, "k", "Y")
    assert c["precision"] == 0.5 and c["recall"] == 0.5 and c["fpr"] == 0.5
    assert A.spearman([1, 2, 3], [3, 2, 1]) == pytest.approx(-1.0)


def test_code_hash_stable():
    assert D.code_hash() == D.code_hash() and len(D.code_hash()) == 16
