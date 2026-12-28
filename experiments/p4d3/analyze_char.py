"""P4-D3 Phase B analysis (docs/P4D3_PROTOCOL.md sections 8a and 11): K1-K5 and the frozen arrival gap.

  .venv/bin/python experiments/p4d3/analyze_char.py [--freeze]
--freeze writes results/p4d3/frozen.json (gap rule of section 11 + the P4-D2 detector, unchanged).
"""
from __future__ import annotations

import json
import math
import os
import statistics as stt
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
R = os.path.join(ROOT, "results", "p4d3")
SEEDS = (31, 32)


def q(x, p):
    x = sorted(x)
    return x[int(round(p * (len(x) - 1)))] if x else None


def seg(d, name):
    return next(s for s in d["segments"] if s["seg"] == name)


def main():
    audit = json.load(open(os.path.join(R, "audit", "audit.json")))
    runs = {s: json.load(open(os.path.join(R, "char", f"char_{s}.json"))) for s in SEEDS
            if os.path.exists(os.path.join(R, "char", f"char_{s}.json"))}
    out = {"seeds": list(runs)}
    # K1 / K2 over every clear (audit + both runs)
    clears = list(audit["checks"]["clears"]) + [audit["checks"]["os_visible"]["clear"]]
    clears += [g["clear"] for g in audit["checks"]["growth_clear"] if g["clear"]]
    for d in runs.values():
        clears += d["clears"]
    k1 = [c["cache_after_mb"] == 0 and abs(c["active_after_mb"] - c["active_before_mb"]) < 1.0 for c in clears]
    big = [c for c in clears if c["cache_before_mb"] >= 256 and c["fp_before_mb"] and c["fp_after_mb"]]
    ratios = [(c["fp_before_mb"] - c["fp_after_mb"]) / c["cache_before_mb"] for c in big]
    out["K1"] = {"n": len(k1), "ok": sum(k1), "pass": all(k1)}
    out["K2"] = {"n": len(ratios), "median_ratio": stt.median(ratios) if ratios else None,
                 "p10": q(ratios, 0.1), "pass": bool(ratios) and stt.median(ratios) >= 0.8}
    out["clear_latency_ms"] = {"per_GB_median": stt.median([1000 * c["clear_s"] / (c["cache_before_mb"] / 1024) for c in big]) if big else None,
                               "max": max(1000 * c["clear_s"] for c in clears)}
    # K3 (Phase A + B part; Phase C/D checks are added in the final decision)
    ac = audit["checks"]
    k3 = {"audit_tokens": ac["tokens_identical_with_clears"], "audit_kv": ac["kv_fp_identical_with_clears"],
          "audit_weights": ac["weights_fp_identical"] and ac["weights_fp_identical_end"],
          "audit_stress": ac["stress"]["tokens_identical"] and ac["stress"]["kv_fp_identical"] and not ac["stress"]["error"]}
    for s, d in runs.items():
        k3[f"char{s}_weights"] = d.get("weights_fp_identical")
        k3[f"char{s}_restore_fp"] = all(c["fp_ok"] for c in seg(d, "S3_restore")["cycles"])
    out["K3_AB"] = {"checks": k3, "pass": all(bool(v) for v in k3.values())}
    # per-segment table
    tab = {}
    for s, d in runs.items():
        for sg in d["segments"]:
            rq = [r for r in d["requests"] if r["seg"] == sg["seg"]]
            sm = [x for x in d["samples"] if x.get("seg") == sg["seg"]]
            gp = [u for (t, u) in d["gpu"] if u is not None and sg["t0"] <= t <= sg["t1"]]
            caches = [x["mx_cache_mb"] for x in sm if x.get("mx_cache_mb") is not None]
            sc = [c for c in d["clears"] if c.get("reason") == "safety_cap" and c.get("seg") == sg["seg"]]
            ntok = sum((r.get("n_tokens") or (r["n_pre"] + 16)) for r in rq)
            busy = sum(r.get("service_s") or r["done"] for r in rq)
            tab[f"{s}:{sg['seg']}"] = {
                "cache_end_mb": sg["cache_end_mb"], "cache_max_mb": max(caches) if caches else None,
                "cache_p50_mb": q(caches, 0.5), "active_p50_mb": q([x["mx_active_mb"] for x in sm if x.get("mx_active_mb")], 0.5),
                "fp_max_mb": max((x["fp_mb"] for x in sm), default=None), "peak_mb": sg["peak_mb"], "n_req": len(rq),
                "ttft_p50": q([r.get("ttft_s", r.get("ttft")) for r in rq], 0.5), "done_p50": q([r.get("service_s") or r["done"] for r in rq], 0.5),
                "tok_s": (ntok / busy) if busy else sg.get("tok_s"), "gpu_util_mean": stt.mean(gp) if gp else None,
                "safety_clears": len(sc), "swap_growth_mb": (sm[-1]["swap_mb"] - sm[0]["swap_mb"]) if sm else None,
                "pressure_max": max((x["pressure"] for x in sm), default=None)}
            if sg["seg"] in ("S2_recompute", "S4_sequential", "S7_mixed"):
                pre = []
                for r in rq:
                    if "cache_before_mb" in r:
                        pre.append(r["cache_after_mb"] - r["cache_before_mb"])
                tab[f"{s}:{sg['seg']}"]["growth_per_req_mb"] = stt.mean(pre) if pre else None
    out["segments"] = tab
    # K4
    k4 = {}
    if len(runs) == 2:
        a, b = SEEDS
        side = lambda s, g: tab[f"{s}:{g}"]["cache_end_mb"] >= 1024   # noqa: E731
        k4["S2_same_side"] = side(a, "S2_recompute") == side(b, "S2_recompute")
        k4["S4_same_side"] = side(a, "S4_sequential") == side(b, "S4_sequential")
        ga, gb = tab[f"{a}:S4_sequential"]["growth_per_req_mb"], tab[f"{b}:S4_sequential"]["growth_per_req_mb"]
        k4["S4_growth_ratio"] = max(ga, gb) / min(ga, gb) if min(ga, gb) > 0 else None
        k4["pass"] = k4["S2_same_side"] and k4["S4_same_side"] and k4["S4_growth_ratio"] is not None and k4["S4_growth_ratio"] <= 1.5
    out["K4"] = k4
    # K5 and the OS-reclaim answer
    k5, s6 = [], {}
    for s, d in runs.items():
        g = seg(d, "S6_external")
        # "completed" = the co-tenant actually held >= 90% of the 2048 MiB target (it can exit on its own guards)
        done2048 = any(st["tgt"] >= 2048 and (st["held_mb"] or 0) >= 0.9 * st["tgt"] for st in g["steps"]) and \
            (g["abort"] is None or g["abort"]["tgt"] > 2048)
        k5.append(done2048)
        s6[s] = {"grown": g["grown"], "steps": g["steps"], "abort": g["abort"], "post_prefill_s": g["post_prefill_s"],
                 "cotenant_safety": g["cotenant_safety"]}
    out["K5"] = {"pass": len(k5) == 2 and all(k5), "per_run": k5}
    out["S6"] = s6
    out["characterisation"] = ("GO" if all(out[k]["pass"] for k in ("K1", "K2", "K3_AB", "K4", "K5")) else
                               "CONDITIONAL GO" if all(out[k]["pass"] for k in ("K1", "K2", "K3_AB")) else "NO-GO") if len(runs) == 2 else "INCOMPLETE"
    # frozen gap rule (section 11)
    sv = [r["service_s"] for d in runs.values() for r in d["requests"] if r["seg"] == "S7_mixed"]
    if sv:
        m = stt.mean(sv)
        out["gap_rule"] = {"mean_service_s": m, "n": len(sv), "gap_s": min(3.0, max(0.8, math.ceil(m / 0.6 * 10 - 1e-9) / 10))}
    json.dump(out, open(os.path.join(R, "char", "analysis.json"), "w"), indent=1, default=str)
    print(json.dumps({k: out[k] for k in ("K1", "K2", "K3_AB", "K4", "K5", "characterisation")}, default=str, indent=1))
    print("gap", out.get("gap_rule"))
    for k, v in tab.items():
        print(k, {a: (round(b, 2) if isinstance(b, float) else b) for a, b in v.items()})
    if "--freeze" in sys.argv:
        fz2 = json.load(open(os.path.join(ROOT, "results", "p4d2", "frozen.json")))
        fz = {"frozen_at": "P4-D3 freeze, after Phase B and before any Phase C/D primary run",
              "gap_s": out["gap_rule"]["gap_s"], "gap_rule": out["gap_rule"], "detector": fz2["detector"],
              "detector_source": "results/p4d2/frozen.json (unchanged)", "primary_seeds": [41, 42, 43],
              "policies": ["A", "B", "C", "CS", "L"]}
        json.dump(fz, open(os.path.join(R, "frozen.json"), "w"), indent=1)
        print("FROZEN", fz["gap_s"])


if __name__ == "__main__":
    main()
