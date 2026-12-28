"""P4-D0 Phase D/E analysis: pooled metrics, bootstraps and gates D1-D5 (docs/P4D0_PROTOCOL.md section 8).

  .venv/bin/python experiments/p4d0/analyze_ablation.py <runs.jsonl> [--gates]
"""
from __future__ import annotations

import json
import sys

import numpy as np

N_BOOT, SEED = 2000, 1
POLICIES = ("LRU", "REACT", "PRED", "PRED_REACT", "PRR")


def load(path):
    runs = [json.loads(l) for l in open(path)]
    by = {}
    for r in runs:
        by[(r["summary"]["device"], r["summary"]["policy"])] = r
    return runs, by


def p95(v):
    v = np.sort(np.asarray(v, float))
    return float(v[min(len(v) - 1, int(0.95 * len(v)))]) if len(v) else float("nan")


def paired_rows(by, devices, a, b, revisits_only=False):
    """(device index, ttft_a, ttft_b) for requests not failed under either policy."""
    rows = []
    for di, d in enumerate(devices):
        ra = {q["rid"]: q for q in by[(d, a)]["requests"]}
        rb = {q["rid"]: q for q in by[(d, b)]["requests"]}
        for rid in sorted(ra):
            if revisits_only and ra[rid]["history"] == 0:
                continue
            if rid in rb and not ra[rid]["failed"] and not rb[rid]["failed"]:
                rows.append((di, ra[rid]["ttft_s"], rb[rid]["ttft_s"]))
    return np.array(rows)


def ratio_ci(rows, n_dev):
    rng = np.random.default_rng(SEED)
    point = p95(rows[:, 1]) / p95(rows[:, 2])
    cl, pr = [], []
    idx = [np.where(rows[:, 0] == d)[0] for d in range(n_dev)]
    for _ in range(N_BOOT):
        ii = np.concatenate([idx[k] for k in rng.integers(0, n_dev, n_dev)])
        cl.append(p95(rows[ii, 1]) / p95(rows[ii, 2]))
        jj = rng.integers(0, len(rows), len(rows))
        pr.append(p95(rows[jj, 1]) / p95(rows[jj, 2]))
    q = lambda v: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]
    c1, c2 = q(cl), q(pr)
    return {"ratio": point, "cluster_ci": c1, "paired_ci": c2, "upper": max(c1[1], c2[1]), "n": int(len(rows))}


def pooled(by, devices, pol):
    S = [by[(d, pol)]["summary"] for d in devices]
    reqs = [q for d in devices for q in by[(d, pol)]["requests"]]
    ok = [q["ttft_s"] for q in reqs if not q["failed"]]
    rv = [q["ttft_s"] for q in reqs if not q["failed"] and q["history"] > 0]
    allw = [q["wait_s"] for q in reqs]
    tot = lambda k: sum(s[k] for s in S)
    kinds = {}
    for s in S:
        for k, v in s["kinds"].items():
            kinds[k] = kinds.get(k, 0) + v
    return {"requests": len(reqs), "failed": tot("failed"), "tainted_outputs": tot("tainted_outputs"),
            "p50_ttft_s": float(np.median(ok)), "p95_ttft_s": p95(ok), "mean_ttft_s": float(np.mean(ok)),
            "max_wait_s": max(allw), "kinds": kinds,
            "revisit_n": len(rv), "revisit_p50_ttft_s": float(np.median(rv)), "revisit_p95_ttft_s": p95(rv),
            "revisit_mean_ttft_s": float(np.mean(rv)),
            "reuse_rate": sum(s["reuse_rate"] * s["revisits"] for s in S) / max(1, tot("revisits")),
            "recomputed_tokens": tot("recomputed_tokens"), "recompute_s": tot("recompute_s"), "restore_s": tot("restore_s"),
            "file_gb_written": tot("file_bytes_written") / 1e9, "proc_disk_written_gb": sum(s["proc_disk_written_mb"] for s in S) / 1024,
            "offloads_written": tot("offloads_written"), "offloads_never_restored": tot("offloads_never_restored"),
            "evictions": tot("evictions"), "evict_then_revisit_300s": tot("evict_then_revisit_300s"),
            "mean_resident_mb": float(np.mean([s["mean_resident_mb"] for s in S])),
            "peak_resident_mb": max(s["peak_resident_mb"] for s in S), "over_budget_mb_s": tot("over_budget_mb_s"),
            "jain_min": min(s["jain_session_mean_ttft"] for s in S), "jain_mean": float(np.mean([s["jain_session_mean_ttft"] for s in S])),
            "ctrl_p99_ms_max": max(s["ctrl_p99_ms"] for s in S), "wall_s": tot("wall_s")}


