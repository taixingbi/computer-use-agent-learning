"""P4-D1 Phase E analysis and gates (docs/P4D1_PROTOCOL.md sections 4, 8.3-8.4). Runs with .venv/bin/python.

  python experiments/p4d1/analyze_ablation.py <runs_dir> [out.json]
"""
from __future__ import annotations

import glob
import json
import os
import statistics
import sys

import numpy as np

SEED, N_BOOT = 4141, 2000
B_CFG = 256.0
POLS = ("LRU", "REACT", "PRED", "PRED_REACT", "PRR", "PRR-INC")


def load(d):
    runs = [json.loads(l) for f in sorted(glob.glob(os.path.join(d, "runs_*.jsonl"))) for l in open(f)]
    by = {}
    for r in runs:
        by.setdefault(r["policy"], {})[r["device"]] = r
    return runs, by


def ideal_fn(runs):
    """Policy-independent ideal from measured medians pooled over every run: cold prefill per token, hit extend."""
    cold = [x["service_s"] / x["first_tokens"] for r in runs for x in r["records"] if x["kind"] == "cold_first"]
    hit = [x["service_s"] for r in runs for x in r["records"] if x["kind"] == "hit_keep"]
    pt, h = statistics.median(cold), statistics.median(hit)
    return (lambda x: pt * x["first_tokens"] if x["kind"] == "cold_first" else h), {"cold_s_per_token": pt, "hit_s": h}


def pct(xs, q):
    return float(np.percentile(np.asarray(xs, float), q)) if xs else None


def jain(xs):
    xs = np.asarray(xs, float)
    return float(xs.sum() ** 2 / (len(xs) * (xs ** 2).sum())) if len(xs) else None


def run_metrics(r, ideal):
    recs = r["records"]
    tt = [x["ttft_s"] for x in recs]
    sl = [x["ttft_s"] / ideal(x) for x in recs]
    sess = {}
    for x, s in zip(recs, sl):
        sess.setdefault(x["sid"], []).append(s)
    kinds = {}
    for x in recs:
        kinds[x["kind"]] = kinds.get(x["kind"], 0) + 1
    ext = {}
    for name, d in r["ops"]:
        ext.setdefault(name, []).append(d)
    mt = r["mem_trace"]
    over = 0.0
    for (t0, m0, b0), (t1, _, _) in zip(mt, mt[1:]):
        over += max(0.0, m0 - b0) * (t1 - t0)
    fp = [x["footprint_mb"] for x in r["footprint"] if x["footprint_mb"] is not None]
    co = [x for x in r["footprint"] if x["co_on"]]
    offl = [o for o in r["offload_log"] if o["wrote"]]
    act_t = {o["t"] for o in r["offload_log"]} | {e["t"] for e in r["evict_log"]}
    pure = [c for c, (t, _) in zip(r["ctrl_s"], r["budget_trace"]) if t not in act_t]
    return {"ctrl_pure": pure, "n": len(recs), "ttft": tt, "slowdown": sl, "sess_mean_slowdown": {k: statistics.fmean(v) for k, v in sess.items()},
            "p50": pct(tt, 50), "p95": pct(tt, 95), "mean": statistics.fmean(tt) if tt else None,
            "completion_mean": statistics.fmean([x["ttft_s"] for x in recs]) if recs else None,
            "bytes": r["bytes_written"], "offload_writes": len(offl),
            "unused_offload_writes": sum(not o["restored"] for o in offl),
            "bytes_per_offload_write": r["bytes_written"] / len(offl) if offl else None,
            "kinds": kinds, "failed": sum(x["failed"] for x in recs), "tainted": sum(x["tainted"] for x in recs),
            "restore_errors": sum("restore_error" in x for x in recs),
            "partial": kinds.get("partial_recovered", 0), "recovered": kinds.get("recovered", 0),
            "hits": kinds.get("hit_keep", 0) + kinds.get("hit_restore", 0) + kinds.get("partial_recovered", 0),
            "restores": kinds.get("hit_restore", 0) + kinds.get("partial_recovered", 0),
            "recomputes": kinds.get("miss_recompute", 0) + kinds.get("recovered", 0) + kinds.get("failed_rebuilt", 0),
            "max_wait": max((x["wait_s"] for x in recs), default=0.0), "starved_30s": sum(x["wait_s"] > 30 for x in recs),
            "ctrl": r["ctrl_s"], "peak_resident_mb": max((m for _, m, _ in mt), default=0.0),
            "mean_resident_mb": statistics.fmean([m for _, m, _ in mt]) if mt else 0.0, "over_budget_mb_s": over,
            "fp_peak_mb": max(fp) if fp else None, "fp_mean_mb": statistics.fmean(fp) if fp else None,
            "co_min_b": min((x["b"] for x in co if x["b"] is not None), default=None),
            "res_le_cap": all(m <= 1.25 * b + 1e-6 for _, m, b in mt),
            "error": r["error"], "guard": r["guard"], "cotenant_safety": r["cotenant_safety"],
            "cotenant_reached": all(c["reached"] for c in r["cotenant"]) if r["cotenant"] else False,
            "deferred_steps": r["deferred_steps"], "op_s": {k: sum(v) for k, v in ext.items()}}


