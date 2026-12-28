"""P4-D3 Phases C/D analysis (docs/P4D3_PROTOCOL.md sections 7-8): G1-G7 for C (primary) and CS (secondary) against
A; descriptive B and L; per-block tables; clearing statistics; correctness.

  .venv/bin/python experiments/p4d3/analyze_alloc.py [--dir results/p4d3/primary] [--seeds 41,42,43]
"""
from __future__ import annotations

import json
import os
import random
import statistics as stt
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NEG = ("warm", "neg_infer", "cpu")
CO = ("mod", "burst", "high", "sust")
POLS = ("A", "B", "C", "CS", "L")
RELEASE_ALLOW_S = 12.0
B_RESAMPLES, B_SEED, BLOCK_S = 2000, 4242, 30.0


def q(x, p):
    x = sorted(x)
    return x[int(round(p * (len(x) - 1)))] if x else None


def releases(sched):
    return [t for (t, act, arg) in sched if act == "mem" and arg[0] == 0] + \
           [t for (t, act, arg) in sched if act == "cpu" and arg == 0]


def run_metrics(run, sched):
    S = run["samples"]
    m = {"policy": run["policy"], "trip": run["abort"] is not None, "abort": run["abort"],
         "n_served": len(run["records"]), "n_unserved": run["n_unserved"], "wall_s": run["wall_s"], "cpu_s": run["cpu_s"]}
    m["swap_growth_mb"] = (S[-1]["swap_mb"] - S[0]["swap_mb"]) if S else None
    m["swap_max_growth_mb"] = (max(s["swap_mb"] for s in S) - S[0]["swap_mb"]) if S else None
    m["warn_s"] = 0.25 * sum(1 for s in S if s["pressure"] >= 2)
    m["fp_p50"], m["fp_max"] = q([s["fp_mb"] for s in S], 0.5), max((s["fp_mb"] for s in S), default=None)
    m["cache_p50"], m["cache_p95"], m["cache_max"] = (q([s["mx_cache_mb"] for s in S], 0.5), q([s["mx_cache_mb"] for s in S], 0.95),
                                                       max((s["mx_cache_mb"] for s in S), default=None))
    m["avail_min"] = min((s["avail_mb"] for s in S), default=None)
    m["comp_growth_mb"] = (max(s["comp_mb"] for s in S) - S[0]["comp_mb"]) if S else None
    m["d2_on_s"] = 0.25 * sum(1 for s in S if s.get("d2_on"))
    m["d2_on_neg_s"] = 0.25 * sum(1 for s in S if s.get("d2_on") and s.get("seg") in NEG)
    m["neg_s"] = 0.25 * sum(1 for s in S if s.get("seg") in NEG)
    gp = [u for (_, u) in run["gpu"] if u is not None]
    m["gpu_util_mean"] = stt.mean(gp) if gp else None
    # co-tenant attainment per block (hold phase: target > 0 and at least 6 s after the command)
    att = {}
    for sg in CO:
        hs = [s for s in S if s.get("seg") == sg and (s.get("co_target_mb") or 0) > 0 and s.get("co_held_mb") is not None]
        if hs:
            att[sg] = stt.mean(min(1.0, s["co_held_mb"] / s["co_target_mb"]) for s in hs)
    m["co_attainment"] = att
    cl = [c for c in run["clears"] if c["reason"] != "safety"]
    m["n_clears"] = len(cl)
    m["n_safety_clears"] = len(run["clears"]) - len(cl)
    m["clears_per_min"] = len(cl) / (run["wall_s"] / 60) if run["wall_s"] else None
    m["reclaimed_mb_total"] = sum(c["cache_before_mb"] for c in cl)
    m["reclaimed_mb_median"] = q([c["cache_before_mb"] for c in cl], 0.5)
    m["fp_drop_ratio_median"] = q([(c["fp_before_mb"] - c["fp_after_mb"]) / c["cache_before_mb"] for c in cl
                                   if c["cache_before_mb"] >= 256 and c["fp_before_mb"]], 0.5)
    m["clear_ms_p50"], m["clear_ms_max"] = q([1000 * c["clear_s"] for c in cl], 0.5), max((1000 * c["clear_s"] for c in cl), default=None)
    rel = releases(sched)
    false = [c for c in cl if c.get("seg") in NEG and not any(0 <= c["el"] - t <= RELEASE_ALLOW_S for t in rel)]
    m["false_clears"] = len(false)
    m["fpchecks"] = {"n": len(run["fpchecks"]), "ok": sum(1 for f in run["fpchecks"] if f["ok"])}
    m["det_cost_p99_ms"] = 1000 * q(run["det_cost_s"], 0.99) if run["det_cost_s"] else None
    by = {}
    for sg in NEG + CO:
        rr = [r for r in run["records"] if r["seg"] == sg]
        if rr:
            by[sg] = {"n": len(rr), "ttft_p50": q([r["ttft"] for r in rr], 0.5), "ttft_p95": q([r["ttft"] for r in rr], 0.95),
                      "warn_s": 0.25 * sum(1 for s in S if s.get("seg") == sg and s["pressure"] >= 2)}
    m["by_seg"] = by
    return m


