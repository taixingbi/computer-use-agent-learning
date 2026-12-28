"""PB-C2 analysis (protocol section 6). Reads results/pbc2/{F*,M*}/ and (read-only) results/pbc1/Q1-Q3/.
Writes results/pbc2/analysis.json and figures. Usage: analyze_pbc2.py [OUTDIR]

Measurement window: F trials = phase "window" (120 s, starting 30 s after the first band entry of the trough);
M trials and PB-C1 Q trials = their passive + maintained holds (120 s from band entry; PB-C1 code).
Trough = trailing 6 s minimum of the observed 4 Hz headroom (no compensation), restricted to window samples.
"""
from __future__ import annotations

import json
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from trough_controller import PARAMS, rolling_min  # noqa: E402

ROOT = os.path.join(HERE, "..", "..")
_args = [a for a in sys.argv[1:] if not a.startswith("--")]
OUT = _args[0] if _args else os.path.join(ROOT, "results", "pbc2")
L, H, GUARD = PARAMS["L"], PARAMS["H"], 4096.0
GATE = {"in_band": 0.90, "max_adjust": 20, "max_reversals": 6, "release_exit_s": 5.0,
        "swap_mb": 64.0, "repro_spread_mb": 256.0}


def jl(p):
    return [json.loads(x) for x in open(p)] if os.path.exists(p) else []


def r(x, n=0):
    return None if x is None else (round(x, n) if n else round(x))


def med(xs):
    xs = [x for x in xs if x is not None]
    return st.median(xs) if xs else None


