"""Analysis of the thermal soak (decision rules: docs/P4A_THERMAL_PROTOCOL.md sections 4-5).

  python experiments/p4a/analyze_thermal.py run|smoke
"""
from __future__ import annotations

import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyze as A  # noqa: E402

ROOT = A.ROOT
OUTS = {"run": "thermal", "smoke": "thermal_smoke"}
COL = {"A": "#2a6fdb", "B": "#e07a1f"}
NB, SEED, THR = 5000, 1, 0.05


# ------------------------------------------------------------------ pure estimators (unit-tested)
def decide(est, ci, kind):
    """kind 'increase': present if est >= 1+THR and ci[0] > 1. 'decrease': present if est <= 1-THR and ci[1] < 1.
    Absent if the CI lies inside [1-THR, 1+THR]. Otherwise inconclusive."""
    if est is None or ci is None:
        return "insufficient data"
    if kind == "increase" and est >= 1 + THR and ci[0] > 1:
        return "present"
    if kind == "decrease" and est <= 1 - THR and ci[1] < 1:
        return "present"
    if ci[0] >= 1 - THR and ci[1] <= 1 + THR:
        return "absent"
    return "inconclusive"


def ols(X, y):
    beta, *_ = np.linalg.lstsq(np.asarray(X, float), np.asarray(y, float), rcond=None)
    res = np.asarray(y) - np.asarray(X) @ beta
    syy = float(((np.asarray(y) - np.mean(y)) ** 2).sum())
    return beta, (1 - float(res @ res) / syy) if syy else None, float(np.std(res))


def design(rows, time_key):
    X = [[1.0, 1.0 if r["cond"] == "B" else 0.0, r[time_key] / 60.0] for r in rows]
    y = [math.log(r["pk"]) for r in rows]
    return X, y


def cluster_boot(rows, fn, seed=SEED, nb=NB, strata=None):
    """Percentile CI of fn(rows) resampling blocks (clusters) with replacement; optionally within strata."""
    by = defaultdict(list)
    for r in rows:
        by[r["block"]].append(r)
    groups = defaultdict(list)
    for b, rr in by.items():
        groups[strata(rr[0]) if strata else 0].append(b)
    rng = random.Random(seed)
    vals = []
    for _ in range(nb):
        samp = []
        for bl in groups.values():
            for _ in bl:
                samp += by[rng.choice(bl)]
        try:
            v = fn(samp)
        except (ValueError, ZeroDivisionError, np.linalg.LinAlgError):
            continue
        if v is not None:
            vals.append(v)
    if len(vals) < nb * 0.9:
        return None
    vals.sort()
    return [vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]]


def boot_block_values(vals: dict, stat, strata=False, seed=SEED, nb=NB):
    """vals: {block: (cond, x)}. Percentile CI of stat(list of (cond, x)) resampling blocks (stratified by condition)."""
    items = list(vals.values())
    groups = defaultdict(list)
    for it in items:
        groups[it[0] if strata else 0].append(it)
    if any(len(g) < 2 for g in groups.values()):
        return None
    rng = random.Random(seed)
    bs = []
    for _ in range(nb):
        samp = [rng.choice(g) for g in groups.values() for _ in g]
        v = stat(samp)
        if v is not None:
            bs.append(v)
    if len(bs) < nb * 0.9:
        return None
    bs.sort()
    return [bs[int(0.025 * len(bs))], bs[int(0.975 * len(bs)) - 1]]


def G_stat(items):
    a = [x for c, x in items if c == "A"]; b = [x for c, x in items if c == "B"]
    return math.exp(sum(b) / len(b) - sum(a) / len(a)) if a and b else None


def F_stat(items):
    return math.exp(sum(x for _, x in items) / len(items)) if items else None


def m1(rows, time_key="elapsed_s"):
    """Returns (D1 = exp(30 b_t), D2 = exp(b_B)) from y = a + b_B B + b_t t_min."""
    X, y = design(rows, time_key)
    beta, r2, sd = ols(X, y)
    return math.exp(30 * beta[2]), math.exp(beta[1]), r2, sd


