"""P4-C design: arrival traces, scheduling policies and a development-only queue simulator (docs/P4C_PROTOCOL.md).

Pure code, no LM Studio. The live runner (run.py) uses the same trace generator and policy objects, so the
policies that run against the server are exactly the ones unit-tested and simulated here.

Policies choose among the head-of-line requests of the sessions with queued work (requests of one session are
always served in arrival order). They see only the past: arrivals up to now, their own dispatch history and the
fixed capacity model's predicted cache state. Nothing about future arrivals or future cache states is available.

  FIFO  earliest arrival.
  RR    next session in cyclic session order after the last one served.
  CA    cache-aware: fewest predicted uncached tokens (frozen model B: record-LRU, 1,792 MiB), ties by arrival.
  RR and CA share a waiting-time override: if any head-of-line request has waited >= W_MAX_S, the oldest such
  request is served (and logged as a fairness override).
"""
from __future__ import annotations

import hashlib
import importlib.util
import inspect
import json
import math
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.runtime import cache_state  # noqa: E402
from adaptive_memory.runtime.cache_state import CHUNK, RecordLRUEstimator, key_hex  # noqa: E402

P2G = json.loads((ROOT / "results/p2g/frozen_model.json").read_text())["estimator"]
MODEL_B = {"kv_mib": P2G["kv_mib"], "rot_mib": P2G["rot_mib"], "budget_mib": 1792.0, "window_chunks": P2G["window_chunks"]}

SUFFIX = 128            # unique per-request tokens at the end of each prompt
TEMPLATE = 5            # chat-template tokens of a rendered prompt
W_MAX_S = 20.0          # waiting-time override for RR and CA (frozen in the protocol)
POLICIES = ("FIFO", "RR", "CA")


def estimator():
    return RecordLRUEstimator(**MODEL_B)


def code_hash():
    src = "".join(inspect.getsource(o) for o in (cache_state.RecordLRUEstimator, cache_state.key_hex, choose, make_trace))
    return hashlib.sha256(src.encode()).hexdigest()[:16]


# ------------------------------------------------------------------ workloads and traces
WORKLOADS = {
    # name: session prefix lengths, popularity, arrival process, mean inter-arrival (s), requests per trace
    "HC8C": {"lengths": [8192] * 6, "pop": "cyclic", "arr": "bursty", "gap_s": 3.5, "n": 24},    # primary: high contention
    "LC4":  {"lengths": [4096] * 4, "pop": "uniform", "arr": "poisson", "gap_s": 2.0, "n": 24},   # low contention
    "NC8Z": {"lengths": [8192] * 5, "pop": "zipf", "arr": "bursty", "gap_s": 3.5, "n": 24},       # near capacity, skewed
    "MIXC": {"lengths": [8192] * 3 + [4096] * 4, "pop": "cyclic", "arr": "bursty", "gap_s": 3.0, "n": 24},  # mixed 4K/8K
}
PRIMARY = "HC8C"
BURST_MEAN = 4          # bursty arrivals: burst sizes geometric with this mean, 0.3 s apart inside a burst
BURST_DT = 0.3


@dataclass
class Req:
    rid: int
    sid: int
    arr: float
    L: int
    turn: int = 0
    n_tokens: int = 0
    keys: list = field(default_factory=list)


def make_trace(workload, seed):
    """Deterministic logical trace: arrival offsets (s from run start) and the session of every request. Content is
    derived from (trace id, session, turn) only, so every policy receives byte-identical prompts at identical times."""
    w = WORKLOADS[workload]
    r = random.Random(seed)
    n_s = len(w["lengths"])
    wts = [1.0] * n_s if w["pop"] == "uniform" else [1 / (i + 1) for i in range(n_s)]
    sids = r.choices(range(n_s), weights=wts, k=w["n"])
    if w["pop"] == "cyclic":                                  # round-robin-like: sessions in fixed cyclic order
        sids = [i % n_s for i in range(w["n"])]
    t, arr = 0.0, []
    if w["arr"] == "poisson":
        for _ in range(w["n"]):
            arr.append(round(t, 3)); t += r.expovariate(1 / w["gap_s"])
    else:
        while len(arr) < w["n"]:
            b = 1
            while r.random() > 1 / BURST_MEAN:
                b += 1
            for j in range(b):
                if len(arr) < w["n"]:
                    arr.append(round(t + j * BURST_DT, 3))
            t += r.expovariate(1 / (w["gap_s"] * BURST_MEAN))
    turns, out = {}, []
    for i, (s, a) in enumerate(zip(sids, arr)):
        turns[s] = turns.get(s, -1) + 1
        out.append({"rid": i, "sid": s, "arr": a, "L": w["lengths"][s], "turn": turns[s]})
    return {"workload": workload, "seed": seed, "requests": out}


