"""P4-D5 frozen analysis (docs/P4D5_PROTOCOL.md section 8): per-run metrics, matched ratios with paired block bootstrap
(P4-D3 analyze_alloc.ratio_ci: 30 s arrival blocks, 2,000 resamples, seed 4242) and the frozen decisions.

  .venv/bin/python experiments/p4d5/analyze5.py [--dir results/p4d5/primary] [--seeds 81,82,83]
        [--fault results/p4d5/fault/fault.json] [--phasee results/p4d5/phasee] [--out analysis.json]
"""
from __future__ import annotations

import json
import os
import statistics as stt
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4d3"))
import analyze_alloc as AA  # noqa: E402

q, matched, ratio_ci, qr, thr = AA.q, AA.matched, AA.ratio_ci, AA.qr, AA.thr
STATICS = ("CAP6", "LRU512", "OFF512")
MARGIN_MB = 4608.0
KV_MATERIAL_MB = 1024.0
JAIN_MIN, MAXWAIT_MAX = 0.80, 60.0
P95_STATIC_HI = 1.25
WRITES_MAX = 3e9


def jain(xs):
    xs = list(xs)
    return (sum(xs) ** 2) / (len(xs) * sum(x * x for x in xs)) if xs else None


def run_metrics(run):
    R, Sm = run["records"], run["samples"]
    m = {"policy": run["policy"], "trip": run["abort"] is not None, "abort": run["abort"], "served": len(R),
         "n": run["n_requests"], "all_served": len(R) == run["n_requests"]}
    hs = [s["headroom_mb"] for s in Sm if s.get("headroom_mb") is not None]
    m["min_headroom"] = min(hs) if hs else None
    j = min(range(len(Sm)), key=lambda i: Sm[i]["headroom_mb"]) if hs else None
    m["live_kv_at_min_mb"] = Sm[j].get("seg_live_kv_mb") if j is not None else None
    m["live_kv_at_trip_mb"] = run["abort"].get("live_kv_mb") if run["abort"] else None
    sw = [s["swap_mb"] for s in Sm]
    m["swap_growth_mb"] = (max(sw) - sw[0]) if sw else None
    m["warn_s"] = 0.25 * sum(1 for s in Sm if s["pressure"] >= 2)
    tt = [r["ttft"] for r in R]
    m["p50_ttft"], m["p95_ttft"] = q(tt, 0.5), q(tt, 0.95)
    m["mean_ttft"] = stt.fmean(tt) if tt else None
    m["goodput_tok_s"] = sum(r["n_tokens"] for r in R) / sum(r["service_s"] for r in R) if R else None
    m["hits"] = sum(1 for r in R if r["hit"] == "hit")
    m["misses"] = sum(1 for r in R if r["hit"] == "miss")
    m["revisits"] = m["hits"] + m["misses"]
    m["hit_rate"] = m["hits"] / m["revisits"] if m["revisits"] else None
    m["restores"] = sum(1 for r in R if (r["miss"] or "").startswith("restore"))
    m["recomputes"] = sum(1 for r in R if (r["miss"] or "").startswith("recompute"))
    m["fallbacks"] = sum(1 for r in R if r["miss"] in ("recompute_fallback", "restore_partial"))
    m["miss_s_total"] = sum(r["miss_s"] for r in R)
    m["recompute_s_total"] = sum(r["miss_s"] for r in R if (r["miss"] or "").startswith("recompute"))
    m["restore_s_total"] = sum(r["miss_s"] for r in R if (r["miss"] or "").startswith("restore"))
    m["store_bytes"] = run["store_bytes_written"]
    sl = {}
    for r in R:
        sl.setdefault(r["sid"], []).append(r["ttft"] / max(1e-3, r["turn_s"]))
    m["jain"] = jain(stt.fmean(v) for v in sl.values()) if sl else None
    m["max_wait"] = max((r["wait"] for r in R), default=None)
    m["fp_max"] = max((s["fp_mb"] for s in Sm if s.get("fp_mb") is not None), default=None)
    m["live_kv_max_mb"] = max([r["live_kv_mb"] for r in R] + [s.get("seg_live_kv_mb") or 0 for s in Sm], default=None)
    m["states_max"] = max((r["n_resident"] for r in R), default=None)
    m["active_max_mb"] = max((s["mx_active_mb"] for s in Sm if s.get("mx_active_mb") is not None), default=None)
    cs = [s["mx_cache_mb"] for s in Sm if s.get("mx_cache_mb") is not None]
    m["cache_p95_mb"], m["cache_max_mb"] = q(cs, 0.95), max(cs, default=None)
    m["silent_wrong"] = sum(1 for r in R if r.get("fp_ok") is False)
    m["restores_checked"] = sum(1 for r in R if r.get("fp_ok") is not None)
    m["fpchecks"] = (sum(1 for x in run["fpchecks"] if x["ok"]), len(run["fpchecks"]))
    m["probe_total_s"] = run["probe"]["total_s"]
    m["thermal_max"] = max((lv for _, lv in run["thermal"] if lv is not None), default=None)
    return m


