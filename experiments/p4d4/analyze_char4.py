"""P4-D4 Phase B / D analysis (docs/P4D4_PROTOCOL.md sections 6.1, 8.1, 8.4): per-configuration memory tables,
enforcement E1a / E1b / E1c in Phase B, and correctness K1-K5 from the characterisation session.

  .venv/bin/python experiments/p4d4/analyze_char4.py [--in results/p4d4/char/char.json]
"""
from __future__ import annotations

import json
import os
import statistics as stt
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ALLOW_MB, TRIM_MB, TRIM_SHARE = 1152.0, 64.0, 0.95
LIMITS = {"C256": 256.0, "C512": 512.0, "C1024": 1024.0, "C2048": 2048.0, "C0": 0.0}


def q(x, p):
    x = sorted(v for v in x if v is not None)
    return x[int(round(p * (len(x) - 1)))] if x else None


def seg_table(run, samples):
    out = {}
    for name, info in run["segments"].items():
        ss = samples[info["n0"]:info["n1"]]
        rr = [r for r in run["records"] if r["seg"] == name]
        tk = info.get("tracker") or {}
        out[name] = {"cache_max_mb": tk.get("cache_max_mb"), "active_max_mb": tk.get("active_max_mb"),
                     "cache_end_mb": info.get("cache_end_mb"), "peak_mb": info.get("peak_mb"),
                     "boundary_max_mb": max([max(r["cache_before_mb"], r["cache_after_mb"]) for r in rr], default=None),
                     "fp_max_mb": max((s["fp_mb"] for s in ss), default=None),
                     "headroom_min_mb": min((s["headroom_mb"] for s in ss), default=None),
                     "cache_samples": [s["mx_cache_mb"] for s in ss],
                     "ttft_p50_s": q([r["ttft_s"] for r in rr], 0.5), "n_req": len(rr),
                     "seconds": info["t1"] - info["t0"]}
    return out


def toks_signature(run):
    c = run["checks"]
    sig = {f"rec{i}": r["toks"] for i, r in enumerate(run["records"])}
    sig["B3"] = c.get("B3_decode_toks")
    for k, v in (c.get("B6_toks") or {}).items():
        sig[f"B6_{k}"] = v
    for b in c.get("B7") or []:
        sig[f"B7_{b['n']}_{b['rep']}"] = b["toks"]
        sig[f"B7fp_{b['n']}_{b['rep']}"] = b["fp"]
    return sig


