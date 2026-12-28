"""PB-C2 CPU-only replay simulation on the frozen PB-C1 Qwen traces (read-only use of results/pbc1/Q1-Q3).

Exogenous headroom e(t) = observed headroom + MiB held by the PB-C1 stressor (1:1 displacement, PB-C1 N1-N3: 1.01).
Simulated headroom = e(t) - held_sim(t), where held_sim follows the policy's target from the next sample on.
Policies: "C2" = TroughController; "C1" = PB-C1 maintained-hold rule (3 s median of 1 s values, +-128 MiB every 3 s
toward the raw band) after a PB-C1-style ramp. Stress variants scale the swing around the trough and add drift.
Window: 120 s starting 30 s after the first band entry of the trough (protocol PB-C2 section 5).
Usage: simulate.py [--json out.json]
"""
from __future__ import annotations

import json
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from trough_controller import PARAMS, TroughController, rolling_min  # noqa: E402

ROOT = os.path.join(HERE, "..", "..")
SETTLE, WINDOW = 30.0, 120.0


def load(tag):
    S = [json.loads(x) for x in open(os.path.join(ROOT, "results", "pbc1", tag, "samples.jsonl"))]
    S = [s for s in S if s["phase"] not in ("release", "end")]
    return [s["el"] for s in S], [s["headroom_mb"] + s["held_mb"] for s in S]


def variant(ts, es, swing=1.0, drift=0.0):
    tr = rolling_min(ts, es, 6.0)
    return [trv + swing * (e - trv) + drift * t for t, e, trv in zip(ts, es, tr)]


def run_c2(ts, es, p=None):
    c = TroughController(p=dict(p or PARAMS))
    held, hs, acts, ys = 0.0, [], [], []
    for t, e in zip(ts, es):
        h = e - held
        hs.append(h)
        tgt, act, y = c.update(t, h, held)
        ys.append(y)
        if act:
            acts.append((t, act, tgt))
        held = tgt
    return hs, acts


def run_c1(ts, es):
    L, H = PARAMS["L"], PARAMS["H"]
    held, hs, acts, last, ramp, last_step = 0.0, [], [], -1e9, True, -1e9
    for i, (t, e) in enumerate(zip(ts, es)):
        h = e - held
        hs.append(h)
        rec = [x for tt, x in zip(ts[max(0, i - 12):i + 1], hs[max(0, i - 12):i + 1]) if t - tt <= 3.0]
        m = st.median(rec)
        if ramp:
            if t - last_step >= 4.0:
                if st.median([x for tt, x in zip(ts[max(0, i - 8):i + 1], hs[max(0, i - 8):i + 1]) if t - tt <= 2]) <= H:
                    ramp = False; last = t
                else:
                    held += 256; acts.append((t, "ramp", held)); last_step = t
            continue
        if t - last >= 3.0:
            last = t
            if m > H:
                held += 128; acts.append((t, "up", held))
            elif m < L and held > 0:
                held -= 128; acts.append((t, "down", held))
    return hs, acts


def score(ts, hs, acts):
    L, H = PARAMS["L"], PARAMS["H"]
    y = rolling_min(ts, hs, 6.0)
    entry = next((t for t, v in zip(ts, y) if v <= H and t > 6.0), None)
    if entry is None or entry + SETTLE + WINDOW > ts[-1]:
        return {"entry": entry, "window_complete": False}
    w0, w1 = entry + SETTLE, entry + SETTLE + WINDOW
    idx = [i for i, t in enumerate(ts) if w0 <= t < w1]
    yw = [y[i] for i in idx]
    hw = [hs[i] for i in idx]
    aw = [a for a in acts if w0 <= a[0] < w1]
    signs = [1 if a[2] > b[2] else -1 for a, b in zip(aw[1:], aw[:-1])] if len(aw) > 1 else []
    rev = sum(1 for a, b in zip(signs[1:], signs[:-1]) if a != b)
    return {"entry": round(entry, 1), "window_complete": True,
            "trough_in_band": round(sum(L <= v <= H for v in yw) / len(yw), 3),
            "raw_in_band": round(sum(L <= v <= H for v in hw) / len(hw), 3),
            "trough_med": round(st.median(yw)), "raw_min": round(min(hw)), "raw_sd": round(st.pstdev(hw)),
            "adjustments": len(aw), "reversals": rev,
            "undershoot_mb": round(max(0.0, L - min(yw))), "overshoot_mb": round(max(0.0, max(yw) - H))}


def main():
    out = {}
    for tag in ("Q1", "Q2", "Q3"):
        ts, es = load(tag)
        for name, kw in (("as_recorded", {}), ("swing_x1.3", {"swing": 1.3}), ("swing_x1.5", {"swing": 1.5}),
                         ("drift_-3MiB/s", {"drift": -3.0}), ("drift_+3MiB/s", {"drift": 3.0}),
                         ("drift_-8MiB/s", {"drift": -8.0})):
            e2 = variant(ts, es, **kw)
            out[f"{tag}/{name}/C2"] = score(ts, *run_c2(ts, e2))
            out[f"{tag}/{name}/C1"] = score(ts, *run_c1(ts, e2))
    for k, v in out.items():
        print(k, v)
    if "--json" in sys.argv:
        json.dump(out, open(sys.argv[sys.argv.index("--json") + 1], "w"), indent=1)


if __name__ == "__main__":
    main()
