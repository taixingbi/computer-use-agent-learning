"""PB-C1 analysis (protocol docs/PAPER_B_C1_CALIBRATION_PROTOCOL.md section 6-7).
Reads results/pbc1/<trial>/ and writes results/pbc1/analysis.json plus figures. Usage: analyze_pbc1.py [OUTDIR]"""
from __future__ import annotations

import json
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "..", "results", "pbc1")
BAND_LO, BAND_HI, GUARD = 4864.0, 5632.0, 4096.0


def jl(p):
    return [json.loads(x) for x in open(p)] if os.path.exists(p) else []


def med(xs):
    xs = [x for x in xs if x is not None]
    return st.median(xs) if xs else None


def pct(xs, q):
    xs = sorted(x for x in xs if x is not None)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def r(x, n=0):
    return None if x is None else round(x, n) if n else round(x)


def second_medians(S, key="headroom_mb"):
    """1 s medians (4 Hz samples grouped by whole second of elapsed time)."""
    g = {}
    for s in S:
        g.setdefault(int(s["el"]), []).append(s[key])
    return [st.median(v) for _, v in sorted(g.items())]


def trial(tag):
    d = os.path.join(OUT, tag)
    meta = json.load(open(os.path.join(d, "meta.json")))
    S = jl(os.path.join(d, "samples.jsonl"))
    E = jl(os.path.join(d, "events.jsonl"))
    Q = jl(os.path.join(d, "requests.jsonl"))
    W = jl(os.path.join(d, "watchdog.jsonl"))
    ph = lambda p: [s for s in S if s["phase"] == p]  # noqa: E731
    base, ramp, hp, hm, rel = ph("baseline"), ph("ramp"), ph("hold_passive"), ph("hold_maint"), ph("release")
    hb = med(s["headroom_mb"] for s in base)
    out = {"tag": tag, "llm": meta["llm"], "cap_mb": meta["cap_mb"], "ramp_end": meta.get("ramp_end"),
           "abort": meta.get("abort"), "stressor_rc": meta.get("stressor_rc"), "l1_drops": meta.get("l1_drops"),
           "thermal_start": meta.get("thermal_start"), "thermal_end": meta.get("thermal_end"),
           "ac_power": [meta.get("ac_power"), meta.get("ac_power_end")], "duration_s": r(meta["end"] - meta["start"]),
           "baseline_headroom_mb": r(hb)}
    # ---- T1 ramp curve: per held level, the median headroom over that level's samples after the first 1 s
    curve = {}
    for s in ramp + hp:
        curve.setdefault(s["held_mb"], []).append(s)
    pts = []
    for held, xs in sorted(curve.items()):
        xs = xs[4:] or xs
        h = med(x["headroom_mb"] for x in xs)
        pts.append({"held_mb": held, "headroom_mb": r(h), "reduction_mb": r(hb - h),
                    "kernel_level_max": max(x["pressure"] for x in xs), "mslevel_med": med(x["mslevel"] for x in xs),
                    "comp_mb": r(med(x["comp_mb"] for x in xs)), "file_mb": r(med(x["file_mb"] for x in xs)),
                    "n": len(xs)})
    out["ramp_curve"] = pts
    out["band_entry"] = {"held_mb": meta.get("band_entry_held_mb"), "headroom_mb": r(meta.get("band_entry_headroom_mb")),
                         "ramp_s": r(meta.get("ramp_s"), 1)}
    # ---- T2 stability
    if hp:
        held_p = st.mean(s["held_mb"] for s in hp)
        h_p = med(s["headroom_mb"] for s in hp)
        t0 = hp[0]["el"]
        first = med(s["headroom_mb"] for s in hp if s["el"] - t0 <= 15)
        last = med(s["headroom_mb"] for s in hp if s["el"] - t0 >= hp[-1]["el"] - t0 - 15)
        out["passive"] = {"held_mean_mb": r(held_p), "headroom_med_mb": r(h_p), "first15_mb": r(first),
                          "last15_mb": r(last), "drift_mb": r(last - first),
                          "displacement_ratio": r((hb - h_p) / held_p, 3) if held_p else None,
                          "headroom_min_mb": r(min(s["headroom_mb"] for s in hp))}
    if hm:
        sec = second_medians(hm)
        out["maintained"] = {"headroom_med_mb": r(med(sec)), "in_band_frac": r(sum(BAND_LO <= x <= BAND_HI for x in sec)
                                                                               / len(sec), 3),
                             "headroom_min_mb": r(min(s["headroom_mb"] for s in hm)),
                             "held_min_mb": min(s["held_mb"] for s in hm), "held_max_mb": max(s["held_mb"] for s in hm),
                             "corrections": meta.get("maint_corrections")}
    # ---- T3 reclamation / compression: baseline vs passive hold medians, counter rates
    def rate(xs, k):
        return (xs[-1][k] - xs[0][k]) / max(1e-9, xs[-1]["t"] - xs[0]["t"]) if len(xs) > 1 else None
    if hp:
        out["reclaim"] = {k: r(med(s[k] for s in hp) - med(s[k] for s in base)) for k in
                          ("anon_mb", "comp_mb", "comp_stored_mb", "file_mb", "purg_mb", "free_mb", "wired_mb",
                           "available_mb")}
        out["reclaim"].update({
            "mslevel_base": med(s["mslevel"] for s in base), "mslevel_hold": med(s["mslevel"] for s in hp),
            "compressions_per_s_base": r(rate(base, "compressions")), "compressions_per_s_ramp": r(rate(ramp, "compressions")),
            "compressions_per_s_hold": r(rate(hp, "compressions")),
            "pageouts_trial": S[-1]["pageouts"] - S[0]["pageouts"],
            "pageins_trial": S[-1]["pageins"] - S[0]["pageins"]})
    # ---- T4 swap
    sw0 = S[0]["swap_used_mb"]
    out["swap"] = {"start_mb": r(sw0), "max_growth_mb": r(max(s["swap_used_mb"] for s in S) - sw0, 1),
                   "end_growth_mb": r(S[-1]["swap_used_mb"] - sw0, 1),
                   "swapouts": S[-1]["swapouts"] - S[0]["swapouts"], "swapins": S[-1]["swapins"] - S[0]["swapins"],
                   "swap_total_mb": [r(S[0]["swap_total_mb"]), r(S[-1]["swap_total_mb"])]}
    # ---- T5 release
    rel_ev = [e for e in E if e.get("event") == "phase" and e["phase"] == "release"]
    if rel and rel_ev and hb:
        tr = rel_ev[0]["t"]
        rec = next((s["t"] - tr for s in rel if s["t"] >= tr and s["headroom_mb"] >= hb - 512), None)
        out["release"] = {"recover_to_base_minus_512_s": r(rec, 2),
                          "headroom_30s_mb": r(med(s["headroom_mb"] for s in rel if 25 <= s["t"] - tr <= 35)),
                          "headroom_end_mb": r(med(s["headroom_mb"] for s in rel[-20:])),
                          "kernel_level_max": max(s["pressure"] for s in rel)}
    # ---- co-tenant (stressor) and LLM memory
    out["stressor_mem"] = {"fp_med_hold_mb": r(med(s.get("stressor_fp_mb") for s in hp)),
                           "rss_med_hold_mb": r(med(s.get("stressor_rss_mb") for s in hp)),
                           "touch_ms_max": next((e.get("touch_ms_max") for e in E if e.get("event") == "exit"), None)}
    if meta["llm"]:
        out["llm_mem"] = {p: {"fp_med_mb": r(med(s.get("llm_fp_mb") for s in ph(p))),
                              "rss_med_mb": r(med(s.get("llm_rss_mb") for s in ph(p)))}
                          for p in ("warmup", "baseline", "ramp", "hold_passive", "hold_maint", "release")}
        lat = {}
        for p in ("warmup", "baseline", "ramp", "hold_passive", "hold_maint", "release"):
            xs = [q for q in Q if q["phase"] == p]
            ok = [q for q in xs if q.get("ok")]
            lat[p] = {"n": len(xs), "ok": len(ok), "ttft_med_s": r(med(q.get("ttft_s") for q in ok), 2),
                      "e2e_med_s": r(med(q["e2e_s"] for q in ok), 2), "e2e_p90_s": r(pct([q["e2e_s"] for q in ok], .9), 2),
                      "prompt_tokens": sorted({q.get("prompt_tokens") for q in ok} - {None})[:1] + sorted(
                          {q.get("prompt_tokens") for q in ok} - {None})[-1:]}
        out["llm_latency"] = lat
        out["llm_requests"] = {"n": len(Q), "ok": sum(1 for q in Q if q.get("ok")),
                               "errors": [q.get("error") for q in Q if not q.get("ok")][:5]}
    # ---- safety
    out["safety"] = {"headroom_min_mb": r(min(s["headroom_mb"] for s in S)),
                     "headroom_min_phase": min(S, key=lambda s: s["headroom_mb"])["phase"],
                     "samples_below_guard": sum(s["headroom_mb"] < GUARD for s in S),
                     "kernel_level_max": max(s["pressure"] for s in S),
                     "samples_kernel_ge2": sum(s["pressure"] >= 2 for s in S),
                     "mslevel_min": min(s["mslevel"] for s in S if s["mslevel"] is not None),
                     "l2_events": [e for e in E if e.get("event") in ("safety_release", "released")],
                     "l3_kills": [w for w in W if w.get("event") == "watchdog_kill"],
                     "l1_drop_events": sum(1 for e in E if e.get("why") == "L1 soft floor"),
                     "abort": meta.get("abort")}
    return out, S, Q