def analyse(d):
    samples = d["samples"]
    runs = d["runs"]
    res = {"configs": {}, "E1": {}, "K": {}}
    by_cfg = {}
    for r in runs:
        r["_seg"] = seg_table(r, samples)
        by_cfg.setdefault(r["config"], []).append(r)
    # memory and latency table per configuration (pooled passes)
    for cfg, rs in by_cfg.items():
        segs = {}
        for name in rs[0]["_seg"]:
            vals = [x["_seg"][name] for x in rs if name in x["_seg"]]
            segs[name] = {k: (max((v[k] for v in vals if v[k] is not None), default=None) if k.endswith("max_mb") or k == "peak_mb"
                              else (min((v[k] for v in vals if v[k] is not None), default=None) if k == "headroom_min_mb" else None))
                          for k in ("cache_max_mb", "active_max_mb", "peak_mb", "boundary_max_mb", "fp_max_mb", "headroom_min_mb")}
            segs[name]["cache_end_mb_max"] = max(v["cache_end_mb"] for v in vals)
            segs[name]["ttft_p50_s"] = stt.mean(v["ttft_p50_s"] for v in vals if v["ttft_p50_s"] is not None) if any(v["ttft_p50_s"] for v in vals) else None
            segs[name]["seconds_mean"] = stt.mean(v["seconds"] for v in vals)
        rec = [x for r in rs for x in r["records"]]
        allc = [c for r in rs for s in r["_seg"].values() for c in s["cache_samples"]]
        res["configs"][cfg] = {
            "n_runs": len(rs), "errors": [r["error"] for r in rs if r["error"]], "caps": sum(len(r["caps"]) for r in rs),
            "cap_detail": [c for r in rs for c in r["caps"]],
            "segments": segs, "cache_p50_mb": q(allc, 0.5), "cache_p95_mb": q(allc, 0.95), "cache_max_4hz_mb": max(allc, default=None),
            "fp_max_mb": max((s["fp_max_mb"] or 0) for r in rs for s in r["_seg"].values()),
            "headroom_min_mb": min((s["headroom_min_mb"] or 1e9) for r in rs for s in r["_seg"].values()),
            "throughput_tok_s": sum(x["n_tokens"] for x in rec) / sum(x["service_s"] for x in rec),
            "ttft_p50_s": q([x["ttft_s"] for x in rec], 0.5), "ttft_p95_s": q([x["ttft_s"] for x in rec], 0.95),
            "service_total_s": [sum(x["service_s"] for x in r["records"]) for r in rs],
            "B3_ext_s": [[e["s"] for e in r["checks"].get("B3_ext", [])] for r in rs],
            "B3_kv_mb": [r["checks"].get("B3_kv_mb") for r in rs],
            "B5_restore_s": q([c["restore_s"] for r in rs for c in r["checks"].get("B5_cycles", [])], 0.5),
            "B6_decode_s": [r["checks"].get("B6_decode_s") for r in rs],
            "wall_s": [r["wall_s"] for r in rs]}
    # E1 per limit (Phase B)
    dflt = by_cfg.get("default", [])
    for cfg, L in LIMITS.items():
        if cfg not in by_cfg:
            continue
        rs = by_cfg[cfg]
        mx_reads = max([s["cache_max_mb"] or 0 for r in rs for s in r["_seg"].values()] +
                       [s["boundary_max_mb"] or 0 for r in rs for s in r["_seg"].values()] +
                       [s["cache_end_mb"] or 0 for r in rs for s in r["_seg"].values()])
        smp = [c for r in rs for s in r["_seg"].values() for c in s["cache_samples"] if c is not None]
        share = sum(1 for c in smp if c <= L + TRIM_MB) / len(smp) if smp else None
        binds = {}
        for name in rs[0]["_seg"]:
            dm = max((x["_seg"][name]["cache_max_mb"] or 0) for x in dflt if name in x["_seg"]) if dflt else None
            binds[name] = (dm is not None and dm > L)
        res["E1"][cfg] = {"limit_mb": L, "max_read_mb": mx_reads, "overshoot_mb": mx_reads - L,
                          "E1a_pass": mx_reads <= L + ALLOW_MB, "share_le_limit_plus64": share,
                          "E1b_pass": share is not None and share >= TRIM_SHARE, "E1c_binds_by_segment": binds,
                          "selectable": cfg != "C0"}
    # correctness
    ref = None
    mism, compared = [], 0
    for r in runs:
        if r["error"]:
            continue
        sig = toks_signature(r)
        if ref is None:
            ref = (r["config"], r["pass"], sig)
            continue
        for k, v in sig.items():
            if k in ref[2]:
                compared += 1
                if ref[2][k] != v:
                    mism.append({"config": r["config"], "pass": r["pass"], "item": k})
    b5 = [c for r in runs for c in r["checks"].get("B5_cycles", [])]
    b5_cross = {}
    for r in runs:
        for c in r["checks"].get("B5_cycles", []):
            b5_cross.setdefault((c["c"], c["sid"]), set()).add(json.dumps(c["toks"]))
    b7_within = all(all(b["toks"] == next(x for x in r["checks"]["B7"] if x["n"] == b["n"] and x["rep"] == 0)["toks"]
                        and b["fp"] == next(x for x in r["checks"]["B7"] if x["n"] == b["n"] and x["rep"] == 0)["fp"]
                        for b in r["checks"].get("B7", [])) for r in runs if r["checks"].get("B7"))
    res["K"] = {
        "K1_items_compared": compared, "K1_mismatches": mism, "K1_pass": not mism and compared > 0,
        "K1_B7_within_run_pass": b7_within,
        "K2_live_fp": [r["checks"].get("K2_n1_live_fp_ok") for r in runs], "K2_pass": all(r["checks"].get("K2_n1_live_fp_ok") for r in runs),
        "K3_restores": len(b5), "K3_fp_ok": sum(1 for c in b5 if c["fp_ok"]),
        "K3_continuations_identical_across_configs": all(len(v) == 1 for v in b5_cross.values()) and bool(b5_cross),
        "K4_weights": d["weights_fp_checks"], "K4_pass": all(w["ok"] for w in d["weights_fp_checks"]),
        "K5_errors": [(r["config"], r["pass"], r["error"]) for r in runs if r["error"]], "K5_pass": not any(r["error"] for r in runs),
        "reference": ref[:2] if ref else None}
    res["K"]["K3_pass"] = res["K"]["K3_restores"] > 0 and res["K"]["K3_fp_ok"] == res["K"]["K3_restores"] and \
        res["K"]["K3_continuations_identical_across_configs"]
    res["session"] = {"swap_growth_mb": d.get("session_swap_growth_mb"), "session_stop": d.get("session_stop"),
                      "store_bytes": d.get("store_bytes_written"), "proc_disk_written_mb": d.get("proc_disk_written_mb")}
    for r in runs:
        for s in r["_seg"].values():
            s.pop("cache_samples", None)
        r.pop("_seg", None)
    return res


def main():
    p = sys.argv[sys.argv.index("--in") + 1] if "--in" in sys.argv else os.path.join(ROOT, "results", "p4d4", "char", "char.json")
    d = json.load(open(p))
    res = analyse(d)
    json.dump(res, open(os.path.join(os.path.dirname(p), "analysis.json"), "w"), indent=1, default=str)
    for cfg, c in res["configs"].items():
        print(f"{cfg:8s} cacheP95 {c['cache_p95_mb']:.0f} max4Hz {c['cache_max_4hz_mb']:.0f} fpmax {c['fp_max_mb']:.0f} "
              f"hrmin {c['headroom_min_mb']:.0f} thr {c['throughput_tok_s']:.0f} ttftP50 {c['ttft_p50_s']:.3f} P95 {c['ttft_p95_s']:.3f} "
              f"caps {c['caps']} err {len(c['errors'])} svc {['%.1f' % x for x in c['service_total_s']]}")
        for name, s in c["segments"].items():
            print(f"    {name:15s} cmax {s['cache_max_mb'] or 0:7.0f} bmax {s['boundary_max_mb'] or 0:7.0f} cend {s['cache_end_mb_max']:7.0f} "
                  f"amax {s['active_max_mb'] or 0:6.0f} peak {s['peak_mb'] or 0:6.0f} fp {s['fp_max_mb'] or 0:6.0f} hr {s['headroom_min_mb'] or 0:6.0f} "
                  f"ttft50 {s['ttft_p50_s'] or 0:.3f} t {s['seconds_mean']:.1f}")
    for cfg, e in res["E1"].items():
        print(cfg, {k: v for k, v in e.items() if k != "E1c_binds_by_segment"}, "binds", sum(e["E1c_binds_by_segment"].values()), "/", len(e["E1c_binds_by_segment"]))
    print("K", json.dumps({k: v for k, v in res["K"].items() if k not in ("K4_weights",)}, default=str)[:1500])


if __name__ == "__main__":
    main()
