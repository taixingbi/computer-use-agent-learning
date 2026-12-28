"""P4-C1-V design: history-based contention predictors, the history-gated policy HG and the holdout plan
(docs/P4C1V_PROTOCOL.md).

Pure code, no LM Studio. Everything P4-C1 froze is imported unchanged from experiments/p4c1/design.py (model B, the
P4-C policies FIFO/CA, the original contention-gated policy CG with its `queue` gate, the trace generator, the
workloads and the development simulator). This module adds:

  * the candidate history-based predictors (section 3 of the protocol), all deterministic and interpretable;
  * HG: the CG policy with the selected history-based predictor as its gate (same overrides, same bypass bound);
  * the P4-C1-V holdout plan (new seeds, never simulated for outcomes).

Information rule (unchanged from P4-C1): queued requests, the scheduler's own dispatch history and model B advanced
with dispatched requests only. Future arrivals, future cache states and server-reported outcomes are never read.
"""
from __future__ import annotations

import hashlib
import importlib.util
import inspect
import math
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


D1 = _load("p4c1_design_for_v", ROOT / "experiments/p4c1/design.py")   # frozen P4-C1 design (imported, unchanged)
C0 = D1.C0
CHUNK = D1.CHUNK
MODEL_B, W_MAX_S, B_MAX, MAX_TOKENS = D1.MODEL_B, D1.W_MAX_S, D1.B_MAX, D1.MAX_TOKENS
WORKLOADS, Req, heads, estimator, make_trace = D1.WORKLOADS, D1.Req, D1.heads, D1.estimator, D1.make_trace
key_hex, p95, summary = D1.key_hex, D1.p95, D1.summary
SUFFIX, TEMPLATE = D1.SUFFIX, D1.TEMPLATE
POLICIES = ("FIFO", "CA", "CG", "HG")
BASE_PREDICTORS = ("static", "queue", "history")      # P4-C1 predictors, imported unchanged

# ------------------------------------------------------------------ candidate history-based predictors (frozen set)
# Components, each computed from decision-time information only:
#   Q(theta)  queue loss: a model-B simulation of FIFO service of the queue leaves some queued request with >= theta
#             fewer cached tokens than it has now (P4-C1 `queue` when theta = 256)
#   A(theta)  already lost: some queued head-of-line revisit (its session was dispatched before by this scheduler) has
#             lost >= theta tokens of its reusable prefix, i.e. (common prefix with the session's last dispatched
#             prompt) - (model-B cached tokens now) >= theta
#   R(W)      recent-served loss: a session dispatched within W s and not queued would lose >= 256 cached tokens under
#             FIFO service of the queue (the P4-C1 `history` extension)
#   E(W)      recent loss event: some request dispatched within the last W s was dispatched with an already-lost
#             reusable prefix (model-B view at its dispatch; no server outcome is read)
CANDIDATES = {
    "HL256":   {"Q": 256, "A": 256},
    "HL1024":  {"Q": 1024, "A": 1024},
    "HLR30":   {"Q": 256, "A": 256, "R": 30},
    "HLR60":   {"Q": 256, "A": 256, "R": 60},
    "HLR120":  {"Q": 256, "A": 256, "R": 120},
    "HLE30":   {"Q": 256, "A": 256, "E": 30},
    "HLE60":   {"Q": 256, "A": 256, "E": 60},
    "HLE120":  {"Q": 256, "A": 256, "E": 120},
}
PREDICTORS = BASE_PREDICTORS + tuple(CANDIDATES)
# Selected on development data by the frozen rule (protocol section 3.3); set once, before any holdout request, and
# recorded in the freeze record. None until selection.
HG_GATE = "HL256"


def reusable_now(hist, q):
    """Reusable prefix (tokens, whole chunks) of q given the session's last dispatched prompt (scheduler history)."""
    k = hist.last_keys.get(q.sid)
    if not k:
        return 0
    n = 0
    for a, b in zip(k, q.keys):
        if a != b:
            break
        n += 1
    return n * CHUNK


class History(D1.History):
    """P4-C1 dispatch history plus the dispatch times of requests dispatched with an already-lost prefix."""
    def __init__(self):
        super().__init__()
        self.loss_t = []

    def served_with(self, q, t, est):
        if reusable_now(self, q) - est.predict_keys(q.keys) >= CHUNK:
            self.loss_t.append(t)
        self.served(q, t)


def predict(kind, queue, est, hist, now):
    """Contention prediction at a decision (flag and the decision-time quantities behind it)."""
    if kind in BASE_PREDICTORS:
        return D1.predict(kind, queue, est, hist, now)
    t0 = time.perf_counter()
    spec = CANDIDATES[kind]
    for q in queue:
        hist.see(q)
    rows, sim = D1._fifo_sim(queue, est)
    qloss = max((n - a for _, n, a in rows), default=0)
    out = {"kind": kind, "queued_loss_tokens": sum(max(0, n - a) for _, n, a in rows), "max_queued_loss": qloss}
    fQ = qloss >= spec["Q"]
    lost = [reusable_now(hist, q) - est.predict_keys(q.keys) for q in heads(queue) if q.sid in hist.last_keys]
    out["max_lost_head"] = max(lost, default=0)
    fA = out["max_lost_head"] >= spec["A"]
    fR = fE = False
    if "R" in spec:
        qs = {q.sid for q in queue}
        rec = [s for s, t in hist.last_t.items() if s not in qs and now - t <= spec["R"]]
        rl = sum(max(0, est.predict_keys(hist.last_keys[s]) - sim.predict_keys(hist.last_keys[s])) for s in rec)
        out["recent_loss_tokens"] = rl
        fR = rl >= CHUNK
    if "E" in spec:
        out["n_recent_loss_events"] = sum(1 for t in hist.loss_t if now - t <= spec["E"])
        fE = out["n_recent_loss_events"] >= 1
    out.update(fQ=fQ, fA=fA, fR=fR, fE=fE, flag=bool(fQ or fA or fR or fE))
    out["cost_us"] = round((time.perf_counter() - t0) * 1e6, 1)
    return out