def injected_outcomes(by, devices, pol):
    """Restores that hit an injected failure: recovered / failed request / silently tainted."""
    out = {"recovered": 0, "failed": 0, "tainted_restores": 0}
    for d in devices:
        reqs = by[(d, pol)]["requests"]
        out["recovered"] += sum(q["kind"] == "recovered" for q in reqs)
        out["failed"] += sum(q["failed"] for q in reqs)
        prev = {}
        for q in reqs:
            if q["kind"] == "hit_restore" and q["tainted"] and not prev.get(q["sid"]):
                out["tainted_restores"] += 1
            prev[q["sid"]] = q["tainted"]
    return out


def analyze(path, gates=True):
    runs, by = load(path)
    pols = [p for p in POLICIES if any(k[1] == p for k in by)]
    devices = sorted({k[0] for k in by})
    out = {"devices": devices, "policies": {p: pooled(by, devices, p) for p in pols},
           "injected": {p: injected_outcomes(by, devices, p) for p in pols},
           "per_device_p95": {d: {p: by[(d, p)]["summary"]["p95_ttft_s"] for p in pols} for d in devices}}
    comps = {}
    for a, b in (("PRR", "LRU"), ("PRR", "REACT"), ("PRED_REACT", "REACT"), ("PRED", "LRU"), ("REACT", "LRU"), ("PRR", "PRED_REACT")):
        if a in pols and b in pols:
            comps[f"{a}/{b}"] = ratio_ci(paired_rows(by, devices, a, b), len(devices))
    out["p95_ratios"] = comps
    # secondary, post hoc (not a gate): revisit requests only, where cache policy can matter
    rc = {}
    for a, b in (("PRR", "LRU"), ("PRR", "REACT"), ("REACT", "LRU"), ("PRED", "LRU")):
        if a in pols and b in pols:
            rows = paired_rows(by, devices, a, b, revisits_only=True)
            r = ratio_ci(rows, len(devices))
            r["mean_ratio"] = float(rows[:, 1].mean() / rows[:, 2].mean())
            rc[f"{a}/{b}"] = r
    out["secondary_revisit_p95_ratios"] = rc
    if gates and all(p in pols for p in POLICIES):
        P_ = out["policies"]
        g = {}
        g["D1"] = {"bytes_ratio_vs_react": P_["PRR"]["file_gb_written"] / max(1e-12, P_["REACT"]["file_gb_written"]),
                   "p95_ratio_vs_react": comps["PRR/REACT"]["ratio"]}
        g["D1"]["pass"] = g["D1"]["bytes_ratio_vs_react"] <= 0.70 and g["D1"]["p95_ratio_vs_react"] <= 1.10
        g["D2"] = {**comps["PRR/LRU"]}
        g["D2"]["pass"] = comps["PRR/LRU"]["ratio"] <= 0.90 and comps["PRR/LRU"]["upper"] < 1.0
        inj = out["injected"]["PRR"]
        g["D3"] = {"failed": P_["PRR"]["failed"], "tainted_outputs": P_["PRR"]["tainted_outputs"], "recovered": inj["recovered"]}
        g["D3"]["pass"] = P_["PRR"]["failed"] == 0 and P_["PRR"]["tainted_outputs"] == 0
        g["D4"] = {"jain_min_prr": P_["PRR"]["jain_min"], "jain_min_lru": P_["LRU"]["jain_min"],
                   "max_wait_prr": P_["PRR"]["max_wait_s"], "max_wait_lru": P_["LRU"]["max_wait_s"]}
        g["D4"]["pass"] = (P_["PRR"]["jain_min"] >= P_["LRU"]["jain_min"] - 0.05
                           and P_["PRR"]["max_wait_s"] <= 2 * max(P_["LRU"]["max_wait_s"], 1e-9))
        g["D5"] = {"ctrl_p99_ms_max": P_["PRR"]["ctrl_p99_ms_max"], "pass": P_["PRR"]["ctrl_p99_ms_max"] <= 5.0}
        if all(g[k]["pass"] for k in ("D1", "D2", "D3", "D4", "D5")):
            dec = "GO"
        elif g["D2"]["pass"] and g["D3"]["pass"] and g["D5"]["pass"] and not g["D1"]["pass"]:
            dec = "CONDITIONAL GO"
        elif not g["D2"]["pass"] or not g["D3"]["pass"]:
            dec = "NO-GO"
        else:
            dec = "INCONCLUSIVE"
        g["decision"] = dec
        out["gates"] = g
    return out


if __name__ == "__main__":
    path = sys.argv[1]
    res = analyze(path, gates="--gates" in sys.argv)
    json.dump(res, open(path.replace(".jsonl", "_analysis.json"), "w"), indent=1)
    print(json.dumps({k: v for k, v in res.items() if k not in ("per_device_p95",)}, indent=1))
