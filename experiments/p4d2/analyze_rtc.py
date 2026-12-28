"""P4-D2 Phases C and E analysis (docs/P4D2_PROTOCOL.md section 7): per-policy metrics, per-scenario breakdown,
paired block bootstrap, frozen gates.

  .venv/bin/python experiments/p4d2/analyze_rtc.py <out.json> <rtc_seed*.json> ...
"""
import json
import random
import statistics as st
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import detect as DT  # noqa: E402

BLOCK_S, NBOOT, BOOT_SEED = 30.0, 2000, 4242
POLS = ["LRU", "FIXED", "D1", "D2"]


def pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    k = q * (len(xs) - 1)
    f = int(k)
    return xs[f] if f + 1 >= len(xs) else xs[f] + (xs[f + 1] - xs[f]) * (k - f)


def label_at(samples, lab, t):
    """Label of the sample nearest in time (absolute t)."""
    best, bi = None, None
    for i, s in enumerate(samples):
        d = abs(s["t"] - t)
        if best is None or d < best:
            best, bi = d, i
    return lab[bi] if bi is not None else None


def ideal_map(all_runs):
    """Policy-independent ideal service time: pooled median of (ttft - wait - restore/recompute) is not observable
    per request, so we use the pooled median TTFT-minus-wait of HIT revisits (revisits) and of NEW requests by
    prefix length (first turns), over all runs and policies."""
    hit, new = [], {}
    for r in all_runs:
        for x in r["records"]:
            svc = x["ttft"] - x["wait"]
            if x["kind"] == "hit":
                hit.append(svc)
            elif x["kind"] == "new":
                new.setdefault(r["prefix"][x["sid"]], []).append(svc)
    return {"hit": st.median(hit), "new": {k: st.median(v) for k, v in new.items()}}


def slowdowns(run, ideal):
    out = {}
    for x in run["records"]:
        idl = ideal["new"][run["prefix"][x["sid"]]] if x["kind"] == "new" else ideal["hit"]
        out.setdefault(x["sid"], []).append(x["ttft"] / idl)
    return {k: st.fmean(v) for k, v in out.items()}


def jain(xs):
    xs = list(xs)
    return (sum(xs) ** 2) / (len(xs) * sum(x * x for x in xs)) if xs else None


def policy_metrics(run, ideal, b_cfg):
    rec = run["records"]
    tt = [x["ttft"] for x in rec]
    kinds = {}
    for x in rec:
        kinds[x["kind"]] = kinds.get(x["kind"], 0) + 1
    revisits = [x for x in rec if x["kind"] != "new"]
    samples = run["samples"]
    lab = DT.labels(samples)
    # sheds
    false_sheds, false_ops, press_sheds, orig_false = 0, 0, 0, 0
    rel_fp, rel_freed = 0.0, 0.0
    for sh in run["sheds"]:
        if sh["fp_before"] is not None and sh["fp_after"] is not None and sh["freed_mb"] > 0:
            rel_fp += sh["fp_before"] - sh["fp_after"]; rel_freed += sh["freed_mb"]
        if sh["b"] < b_cfg - 1e-6:
            press_sheds += 1
            t = run["t0"] + sh["el"]
            y = label_at(samples, lab, t)
            if y == 0:
                orig_false += 1                                   # original definition (reported, Amendment 1)
                recent = any(l == 1 and t - 12.0 <= s["t"] <= t for s, l in zip(samples, lab))
                if not recent:
                    false_sheds += 1; false_ops += len(sh["ops"])
    det = {}
    for name, key in (("D1", "d1_on"), ("D2", "d2_on")):
        on = [bool(s.get(key)) for s in samples]
        det[name] = DT.evaluate(samples, on, [0.25 if a else 1.0 for a in on])
    sl = slowdowns(run, ideal)
    dec = sorted(run.get("dec_s") or [0.0])
    dc = sorted(run.get("det_cost_s") or [0.0])
    sw = [s["swap_mb"] for s in samples]
    return {"n": len(rec), "unserved": run["n_unserved"], "p50_ttft": pct(tt, .5), "p95_ttft": pct(tt, .95),
            "mean_ttft": st.fmean(tt), "p50_done": pct([x["done"] for x in rec], .5),
            "p95_done": pct([x["done"] for x in rec], .95), "kinds": kinds,
            "hit_rate": sum(1 for x in revisits if x["kind"] == "hit") / max(1, len(revisits)),
            "store_gb": run["store_bytes_written"] / 1e9, "n_sheds": len(run["sheds"]), "press_sheds": press_sheds,
            "false_sheds": false_sheds, "false_shed_ops": false_ops, "false_sheds_orig_def": orig_false,
            "release_ratio": rel_fp / rel_freed if rel_freed else None, "freed_mb": rel_freed,
            "silent_wrong": sum(1 for x in rec if x.get("fp_ok") is False),
            "restores_checked": sum(1 for x in rec if x.get("fp_ok") is not None),
            "failed": sum(1 for x in rec if x["kind"] == "recompute_fail"),
            "jain": jain(sl.values()), "worst_slowdown": max(sl.values()), "max_wait": max(x["wait"] for x in rec),
            "dec_p99_ms": 1000 * pct(dec, .99), "det_p99_ms": 1000 * pct(dc, .99),
            "swap_growth_mb": (max(sw) - sw[0]) if sw else None, "max_pressure": max(s["pressure"] for s in samples),
            "abort": run["abort"], "detection_online": det}


