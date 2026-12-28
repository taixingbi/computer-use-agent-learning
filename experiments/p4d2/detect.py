"""P4-D2 pressure detectors and their offline evaluation on recorded real OS traces (docs/P4D2_PROTOCOL.md section 5).

Every detector is a small state machine fed one raw 4 Hz sample at a time (sensors.sample). It returns
(on, frac): on = pressure is being signalled; frac = cache-budget fraction it implies (1.0 = no cut). The same objects
run online in the controller (rtc.py) and offline here, so offline and online use identical code.

Ground truth comes from the co-tenant, not from any signal: a sample is POSITIVE when the memory co-tenant itself
reports holding >= POS_MB; NEGATIVE when it holds 0 and has not released memory within the last EXCLUDE_S; anything
in between (ramps, release tails) is excluded from rates but kept for latency measurements.
"""
from __future__ import annotations

import statistics
import time

POS_MB = 1024.0
EXCLUDE_S = 5.0
ON_FRAC = 0.9                    # a detector is "on" when its implied budget fraction is below this


# ======================================================================= detectors
class D1Estimator:
    """P4-D1 rule (results/p4d1, protocol 7.2), unchanged: ext_hi = mean + 2 SD of external over 8 samples;
    frac = clamp(1 - (ext_hi - baseline)/2048, 0.25, 1); floor on pressure >= 2 or swap growth > 128 MB;
    recovery at most +0.25 per sample."""
    name = "D1_external"

    def __init__(self, calib, p=None):
        self.base, self.swap0 = calib["external_mb"], calib["swap_mb"]
        self.win, self.frac = list(calib["window_external"]), 1.0

    def update(self, s):
        self.win = (self.win + [s["external_mb"]])[-8:]
        m = statistics.fmean(self.win)
        sd = statistics.pstdev(self.win) if len(self.win) > 1 else 0.0
        f = min(1.0, max(0.25, 1.0 - max(0.0, m + 2 * sd - self.base) / 2048.0))
        if s["pressure"] >= 2 or s["swap_mb"] - self.swap0 > 128.0:
            f = 0.25
        f = min(f, self.frac + 0.25)
        self.frac = f
        return f < ON_FRAC, f


class Headroom:
    """Absolute headroom: on when (total - non-reclaimable use) < h_on MB; off when > h_off (hysteresis only if
    h_off > h_on). No subtraction of our own footprint."""
    name = "headroom"

    def __init__(self, calib, p):
        self.h_on, self.h_off, self.floor = p["h_on"], p.get("h_off", p["h_on"]), p.get("floor", 0.25)
        self.on = False

    def update(self, s):
        h = s["headroom_mb"]
        self.on = h < self.h_on if not self.on else not (h > self.h_off)
        return self.on, (self.floor if self.on else 1.0)


class OSPressure:
    """Kernel pressure level (kern.memorystatus_vm_pressure_level): on at >= 2 (warn)."""
    name = "os_pressure"

    def __init__(self, calib, p=None):
        self.on = False

    def update(self, s):
        self.on = s["pressure"] >= 2
        return self.on, (0.25 if self.on else 1.0)


