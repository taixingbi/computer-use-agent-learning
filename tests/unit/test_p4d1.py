"""P4-D1 unit tests: budget rule, controller behaviour on the simulation store, gate logic (no model needed)."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "experiments", "p4d1"))

import ossignals as O  # noqa: E402
import controller as Ctl  # noqa: E402
import sim as S  # noqa: E402
import utility as U  # noqa: E402
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("p4d1_analyze_ablation", os.path.join(ROOT, "experiments", "p4d1", "analyze_ablation.py"))
AA = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(AA)

COSTM = {"recompute": {"a": -0.2271, "b": 0.0010997}, "restore": {"a": 0.03131, "b": 0.00001266},
         "write": {"a": 0.0503, "b": 0.0000197}}


# ------------------------------------------------------------------ budget rule (protocol 7.2)
def test_budget_rule_no_loss_is_full_budget():
    b, info = O.budget_rule(400.0, 9000.0, [9000.0] * 8, 1, 0.0, None)
    assert b == pytest.approx(400.0) and info["trigger"] is None


def test_budget_rule_external_drop_never_raises_budget():
    b, info = O.budget_rule(400.0, 9000.0, [7000.0] * 8, 1, 0.0, None)   # e.g. another app unloaded
    assert b == pytest.approx(400.0) and info["loss_mb"] == 0.0


def test_budget_rule_scales_with_conservative_loss_and_floors():
    b, info = O.budget_rule(400.0, 9000.0, [10000.0] * 8, 1, 0.0, None)
    assert b == pytest.approx(400.0 * (1 - 1000 / 2048))
    b, _ = O.budget_rule(400.0, 9000.0, [13000.0] * 8, 1, 0.0, None)
    assert b == pytest.approx(100.0)              # clamp at 0.25


def test_budget_rule_uncertainty_lowers_budget():
    noisy = [9000.0, 9200.0] * 4
    b, info = O.budget_rule(400.0, 9000.0, noisy, 1, 0.0, None)
    assert info["ext_hi"] > info["ext_mean"] and b < 400.0 * (1 - 100 / 2048)


def test_budget_rule_pressure_and_swap_triggers():
    assert O.budget_rule(400.0, 9000.0, [9000.0] * 8, 2, 0.0, None)[0] == pytest.approx(100.0)
    b, info = O.budget_rule(400.0, 9000.0, [9000.0] * 8, 1, 200.0, None)
    assert b == pytest.approx(100.0) and info["trigger"] == "swap"


def test_budget_rule_recovery_is_rate_limited_but_drops_are_immediate():
    b, _ = O.budget_rule(400.0, 9000.0, [9000.0] * 8, 1, 0.0, 100.0)
    assert b == pytest.approx(200.0)              # +0.25 * B_cfg per tick
    b, _ = O.budget_rule(400.0, 9000.0, [13000.0] * 8, 1, 0.0, 400.0)
    assert b == pytest.approx(100.0)


# ------------------------------------------------------------------ controller on the simulation store
def trace(reqs):
    return {"device": "t:0", "requests": [{"rid": i, "sid": s, "arr": a, "inp": 1024} for i, (s, a) in enumerate(reqs)]}


def run(policy, reqs, **opt):
    st = S.SimStore(COSTM)
    o = {"lam": 2.0, "theta": 1.0, "budget_mb": 128.0, "events": None, "inj_flip": 0.0, "inj_delete": 0.0, **opt}
    r = Ctl.Run(st, lambda d, s, t, n: [0] * n, trace(reqs), policy, COSTM, o)
    t = r.run()
    return r, S.summary(r, t, COSTM)


def test_lru_never_writes_and_evicts_over_budget():
    reqs = [(k % 4, 10.0 * k) for k in range(12)]
    r, s = run("LRU", reqs)
    assert s["bytes_written"] == 0 and s["evictions"] > 0
    assert all(m <= 128.0 + 1e-6 for _, m, _ in r.mem_trace)


def test_no_shedding_below_budget():
    reqs = [(0, 0.0), (1, 10.0), (0, 20.0)]
    r, s = run("PRR", reqs, budget_mb=10_000.0, oracle_arrivals={0: [0.0, 20.0], 1: [10.0]})
    assert s["evictions"] == 0 and s["offload_writes"] == 0


def test_reactive_offloads_and_recovery_handles_injected_damage():
    reqs = [(k % 5, 15.0 * k) for k in range(30)]
    r, s = run("REACT_REC", reqs, inj_flip=0.3, inj_delete=0.2)
    assert s["offload_writes"] > 0
    assert s["failed"] == 0 and s["tainted_outputs"] == 0


def test_without_recovery_injected_flip_taints():
    reqs = [(k % 5, 15.0 * k) for k in range(40)]
    _, s = run("REACT", reqs, inj_flip=1.0)
    assert s["tainted_outputs"] > 0


def test_resource_callable_lowers_budget_only_for_reactive_policies():
    reqs = [(k % 3, 10.0 * k) for k in range(9)]
    r, _ = run("PRR", reqs, budget_mb=10_000.0, resource=lambda: 1.0, oracle_arrivals={0: [0.0], 1: [10.0], 2: [20.0]})
    assert all(b == pytest.approx(1.0) for _, b in r.budget_trace)
    r, _ = run("PRED", reqs, budget_mb=10_000.0, resource=lambda: 1.0, oracle_arrivals={0: [0.0], 1: [10.0], 2: [20.0]})
    assert all(b == pytest.approx(10_000.0) for _, b in r.budget_trace)


def test_oracle_offloads_only_revisited_sessions():
    reqs = [(0, 0.0), (1, 5.0), (2, 10.0), (0, 100.0)]
    arr = {0: [0.0, 100.0], 1: [5.0], 2: [10.0]}
    r, s = run("PRR", reqs, budget_mb=60.0, oracle_arrivals=arr)
    assert {o["sid"] for o in r.offload_log} <= {0}
    assert s["unused_offload_writes"] == 0


def test_incremental_sim_store_writes_less_on_second_offload():
    st = S.SimStore(COSTM, incremental=True)
    st.extend("a", [0] * 1000)
    n1, _ = st.offload("a"); st.restore("a"); st.extend("a", [0] * 96)
    n2, _ = st.offload("a")
    assert 0 < n2 < 0.2 * n1


# ------------------------------------------------------------------ gate logic
def _out(rel, ci_hi, rec_hi, miss_c=10, miss_r=10, rev=100):
    lam = {}
    for l in ("0.5", "2.0", "8.0"):
        lam[l] = {"comparisons": {"COST_vs_REACT": {"rel": rel, "ci": [rel - 0.02, ci_hi]},
                                  "COST_vs_recency": {"rel": -0.01, "ci": [-0.02, rec_hi]}},
                  "aggregate": {"COST": {"missed_reuse": miss_c}, "REACT_R": {"missed_reuse": miss_r, "revisits": rev}}}
    return {"lambdas": lam}


def test_phase_b_gates():
    assert U.gates(_out(-0.05, -0.01, -0.001))["decision"] == "GO"
    assert U.gates(_out(-0.05, -0.01, 0.01))["decision"] == "CONDITIONAL GO"
    assert U.gates(_out(-0.01, 0.01, -0.001))["decision"] == "NO-GO"
    assert U.gates(_out(-0.05, -0.01, -0.001, miss_c=30))["decision"] == "NO-GO"


def test_jain_and_ideal():
    assert AA.jain([1, 1, 1]) == pytest.approx(1.0)
    assert AA.jain([1, 0, 0]) == pytest.approx(1 / 3)
    runs = [{"records": [{"kind": "cold_first", "service_s": 1.0, "first_tokens": 1000},
                         {"kind": "hit_keep", "service_s": 0.2}]}]
    f, info = AA.ideal_fn(runs)
    assert info["cold_s_per_token"] == pytest.approx(0.001) and f({"kind": "hit_restore"}) == pytest.approx(0.2)
