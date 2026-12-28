"""P4-D3 frozen workload (docs/P4D3_PROTOCOL.md section 6): a deterministic request trace and its server.

The request CONTENT (kind, session, lengths, text seeds, which sessions are evicted) is drawn from one RNG and does
not depend on timing or policy; arrival times come from a second RNG scaled by the mean gap. So every policy serves
exactly the same sequence of computations, and decoded tokens can be compared request by request.

Kinds: new (a new session, prefix 512..1152 + a turn), recompute (the session's cache is dropped and its full
history re-prefilled, then a turn), turn (96 new tokens on a resident session). Every request then greedy-decodes
16 tokens. At most R_MAX sessions are resident; a new session evicts the least recently used one; a session whose
history passes RETIRE_TOKENS is evicted after its request. Eviction drops the cache only (no files, no clearing).
"""
from __future__ import annotations

import random
import time


TURN, DECODE = 96, 16
PREFIX_LENS = list(range(512, 1153, 64))          # 11 distinct prefix lengths
P_NEW, P_REC = 0.15, 0.15
R_MAX = 6
RETIRE_TOKENS = 2048


def make_trace(seed, T_end, gap):
    rk, rt = random.Random(3000 + seed), random.Random(4000 + seed)
    resident, hist, reqs, nsid = [], {}, [], 0
    t = 3.0
    while t < T_end - 10:
        p = rk.random()
        ev = []
        if not resident or p < P_NEW:
            kind, sid, n_pre = "new", f"u{nsid}", rk.choice(PREFIX_LENS); nsid += 1
            if len(resident) >= R_MAX:
                ev.append(resident.pop(0))
            resident.append(sid); hist[sid] = n_pre
        else:
            if p < P_NEW + P_REC:
                kind, sid = "recompute", rk.choice(resident)
            else:
                w = [(i + 1) ** 1.0 for i in range(len(resident))]
                kind, sid = "turn", rk.choices(resident, weights=w)[0]
            n_pre = hist[sid]
            resident.remove(sid); resident.append(sid)
        hist[sid] += TURN + DECODE
        retire = hist[sid] > RETIRE_TOKENS
        if retire:
            resident.remove(sid)
        reqs.append({"i": len(reqs), "t_arr": round(t, 3), "sid": sid, "kind": kind, "n_pre": n_pre,
                     "text_seed": rk.randrange(10**6), "evict": ev, "retire": retire})
        t += rt.expovariate(1.0 / gap)
    return {"seed": seed, "gap": gap, "reqs": reqs}


def text_ids(tok, seed, n):
    import offload_cost as OC
    return tok.encode(OC.text(seed, n * 2))[:n]


class Server:
    def __init__(self, st, tok, trace):
        self.st, self.tok, self.tr = st, tok, trace

    def serve(self, r):
        st, sid = self.st, r["sid"]
        for v in r["evict"]:
            if st.resident(v):
                st.evict(v)
        t0 = time.time()
        if r["kind"] == "new":
            ids = text_ids(self.tok, r["text_seed"], r["n_pre"] + TURN)
            st.extend(sid, ids)
        else:
            if r["kind"] == "recompute" or not st.resident(sid):
                st.evict(sid); st.recompute(sid)
            st.extend(sid, text_ids(self.tok, r["text_seed"], TURN))
        t1 = time.time()
        toks = st.decode(sid, DECODE)
        t2 = time.time()
        if r["retire"]:
            st.evict(sid)
        return {"i": r["i"], "sid": sid, "kind": r["kind"], "n_pre": r["n_pre"], "t_start": t0, "t_ttft": t1,
                "t_done": t2, "ttft_s": t1 - t0, "service_s": t2 - t0, "toks": toks,
                "n_tokens": (r["n_pre"] + TURN if r["kind"] == "new" else (r["n_pre"] + TURN if r["kind"] == "recompute" else TURN)) + DECODE}


RAMP = 512.0


def make_schedule(seed, smoke=False):
    """Co-tenant schedule (t, kind, arg): warm, a no-co-tenant block, then mod / burst / cpu / high / sustained in a
    seeded order, then a closing no-co-tenant block. Identical for every policy of a seed."""
    if smoke:
        return [(0, "seg", "warm"), (5, "seg", "neg_infer"), (35, "seg", "mod"), (37, "mem", (1536, RAMP)),
                (60, "mem", (0, RAMP)), (68, "seg", "neg_infer"), (90, "end", None)], 90.0
    import random
    rng = random.Random(6000 + seed)
    blocks = ["mod", "burst", "cpu", "high", "sust"]
    rng.shuffle(blocks)
    p, t = [(0, "seg", "warm"), (5, "seg", "neg_infer")], 50.0
    for b in blocks:
        p.append((t, "seg", b))
        if b == "mod":
            p += [(t + 3, "mem", (1536, RAMP)), (t + 40, "mem", (0, RAMP))]; t += 58
        elif b == "burst":
            on = t + 3
            for _ in range(3):
                p += [(on, "mem", (2048, 0)), (on + 6, "mem", (0, 0))]; on += 18
            t = on + 6
        elif b == "cpu":
            p += [(t, "cpu", 4), (t + 40, "cpu", 0)]; t += 45
        elif b == "high":
            p += [(t + 3, "mem", (3072, RAMP)), (t + 48, "mem", (0, RAMP))]; t += 68
        elif b == "sust":
            p += [(t + 3, "mem", (2048, RAMP)), (t + 103, "mem", (0, RAMP))]; t += 121
    p += [(t, "seg", "neg_infer"), (t + 30, "end", None)]
    return p, t + 30
