"""P4-D0 Phase C gates C1-C6 (docs/P4D0_PROTOCOL.md section 7) from mlx_cache_tests.py output.

  .venv/bin/python experiments/p4d0/analyze_mlx.py results/p4d0/mlx/full.json
"""
from __future__ import annotations

import json
import statistics as S
import sys


def summarize(d):
    by = {}
    for r in d["trials"]:
        by.setdefault(r["L"], []).append(r)
    sizes = {}
    for L, rs in sorted(by.items()):
        med = lambda k: S.median(r[k] for r in rs)
        sizes[str(L)] = {
            "n": len(rs), "state_mb": med("state_mb"), "file_mb": med("file_mb"),
            "recompute_s": med("recompute_s"), "offload_write_s": med("offload_write_s"),
            "restore_cold_unverified_s": med("restore_cold_unverified_s"), "restore_cold_verified_s": med("restore_cold_verified_s"),
            "restore_over_recompute_verified": med("restore_cold_verified_s") / med("recompute_s"),
            "active_drop_mb": med("active_drop_after_clear_mb"), "logical_release_footprint_drop_mb": med("logical_release_footprint_drop_mb"),
            "allocator_cache_after_release_mb": med("allocator_cache_after_release_mb"),
            "os_footprint_drop_mb": med("os_footprint_drop_after_clear_mb"),
            "os_drop_over_state": med("os_footprint_drop_after_clear_mb") / med("state_mb"),
            "active_drop_over_state_min": min(r["active_drop_after_clear_mb"] / r["state_mb"] for r in rs),
            "cold_verified": sum(r["cold1_verified"] and r["cold2_verified"] for r in rs),
            "identical": sum(r["greedy_identical"] for r in rs), "max_abs_logit_delta": max(r["max_abs_logit_delta"] for r in rs)}
    return sizes


def gates(d):
    sz = summarize(d)
    tr = d["trials"]
    g = {}
    g["C1"] = {"identical": sum(r["greedy_identical"] for r in tr), "n": len(tr),
               "max_abs_logit_delta": max(r["max_abs_logit_delta"] for r in tr)}
    g["C1"]["pass"] = g["C1"]["identical"] == len(tr) and g["C1"]["max_abs_logit_delta"] <= 1e-3
    iso = d["isolation"]
    g["C2"] = {"n": iso["n"], "pass": iso["pass"] and iso["n"] == 4}
    g["C3a"] = {"min_active_drop_over_state": min(v["active_drop_over_state_min"] for v in sz.values())}
    g["C3a"]["pass"] = g["C3a"]["min_active_drop_over_state"] >= 0.90
    g["C3b"] = {L: v["os_drop_over_state"] for L, v in sz.items()}
    g["C3b"]["pass"] = all(v["os_drop_over_state"] >= 0.50 for v in sz.values())
    g["C4"] = {L: sz[L]["restore_over_recompute_verified"] for L in ("2048", "4096") if L in sz}
    g["C4"]["pass"] = all(v <= 0.25 for k, v in g["C4"].items() if k != "pass") and len(g["C4"]) == 2
    f = d["failures"]
    g["C5"] = {"verified_all_detected": f["verified_all_detected"], "verified_all_recovered": f["verified_all_recovered"],
               "unverified_silent_wrong": f["unverified_silent_wrong"]}
    g["C5"]["pass"] = f["verified_all_detected"] and f["verified_all_recovered"]
    a = d["amplification"]
    one = a["skip_clean"]["state_mb"]
    files_skip = a["skip_clean"]["file_bytes_written_mb"] / a["naive"]["file_bytes_written_mb"] * a["rounds"]
    g["C6"] = {"naive_mb": a["naive"]["file_bytes_written_mb"], "skip_clean_mb": a["skip_clean"]["file_bytes_written_mb"],
               "state_mb": one, "skip_files_equiv": files_skip, "rounds": a["rounds"]}
    g["C6"]["pass"] = abs(files_skip - 1.0) < 0.05
    if not (g["C1"]["pass"] and g["C2"]["pass"] and g["C5"]["pass"]):
        dec = "NO-GO"
    elif all(g[k]["pass"] for k in ("C3a", "C3b", "C4", "C6")):
        dec = "GO"
    elif g["C3a"]["pass"]:
        dec = "CONDITIONAL GO"
    else:
        dec = "NO-GO"
    g["decision"] = dec
    return {"sizes": sz, "gates": g}


if __name__ == "__main__":
    d = json.load(open(sys.argv[1]))
    out = gates(d)
    json.dump(out, open(sys.argv[1].replace(".json", "_gates.json"), "w"), indent=1)
    print(json.dumps(out, indent=1))
