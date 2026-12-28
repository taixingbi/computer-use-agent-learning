"""P4-D6 descriptive companion (not gates): per run, how it ended (projected trip / guard trip / complete), when, in
which co-tenant segment and with how much co-tenant memory held; minimum headroom against the 4,096 MiB guard;
restores and their verification; swap growth. Writes results/p4d6/describe.json.

  .venv/bin/python experiments/p4d6/describe6.py
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
R = os.path.join(ROOT, "results", "p4d6")
rows = []
for sub, pre in (("primary", "pol_s"), ("phasee", "pol_"), ("w1", "limit_s")):
    d = os.path.join(R, sub)
    if not os.path.isdir(d):
        continue
    for f in sorted(os.listdir(d)):
        if not (f.startswith(pre) and f.endswith(".json")):
            continue
        x = json.load(open(os.path.join(d, f)))
        for r in x["runs"]:
            ab = r["abort"] or {}
            hs = [s["headroom_mb"] for s in r["samples"]]
            sw = [s["swap_mb"] for s in r["samples"]]
            recs = r["records"]
            rows.append({"phase": sub, "seed": x["seed"], "workload": x.get("workload") or r.get("workload"),
                         "policy": r.get("policy") or r.get("config"),
                         "end": "projected" if ab.get("projected") else ("guard" if ab else "complete"),
                         "why": ab.get("why"), "el_s": round(ab.get("el") or r["wall_s"], 1), "seg": ab.get("seg"),
                         "co_held_mb": round(ab.get("co_held_mb") or 0), "served": len(recs), "n": r["n_requests"],
                         "min_headroom_mb": round(min(hs)), "below_guard": min(hs) < 4096,
                         "swap_growth_mb": round(max(sw) - sw[0], 1) if sw else None,
                         "restores": sum(1 for q in recs if (q.get("miss") or "").startswith("restore")),
                         "restores_fp_ok": sum(1 for q in recs if q.get("fp_ok") is True),
                         "silent_wrong": sum(1 for q in recs if q.get("fp_ok") is False),
                         "live_kv_at_stop_mb": round(ab.get("live_kv_mb") or 0),
                         "store_gb": round((r.get("store_bytes_written") or 0) / 1e9, 2)})
json.dump(rows, open(os.path.join(R, "describe.json"), "w"), indent=1)
for x in rows:
    print({k: x[k] for k in ("phase", "seed", "workload", "policy", "end", "el_s", "seg", "co_held_mb", "served", "n",
                             "min_headroom_mb", "below_guard", "swap_growth_mb", "restores", "restores_fp_ok",
                             "live_kv_at_stop_mb", "store_gb")})
s = [x for x in rows if x["phase"] == "primary"]
print("primary runs", len(s), "projected", sum(x["end"] == "projected" for x in s), "guard", sum(x["end"] == "guard" for x in s),
      "below_guard", sum(x["below_guard"] for x in s), "with co-tenant held >= 1 GB", sum(x["co_held_mb"] >= 1000 for x in s),
      "restores", sum(x["restores"] for x in s), "fp_ok", sum(x["restores_fp_ok"] for x in s))
