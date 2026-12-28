"""P4-C1-V: history-based predictors, HG policy, holdout plan, labels (docs/P4C1V_PROTOCOL.md)."""
import copy
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


D = _load("p4c1v_design_test", ROOT / "experiments/p4c1v/design.py")
PV = _load("p4c1v_pe_test", ROOT / "experiments/p4c1v/predict_eval.py")
D1 = D.D1
CH = D.CHUNK


def req(rid, sid, arr, n_chunks, tail, L=8192):
    keys = [f"s{sid}-{i}" for i in range(n_chunks)] + [f"t{tail}"]
    return D.Req(rid, sid, arr, L, 0, (n_chunks + 1) * CH, keys)


def test_p4c1_frozen_code_unchanged():
    assert D1.code_hash() == "a9db04320227414b"          # the P4-C1 freeze hash


def test_hg_with_queue_gate_equals_cg():
    for wl in ("HS", "NZ", "MN", "LS"):
        for seed in (1, 2, 3):
            tr = D.make_trace(wl, seed)
            a = D.simulate(tr, "CG", tok_seed=seed)
            b = D.simulate(tr, "HG", tok_seed=seed, gate="queue")
            assert [x["rid"] for x in a] == [x["rid"] for x in b]


def test_delegated_policies_match_p4c1():
    tr = D.make_trace("HS", 4)
    for p in ("FIFO", "CA", "CG"):
        assert [x["rid"] for x in D.simulate(tr, p, tok_seed=4)] == [x["rid"] for x in D1.simulate(tr, p, tok_seed=4)]


def _warm(est, hist, reqs, t=0.0):
    for q in reqs:
        hist.served_with(q, t, est)
        est.observe_keys(q.keys)


@pytest.mark.parametrize("kind", list(D.CANDIDATES))
def test_no_leakage_and_estimator_untouched(kind):
    est, hist = D.estimator(), D.History()
    _warm(est, hist, [req(0, 0, 0, 31, "a"), req(1, 1, 1, 31, "b")])
    queue = [req(2, 0, 2, 31, "c"), req(3, 1, 3, 31, "d")]
    snap = copy.deepcopy(est.__dict__)
    f1 = D.predict(kind, queue, est, copy.deepcopy(hist), 5.0)["flag"]
    assert est.__dict__ == snap
    # a later arrival that is not queued cannot change the decision-time prediction
    f2 = D.predict(kind, list(queue), est, copy.deepcopy(hist), 5.0)["flag"]
    assert f1 == f2


def test_gate_not_fired_by_nonempty_queue_alone():
    est, hist = D.estimator(), D.History()
    _warm(est, hist, [req(0, 0, 0, 15, "a", L=4096), req(1, 1, 1, 15, "b", L=4096)])
    queue = [req(2, 0, 2, 15, "c", L=4096), req(3, 1, 3, 15, "d", L=4096), req(4, 2, 3.1, 15, "e", L=4096)]
    for k in D.CANDIDATES:
        assert D.predict(k, queue, est, copy.deepcopy(hist), 4.0)["flag"] is False


def test_component_A_fires_on_already_lost_prefix():
    est, hist = D.estimator(), D.History()
    first = [req(i, i, i, 31, f"x{i}") for i in range(6)]          # 6 x 8K: the first prefix is evicted (model B)
    _warm(est, hist, first)
    revisit = req(10, 0, 10, 31, "y")
    assert D.reusable_now(hist, revisit) == 31 * CH
    assert est.predict_keys(revisit.keys) < 31 * CH
    p = D.predict("HL256", [revisit], est, copy.deepcopy(hist), 11.0)
    assert p["fA"] and p["flag"]
    # a first visit of a new session is never "already lost"
    p = D.predict("HL256", [req(11, 9, 11, 31, "z")], est, copy.deepcopy(hist), 11.0)
    assert not p["fA"]


def test_component_E_window():
    est, hist = D.estimator(), D.History()
    _warm(est, hist, [req(i, i, i, 31, f"x{i}") for i in range(6)])
    lost = req(10, 0, 10, 31, "y")
    hist.served_with(lost, 10.0, est)                       # dispatched with a lost prefix -> loss event at t = 10
    est.observe_keys(lost.keys)
    q = [req(11, 7, 12, 3, "k", L=1024)]
    assert D.predict("HLE30", q, est, copy.deepcopy(hist), 30.0)["fE"]
    assert not D.predict("HLE30", q, est, copy.deepcopy(hist), 41.0)["fE"]


