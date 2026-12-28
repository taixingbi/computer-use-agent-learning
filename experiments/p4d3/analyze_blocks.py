"""P4-D3 descriptive analysis, written AFTER the freeze and after seed 41 was seen (not a gate; docs/P4D3_PROTOCOL.md
§10 lists the frozen analysis). Per policy, pooled over the primary seeds: survival, per-block TTFT, co-tenant
attainment, cache / footprint / headroom, clear statistics split by clear duration, CPU per request, and matched
comparisons among the policies that survive longer than A.

  .venv/bin/python experiments/p4d3/analyze_blocks.py [--seeds 41,42,43]
"""
from __future__ import annotations

import json
import os
import statistics as stt
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import analyze_alloc as AA  # noqa: E402

ROOT = AA.ROOT
D = os.path.join(ROOT, "results", "p4d3", "primary")
SEGS = ("warm", "neg_infer", "cpu", "mod", "burst", "high", "sust")


def main():
    seeds = [int(x) for x in (sys.argv[sys.argv.index("--seeds") + 1] if "--seeds" in sys.argv else "41,42,43").split(",")]
    data = {}
    for s in seeds:
        f = os.path.join(D, f"alloc_s{s}.json")
        if os.path.exists(f):
            o = json.load(open(f)); data[s] = {"o": o, "r": {r["policy"]: r for r in o["runs"]}}
    out = {"seeds": sorted(data), "policies": {}}
    for p in AA.POLS:
        runs = [(s, d["r"][p], d["o"]) for s, d in data.items() if p in d["r"]]
        if not runs:
            continue
        P = {"n_runs": len(runs), "trips": [], "served": 0, "arrived": 0}
        recs = []
        for s, r, o in runs:
            ab = r["abort"]
            P["trips"].append({"seed": s, "el": ab["el"] if ab else None, "seg": ab["seg"] if ab else None,
                               "why": ab["why"] if ab else None, "cache_mb": ab.get("mx_cache_mb") if ab else None})
            P["served"] += len(r["records"]); P["arrived"] += o["n_requests"]
            recs += r["records"]
        S = [x for _, r, _ in runs for x in r["samples"]]
        P["cache_p50_p95_max"] = (AA.q([x["mx_cache_mb"] for x in S], .5), AA.q([x["mx_cache_mb"] for x in S], .95),
                                  max(x["mx_cache_mb"] for x in S))
        P["fp_p50_max"] = (AA.q([x["fp_mb"] for x in S], .5), max(x["fp_mb"] for x in S))
        P["headroom_min_p05"] = (min(x["headroom_mb"] for x in S), AA.q([x["headroom_mb"] for x in S], .05))
        P["swap_growth_mb"] = [round(r["samples"][-1]["swap_mb"] - r["samples"][0]["swap_mb"], 1) for _, r, _ in runs]
        P["warn_s"] = sum(0.25 for x in S if x["pressure"] >= 2)
        by = {}
        for sg in SEGS:
            rr = [x for x in recs if x["seg"] == sg]
            att = [min(1.0, x["co_held_mb"] / x["co_target_mb"]) for x in S if x.get("seg") == sg and (x.get("co_target_mb") or 0) > 0
                   and x.get("co_held_mb") is not None]
            if rr or att:
                by[sg] = {"n": len(rr), "ttft_p50": AA.q([x["ttft"] for x in rr], .5), "ttft_p95": AA.q([x["ttft"] for x in rr], .95),
                          "attain": stt.mean(att) if att else None}
        P["by_seg"] = by
        cl = [c for _, r, _ in runs for c in r["clears"] if c["reason"] != "safety"]
        wall = sum(r["wall_s"] for _, r, _ in runs)
        P["clears"] = {"n": len(cl), "per_min": len(cl) / (wall / 60), "reclaimed_counter_mb": sum(c["cache_before_mb"] for c in cl),
                       "fp_drop_mb": sum(c["fp_before_mb"] - c["fp_after_mb"] for c in cl if c["fp_before_mb"]),
                       "ms_p50": AA.q([1000 * c["clear_s"] for c in cl], .5), "ms_max": max((1000 * c["clear_s"] for c in cl), default=None)}
        fast = [c for c in cl if c["clear_s"] < 0.008 and c["cache_before_mb"] >= 256]
        slow = [c for c in cl if c["clear_s"] >= 0.008 and c["cache_before_mb"] >= 256]
        rat = lambda cs: AA.q([(c["fp_before_mb"] - c["fp_after_mb"]) / c["cache_before_mb"] for c in cs], .5)  # noqa: E731
        P["clears"]["os_visible_ratio_fast_slow"] = {"fast_n": len(fast), "fast": rat(fast), "slow_n": len(slow), "slow": rat(slow)}
        # lagged OS-visible release: footprint at the last sample before the clear minus the first sample after it
        # (<= 0.25 s later). The immediate read inside clear() lags the asynchronous buffer release.
        import bisect
        lag = []
        for _, r, _ in runs:
            ts = [x["t"] for x in r["samples"]]
            for c in r["clears"]:
                if c["reason"] == "safety" or c["cache_before_mb"] < 256:
                    continue
                i = bisect.bisect_left(ts, c["t"])
                if 1 <= i < len(ts) and ts[i] - c["t"] <= 0.3:
                    lag.append((r["samples"][i - 1]["fp_mb"] - r["samples"][i]["fp_mb"]) / c["cache_before_mb"])
        P["clears"]["os_visible_ratio_lagged"] = {"n": len(lag), "median": AA.q(lag, .5), "p25": AA.q(lag, .25)}
        P["cpu_s_per_req"] = sum(r["cpu_s"] for _, r, _ in runs) / max(1, P["served"])
        g = [u for _, r, _ in runs for (_, u) in r["gpu"] if u is not None]
        P["gpu_util_mean"] = stt.mean(g) if g else None
        P["fpchecks"] = (sum(f["ok"] for _, r, _ in runs for f in r["fpchecks"]), sum(1 for _, r, _ in runs for f in r["fpchecks"]))
        P["det_on_s"] = sum(0.25 for x in S if x.get("d2_on"))
        out["policies"][p] = P
    # matched comparisons among long-surviving policies (all requests both served)
    cmp = {}
    for a, b in (("L", "B"), ("L", "CS"), ("B", "CS"), ("A", "L"), ("A", "B"), ("A", "CS")):
        prs = {s: AA.matched(d["r"][a], d["r"][b]) for s, d in data.items() if a in d["r"] and b in d["r"]}
        neg = {s: AA.matched(d["r"][a], d["r"][b], AA.NEG) for s, d in data.items() if a in d["r"] and b in d["r"]}
        co = {s: AA.matched(d["r"][a], d["r"][b], AA.CO) for s, d in data.items() if a in d["r"] and b in d["r"]}
        cmp[f"{b}/{a}"] = {"all_p50": AA.ratio_ci(prs, AA.qr(.5)), "all_p95": AA.ratio_ci(prs, AA.qr(.95)),
                           "neg_p95": AA.ratio_ci(neg, AA.qr(.95)), "co_p95": AA.ratio_ci(co, AA.qr(.95)),
                           "throughput": AA.ratio_ci(prs, AA.thr)}
    out["matched"] = cmp
    json.dump(out, open(os.path.join(D, "blocks.json"), "w"), indent=1, default=str)
    for p, P in out["policies"].items():
        print(p, "served", P["served"], "/", P["arrived"], "trips", [(t["seed"], t["seg"], round(t["el"] or 0)) for t in P["trips"]],
              "cache", [round(x) for x in P["cache_p50_p95_max"]], "fp", [round(x) for x in P["fp_p50_max"]],
              "hr", [round(x) for x in P["headroom_min_p05"]], "swap", P["swap_growth_mb"], "warn", P["warn_s"])
        print("   clears", {k: (round(v, 2) if isinstance(v, float) else v) for k, v in P["clears"].items()},
              "cpu/req", round(P["cpu_s_per_req"], 3), "gpu", round(P["gpu_util_mean"] or 0, 1), "fp", P["fpchecks"])
        print("   ", {sg: {k: (round(v, 3) if isinstance(v, float) else v) for k, v in x.items()} for sg, x in P["by_seg"].items()})
    for k, v in cmp.items():
        print(k, {m: (v[m]["n"], v[m]["point"] and round(v[m]["point"], 3), v[m]["lo"] and round(v[m]["lo"], 3),
                      v[m]["hi"] and round(v[m]["hi"], 3)) for m in v})


if __name__ == "__main__":
    main()