class Sustained:
    """Sustained external-rise detector with hysteresis (parameters frozen from dev, protocol 5.3).
    x = robust external estimate: median of the last `win` samples of `signal`, using only samples whose own-footprint
    skew <= skew_max (non-atomic samples are dropped). rise = x - baseline. ON after k_on consecutive samples with
    rise >= t_on; OFF after k_off consecutive samples with rise <= t_off. While OFF the baseline follows
    min(x, baseline + drift_mb_s * dt) and decays toward x with time constant tau_s (slow background drift is absorbed);
    while ON it is frozen."""
    name = "sustained"

    def __init__(self, calib, p):
        self.p = p
        self.sig = p.get("signal", "external_mb")
        self.base = calib[self.sig]
        self.buf, self.on, self.n_on, self.n_off, self.t = [], False, 0, 0, None
        self.x = self.base

    def update(self, s):
        p = self.p
        if s.get("skew_mb", 0.0) <= p["skew_max"]:
            self.buf = (self.buf + [s[self.sig]])[-p["win"]:]
        if self.buf:
            self.x = statistics.median(self.buf)
        dt = 0.25 if self.t is None else max(0.0, s["t"] - self.t)
        self.t = s["t"]
        rise = self.x - self.base
        if not self.on:
            self.n_on = self.n_on + 1 if rise >= p["t_on"] else 0
            if self.n_on >= p["k_on"]:
                self.on, self.n_off = True, 0
            else:
                a = min(1.0, dt / p["tau_s"])
                self.base = self.base + a * (self.x - self.base)
        else:
            self.n_off = self.n_off + 1 if rise <= p["t_off"] else 0
            if self.n_off >= p["k_off"]:
                self.on, self.n_on = False, 0
        self.rise = rise
        return self.on, (p.get("floor", 0.25) if self.on else 1.0)


class Combined:
    """Sustained external rise (attribution) OR absolute headroom below h_crit (last line) OR kernel pressure >= 2."""
    name = "combined"

    def __init__(self, calib, p):
        self.a = Sustained(calib, p["sustained"])
        self.h = Headroom(calib, {"h_on": p["h_crit"], "h_off": p["h_crit_off"]})
        self.on = False

    def update(self, s):
        a, _ = self.a.update(s)
        h, _ = self.h.update(s)
        self.on = a or h or s["pressure"] >= 2
        return self.on, (0.25 if self.on else 1.0)


KINDS = {"D1_external": D1Estimator, "headroom": Headroom, "os_pressure": OSPressure, "sustained": Sustained,
         "combined": Combined}


# ======================================================================= offline evaluation
def calibrate(samples, n=8):
    """Detector calibration from the first n samples of the run's warm-up (no co-tenant), as done online at start."""
    xs = samples[:n]
    return {"external_mb": statistics.median(x["external_mb"] for x in xs),
            "headroom_mb": statistics.median(x["headroom_mb"] for x in xs),
            "anon_mb": statistics.median(x["anon_mb"] for x in xs),
            "used_nr_mb": statistics.median(x["used_nr_mb"] for x in xs),
            "swap_mb": statistics.median(x["swap_mb"] for x in xs),
            "window_external": [x["external_mb"] for x in xs]}


def relabel_interp(samples, co_events):
    """Pre-fix traces only (protocol Amendment 0): the co-tenant acknowledged `held_mb` only when a target was
    reached, so ramps were unlabelled. Reconstruct held(t) by linear interpolation between each target change (tag in
    the samples) and the matching acknowledgement (co-tenant log). Writes co_held_mb in place."""
    reached = [(e["t"], e.get("target_mb"), e.get("held_mb")) for e in co_events if e.get("event") == "reached"]
    segs, prev_tgt, held_at = [], 0.0, 0.0
    for s in samples:
        tg = s.get("co_target_mb") or 0.0
        if tg != prev_tgt:
            t_r = next((t for (t, tm, h) in reached if t >= s["t"] - 0.05 and tm == tg), s["t"])
            segs.append((s["t"], t_r, held_at, tg))
            held_at, prev_tgt = tg, tg
    for s in samples:
        h = 0.0
        for (tc, tr, a, b) in segs:
            if s["t"] >= tc:
                h = b if (s["t"] >= tr or tr <= tc) else a + (b - a) * (s["t"] - tc) / (tr - tc)
        s["co_held_mb"] = h
    return samples


def labels(samples):
    """+1 positive, 0 negative, None excluded. Uses co-tenant-reported held memory only."""
    out, last_rel = [], -1e9
    prev = 0.0
    for s in samples:
        h = s.get("co_held_mb") or 0.0
        if h < prev:
            last_rel = s["t"]
        prev = h
        if s.get("seg") == "warm":
            out.append(None)
        elif h >= POS_MB:
            out.append(1)
        elif h == 0 and (s.get("co_target_mb") or 0) == 0 and s["t"] - last_rel > EXCLUDE_S:
            out.append(0)
        else:
            out.append(None)
    return out