def load(d, seeds, tag="pol_s"):
    data = {}
    for s in seeds:
        p = os.path.join(d, f"{tag}{s}.json")
        if os.path.exists(p):
            data[s] = json.load(open(p))
    return data


def by_pol(data):
    out = {}
    for s, d in data.items():
        for r in d["runs"]:
            out.setdefault(r["policy"], {})[s] = r
    return out


def mean_ttft_both_miss(pairs):
    a = [x for x, y in pairs if x["hit"] == "miss" and y["hit"] == "miss"]
    b = [y for x, y in pairs if x["hit"] == "miss" and y["hit"] == "miss"]
    return (stt.fmean(r["ttft"] for r in b) / stt.fmean(r["ttft"] for r in a)) if a else None, len(a)


def token_agreement(pairs):
    return sum(1 for a, b in pairs if a["toks"] == b["toks"]) / len(pairs) if pairs else None


def kv_rule(P, M, seeds):
    """K-a / K-b / K-c on one set of seeds (primary, or a single Phase E variant)."""
    unb = [s for s in seeds if s in P.get("UNB", {})]
    hit = [s for s in unb if M["UNB"][s]["trip"] or (M["UNB"][s]["min_headroom"] or 0) < MARGIN_MB]
    kb = all(max(M["UNB"][s]["live_kv_at_min_mb"] or 0, M["UNB"][s]["live_kv_at_trip_mb"] or 0) >= KV_MATERIAL_MB for s in hit) and bool(hit)
    kc = bool(hit) and all(any((s in M.get(p, {})) and not M[p][s]["trip"] and (M[p][s]["min_headroom"] or 0) >= MARGIN_MB
                               for p in STATICS) for s in hit)
    return {"n_seeds": len(unb), "ka_seeds": hit, "ka": len(hit) >= 2, "kb": kb, "kc": kc}