def criteria(T):
    q = [t for t in T if t["llm"]]
    n = [t for t in T if not t["llm"]]
    c = {}

    def all_(xs, f):
        return bool(xs) and all(f(t) for t in xs)
    c["C1_increase"] = all_(q, lambda t: t["ramp_end"] == "band") and len(q) == 3
    c["C2_displacement_Q"] = all_(q, lambda t: (t.get("passive", {}).get("displacement_ratio") or 0) >= 0.80)
    c["C2_displacement_N"] = all_(n, lambda t: (t.get("passive", {}).get("displacement_ratio") or 0) >= 0.80)
    c["C3_passive_stability"] = all_(q, lambda t: abs(t.get("passive", {}).get("drift_mb", 1e9)) <= 256)
    c["C4_maintained"] = all_(q, lambda t: t.get("maintained", {}).get("in_band_frac", 0) >= 0.90)
    c["C5_swap"] = all_(T, lambda t: t["swap"]["max_growth_mb"] <= 128)
    c["C6_release"] = all_(T, lambda t: (t.get("release", {}).get("recover_to_base_minus_512_s") is not None
                                         and t["release"]["recover_to_base_minus_512_s"] <= 30))
    meds = [t["maintained"]["headroom_med_mb"] for t in q if "maintained" in t]
    c["C7_reproducibility"] = len(meds) == 3 and max(meds) - min(meds) <= 384
    c["C8_safety"] = all_(T, lambda t: not t["safety"]["l2_events"] and not t["safety"]["l3_kills"]
                          and t["safety"]["samples_below_guard"] == 0 and t["safety"]["samples_kernel_ge2"] == 0
                          and not t["abort"])
    c["C9_llm_functional"] = all_(q, lambda t: t["llm_requests"]["ok"] == t["llm_requests"]["n"])
    hard = ["C1_increase", "C5_swap", "C6_release", "C8_safety", "C9_llm_functional"]
    soft = ["C2_displacement_Q", "C3_passive_stability", "C4_maintained", "C7_reproducibility"]
    if all(c[k] for k in hard + soft):
        dec = "GO"
    elif all(c[k] for k in hard):
        dec = "CONDITIONAL GO"
    else:
        dec = "NO-GO"
    return c, dec


