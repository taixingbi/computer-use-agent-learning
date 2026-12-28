"""Paper B R3 analysis (docs/PAPER_B_R3_EVENT_TRIGGERED_RECOVERY_PROTOCOL.md sections 8-10). Frozen with the protocol.

usage: analyze_r3.py confirm [--no-fig]      -> results/r3/confirm/analysis.json (+ fig_r3_recovery.png)
       analyze_r3.py pilot                   -> results/r3/pilot/pilot_check.json (pilot pass criteria, section 6.2)
       analyze_r3.py preflight               -> results/r3/preflight/preflight_check.json (section 6.1)
Deterministic: bootstrap with numpy default_rng(20261226), 10,000 resamples over cells.
"""
from __future__ import annotations

import json
import math
import os
import statistics as stt
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(ROOT, "results", "r3")
sys.path.insert(0, HERE)
from r3_run import GUARD, STRESSOR_CFG, T_HI, T_LO  # noqa: E402

R2_RISE = {"restore": 679.0, "recompute": 1698.0}      # R2 report section 4 (results/r2/analysis.json source)
PRED_MARGIN = 256.0
TRIG_TOL = 128.0
BOOT_N, BOOT_SEED = 10_000, 20261226
EFFECT, EFFECT_CI = 1.20, 1.05


