"""P4-D4 workloads (docs/P4D4_PROTOCOL.md section 6).

W1 is the P4-D3 frozen workload (experiments/p4d3/wl.py) unchanged, with its frozen mean gap 1.9 s: the generator
below reproduces wl.make_trace exactly for W1 (unit test). W2r1..W2r3 are a pre-registered ladder of lower-intensity
variants (fewer distinct prefill sizes, fewer recomputes, fewer resident sessions, earlier retirement, longer gaps),
fixed before any P4-D4 run; one rung is selected by the frozen rule of protocol section 11 from Phase C data.

The request CONTENT is drawn from one RNG and does not depend on timing or configuration; arrival times from a second
RNG scaled by the gap. Every configuration serves exactly the same computations, so tokens compare request by request.

Schedule (section 6): warm 5 s, 40 s without co-tenant, then mod / burst / cpu / sust in a seeded order, then 25 s
without co-tenant (P4-D3's structure without the 3 GiB "high" block, shortened holds).
"""
from __future__ import annotations

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4d3"))
import wl as WL3  # noqa: E402

TURN, DECODE = WL3.TURN, WL3.DECODE
Server = WL3.Server
text_ids = WL3.text_ids

WORKLOADS = {
    #       prefix lengths                     p_new p_rec r_max retire gap_s
    "W1":   {"lens": list(range(512, 1153, 64)), "p_new": 0.15, "p_rec": 0.15, "r_max": 6, "retire": 2048, "gap": 1.9},
    "W2r1": {"lens": [512, 768], "p_new": 0.15, "p_rec": 0.05, "r_max": 4, "retire": 1536, "gap": 2.5},
    "W2r2": {"lens": [512], "p_new": 0.15, "p_rec": 0.0, "r_max": 3, "retire": 1280, "gap": 3.0},
    "W2r3": {"lens": [384], "p_new": 0.15, "p_rec": 0.0, "r_max": 2, "retire": 1024, "gap": 3.0},
}
W2_LADDER = ["W2r1", "W2r2", "W2r3"]


def make_trace(seed, T_end, wname):
    w = WORKLOADS[wname]
    rk, rt = random.Random(3000 + seed), random.Random(4000 + seed)
    resident, hist, reqs, nsid = [], {}, [], 0
    t = 3.0
    while t < T_end - 10:
        p = rk.random()
        ev = []
        if not resident or p < w["p_new"]:
            kind, sid, n_pre = "new", f"u{nsid}", rk.choice(w["lens"]); nsid += 1
            if len(resident) >= w["r_max"]:
                ev.append(resident.pop(0))
            resident.append(sid); hist[sid] = n_pre
        else:
            if p < w["p_new"] + w["p_rec"]:
                kind, sid = "recompute", rk.choice(resident)
            else:
                wts = [(i + 1) ** 1.0 for i in range(len(resident))]
                kind, sid = "turn", rk.choices(resident, weights=wts)[0]
            n_pre = hist[sid]
            resident.remove(sid); resident.append(sid)
        hist[sid] += TURN + DECODE
        retire = hist[sid] > w["retire"]
        if retire:
            resident.remove(sid)
        reqs.append({"i": len(reqs), "t_arr": round(t, 3), "sid": sid, "kind": kind, "n_pre": n_pre,
                     "text_seed": rk.randrange(10**6), "evict": ev, "retire": retire})
        t += rt.expovariate(1.0 / w["gap"])
    return {"seed": seed, "workload": wname, "gap": w["gap"], "reqs": reqs}


RAMP = 512.0


def make_schedule(seed, smoke=False):
    """(t, kind, arg) events, identical for every configuration of a seed (and both workloads)."""
    if smoke:
        return [(0, "seg", "warm"), (5, "seg", "neg_infer"), (30, "seg", "mod"), (33, "mem", (1536, RAMP)),
                (50, "mem", (0, RAMP)), (55, "seg", "neg_infer"), (75, "end", None)], 75.0
    rng = random.Random(7000 + seed)
    blocks = ["mod", "burst", "cpu", "sust"]
    rng.shuffle(blocks)
    p, t = [(0, "seg", "warm"), (5, "seg", "neg_infer")], 45.0
    for b in blocks:
        p.append((t, "seg", b))
        if b == "mod":
            p += [(t + 3, "mem", (1536, RAMP)), (t + 36, "mem", (0, RAMP))]; t += 45
        elif b == "burst":
            on = t + 3
            for _ in range(3):
                p += [(on, "mem", (2048, 0)), (on + 6, "mem", (0, 0))]; on += 18
            t = on + 3
        elif b == "cpu":
            p += [(t, "cpu", 4), (t + 30, "cpu", 0)]; t += 35
        elif b == "sust":
            p += [(t + 3, "mem", (2048, RAMP)), (t + 78, "mem", (0, RAMP))]; t += 90
    p += [(t, "seg", "neg_infer"), (t + 25, "end", None)]
    return p, t + 25
