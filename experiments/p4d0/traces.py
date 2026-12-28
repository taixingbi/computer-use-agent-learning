"""P4-D0 trace preparation (docs/P4D0_PROTOCOL.md section 4). Pure Python; runs in the project venv and in the
MLX engine's Python.

Source: the public Mooncake FAST'25 request traces (Apache-2.0; fetched and SHA-256-verified by
scripts/fetch_mooncake_traces.sh). Each line holds an arrival timestamp (ms), input and output lengths and the
hash ids of the prompt's 512-token blocks; no text, no user identifiers.

Sessions are reconstructed from the block chains: a request continues the session of the earlier request that
first produced its deepest matched block, when at least 2 leading blocks match (block 0 is a prompt shared by
every request, so 1 matched block is not reuse). A request with < 2 matched blocks starts a new session.

Personal-device traces: sessions are split chronologically by their first arrival (train / dev / holdout windows,
disjoint sessions), then dealt round-robin, after a seeded shuffle, to simulated devices so that each device
receives about one request per `rate_s` seconds. Every request of a session stays with its session (a session
that starts in a window keeps its later requests). This keeps each session's real inter-turn timing; the mixing
of sessions onto one device is synthetic and is disclosed as such.
"""
from __future__ import annotations

import json
import math
import os
import random

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.join(ROOT, "data", "external", "mooncake")
FILES = {"conversation": "conversation_trace.jsonl", "toolagent": "toolagent_trace.jsonl"}
SHA256 = {"conversation": "b8cbb061a85206d729d91cdc2981f43c9e0d99209dce588d3af5f7934408b9df",
          "toolagent": "48a2db1a13d3bc05e6330140c64f604ba366df20d3c9e128b5c35a01c1fa5f71"}
SPLITS = {"train": (0.0, 1800.0), "dev": (1800.0, 2520.0), "holdout": (2520.0, 3600.0)}
T_END = 3537.0                     # last timestamp in both traces (s); labels past it are censored
MIN_MATCH = 2                      # leading blocks that must match for a request to continue a session
CANDIDATE_MAX_AGE_S = 1800.0       # sessions idle longer than this are not candidates (not resident-eligible)
DEVICE_SEED = 4040
CONDITIONS = {                      # name: (trace, split, seconds per request per device)
    "normal": ("conversation", None, 20.0),
    "bursty": ("conversation", None, 5.0),
    "shift_toolagent": ("toolagent", None, 20.0),
}


def load(name):
    out = []
    with open(os.path.join(DATA, FILES[name])) as f:
        for i, line in enumerate(f):
            r = json.loads(line)
            out.append({"i": i, "t": r["timestamp"] / 1000.0, "inp": int(r["input_length"]),
                        "out": int(r["output_length"]), "blocks": list(r["hash_ids"])})
    return out


def link_sessions(reqs):
    """Adds 'sid' (index of the session's first request), 'parent' and 'matched' (leading blocks reused)."""
    owner = {}
    for r in reqs:
        h, k = r["blocks"], 0
        while k < len(h) and h[k] in owner:
            k += 1
        r["matched"] = k
        r["parent"] = owner[h[k - 1]] if k >= MIN_MATCH else None
        r["sid"] = reqs[r["parent"]]["sid"] if r["parent"] is not None else r["i"]
        for b in h:
            owner.setdefault(b, r["i"])
    return reqs


def split_sessions(reqs, split):
    lo, hi = SPLITS[split]
    first = {}
    for r in reqs:
        first.setdefault(r["sid"], r["t"])
    return {s for s, t in first.items() if lo <= t < hi}


def devices(reqs, split, rate_s, seed=DEVICE_SEED):
    """List of device traces (lists of request dicts sorted by time) for the sessions that start in `split`."""
    keep = split_sessions(reqs, split)
    by_s = {}
    for r in reqs:
        if r["sid"] in keep:
            by_s.setdefault(r["sid"], []).append(r)
    lo, hi = SPLITS[split]
    window = min(hi, T_END) - lo
    n_req = sum(len(v) for v in by_s.values())
    n_dev = max(1, round(n_req * rate_s / window))
    sids = sorted(by_s)
    random.Random(seed).shuffle(sids)
    devs = [[] for _ in range(n_dev)]
    for j, s in enumerate(sids):
        devs[j % n_dev].extend(by_s[s])
    for d in devs:
        d.sort(key=lambda r: (r["t"], r["i"]))
    return [d for d in devs if d]


