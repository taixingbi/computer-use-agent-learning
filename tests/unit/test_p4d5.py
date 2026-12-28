"""P4-D5 pure-Python pieces: trace determinism and structure (wl5), the residency simulation respects each policy's
bound (sim5), the KV-size model, and the frozen decision logic of analyze5 on synthetic runs (no MLX needed)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "experiments", "p4d5"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "experiments", "p4d3"))

import wl5  # noqa: E402
import sim5  # noqa: E402
import analyze5 as A  # noqa: E402

CONTENT = ("sid", "kind", "parent", "n_pre", "n_new", "text_seed", "retire")


def test_trace_deterministic_and_content_independent_of_gap():
    a = wl5.make_trace(81, 300, "WA", 3.0)["reqs"]
    b = wl5.make_trace(81, 300, "WA", 3.0)["reqs"]
    assert a == b
    c = wl5.make_trace(81, 300, "WA", 2.0)["reqs"]
    n = min(len(a), len(c))
    # content of the first requests does not depend on arrivals except through idle-revisit insertion points
    k = next((i for i in range(n) if any(a[i][f] != c[i][f] for f in CONTENT)), n)
    assert k >= 5


def test_trace_structure():
    for wn in wl5.WORKLOADS:
        tr = wl5.make_trace(91, 300, wn, 3.0)
        w = wl5.WORKLOADS[wn]
        open_, hist = set(), {}
        for r in tr["reqs"]:
            if r["kind"] == "new":
                assert r["sid"] not in hist and r["n_pre"] in w["pre"]
                hist[r["sid"]] = r["n_pre"] + r["n_new"]
                open_.add(r["sid"])
            elif r["kind"] == "branch":
                assert r["parent"] in open_ and r["n_pre"] == hist[r["parent"]]
                hist[r["sid"]] = hist[r["parent"]] + r["n_new"]
                open_.add(r["sid"])
            else:
                assert r["sid"] in open_ and r["n_pre"] == hist[r["sid"]]
                hist[r["sid"]] += r["n_new"]
            hist[r["sid"]] += wl5.DECODE
            assert r["retire"] == (hist[r["sid"]] > w["retire"])
            if r["retire"]:
                open_.discard(r["sid"])
            assert len(open_) <= w["cap_open"]
        ts = [r["t_arr"] for r in tr["reqs"]]
        assert ts == sorted(ts) and ts[-1] < 300


def test_kv_model():
    assert abs(wl5.kv_mb_est(2048) - 52.0) < 1e-9          # Phase A: 52.02 MB logical, 56 allocated at 2,049 tokens
    assert abs(wl5.kv_mb_est(4096) - 84.0) < 1e-9
    assert wl5.kv_mb_est(4097) > wl5.kv_mb_est(4096)


class FakeCost:
    rL = [1024, 2048, 4096, 8192, 16384]
    rec = [1.0, 2.0, 4.0, 8.5, 18.0]
    rst = [0.02, 0.03, 0.05, 0.08, 0.15]
    off = [0.02, 0.03, 0.05, 0.08, 0.15]

    def prefill(self, n, ctx):
        return n / 1000.0

    def decode(self, n):
        return n / 30.0


def test_sim_orders_policies():
    tr = wl5.make_trace(80, 300, "WA", 3.0)
    r = {p: sim5.simulate(tr, p, FakeCost()) for p in sim5.POLS}
    assert r["UNB"]["misses"] == 0 and r["UNB"]["offloads"] == 0
    assert r["LRU512"]["misses"] > 0 and r["OFF512"]["misses"] == r["LRU512"]["misses"]
    assert r["OFF512"]["util"] < r["LRU512"]["util"]       # restore cheaper than recompute
    assert r["UNB"]["util"] <= min(r[p]["util"] for p in ("CAP6", "LRU512"))


def _run(pol, recs, trip=False, headroom=6000.0, kv=300.0, store=0):
    S = [{"headroom_mb": headroom, "swap_mb": 0.0, "pressure": 1, "seg_live_kv_mb": kv, "fp_mb": 9000.0,
          "mx_active_mb": 7000.0, "mx_cache_mb": 512.0}]
    return {"policy": pol, "abort": ({"live_kv_mb": kv} if trip else None), "records": recs, "samples": S,
            "n_requests": 60, "store_bytes_written": store, "fpchecks": [{"ok": True}], "probe": {"total_s": 1.0},
            "thermal": [(0, 0)], "events": []}


def _recs(scale=1.0, n=60, miss=False):
    return [{"i": i, "t_arr": 5.0 * i, "ttft": scale * (0.5 + (i % 7) / 10), "service_s": scale * 1.5, "n_tokens": 400,
             "sid": f"s{i % 5}", "turn_s": 0.5, "wait": 0.1, "hit": ("miss" if miss and i % 3 == 0 else "hit"),
             "miss": ("restore" if miss and i % 3 == 0 else None), "miss_s": 0.0, "fp_ok": (True if miss and i % 3 == 0 else None),
             "toks": [i], "n_resident": 3, "live_kv_mb": 300.0, "seg": "neg_infer"} for i in range(n)]


def _data(unb_trip=False, unb_head=6000.0, unb_kv=300.0, scale=1.0):
    d = {}
    for s in (81, 82, 83):
        d[s] = {"runs": [_run("UNB", _recs(), unb_trip, unb_head, unb_kv),
                         _run("CAP6", _recs(scale)), _run("LRU512", _recs(scale)),
                         _run("OFF512", _recs(scale, miss=True), store=10 ** 8)],
                "weights_fp_checks": [{"ok": True}] * 4}
    return d


FAULT = {"cases": [{"case": "x", "detected": True, "continuation_equal_reference": True, "fp_equal_offload": True}],
         "control": [{"fp_equal_offload": False, "continuation_equal_reference": False}], "weights_ok": True}


def test_no_pressure_gives_no_go_adaptive():
    g = A.analyse(_data(), FAULT)["gates"]
    assert g["kv_scaling"] == "NO-GO"
    assert g["static"] == "GO"
    assert g["adaptive"] == "NO-GO" and not g["phase_d_entered"]
    assert g["overall"] == "NO-GO"
    assert g["recovery"] == "GO"


def test_kv_pressure_solved_statically():
    g = A.analyse(_data(unb_trip=True, unb_head=3900.0, unb_kv=1500.0), FAULT)["gates"]
    assert g["kv_scaling"] == "GO"
    assert g["N1"] and not g["N2"] and g["adaptive"] == "NO-GO"


def test_kv_pressure_with_costly_static_enters_phase_d():
    g = A.analyse(_data(unb_trip=False, unb_head=4000.0, unb_kv=1500.0, scale=1.6), FAULT)["gates"]
    assert g["kv_scaling"] == "GO"
    assert g["static"] == "CONDITIONAL GO"
    assert g["N2"] and g["phase_d_entered"]


def test_silent_wrong_fails_recovery():
    d = _data()
    d[81]["runs"][3]["records"][0]["fp_ok"] = False
    g = A.analyse(d, FAULT)["gates"]
    assert g["recovery"] == "NO-GO"