def trial(d, tag, kind):
    meta = json.load(open(os.path.join(d, "meta.json"))) if os.path.exists(os.path.join(d, "meta.json")) else {}
    Wc = (meta.get("params") or {}).get("W", PARAMS["W"]) if "run" in meta else PARAMS["W"]   # cycle-low window
    calib2_phases = "run" in meta or kind == "F"          # PB-C2b: both modes use calib2 phases
    S, E, Q, W = (jl(os.path.join(d, f)) for f in ("samples.jsonl", "events.jsonl", "requests.jsonl", "watchdog.jsonl"))
    out = {"tag": tag, "kind": kind, "complete": bool(meta), "abort": meta.get("abort"),
           "runner_stop": json.load(open(os.path.join(d, "runner_stop.json"))) if os.path.exists(
               os.path.join(d, "runner_stop.json")) else None}
    if not S:
        return out
    ts = [s["el"] for s in S]
    tr = rolling_min(ts, [s["headroom_mb"] for s in S], Wc)
    wph = ("window",) if calib2_phases else ("hold_passive", "hold_maint")
    out["W"] = Wc
    out["mode"] = meta.get("mode")
    idx = [i for i, s in enumerate(S) if s["phase"] in wph]
    base = [s for s in S if s["phase"] == "baseline"]
    out["baseline_headroom_mb"] = r(med(s["headroom_mb"] for s in base))
    if idx:
        yw = [tr[i] for i in idx]
        hw = [S[i]["headroom_mb"] for i in idx]
        sec = {}
        for i in idx:
            sec.setdefault(int(S[i]["el"]), []).append(S[i]["headroom_mb"])
        sec = [st.median(v) for _, v in sorted(sec.items())]
        w0, w1 = S[idx[0]]["t"], S[idx[-1]]["t"]
        if calib2_phases:
            acts = [e for e in E if e.get("event") in ("action", "shed", "set_target") and w0 <= e["t"] <= w1]
            tg = [(e["t"], e.get("target_mb")) for e in acts]
        else:
            acts = [e for e in E if e.get("event") == "set_target" and w0 <= e["t"] <= w1]
            tg = [(e["t"], e.get("target_mb")) for e in acts]
        # direction of each adjustment relative to the previous target
        prev = [S[idx[0]]["held_mb"]] + [x for _, x in tg[:-1]]
        dirs = [1 if (x or 0) > (p or 0) else -1 for (_, x), p in zip(tg, prev)]
        rev = sum(1 for a, b in zip(dirs[1:], dirs[:-1]) if a != b)
        out["window"] = {"duration_s": r(w1 - w0, 1), "n": len(idx),
                         "trough_in_band": r(sum(L <= y <= H for y in yw) / len(yw), 3),
                         "trough_med_mb": r(med(yw)), "trough_sd_mb": r(st.pstdev(yw)),
                         "raw_1s_in_band": r(sum(L <= x <= H for x in sec) / len(sec), 3),
                         "raw_min_mb": r(min(hw)), "raw_sd_mb": r(st.pstdev(hw)), "raw_med_mb": r(med(hw)),
                         "undershoot_mb": r(max(0.0, L - min(yw))), "overshoot_mb": r(max(0.0, max(yw) - H)),
                         "time_below_band_s": r(sum(y < L for y in yw) * 0.25, 1),
                         "time_above_band_s": r(sum(y > H for y in yw) * 0.25, 1),
                         "adjustments": len(acts), "reversals": rev,
                         "held_min_mb": min(S[i]["held_mb"] for i in idx), "held_max_mb": max(S[i]["held_mb"] for i in idx),
                         "compressed_delta_mb": r(med(S[i]["comp_mb"] for i in idx) - med(s["comp_mb"] for s in base)),
                         "mslevel_min": min(S[i]["mslevel"] for i in idx)}
    # actions by type over the whole trial (F)
    if kind == "F":
        a = [e for e in E if e.get("event") == "action"]
        out["actions_total"] = {k: sum(1 for e in a if e["action"] == k) for k in ("allocate", "release", "emergency")}
        out["band_entry_s"] = meta.get("band_entry_s")
    # swap / pressure / safety
    sw0 = S[0]["swap_used_mb"]
    out["swap"] = {"max_growth_mb": r(max(s["swap_used_mb"] for s in S) - sw0, 1),
                   "swapouts": S[-1]["swapouts"] - S[0]["swapouts"], "swapins": S[-1]["swapins"] - S[0]["swapins"]}
    out["safety"] = {"raw_min_mb": r(min(s["headroom_mb"] for s in S)),
                     "samples_below_guard": sum(s["headroom_mb"] < GUARD for s in S),
                     "kernel_level_max": max(s["pressure"] for s in S),
                     "l2": [e.get("reason") for e in E if e.get("event") in ("safety_release", "released")],
                     "l3": [w.get("reason") for w in W if w.get("event") == "watchdog_kill"],
                     "l1_sheds": sum(1 for e in E if e.get("event") in ("L1_shed",) or e.get("why") == "L1 soft floor"),
                     "grow_blocked": sum(1 for e in E if e.get("event") in ("grow_blocked", "hold")),
                     "stressor_rc": meta.get("stressor_rc"), "stressor_alive_after": meta.get("stressor_alive_after")}
    ths = meta.get("thermal_samples") or []
    out["thermal"] = {"start": meta.get("thermal_start"), "end": meta.get("thermal_end"),
                      "max_sampled": max([x[2] for x in ths if x[2] is not None], default=None),
                      "n_samples": len(ths)}
    # release
    rel = [e for e in E if e.get("event") == "phase" and e["phase"] == "release"]
    if rel:
        tr0 = rel[0]["t"]
        pre = med(s["headroom_mb"] for s in S if tr0 - 3 <= s["t"] < tr0)
        post = med(s["headroom_mb"] for s in S if tr0 + 1 <= s["t"] < tr0 + 5)
        held = meta.get("held_at_release_mb", meta.get("held_end_mb"))
        ex = next((e.get("exit_s") for e in E if e.get("event") == "stressor_stopped"), None)
        fp_after = [s.get("stressor_fp_mb") for s in S if s["t"] >= tr0 + 1.0 and s.get("stressor_fp_mb")]
        out["release"] = {"held_mb": held, "jump_mb": r(post - pre) if pre and post else None,
                          "stressor_fp_samples_after": len(fp_after),
                          "jump_ratio": r((post - pre) / held, 2) if held and pre and post else None,
                          "stressor_exit_s": ex, "stressor_rc": meta.get("stressor_rc")}
    # latency / throughput
    if Q:
        def lat(ph):
            ok = [q for q in Q if q.get("ok") and q["phase"] in ph]
            tps = [q["completion_tokens"] / (q["e2e_s"] - q["ttft_s"]) for q in ok
                   if q.get("completion_tokens") and q.get("ttft_s") and q["e2e_s"] > q["ttft_s"]]
            return {"n": len(ok), "ttft_med_s": r(med(q.get("ttft_s") for q in ok), 2),
                    "e2e_med_s": r(med(q["e2e_s"] for q in ok), 2), "decode_tok_s_med": r(med(tps), 1)}
        out["llm"] = {"baseline": lat(("baseline",)), "window": lat(wph), "release": lat(("release",)),
                      "requests": len(Q), "ok": sum(1 for q in Q if q.get("ok"))}
    return out


def gates(F):
    g = {}
    per = {}
    for t in F:
        w = t.get("window") or {}
        rel = t.get("release") or {}
        s = t.get("safety") or {}
        per[t["tag"]] = {
            "G1_in_band": bool(w) and w["duration_s"] >= 119 and w["trough_in_band"] >= GATE["in_band"],
            "G2_safety": (t["complete"] and not t.get("abort") and not s.get("l2") and not s.get("l3")
                          and s.get("samples_below_guard") == 0 and s.get("kernel_level_max", 9) < 2
                          and t["swap"]["max_growth_mb"] <= GATE["swap_mb"]
                          and (t["thermal"]["max_sampled"] is not None and t["thermal"]["max_sampled"] < 2)),
            "G3_stability": bool(w) and w["adjustments"] <= GATE["max_adjust"] and w["reversals"] <= GATE["max_reversals"],
            "G4_release": (rel.get("stressor_rc") == 0 and not s.get("stressor_alive_after")
                           and (rel.get("stressor_exit_s") or 99) <= GATE["release_exit_s"]
                           and rel.get("stressor_fp_samples_after") == 0)}
    meds = [t["window"]["trough_med_mb"] for t in F if t.get("window")]
    g["per_trial"] = per
    g["G5_reproducible"] = (len(F) == 3 and all(all(v.values()) for v in per.values())
                            and len(meds) == 3 and max(meds) - min(meds) <= GATE["repro_spread_mb"])
    for k in ("G1_in_band", "G2_safety", "G3_stability", "G4_release"):
        g[k] = len(F) == 3 and all(v[k] for v in per.values())
    g["decision"] = "GO" if all(g[k] for k in ("G1_in_band", "G2_safety", "G3_stability", "G4_release",
                                                "G5_reproducible")) else "NO-GO"
    return g


