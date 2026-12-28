"""P4-D2 Phase C supplementary breakdown by scenario (written after the freeze; descriptive only, no gate).
The frozen gate analysis is analyze_rtc.py; this script reuses its labels and adds per-scenario tables.

  .venv/bin/python experiments/p4d2/analyze_scenarios.py <out.json> <rtc_seed*.json> ...

Restore / recompute costs are INFERRED, not logged per operation: service time (TTFT - wait) by request kind,
minus the median service time of hits (the 96-token extend every request pays).
"""
import json
import statistics as st
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import detect as DT  # noqa: E402

SEGS = ["neg_infer", "cpu", "mod", "burst", "high"]


def pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    k = q * (len(xs) - 1); f = int(k)
    return xs[f] if f + 1 >= len(xs) else xs[f] + (xs[f + 1] - xs[f]) * (k - f)


def main():
    out = sys.argv[1]
    data = [json.load(open(f)) for f in sys.argv[2:]]
    b_cfg = data[0]["b_cfg_mb"]
    tab, svc = {}, {}
    for d in data:
        sw0 = None
        for r in d["runs"]:
            p = r["policy"]
            samples = r["samples"]
            lab = DT.labels(samples)
            for x in r["records"]:
                svc.setdefault((p, x["kind"]), []).append(x["ttft"] - x["wait"])
            for seg in SEGS:
                ss = [s for s in samples if s["seg"] == seg]
                if not ss:
                    continue
                e = tab.setdefault(f"{p}|{seg}", {"ttft": [], "fp": [], "head": [], "press": 0, "swap_growth": 0.0,
                                                   "shed_mb": 0.0, "shed_ops": 0, "bytes": 0, "budget_floor_frac": [],
                                                   "seconds": 0.0, "d2_on_frac": [], "ext_rise": []})
                e["ttft"] += [x["ttft"] for x in r["records"] if x["seg"] == seg]
                e["fp"] += [s["fp_mb"] for s in ss]
                e["head"] += [s["headroom_mb"] for s in ss]
                e["press"] = max(e["press"], max(s["pressure"] for s in ss))
                e["swap_growth"] = max(e["swap_growth"], max(s["swap_mb"] for s in ss) - samples[0]["swap_mb"])
                e["seconds"] += 0.25 * len(ss)
                e["d2_on_frac"].append(sum(1 for s in ss if s.get("d2_on")) / len(ss))
                for sh in r["sheds"]:
                    if sh["seg"] == seg:
                        e["shed_mb"] += sh["freed_mb"]; e["shed_ops"] += len(sh["ops"])
                        e["bytes"] += sum(o["bytes"] for o in sh["ops"])
                bt = [(el, b) for (el, b, res) in r["budget_trace"]]
                t0 = r["t0"]
                inseg = [b for (el, b) in bt if any(abs(t0 + el - s["t"]) < 0.13 for s in ss[::4])]
                if inseg:
                    e["budget_floor_frac"].append(sum(1 for b in inseg if b <= 0.25 * b_cfg + 1e-6) / len(inseg))
    res = {"note": "descriptive; restore/recompute costs inferred", "scenarios": {}, "service_s": {}}
    for k, e in tab.items():
        res["scenarios"][k] = {"n_req": len(e["ttft"]), "ttft_p50": pct(e["ttft"], .5), "ttft_p95": pct(e["ttft"], .95),
                               "fp_med_mb": pct(e["fp"], .5), "headroom_p5_mb": pct(e["head"], .05),
                               "max_pressure": e["press"], "swap_growth_mb": e["swap_growth"],
                               "shed_mb": e["shed_mb"], "shed_ops": e["shed_ops"], "offload_gb": e["bytes"] / 1e9,
                               "budget_at_floor_frac": st.fmean(e["budget_floor_frac"]) if e["budget_floor_frac"] else None,
                               "d2_detector_on_frac": st.fmean(e["d2_on_frac"]) if e["d2_on_frac"] else None,
                               "seconds": e["seconds"]}
    hit = {p: pct(v, .5) for (p, k), v in svc.items() if k == "hit"}
    for (p, k), v in svc.items():
        res["service_s"][f"{p}|{k}"] = {"n": len(v), "p50": pct(v, .5), "p95": pct(v, .95),
                                        "inferred_extra_over_hit_s": (pct(v, .5) - hit[p]) if p in hit and k != "hit" else None}
    json.dump(res, open(out, "w"), indent=1)
    for k in sorted(res["scenarios"]):
        v = res["scenarios"][k]
        print(f"{k:18s} n={v['n_req']:3d} p50={v['ttft_p50']:.2f} p95={v['ttft_p95']:.2f} fp={v['fp_med_mb']:.0f} "
              f"head5={v['headroom_p5_mb']:.0f} p={v['max_pressure']} shed={v['shed_mb']:.0f}MB ops={v['shed_ops']} "
              f"GB={v['offload_gb']:.2f} floor={v['budget_at_floor_frac']} d2on={v['d2_detector_on_frac']:.2f}")
    for k in sorted(res["service_s"]):
        print(k, res["service_s"][k])


if __name__ == "__main__":
    main()