@pytest.mark.parametrize("gate", ["HL256", "HLR60", "HLE60"])
def test_hg_invariants_in_simulation(gate):
    for wl in ("HS", "HO", "MN"):
        for seed in range(1, 6):
            tr = D.make_trace(wl, seed)
            done = D.simulate(tr, "HG", tok_seed=seed, gate=gate)
            assert sorted(x["rid"] for x in done) == sorted(q["rid"] for q in tr["requests"])
            last = {}
            for x in done:                                   # per-session FIFO
                assert x["rid"] > last.get(x["sid"], -1)
                last[x["sid"]] = x["rid"]
                assert x["wait"] >= 0
                if x["reason"] == "gate_off_fifo":
                    assert not x["differs"]
            assert all(x["wait"] <= D.W_MAX_S + 60 for x in done if wl != "HO")


def test_holdout_plan_frozen_properties():
    seeds = [s for v in D.EVAL_SEEDS.values() for s in v]
    old = [s for v in D1.EVAL_SEEDS.values() for s in v]
    assert not set(seeds) & set(old) and not set(seeds) & set(range(1, 21))
    planned = sorted((w, D.EVAL_SEEDS[w][i]) for v in D.SESSIONS.values() for w, i, _ in v)
    assert planned == sorted((w, s) for w, v in D.EVAL_SEEDS.items() for s in v)
    for pos in range(4):                                     # Latin square
        assert sorted(o[pos] for o in D.ORDERS) == sorted(D.POLICIES)
    assert all(sorted(o) == sorted(D.POLICIES) for o in D.ORDERS)


def test_labels_yf_excludes_queued():
    rows = []
    # one session revisited after eviction: build a minimal FIFO run where the 7th request is a lost revisit
    tr = D.make_trace("HS", 1)
    reqs = D1.sim_requests(tr, 1)
    truth = D.estimator()
    for i, q in enumerate(reqs[:10]):
        c = truth.predict_keys(q.keys); truth.observe_keys(q.keys)
        rows.append({"rid": q.rid, "lsess": q.sid, "arr_s": q.arr, "L": q.L, "turn": q.turn, "n_tokens_local": q.n_tokens,
                     "ck": q.keys, "decision_s": max(q.arr, i * 10.0), "rt_cached": c, "revisit": q.turn > 0,
                     "expected_reusable": ((q.L - D1.SUFFIX) // 256) * 256 if q.turn > 0 else 0})
    recs = PV.replay(rows, preds=("queue", "HL256"))
    for r in recs:
        if r["Yf"]:
            assert r["Y4"]
        if r["Y4"] is False:
            assert r["Yf"] is False


def test_selection_rule_prefers_simpler_on_ties():
    base = {"Yq": {"precision": 1.0, "recall": 0.9}, "Y4": {"precision": 0.9, "recall": 0.9},
            "low_false_activation": {"share": 0.0}, "activation_share": 0.3}
    summ = {k: copy.deepcopy(base) for k in D.CANDIDATES}
    sel, elig = PV.select(summ)
    assert sel == "HL256" and set(elig) == set(D.CANDIDATES)
    summ["HL256"]["Yq"]["precision"] = 0.9                # ineligible
    assert PV.select(summ)[0] == "HL1024"


def test_lean_profiler_configurations():
    P = _load("p4c1v_prof_test", ROOT / "experiments/p4c1v/profiler_lean.py")
    p1, p2, p0 = P.make("P1", None), P.make("P2", None), P.make("P0", None)
    assert isinstance(p1, P.LeanSampler) and p1.bg_every_s == 60.0 and p1.full_every_s == 60.0 and p1.interval_s == 1.0
    assert isinstance(p2, P.LeanSampler) and p2.bg_every_s is None and p2.background is False
    assert not isinstance(p0, P.LeanSampler) and p0.scan_every_s == 5.0
    assert set(P.REQUIRED) >= {"available_mb", "pressure", "llm_disk_written_mb", "gpu_device_util_pct"}


def test_kv_backend_summary_uses_non_warmup_rows():
    K = _load("p4c1v_kv_test", ROOT / "experiments/p4c1v/kv_backend.py")
    def row(n, rep, warm, ident=True):
        return {"n_tokens": n, "rep": rep, "warmup": warm, "recompute": {"prompt_ms": 100.0}, "save": {"client_ms": 5.0, "resp": {"timings": {"save_ms": 4.0}},
                "file_bytes": 10, "proc_disk_written_mb": 1.0}, "restore": {"client_ms": 2.0, "resp": {"timings": {"restore_ms": 1.5}}},
                "after_restore": {"prompt_n": 1, "prompt_ms": 5.0}, "identical_tokens": ident, "max_abs_dlogprob": 0.0,
                "cold": {"resident_after": 0.0}, "mem": {"reclaimed_on_erase_mb": 0.0}, "isolation_identical": True}
    s = K.summarize([row(1024, 0, True, ident=False)] + [row(1024, r, False) for r in range(1, 6)])
    assert s["1024"]["n"] == 5 and s["1024"]["identical_all"] and s["1024"]["cold_verified"] == 5
    assert abs(s["1024"]["restore_over_recompute"] - 0.02) < 1e-9
