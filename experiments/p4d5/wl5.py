"""P4-D5 workloads (docs/P4D5_PROTOCOL.md section 6). Deterministic multi-session agent traces.

A trace is a list of requests. Its CONTENT (kind, session, parent, token counts, text seeds, retirements) is drawn
from one RNG and does not depend on timing or policy; arrival times come from a second RNG. Every policy therefore
serves exactly the same computations and decoded tokens can be compared request by request.

Kinds:
  new     a new session: a prefix of n_pre tokens (system prompt + task context) and its first turn
  turn    a revisit: n_new new tokens (tool output / user message) appended to an open session
  branch  an agent branch: a new session that starts from the full current history of an open parent session,
          then appends its own n_new tokens (the parent stays open)
Every request then greedy-decodes DECODE tokens. A session whose history passes `retire` tokens completes after its
request (its state is dropped by every policy).

Arrivals: exponential gaps with mean `gap` (Phase C value fixed by the frozen calibration rule, protocol 6.3), plus
`idle` idle periods of `idle_s` seconds at seeded times; the first `revisit_k` requests after an idle period revisit the
least-recently-used open sessions ("short idle periods followed by revisits"). `burst` > 0 makes arrivals come in
groups of `burst` requests 0.3 s apart (Phase E arrival-pattern variant).
"""
from __future__ import annotations

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4d4"))
import wl4  # noqa: E402

text_ids = wl4.text_ids
make_schedule = wl4.make_schedule
DECODE = 32

BASE = {"n_open": 8, "cap_open": 10, "pre": [2048, 3072, 4096], "turn": [256, 512, 768], "p_branch": 0.08,
        "p_new_below": 0.6, "retire": 10240, "loc": 0.5, "idle": 2, "idle_s": 20.0, "revisit_k": 4, "burst": 0}
WORKLOADS = {
    "WA": dict(BASE),                                                                       # primary (Phase C)
    "WR": dict(BASE, n_open=12, cap_open=14, pre=[512, 768, 1024, 1536], turn=[96, 128, 256], retire=4096),
    "WL": dict(BASE, n_open=6, cap_open=7, pre=[8192, 12288], turn=[512, 1024], retire=20480, p_branch=0.04),
    "WB": dict(BASE, cap_open=16, p_branch=0.25),
    "WU": dict(BASE, burst=4),
}


def make_trace(seed, T_end, wname, gap):
    w = WORKLOADS[wname]
    rk, rt = random.Random(5000 + seed), random.Random(5500 + seed)
    open_, hist, reqs, nsid = [], {}, [], 0          # open_: LRU order (least recent first)
    idle_at = sorted(rt.uniform(70.0, T_end - 70.0) for _ in range(w["idle"]))
    t, pending_revisit, burst_left = 3.0, 0, 0
    while t < T_end - 15:
        r = {"i": len(reqs), "t_arr": round(t, 3), "text_seed": rk.randrange(10 ** 6), "parent": None}
        u = rk.random()
        if not open_ or (len(open_) < w["n_open"] and u < w["p_new_below"]):
            sid = f"s{nsid}"; nsid += 1
            r.update({"kind": "new", "sid": sid, "n_pre": rk.choice(w["pre"]), "n_new": rk.choice(w["turn"])})
            hist[sid] = r["n_pre"] + r["n_new"]
            open_.append(sid)
        elif pending_revisit == 0 and len(open_) < w["cap_open"] and rk.random() < w["p_branch"]:
            par = rk.choice(open_)
            sid = f"s{nsid}"; nsid += 1
            r.update({"kind": "branch", "sid": sid, "parent": par, "n_pre": hist[par], "n_new": rk.choice(w["turn"])})
            hist[sid] = hist[par] + r["n_new"]
            open_.remove(par); open_.append(par); open_.append(sid)
        else:
            if pending_revisit > 0:
                sid = open_[0]; pending_revisit -= 1
            else:
                wts = [(i + 1) ** w["loc"] for i in range(len(open_))]
                sid = rk.choices(open_, weights=wts)[0]
            r.update({"kind": "turn", "sid": sid, "n_pre": hist[sid], "n_new": rk.choice(w["turn"])})
            hist[sid] += r["n_new"]
            open_.remove(sid); open_.append(sid)
        hist[r["sid"]] += DECODE
        r["retire"] = hist[r["sid"]] > w["retire"]
        if r["retire"]:
            open_.remove(r["sid"])
        reqs.append(r)
        # next arrival
        if w["burst"] and burst_left > 0:
            dt, burst_left = 0.3, burst_left - 1
        else:
            dt = rt.expovariate(1.0 / (gap * (w["burst"] or 1)))
            burst_left = (w["burst"] - 1) if w["burst"] else 0
        if idle_at and t + dt >= idle_at[0]:
            t = idle_at.pop(0) + w["idle_s"]; pending_revisit = w["revisit_k"]
        else:
            t += dt
    return {"seed": seed, "workload": wname, "gap": gap, "params": w, "reqs": reqs, "idle": w["idle"]}


def kv_mb_est(L):
    """Phase A: allocated live KV of one state after its first decoded token = 20 MiB (sliding layers) + 16 KiB per
    token (4 global layers), KVCache rounded up to 256-token steps."""
    return 20.0 + (((L + 255) // 256) * 256) * 16384 / (1024 * 1024)