def response(run, b_cfg):
    """C2/C3 for the D2 policy: per non-burst event, time from reaching 1 GiB to budget at B_min, and from release to
    budget back at B_cfg (budget trace), and resident <= budget at the next controller step."""
    samples = run["samples"]
    lab = DT.labels(samples)
    ev = DT.events(samples, lab)
    bt = [(run["t0"] + el, b, res) for (el, b, res) in run["budget_trace"]]
    out = []
    for e in ev:
        if e["seg"] == "burst":
            continue
        # budget decision (sampler thread): D2's budget is B_min exactly while its detector is on; D1's is its frac
        key = "d2_on" if run["policy"] == "D2" else None
        t_min = next((s["t"] for s in samples if s["t"] >= e["t_cmd"] and
                      ((s.get("d2_on") if key else (s.get("d1_frac") or 1) <= 0.25 + 1e-9))), None)
        t_step = next((t for (t, b, r) in bt if t >= e["t_cmd"] and b <= 0.25 * b_cfg + 1e-6), None)
        t_back = next((t for (t, b, r) in bt if t >= e["t_rel"] and b >= b_cfg - 1e-6), None)
        over = [(t, b, r) for (t, b, r) in bt if e["t_pos"] + 3.0 <= t <= e["t_rel"] and r > b + 1e-6]
        out.append({"seg": e["seg"], "to_min_s": (t_min - e["t_pos"]) if t_min else None,
                    "to_shed_step_s": (t_step - e["t_pos"]) if t_step else None,
                    "to_min_from_cmd_s": (t_min - e["t_cmd"]) if t_min else None,
                    "back_s": (t_back - e["t_rel"]) if t_back else None, "over_steps": len(over)})
    return out