def recovery(probes):
    """Per block k>0: log(pos-2 probe of k / last probe of k-1). Returns {block: (cond, log r)}."""
    by = defaultdict(dict)
    for r in probes:
        by[r["block"]][r["pos"]] = r
    out = {}
    blocks = sorted(by)
    for i, b in enumerate(blocks[1:], start=1):
        prev = by[blocks[i - 1]]
        if 2 in by[b] and prev and b - 1 == blocks[i - 1]:
            last = prev[max(prev)]
            out[b] = (by[b][2]["cond"], math.log(by[b][2]["pk"] / last["pk"]))
    return out


def recovery_G(rows):
    rec = recovery(rows)
    a = [x for c, x in rec.values() if c == "A"]
    b = [x for c, x in rec.values() if c == "B"]
    if not a or not b:
        return None
    return math.exp(sum(b) / len(b) - sum(a) / len(a))


def first_of_block(probes):
    """Per block: log(first probe / geometric mean of positions 2..n). Returns {block: (cond, log f)}."""
    by = defaultdict(dict)
    for r in probes:
        by[r["block"]][r["pos"]] = r
    out = {}
    for b, d in by.items():
        rest = [math.log(r["pk"]) for p, r in d.items() if p >= 2]
        if 1 in d and rest:
            out[b] = (d[1]["cond"], math.log(d[1]["pk"]) - sum(rest) / len(rest))
    return out


def first_F(rows, cond=None):
    f = [x for c, x in first_of_block(rows).values() if cond is None or c == cond]
    return math.exp(sum(f) / len(f)) if f else None


# ------------------------------------------------------------------ analysis
def load(tag):
    name = OUTS[tag]
    d = ROOT / "results" / "p4a" / name
    rows = sorted(A.jl(d / f"annotated_{name}.jsonl"), key=lambda r: r["wall_start"])
    S = [s for s in A.jl(d / f"samples_{name}.jsonl") if "pressure" in s]
    phases = A.jl(d / "phases.jsonl")
    return name, d, rows, S, phases


def enrich(rows, S, d, name, t_min=None):
    from adaptive_memory.runtime import lms_cache_log as LCL
    from adaptive_memory.runtime import observability as O
    from adaptive_memory.runtime.cache_state import RecordLRUEstimator
    est = RecordLRUEstimator(budget_mib=A.P2G["estimator"]["budget_mib"])
    for r in rows:                                   # P2-G replay over all requests, in order
        if r.get("ck"):
            r["p2g_pred"] = est.predict_keys(r["ck"]); est.observe_keys(r["ck"])
    al = json.loads((d / f"alignment_{name}.json").read_text()) if (d / f"alignment_{name}.json").exists() else {}
    files = [LCL.LOG_DIR / f[:7] / f for f in al.get("files", [])]
    off = (al.get("offset_h") or 0) * 3600
    cu = sorted(O.read_cache_usage(files), key=lambda u: u["log_ts"]) if files else []
    if t_min is not None:                            # the counter is per model process: ignore lines from before this run
        cu = [u for u in cu if u["log_ts"] >= t_min + off]
    j = 0
    si = 0
    for r in rows:
        while j + 1 < len(cu) and cu[j + 1]["log_ts"] <= r["wall_start"] + off:
            j += 1
        r["evicted_mib"] = cu[j]["lifetime_evicted_mib"] if cu and cu[j]["log_ts"] <= r["wall_start"] + off else None
        while si < len(S) and S[si]["t"] < r["wall_start"]:
            si += 1
        k, ss = si, []
        while k < len(S) and S[k]["t"] <= r["wall_end"] + 0.25:
            ss.append(S[k]); k += 1
        g = lambda key, f: f([s.get(key) for s in ss if s.get(key) is not None]) if ss else None
        r["w_thermal"] = g("thermal_state", lambda v: max(v) if v else None)
        r["w_display_asleep"] = any(s.get("display_asleep") is True for s in ss)
        r["w_avail_min"] = g("available_mb", lambda v: min(v) if v else None)
        r["w_swap"] = g("swap_used_mb", lambda v: max(v) if v else None)
        r["w_llm_fp"] = g("llm_footprint_mb", A.mean)
        r["w_gpu_util"] = g("gpu_device_util_pct", A.mean)
        r["w_gpu_alloc"] = g("gpu_alloc_mb", A.mean)
        r["w_gpu_in_use"] = g("gpu_in_use_mb", A.mean)
        r["w_pageins"] = (ss[-1]["pageins"] - ss[0]["pageins"]) if len(ss) > 1 else None
        unc = r.get("rt_uncached")
        if unc is None and r.get("prompt_tokens") is not None and r.get("rt_cached") is not None:
            unc = r["prompt_tokens"] - r["rt_cached"]
        r["uncached"] = unc
        r["pk"] = (r["ttft_probe_s"] / unc * 1000) if (r.get("kind") == "probe" and r.get("ttft_probe_s") and unc) else None
    return cu