def analyse(data, fault=None, phasee=None):
    P = by_pol(data)
    seeds = sorted(data)
    M = {p: {s: run_metrics(r) for s, r in v.items()} for p, v in P.items()}
    out = {"seeds": seeds, "metrics": M, "ratios": {}, "gates": {}}
    # matched ratios vs UNB and OFF512 vs LRU512
    for p in STATICS + tuple(x for x in P if x not in STATICS + ("UNB",)):
        if p not in P or "UNB" not in P:
            continue
        prs = {s: matched(P["UNB"][s], P[p][s]) for s in seeds if s in P[p] and s in P["UNB"]}
        allp = [x for v in prs.values() for x in v]
        out["ratios"][p] = {"p50": ratio_ci(prs, qr(0.5)), "p95": ratio_ci(prs, qr(0.95)), "goodput": ratio_ci(prs, thr),
                            "n_matched": len(allp), "token_agreement": token_agreement(allp)}
    if "OFF512" in P and "LRU512" in P:
        prs = {s: matched(P["LRU512"][s], P["OFF512"][s]) for s in seeds if s in P["OFF512"] and s in P["LRU512"]}
        allp = [x for v in prs.values() for x in v]
        mm, nm = mean_ttft_both_miss(allp)
        out["ratios"]["OFF512_vs_LRU512"] = {"p95": ratio_ci(prs, qr(0.95)), "p50": ratio_ci(prs, qr(0.5)),
                                             "goodput": ratio_ci(prs, thr), "miss_mean_ratio": mm, "n_both_miss": nm,
                                             "token_agreement": token_agreement(allp)}
    G = out["gates"]
    # (1) KV scaling
    kp = kv_rule(P, M, seeds)
    G["kv_primary"] = kp
    kv = "INCONCLUSIVE" if kp["n_seeds"] < 2 else ("GO" if kp["ka"] and kp["kb"] and kp["kc"] else
                                                   ("CONDITIONAL GO" if kp["kb"] and kp["kc"] and len(kp["ka_seeds"]) == 1 else "NO-GO"))
    G["kv_phasee"] = {}
    if phasee and kv == "NO-GO":
        for var, dd in phasee.items():
            PE = by_pol(dd); ME = {p: {s: run_metrics(r) for s, r in v.items()} for p, v in PE.items()}
            ke = kv_rule(PE, ME, sorted(dd))
            ke["ka_single"] = len(ke["ka_seeds"]) >= 1
            G["kv_phasee"][var] = ke
            if ke["ka_single"] and ke["kb"] and ke["kc"]:
                kv = "CONDITIONAL GO"
    G["kv_scaling"] = kv
    # (2) static management
    st_pass = {}
    for p in STATICS:
        if p not in M:
            continue
        ms = [M[p][s] for s in seeds if s in M[p]]
        full = len(ms) == len(seeds)
        c = {"i": full and all(not m["trip"] for m in ms), "ii": all((m["swap_growth_mb"] or 0) < 64 for m in ms),
             "iii": full and all(m["all_served"] for m in ms), "iv": all(m["silent_wrong"] == 0 for m in ms),
             "v": all((m["jain"] or 0) >= JAIN_MIN and (m["max_wait"] or 1e9) <= MAXWAIT_MAX for m in ms)}
        r95 = out["ratios"].get(p, {}).get("p95", {})
        c["vi"] = (not r95.get("NE", True)) and r95.get("hi") is not None and r95["hi"] <= P95_STATIC_HI
        c["writes_mean"] = stt.fmean(m["store_bytes"] for m in ms) if ms else None
        st_pass[p] = c
    G["static_checks"] = st_pass
    passing = [p for p, c in st_pass.items() if all(c[k] for k in ("i", "ii", "iii", "iv", "v"))]
    if any(all(c[k] for k in ("i", "ii", "iii", "iv", "v", "vi")) for c in st_pass.values()):
        G["static"] = "GO"
    elif passing:
        G["static"] = "CONDITIONAL GO"
    elif any(all(c[k] for k in ("i", "ii", "iii", "iv")) for c in st_pass.values()):
        G["static"] = "CONDITIONAL GO"
    else:
        G["static"] = "NO-GO"

    def p95pt(p):
        v = out["ratios"].get(p, {}).get("p95", {})
        return v.get("point") if v.get("point") is not None else 1e9
    best = sorted(passing, key=lambda p: (p95pt(p), st_pass[p]["writes_mean"] or 0))
    G["best_static"] = best[0] if best else None
    # (2b) offload vs recompute
    o = out["ratios"].get("OFF512_vs_LRU512")
    if o and "OFF512" in M:
        ms = [M["OFF512"][s] for s in seeds if s in M["OFF512"]]
        rest_ok = all(m["silent_wrong"] == 0 and m["restores_checked"] == m["restores"] - sum(
            1 for r in P["OFF512"][s]["records"] if r["miss"] == "restore_partial") for s, m in zip(seeds, ms))
        G["offload_beats_recompute"] = {
            "p95_hi_lt_1": (not o["p95"].get("NE", True)) and o["p95"]["hi"] < 1.0,
            "miss_mean_le_half": o["miss_mean_ratio"] is not None and o["miss_mean_ratio"] <= 0.5,
            "restores_verified": rest_ok, "writes_le_3GB": stt.fmean(m["store_bytes"] for m in ms) <= WRITES_MAX}
        G["offload_beats_recompute"]["result"] = all(G["offload_beats_recompute"].values())
    # (3) adaptive necessity
    n1 = kv in ("GO", "CONDITIONAL GO")
    n2 = False
    if G["best_static"] is None:
        n2 = True
    else:
        b = out["ratios"][G["best_static"]]
        n2 = ((not b["p95"].get("NE", True)) and b["p95"]["lo"] > 1.10) or \
             ((not b["goodput"].get("NE", True)) and b["goodput"]["hi"] < 0.95) or \
             (st_pass[G["best_static"]]["writes_mean"] or 0) > WRITES_MAX
    G["N1"], G["N2"] = n1, n2
    G["phase_d_entered"] = n1 and n2
    G["adaptive"] = "NO-GO" if not (n1 and n2) else "PENDING (Phase D)"
    # (4) recovery correctness
    allruns = [r for d in data.values() for r in d["runs"]]
    r1 = all(run_metrics(r)["silent_wrong"] == 0 for r in allruns)
    r3 = all(x["ok"] for r in allruns for x in r["fpchecks"])
    r4 = all(x["ok"] for d in data.values() for x in d["weights_fp_checks"])
    agr = [out["ratios"][p]["token_agreement"] for p in STATICS if p in out["ratios"] and out["ratios"][p]["token_agreement"] is not None]
    r5 = all(a >= 0.95 for a in agr) if agr else None
    r2 = None
    if fault:
        cs = fault["cases"]
        r2 = all(c["detected"] or c["case"] == "none" for c in cs) and all(c["continuation_equal_reference"] for c in cs) \
            and any(not (c["fp_equal_offload"] and c["continuation_equal_reference"]) for c in fault["control"]) and fault["weights_ok"]
    G["recovery_checks"] = {"R1": r1, "R2": r2, "R3": r3, "R4": r4, "R5": r5, "token_agreement": agr}
    if not (r1 and r4) or r2 is False:
        G["recovery"] = "NO-GO"
    elif r2 is None or r3 is False:
        G["recovery"] = "INCONCLUSIVE"
    elif r5 is False:
        G["recovery"] = "CONDITIONAL GO"
    else:
        G["recovery"] = "GO"
    # (5) overall
    if G["adaptive"] == "GO":
        G["overall"] = "GO"
    elif G["adaptive"] == "CONDITIONAL GO":
        G["overall"] = "CONDITIONAL GO"
    elif G["adaptive"] == "NO-GO" and G["static"] in ("GO", "CONDITIONAL GO"):
        G["overall"] = "NO-GO"
    else:
        G["overall"] = "INCONCLUSIVE"
    return out