# ------------------------------------------------------------------ policies
class SchedState:
    def __init__(self, policy, n_sessions):
        self.policy = policy
        self.last_sid = -1
        self.n_sessions = n_sessions


def heads(queue):
    """Head-of-line request of every session with queued work (per-session FIFO)."""
    h = {}
    for q in sorted(queue, key=lambda q: (q.arr, q.rid)):
        h.setdefault(q.sid, q)
    return list(h.values())


def choose(queue, now, st, est):
    """Pick the next request. Returns (request, info) where info records the decision inputs (all known at decision
    time) for the decision log."""
    hs = heads(queue)
    pred = {q.rid: est.predict_keys(q.keys) if est is not None else None for q in hs}
    oldest = min(hs, key=lambda q: (q.arr, q.rid))
    fifo_pick = oldest
    info = {"n_queue": len(queue), "n_heads": len(hs), "head_sids": sorted(q.sid for q in hs),
            "pred_cached_heads": {str(q.sid): pred[q.rid] for q in hs}, "override": False}
    if st.policy == "FIFO":
        pick = fifo_pick
    else:
        late = [q for q in hs if now - q.arr >= W_MAX_S]
        if late:
            pick = min(late, key=lambda q: (q.arr, q.rid))
            info["override"] = True
        elif st.policy == "RR":
            order = sorted(hs, key=lambda q: ((q.sid - st.last_sid - 1) % st.n_sessions))
            pick = order[0]
        elif st.policy == "CA":
            pick = min(hs, key=lambda q: (q.n_tokens - pred[q.rid], q.arr, q.rid))
        else:
            raise ValueError(st.policy)
    info["differs_from_fifo"] = pick.rid != fifo_pick.rid
    info["pred_cached"] = pred[pick.rid]
    st.last_sid = pick.sid
    return pick, info


# ------------------------------------------------------------------ frozen evaluation plan (seeds never used in development)
import itertools  # noqa: E402
PERMS = list(itertools.permutations(POLICIES))      # 6 policy orders
EVAL_SEEDS = {"HC8C": [9001, 9002, 9003, 9004, 9005, 9006], "LC4": [9101, 9102], "NC8Z": [9201, 9202], "MIXC": [9301, 9302]}
# (workload, trace index, permutation index); secondary pairs use mirrored orders (0/5, 1/3, 2/4)
SESSIONS = {1: [("HC8C", 0, 0), ("LC4", 0, 0), ("HC8C", 1, 1)],
            2: [("MIXC", 0, 2), ("HC8C", 2, 2), ("LC4", 1, 5)],
            3: [("HC8C", 3, 3), ("NC8Z", 0, 1), ("HC8C", 4, 4)],
            4: [("NC8Z", 1, 3), ("HC8C", 5, 5), ("MIXC", 1, 4)]}
RUN_FIXED_S = 25 + 60 + 12          # reset (reload) + idle gap + warm-up, end sentinel and verification
SESSION_LIMIT_S = 44 * 60           # a whole trace is skipped (never split) if its estimate would pass this
EST_MARGIN = 1.15


def est_trace_s(workload, seed):
    tr = make_trace(workload, seed)
    return sum(RUN_FIXED_S + summary(simulate(tr, p, tok_seed=seed))["makespan"] + SLOT_OVERHEAD_S for p in POLICIES)


def eval_plan():
    out = {}
    for k, items in SESSIONS.items():
        out[k] = [{"workload": w, "seed": EVAL_SEEDS[w][i], "order": list(PERMS[j]), "est_s": est_trace_s(w, EVAL_SEEDS[w][i])}
                  for w, i, j in items]
    return out