def events(samples, lab):
    """Positive events: maximal runs of label 1; with the time the co-tenant was commanded (target set) and the time
    it released."""
    ev, cur = [], None
    for i, (s, y) in enumerate(zip(samples, lab)):
        if y == 1 and cur is None:
            cur = {"i0": i, "t_pos": s["t"], "seg": s.get("seg")}
            j = i                                          # walk back to the command (target set)
            while j > 0 and (samples[j - 1].get("co_target_mb") or 0) > 0:
                j -= 1
            cur["t_cmd"] = samples[j]["t"]
        if cur is not None and (s.get("co_target_mb") or 0) == 0 and y != 1:
            cur["i1"], cur["t_rel"] = i, s["t"]
            ev.append(cur); cur = None
    if cur is not None:
        cur["i1"], cur["t_rel"] = len(samples) - 1, samples[-1]["t"]
        ev.append(cur)
    return ev


def run_detector(kind, params, samples, n_cal=8):
    cal = calibrate(samples, n_cal)
    d = KINDS[kind](cal, params)
    on, fr, cost = [], [], []
    for s in samples:
        t0 = time.perf_counter()
        a, f = d.update(s)
        cost.append(time.perf_counter() - t0)
        on.append(bool(a)); fr.append(f)
    return on, fr, cost


def evaluate(samples, on, fr, cost=None, neg_hours_from=None):
    lab = labels(samples)
    tp = sum(1 for y, a in zip(lab, on) if y == 1 and a)
    fn = sum(1 for y, a in zip(lab, on) if y == 1 and not a)
    fp = sum(1 for y, a in zip(lab, on) if y == 0 and a)
    tn = sum(1 for y, a in zip(lab, on) if y == 0 and not a)
    # false-trigger episodes: off->on transitions that start on a negative sample
    fe, prev = 0, False
    for y, a in zip(lab, on):
        if a and not prev and y == 0:
            fe += 1
        prev = a
    neg_s = 0.25 * (fp + tn)
    floor = min(fr) if fr else 1.0
    at_floor_neg = sum(1 for y, f in zip(lab, fr) if y == 0 and f <= 0.25 + 1e-9)
    ev = events(samples, lab)
    det = []
    for e in ev:
        idx = [i for i in range(e["i0"], min(len(samples), e["i1"] + 8)) if on[i]]   # hold + 2 s
        t_det = samples[idx[0]]["t"] if idx else None
        # recovery: first sample after release with detector off and staying off for >= 1 s
        t_off = None
        for i in range(e["i1"], len(samples)):
            if not any(on[i:i + 4]):
                t_off = samples[i]["t"]; break
        det.append({"seg": e["seg"], "detected": t_det is not None,
                    "lat_from_pos_s": (t_det - e["t_pos"]) if t_det else None,
                    "lat_from_cmd_s": (t_det - e["t_cmd"]) if t_det else None,
                    "recovery_s": (t_off - e["t_rel"]) if (t_det and t_off) else None,
                    "dur_s": e["t_rel"] - e["t_pos"]})
    r = {"tp": tp, "fn": fn, "fp": fp, "tn": tn,
         "precision": tp / (tp + fp) if tp + fp else None, "recall": tp / (tp + fn) if tp + fn else None,
         "fpr": fp / (fp + tn) if fp + tn else None, "false_episodes": fe, "neg_s": neg_s,
         "false_per_h": fe / (neg_s / 3600) if neg_s else None,
         "frac_neg_at_floor": at_floor_neg / max(1, fp + tn), "events": det,
         "event_tpr": sum(d["detected"] for d in det) / len(det) if det else None}
    if cost:
        cs = sorted(cost)
        r["update_p99_us"] = 1e6 * cs[int(0.99 * (len(cs) - 1))]
    return r