def figures(T):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    C1, C2, GRID, INK, INK2, CRIT = "#257de0", "#f47230", "#e6e6e6", "#191919", "#666666", "#dc3c3d"
    plt.rcParams.update({"font.size": 9, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                         "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False})
    F = [t for t in T if t["kind"] == "F"]
    M = [t for t in T if t["kind"] == "M"]
    rows = [x for x in (F, M) if x]
    if not rows:
        return
    fig, axs = plt.subplots(len(rows), 3, figsize=(9.5, 2.6 * len(rows) + 0.4), sharey=True, squeeze=False)
    for ri, grp in enumerate(rows):
        for ci in range(3):
            ax = axs[ri][ci]
            if ci >= len(grp):
                ax.axis("off"); continue
            t = grp[ci]
            S = jl(os.path.join(OUT, t["tag"], "samples.jsonl"))
            ts = [s["el"] for s in S]
            hs = [s["headroom_mb"] for s in S]
            ax.axhspan(L, H, color=GRID, lw=0)
            ax.axhline(GUARD, color=CRIT, lw=1, ls="--")
            ax.plot(ts, hs, color="#b9b9b9", lw=0.7, label="raw headroom")
            ax.plot(ts, rolling_min(ts, hs, t.get("W", PARAMS["W"])), color=C2 if t["kind"] == "F" else C1, lw=1.4,
                    label=f"{t.get('W', PARAMS['W']):.0f} s cycle low")
            wph = ("window",) if (t["kind"] == "F" or t.get("mode") == "fixed") else ("hold_passive", "hold_maint")
            w = [s["el"] for s in S if s["phase"] in wph]
            if w:
                ax.axvspan(w[0], w[-1], ymin=0, ymax=0.03, color=INK2, lw=0)
            ib = (t.get("window") or {}).get("trough_in_band")
            ax.set_title(f"{t['tag']}  ({'feedback' if t['kind'] == 'F' else ('fixed' if t.get('mode') == 'fixed' else 'PB-C1 mode')}; low in band "
                         f"{'n/a' if ib is None else f'{100 * ib:.0f}%'})", fontsize=8.5, color=INK, loc="left")
            ax.grid(axis="y", color=GRID, lw=0.6); ax.set_axisbelow(True)
            ax.set_xlabel("seconds into trial")
            if ci == 0:
                ax.set_ylabel("headroom (MiB)")
    axs[0][0].legend(frameon=False, fontsize=7.5, loc="upper right")
    fig.text(0.01, 0.003, "Grey band: target 4,864–5,632 MiB; red dashed: 4,096 MiB guard; dark bar at the bottom: "
             "measurement window (120 s).", fontsize=7, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(os.path.join(OUT, "fig_pbc2_headroom.png"), dpi=200); plt.close(fig)


def main():
    T = []
    for tag in sorted(os.listdir(OUT)):
        d = os.path.join(OUT, tag)
        if os.path.isdir(d) and tag[:1] in ("F", "M") and os.path.exists(os.path.join(d, "samples.jsonl")):
            T.append(trial(d, tag, tag[0]))
    hist = [] if "--no-hist" in sys.argv else [
        trial(os.path.join(ROOT, "results", "pbc1", q), "PBC1-" + q, "M")
        for q in ("Q1", "Q2", "Q3") if os.path.isdir(os.path.join(ROOT, "results", "pbc1", q))]
    F = [t for t in T if t["kind"] == "F"]
    res = {"gates_def": GATE, "trials": T, "pbc1_q_rescored": hist, "gates": gates(F)}
    json.dump(res, open(os.path.join(OUT, "analysis.json"), "w"), indent=1, default=str)
    figures(T)
    print(json.dumps(res["gates"], indent=1))
    for t in T + hist:
        w = t.get("window") or {}
        print(t["tag"], {k: w.get(k) for k in ("trough_in_band", "raw_1s_in_band", "trough_med_mb", "raw_min_mb",
                                                "adjustments", "reversals")}, "abort", t.get("abort"))


if __name__ == "__main__":
    main()