def exclusions(rows):
    probes = [r for r in rows if r.get("kind") == "probe"]
    steps, cur = {}, probes
    steps["n_probes"] = len(cur)
    cur = [r for r in cur if not r.get("error") and not r.get("skipped")]; steps["after_errors"] = len(cur)
    cur = [r for r in cur if r.get("rt_cached") is not None and r.get("prompt_token_match")]; steps["after_alignment"] = len(cur)
    cached = [r for r in cur if r["rt_cached"] >= 256]
    cur = [r for r in cur if r["rt_cached"] < 256]; steps["after_cached_ge_256"] = len(cur)
    flagged = [r for r in cur if r["w_display_asleep"] or r.get("power_source") != "AC Power"]
    steps["display_or_power_flagged"] = len(flagged)
    valid = len(flagged) < 0.05 * max(1, len(probes))
    if valid:
        cur = [r for r in cur if r not in flagged]
    steps["primary_set"] = len(cur)
    steps["run_valid"] = valid
    steps["cached_probe_examples"] = [{"block": r["block"], "pos": r["pos"], "rt_cached": r["rt_cached"]} for r in cached[:5]]
    return cur, steps


def stream_ratio(rows, key):
    rr = [r for r in rows if r.get("kind") == "stream" and r.get(key) and not r.get("error") and r["pos"] >= 2]
    if len(rr) < 6:
        return None
    for r in rr:
        r["pk"] = r[key]                            # reuse the M1 machinery on the stream metric
    est = m1(rr)
    ci = cluster_boot(rr, lambda s: m1(s)[1])
    return {"n": len(rr), "B_vs_A_at_matched_elapsed": est[1], "ci95": ci, "per_30min": est[0]}


