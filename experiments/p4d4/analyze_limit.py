"""P4-D4 Phases C and E analysis (docs/P4D4_PROTOCOL.md sections 7-8): per-run metrics, enforcement E1, stability
M1-M3, latency L1-L3 / T1 on W2 matched requests, correctness K, the selection rule and the five decisions.

  .venv/bin/python experiments/p4d4/analyze_limit.py --dir results/p4d4/primary --seeds 71,72,73 [--char results/p4d4/char/analysis.json] [--phasec results/p4d4/phasec/analysis.json]
  .venv/bin/python experiments/p4d4/analyze_limit.py --dir results/p4d4/phasec --seeds 61 --describe

Matching, bootstrap and ratio statistics are the P4-D3 functions (experiments/p4d3/analyze_alloc.py), unchanged.
"""
from __future__ import annotations

import json
import os
import statistics as stt
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4d3"))
import analyze_alloc as AA  # noqa: E402

q, matched, ratio_ci, qr, thr = AA.q, AA.matched, AA.ratio_ci, AA.qr, AA.thr
LIMITS = {"C256": 256.0, "C512": 512.0, "C1024": 1024.0, "C2048": 2048.0}
CFGS = ("default",) + tuple(LIMITS)
CO = ("mod", "burst", "sust")
ALLOW_MB, TRIM_MB, TRIM_SHARE = 1152.0, 64.0, 0.95
M3_W1_MB, M3_W2_SLACK_MB, M1_GAIN_MB = 4608.0, 256.0, 1024.0


def run_metrics(run):
    S = run["samples"]
    L = LIMITS.get(run["config"])
    m = {"workload": run["workload"], "config": run["config"], "trip": run["abort"] is not None, "abort": run["abort"],
         "n_served": len(run["records"]), "n_requests": run["n_requests"], "wall_s": run["wall_s"], "cpu_s": run["cpu_s"]}
    m["swap_growth_mb"] = (S[-1]["swap_mb"] - S[0]["swap_mb"]) if S else None
    m["warn_s"] = 0.25 * sum(1 for s in S if s["pressure"] >= 2)
    m["headroom_min_mb"] = min((s["headroom_mb"] for s in S), default=None)
    m["headroom_p05_mb"] = q([s["headroom_mb"] for s in S], 0.05)
    cs = [s["mx_cache_mb"] for s in S if s.get("mx_cache_mb") is not None]
    m["cache_p50_mb"], m["cache_p95_mb"], m["cache_max_4hz_mb"] = q(cs, 0.5), q(cs, 0.95), max(cs, default=None)
    m["active_max_mb"] = max((s["mx_active_mb"] for s in S if s.get("mx_active_mb") is not None), default=None)
    m["fp_p50_mb"], m["fp_max_mb"] = q([s["fp_mb"] for s in S], 0.5), max((s["fp_mb"] for s in S), default=None)
    m["mx_peak_mb"] = run.get("mx_peak_mb")
    trk = max((v.get("cache_max_mb") or 0 for v in run["tracker"].values()), default=0.0)
    bnd = max((max(r["cache_before_mb"], r["cache_after_mb"]) for r in run["records"]), default=0.0)
    m["cache_max_read_mb"] = max(trk, bnd, m["cache_max_4hz_mb"] or 0)
    if L is not None:
        m["E1a"] = m["cache_max_read_mb"] <= L + ALLOW_MB
        m["E1b_share"] = sum(1 for c in cs if c <= L + TRIM_MB) / len(cs) if cs else None
    # competitor exposure: seconds with co-tenant held >= 0.5 x target, per block; time to 90% (actual timing)
    exp = {}
    for sg in CO:
        exp[sg] = 0.25 * sum(1 for s in S if s.get("seg") == sg and (s.get("co_target_mb") or 0) > 0
                             and (s.get("co_held_mb") or 0) >= 0.5 * s["co_target_mb"])
    m["exposure_s"] = exp
    m["co_reach_s"] = run.get("co_reach_s")
    m["segs_reached"] = sorted({s.get("seg") for s in S if s.get("seg")})
    m["fpchecks"] = {"n": len(run["fpchecks"]), "ok": sum(1 for f in run["fpchecks"] if f["ok"])}
    rec = run["records"]
    m["wait_max_s"] = max((r["wait"] for r in rec), default=None)
    m["wait_gt5_share"] = (sum(1 for r in rec if r["wait"] > 5) / len(rec)) if rec else None
    m["ttft_p50_s"], m["ttft_p95_s"] = q([r["ttft"] for r in rec], 0.5), q([r["ttft"] for r in rec], 0.95)
    m["throughput_tok_s"] = (sum(r["n_tokens"] for r in rec) / sum(r["service_s"] for r in rec)) if rec else None
    m["kinds"] = {k: sum(1 for r in rec if r["kind"] == k) for k in ("new", "turn", "recompute")}
    gp = [u for (_, u) in run["gpu"] if u is not None]
    m["gpu_util_mean"] = stt.mean(gp) if gp else None
    m["cotenant_safety"] = run.get("cotenant_safety")
    th = [lv for (_, lv) in run.get("thermal", []) if lv is not None]
    m["thermal_mean"] = stt.mean(th) if th else None
    m["thermal_max"] = max(th) if th else None
    m["probe_s"] = (run.get("probe") or {}).get("total_s")
    m["safety_clear_mb"] = (run["safety_clear"] or {}).get("cache_before_mb") if run.get("safety_clear") else None
    return m