def agg(ms):
    tt = [t for m in ms for t in m["ttft"]]
    sl = [s for m in ms for s in m["slowdown"]]
    sess = [v for m in ms for v in m["sess_mean_slowdown"].values()]
    ctrl = sorted(c for m in ms for c in m["ctrl"])
    out = {"n": len(tt), "p50": pct(tt, 50), "p95": pct(tt, 95), "mean": statistics.fmean(tt) if tt else None,
           "bytes": sum(m["bytes"] for m in ms), "gb": sum(m["bytes"] for m in ms) / 1e9,
           "jain": jain(sess), "worst_session_slowdown": max(sess) if sess else None, "p95_slowdown": pct(sl, 95),
           "ctrl_p50_ms": 1000 * pct(ctrl, 50) if ctrl else None, "ctrl_p99_ms": 1000 * pct(ctrl, 99) if ctrl else None}
    pure = [c for m in ms for c in m["ctrl_pure"]]      # diagnostic: post-service steps with no offload/evict
    out["ctrl_pure_n"] = len(pure)
    out["ctrl_pure_p99_ms"] = 1000 * pct(pure, 99) if pure else None
    out["ctrl_pure_p50_ms"] = 1000 * pct(pure, 50) if pure else None
    for k in ("offload_writes", "unused_offload_writes", "failed", "tainted", "restore_errors", "partial", "recovered", "hits",
              "restores", "recomputes", "starved_30s", "over_budget_mb_s", "deferred_steps"):
        out[k] = sum(m[k] for m in ms)
    out["max_wait"] = max(m["max_wait"] for m in ms)
    out["peak_resident_mb"] = max(m["peak_resident_mb"] for m in ms)
    out["mean_resident_mb"] = statistics.fmean([m["mean_resident_mb"] for m in ms])
    fps = [m["fp_peak_mb"] for m in ms if m["fp_peak_mb"] is not None]
    out["fp_peak_mb"] = max(fps) if fps else None
    out["fp_mean_mb"] = statistics.fmean([m["fp_mean_mb"] for m in ms if m["fp_mean_mb"] is not None]) if fps else None
    out["bytes_per_offload_write"] = out["bytes"] / out["offload_writes"] if out["offload_writes"] else None
    return out


