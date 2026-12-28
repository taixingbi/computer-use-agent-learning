"""Tier M R1 analysis (R1_PROTOCOL.md sections 7, 8 and 13). Reads results/lfr/r1m/test/episodes.w*.jsonl and
writes results/lfr/r1m/test/analysis.json. Descriptive; every episode counted (harness errors count as failures).

usage (from research/llm-failure-recovery): python -m lfr.analyze_r1m [--dir ../../results/lfr/r1m/test]
"""
from __future__ import annotations

import argparse
import json
import math
import os
from collections import defaultdict

import numpy as np

from lfr.r1m import BASELINE_ORDER, CLASS_ORDER

# R1_PROTOCOL.md section 2.1: '●' cells (meaningful); others are reported but not compared
APPLICABLE = {
    "F1": "L0 L1 L2 L4", "F2": "L0 L1 L2 L4", "F3": "L0 L1 L2 L6", "F4": "L0 L1 L2 L6",
    "F5": "L0 L1 L2 L4 L5", "F6": "L0 L1 L2 L3 L4 L6", "F7": "L0 L1 L2", "F8": "L0 L1 L2 L4",
    "F9": "L0 L1 L2 L3 L4", "F10": "L0 L1 L2 L3 L4", "F9t": "L0 L1 L2 L3 L4"}
APPLICABLE = {k: set(v.split()) for k, v in APPLICABLE.items()}
PAIRS = [("L1", "L2"), ("L2", "L4"), ("L4", "L5"), ("L4", "L6")]
RNG_SEED = 20261225
B = 10000


def wilson(k, n, z=1.959964):
    if n == 0:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(max(0, c - h), 4), round(min(1, c + h), 4)


def cp_upper_zero(n, alpha=0.05):
    return round(1 - (alpha / 2) ** (1 / n), 4) if n else None


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def holm(ps):
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    adj, run = [0.0] * len(ps), 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (len(ps) - rank) * ps[i]))
        adj[i] = run
    return adj


def boot_median(xs, rng):
    xs = np.asarray(xs, float)
    if len(xs) == 0:
        return None
    if len(xs) == 1:
        return {"median": float(xs[0]), "ci": [float(xs[0]), float(xs[0])], "n": 1}
    idx = rng.integers(0, len(xs), (B, len(xs)))
    meds = np.median(xs[idx], axis=1)
    return {"median": round(float(np.median(xs)), 6), "ci": [round(float(np.percentile(meds, 2.5)), 6),
            round(float(np.percentile(meds, 97.5)), 6)], "n": int(len(xs))}


def load(d):
    recs = []
    for f in sorted(os.listdir(d)):
        if f.startswith("episodes.w") and f.endswith(".jsonl"):
            recs += [json.loads(x) for x in open(os.path.join(d, f))]
    return recs


def ok(r):
    return r["category"] == "recovered"


def cell_stats(rs):
    n = len(rs)
    k = sum(ok(r) for r in rs)
    v = [r.get("verdict") or {} for r in rs]
    dup_eps = sum(1 for x in v if x.get("duplicates", 0) > 0)
    lost_eps = sum(1 for x in v if x.get("lost_committed_resends", 0) > 0)
    correct = sum(1 for x in v if x and x["omissions"] == 0 and x["collateral"] == 0 and x["state_ok"])
    consistent = sum(1 for x in v if x and x["orphaned"] == 0 and x["recheck_ok"])
    cats = defaultdict(int)
    for r in rs:
        cats[r["category"]] += 1
    amp = [x["llm"]["amplification"] for x in v if x]
    return {"n": n, "success": k, "rate": round(k / n, 4) if n else None, "wilson": wilson(k, n),
            "cp_upper_if_zero": cp_upper_zero(n) if k == 0 else None,
            "duplicate_episodes": dup_eps, "duplicate_effects": sum(x.get("duplicates", 0) for x in v),
            "duplicate_upper_if_zero": cp_upper_zero(n) if dup_eps == 0 else None,
            "redundant_idempotent": sum(x.get("redundant_idempotent", 0) for x in v),
            "lost_committed_episodes": lost_eps, "correct_tool_execution": correct, "state_consistent": consistent,
            "categories": dict(cats), "harness_errors": cats.get("harness_error", 0),
            "amplification_mean": round(float(np.mean(amp)), 4) if amp else None,
            "service_restarts": sum(r.get("service_restarts") or 0 for r in rs),
            "fallback_used": sum(1 for r in rs if r.get("fallback")), "continued": sum(1 for r in rs if r.get("continued"))}


