"""P4-D2 Phase B holdout evaluation (docs/P4D2_PROTOCOL.md sections 5.4-5.5). Frozen detectors from frozen.json.

  .venv/bin/python experiments/p4d2/eval_detection.py <out.json> <holdout1.json> ...
"""
import json
import math
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import detect as DT  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(HERE))
CHI2_95_UPPER = {0: 2.996, 1: 4.744, 2: 6.296, 3: 7.754, 4: 9.154, 5: 10.51}   # Poisson exact upper 95% (one-sided)


def poisson_upper(k):
    if k in CHI2_95_UPPER:
        return CHI2_95_UPPER[k]
    return k + 1.645 * math.sqrt(k) + 1.0


def main():
    out = sys.argv[1]
    fz = json.load(open(os.path.join(ROOT, "results", "p4d2", "frozen.json")))
    dets = {"D1_external": ("D1_external", None), "headroom": ("headroom", fz["headroom_params"]),
            "os_pressure": ("os_pressure", {}), "sustained": ("sustained", fz["detector"]["params"]),
            "combined": ("combined", fz["combined_params"])}
    traces = []
    for p in sys.argv[2:]:
        d = json.load(open(p))
        traces.append((p, d))
    res = {"traces": [p for p, _ in traces], "detectors": {}, "frozen_detector": fz["detector"]}
    for name, (kind, params) in dets.items():
        agg = {"tp": 0, "fn": 0, "fp": 0, "tn": 0, "false_episodes": 0, "neg_s": 0.0, "events": [], "cost": [],
               "at_floor": 0.0, "per_trace": []}
        for p, d in traces:
            rows = d["samples"]
            on, fr, cost = DT.run_detector(kind, params, rows)
            r = DT.evaluate(rows, on, fr, cost)
            for k in ("tp", "fn", "fp", "tn", "false_episodes", "neg_s"):
                agg[k] += r[k]
            agg["at_floor"] += r["frac_neg_at_floor"] * (r["fp"] + r["tn"])
            agg["events"] += [{**e, "trace": os.path.basename(p)} for e in r["events"]]
            agg["cost"] += cost
            # false episodes by segment type
            lab = DT.labels(rows)
            fe_seg, prev = {}, False
            for s, y, a in zip(rows, lab, on):
                if a and not prev and y == 0:
                    fe_seg[s.get("seg")] = fe_seg.get(s.get("seg"), 0) + 1
                prev = a
            agg["per_trace"].append({"trace": os.path.basename(p), "false_episodes": r["false_episodes"],
                                     "fe_by_seg": fe_seg, "event_tpr": r["event_tpr"], "fpr": r["fpr"]})
        ev = agg["events"]
        nb = [e for e in ev if e["seg"] != "burst"]
        bu = [e for e in ev if e["seg"] == "burst"]
        cs = sorted(agg["cost"])
        lat = [e["lat_from_pos_s"] for e in nb if e["detected"]]
        latc = [e["lat_from_cmd_s"] for e in nb if e["detected"]]
        recs = [e["recovery_s"] for e in nb if e["recovery_s"] is not None]
        neg_h = agg["neg_s"] / 3600
        m = {"tp": agg["tp"], "fn": agg["fn"], "fp": agg["fp"], "tn": agg["tn"],
             "precision": agg["tp"] / (agg["tp"] + agg["fp"]) if agg["tp"] + agg["fp"] else None,
             "recall": agg["tp"] / (agg["tp"] + agg["fn"]) if agg["tp"] + agg["fn"] else None,
             "fpr": agg["fp"] / (agg["fp"] + agg["tn"]) if agg["fp"] + agg["tn"] else None,
             "false_episodes": agg["false_episodes"], "neg_hours": neg_h,
             "false_per_h": agg["false_episodes"] / neg_h if neg_h else None,
             "false_per_h_upper95": poisson_upper(agg["false_episodes"]) / neg_h if neg_h else None,
             "frac_neg_at_floor": agg["at_floor"] / max(1, agg["fp"] + agg["tn"]),
             "n_events_nonburst": len(nb), "n_events_burst": len(bu),
             "tpr_nonburst": sum(e["detected"] for e in nb) / len(nb) if nb else None,
             "tpr_burst": sum(e["detected"] for e in bu) / len(bu) if bu else None,
             "lat_pos_median_s": st.median(lat) if lat else None, "lat_pos_max_s": max(lat) if lat else None,
             "lat_cmd_median_s": st.median(latc) if latc else None,
             "recovery_median_s": st.median(recs) if recs else None, "recovery_max_s": max(recs) if recs else None,
             "update_p99_us": 1e6 * cs[int(0.99 * (len(cs) - 1))] if cs else None,
             "events": ev, "per_trace": agg["per_trace"]}
        res["detectors"][name] = m
    sc = sorted(s["cost_s"] for _, d in traces for s in d["samples"])
    res["sample_p99_ms"] = 1000 * sc[int(0.99 * (len(sc) - 1))]
    D = res["detectors"][fz["detector"]["kind"]]
    D1 = res["detectors"]["D1_external"]
    g = {"B1_specificity": D["false_episodes"] == 0 and (D["fpr"] or 0) <= 0.005,
         "B2_sensitivity": D["tpr_nonburst"] == 1.0 and (D["tpr_burst"] or 0) >= 2 / 3,
         "B3_latency": (D["lat_pos_median_s"] is not None and D["lat_pos_median_s"] <= 2.5
                        and D["recovery_median_s"] is not None and D["recovery_median_s"] <= 6.0),
         "B4_overhead": D["update_p99_us"] <= 500 and res["sample_p99_ms"] <= 5.0,
         "B5_vs_D1": D["false_episodes"] < D1["false_episodes"] and (D["tpr_nonburst"] or 0) >= (D1["tpr_nonburst"] or 0)}
    if len(traces) < 2:
        g["detection"] = "INCONCLUSIVE"
    elif all(g.values()):
        g["detection"] = "GO"
    elif not g["B1_specificity"] or not g["B5_vs_D1"]:
        g["detection"] = "NO-GO"
    elif g["B4_overhead"]:
        b2_soft = g["B2_sensitivity"] or (D["tpr_nonburst"] == 1.0)
        b3_soft = g["B3_latency"] or ((D["lat_pos_median_s"] or 99) <= 3.75 and (D["recovery_median_s"] or 99) <= 9.0)
        g["detection"] = "CONDITIONAL GO" if (b2_soft and b3_soft) else "NO-GO (B2/B3 outside the conditional band)"
    else:
        g["detection"] = "NO-GO (B4)"
    res["gates"] = g
    json.dump(res, open(out, "w"), indent=1)
    for n, m in res["detectors"].items():
        print(f"{n:12s} fe={m['false_episodes']} fpr={m['fpr']:.4f} prec={m['precision']} rec={m['recall']:.3f} "
              f"tpr_nb={m['tpr_nonburst']} tpr_b={m['tpr_burst']} lat={m['lat_pos_median_s']} latcmd={m['lat_cmd_median_s']} "
              f"rec_s={m['recovery_median_s']} floor={m['frac_neg_at_floor']:.3f} upd={m['update_p99_us']:.1f}us")
    print("sample_p99_ms", res["sample_p99_ms"])
    print(json.dumps(g))


if __name__ == "__main__":
    main()
