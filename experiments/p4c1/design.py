"""P4-C1 design: contention predictors, contention-gated scheduling, workloads and a development simulator
(docs/P4C1_PROTOCOL.md).

Pure code, no LM Studio. The live runner (run.py) uses exactly these objects.

Information available to every policy and predictor at a decision (and nothing else):
  * the requests that have arrived and are queued (arrival time, session, prompt chunk keys);
  * the policy's own dispatch history (session, chunk keys and dispatch time of every served request);
  * the fixed capacity model B (record-LRU, 1,792 MiB; P4-B-V), advanced only with requests already dispatched.
Future arrivals, future cache states and server-reported outcomes of the current run are never read.

Policies (per-session FIFO always holds; the choice is among head-of-line requests):
  FIFO  earliest arrival.
  RR    P4-C round-robin, with the P4-C 20 s waiting-time override (unchanged).
  CA    P4-C always-on cache-aware policy, unchanged (imported from experiments/p4c/design.py).
  CG    contention-gated cache-aware: the CA choice only when the frozen gate predictor says that serving the queue in
        arrival order would lose residency of queued work; otherwise FIFO. Fairness: the 20 s override (as CA), plus a
        bypass bound (a head-of-line request overtaken B_MAX times is served next).
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import inspect
import itertools
import math
import random
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


C0 = _load("p4c_design_for_c1", ROOT / "experiments/p4c/design.py")      # P4-C: model B, CA, RR, heads, Req
from adaptive_memory.runtime import cache_state  # noqa: E402
from adaptive_memory.runtime.cache_state import CHUNK, key_hex  # noqa: E402

MODEL_B = dict(C0.MODEL_B)
SUFFIX, TEMPLATE, W_MAX_S = C0.SUFFIX, C0.TEMPLATE, C0.W_MAX_S
B_MAX = 4                    # CG: a head-of-line request may be overtaken at most this many times
H_RECENT_S = 60.0            # history predictor: sessions served within this window count as likely to return
GATE = "queue"               # frozen gate predictor of CG (selected on development data only; protocol section 4)
POLICIES = ("FIFO", "RR", "CA", "CG")
PREDICTORS = ("static", "queue", "history")
MAX_TOKENS = 64              # every scored request is streamed and generates up to 64 tokens
Req = C0.Req
heads = C0.heads


def estimator():
    return C0.estimator()


def footprint_mib(keys):
    """Store footprint of a full prefix under model B: a KV and a rotating record per chunk."""
    return len(keys) * (MODEL_B["kv_mib"] + MODEL_B["rot_mib"])


# ------------------------------------------------------------------ contention predictors
class History:
    """Dispatch history known to the scheduler (its own past decisions only)."""
    def __init__(self):
        self.last_keys = {}          # sid -> keys of its last dispatched request
        self.last_t = {}             # sid -> dispatch time (s from run start)
        self.seen_fp = {}            # sid -> footprint (MiB) of every session seen (queued or served)

    def see(self, q):
        self.seen_fp[q.sid] = footprint_mib(q.keys)

    def served(self, q, t):
        self.last_keys[q.sid] = q.keys
        self.last_t[q.sid] = t


def _fifo_sim(queue, est):
    """Serve the queue in arrival order on a copy of model B. Returns per-request (now, at-service) predicted cached
    tokens and the protected-session residency after the simulated queue."""
    sim = copy.deepcopy(est)
    rows = []
    for q in sorted(queue, key=lambda q: (q.arr, q.rid)):
        now_c = est.predict_keys(q.keys)
        at = sim.predict_keys(q.keys)
        rows.append((q, now_c, at))
        sim.observe_keys(q.keys)
    return rows, sim


def predict(kind, queue, est, hist, now):
    """Contention prediction at a decision: does serving the current queue in arrival order lose cache residency?

    static   capacity threshold: summed full-prefix footprint of every session seen so far exceeds the budget.
    queue    queue-aware working set: in a model-B simulation of FIFO service of the queue, some queued request that
             is (partly) resident now is served with fewer cached tokens than it has now.
    history  access-history aware: as queue, but the protected set also holds sessions served within H_RECENT_S that
             are not queued (likely to return); contention if any protected resident prefix loses residency.
    Returns a dict with 'flag' and the quantities behind it (all known at decision time)."""
    t0 = time.perf_counter()
    for q in queue:
        hist.see(q)
    out = {"kind": kind}
    if kind == "static":
        ws = sum(hist.seen_fp.values())
        out.update(flag=ws > MODEL_B["budget_mib"], ws_mib=round(ws, 1))
    else:
        rows, sim = _fifo_sim(queue, est)
        loss = sum(max(0, n - a) for _, n, a in rows)
        out.update(queued_loss_tokens=loss, n_resident_queued=sum(n > 0 for _, n, _ in rows))
        flag = loss >= CHUNK
        if kind == "history":
            qs = {q.sid for q in queue}
            rec = [s for s, t in hist.last_t.items() if s not in qs and now - t <= H_RECENT_S]
            rl = 0
            for s in rec:
                k = hist.last_keys[s]
                rl += max(0, est.predict_keys(k) - sim.predict_keys(k))
            out.update(recent_loss_tokens=rl, n_recent=len(rec))
            flag = flag or rl >= CHUNK
        out["flag"] = bool(flag)
    out["cost_us"] = round((time.perf_counter() - t0) * 1e6, 1)
    return out


# ------------------------------------------------------------------ policies
class SchedState(C0.SchedState):
    def __init__(self, policy, n_sessions, gate=GATE):
        super().__init__(policy, n_sessions)
        self.gate = gate
        self.hist = History()
        self.bypass = {}             # rid -> times overtaken while head-of-line


def choose(queue, now, st, est):
    """Next request and its decision record. FIFO/RR/CA delegate to the frozen P4-C code; CG adds the gate."""
    t0 = time.perf_counter()
    hs = heads(queue)
    fifo_pick = min(hs, key=lambda q: (q.arr, q.rid))
    if st.policy in ("FIFO", "RR", "CA"):
        pick, info = C0.choose(queue, now, st, est)
        info["reason"] = ("fifo" if st.policy == "FIFO" else "override_wait" if info["override"] else st.policy.lower())
        info["gate"] = None
    elif st.policy == "CG":
        g = predict(st.gate, queue, est, st.hist, now)
        pred = {q.rid: est.predict_keys(q.keys) for q in hs}
        info = {"n_queue": len(queue), "n_heads": len(hs), "head_sids": sorted(q.sid for q in hs),
                "pred_cached_heads": {str(q.sid): pred[q.rid] for q in hs}, "override": False, "gate": g}
        late = [q for q in hs if now - q.arr >= W_MAX_S]
        starved = [q for q in hs if st.bypass.get(q.rid, 0) >= B_MAX]
        if late:
            pick = min(late, key=lambda q: (q.arr, q.rid)); info["override"] = True; info["reason"] = "override_wait"
        elif starved:
            pick = min(starved, key=lambda q: (q.arr, q.rid)); info["override"] = True; info["reason"] = "override_bypass"
        elif g["flag"] and len(hs) >= 2:
            pick = min(hs, key=lambda q: (q.n_tokens - pred[q.rid], q.arr, q.rid))
            info["reason"] = "gate_on_ca" if pick.rid != fifo_pick.rid else "gate_on_same"
        else:
            pick = fifo_pick
            info["reason"] = "gate_off_fifo" if len(hs) >= 2 else "single_head"
        for q in hs:                                   # bounded reordering: count overtakes of older heads
            if (q.arr, q.rid) < (pick.arr, pick.rid):
                st.bypass[q.rid] = st.bypass.get(q.rid, 0) + 1
        info["differs_from_fifo"] = pick.rid != fifo_pick.rid
        info["pred_cached"] = pred[pick.rid]
        info["bypass_of_pick"] = st.bypass.get(pick.rid, 0)
        st.last_sid = pick.sid
    else:
        raise ValueError(st.policy)
    st.hist.served(pick, now)
    info["sched_us"] = round((time.perf_counter() - t0) * 1e6, 1)
    return pick, info


def code_hash():
    src = "".join(inspect.getsource(o) for o in (C0.choose, C0.heads, cache_state.RecordLRUEstimator, predict, _fifo_sim,
                                                 History, choose, make_trace)) + repr((W_MAX_S, B_MAX, H_RECENT_S, GATE, MAX_TOKENS, sorted(WORKLOADS.items())))
    return hashlib.sha256(src.encode()).hexdigest()[:16]


# ------------------------------------------------------------------ workloads
# name: prefix lengths, popularity, arrival process, mean inter-arrival (s), requests per trace, contention, load
WORKLOADS = {
    "HS": {"lengths": [8192] * 6, "pop": "cyclic", "arr": "bursty", "gap_s": 11.0, "n": 16, "contention": "high", "load": "near-saturation"},
    "LS": {"lengths": [4096] * 4, "pop": "uniform", "arr": "bursty", "gap_s": 6.8, "n": 16, "contention": "low", "load": "near-saturation"},
    "LN": {"lengths": [8192] * 3, "pop": "zipf", "arr": "poisson", "gap_s": 7.0, "n": 16, "contention": "low", "load": "normal"},
    "NZ": {"lengths": [8192] * 5, "pop": "zipf", "arr": "bursty", "gap_s": 6.8, "n": 16, "contention": "near", "load": "near-saturation"},
    "MN": {"lengths": [8192] * 3 + [4096] * 4, "pop": "uniform", "arr": "bursty", "gap_s": 11.0, "n": 16, "contention": "high", "load": "normal"},
    "HO": {"lengths": [8192] * 6, "pop": "cyclic", "arr": "bursty", "gap_s": 7.0, "n": 16, "contention": "high", "load": "overloaded"},
}
BURST_MEAN, BURST_DT = C0.BURST_MEAN, C0.BURST_DT


def make_trace(workload, seed):
    """Same generator as P4-C (session choice, then bursty or Poisson arrivals), for the P4-C1 workloads."""
    w = WORKLOADS[workload]
    saved = C0.WORKLOADS.get("_c1")
    C0.WORKLOADS["_c1"] = {k: w[k] for k in ("lengths", "pop", "arr", "gap_s", "n")}
    try:
        tr = C0.make_trace("_c1", seed)
    finally:
        C0.WORKLOADS.pop("_c1")
        if saved is not None:
            C0.WORKLOADS["_c1"] = saved
    tr["workload"] = workload
    # P4-C1 fix: overlapping bursts can make arrival order differ from generation order; ids and turns follow arrival
    rs = sorted(tr["requests"], key=lambda q: (q["arr"], q["rid"]))
    turns = {}
    for i, q in enumerate(rs):
        turns[q["sid"]] = turns.get(q["sid"], -1) + 1
        q["rid"], q["turn"] = i, turns[q["sid"]]
    tr["requests"] = rs
    return tr


# ------------------------------------------------------------------ development simulator (streamed multi-token service)
def service_model(cached, uncached, L):
    """Client-observed (first-token, completion) seconds of a streamed request with up to 64 output tokens; fit to
    P4-B streamed requests (median first token 0.37-0.44 s on hits, 1.19/2.21/4.33 s on 2K/4K/8K misses; 36.5 ms per
    output token; 64 tokens on 2K/4K, about 47 on 8K)."""
    ft = 0.33 + 0.000487 * uncached + 0.000013 * cached
    n_out = 47 if L >= 8192 else 64
    return ft, ft + 0.0365 * (n_out - 1)


SLOT_OVERHEAD_S = 1.15       # post-request settle (1.05 s) + dispatch overhead


def sim_requests(trace, tok_seed=0):
    tok = C0._Tok(tok_seed)
    w = WORKLOADS[trace["workload"]]
    prefix = {s: tok.ids(L - SUFFIX) for s, L in enumerate(w["lengths"])}
    out = []
    for q in trace["requests"]:
        ids = prefix[q["sid"]] + tok.ids(SUFFIX + TEMPLATE)
        out.append(Req(q["rid"], q["sid"], q["arr"], q["L"], q["turn"], len(ids), key_hex(ids)))
    return out


def simulate(trace, policy, tok_seed=0, gate=GATE):
    reqs = sim_requests(trace, tok_seed)
    est, truth = estimator(), estimator()
    st = SchedState(policy, len(WORKLOADS[trace["workload"]]["lengths"]), gate=gate)
    t, pending, done, i = 0.0, [], [], 0
    while len(done) < len(reqs):
        while i < len(reqs) and reqs[i].arr <= t:
            pending.append(reqs[i]); i += 1
        if not pending:
            t = reqs[i].arr; continue
        q, info = choose(pending, t, st, est)
        pending.remove(q)
        c = truth.predict_keys(q.keys); truth.observe_keys(q.keys); est.observe_keys(q.keys)
        ft, comp = service_model(c, q.n_tokens - c, q.L)
        done.append({"rid": q.rid, "sid": q.sid, "arr": q.arr, "dispatch": t, "a2ft": t - q.arr + ft, "a2c": t - q.arr + comp,
                     "wait": t - q.arr, "cached": c, "hit": c > 0, "override": info["override"], "n_heads": info["n_heads"],
                     "differs": info["differs_from_fifo"], "reason": info.get("reason"),
                     "gate": (info.get("gate") or {}).get("flag"), "service": comp + SLOT_OVERHEAD_S})
        t += comp + SLOT_OVERHEAD_S
    return done


def p95(v):
    return C0.p95(v)


def summary(done):
    a = [d["a2ft"] for d in done]
    span = max(d["dispatch"] + d["service"] for d in done) - min(d["arr"] for d in done)
    return {"p95_a2ft": p95(a), "mean_a2ft": sum(a) / len(a), "p95_a2c": p95([d["a2c"] for d in done]),
            "max_wait": max(d["wait"] for d in done), "hit_share": sum(d["hit"] for d in done) / len(done),
            "gate_share": sum(bool(d["gate"]) for d in done) / len(done), "differs": sum(d["differs"] for d in done) / len(done),
            "makespan": span, "rho": sum(d["service"] for d in done) / max(1e-9, max(d["arr"] for d in done) - min(d["arr"] for d in done))}


# ------------------------------------------------------------------ frozen evaluation plan
EVAL_SEEDS = {"HS": [9501, 9502, 9503], "LS": [9601, 9602, 9603], "LN": [9701], "NZ": [9801], "MN": [9901], "HO": [9951]}
ORDERS = [list(p) for p in (("FIFO", "RR", "CA", "CG"), ("RR", "CG", "FIFO", "CA"), ("CA", "FIFO", "CG", "RR"),
                            ("CG", "CA", "RR", "FIFO"))]            # 4x4 Latin square (each policy once per position)
SESSIONS = {1: [("HS", 0, 0), ("NZ", 0, 3)],          # (workload, trace index, Latin-square order index)
            2: [("LS", 0, 1), ("HS", 1, 2)],
            3: [("HS", 2, 3), ("LS", 2, 0)],
            4: [("LS", 1, 2), ("LN", 0, 1)],
            5: [("MN", 0, 0), ("HO", 0, 3)]}
RUN_FIXED_S = 25 + 60 + 16          # reset (reload) + idle gap + warm-up, end sentinel and verification
SESSION_LIMIT_S = 44 * 60
EST_MARGIN = 1.10
COOL_START_S = 330                  # cool start: >= 120 s cool + 3 baseline pairs (about 90 s) + 120 s idle


def est_trace_s(workload, seed):
    tr = make_trace(workload, seed)
    return sum(RUN_FIXED_S + summary(simulate(tr, p, tok_seed=seed))["makespan"] for p in POLICIES)


def eval_plan():
    return {k: [{"workload": w, "seed": EVAL_SEEDS[w][i], "order": ORDERS[j], "est_s": est_trace_s(w, EVAL_SEEDS[w][i])}
                for w, i, j in items] for k, items in SESSIONS.items()}


if __name__ == "__main__":
    # development exploration only: seeds 1-20 (evaluation seeds are listed in the protocol and never simulated
    # for outcomes; est_trace_s is used for session timing only)
    gates = sys.argv[1:] or ["queue"]
    for wl in WORKLOADS:
        print(wl, WORKLOADS[wl]["contention"], WORKLOADS[wl]["load"])
        res = {}
        for seed in range(1, 21):
            tr = make_trace(wl, seed)
            for p in ("FIFO", "RR", "CA"):
                res.setdefault(p, []).append(summary(simulate(tr, p, tok_seed=seed)))
            for g in gates:
                res.setdefault(f"CG-{g}", []).append(summary(simulate(tr, "CG", tok_seed=seed, gate=g)))
        for p, rows in res.items():
            m = lambda k: sum(x[k] for x in rows) / len(rows)
            r = [b["p95_a2ft"] / a["p95_a2ft"] for a, b in zip(res["FIFO"], rows)]
            gmr = math.exp(sum(map(math.log, r)) / len(r))
            print(f"  {p:12s} p95 {m('p95_a2ft'):6.1f} /FIFO {gmr:.3f} worst {max(r):.2f}  mean {m('mean_a2ft'):5.1f} p95c {m('p95_a2c'):5.1f}"
                  f" maxw {m('max_wait'):5.1f} hit {m('hit_share'):.2f} gate {m('gate_share'):.2f} diff {m('differs'):.2f}"
                  f" rho {m('rho'):.2f} span {m('makespan'):4.0f}")
