"""P4-D4 post-freeze DESCRIPTIVE analysis of Phase E (not a gate; written after the freeze, Amendment 1 sensitivity):
pooled per-configuration tables, survival, competitor exposure, thermal / speed-probe drift, and the probe-adjusted
W2 latency ratios.

  .venv/bin/python experiments/p4d4/describe_e.py [--dir results/p4d4/primary] [--seeds 71,72,73]
"""
from __future__ import annotations

import json
import os
import statistics as stt
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import analyze_limit as AL  # noqa: E402

q = AL.q


def main():
    a = sys.argv
    d = a[a.index("--dir") + 1] if "--dir" in a else os.path.join(AL.ROOT, "results", "p4d4", "primary")
    seeds = [int(x) for x in (a[a.index("--seeds") + 1] if "--seeds" in a else "71,72,73").split(",")]
    w2 = json.load(open(os.path.join(AL.ROOT, "results", "p4d4", "frozen.json")))["w2_rung"]
    data = AL.load(d, seeds)
    out = {"pooled": {}, "probe_adjusted": {}, "position": {}}
    for w in ("W1", w2):
        for c in AL.CFGS:
            ms = [data[s]["m"][(w, c)] for s in seeds if (w, c) in data[s]["m"]]
            rs = [data[s]["r"][(w, c)] for s in seeds if (w, c) in data[s]["r"]]
            rec = [r for x in rs for r in x["records"]]
            out["pooled"][f"{w}:{c}"] = {
                "trips": sum(m["trip"] for m in ms), "trip_at": [((m["abort"] or {}).get("seg"), round((m["abort"] or {}).get("el", 0)))
                                                               for m in ms if m["trip"]],
                "served": sum(m["n_served"] for m in ms), "arrived": sum(m["n_requests"] for m in ms),
                "headroom_min_mb": [round(m["headroom_min_mb"]) for m in ms],
                "cache_p95_mb": [round(m["cache_p95_mb"]) for m in ms], "cache_max_read_mb": [round(m["cache_max_read_mb"]) for m in ms],
                "fp_p50_mb": [round(m["fp_p50_mb"]) for m in ms], "fp_max_mb": [round(m["fp_max_mb"]) for m in ms],
                "active_max_mb": [round(m["active_max_mb"]) for m in ms], "mx_peak_mb": [round(m["mx_peak_mb"] or 0) for m in ms],
                "swap_growth_mb": [round(m["swap_growth_mb"]) for m in ms], "warn_s": [m["warn_s"] for m in ms],
                "exposure_s": [m["exposure_s"] for m in ms], "E1b": [m.get("E1b_share") for m in ms],
                "ttft_p50_s": q([r["ttft"] for r in rec], 0.5), "ttft_p95_s": q([r["ttft"] for r in rec], 0.95),
                "throughput": (sum(r["n_tokens"] for r in rec) / sum(r["service_s"] for r in rec)) if rec else None,
                "wait_max_s": max((r["wait"] for r in rec), default=None),
                "wait_gt5_share": (sum(1 for r in rec if r["wait"] > 5) / len(rec)) if rec else None,
                "probe_s": [round(m["probe_s"], 3) for m in ms], "thermal_mean": [round(m["thermal_mean"], 2) for m in ms if m["thermal_mean"] is not None],
                "kinds": [m["kinds"] for m in ms], "gpu_util_mean": [round(m["gpu_util_mean"] or 0) for m in ms],
                "safety_clear_mb": [round(m["safety_clear_mb"]) for m in ms if m["safety_clear_mb"]],
                "cotenant_safety": [m["cotenant_safety"] for m in ms if m["cotenant_safety"]]}
    # probe-adjusted W2 ratios: per seed, raw matched P95 / P50 ratio and the probe ratio (Cx / default)
    for c in AL.LIMITS:
        per = {}
        for s in seeds:
            if (w2, c) not in data[s]["r"] or (w2, "default") not in data[s]["r"]:
                continue
            pr = AL.matched(data[s]["r"][(w2, "default")], data[s]["r"][(w2, c)])
            A, B = [x for x, _ in pr], [y for _, y in pr]
            pc, pd = data[s]["m"][(w2, c)]["probe_s"], data[s]["m"][(w2, "default")]["probe_s"]
            per[s] = {"n": len(pr), "p95_ratio": AL.qr(0.95)(A, B), "p50_ratio": AL.qr(0.5)(A, B), "thr_ratio": AL.thr(A, B),
                      "svc_median_ratio": AL.svc_ratio(A, B), "probe_ratio": pc / pd}
            per[s]["p95_ratio_probe_adj"] = per[s]["p95_ratio"] / per[s]["probe_ratio"]
            per[s]["svc_median_ratio_probe_adj"] = per[s]["svc_median_ratio"] / per[s]["probe_ratio"]
        out["probe_adjusted"][c] = per
    # session position of each run vs its probe (drift)
    for s in seeds:
        out["position"][s] = [(i, r["workload"], r["config"], round(r["probe"]["total_s"], 3),
                               round(stt.mean([x[1] for x in r["thermal"] if x[1] is not None]), 2) if r["thermal"] else None)
                              for i, r in enumerate(data[s]["o"]["runs"])]
    json.dump(out, open(os.path.join(d, "describe.json"), "w"), indent=1, default=str)
    for k, v in out["pooled"].items():
        print(k, {x: v[x] for x in ("trips", "trip_at", "served", "arrived", "headroom_min_mb", "cache_p95_mb", "cache_max_read_mb",
                                    "fp_max_mb", "swap_growth_mb", "ttft_p50_s", "ttft_p95_s", "throughput", "wait_max_s")})
    for c, per in out["probe_adjusted"].items():
        print(c, {s: {k: round(v, 3) for k, v in x.items()} for s, x in per.items()})
    for s, p in out["position"].items():
        print(s, p)


if __name__ == "__main__":
    main()
