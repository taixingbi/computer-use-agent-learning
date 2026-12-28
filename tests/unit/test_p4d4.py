"""P4-D4 pure-Python pieces: W1 reproduces the P4-D3 frozen trace, the W2 ladder, the schedule, and the gate /
selection logic of analyze_limit on synthetic runs (no MLX needed)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "experiments", "p4d4"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "experiments", "p4d3"))

import wl  # noqa: E402
import wl4  # noqa: E402
import analyze_limit as AL  # noqa: E402


def test_w1_is_p4d3_trace():
    for seed in (41, 61, 71):
        assert wl4.make_trace(seed, 300, "W1")["reqs"] == wl.make_trace(seed, 300, 1.9)["reqs"]


def test_w2_ladder_lower_intensity():
    w1 = wl4.make_trace(71, 300, "W1")["reqs"]
    prev = None
    for rung in wl4.W2_LADDER:
        r = wl4.make_trace(71, 300, rung)["reqs"]
        lens = {x["n_pre"] for x in r if x["kind"] == "new"}
        assert len(lens) <= 2
        assert len(r) < len(w1)
        assert sum(x["kind"] == "recompute" for x in r) <= sum(x["kind"] == "recompute" for x in w1)
        if prev is not None:
            assert max(lens) <= prev
        prev = max(lens)


def test_schedule():
    for seed in (61, 71, 72, 73):
        p, T = wl4.make_schedule(seed)
        assert T == 300
        segs = [a for (_, k, a) in p if k == "seg"]
        assert sorted(segs[2:-1]) == ["burst", "cpu", "mod", "sust"]
        ts = [t for (t, _, _) in p]
        assert ts == sorted(ts)
        mem = [a for (_, k, a) in p if k == "mem"]
        assert mem[-1][0] == 0 and max(m[0] for m in mem) == 2048


def _run(w, c, trip=False, hr=6000.0, swap=0.0, ttft=1.0, n=60, cache=200.0):
    recs = [{"i": i, "t_arr": 5.0 * i, "seg": ("mod" if i % 2 else "neg_infer"), "ttft": ttft, "n_tokens": 100,
             "service_s": 0.5, "wait": 0.1, "toks": [1, 2], "kind": "turn", "cache_before_mb": cache, "cache_after_mb": cache}
            for i in range(n)]
    S = [{"swap_mb": 100.0, "pressure": 1, "headroom_mb": hr, "mx_cache_mb": cache, "mx_active_mb": 6500.0, "fp_mb": 8000.0,
          "seg": "mod", "co_target_mb": 1536.0, "co_held_mb": 1500.0}] * 10 + \
        [{"swap_mb": 100.0 + swap, "pressure": 1, "headroom_mb": hr, "mx_cache_mb": cache, "mx_active_mb": 6500.0,
          "fp_mb": 8000.0, "seg": "neg_infer"}]
    return {"workload": w, "config": c, "abort": ({"el": 30, "seg": "neg_infer"} if trip else None), "records": recs,
            "samples": S, "n_requests": n, "wall_s": 300, "cpu_s": 1, "tracker": {}, "fpchecks": [{"ok": True}],
            "gpu": [], "mx_peak_mb": 8000}


def _data(default_trip=True):
    data = {}
    for s in (71, 72, 73):
        runs = [_run("W1", "default", trip=default_trip, hr=3900.0, cache=5000.0)]
        runs += [_run("W1", c) for c in AL.LIMITS] + [_run("W2r2", c) for c in AL.CFGS]
        o = {"runs": runs, "weights_fp_checks": [{"ok": True}]}
        data[s] = {"o": o, "r": {(r["workload"], r["config"]): r for r in runs},
                   "m": {(r["workload"], r["config"]): AL.run_metrics(r) for r in runs}}
    return data


def test_gates_and_selection_pass():
    data = _data()
    G = {c: AL.gates(data, c, "W2r2") for c in AL.LIMITS}
    for c in AL.LIMITS:
        assert G[c]["M1"]["pass"] and G[c]["M2"]["pass"] and G[c]["M3"]["pass"]
        assert G[c]["L1"]["pass"] and G[c]["T1"]["pass"]
    E1 = {c: {"E1a": True, "E1b": True} for c in AL.LIMITS}
    d = AL.decide(G, True, E1, restores=8)
    assert d["selected"] == "C2048" and d["overall"] == "GO"


def test_no_default_trip_needs_headroom_gain():
    data = _data(default_trip=False)
    G = {c: AL.gates(data, c, "W2r2") for c in AL.LIMITS}
    assert all(G[c]["M1"]["pass"] for c in AL.LIMITS)          # gain 2100 MB >= 1024
    for s in data:
        data[s]["m"][("W1", "default")]["headroom_min_mb"] = 5900.0
    G = {c: AL.gates(data, c, "W2r2") for c in AL.LIMITS}
    assert not any(G[c]["M1"]["pass"] for c in AL.LIMITS)
    d = AL.decide(G, True, {c: {"E1a": True, "E1b": True} for c in AL.LIMITS}, restores=8)
    assert d["stability"] == "NO-GO" and d["selected"] is None and d["overall"] == "NO-GO"


def test_latency_regression_blocks_selection():
    data = _data()
    for s in data:
        data[s]["r"][("W2r2", "C2048")] = _run("W2r2", "C2048", ttft=1.5)
    G = {c: AL.gates(data, c, "W2r2") for c in AL.LIMITS}
    assert not G["C2048"]["L1"]["pass"]
    d = AL.decide(G, True, {c: {"E1a": True, "E1b": True} for c in AL.LIMITS}, restores=8)
    assert d["selected"] == "C1024"


def test_e1_overshoot_rule():
    m = AL.run_metrics(_run("W1", "C256", cache=256.0 + 1152.0 + 1))
    assert m["E1a"] is False
    m = AL.run_metrics(_run("W1", "C256", cache=300.0))
    assert m["E1a"] is True and m["E1b_share"] == 1.0