def prepared(name):
    return link_sessions(load(name))


# ------------------------------------------------------------------ snapshot rows (prediction points)
HORIZONS_S = (30.0, 60.0, 300.0)
HORIZON_DISPATCH = 4


class SessionHistory:
    """What a device has observed about one session up to (and excluding) the current arrival."""
    __slots__ = ("first", "last", "n", "gaps", "inp")

    def __init__(self, t, inp):
        self.first, self.last, self.n, self.gaps, self.inp = t, t, 1, [], inp

    def access(self, t, inp):
        self.gaps.append(t - self.last)
        self.last, self.n, self.inp = t, self.n + 1, inp


def features(h, t, rate60, reuse_distance):
    """Feature dict for session history h at time t. Only information observed before t is used."""
    age = max(0.0, t - h.last)
    has_gap = 1.0 if h.gaps else 0.0
    lg = h.gaps[-1] if h.gaps else 0.0
    mg = (sum(h.gaps) / len(h.gaps)) if h.gaps else 0.0
    return {"age": age, "n": h.n, "has_gap": has_gap, "last_gap": lg, "mean_gap": mg,
            "sess_age": t - h.first, "inp_blocks": max(1.0, h.inp / 512.0), "rate60": rate60,
            "reuse_distance": reuse_distance}


def snapshot_rows(dev, dev_id):
    """One row per (arrival, candidate session other than the arriving one). Labels look forward; features do not.
    Returns a list of dicts with keys: dev, t, sid, feats, y30, y60, y300, y4 (labels None when censored)."""
    hist, rows = {}, []
    order = [r["sid"] for r in dev]
    times = [r["t"] for r in dev]
    next_idx = {}
    nxt = [None] * len(dev)
    for i in range(len(dev) - 1, -1, -1):     # index of the next access of each session after position i
        nxt[i] = dict(next_idx)
        next_idx[order[i]] = i
    last_pos = {}
    for i, r in enumerate(dev):
        t = r["t"]
        lo = i
        while lo > 0 and times[lo - 1] >= t - 60.0:
            lo -= 1
        rate60 = i - lo                          # arrivals in the previous 60 s (excluding this one)
        for s, h in hist.items():
            if s == r["sid"] or t - h.last > CANDIDATE_MAX_AGE_S:
                continue
            rd = len(set(order[last_pos[s] + 1:i]))  # distinct sessions accessed since s was last accessed
            f = features(h, t, rate60, rd)
            j = nxt[i].get(s)
            # session s's next access at or after position i (position i itself is another session)
            row = {"dev": dev_id, "t": t, "sid": s, "feats": f}
            for H in HORIZONS_S:
                key = f"y{int(H)}"
                if j is not None and times[j] - t <= H:
                    row[key] = 1
                elif t + H > T_END:
                    row[key] = None                  # censored
                else:
                    row[key] = 0
            # censored when the device has fewer than 4 later dispatches
            row["y4"] = (1 if s in order[i + 1:i + 1 + HORIZON_DISPATCH] else 0) if i + HORIZON_DISPATCH < len(dev) else None
            rows.append(row)
        if r["sid"] in hist:
            hist[r["sid"]].access(t, r["inp"])
        else:
            hist[r["sid"]] = SessionHistory(t, r["inp"])
        last_pos[r["sid"]] = i
    return rows


def condition_rows(cond, split, reqs_cache=None):
    trace, _, rate = CONDITIONS[cond]
    reqs = (reqs_cache or {}).get(trace) or prepared(trace)
    devs = devices(reqs, split, rate)
    rows = []
    for k, d in enumerate(devs):
        rows.extend(snapshot_rows(d, f"{cond}:{split}:{k}"))
    return rows, devs


def log1p(x):
    return math.log1p(max(0.0, x))
