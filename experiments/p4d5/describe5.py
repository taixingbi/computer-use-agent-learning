"""P4-D5 post-freeze DESCRIPTIVE analysis (not a gate; protocol Amendment 1 item 3).

  .venv/bin/python experiments/p4d5/describe5.py [--dir results/p4d5/primary] [--tag pol_s] [--out describe.json]

Per run: per-block exposure (seconds the co-tenant held >= 90% of its target), per-block P95 TTFT and minimum
headroom, live KV at the minimum; write mix of offloads; speed probe and thermal level; token agreement with UNB on
matched requests whose session state (and, for branches, the parent's) was never recomputed in either policy
("lineage-clean").
"""
from __future__ import annotations

import json
import os
import statistics as stt
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4d3"))
import analyze_alloc as AA  # noqa: E402

q = AA.q


def tainted_at(run):
    """i -> True if, by the time request i was served, its session state descends from a recompute."""
    taint, out = set(), {}
    by_i = {r["i"]: r for r in run["records"]}
    trace = {r["i"]: r for r in run.get("_trace", [])}
    for i in sorted(by_i):
        r = by_i[i]
        par = trace.get(i, {}).get("parent")
        if r["kind"] == "branch" and par in taint:
            taint.add(r["sid"])
        if (r["miss"] or "").startswith("recompute"):
            taint.add(par if (r["kind"] == "branch" and par) else r["sid"])
            if r["kind"] == "branch":
                taint.add(r["sid"])
        out[i] = r["sid"] in taint
    return out


def block_stats(run):
    S, R = run["samples"], run["records"]
    segs = []
    for s in S:
        if not segs or segs[-1] != s.get("seg"):
            segs.append(s.get("seg"))
    out = {}
    for sg in dict.fromkeys(segs):
        ss = [s for s in S if s.get("seg") == sg]
        held = sum(0.25 for s in ss if (s.get("co_target_mb") or 0) > 0 and (s.get("co_held_mb") or 0) >= 0.9 * s["co_target_mb"])
        rr = [r for r in R if r["seg"] == sg]
        j = min(range(len(ss)), key=lambda k: ss[k]["headroom_mb"]) if ss else None
        out[sg] = {"held_s": held, "n_req": len(rr), "p95_ttft": q([r["ttft"] for r in rr], 0.95),
                   "min_headroom": ss[j]["headroom_mb"] if ss else None,
                   "live_kv_at_min": ss[j].get("seg_live_kv_mb") if ss else None,
                   "fp_at_min": ss[j].get("fp_mb") if ss else None}
    return out


def main():
    a = sys.argv
    d = a[a.index("--dir") + 1] if "--dir" in a else "results/p4d5/primary"
    tag = a[a.index("--tag") + 1] if "--tag" in a else "pol_s"
    res = {}
    for f in sorted(os.listdir(d)):
        if not (f.startswith(tag) and f.endswith(".json")):
            continue
        D = json.load(open(os.path.join(d, f)))
        key = f"{D['workload']}_{D['seed']}"
        runs = {r["policy"]: r for r in D["runs"]}
        for r in runs.values():
            r["_trace"] = D["trace"]["reqs"]
        res[key] = {}
        unb = runs.get("UNB")
        tu = tainted_at(unb) if unb else {}
        for p, r in runs.items():
            ev = [e for e in r["events"] if e["op"] == "offload"]
            # Amendment 2: a failed idle re-check is explained if, after the state's last own request and before the
            # check, a branch request recomputed it as a parent (recompute does not bump the version)
            trq = {t["i"]: t for t in D["trace"]["reqs"]}
            bad = []
            for b in r["fpchecks"]:
                if b["ok"]:
                    continue
                own = [x["t_done"] for x in r["records"] if x["sid"] == b["sid"] and x["t_done"] <= b["el"] + 0.5]
                last_own = max(own) if own else -1.0
                expl = any(trq[x["i"]].get("parent") == b["sid"] and (x["miss"] or "").startswith("recompute")
                           and last_own <= x["t_done"] <= b["el"] + 0.5 for x in r["records"])
                bad.append({"sid": b["sid"], "el": b["el"], "explained_by_parent_recompute": expl})
            m = {"fpchecks_failed": bad, "fpchecks_total": len(r["fpchecks"]),
                 "blocks": block_stats(r), "probe_s": r["probe"]["total_s"],
                 "thermal_max": max((lv for _, lv in r["thermal"] if lv is not None), default=None),
                 "offloads": len(ev), "offload_zero_byte": sum(1 for e in ev if e["bytes"] == 0),
                 "offload_mb_mean": stt.fmean(e["bytes"] for e in ev) / 1e6 if ev else None,
                 "store_gb": r["store_bytes_written"] / 1e9, "abort": r["abort"]}
            if unb and p != "UNB":
                tp = tainted_at(r)
                A = {x["i"]: x for x in unb["records"]}
                pr = [(A[x["i"]], x) for x in r["records"] if x["i"] in A]
                clean = [(u, x) for u, x in pr if not tu.get(x["i"]) and not tp.get(x["i"])]
                m["agreement_all"] = sum(u["toks"] == x["toks"] for u, x in pr) / len(pr) if pr else None
                m["agreement_lineage_clean"] = sum(u["toks"] == x["toks"] for u, x in clean) / len(clean) if clean else None
                m["n_clean"], m["n_matched"] = len(clean), len(pr)
            res[key][p] = m
    out = a[a.index("--out") + 1] if "--out" in a else os.path.join(d, "describe.json")
    json.dump(res, open(out, "w"), indent=1, default=str)
    for k, v in res.items():
        for p, m in v.items():
            print(k, p, {x: (round(y, 3) if isinstance(y, float) else y) for x, y in m.items() if x != "blocks"})
            for sg, b in m["blocks"].items():
                print("    ", sg, {x: (round(y, 2) if isinstance(y, float) else y) for x, y in b.items()})


if __name__ == "__main__":
    main()