def analyze(tag):
    name, d, rows, S, phases = load(tag)
    run0 = next((p["t"] for p in phases if p["phase"] == "RUN"), None)
    cu = enrich(rows, S, d, name, run0)
    prim, steps = exclusions(rows)
    out = {"tag": name, "n_rows": len(rows), "exclusions": steps,
           "stopped": [p for p in phases if p["phase"] == "STOP"], "completed": any(p["phase"] == "RUN_OK" for p in phases),
           "cool_start": [p for p in phases if p["phase"] == "COOL"]}
    rest = [r for r in prim if r["pos"] >= 2]
    out["n_blocks"] = len({r["block"] for r in prim})

    # Q1 / Q2a
    if len(rest) >= 6 and len({r["cond"] for r in rest}) == 2:
        D1, D2, r2, sd = m1(rest)
        ci1 = cluster_boot(rest, lambda s: m1(s)[0])
        ci2 = cluster_boot(rest, lambda s: m1(s)[1])
        out["Q1_drift"] = {"D1_per_30min": D1, "ci95": ci1, "decision": decide(D1, ci1, "increase"), "n": len(rest)}
        out["Q2a_cooling_level"] = {"D2_B_vs_A": D2, "ci95": ci2, "decision": decide(D2, ci2, "decrease"), "n": len(rest)}
        out["M1_fit"] = {"r2": r2, "resid_sd": sd}
        # secondary: cumulative active time and both clocks
        Da, D2a, r2a, sda = m1(rest, "cum_active_s")
        Xb = [[1.0, 1.0 if r["cond"] == "B" else 0.0, r["elapsed_s"] / 60, r["cum_active_s"] / 60] for r in rest]
        bb, r2b, sdb = ols(Xb, [math.log(r["pk"]) for r in rest])
        out["secondary_clocks"] = {
            "elapsed": {"per_30min": D1, "B_vs_A": D2, "r2": r2, "resid_sd": sd},
            "cum_active": {"per_30min_active": Da, "B_vs_A": D2a, "r2": r2a, "resid_sd": sda},
            "both": {"per_30min_elapsed": math.exp(30 * bb[2]), "per_30min_active": math.exp(30 * bb[3]),
                     "B_vs_A": math.exp(bb[1]), "r2": r2b, "resid_sd": sdb}}
        X, y = design(rest, "elapsed_s")
        beta, *_ = ols(X, y)
        res = {id(r): yy - float(np.dot(x, beta)) for r, x, yy in zip(rest, X, y)}
        ev = [(r["evicted_mib"], res[id(r)]) for r in rest if r.get("evicted_mib") is not None]
        out["secondary_eviction"] = {"n": len(ev), "corr_resid_vs_lifetime_evicted":
                                     float(np.corrcoef(*zip(*ev))[0, 1]) if len(ev) > 3 else None}
    # Q2b
    G = recovery_G(prim)
    rec = recovery(prim)
    ciG = boot_block_values(rec, G_stat, strata=True) if G else None
    out["Q2b_gap_recovery"] = {"G_B_vs_A": G, "ci95": ciG, "decision": decide(G, ciG, "decrease"),
                               "recovery_gm_A": A.gm([math.exp(x) for c, x in rec.values() if c == "A"]),
                               "recovery_gm_B": A.gm([math.exp(x) for c, x in rec.values() if c == "B"]),
                               "n_A": sum(c == "A" for c, _ in rec.values()), "n_B": sum(c == "B" for c, _ in rec.values())}
    # Q3
    fob = first_of_block(prim)
    F = first_F(prim)
    ciF = boot_block_values(fob, F_stat) if F else None
    sub = lambda c: {b: v for b, v in fob.items() if v[0] == c}
    out["Q3_first_of_block"] = {"F_both": F, "ci95": ciF, "decision": decide(F, ciF, "increase"), "n_blocks": len(fob),
                                "F_A": first_F(prim, "A"), "ci95_A": boot_block_values(sub("A"), F_stat),
                                "F_B": first_F(prim, "B"), "ci95_B": boot_block_values(sub("B"), F_stat)}
    by_block_cond = {}
    for r in prim:
        by_block_cond[r["block"]] = r["cond"]
    switch = {b: (b > 0 and by_block_cond.get(b - 1) not in (None, c)) for b, c in by_block_cond.items()}
    out["Q3_first_of_block"]["F_switch_blocks"] = A.gm([math.exp(x) for b, (c, x) in fob.items() if switch[b]])
    out["Q3_first_of_block"]["F_same_cond_blocks"] = A.gm([math.exp(x) for b, (c, x) in fob.items() if not switch[b]])
    out["Q3_first_of_block"]["F_by_segment"] = {s: A.gm([math.exp(x) for b, (c, x) in fob.items()
                                                         if next(r["seg"] for r in prim if r["block"] == b) == s])
                                                for s in sorted({r["seg"] for r in prim})}

    # secondary: thermal state, streams, resources, cache
    th = defaultdict(list)
    for r in rest:
        th[r["w_thermal"]].append(r["pk"])
    out["by_thermal_state"] = {str(k): {"n": len(v), "gm_pk": A.gm(v)} for k, v in sorted(th.items(), key=lambda kv: str(kv[0]))}
    trans, prev = [], None
    t0 = rows[0]["wall_start"] if rows else 0
    for s in S:
        if s.get("thermal_state") != prev:
            trans.append({"min_since_first_request": (s["t"] - t0) / 60, "state": s.get("thermal_state")}); prev = s.get("thermal_state")
    out["thermal_transitions"] = trans
    out["streams"] = {k: stream_ratio(rows, k) for k in ("ttft_stream_s", "e2e_s", "tpot_s")}
    out["by_condition"] = {c: {"n_probe": sum(r["cond"] == c for r in prim), "gm_pk": A.gm([r["pk"] for r in prim if r["cond"] == c]),
                               "gpu_util_mean": A.mean([r["w_gpu_util"] for r in prim if r["cond"] == c]),
                               "llm_fp_mean": A.mean([r["w_llm_fp"] for r in prim if r["cond"] == c]),
                               "gpu_alloc_mean": A.mean([r["w_gpu_alloc"] for r in prim if r["cond"] == c]),
                               "avail_min_p50": A.q([r["w_avail_min"] for r in prim if r["cond"] == c], 0.5),
                               "pageins_p50": A.q([r["w_pageins"] for r in prim if r["cond"] == c], 0.5)} for c in ("A", "B")}
    bins = defaultdict(list)
    for r in rest:
        bins[int(r["elapsed_s"] // 300) * 5].append(r)
    out["by_5min"] = {k: {"n": len(v), "gm_pk": A.gm([r["pk"] for r in v]), "conds": "".join(sorted({r["cond"] for r in v})),
                          "thermal_fair_frac": A.mean([(r["w_thermal"] or 0) >= 1 for r in v]),
                          "llm_fp_mean": A.mean([r["w_llm_fp"] for r in v]), "gpu_alloc_mean": A.mean([r["w_gpu_alloc"] for r in v]),
                          "avail_min_mean": A.mean([r["w_avail_min"] for r in v])} for k, v in sorted(bins.items())}
    req = [r for r in rows if r.get("rt_cached") is not None and r.get("p2g_pred") is not None and r.get("prompt_token_match")]
    out["cache"] = {"n_aligned": len(req), "rt_cached_max": max((r["rt_cached"] for r in req), default=None),
                    "n_rt_cached_gt0": sum(r["rt_cached"] > 0 for r in req),
                    "p2g_exact": (sum(r["p2g_pred"] == r["rt_cached"] for r in req) / len(req)) if req else None}
    win = [u for u in cu if rows and rows[0]["wall_start"] - 60 <= u["log_ts"] <= rows[-1]["wall_end"] + 60]
    if len(win) > 1:
        out["cache"]["disk_store"] = {"n_lines": len(win), "used_mib_max": max(u["used_mib"] for u in win), "cap_mib": win[-1]["cap_mib"],
                                      "evicted_mib_during": win[-1]["lifetime_evicted_mib"] - win[0]["lifetime_evicted_mib"],
                                      "minutes": (win[-1]["log_ts"] - win[0]["log_ts"]) / 60}
    out["validity"] = {"display_asleep_samples": sum(1 for s in S if s.get("display_asleep") is True), "n_samples": len(S),
                       "pressure_max": max((s["pressure"] for s in S), default=None),
                       "swap_growth_mb": (max(s["swap_used_mb"] for s in S) - S[0]["swap_used_mb"]) if S else None,
                       "power_sources": sorted({r.get("power_source") for r in rows if r.get("power_source")}),
                       "errors": sum(1 for r in rows if r.get("error")), "skipped": sum(1 for r in rows if r.get("skipped")),
                       "retries": sum(r.get("retries") or 0 for r in rows),
                       "bg_footprint_mb_mean": A.mean([s.get("bg_footprint_mb") for s in S]),
                       "bg_n_readable_mean": A.mean([s.get("bg_n_readable") for s in S])}
    idle = {}
    for nm in ("IDLE0", "IDLE1"):
        ss = A.in_spans(S, A.spans(phases, nm))
        idle[nm] = {"gpu_util_mean": A.mean([s.get("gpu_device_util_pct") for s in ss]),
                    "thermal_max": max((s.get("thermal_state") or 0 for s in ss), default=None), "n": len(ss)}
    out["idle_baseline"] = idle
    (d / "analysis.json").write_text(json.dumps(out, indent=1, default=str))
    figures(name, rows, prim, S, cu)
    return out


def figures(name, rows, prim, S, cu):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    if not prim:
        return
    t0 = rows[0]["wall_start"]
    figdir = ROOT / "reports" / "figures" / "p4a"
    figdir.mkdir(parents=True, exist_ok=True)
    lab = {"A": "A: continuous (10 s gaps)", "B": "B: 60 s cooling gaps"}

    def style(a):
        a.spines[["top", "right"]].set_visible(False); a.grid(axis="y", color="#e6e6e6", lw=0.8)

    # 1. time line
    fig, ax = plt.subplots(3, 1, figsize=(10, 7.5), sharex=True, gridspec_kw={"height_ratios": [2.2, 0.8, 1]})
    for c in ("A", "B"):
        for first in (False, True):
            p = [r for r in prim if r["cond"] == c and (r["pos"] == 1) == first]
            ax[0].scatter([(r["wall_start"] - t0) / 60 for r in p], [r["pk"] for r in p], s=22 if first else 14,
                          facecolors="white" if first else COL[c], edgecolors=COL[c], linewidths=1.0 if first else 0.6,
                          label=lab[c] + (", first of block" if first else ""))
    ax[0].set_ylabel("probe s per 1K uncached tokens"); ax[0].legend(frameon=False, fontsize=8, loc="upper left")
    tm = [(s["t"] - t0) / 60 for s in S]
    ax[1].step(tm, [s.get("thermal_state") if s.get("thermal_state") is not None else np.nan for s in S], where="post", color="#8a5cc2", lw=1.5)
    ax[1].set_yticks([0, 1, 2]); ax[1].set_yticklabels(["nominal", "fair", "serious"]); ax[1].set_ylabel("OS thermal")
    ax[2].plot(tm, [s.get("gpu_device_util_pct") for s in S], color="#2e9e6b", lw=0.8)
    ax[2].set_ylabel("GPU util (%)"); ax[2].set_xlabel("minutes since first request")
    for a in ax:
        style(a)
    fig.suptitle("Thermal soak: cold 4K-token prefill over time", x=0.01, ha="left", fontsize=11)
    fig.tight_layout(); fig.savefig(figdir / f"{name}_time.png", dpi=150); plt.close(fig)

    # 2. clocks, recovery, first-of-block, thermal state
    fig, ax = plt.subplots(2, 2, figsize=(10, 7.5))
    rest = [r for r in prim if r["pos"] >= 2]
    for c in ("A", "B"):
        p = [r for r in rest if r["cond"] == c]
        ax[0, 0].scatter([r["cum_active_s"] / 60 for r in p], [r["pk"] for r in p], s=12, color=COL[c], label=lab[c],
                         edgecolors="white", linewidths=0.5)
    ax[0, 0].set_xlabel("cumulative active inference (min)"); ax[0, 0].set_ylabel("probe s per 1K uncached tokens")
    ax[0, 0].legend(frameon=False, fontsize=8)
    rec = recovery(prim)
    for i, c in enumerate(("A", "B")):
        v = [math.exp(x) for cc, x in rec.values() if cc == c]
        ax[0, 1].scatter([i + (k % 5 - 2) * 0.04 for k in range(len(v))], v, s=16, color=COL[c])
        if v:
            ax[0, 1].hlines(A.gm(v), i - 0.25, i + 0.25, color="#333333", lw=1.5)
    ax[0, 1].axhline(1, color="#999999", lw=0.8, ls="--")
    ax[0, 1].set_xticks([0, 1]); ax[0, 1].set_xticklabels(["after 10 s gap (A)", "after 60 s gap (B)"])
    ax[0, 1].set_ylabel("2nd probe of block / last probe of previous")
    fob = first_of_block(prim)
    for i, c in enumerate(("A", "B")):
        v = [math.exp(x) for cc, x in fob.values() if cc == c]
        ax[1, 0].scatter([i + (k % 5 - 2) * 0.04 for k in range(len(v))], v, s=16, color=COL[c])
        if v:
            ax[1, 0].hlines(A.gm(v), i - 0.25, i + 0.25, color="#333333", lw=1.5)
    ax[1, 0].axhline(1, color="#999999", lw=0.8, ls="--")
    ax[1, 0].set_xticks([0, 1]); ax[1, 0].set_xticklabels(["A (10 s gap)", "B (60 s gap)"])
    ax[1, 0].set_ylabel("first probe / rest of block")
    ths = sorted({r["w_thermal"] for r in rest if r["w_thermal"] is not None})
    for i, t in enumerate(ths):
        for c in ("A", "B"):
            v = [r["pk"] for r in rest if r["w_thermal"] == t and r["cond"] == c]
            ax[1, 1].scatter([i + (-0.12 if c == "A" else 0.12)] * len(v), v, s=10, color=COL[c], alpha=0.6)
    ax[1, 1].set_xticks(range(len(ths))); ax[1, 1].set_xticklabels([{0: "nominal", 1: "fair", 2: "serious"}.get(t, str(t)) for t in ths])
    ax[1, 1].set_xlabel("OS thermal state during request"); ax[1, 1].set_ylabel("probe s per 1K uncached tokens")
    for a in ax.flat:
        style(a)
    fig.tight_layout(); fig.savefig(figdir / f"{name}_axes.png", dpi=150); plt.close(fig)


if __name__ == "__main__":
    r = analyze(sys.argv[1])
    print(json.dumps({k: r.get(k) for k in ("exclusions", "completed", "stopped", "Q1_drift", "Q2a_cooling_level",
                                             "Q2b_gap_recovery", "Q3_first_of_block", "cache", "validity")}, indent=1, default=str))