def analyze(d):
    recs = load(d)
    rng = np.random.default_rng(RNG_SEED)
    out = {"n_records": len(recs), "by_block": {}}
    by = defaultdict(list)
    for r in recs:
        by[r["block"]].append(r)
    for blk, rs in by.items():
        out["by_block"][blk] = {"n": len(rs), "categories": dict(_count(rs, "category"))}

    # ---------------- block P ----------------
    P = by.get("P", [])
    refs = {(r["family"], r["seed"], r["baseline"]): r for r in P if r["cls"] is None}
    faulted = [r for r in P if r["cls"] is not None]
    ref_tokens = {k: r["verdict"]["llm"]["tokens"] for k, r in refs.items() if r.get("verdict")}
    p = {"references": {"n": len(refs), "recovered": sum(ok(r) for r in refs.values()),
                        "false_timeout_or_error_symptoms": sum(1 for r in refs.values() if r.get("symptoms"))},
         "cells": {}, "overall": {}}
    for b in BASELINE_ORDER:
        rs = [r for r in faulted if r["baseline"] == b]
        p["overall"][b] = cell_stats(rs)
    for cls in CLASS_ORDER[:11]:
        p["cells"][cls] = {}
        for b in BASELINE_ORDER:
            rs = [r for r in faulted if r["cls"] == cls and r["baseline"] == b]
            st = cell_stats(rs)
            st["applicable"] = b in APPLICABLE[cls]
            lat = [r["latency_s"] for r in rs if ok(r) and r.get("latency_s") is not None]
            ext = [r["verdict"]["llm"]["tokens"] - ref_tokens[(r["family"], r["seed"], b)] for r in rs
                   if ok(r) and (r["family"], r["seed"], b) in ref_tokens]
            st["latency_s"] = boot_median(lat, rng)
            st["extra_tokens"] = boot_median(ext, rng)
            st["extra_cost_nominal"] = round(float(np.median(ext)) / 1000, 6) if ext else None
            p["cells"][cls][b] = st
    # paired McNemar on matched triples, applicable classes only, Holm within each pair family
    idx = {(r["triple"], r["baseline"]): r for r in faulted}
    trip = sorted({r["triple"] for r in faulted})
    mc = {}
    for a, b2 in PAIRS:
        rows = []
        for cls in CLASS_ORDER[:11]:
            if not ({a, b2} <= APPLICABLE[cls] or (a == "L4" and b2 in ("L5", "L6") and b2 in APPLICABLE[cls])):
                continue
            ts = [t for t in trip if t.split("|")[2] == cls]
            bb = sum(1 for t in ts if ok(idx[(t, a)]) and not ok(idx[(t, b2)]))
            cc = sum(1 for t in ts if not ok(idx[(t, a)]) and ok(idx[(t, b2)]))
            rows.append({"class": cls, "n": len(ts), f"{a}_only": bb, f"{b2}_only": cc, "p": mcnemar_exact(bb, cc)})
        for r_, adj in zip(rows, holm([x["p"] for x in rows])):
            r_["p_holm"] = round(adj, 6)
            r_["p"] = round(r_["p"], 6)
        mc[f"{a}_vs_{b2}"] = rows
    p["mcnemar"] = mc
    # paired cost differences (per triple, both recovered)
    pdiff = {}
    for a, b2, cls in [("L4", "L5", "F5"), ("L1", "L2", "F9t"), ("L3", "L4", "F10"), ("L1", "L4", "F2"), ("L2", "L4", "F6")]:
        ts = [t for t in trip if t.split("|")[2] == cls and ok(idx[(t, a)]) and ok(idx[(t, b2)])]
        dl = [idx[(t, b2)]["latency_s"] - idx[(t, a)]["latency_s"] for t in ts
              if idx[(t, a)].get("latency_s") is not None and idx[(t, b2)].get("latency_s") is not None]
        dt = [idx[(t, b2)]["verdict"]["llm"]["tokens"] - idx[(t, a)]["verdict"]["llm"]["tokens"] for t in ts]
        pdiff[f"{b2}-{a}|{cls}"] = {"latency_s": boot_median(dl, rng), "tokens": boot_median(dt, rng)}
    p["paired_differences"] = pdiff
    # exit criteria (ROADMAP R1, frozen at approval); 'correct baseline' operationalised as rate >= 0.95 (and = 1.0)
    gaps = []
    for cls, cells in p["cells"].items():
        for thr in (0.95, 1.0):
            good = [(b, c) for b, c in cells.items() if c["applicable"] and c["rate"] is not None and c["rate"] >= thr]
            for metric in ("latency_s", "extra_tokens"):
                vals = [(b, c[metric]["median"]) for b, c in good if c[metric] and c[metric]["median"] is not None]
                vals = [(b, v) for b, v in vals if v is not None]
                if len(vals) >= 2:
                    lo = min(vals, key=lambda x: x[1]); hi = max(vals, key=lambda x: x[1])
                    rel = (hi[1] - lo[1]) / lo[1] if lo[1] > 0 else (math.inf if hi[1] > lo[1] else 0.0)
                    gaps.append({"class": cls, "threshold": thr, "metric": metric, "min": lo, "max": hi,
                                 "relative_gap": None if math.isinf(rel) else round(rel, 4), "infinite": math.isinf(rel)})
    best = {cls: max((c["rate"] for b, c in cells.items() if c["applicable"] and b != "L0"), default=None)
            for cls, cells in p["cells"].items()}
    div = {}
    for b2 in ("L5", "L6"):
        rec = [t for t in trip if ok(idx[(t, b2)])]
        diff = [t for t in trip if idx[(t, b2)]["category"] != idx[(t, "L4")]["category"]]
        div[b2] = {"recovered": len(rec), "category_differs_from_L4": len(diff),
                   "rate_of_recovered": round(len(diff) / len(rec), 4) if rec else None}
    p["exit_criteria"] = {
        "a_cost_gaps_ge_20pct": [g for g in gaps if g["infinite"] or (g["relative_gap"] or 0) >= 0.2],
        "b_best_applicable_rate_per_class": best,
        "b_classes_all_applicable_fail_lt_50pct": [c for c, v in best.items() if v is not None and v < 0.5],
        "c_divergence_vs_L4": div}
    out["P"] = p

    # ---------------- block S1 ----------------
    S1 = by.get("S1", [])
    out["S1"] = {cls: {b: cell_stats([r for r in S1 if r["cls"] == cls and r["baseline"] == b]) for b in BASELINE_ORDER}
                 for cls in ("F3", "F4", "F7")}
    idx1 = {(r["triple"], r["baseline"]): r for r in S1}
    t1 = sorted({r["triple"] for r in S1})
    mc1 = []
    for cls in ("F3", "F4", "F7"):
        ts = [t for t in t1 if t.split("|")[2] == cls]
        bb = sum(1 for t in ts if ok(idx1[(t, "L4")]) and not ok(idx1[(t, "L6")]))
        cc = sum(1 for t in ts if not ok(idx1[(t, "L4")]) and ok(idx1[(t, "L6")]))
        mc1.append({"class": cls, "n": len(ts), "L4_only": bb, "L6_only": cc, "p": mcnemar_exact(bb, cc)})
    for r_, adj in zip(mc1, holm([x["p"] for x in mc1])):
        r_["p_holm"] = round(adj, 6)
    out["S1_mcnemar_L4_vs_L6"] = mc1

    # ---------------- block S2 ----------------
    S2 = by.get("S2", [])
    s2 = {}
    for prof in ("hosted", "hosted_dedup", "stateful"):
        s2[prof] = {}
        for cls in (None, "F9", "F4g"):
            key = cls or "reference"
            s2[prof][key] = {}
            for b in BASELINE_ORDER:
                rs = [r for r in S2 if r["profile"] == prof and r["cls"] == cls and r["baseline"] == b]
                st = cell_stats(rs)
                st["duplicate_server_turn_episodes"] = sum(1 for r in rs if r.get("verdict") and r["verdict"]["llm"]["llm_primary"]["duplicate_server_turns"] > 0)
                st["duplicate_generation_episodes"] = sum(1 for r in rs if r.get("verdict") and r["verdict"]["llm"]["llm_primary"]["duplicate_generations"] > 0)
                s2[prof][key][b] = st
    out["S2"] = s2
    out["harness_errors"] = [{"id": r["id"], "error": r.get("error")} for r in recs if r["category"] == "harness_error"]
    return out


def _count(rs, k):
    c = defaultdict(int)
    for r in rs:
        c[r[k]] += 1
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=os.path.join(os.path.dirname(__file__), "..", "..", "..", "results", "lfr", "r1m", "test"))
    a = ap.parse_args()
    res = analyze(a.dir)
    json.dump(res, open(os.path.join(a.dir, "analysis.json"), "w"), indent=1, default=str)
    print(json.dumps({"n": res["n_records"], "blocks": res["by_block"], "harness_errors": len(res["harness_errors"])}, indent=1))


if __name__ == "__main__":
    main()