def matched(ra, rb, segs=None):
    a = {r["i"]: r for r in ra["records"]}
    out = []
    for r in rb["records"]:
        if r["i"] in a and (segs is None or (r["seg"] in segs and a[r["i"]]["seg"] in segs)):
            out.append((a[r["i"]], r))
    return out


def ratio_ci(pairs_by_seed, stat):
    """Paired block bootstrap (30 s arrival blocks, pooled over seeds). stat(list_a, list_b) -> ratio."""
    blocks = {}
    for seed, prs in pairs_by_seed.items():
        for a, b in prs:
            blocks.setdefault((seed, int(a["t_arr"] // BLOCK_S)), []).append((a, b))
    keys = list(blocks)
    allp = [p for k in keys for p in blocks[k]]
    if len(allp) < 30:
        return {"n": len(allp), "point": None, "lo": None, "hi": None, "NE": True}
    pt = stat([a for a, _ in allp], [b for _, b in allp])
    rng = random.Random(B_SEED)
    bs = []
    for _ in range(B_RESAMPLES):
        smp = [p for k in (rng.choice(keys) for _ in keys) for p in blocks[k]]
        bs.append(stat([a for a, _ in smp], [b for _, b in smp]))
    bs.sort()
    return {"n": len(allp), "point": pt, "lo": bs[int(0.025 * len(bs))], "hi": bs[int(0.975 * len(bs)) - 1], "NE": False}


def qr(p):
    return lambda A, B: q([b["ttft"] for b in B], p) / max(1e-9, q([a["ttft"] for a in A], p))


def thr(A, B):
    ta = sum(a["n_tokens"] for a in A) / sum(a["service_s"] for a in A)
    tb = sum(b["n_tokens"] for b in B) / sum(b["service_s"] for b in B)
    return tb / ta


def gates(data, pol):
    seeds = sorted(data)
    tA = sum(data[s]["m"]["A"]["trip"] for s in seeds if "A" in data[s]["m"])
    tP = sum(data[s]["m"][pol]["trip"] for s in seeds if pol in data[s]["m"])
    swA = sum(max(0.0, data[s]["m"]["A"]["swap_growth_mb"]) for s in seeds if "A" in data[s]["m"])
    swP = sum(max(0.0, data[s]["m"][pol]["swap_growth_mb"]) for s in seeds if pol in data[s]["m"])
    wA = sum(data[s]["m"]["A"]["warn_s"] for s in seeds if "A" in data[s]["m"])
    wP = sum(data[s]["m"][pol]["warn_s"] for s in seeds if pol in data[s]["m"])
    better = (tP < tA) or (swA >= 64 and swP <= 0.5 * swA) or (wA >= 10 and wP <= 0.5 * wA)
    notworse = tP <= tA and swP <= swA + 32 and wP <= wA + 5
    g = {"G1": {"trips": (tP, tA), "swap_mb": (swP, swA), "warn_s": (wP, wA), "better": better, "not_worse": notworse,
                "pass": better and notworse}}
    pr_neg = {s: matched(data[s]["r"]["A"], data[s]["r"][pol], NEG) for s in seeds if pol in data[s]["r"] and "A" in data[s]["r"]}
    pr_co = {s: matched(data[s]["r"]["A"], data[s]["r"][pol], CO) for s in seeds if pol in data[s]["r"] and "A" in data[s]["r"]}
    pr_all = {s: matched(data[s]["r"]["A"], data[s]["r"][pol]) for s in seeds if pol in data[s]["r"] and "A" in data[s]["r"]}
    p50, p95 = ratio_ci(pr_neg, qr(0.5)), ratio_ci(pr_neg, qr(0.95))
    g["G2"] = {"p50": p50, "p95": p95, "NE": p50["NE"],
               "pass": (not p50["NE"]) and p50["point"] <= 1.10 and p95["point"] <= 1.10 and p50["hi"] <= 1.25 and p95["hi"] <= 1.25}
    t = ratio_ci(pr_all, thr)
    g["G3"] = {"throughput": t, "NE": t["NE"], "pass": (not t["NE"]) and t["point"] >= 0.95}
    c95 = ratio_ci(pr_co, qr(0.95))
    g["G4"] = {"p95": c95, "NE": c95["NE"], "pass": (not c95["NE"]) and c95["point"] <= 1.10}
    fc = sum(data[s]["m"][pol]["false_clears"] for s in seeds if pol in data[s]["m"])
    hrs = sum(data[s]["m"][pol]["neg_s"] for s in seeds if pol in data[s]["m"]) / 3600
    g["G5"] = {"false_clears": fc, "neg_h": hrs, "rate_per_h": fc / hrs if hrs else None, "pass": hrs > 0 and fc / hrs <= 6}
    g["G6"] = correctness(data, pol)
    g["G7"] = {"trips": tP, "pass": tP == 0}
    valid = [s for s in seeds if "A" in data[s]["m"] and pol in data[s]["m"]]
    if len(valid) < 2:
        dec = "INCONCLUSIVE"
    elif g["G1"]["pass"] and all(g[k]["pass"] for k in ("G2", "G3", "G4", "G5", "G6", "G7")):
        dec = "GO"
    elif g["G1"]["pass"] and g["G6"]["pass"] and g["G7"]["pass"] and \
            sum(1 for k in ("G2", "G3", "G4", "G5") if not g[k]["pass"]) <= 1:
        dec = "CONDITIONAL GO"
    else:
        dec = "NO-GO"
    g["decision"] = dec
    g["valid_seeds"] = valid
    return g


def correctness(data, pol):
    n = bad = 0
    for s, d in data.items():
        if pol not in d["r"]:
            continue
        for other, ro in d["r"].items():
            if other == pol:
                continue
            for a, b in matched(ro, d["r"][pol]):
                n += 1; bad += a["toks"] != b["toks"]
    fpn = sum(d["m"][pol]["fpchecks"]["n"] for d in data.values() if pol in d["m"])
    fpo = sum(d["m"][pol]["fpchecks"]["ok"] for d in data.values() if pol in d["m"])
    return {"matched_pairs": n, "token_mismatch": bad, "fpchecks": (fpo, fpn), "pass": n > 0 and bad == 0 and fpo == fpn}


def main():
    d_ = sys.argv[sys.argv.index("--dir") + 1] if "--dir" in sys.argv else os.path.join(ROOT, "results", "p4d3", "primary")
    seeds = [int(x) for x in (sys.argv[sys.argv.index("--seeds") + 1] if "--seeds" in sys.argv else "41,42,43").split(",")]
    data = {}
    for s in seeds:
        f = os.path.join(d_, f"alloc_s{s}.json")
        if not os.path.exists(f):
            continue
        o = json.load(open(f))
        data[s] = {"o": o, "r": {r["policy"]: r for r in o["runs"]}, "m": {r["policy"]: run_metrics(r, o["schedule"]) for r in o["runs"]}}
    out = {"seeds": sorted(data), "per_seed": {s: {"order": d["o"]["policies"], "session_stop": d["o"]["session_stop"],
                                                   "session_swap_growth_mb": d["o"].get("session_swap_growth_mb"),
                                                   "cotenant_safety": d["o"].get("cotenant_safety"), "metrics": d["m"]}
                                               for s, d in data.items()}}
    out["C"] = gates(data, "C")
    out["CS"] = gates(data, "CS")
    out["descriptive"] = {p: gates(data, p) for p in ("B", "L")}
    out["correctness_all"] = {p: correctness(data, p) for p in POLS}
    # reallocation: service time of the first request after each policy clear vs the same request under A
    rl = {}
    for p in ("B", "C", "CS"):
        rs = []
        for s, d in data.items():
            if p not in d["r"] or "A" not in d["r"]:
                continue
            a = {r["i"]: r for r in d["r"]["A"]["records"]}
            for c in d["r"][p]["clears"]:
                if c["reason"] == "safety":
                    continue
                nx = next((r for r in d["r"][p]["records"] if r["t_start"] >= c["el"]), None)
                if nx and nx["i"] in a:
                    rs.append(nx["service_s"] / a[nx["i"]]["service_s"])
        rl[p] = {"n": len(rs), "median_ratio": q(rs, 0.5), "p90_ratio": q(rs, 0.9)}
    out["realloc"] = rl
    if out["C"]["decision"] in ("GO", "CONDITIONAL GO"):
        out["clearing_decision"] = out["C"]["decision"]; out["clearing_pathway"] = "C"
    elif out["CS"]["decision"] == "GO":
        out["clearing_decision"] = "CONDITIONAL GO"; out["clearing_pathway"] = "CS (secondary, capped at CONDITIONAL GO)"
    elif out["C"]["decision"] == "INCONCLUSIVE":
        out["clearing_decision"] = "INCONCLUSIVE"; out["clearing_pathway"] = None
    else:
        out["clearing_decision"] = "NO-GO"; out["clearing_pathway"] = None
    json.dump(out, open(os.path.join(d_, "analysis.json"), "w"), indent=1, default=str)
    for p in ("C", "CS"):
        g = out[p]
        print(p, g["decision"], {k: g[k]["pass"] for k in ("G1", "G2", "G3", "G4", "G5", "G6", "G7")})
        print("  G1", g["G1"]); print("  G2", g["G2"]["p50"], g["G2"]["p95"]); print("  G3", g["G3"]["throughput"]);
        print("  G4", g["G4"]["p95"]); print("  G5", g["G5"]); print("  G6", g["G6"])
    for p in ("B", "L"):
        g = out["descriptive"][p]; print(p, "(desc)", g["decision"], {k: g[k]["pass"] for k in ("G1", "G2", "G3", "G4", "G5", "G6", "G7")})
    print("clearing:", out["clearing_decision"], out["clearing_pathway"])
    for s, d in data.items():
        for p, m in d["m"].items():
            print(s, p, {k: (round(v, 2) if isinstance(v, float) else v) for k, v in m.items() if k not in ("by_seg", "abort")},
                  (m["abort"] or {}).get("why"), (m["abort"] or {}).get("seg"))
    print("realloc", rl)


if __name__ == "__main__":
    main()
