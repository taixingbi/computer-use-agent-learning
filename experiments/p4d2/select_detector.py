"""P4-D2 Phase B development selection (docs/P4D2_PROTOCOL.md section 5.3), applied to pooled dev probe traces.

  .venv/bin/python experiments/p4d2/select_detector.py <dev1.json> [<dev2.json> ...] --out results/p4d2/dev/selection.json
"""
import itertools
import json
import statistics as st
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import detect as DT  # noqa: E402

INF = 1e9


def pooled(traces, kind, params):
    tot = {"false_episodes": 0, "ev": [], "fp": 0, "tn": 0, "tp": 0, "fn": 0, "neg_s": 0.0}
    for rows in traces:
        on, fr, cost = DT.run_detector(kind, params, rows)
        r = DT.evaluate(rows, on, fr, cost)
        tot["false_episodes"] += r["false_episodes"]
        tot["ev"] += r["events"]
        for k in ("fp", "tn", "tp", "fn", "neg_s"):
            tot[k] += r[k]
    nb = [e for e in tot["ev"] if e["seg"] != "burst"]
    tot["nonburst_all"] = all(e["detected"] for e in nb) and bool(nb)
    lat = [e["lat_from_pos_s"] for e in nb if e["detected"]]
    tot["lat_med"] = st.median(lat) if lat else INF
    tot["event_tpr"] = sum(e["detected"] for e in tot["ev"]) / max(1, len(tot["ev"]))
    tot["burst_tpr"] = (sum(e["detected"] for e in tot["ev"] if e["seg"] == "burst") /
                        max(1, sum(1 for e in tot["ev"] if e["seg"] == "burst")))
    tot["fpr"] = tot["fp"] / max(1, tot["fp"] + tot["tn"])
    tot["recall"] = tot["tp"] / max(1, tot["tp"] + tot["fn"])
    tot["admissible"] = tot["false_episodes"] == 0 and tot["nonburst_all"]
    del tot["ev"]
    return tot


def rank_key(c):
    r = c["res"]
    if r["admissible"]:
        return (0, r["lat_med"], -c["params"].get("t_on", 0), c["params"].get("k_on", 0), c["simplicity"])
    return (1, r["false_episodes"], -r["event_tpr"], r["lat_med"], c["simplicity"])


def main():
    paths = [a for a in sys.argv[1:] if a.endswith(".json") and "--out" not in a]
    out = sys.argv[sys.argv.index("--out") + 1]
    paths = [p for p in paths if p != out]
    traces = []
    for p in paths:
        d = json.load(open(p))
        rows = d["samples"]
        if rows and "co_fp_mb" not in rows[0]:          # pre-fix dev trace: reconstruct ramps (Amendment 0)
            import os
            log = os.path.join(os.path.dirname(p), f"cotenant_probe_{d['seed']}.jsonl")
            ev = [json.loads(l) for l in open(log)]
            ev = [e for e in ev if rows[0]["t"] - 1 <= e.get("t", 0) <= rows[-1]["t"] + 1]
            DT.relabel_interp(rows, ev)
        if d.get("seed") == 1:                       # seed 1: CPU co-tenant did not run (protocol 5.1)
            for r in rows:
                if r.get("seg") == "cpu":
                    r["seg"] = "neg_infer"
        traces.append(rows)
    cands = []
    for sig, win, skew, t_on, k_on, k_off, tau in itertools.product(
            ["external_mb", "anon_mb"], [4, 8, 12], [32.0, 128.0, INF], [600.0, 800.0, 1000.0], [4, 8], [8, 16],
            [30.0, 120.0]):
        p = {"signal": sig, "win": win, "skew_max": skew, "t_on": t_on, "t_off": t_on / 2, "k_on": k_on,
             "k_off": k_off, "tau_s": tau, "floor": 0.25}
        cands.append({"kind": "sustained", "params": p, "simplicity": 2})
    lab_neg = []
    for rows in traces:
        lab = DT.labels(rows)
        lab_neg += [r["headroom_mb"] for r, y in zip(rows, lab) if y == 0]
    lab_neg.sort()
    p1 = lab_neg[int(0.01 * (len(lab_neg) - 1))]
    for m in (0.0, 250.0, 500.0):
        cands.append({"kind": "headroom", "params": {"h_on": p1 - m, "h_off": p1 - m + 500.0}, "simplicity": 1})
    cands.append({"kind": "os_pressure", "params": {}, "simplicity": 0})
    for c in cands:
        c["res"] = pooled(traces, c["kind"], c["params"])
    sus = sorted([c for c in cands if c["kind"] == "sustained"], key=rank_key)
    best_s = sus[0]
    comb = {"kind": "combined", "params": {"sustained": best_s["params"], "h_crit": 1536.0, "h_crit_off": 2048.0},
            "simplicity": 3}
    comb["res"] = pooled(traces, "combined", comb["params"])
    cands.append(comb)
    best = sorted(cands, key=rank_key)[0]
    d1 = {"kind": "D1_external", "params": None, "simplicity": 9}
    d1["res"] = pooled(traces, "D1_external", None)
    fam = {}
    for c in cands:
        if c["kind"] not in fam or rank_key(c) < rank_key(fam[c["kind"]]):
            fam[c["kind"]] = c
    res = {"dev_traces": paths, "headroom_p1_neg_mb": p1, "n_candidates": len(cands), "best": best,
           "best_per_family": fam, "D1_external": d1,
           "n_admissible_sustained": sum(c["res"]["admissible"] for c in sus),
           "top10_sustained": sus[:10]}
    json.dump(res, open(out, "w"), indent=1)
    for k, c in list(fam.items()) + [("D1", d1)]:
        r = c["res"]
        print(f"{k:12s} adm={r['admissible']} fe={r['false_episodes']} nonburst_all={r['nonburst_all']} "
              f"burst={r['burst_tpr']:.2f} lat={r['lat_med']:.2f} fpr={r['fpr']:.4f} rec={r['recall']:.3f} {c['params']}")
    print("BEST", best["kind"], best["params"])


if __name__ == "__main__":
    main()
