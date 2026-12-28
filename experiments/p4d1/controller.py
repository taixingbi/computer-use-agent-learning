"""P4-D1 bounded, deterministic KV-cache controller (docs/P4D1_PROTOCOL.md sections 5-8). Pure Python.

One worker, FIFO dispatch, virtual clock. Every store operation returns its duration in seconds: measured on the
real MLX store (experiments/p4d1/kvdelta.py), modeled on the simulation store (sim.py). The same controller code
drives both, so Phase B (simulated utility) and Phase E (measured ablation) differ only in the store.

Stages:
  Predict        p = P(session accessed again within RETENTION_S | history at decision time) from a frozen model
                 (predictor_rt). OFFLOAD a victim iff p * (t_recompute - t_restore) >= theta * lambda * GB_to_write,
                 else EVICT. GB_to_write is the full state, or only the unpersisted delta when the store supports
                 incremental persistence and a valid base exists.
  Detect & React shed at once (between requests) when the effective budget falls: synthetic pressure events and/or
                 the OS-derived budget (resource.py); defer non-urgent shedding while requests queue, up to a hard cap.
  Recover        SHA-256-verified restore; on Missing/Corrupt -> recompute (partial: from the last valid chunk).
"""
from __future__ import annotations

import hashlib
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
D0 = os.path.join(os.path.dirname(HERE), "p4d0")
sys.path.insert(0, D0)
import traces as T  # noqa: E402  (P4-D0, unchanged)
import predictor_rt as P  # noqa: E402

MiB, GB = 2**20, 1e9
TURN_TOKENS = 96
PREFIX_CAP = 1024
RETENTION_S = 600.0
HARD_CAP_FACTOR = 1.25
PRESSURE_S = 300.0


def prefix_len(inp):
    return int(min(PREFIX_CAP, max(512, 256 * round(inp / 1024))))


