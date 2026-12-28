"""P4-D6 POST-HOC, descriptive (Amendment 1 item 6): apply the P4-D6 D5 request-level projection rule to the P4-D4
gemma-4-E4B W1 records (seeds 71-73, every configuration), to read gate A1 across models. Not a gate.

For each served request: headroom = last 4 Hz sample at or before its start; growth = the P4-D5 gemma KV fit
(20 MiB + 16 KiB / token) for the request kind (as limit6.growth_mb); T2k = 1,730 MB (P4-D5 Phase A). Reports the
first request the rule would have refused, and whether the run would have ended as a projected trip.

  .venv/bin/python experiments/p4d6/posthoc_gemma6.py
"""
import bisect
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
T2K_G, TURN, DEC = 1730.0, 96, 16
kv = lambda n: 20.0 + n * 16 / 1024.0  # noqa: E731


def growth(r):
    if r["kind"] == "new":
        return kv(r["n_pre"] + TURN + DEC)
    if r["kind"] == "recompute":
        return kv(r["n_pre"] + TURN + DEC)
    return kv(r["n_pre"] + TURN + DEC) - kv(r["n_pre"])


out = []
for s in (71, 72, 73):
    d = json.load(open(os.path.join(ROOT, f"results/p4d4/primary/limit_s{s}.json")))
    for run in d["runs"]:
        if run["workload"] != "W1":
            continue
        ts = [x["t"] - run["t0"] for x in run["samples"]]
        first = None
        for r in run["records"]:
            j = bisect.bisect_right(ts, r["t_start"]) - 1
            if j < 0:
                continue
            h = run["samples"][j]["headroom_mb"]
            if h - (growth(r) + T2K_G) < 4608.0:
                first = {"request": r["i"], "el": round(r["t_start"], 1), "headroom_mb": round(h), "seg": r["seg"],
                         "cache_mb": round(run["samples"][j].get("mx_cache_mb") or 0)}
                break
        out.append({"seed": s, "config": run["config"], "guard_trip": run["abort"] is not None,
                    "served": len(run["records"]), "n": run["n_requests"],
                    "min_headroom_mb": round(min(x["headroom_mb"] for x in run["samples"])),
                    "would_projected_trip": first is not None, "first_refused": first})
json.dump(out, open(os.path.join(ROOT, "results/p4d6/posthoc_gemma_projection.json"), "w"), indent=1)
for o in out:
    print(o)