def main():
    d = sys.argv[1]
    out_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(d, "analysis.json")
    runs, by = load(d)
    ideal, ideal_info = ideal_fn(runs)
    pols = [p for p in POLS if p in by]
    devs = sorted(set.intersection(*[set(by[p]) for p in pols]))
    M = {p: {dv: run_metrics(by[p][dv], ideal) for dv in devs} for p in pols}
    A = {p: agg(list(M[p].values())) for p in pols}
    out = {"ideal": ideal_info, "devices": devs, "policies": pols, "aggregate": A,
           "per_device": {p: {dv: {k: v for k, v in M[p][dv].items() if k not in ("ttft", "slowdown", "ctrl", "ctrl_pure", "sess_mean_slowdown")}
                              for dv in devs} for p in pols}}
    # paired comparisons (ratio of pooled statistic; cluster bootstrap over devices)
    p95 = lambda ms: pct([t for m in ms for t in m["ttft"]], 95)
    byt = lambda ms: sum(m["bytes"] for m in ms)
    C = {}

    def comp(a, b):
        if a in M and b in M:
            rng = np.random.default_rng(SEED)
            res = {}
            for name, f in (("bytes", byt), ("p95", p95)):
                fa = f([M[a][dv] for dv in devs]); fb = f([M[b][dv] for dv in devs])
                bs = []
                for _ in range(N_BOOT):
                    s = [devs[i] for i in rng.integers(0, len(devs), len(devs))]
                    vb = f([M[b][dv] for dv in s])
                    if vb:
                        bs.append(f([M[a][dv] for dv in s]) / vb)
                res[name] = {"ratio": fa / fb if fb else None,
                             "ci": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))] if bs else None}
            C[f"{a}_vs_{b}"] = res
    for a, b in (("PRED_REACT", "REACT"), ("PRR", "LRU"), ("PRR-INC", "PRR"), ("PRR", "REACT"), ("PRED", "LRU"),
                 ("REACT", "LRU"), ("PRR-INC", "LRU")):
        comp(a, b)
    out["comparisons"] = C
    G = {}
    if "PRED_REACT_vs_REACT" in C:
        c = C["PRED_REACT_vs_REACT"]
        G["E1_prediction_value"] = c["bytes"]["ratio"] is not None and c["bytes"]["ratio"] <= 0.70 and c["p95"]["ratio"] <= 1.10
    if "PRR_vs_LRU" in C:
        c = C["PRR_vs_LRU"]["p95"]
        G["E2_controller_latency"] = c["ratio"] <= 0.90 and c["ci"][1] < 1.0
    rec_pols = [p for p in ("PRR", "PRR-INC") if p in A]
    G["E3_recovery"] = all(A[p]["failed"] == 0 and A[p]["tainted"] == 0 for p in rec_pols)
    if "PRR" in A and "LRU" in A:
        G["E4_fairness"] = A["PRR"]["jain"] >= A["LRU"]["jain"] - 0.05 and \
            A["PRR"]["worst_session_slowdown"] <= 1.25 * A["LRU"]["worst_session_slowdown"]
    if "PRR" in A:
        G["E5_overhead"] = A["PRR"]["ctrl_p99_ms"] <= 5.0
        pm = M["PRR"]
        G["E7_resource"] = all(m["co_min_b"] is not None and m["co_min_b"] < 0.75 * B_CFG and m["res_le_cap"]
                               and not m["guard"] and not m["cotenant_safety"] and not m["error"] for m in pm.values())
    if "PRR-INC_vs_PRR" in C:
        c = C["PRR-INC_vs_PRR"]
        G["E6_incremental"] = c["bytes"]["ratio"] <= 0.50 and c["p95"]["ratio"] <= 1.10 and \
            A["PRR-INC"]["failed"] == 0 and A["PRR-INC"]["tainted"] == 0
    G["safety_ok"] = all(not r["guard"] and not r["cotenant_safety"] and not (r["error"] and "SAFETY" in r["error"]) for r in runs)
    G["errors"] = [(r["device"], r["policy"], r["error"]) for r in runs if r["error"]]
    out["gates"] = G
    json.dump(out, open(out_path, "w"), indent=1)
    for p in pols:
        a = A[p]
        print(f"{p:11s} p50 {a['p50']:.3f} p95 {a['p95']:.3f} GB {a['gb']:.2f} jain {a['jain']:.3f} worst {a['worst_session_slowdown']:.2f} "
              f"fail {a['failed']} taint {a['tainted']} ctrlP99 {a['ctrl_p99_ms']:.2f}ms hits {a['hits']} rest {a['restores']} recomp {a['recomputes']}")
    print(json.dumps(C, indent=0))
    print(json.dumps(G, indent=1))


if __name__ == "__main__":
    main()