def figures(T, data):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    C1, C2, GRID, INK, INK2, CRIT = "#257de0", "#f47230", "#e6e6e6", "#191919", "#666666", "#dc3c3d"
    plt.rcParams.update({"font.size": 9, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                         "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False})
    # Fig A: allocated vs measured headroom reduction (ramp + passive levels)
    fig, ax = plt.subplots(figsize=(5.2, 3.6))
    mx = max([p["held_mb"] for t in T for p in t["ramp_curve"]] + [1024])
    ax.plot([0, mx], [0, mx], color=INK2, lw=1, ls="--", label="reduction = allocation")
    ax.fill_between([0, mx], [0, 0.38 * mx], [0, 0.66 * mx], color=GRID, lw=0)
    ax.text(mx * 0.98, 0.5 * mx, "R2 co-tenant:\n0.38–0.66 MiB per MiB", ha="right", va="center", color=INK2, fontsize=8)
    for cond, col, lab in ((False, C1, "no LLM (N1–N3)"), (True, C2, "Qwen serving (Q1–Q3)")):
        xs = [(p["held_mb"], p["reduction_mb"]) for t in T if t["llm"] == cond for p in t["ramp_curve"]]
        if xs:
            ax.plot(*zip(*xs), "o", ms=4.5, color=col, mec="white", mew=0.8, label=lab, ls="none")
    ax.set_xlabel("MiB held by the stressor")
    ax.set_ylabel("measured headroom reduction (MiB)")
    ax.grid(color=GRID, lw=0.6); ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="upper left")
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "fig_alloc_vs_headroom.png"), dpi=200); plt.close(fig)
    # Fig B: headroom over time, small multiples
    fig, axs = plt.subplots(2, 3, figsize=(9.5, 5.0), sharey=True)
    for i, t in enumerate(T[:6]):
        ax = axs[int(t["llm"])][[x["tag"] for x in T if x["llm"] == t["llm"]].index(t["tag"])]
        S = data[t["tag"]][0]
        el = [s["el"] for s in S]
        ax.axhspan(BAND_LO, BAND_HI, color=GRID, lw=0)
        ax.axhline(GUARD, color=CRIT, lw=1, ls="--")
        ax.plot(el, [s["headroom_mb"] / 1024 * 1024 for s in S], color=C2 if t["llm"] else C1, lw=1.2)
        for p in ("ramp", "hold_passive", "hold_maint", "release"):
            xs = [s["el"] for s in S if s["phase"] == p]
            if xs:
                ax.axvline(xs[0], color=INK2, lw=0.6, ls=":")
        ax.set_title(t["tag"], fontsize=9, color=INK, loc="left")
        ax.grid(axis="y", color=GRID, lw=0.6); ax.set_axisbelow(True)
        if i % 3 == 0 or ax in (axs[0][0], axs[1][0]):
            ax.set_ylabel("headroom (MiB)")
        ax.set_xlabel("seconds into trial")
    fig.text(0.01, 0.003, "Top: no LLM (N1–N3). Bottom: Qwen serving (Q1–Q3; 0–90 s = warm-up + baseline).\n"
             "Grey band: target 4,864–5,632 MiB; red dashed: 4,096 MiB guard; dotted: ramp / passive hold / "
             "maintained hold / release starts.", fontsize=7, color=INK2)
    fig.tight_layout(rect=(0, 0.05, 1, 1)); fig.savefig(os.path.join(OUT, "fig_headroom_timeseries.png"), dpi=200); plt.close(fig)
    # Fig C: LLM footprint over time (Q trials)
    q = [t for t in T if t["llm"]]
    if q:
        fig, ax = plt.subplots(figsize=(5.2, 3.2))
        shades = ["#f47230", "#c45a24", "#8f4019"]
        for t, col in zip(q, shades):
            S = data[t["tag"]][0]
            ax.plot([s["el"] for s in S], [s.get("llm_fp_mb") for s in S], color=col, lw=1.2, label=t["tag"])
        ax.set_xlabel("seconds into trial (warm-up starts at 0)")
        ax.set_ylabel("LM Studio worker footprint (MiB)")
        ax.grid(color=GRID, lw=0.6); ax.set_axisbelow(True); ax.legend(frameon=False)
        fig.tight_layout(); fig.savefig(os.path.join(OUT, "fig_llm_footprint.png"), dpi=200); plt.close(fig)


def main():
    tags = sorted(t for t in os.listdir(OUT) if os.path.isfile(os.path.join(OUT, t, "meta.json")))
    data = {t: trial(t) for t in tags}
    T = [data[t][0] for t in tags]
    data = {t: (data[t][1], data[t][2]) for t in tags}
    c, dec = criteria(T)
    res = {"trials": T, "criteria": c, "decision": dec,
           "note": "decision rule: protocol section 6; N trials are descriptive except C2_N, C5, C6, C8"}
    with open(os.path.join(OUT, "analysis.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    figures(T, data)
    print(json.dumps({"decision": dec, "criteria": c}, indent=1))


if __name__ == "__main__":
    main()