def main():
    a = sys.argv
    d = a[a.index("--dir") + 1] if "--dir" in a else "results/p4d5/primary"
    seeds = [int(x) for x in (a[a.index("--seeds") + 1] if "--seeds" in a else "81,82,83").split(",")]
    fault = json.load(open(a[a.index("--fault") + 1])) if "--fault" in a else None
    phasee = None
    if "--phasee" in a:
        pe = a[a.index("--phasee") + 1]
        phasee = {}
        for f in sorted(os.listdir(pe)):
            if f.startswith("pol_") and f.endswith(".json"):
                dd = json.load(open(os.path.join(pe, f)))
                phasee[f"{dd['workload']}_{dd['seed']}"] = {dd["seed"]: dd}
    data = load(d, seeds)
    out = analyse(data, fault, phasee)
    op = a[a.index("--out") + 1] if "--out" in a else os.path.join(d, "analysis.json")
    json.dump(out, open(op, "w"), indent=1, default=str)
    for p, ms in out["metrics"].items():
        for s, m in ms.items():
            print(p, s, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in m.items()
                         if k in ("trip", "served", "n", "min_headroom", "live_kv_at_min_mb", "live_kv_max_mb", "p50_ttft",
                                  "p95_ttft", "hit_rate", "restores", "recomputes", "store_bytes", "jain", "max_wait",
                                  "silent_wrong", "states_max")})
    for p, r in out["ratios"].items():
        print(p, {k: (v if not isinstance(v, dict) else {kk: (round(vv, 3) if isinstance(vv, float) else vv) for kk, vv in v.items()}) for k, v in r.items()})
    print(json.dumps(out["gates"], indent=1, default=str))


if __name__ == "__main__":
    main()
