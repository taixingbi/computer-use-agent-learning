"""P4-D3 pure-Python pieces: frozen trace, schedule, analysis matching / gates (no MLX needed)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "experiments", "p4d3"))

import wl  # noqa: E402
import analyze_alloc as AA  # noqa: E402


def test_trace_content_independent_of_gap():
    a, b = wl.make_trace(41, 420, 1.0), wl.make_trace(41, 420, 2.0)
    n = len(b["reqs"])
    key = lambda r: (r["sid"], r["kind"], r["n_pre"], r["text_seed"], tuple(r["evict"]), r["retire"])  # noqa: E731
    assert [key(r) for r in a["reqs"][:n]] == [key(r) for r in b["reqs"]]
    assert len(a["reqs"]) > len(b["reqs"])


def test_trace_residency_bounds():
    t = wl.make_trace(42, 420, 1.0)
    resident = []
    for r in t["reqs"]:
        for v in r["evict"]:
            resident.remove(v)
        if r["kind"] == "new":
            assert r["sid"] not in resident
            resident.append(r["sid"])
        else:
            assert r["sid"] in resident
            resident.remove(r["sid"]); resident.append(r["sid"])
        if r["retire"]:
            resident.remove(r["sid"])
        assert len(resident) <= wl.R_MAX
    kinds = {r["kind"] for r in t["reqs"]}
    assert kinds == {"new", "turn", "recompute"}


def test_schedule_blocks_and_release():
    for seed in (41, 42, 43):
        p, T = wl.make_schedule(seed)
        segs = [a for (_, k, a) in p if k == "seg"]
        assert segs[:2] == ["warm", "neg_infer"] and segs[-1] == "neg_infer"
        assert sorted(segs[2:-1]) == sorted(["mod", "burst", "cpu", "high", "sust"])
        mem = [a[0] for (_, k, a) in p if k == "mem"]
        assert max(mem) == 3072 and mem[-1] == 0
        assert p[-1][1] == "end" and abs(p[-1][0] - T) < 1e-9


def _rec(i, t, ttft, seg="neg_infer", toks=(1, 2)):
    return {"i": i, "t_arr": t, "ttft": ttft, "seg": seg, "toks": list(toks), "n_tokens": 100, "service_s": ttft}


def test_matched_and_ratio_ci():
    A = {"records": [_rec(i, i * 1.0, 1.0) for i in range(120)]}
    B = {"records": [_rec(i, i * 1.0, 1.2) for i in range(100)]}
    pr = AA.matched(A, B, AA.NEG)
    assert len(pr) == 100
    r = AA.ratio_ci({1: pr}, AA.qr(0.5))
    assert abs(r["point"] - 1.2) < 1e-9 and r["lo"] <= 1.2 <= r["hi"] and not r["NE"]
    assert AA.ratio_ci({1: pr[:10]}, AA.qr(0.5))["NE"]


def test_correctness_detects_token_mismatch():
    A = {"records": [_rec(i, i, 1.0) for i in range(5)]}
    C = {"records": [_rec(i, i, 1.0, toks=(1, 3) if i == 2 else (1, 2)) for i in range(5)]}
    data = {1: {"r": {"A": A, "C": C}, "m": {"A": {"fpchecks": {"n": 0, "ok": 0}}, "C": {"fpchecks": {"n": 2, "ok": 2}}}}}
    c = AA.correctness(data, "C")
    assert c["token_mismatch"] == 1 and not c["pass"]


def test_false_clear_release_allowance():
    sched = [(0, "seg", "warm"), (10, "mem", (2048, 0)), (20, "mem", (0, 0))]
    assert AA.releases(sched) == [20]