def load(d, seeds, prefix="limit_s"):
    data = {}
    for s in seeds:
        p = os.path.join(d, f"{prefix}{s}.json")
        if not os.path.exists(p):
            continue
        o = json.load(open(p))
        data[s] = {"o": o, "r": {}, "m": {}}
        for run in o["runs"]:
            key = (run["workload"], run["config"])
            data[s]["r"][key] = run
            data[s]["m"][key] = run_metrics(run)
    return data


def svc_ratio(A, B):
    rs = sorted(b["service_s"] / max(1e-9, a["service_s"]) for a, b in zip(A, B))
    return rs[len(rs) // 2]


def correctness(data):
    mism, n = [], 0
    for s, D in data.items():
        by_w = {}
        for (w, c), run in D["r"].items():
            by_w.setdefault(w, {})[c] = {r["i"]: r["toks"] for r in run["records"]}
        for w, cfgs in by_w.items():
            names = sorted(cfgs)
            for i, a in enumerate(names):
                for b in names[i + 1:]:
                    for k in set(cfgs[a]) & set(cfgs[b]):
                        n += 1
                        if cfgs[a][k] != cfgs[b][k]:
                            mism.append((s, w, a, b, k))
    fp = [(s, k, m["fpchecks"]) for s, D in data.items() for k, m in D["m"].items()]
    wf = [x for D in data.values() for x in D["o"].get("weights_fp_checks", [])]
    return {"token_pairs": n, "token_mismatches": mism[:20], "n_mismatch": len(mism),
            "fpchecks_n": sum(f[2]["n"] for f in fp), "fpchecks_ok": sum(f[2]["ok"] for f in fp),
            "weights_checks": len(wf), "weights_ok": sum(1 for x in wf if x["ok"]),
            "pass": not mism and n > 0 and all(f[2]["n"] == f[2]["ok"] for f in fp) and all(x["ok"] for x in wf)}


def gates(data, cx, w2):
    seeds = sorted(data)
    g = {}
    # valid seeds: both runs exist (completed or tripped); session stops are recorded in o["session_stop"]
    v1 = [s for s in seeds if ("W1", cx) in data[s]["m"] and ("W1", "default") in data[s]["m"]]
    v2 = [s for s in seeds if (w2, cx) in data[s]["m"] and (w2, "default") in data[s]["m"]]
    tD = sum(data[s]["m"][("W1", "default")]["trip"] for s in v1)
    tX = sum(data[s]["m"][("W1", cx)]["trip"] for s in v1)
    gain = {s: data[s]["m"][("W1", cx)]["headroom_min_mb"] - data[s]["m"][("W1", "default")]["headroom_min_mb"] for s in v1}
    if tD >= 2:
        m1 = tX == 0 and len(v1) >= 2
    else:
        m1 = tX == 0 and len(v1) >= 2 and all(x >= M1_GAIN_MB for x in gain.values())
    g["M1"] = {"valid_seeds": v1, "trips_cx": tX, "trips_default": tD, "headroom_gain_mb": gain, "pass": m1}
    xruns = [data[s]["m"][(w, cx)] for s in seeds for w in ("W1", w2) if (w, cx) in data[s]["m"]]
    g["M2"] = {"swap_growth_mb": [r["swap_growth_mb"] for r in xruns], "warn_s": [r["warn_s"] for r in xruns],
               "pass": bool(xruns) and all(r["swap_growth_mb"] <= 32 and r["warn_s"] <= 5 for r in xruns)}
    w1min = [data[s]["m"][("W1", cx)]["headroom_min_mb"] for s in v1]
    w2cmp = {s: (data[s]["m"][(w2, cx)]["headroom_min_mb"], data[s]["m"][(w2, "default")]["headroom_min_mb"]) for s in v2}
    g["M3"] = {"w1_min_headroom_mb": w1min, "w2_min_headroom_cx_vs_default": w2cmp,
               "pass": bool(w1min) and all(x >= M3_W1_MB for x in w1min) and bool(w2cmp)
               and all(a >= b - M3_W2_SLACK_MB for a, b in w2cmp.values())}
    pr_all = {s: matched(data[s]["r"][(w2, "default")], data[s]["r"][(w2, cx)]) for s in v2}
    ok_co = [s for s in v2 if not data[s]["m"][(w2, "default")]["trip"]]
    pr_co = {s: matched(data[s]["r"][(w2, "default")], data[s]["r"][(w2, cx)], CO) for s in ok_co}
    p95 = ratio_ci(pr_all, qr(0.95))
    g["L1"] = {"p95": p95, "NE": p95["NE"], "pass": (not p95["NE"]) and p95["point"] <= 1.10 and p95["hi"] <= 1.20}
    c95 = ratio_ci(pr_co, qr(0.95)) if len(ok_co) >= 2 else {"n": sum(len(v) for v in pr_co.values()), "NE": True}
    g["L2"] = {"p95": c95, "seeds": ok_co, "NE": c95["NE"],
               "pass": (not c95["NE"]) and c95["point"] <= 1.10 and c95["hi"] <= 1.25}
    t = ratio_ci(pr_all, thr)
    g["T1"] = {"throughput": t, "NE": t["NE"], "pass": (not t["NE"]) and t["point"] >= 0.95 and t["lo"] >= 0.90}
    p50 = ratio_ci(pr_all, qr(0.5))
    g["L3"] = {"p50": p50, "NE": p50["NE"], "pass": (not p50["NE"]) and p50["point"] <= 1.10 and p50["hi"] <= 1.25}
    g["svc_ratio"] = ratio_ci(pr_all, svc_ratio)
    # descriptive: W1 survivors-only matched (never evidence of superiority)
    pr_w1 = {s: matched(data[s]["r"][("W1", "default")], data[s]["r"][("W1", cx)]) for s in v1}
    g["W1_matched_descriptive"] = {"p95": ratio_ci(pr_w1, qr(0.95)), "throughput": ratio_ci(pr_w1, thr)}
    e1 = [data[s]["m"][(w, cx)] for s in seeds for w in ("W1", w2) if (w, cx) in data[s]["m"]]
    g["E1"] = {"E1a": all(r["E1a"] for r in e1), "E1b_min_share": min((r["E1b_share"] for r in e1 if r["E1b_share"] is not None), default=None),
               "max_read_mb": max((r["cache_max_read_mb"] for r in e1), default=None)}
    g["E1"]["E1b"] = g["E1"]["E1b_min_share"] is not None and g["E1"]["E1b_min_share"] >= TRIM_SHARE
    return g


def decide(G, K_all, E1_all, restores):
    stab = {c: G[c]["M1"]["pass"] and G[c]["M2"]["pass"] and G[c]["M3"]["pass"] for c in G}
    valid = max((len(G[c]["M1"]["valid_seeds"]) for c in G), default=0)
    d = {}
    # 1 enforcement
    if all(E1_all[c]["E1a"] for c in LIMITS):
        d["enforcement"] = "GO" if all(E1_all[c]["E1b"] for c in LIMITS) else "CONDITIONAL GO"
    else:
        d["enforcement"] = "NO-GO"
    # 2 stability
    if valid < 2:
        d["stability"] = "INCONCLUSIVE"
    elif any(stab.values()):
        d["stability"] = "GO"
    elif any(G[c]["M1"]["pass"] and G[c]["M2"]["pass"] for c in G):
        d["stability"] = "CONDITIONAL GO"
    else:
        d["stability"] = "NO-GO"
    # 3 latency / throughput
    pool = [c for c in G if stab[c]] or [c for c in G if G[c]["M1"]["pass"] and G[c]["M2"]["pass"]]
    labelled = False
    if not pool:
        pool, labelled = list(G), True
    if any(G[c]["L1"]["pass"] and G[c]["L2"]["pass"] and G[c]["T1"]["pass"] for c in pool):
        d["latency"] = "GO"
    elif any(G[c]["L1"]["pass"] and G[c]["T1"]["pass"] for c in pool):
        d["latency"] = "CONDITIONAL GO"
    elif all(G[c]["L1"]["NE"] or G[c]["T1"]["NE"] for c in pool):
        d["latency"] = "INCONCLUSIVE"
    else:
        d["latency"] = "NO-GO"
    d["latency_judged_on_all_limits"] = labelled
    # 4 correctness
    d["correctness"] = ("INCONCLUSIVE" if restores == 0 else ("GO" if K_all else "NO-GO"))
    # selection
    cand = [c for c in LIMITS if c in G and E1_all[c]["E1a"] and stab[c] and G[c]["L1"]["pass"] and G[c]["T1"]["pass"] and K_all]
    if any(G[c]["L2"]["pass"] for c in cand):
        cand = [c for c in cand if G[c]["L2"]["pass"]]
    sel = max(cand, key=lambda c: LIMITS[c]) if cand else None
    d["candidates"], d["selected"] = cand, sel
    comp = [d["enforcement"], d["stability"], d["latency"], d["correctness"]]
    if d["stability"] == "INCONCLUSIVE":
        d["overall"] = "INCONCLUSIVE"
    elif sel and all(x == "GO" for x in comp):
        d["overall"] = "GO"
    elif sel and not any(x == "NO-GO" for x in comp) and any(x == "CONDITIONAL GO" for x in comp):
        d["overall"] = "CONDITIONAL GO"
    else:
        d["overall"] = "NO-GO"
    return d


def main():
    a = sys.argv
    d = a[a.index("--dir") + 1]
    seeds = [int(x) for x in a[a.index("--seeds") + 1].split(",")]
    data = load(d, seeds)
    out = {"runs": {f"{s}:{w}:{c}": m for s, D in data.items() for (w, c), m in D["m"].items()},
           "session": {s: {"session_stop": D["o"].get("session_stop"), "swap_growth_mb": D["o"].get("session_swap_growth_mb"),
                           "ladder_result": D["o"].get("ladder_result")} for s, D in data.items()},
           "correctness": correctness(data)}
    for k, m in out["runs"].items():
        print(f"{k:22s} trip {str(m['trip']):5s} {(m['abort'] or {}).get('seg') or '':9s} {('%.0f' % m['abort']['el']) if m['abort'] else '':>4s}s "
              f"served {m['n_served']:3d}/{m['n_requests']} hrmin {m['headroom_min_mb']:.0f} cacheP95 {m['cache_p95_mb']:.0f} "
              f"maxread {m['cache_max_read_mb']:.0f} fpmax {m['fp_max_mb']:.0f} swap {m['swap_growth_mb']:.0f} warn {m['warn_s']:.1f} "
              f"ttft50/95 {m['ttft_p50_s'] or 0:.2f}/{m['ttft_p95_s'] or 0:.2f} exp {m['exposure_s']} E1b {m.get('E1b_share')}")
    if "--describe" not in a:
        fz = json.load(open(os.path.join(ROOT, "results", "p4d4", "frozen.json")))
        w2 = fz["w2_rung"]
        G = {c: gates(data, c, w2) for c in LIMITS}
        ch = json.load(open(a[a.index("--char") + 1])) if "--char" in a else None
        pc = json.load(open(a[a.index("--phasec") + 1])) if "--phasec" in a else None
        E1_all = {}
        for c in LIMITS:
            e_b = ch["E1"][c] if ch else {"E1a_pass": True, "E1b_pass": True}
            e_c = [m for k, m in (pc or {}).get("runs", {}).items() if k.endswith(":" + c)]
            E1_all[c] = {"E1a": G[c]["E1"]["E1a"] and e_b["E1a_pass"] and all(m["E1a"] for m in e_c),
                         "E1b": G[c]["E1"]["E1b"] and e_b["E1b_pass"] and all((m["E1b_share"] or 0) >= TRIM_SHARE for m in e_c),
                         "phaseB": e_b, "phaseC": [(m["E1a"], m["E1b_share"], m["cache_max_read_mb"]) for m in e_c],
                         "phaseE": G[c]["E1"]}
        kb = ch["K"] if ch else {}
        K_all = out["correctness"]["pass"] and all(kb.get(k, True) for k in ("K1_pass", "K1_B7_within_run_pass", "K2_pass", "K3_pass", "K4_pass", "K5_pass"))
        if pc:
            K_all = K_all and pc["correctness"]["pass"]
        restores = kb.get("K3_restores", 0)
        out.update({"w2": w2, "gates": G, "E1_all": E1_all, "K_all": K_all, "decisions": decide(G, K_all, E1_all, restores)})
        for c in LIMITS:
            gg = G[c]
            print(c, {k: gg[k]["pass"] for k in ("M1", "M2", "M3", "L1", "L2", "T1", "L3")},
                  "L1 %s" % {k: gg["L1"]["p95"].get(k) for k in ("point", "lo", "hi", "n")},
                  "L2 %s" % {k: gg["L2"]["p95"].get(k) for k in ("point", "lo", "hi", "n")},
                  "T1 %s" % {k: gg["T1"]["throughput"].get(k) for k in ("point", "lo", "hi")}, "E1", E1_all[c]["E1a"], E1_all[c]["E1b"])
        print("DECISIONS", out["decisions"])
    print("CORRECTNESS", out["correctness"])
    json.dump(out, open(os.path.join(d, "analysis.json"), "w"), indent=1, default=str)


if __name__ == "__main__":
    main()