def hseed(*parts):
    return int(hashlib.sha256(":".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def inject(dev, sid, w, flip, delete):
    u = hseed(dev, sid, w) / 2**32
    return "flip" if u < flip else ("delete" if u < flip + delete else None)


def cost(c, L):
    return max(0.0, c["a"] + c["b"] * L)


POLICIES = {
    # name: (predict, react, recover)
    "LRU": (False, False, False),
    "REACT": (False, True, False),
    "PRED": (True, False, False),
    "PRED_REACT": (True, True, False),
    "PRR": (True, True, True),
    "REACT_REC": (False, True, True),       # reactive-only with verified recovery (comparator for prediction value)
}


class Run:
    """opt keys: lam (s/GB), theta, model (predictor_rt dict) or p_fn, budget_mb, pressure_mb, events ('sim'|None),
    inj_flip, inj_delete, resource (callable t-> budget_mb or None), defer (bool), oracle_arrivals."""

    def __init__(self, store, ids_fn, trace, policy, costm, opt):
        self.st, self.ids_fn, self.tr, self.pol, self.c, self.o = store, ids_fn, trace, policy, costm, opt
        self.predict, self.react, self.recover = POLICIES[policy]
        store.verify = self.recover
        self.dev = trace["device"]
        self.hist, self.last_pos, self.order, self.arrs = {}, {}, [], []
        self.writes, self.injected, self.tainted = {}, {}, set()
        self.lru, self.recs, self.ctrl_s, self.offload_log, self.evict_log = [], [], [], [], []
        self.mem_trace, self.budget_trace = [], []
        span = trace["requests"][-1]["arr"]
        self.events = [(span / 3, span / 3 + PRESSURE_S), (2 * span / 3, 2 * span / 3 + PRESSURE_S)] if opt.get("events") == "sim" else []
        self.events_done = set()
        self.deferred_steps = 0

    # ---------------------------------------------------------------- budget
    def budget(self, t):
        b = self.o.get("budget_mb", 256.0)
        if any(a <= t < z for a, z in self.events):
            b = min(b, self.o.get("pressure_mb", 128.0))
        if self.react and self.o.get("resource") is not None:
            rb = self.o["resource"]()
            if rb is not None:
                b = min(b, rb)
        return b

    def res_mb(self):
        return self.st.resident_bytes() / MiB

    # ---------------------------------------------------------------- prediction
    def feats(self, sid, t):
        h = self.hist[sid]
        i = len(self.order)
        lo = i
        while lo > 0 and self.arrs[lo - 1] >= t - 60.0:
            lo -= 1
        return T.features(h, t, i - lo, len(set(self.order[self.last_pos[sid] + 1:i])))

    def p(self, sid, t):
        if "oracle_arrivals" in self.o:
            return 1.0 if any(t < a <= t + RETENTION_S for a in self.o["oracle_arrivals"].get(sid, [])) else 0.0
        q = P.prob(self.o["model"], self.feats(sid, t))
        return 1.0 - q if self.o.get("invert") else q

    def worth_offloading(self, sid, t):
        L = len(self.st.s[sid].tokens)
        gain = self.p(sid, t) * (cost(self.c["recompute"], L) - cost(self.c["restore"], L))
        return gain >= self.o.get("theta", 1.0) * self.o["lam"] * self.st.bytes_to_persist(sid) / GB

    # ---------------------------------------------------------------- operations
    def touch(self, sid):
        if sid in self.lru:
            self.lru.remove(sid)
        self.lru.append(sid)

    def drop(self, sid):
        if sid in self.lru:
            self.lru.remove(sid)

    def do_offload(self, sid, t):
        wrote, dt = self.st.offload(sid)
        self.drop(sid)
        if wrote:
            w = self.writes.get(sid, 0) + 1
            self.writes[sid] = w
            kind = inject(self.dev, sid, w, self.o.get("inj_flip", 0.10), self.o.get("inj_delete", 0.05))
            if kind:
                self.st.damage(sid, kind, hseed(self.dev, sid, w, kind))
                self.injected[sid] = kind
        self.offload_log.append({"t": t, "sid": sid, "wrote": wrote, "restored": False})
        return dt

    def do_evict(self, sid, t, reason):
        dt = self.st.evict(sid)
        self.drop(sid)
        self.injected.pop(sid, None)
        self.evict_log.append({"t": t, "sid": sid, "reason": reason})
        return dt

    def shed(self, t, budget):
        dt = 0.0
        while self.res_mb() > budget and self.lru:
            if self.predict:
                v = min(self.lru, key=lambda s: (self.p(s, t) * cost(self.c["recompute"], len(self.st.s[s].tokens)), s))
                dt += self.do_offload(v, t) if self.worth_offloading(v, t) else self.do_evict(v, t, "victim")
            else:
                v = self.lru[0]
                dt += self.do_offload(v, t) if self.react else self.do_evict(v, t, "victim")
        return dt

    def post_service(self, t, queued):
        """Returns (decision_s, op_s)."""
        t0 = time.perf_counter()
        op = 0.0
        b = self.budget(t)
        self.budget_trace.append((t, b))
        if self.react and self.o.get("defer") and queued and self.res_mb() <= HARD_CAP_FACTOR * b:
            self.deferred_steps += 1
        else:
            op += self.shed(t, b)        # no proactive eviction below budget (P4-D1 design; see protocol 5.2)
        dec = time.perf_counter() - t0 - (op if self.st.measured else 0.0)
        self.ctrl_s.append(max(0.0, dec))
        return dec, op

    def pressure_events(self, t):
        op = 0.0
        for k, (a, z) in enumerate(self.events):
            if k not in self.events_done and a <= t:
                self.events_done.add(k)
                if self.react:
                    op += self.shed(max(a, t), self.budget(a))
        return op

    # ---------------------------------------------------------------- serve
    def serve(self, q, t):
        sid = q["sid"]
        x = self.st.session(sid)
        new = self.ids_fn(self.dev, sid, q["turn"], TURN_TOKENS)
        rec = {"rid": q["rid"], "sid": sid, "arr": q["arr"], "dispatch": t, "turn": q["turn"],
               "history": len(x.tokens), "failed": False, "tainted": False}
        dt = 0.0
        if not x.tokens:
            first = self.ids_fn(self.dev, sid, -1, prefix_len(q["inp"]))
            dt += self.st.extend(sid, first + new)
            rec["kind"], rec["recomputed_tokens"], rec["first_tokens"] = "cold_first", 0, len(first) + len(new)
        elif self.st.resident(sid):
            dt += self.st.extend(sid, new)
            rec["kind"], rec["recomputed_tokens"] = "hit_keep", 0
        elif self.st.has_file(sid):
            ok, d, info = self.st.restore(sid)
            dt += d
            if ok:
                for o in reversed(self.offload_log):
                    if o["sid"] == sid:
                        o["restored"] = True
                        break
                if self.injected.get(sid) == "flip" and not self.recover:
                    self.tainted.add(sid)          # oracle knowledge: an unverified restore of a damaged file
                self.injected.pop(sid, None)
                dt += self.st.extend(sid, new)
                rec["kind"], rec["recomputed_tokens"] = ("hit_restore" if not info.get("partial") else "partial_recovered"), info.get("recomputed", 0)
            else:
                rec["restore_error"] = info.get("error")
                self.injected.pop(sid, None)
                self.st.forget_file(sid)
                if self.recover:
                    d = self.st.recompute(sid); dt += d
                    self.tainted.discard(sid)
                    dt += self.st.extend(sid, new)
                    rec["kind"], rec["recomputed_tokens"] = "recovered", len(x.tokens) - len(new)
                else:
                    rec["failed"] = True
                    dt += self.st.recompute(sid)
                    self.tainted.discard(sid)
                    dt += self.st.extend(sid, new)
                    rec["kind"], rec["recomputed_tokens"] = "failed_rebuilt", len(x.tokens) - len(new)
        else:
            dt += self.st.recompute(sid)
            self.tainted.discard(sid)
            dt += self.st.extend(sid, new)
            rec["kind"], rec["recomputed_tokens"] = "miss_recompute", len(x.tokens) - len(new)
        rec["service_s"] = dt
        rec["tainted"] = sid in self.tainted
        self.touch(sid)
        if sid in self.hist:
            self.hist[sid].access(q["arr"], q["inp"])
        else:
            self.hist[sid] = T.SessionHistory(q["arr"], q["inp"])
        self.last_pos[sid] = len(self.order)
        self.order.append(sid); self.arrs.append(q["arr"])
        return rec

    def run(self, hooks=None):
        reqs, turns = [], {}
        for q in self.tr["requests"]:
            turns[q["sid"]] = turns.get(q["sid"], -1) + 1
            reqs.append({**q, "turn": turns[q["sid"]]})
        t, i, queue = 0.0, 0, []
        while i < len(reqs) or queue:
            if not queue:
                t = max(t, reqs[i]["arr"])
            while i < len(reqs) and reqs[i]["arr"] <= t:
                queue.append(reqs[i]); i += 1
            t += self.pressure_events(t)
            q = queue.pop(0)
            if hooks:
                hooks(len(self.recs), "before")
            rec = self.serve(q, t)
            t += rec["service_s"]
            rec["ttft_s"] = t - q["arr"]
            rec["wait_s"] = rec["dispatch"] - q["arr"]
            while i < len(reqs) and reqs[i]["arr"] <= t:
                queue.append(reqs[i]); i += 1
            dec, op = self.post_service(t, len(queue))
            t += op + (dec if self.st.measured else 0.0)
            t += self.pressure_events(t)
            self.mem_trace.append((t, self.res_mb(), self.budget(t)))
            self.recs.append(rec)
            if hooks:
                hooks(len(self.recs), "after")
            if self.st.bytes_written / GB > self.o.get("write_budget_left_gb", 1e9):
                raise RuntimeError("SSD write budget exceeded")
        return t