def block_boot(runs_by_seed, metric_pair, nboot=NBOOT):
    """Paired block bootstrap: 30 s arrival blocks resampled within seed, the same blocks for both policies."""
    rng = random.Random(BOOT_SEED)
    stats = []
    for _ in range(nboot):
        a_all, b_all = [], []
        for seed, runs in runs_by_seed.items():
            A, B = runs
            nb = int(max(x["t_arr"] for x in A["records"]) // BLOCK_S) + 1
            pick = [rng.randrange(nb) for _ in range(nb)]
            ga, gb = {}, {}
            for x in A["records"]:
                ga.setdefault(int(x["t_arr"] // BLOCK_S), []).append(x)
            for x in B["records"]:
                gb.setdefault(int(x["t_arr"] // BLOCK_S), []).append(x)
            for k in pick:
                a_all += ga.get(k, []); b_all += gb.get(k, [])
        v = metric_pair(a_all, b_all)
        if v is not None:
            stats.append(v)
    stats.sort()
    return [pct(stats, .025), pct(stats, .975)]


def p95_ratio(a, b):
    pa, pb = pct([x["ttft"] for x in a], .95), pct([x["ttft"] for x in b], .95)
    return pa / pb if pb else None


def main():
    out = sys.argv[1]
    data = [json.load(open(f)) for f in sys.argv[2:]]
    b_cfg = data[0]["b_cfg_mb"]
    runs = {}
    for d in data:
        for r in d["runs"]:
            r["prefix"] = d["trace_prefix"]
            runs.setdefault(d["seed"], {})[r["policy"]] = r
    allr = [r for s_ in runs.values() for r in s_.values()]
    ideal = ideal_map(allr)
    res = {"seeds": sorted(runs), "b_cfg_mb": b_cfg, "ideal": ideal, "per_seed": {}, "pooled": {}, "paired": {},
           "response_D2": {}, "scenario": {}}
    for seed, rs in runs.items():
        res["per_seed"][seed] = {p: policy_metrics(r, ideal, b_cfg) for p, r in rs.items()}
        if "D2" in rs:
            res["response_D2"][seed] = response(rs["D2"], b_cfg)
        if "D1" in rs:
            res.setdefault("response_D1", {})[seed] = response(rs["D1"], b_cfg)
    # pooled per policy
    for p in POLS:
        rr = [runs[s_][p] for s_ in runs if p in runs[s_]]
        if not rr:
            continue
        recs = [x for r in rr for x in r["records"]]
        ms = [res["per_seed"][s_][p] for s_ in runs if p in runs[s_]]
        sl = {}
        for r in rr:
            for k, v in slowdowns(r, ideal).items():
                sl[(id(r), k)] = v
        res["pooled"][p] = {"n": len(recs), "p50_ttft": pct([x["ttft"] for x in recs], .5),
                            "p95_ttft": pct([x["ttft"] for x in recs], .95),
                            "p50_done": pct([x["done"] for x in recs], .5), "p95_done": pct([x["done"] for x in recs], .95),
                            "store_gb": sum(m["store_gb"] for m in ms), "false_sheds": sum(m["false_sheds"] for m in ms),
                            "false_shed_ops": sum(m["false_shed_ops"] for m in ms),
                            "false_sheds_orig_def": sum(m["false_sheds_orig_def"] for m in ms),
                            "press_sheds": sum(m["press_sheds"] for m in ms), "n_sheds": sum(m["n_sheds"] for m in ms),
                            "silent_wrong": sum(m["silent_wrong"] for m in ms), "failed": sum(m["failed"] for m in ms),
                            "unserved": sum(m["unserved"] for m in ms),
                            "restores_checked": sum(m["restores_checked"] for m in ms),
                            "hit_rate": st.fmean(m["hit_rate"] for m in ms), "jain": jain(sl.values()),
                            "jain_per_seed_mean": st.fmean(m["jain"] for m in ms),
                            "max_wait": max(m["max_wait"] for m in ms), "worst_slowdown": max(m["worst_slowdown"] for m in ms),
                            "dec_p99_ms": max(m["dec_p99_ms"] for m in ms), "det_p99_ms": max(m["det_p99_ms"] for m in ms),
                            "release_ratio": (sum((m["release_ratio"] or 0) * m["freed_mb"] for m in ms) /
                                              max(1e-9, sum(m["freed_mb"] for m in ms))) if any(m["freed_mb"] for m in ms) else None,
                            "freed_mb": sum(m["freed_mb"] for m in ms),
                            "kinds": {k: sum(m["kinds"].get(k, 0) for m in ms) for k in ("hit", "restore", "partial", "recompute", "recompute_fail", "new")},
                            "swap_growth_max_mb": max(m["swap_growth_mb"] or 0 for m in ms),
                            "max_pressure": max(m["max_pressure"] for m in ms), "aborts": [m["abort"] for m in ms if m["abort"]]}
        for nm in ("D1", "D2"):
            dd = [m["detection_online"][nm] for m in ms]
            res["pooled"][p]["online_" + nm] = {
                "false_episodes": sum(x["false_episodes"] for x in dd), "fp": sum(x["fp"] for x in dd),
                "tn": sum(x["tn"] for x in dd), "tp": sum(x["tp"] for x in dd), "fn": sum(x["fn"] for x in dd),
                "event_tpr": st.fmean(x["event_tpr"] for x in dd if x["event_tpr"] is not None) if any(x["event_tpr"] is not None for x in dd) else None}
    # paired comparisons
    def pair(a, b):
        return {s_: (runs[s_][a], runs[s_][b]) for s_ in runs if a in runs[s_] and b in runs[s_]}
    for a, b in (("D2", "D1"), ("D2", "FIXED"), ("D2", "LRU"), ("D1", "FIXED"), ("FIXED", "LRU")):
        pr = pair(a, b)
        if not pr:
            continue
        pa = [x for (A, B) in pr.values() for x in A["records"]]
        pb = [x for (A, B) in pr.values() for x in B["records"]]
        ent = {"p95_ratio": p95_ratio(pa, pb), "p95_ci": block_boot(pr, p95_ratio),
               "per_seed_p95": {s_: p95_ratio(A["records"], B["records"]) for s_, (A, B) in pr.items()}}
        ga = sum(A["store_bytes_written"] for (A, B) in pr.values())
        gb = sum(B["store_bytes_written"] for (A, B) in pr.values())
        ent["bytes_ratio"] = ga / gb if gb else None

        # bytes bootstrap: offload bytes attributed to 30 s blocks of the run clock
        rng = random.Random(BOOT_SEED + 1)
        bl = {}
        for s_, (A, B) in pr.items():
            fa, fb = {}, {}
            for sh in A["sheds"]:
                fa[int(sh["el"] // BLOCK_S)] = fa.get(int(sh["el"] // BLOCK_S), 0) + sum(o["bytes"] for o in sh["ops"])
            for sh in B["sheds"]:
                fb[int(sh["el"] // BLOCK_S)] = fb.get(int(sh["el"] // BLOCK_S), 0) + sum(o["bytes"] for o in sh["ops"])
            nb = int(max(max(fa or {0: 0}), max(fb or {0: 0}))) + 1
            bl[s_] = (fa, fb, nb)
        bs = []
        for _ in range(NBOOT):
            sa = sb = 0
            for s_, (fa, fb, nb) in bl.items():
                for k in [rng.randrange(nb) for _ in range(nb)]:
                    sa += fa.get(k, 0); sb += fb.get(k, 0)
            if sb:
                bs.append(sa / sb)
        bs.sort()
        ent["bytes_ci"] = [pct(bs, .025), pct(bs, .975)] if bs else None
        res["paired"][f"{a}/{b}"] = ent
    # scenario breakdown (Phase C) for every policy
    for seed, rs in runs.items():
        for p, r in rs.items():
            for x in r["records"]:
                k = (p, x["seg"])
                res["scenario"].setdefault(f"{p}|{x['seg']}", []).append(x["ttft"])
            for s_ in r["samples"]:
                pass
    res["scenario"] = {k: {"n": len(v), "p50": pct(v, .5), "p95": pct(v, .95)} for k, v in res["scenario"].items()}
    seg_mem = {}
    for seed, rs in runs.items():
        for p, r in rs.items():
            for s_ in r["samples"]:
                e = seg_mem.setdefault(f"{p}|{s_['seg']}", {"fp": [], "press": 0, "head": [], "freed": 0.0})
                e["fp"].append(s_["fp_mb"]); e["head"].append(s_["headroom_mb"]); e["press"] = max(e["press"], s_["pressure"])
            for sh in r["sheds"]:
                seg_mem.setdefault(f"{p}|{sh['seg']}", {"fp": [], "press": 0, "head": [], "freed": 0.0})["freed"] += sh["freed_mb"]
    res["scenario_mem"] = {k: {"fp_med": pct(v["fp"], .5), "headroom_p5": pct(v["head"], .05), "max_pressure": v["press"],
                               "freed_mb": v["freed"]} for k, v in seg_mem.items()}
    # gates
    P, PR = res["pooled"], res["paired"]
    resp = [e for v in res["response_D2"].values() for e in v]
    g = {}
    if "D2" in P:
        g["C1_no_false_shed"] = P["D2"]["false_sheds"] == 0
        g["C2_response"] = (all(e["to_min_s"] is not None and e["to_min_s"] <= 3.0 and e["over_steps"] == 0 for e in resp)
                            and bool(resp) and (P["D2"]["release_ratio"] or 0) >= 0.5)
        g["C3_recovery"] = all(e["back_s"] is not None and e["back_s"] <= 12.0 for e in resp) and bool(resp)
        if "D2/D1" in PR:
            g["E1_latency_vs_D1"] = PR["D2/D1"]["p95_ci"][1] is not None and PR["D2/D1"]["p95_ci"][1] <= 1.10
            g["E3_writes"] = (PR["D2/D1"]["bytes_ratio"] is not None and PR["D2/D1"]["bytes_ratio"] <= 0.8
                              and PR["D2/D1"]["bytes_ci"] is not None and PR["D2/D1"]["bytes_ci"][1] < 1.0)
        if "D2/FIXED" in PR:
            g["E2_latency_vs_fixed"] = PR["D2/FIXED"]["p95_ci"][1] is not None and PR["D2/FIXED"]["p95_ci"][1] <= 1.10
        if "LRU" in P:
            g["E4_fairness"] = P["D2"]["jain"] >= P["LRU"]["jain"] - 0.05 and P["D2"]["max_wait"] <= 1.25 * P["LRU"]["max_wait"]
        g["E5_correctness"] = all(P[p]["silent_wrong"] == 0 and P[p]["failed"] == 0 and P[p]["unserved"] == 0 for p in P)
        g["E6_overhead"] = P["D2"]["det_p99_ms"] <= 0.5 and P["D2"]["dec_p99_ms"] <= 2.0
        g["E7_safety"] = all(not P[p]["aborts"] and P[p]["swap_growth_max_mb"] <= 256 for p in P) and \
            not any(d.get("cotenant_safety") for d in data)
        n_seeds = len([s_ for s_ in runs if "D2" in runs[s_]])
        if n_seeds < 2:
            g["reaction"] = "INCONCLUSIVE"
        elif all(g.get(k) for k in ("C1_no_false_shed", "C2_response", "C3_recovery", "E1_latency_vs_D1",
                                     "E2_latency_vs_fixed", "E3_writes", "E4_fairness", "E5_correctness",
                                     "E6_overhead", "E7_safety")):
            g["reaction"] = "GO"
        elif all(g.get(k) for k in ("C1_no_false_shed", "C2_response", "E1_latency_vs_D1", "E5_correctness", "E7_safety")):
            g["reaction"] = "CONDITIONAL GO"
        elif not all(g.get(k) for k in ("C1_no_false_shed", "C2_response", "E5_correctness", "E7_safety")):
            g["reaction"] = "NO-GO"
        else:
            g["reaction"] = "INCONCLUSIVE (E1 failed with C1, C2, E5, E7 passing: not covered by the frozen table)"
    res["gates"] = g
    json.dump(res, open(out, "w"), indent=1, default=str)
    for p in P:
        x = P[p]
        print(f"{p:6s} n={x['n']} p50={x['p50_ttft']:.3f} p95={x['p95_ttft']:.3f} GB={x['store_gb']:.2f} sheds={x['n_sheds']} "
              f"press={x['press_sheds']} false={x['false_sheds']} hit={x['hit_rate']:.2f} jain={x['jain']:.3f} "
              f"maxwait={x['max_wait']:.2f} wrong={x['silent_wrong']}/{x['restores_checked']} kinds={x['kinds']}")
    for k, v in PR.items():
        print(k, {kk: v[kk] for kk in ("p95_ratio", "p95_ci", "bytes_ratio", "bytes_ci")})
    print(json.dumps(g))
    print("response_D2", json.dumps(res["response_D2"]))


if __name__ == "__main__":
    main()