# ------------------------------------------------------------------ development-only simulator
def ttft_model(cached, uncached):
    """Dispatch TTFT (s) of a max_tokens=1 request; linear fit to P4-B-V observations (4K/8K hits and misses)."""
    return 0.03 + 0.000512 * uncached + 0.00003 * cached


SLOT_OVERHEAD_S = 1.15   # client settle (1.05 s) + dispatch overhead per request


class _Tok:
    def __init__(self, seed):
        self.r = random.Random(seed)

    def ids(self, n):
        return [self.r.randrange(1000, 250000) for _ in range(n)]


def sim_requests(trace, tok_seed=0):
    tok = _Tok(tok_seed)
    w = WORKLOADS[trace["workload"]]
    prefix = {s: tok.ids(L - SUFFIX) for s, L in enumerate(w["lengths"])}
    out = []
    for q in trace["requests"]:
        ids = prefix[q["sid"]] + tok.ids(SUFFIX + TEMPLATE)
        out.append(Req(q["rid"], q["sid"], q["arr"], q["L"], q["turn"], len(ids), key_hex(ids)))
    return out


def simulate(trace, policy, tok_seed=0):
    reqs = sim_requests(trace, tok_seed)
    est_sched, truth = estimator(), estimator()          # the simulator's "server" is model B itself
    st = SchedState(policy, len(WORKLOADS[trace["workload"]]["lengths"]))
    t, pending, done, i = 0.0, [], [], 0
    while len(done) < len(reqs):
        while i < len(reqs) and reqs[i].arr <= t:
            pending.append(reqs[i]); i += 1
        if not pending:
            t = reqs[i].arr; continue
        q, info = choose(pending, t, st, est_sched)
        pending.remove(q)
        c = truth.predict_keys(q.keys); truth.observe_keys(q.keys); est_sched.observe_keys(q.keys)
        d = ttft_model(c, q.n_tokens - c)
        done.append({"rid": q.rid, "sid": q.sid, "arr": q.arr, "dispatch": t, "ttft": d, "a2ft": t - q.arr + d,
                     "wait": t - q.arr, "cached": c, "hit": c > 0, "override": info["override"], "n_heads": info["n_heads"],
                     "differs": info["differs_from_fifo"]})
        t += d + SLOT_OVERHEAD_S
    return done


def p95(v):
    v = sorted(v)
    return v[min(len(v) - 1, int(math.ceil(0.95 * len(v))) - 1)] if v else None


def summary(done):
    a = [d["a2ft"] for d in done]
    return {"p95_a2ft": p95(a), "mean_a2ft": sum(a) / len(a), "max_wait": max(d["wait"] for d in done),
            "hit_share": sum(d["hit"] for d in done) / len(done), "overrides": sum(d["override"] for d in done),
            "multi_head_share": sum(d["n_heads"] >= 2 for d in done) / len(done),
            "makespan": max(d["dispatch"] + d["ttft"] for d in done)}


if __name__ == "__main__":
    # development exploration only (dev seeds 1-20; evaluation seeds are frozen separately in the protocol)
    for wl in WORKLOADS:
        rows = {p: [] for p in POLICIES}
        for seed in range(1, 21):
            tr = make_trace(wl, seed)
            for p in POLICIES:
                rows[p].append(summary(simulate(tr, p, tok_seed=seed)))
        print(wl)
        for p in POLICIES:
            m = lambda k: sum(x[k] for x in rows[p]) / len(rows[p])
            print(f"  {p:4s} p95 {m('p95_a2ft'):6.1f}  mean {m('mean_a2ft'):5.1f}  maxwait {m('max_wait'):5.1f}  hit {m('hit_share'):.2f}"
                  f"  ovr {m('overrides'):4.1f}  multi {m('multi_head_share'):.2f}  span {m('makespan'):5.0f}")
        r = [b["p95_a2ft"] / a["p95_a2ft"] for a, b in zip(rows["FIFO"], rows["CA"])]
        print(f"  CA/FIFO p95 ratio gm {math.exp(sum(map(math.log, r)) / len(r)):.3f}  min {min(r):.2f} max {max(r):.2f}")