def wilson(k, n, z=1.96):
    if n == 0:
        return None
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [k, n, round(p, 4), round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def pct(xs, q):
    if not xs:
        return None
    xs = sorted(xs); i = (len(xs) - 1) * q; lo = int(math.floor(i)); hi = int(math.ceil(i))
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def boot_median_ratio(ratios):
    """Median of per-cell ratios with a percentile bootstrap 95% CI (resampling cells), on the log scale."""
    r = [x for x in ratios if x is not None and x > 0]
    if len(r) < 3:
        return {"n": len(r), "median": stt.median(r) if r else None, "ci": None}
    lg = np.log(np.array(r))
    rng = np.random.default_rng(BOOT_SEED)
    idx = rng.integers(0, len(lg), size=(BOOT_N, len(lg)))
    meds = np.median(lg[idx], axis=1)
    return {"n": len(r), "median": float(np.exp(np.median(lg))),
            "ci": [float(np.exp(np.percentile(meds, 2.5))), float(np.exp(np.percentile(meds, 97.5)))]}


def load(plan):
    d = os.path.join(OUT, plan)
    eps = [json.loads(l) for l in open(os.path.join(d, "episodes.jsonl")) if l.strip()]
    samples = [json.loads(l) for l in open(os.path.join(d, "samples.jsonl")) if l.strip()]
    return d, eps, samples


def window(samples, ep, t0, t1):
    return [s for s in samples if s.get("ep") == ep and t0 <= s["t"] <= t1]


def derive(e, samples):
    """Per-episode measures (protocol section 8)."""
    out = {"id": e["id"], "cell": e.get("cell"), "family": e["family"], "point": e.get("point"),
           "baseline": e["baseline"], "cond": e["cond"], "status": e["status"]}
    if e["status"] == "excluded_ineligible" or "attempts" not in e:
        return out
    v = e["verdict"]
    out.update(category=v["category"], recovered=v["category"] == "recovered" and e["status"] != "safety_limited",
               duplicates=v["duplicates"], overclaim=v["overclaim"], lost_committed=v["lost_committed_resends"],
               aborted=e.get("aborted"))
    at = e["attempts"]
    if len(at) < 2:
        return out
    a0, a1 = at[0], at[1]
    go = a1.get("go") or {}
    wait = go.get("wait_s") or 0.0
    t_go = (go.get("t") if go else None)
    crash = a0.get("t_end")
    if a1.get("recover_end") and crash:
        out["L_r2_s"] = a1["recover_end"] - crash - wait          # R2 definition minus the barrier wait
    if a1.get("recover_s") is not None:
        out["L_op_s"] = a1["recover_s"] - wait
    ops = a1.get("ops") or []
    if ops:
        o = ops[0]
        out.update(op=o["op"], op_headroom_before_mb=o["headroom_before_mb"], mlx_rise_mb=o["peak_rise_mb"],
                   predicted_low_mb=o["headroom_before_mb"] - R2_RISE.get(o["op"], 0.0),
                   ops=[x["op"] for x in ops])
    b = e.get("boundary") or {}
    out.update(trigger_ok=b.get("trigger_ok"), headroom_go_mb=b.get("headroom_go_mb"), barrier_wait_s=wait,
               held_go_mb=b.get("held_go_mb"))
    if t_go and a1.get("recover_end"):
        w = window(samples, e["id"], t_go, a1["recover_end"] + 0.25)
        if w and b.get("headroom_go_mb") is not None:
            out["sys_min_recovery_mb"] = min(s["headroom_mb"] for s in w)
            out["sys_drop_mb"] = b["headroom_go_mb"] - out["sys_min_recovery_mb"]
            out["n_samples_recovery"] = len(w)
    if a1.get("t_spawn") and a1.get("t_end"):
        w = window(samples, e["id"], a1["t_spawn"], a1["t_end"] + 0.5)
        if w:
            out["min_headroom_attempt_mb"] = min(s["headroom_mb"] for s in w)
            ts = [s["t"] for s in w]
            out["max_sample_gap_s"] = max([b - a for a, b in zip(ts, ts[1:])], default=None)
    sev = e.get("stressor_events") or []
    out["l1_sheds"] = sum(1 for x in sev if x.get("event") == "L1_shed")
    out["stressor_safety_releases"] = sum(1 for x in sev if x.get("event") == "safety_release")
    rel = [r for r in (e.get("releases") or []) if r.get("was_alive") or r.get("rc") is not None]
    out["release"] = rel[-1] if rel else None
    out["thermal_max"] = e.get("thermal_max_episode")
    if e["cond"] == "CON":
        hb = out.get("op_headroom_before_mb")
        out["trigger_accurate"] = bool(b.get("trigger_ok")) and hb is not None and \
            (T_LO - TRIG_TOL) <= hb <= (T_HI + TRIG_TOL)
    return out


def summarize(rows):
    def med(k):
        xs = [r[k] for r in rows if r.get(k) is not None]
        return {"n": len(xs), "median": stt.median(xs) if xs else None, "p95": pct(xs, 0.95),
                "min": min(xs) if xs else None, "max": max(xs) if xs else None}
    ran = [r for r in rows if r["status"] != "excluded_ineligible"]
    val = [r for r in ran if r["status"] == "valid"]
    return {"n_run": len(ran), "n_valid": len(val),
            "status": {s: sum(1 for r in ran if r["status"] == s) for s in sorted({r["status"] for r in ran})},
            "recovered_valid": wilson(sum(1 for r in val if r.get("recovered")), len(val)),
            "recovered_all_run": wilson(sum(1 for r in ran if r.get("recovered")), len(ran)),
            "episodes_with_duplicates": wilson(sum(1 for r in ran if (r.get("duplicates") or 0) > 0), len(ran)),
            "duplicates_total": sum(r.get("duplicates") or 0 for r in ran),
            "lost_committed_total": sum(r.get("lost_committed") or 0 for r in ran),
            "L_r2_s": med("L_r2_s") if val else None, "L_op_s": med("L_op_s") if val else None,
            "mlx_rise_mb": med("mlx_rise_mb"), "sys_drop_mb": med("sys_drop_mb"),
            "op_headroom_before_mb": med("op_headroom_before_mb"), "predicted_low_mb": med("predicted_low_mb"),
            "min_headroom_attempt_mb": med("min_headroom_attempt_mb"),
            "safety_limited": sum(1 for r in ran if r["status"] == "safety_limited"),
            "l1_sheds": sum(r.get("l1_sheds") or 0 for r in ran),
            "stressor_safety_releases": sum(r.get("stressor_safety_releases") or 0 for r in ran)}


def paired(rows, key, a, b):
    """Per-cell ratio key(a) / key(b); a, b = (baseline, cond). Only cells where both episodes are valid."""
    by = {}
    for r in rows:
        if r["status"] == "valid" and r.get(key) is not None:
            by[(r["cell"], r["baseline"], r["cond"])] = r[key]
    cells = sorted({c for (c, _, _) in by})
    return [by[(c, *a)] / by[(c, *b)] for c in cells if (c, *a) in by and (c, *b) in by and by[(c, *b)] > 0]


def interaction(rows, key):
    by = {}
    for r in rows:
        if r["status"] == "valid" and r.get(key) is not None:
            by[(r["cell"], r["baseline"], r["cond"])] = r[key]
    out = []
    for c in sorted({c for (c, _, _) in by}):
        ks = [(c, "B6", "CON"), (c, "B5", "CON"), (c, "B6", "CTRL"), (c, "B5", "CTRL")]
        if all(k in by and by[k] > 0 for k in ks):
            out.append((by[ks[0]] / by[ks[1]]) / (by[ks[2]] / by[ks[3]]))
    return out


def material(x):
    """Frozen effect rule (protocol 10.2): point ratio >= 1.20 and the CI excludes 1.05 (or the mirror image)."""
    if not x or x.get("ci") is None or x["median"] is None:
        return False
    up = x["median"] >= EFFECT and x["ci"][0] > EFFECT_CI
    down = x["median"] <= 1 / EFFECT and x["ci"][1] < 1 / EFFECT_CI
    return bool(up or down)


def analyze_confirm(make_fig=True):
    d, eps, samples = load("confirm")
    conf = [e for e in eps if e["kind"] == "confirm"]
    elig = [e for e in eps if e["kind"] == "elig"]
    rows = [derive(e, samples) for e in conf]
    res = {"n_scheduled": 72, "n_records": len(conf),
           "eligibility": [{"family": e["family"], "seed": e["seed"], "category": e["verdict"]["category"],
                            "overclaim": e["verdict"]["overclaim"], "status": e["status"]} for e in elig],
           "by": {f"{b}/{c}": summarize([r for r in rows if r["baseline"] == b and r["cond"] == c])
                  for b in ("B5", "B6") for c in ("CTRL", "CON")}}
    con = [r for r in rows if r["cond"] == "CON" and r["status"] != "excluded_ineligible"]
    res["trigger"] = {"con_run": len(con), "trigger_ok": sum(1 for r in con if r.get("trigger_ok")),
                      "trigger_accurate": sum(1 for r in con if r.get("trigger_accurate")),
                      "op_headroom_before_mb": [round(r["op_headroom_before_mb"]) for r in con
                                                if r.get("op_headroom_before_mb") is not None],
                      "held_go_mb": [r.get("held_go_mb") for r in con]}
    # paired comparisons (protocol 9)
    P = {}
    for key in ("L_r2_s", "L_op_s", "mlx_rise_mb", "sys_drop_mb"):
        P[key] = {"CON_vs_CTRL_B5": boot_median_ratio(paired(rows, key, ("B5", "CON"), ("B5", "CTRL"))),
                  "CON_vs_CTRL_B6": boot_median_ratio(paired(rows, key, ("B6", "CON"), ("B6", "CTRL"))),
                  "B6_vs_B5_CTRL": boot_median_ratio(paired(rows, key, ("B6", "CTRL"), ("B5", "CTRL"))),
                  "B6_vs_B5_CON": boot_median_ratio(paired(rows, key, ("B6", "CON"), ("B5", "CON"))),
                  "interaction": boot_median_ratio(interaction(rows, key))}
    res["paired"] = P
    # success pairs (discordant cells)
    def rec_by(b, c):
        return {r["cell"]: r.get("recovered") for r in rows if r["baseline"] == b and r["cond"] == c
                and r["status"] in ("valid", "safety_limited")}
    disc = {}
    for b in ("B5", "B6"):
        x, y = rec_by(b, "CON"), rec_by(b, "CTRL")
        cs = sorted(set(x) & set(y))
        disc[b] = {"cells": len(cs), "only_ctrl_recovered": sum(1 for c in cs if y[c] and not x[c]),
                   "only_con_recovered": sum(1 for c in cs if x[c] and not y[c])}
    x, y = rec_by("B6", "CON"), rec_by("B5", "CON")
    cs = sorted(set(x) & set(y))
    disc["CON_B6_vs_B5"] = {"cells": len(cs), "only_B6": sum(1 for c in cs if x[c] and not y[c]),
                            "only_B5": sum(1 for c in cs if y[c] and not x[c])}
    res["success_pairs"] = disc
    # F1: memory-dependent failures (protocol 10.2)
    ctrl_rec = {(r["cell"], r["baseline"]): r.get("recovered") for r in rows if r["cond"] == "CTRL"}
    f1 = []
    for r in rows:
        if r["cond"] != "CON" or r["status"] not in ("valid", "safety_limited"):
            continue
        if r.get("recovered") or not ctrl_rec.get((r["cell"], r["baseline"])):
            continue
        hg = r.get("headroom_go_mb")
        op = r.get("op") or ("restore" if r["baseline"] == "B5" else "recompute")
        pl = (hg - R2_RISE[op]) if hg is not None else None
        f1.append({"id": r["id"], "baseline": r["baseline"], "family": r["family"], "status": r["status"],
                   "category": r.get("category"), "predicted_low_mb": pl,
                   "predicted_by_r2": pl is not None and pl < GUARD + PRED_MARGIN})
    unpred = [x for x in f1 if not x["predicted_by_r2"]]
    f1_by = {b: [x for x in unpred if x["baseline"] == b] for b in ("B5", "B6")}
    F1 = {b: len(v) >= 2 and len({x["family"] for x in v}) >= 2 for b, v in f1_by.items()}
    F2 = {b: material(P["L_r2_s"][f"CON_vs_CTRL_{b}"]) for b in ("B5", "B6")}
    F3 = {b: material(P["mlx_rise_mb"][f"CON_vs_CTRL_{b}"]) or material(P["sys_drop_mb"][f"CON_vs_CTRL_{b}"])
          for b in ("B5", "B6")}
    lc, lt = P["L_r2_s"]["B6_vs_B5_CON"], P["L_r2_s"]["B6_vs_B5_CTRL"]
    F4 = (disc["CON_B6_vs_B5"]["only_B6"] - disc["CON_B6_vs_B5"]["only_B5"] >= 2) or \
        (lc.get("ci") is not None and lc["ci"][1] < 1.0 and (lt.get("median") or 0) > 1.0)
    exceeds = {k: material(P[k]["interaction"]) for k in ("L_r2_s", "sys_drop_mb", "mlx_rise_mb")}
    # validity (protocol 10.1)
    n_valid = sum(1 for r in rows if r["status"] == "valid")
    n_aborted = sum(1 for r in rows if r["status"] == "aborted")
    con_run = len(con)
    V = {"valid_fraction": n_valid / 72, "valid_ok": n_valid >= 0.8 * 72,
         "trigger_accuracy": (res["trigger"]["trigger_accurate"] / con_run) if con_run else None,
         "trigger_ok": con_run > 0 and res["trigger"]["trigger_accurate"] >= 0.9 * con_run,
         "no_infrastructure_abort": n_aborted == 0}
    V["pass"] = V["valid_ok"] and V["trigger_ok"] and V["no_infrastructure_abort"]
    # reproduction of R2 (protocol 10.3)
    bc5, bc6 = res["by"]["B5/CTRL"], res["by"]["B6/CTRL"]
    rr = res["paired"]["L_r2_s"]["B6_vs_B5_CTRL"]
    rise5, rise6 = bc5["mlx_rise_mb"]["median"], bc6["mlx_rise_mb"]["median"]
    R = {"ctrl_all_recovered": all(x["recovered_valid"] and x["recovered_valid"][0] == x["recovered_valid"][1]
                                   for x in (bc5, bc6)),
         "ctrl_zero_duplicates": bc5["duplicates_total"] == 0 and bc6["duplicates_total"] == 0,
         "restore_faster_ctrl": rr.get("ci") is not None and rr["ci"][0] > 1.0,
         "rises_within_20pct": rise5 is not None and rise6 is not None and abs(rise5 / 679 - 1) <= 0.2
         and abs(rise6 / 1698 - 1) <= 0.2}
    R["pass"] = all(R.values())
    if not V["pass"]:
        decision = "NO-GO"
    elif F1["B5"] or F1["B6"] or F4:
        decision = "GO"
    else:
        decision = "CHARACTERIZATION COMPLETE"
    res["F1_failures"] = f1
    res["rules"] = {"V": V, "R": R, "F1": F1, "F2_latency": F2, "F3_memory": F3, "F4_ranking": F4,
                    "exceeds_r2_tradeoff": exceeds,
                    "category": ("3 new research problem" if V["pass"] and F1["B5"] else
                                 "2 memory-dependent failure mode" if V["pass"] and (F1["B6"] or F4) else
                                 "1 reproduction of R2" if V["pass"] else "not answerable")}
    res["decision"] = decision
    res["rows"] = rows
    json.dump(res, open(os.path.join(d, "analysis.json"), "w"), indent=1, default=float)
    if make_fig:
        figure(d, rows, samples, eps)
    return res


def figure(d, rows, samples, eps):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    col = {"B5": "#2a6fdb", "B6": "#d9822b"}
    byid = {e["id"]: e for e in eps}
    fig, ax = plt.subplots(1, 3, figsize=(13, 3.8), gridspec_kw={"width_ratios": [1, 1, 0.8]})
    for k, cond in enumerate(("CTRL", "CON")):
        a = ax[k]
        for r in rows:
            if r["cond"] != cond or r["status"] not in ("valid", "safety_limited"):
                continue
            e = byid[r["id"]]; a1 = e["attempts"][1]; go = a1.get("go") or {}
            if not go.get("t"):
                continue
            w = window(samples, r["id"], go["t"] - 3, a1.get("t_end") or go["t"])   # amendment 2: end at exit
            a.plot([s["t"] - go["t"] for s in w], [s["headroom_mb"] / 1024 for s in w], color=col[r["baseline"]],
                   lw=0.8, alpha=0.6)
        a.axhline(GUARD / 1024, color="#444", lw=1, ls="--")
        a.text(0.99, GUARD / 1024, " 4 GiB guard", va="bottom", ha="right", fontsize=8, color="#444",
               transform=a.get_yaxis_transform())
        if cond == "CON":
            a.axhspan(T_LO / 1024, T_HI / 1024, color="#999", alpha=0.15, lw=0)
        a.set_title(("Control (no stressor)" if cond == "CTRL" else "Constrained (stressor held)"), fontsize=10)
        a.set_xlabel("seconds from recovery start (barrier released)"); a.set_ylabel("headroom (GiB)")
        a.spines[["top", "right"]].set_visible(False)
    a = ax[2]
    xs = {("B5", "CTRL"): 0, ("B5", "CON"): 1, ("B6", "CTRL"): 2.5, ("B6", "CON"): 3.5}
    by = {}
    for r in rows:
        if r["status"] == "valid" and r.get("L_r2_s") is not None:
            by[(r["cell"], r["baseline"], r["cond"])] = r["L_r2_s"]
    for c in sorted({c for (c, _, _) in by}):
        for b in ("B5", "B6"):
            if (c, b, "CTRL") in by and (c, b, "CON") in by:
                a.plot([xs[(b, "CTRL")], xs[(b, "CON")]], [by[(c, b, "CTRL")], by[(c, b, "CON")]], color=col[b],
                       lw=0.7, alpha=0.5, marker="o", ms=3)
    a.set_xticks(list(xs.values()), ["B5\ncontrol", "B5\nconstr.", "B6\ncontrol", "B6\nconstr."])
    a.set_ylabel("recovery latency (s)"); a.set_title("Paired recovery latency per cell", fontsize=10)
    a.spines[["top", "right"]].set_visible(False)
    ax[0].plot([], [], color=col["B5"], label="B5 verified KV restore"); ax[0].plot([], [], color=col["B6"], label="B6 recompute")
    ax[0].legend(frameon=False, fontsize=8, loc="upper right")             # amendment 2: clear of the guard label
    fig.tight_layout()
    fig.savefig(os.path.join(d, "fig_r3_recovery.png"), dpi=130)


def check_pilot():
    d, eps, samples = load("pilot")
    pil = [e for e in eps if e["kind"] == "pilot"]
    rows = [derive(e, samples) for e in pil]
    crit = {}
    con = [r for r in rows if r["cond"] == "CON"]
    crit["a_trigger"] = len(con) == 4 and all(r.get("trigger_accurate") for r in con)
    crit["b_ops"] = len(rows) == 8 and all(
        ("restore" in (r.get("ops") or [])) if r["baseline"] == "B5" else (r.get("ops") or [None])[0] == "recompute"
        for r in rows)
    crit["c_memory_coverage"] = all((r.get("max_sample_gap_s") or 9) <= 1.0 and (r.get("n_samples_recovery") or 0) >= 1
                                    for r in rows)
    f_ok = []
    for e in pil:
        a = e["attempts"]
        hit = any(x[0] == "fault" and x[1] == e["point"] for x in a[0]["events"]) if a else False
        f_ok.append(len(a) >= 2 and a[0]["rc"] == -9 and hit and a[1]["status"] == "finished")
    crit["d_fault_interrupts"] = len(f_ok) == 8 and all(f_ok)
    s_ok = []
    for e in pil:
        if e["cond"] != "CON":
            continue
        evs = e.get("stressor_events") or []
        started = any(x.get("event") == "stressor_started" for x in evs)
        rel = [x for x in evs if x.get("event") == "stressor_released"]
        s_ok.append(started and bool(rel) and rel[-1].get("rc") == 0 and rel[-1].get("watchdog_rc") == 0
                    and rel[-1].get("stressor_pid_alive_after") is False)
    rec_samples = [s for s in samples if s.get("phase") == "recovery"]
    crit["e_safety_active"] = len(s_ok) == 4 and all(s_ok) and len(rec_samples) > 0
    ths = [s.get("thermal") for s in samples if s.get("thermal") is not None]
    crit["f_thermal"] = bool(ths) and max(ths) < 2
    crit["g_all_valid_recovered"] = len(rows) == 8 and all(r["status"] == "valid" and r.get("recovered") for r in rows)
    res = {"criteria": crit, "pass": all(crit.values()), "thermal_max": max(ths) if ths else None,
           "thermal_level1_fraction": (sum(1 for t in ths if t >= 1) / len(ths)) if ths else None, "rows": rows}
    json.dump(res, open(os.path.join(d, "pilot_check.json"), "w"), indent=1, default=float)
    return res


def check_preflight():
    d, eps, samples = load("preflight")
    by = {e["id"]: e for e in eps}
    rows = {e["id"]: derive(e, samples) for e in eps}

    def rel_ok(e):
        evs = e.get("stressor_events") or []
        rel = [x for x in evs if x.get("event") == "stressor_released"]
        return bool(rel) and rel[-1].get("stressor_pid_alive_after") is False
    c = {}
    r = rows.get("pf:ctrl_B5_reconcile", {})
    c["ctrl_B5_reconcile_recovered"] = r.get("status") == "valid" and r.get("recovered") and r.get("duplicates") == 0 \
        and "restore" in (r.get("ops") or [])
    r = rows.get("pf:ctrl_B6", {})
    c["ctrl_B6_recovered"] = r.get("status") == "valid" and r.get("recovered") and (r.get("ops") or [None])[0] == "recompute"
    e = by.get("pf:con_B5_release")
    r = rows.get("pf:con_B5_release", {})
    c["con_release"] = bool(e) and r.get("status") == "valid" and r.get("recovered") and rel_ok(e) and \
        (r.get("release") or {}).get("rc") == 0
    for k, want in (("pf:con_kill_stressor", "stressor exited unexpectedly"),
                    ("pf:con_stop_stressor_a1", "stressor exited unexpectedly"),
                    ("pf:con_kill_watchdog", None)):
        e = by.get(k)
        ok = bool(e) and e["status"] == "aborted" and rel_ok(e)
        if want and ok:
            ok = want in (e.get("aborted") or "")
        if k == "pf:con_kill_watchdog" and ok:
            ok = any(x in (e.get("aborted") or "") for x in ("watchdog gone", "stressor exited unexpectedly (rc 6)"))
        if k == "pf:con_stop_stressor_a1" and ok:
            wd = os.path.join(d, "runs", k.replace(":", "_"), "watchdog.jsonl")
            ok = os.path.exists(wd) and "heartbeat" in open(wd).read()
        c[k.split(":")[1] + "_aborts_and_releases"] = ok
    e = by.get("pf:con_stop_stressor")                    # original scenario 5 (amendment 1): reported, not a criterion
    wd = os.path.join(d, "runs", "pf_con_stop_stressor", "watchdog.jsonl")
    res = {"criteria": c, "pass": all(c.values()), "rows": list(rows.values()),
           "original_scenario5": {"status": e["status"] if e else None,
                                  "watchdog_heartbeat_kill": os.path.exists(wd) and "heartbeat" in open(wd).read()}}
    json.dump(res, open(os.path.join(d, "preflight_check.json"), "w"), indent=1, default=float)
    return res


if __name__ == "__main__":
    plan = sys.argv[1] if len(sys.argv) > 1 else "confirm"
    if plan == "pilot":
        r = check_pilot()
    elif plan == "preflight":
        r = check_preflight()
    else:
        r = analyze_confirm(make_fig="--no-fig" not in sys.argv)
        r = {k: r[k] for k in ("by", "trigger", "rules", "decision", "success_pairs")}
    print(json.dumps({k: v for k, v in r.items() if k != "rows"}, indent=1, default=float)[:6000])