# ------------------------------------------------------------------ policies
class SchedState(D1.SchedState):
    def __init__(self, policy, n_sessions, gate=None):
        g = gate or (HG_GATE if policy == "HG" else "queue")
        super().__init__("CG" if policy == "HG" else policy, n_sessions, gate=g)
        self.name = policy
        self.hist = History()


def choose(queue, now, st, est):
    """FIFO / CA / CG delegate to the frozen P4-C1 code (CG with its `queue` gate). HG is the CG rule with the selected
    history-based gate: waiting override (20 s), bypass bound (B_MAX), gate -> CA choice, else FIFO."""
    t0 = time.perf_counter()
    if st.name in ("FIFO", "CA", "CG"):
        return D1.choose(queue, now, st, est)            # D1.choose records the pick in st.hist
    hs = heads(queue)
    fifo_pick = min(hs, key=lambda q: (q.arr, q.rid))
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
    for q in hs:
        if (q.arr, q.rid) < (pick.arr, pick.rid):
            st.bypass[q.rid] = st.bypass.get(q.rid, 0) + 1
    info["differs_from_fifo"] = pick.rid != fifo_pick.rid
    info["pred_cached"] = pred[pick.rid]
    info["bypass_of_pick"] = st.bypass.get(pick.rid, 0)
    st.last_sid = pick.sid
    st.hist.served_with(pick, now, est)
    info["sched_us"] = round((time.perf_counter() - t0) * 1e6, 1)
    return pick, info


def code_hash():
    src = "".join(inspect.getsource(o) for o in (D1.choose, D1.predict, D1._fifo_sim, D1.History, D1.make_trace,
                                                 C0.choose, reusable_now, History, predict, SchedState, choose)) \
        + repr((W_MAX_S, B_MAX, MAX_TOKENS, sorted(CANDIDATES.items()), HG_GATE, sorted(WORKLOADS.items()),
                sorted(EVAL_SEEDS.items()), SESSIONS))
    return hashlib.sha256(src.encode()).hexdigest()[:16]


# ------------------------------------------------------------------ development simulator (P4-C1 simulator, any gate)
def simulate(trace, policy, tok_seed=0, gate=None):
    reqs = D1.sim_requests(trace, tok_seed)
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
        ft, comp = D1.service_model(c, q.n_tokens - c, q.L)
        done.append({"rid": q.rid, "sid": q.sid, "arr": q.arr, "dispatch": t, "a2ft": t - q.arr + ft, "a2c": t - q.arr + comp,
                     "wait": t - q.arr, "cached": c, "hit": c > 0, "override": info["override"], "n_heads": info["n_heads"],
                     "differs": info["differs_from_fifo"], "reason": info.get("reason"),
                     "gate": (info.get("gate") or {}).get("flag"), "service": comp + D1.SLOT_OVERHEAD_S})
        t += comp + D1.SLOT_OVERHEAD_S
    return done


# ------------------------------------------------------------------ frozen holdout plan
# Seeds are new (never used before) and sequential per workload; they are simulated only for session timing.
EVAL_SEEDS = {"HS": [9521, 9522, 9523, 9524, 9525], "LS": [9621, 9622], "LN": [9721], "NZ": [9821], "MN": [9921],
              "HO": [9971]}
ORDERS = [["FIFO", "CA", "CG", "HG"], ["CA", "HG", "FIFO", "CG"], ["CG", "FIFO", "HG", "CA"], ["HG", "CG", "CA", "FIFO"]]
SESSIONS = {1: [("HS", 1, 0)],                              # (workload, trace index, Latin-square order index)
            2: [("HS", 2, 1), ("LS", 0, 2)],
            3: [("HS", 4, 3), ("LS", 1, 0)],
            4: [("HO", 0, 1), ("MN", 0, 2)],
            5: [("HS", 3, 0), ("LN", 0, 3)],
            6: [("HS", 0, 2), ("NZ", 0, 1)]}
RUN_FIXED_S = D1.RUN_FIXED_S
SESSION_LIMIT_S = 48 * 60
EST_MARGIN = D1.EST_MARGIN
WRITE_BUDGET_GB = {"session": 30.0, "cumulative_live": 150.0, "backend_poc": 10.0}


def est_trace_s(workload, seed):
    tr = make_trace(workload, seed)
    return sum(RUN_FIXED_S + summary(D1.simulate(tr, p if p != "HG" else "CG", tok_seed=seed))["makespan"] for p in POLICIES)


def eval_plan():
    return {k: [{"workload": w, "seed": EVAL_SEEDS[w][i], "order": ORDERS[j], "est_s": est_trace_s(w, EVAL_SEEDS[w][i])}
                for w, i, j in items] for k, items in SESSIONS.items()}


if __name__ == "__main__":
    for k, v in eval_plan().items():
        print(k, [(x["workload"], x["seed"], x["order"], round(x["est_s"] / 60, 1)) for x in v],
              round(sum(x["est_s"] for x in v) * EST_MARGIN / 60 + 5.5, 1), "min with margin + cool start")
    print("hash", code_hash())
