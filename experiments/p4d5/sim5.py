"""P4-D5 frozen gap-calibration rule (docs/P4D5_PROTOCOL.md section 6.3) and offline residency simulation.

  .venv/bin/python experiments/p4d5/sim5.py [--scale results/p4d5/scale/scale.json] [--seed 80] [--workload WA]

Replays a trace's residency decisions for every policy (the same rules as pol5.Policy, with the Phase A KV-size model
wl5.kv_mb_est) and costs each request with a service-time model fitted on Phase B measurements:
  prefill(n new tokens at context c) = n x per-token time interpolated in c from B4 (turns) and B1 (single prefills)
  recompute(L) and restore(L): interpolated from B7; decode: B1 decode tokens per second.
Predicted utilisation = total service seconds / trace span. Rule: the gap is the smallest value of GAPS for which every
Phase C policy's predicted utilisation on dev seed 80 is <= U_MAX; if none qualifies, the largest gap.
"""
from __future__ import annotations

import bisect
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import wl5  # noqa: E402

GAPS = [2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0]
U_MAX = 0.75
T_END = 300.0
POLS = {"UNB": (None, None, False), "CAP6": (6, None, False), "LRU512": (None, 512.0, False), "OFF512": (None, 512.0, True)}


def interp(xs, ys, x):
    if x <= xs[0]:
        return ys[0] * x / xs[0] if xs[0] else ys[0]
    if x >= xs[-1]:
        return ys[-1] + (ys[-1] - ys[-2]) / (xs[-1] - xs[-2]) * (x - xs[-1])
    j = bisect.bisect_right(xs, x)
    f = (x - xs[j - 1]) / (xs[j] - xs[j - 1])
    return ys[j - 1] + f * (ys[j] - ys[j - 1])


class Cost:
    def __init__(self, scale):
        sg = scale["segments"]
        b7 = sorted(sg["B7"]["rows"], key=lambda r: r["L"])
        self.rL = [r["L"] for r in b7]
        self.rec = [r["recompute_s"] for r in b7]
        self.rst = [r["restore_warm_s"] for r in b7]
        self.off = [r["offload_s"] for r in b7]
        b4 = sorted(sg["B4"]["rows"], key=lambda r: r["tokens"])
        self.tc = [r["tokens"] - 512 - 32 for r in b4]          # context before the turn
        self.tp = [r["ttft_s"] / 512 for r in b4]               # seconds per new token at that context
        b1 = sg["B1"]["rows"]
        self.dec = sum(r["after_decode"]["decode_tok_s"] for r in b1 if r["L"] <= 8192) / max(1, sum(1 for r in b1 if r["L"] <= 8192))

    def prefill(self, n, ctx):
        if n >= 1024:                                            # a long prefill: recompute-like cost
            return interp(self.rL, self.rec, ctx + n) - (interp(self.rL, self.rec, ctx) if ctx else 0.0)
        return n * interp(self.tc, self.tp, ctx)

    def decode(self, n):
        return n / self.dec


def simulate(trace, pol, cost):
    cap_n, budget, off = POLS[pol]
    res, lru, hist, files = {}, [], {}, set()           # res: sid -> kv MB
    tot, misses, writes = 0.0, 0, 0

    def live():
        return sum(res.values())

    def drop(v):
        nonlocal tot, writes
        if off:
            tot += interp(cost.rL, cost.off, hist[v]); files.add(v); writes += 1
        res.pop(v); lru.remove(v)

    def room(need, protect):
        if budget is None:
            return
        while live() + need > budget:
            vs = [v for v in lru if v not in protect]
            if not vs:
                break
            drop(vs[0])

    for r in trace["reqs"]:
        sid = r["sid"]
        if r["kind"] == "new":
            room(wl5.kv_mb_est(r["n_pre"] + r["n_new"] + 32), set())
            tot += cost.prefill(r["n_pre"] + r["n_new"], 0)
            hist[sid] = r["n_pre"] + r["n_new"]
        else:
            src = r["parent"] if r["kind"] == "branch" else sid
            if src not in res:
                misses += 1
                room(wl5.kv_mb_est(hist[src]), {src})
                tot += interp(cost.rL, cost.rst, hist[src]) if (off and src in files) else interp(cost.rL, cost.rec, hist[src])
                res[src] = wl5.kv_mb_est(hist[src]); lru.append(src)
            if src in lru:
                lru.remove(src)
            lru.append(src)
            if r["kind"] == "branch":
                room(wl5.kv_mb_est(hist[src] + r["n_new"] + 32), {src})
                hist[sid] = hist[src]
            tot += cost.prefill(r["n_new"], hist[sid])
            hist[sid] += r["n_new"]
        tot += cost.decode(32)
        hist[sid] += 32
        res[sid] = wl5.kv_mb_est(hist[sid])
        if sid in lru:
            lru.remove(sid)
        lru.append(sid)
        protect = {sid} | ({r["parent"]} if r["parent"] else set())
        if r["retire"]:
            res.pop(sid); lru.remove(sid)
        if cap_n is not None:
            while len(res) > cap_n:
                drop([v for v in lru if v not in protect][0])
        if budget is not None:
            while live() > budget and [v for v in lru if v not in protect]:
                drop([v for v in lru if v not in protect][0])
    span = trace["reqs"][-1]["t_arr"] if trace["reqs"] else 1.0
    return {"util": tot / span, "service_s": tot, "misses": misses, "offloads": writes, "n": len(trace["reqs"])}


def calibrate(scale, seed=80, wname="WA", pols=("UNB", "CAP6", "LRU512", "OFF512")):
    cost = Cost(scale)
    table = {}
    chosen = None
    for g in GAPS:
        tr = wl5.make_trace(seed, T_END, wname, g)
        table[g] = {p: simulate(tr, p, cost) for p in pols}
        if chosen is None and all(v["util"] <= U_MAX for v in table[g].values()):
            chosen = g
    return (chosen if chosen is not None else GAPS[-1]), table


def main():
    a = sys.argv
    sp = a[a.index("--scale") + 1] if "--scale" in a else "results/p4d5/scale/scale.json"
    seed = int(a[a.index("--seed") + 1]) if "--seed" in a else 80
    wname = a[a.index("--workload") + 1] if "--workload" in a else "WA"
    g, table = calibrate(json.load(open(sp)), seed, wname)
    for gap, row in table.items():
        print(gap, {p: (round(v["util"], 2), v["misses"], v["offloads"]) for p, v in row.items()})
    print("chosen gap", g)


if __name__ == "__main__":
    main()
