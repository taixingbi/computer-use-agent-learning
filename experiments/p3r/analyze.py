"""P3-R analysis (frozen with docs/P3R_PROTOCOL.md before the held-out run).

python experiments/p3r/analyze.py dev|heldout        -> results/p3r/analysis_<split>.json (+ figures for heldout)
python experiments/p3r/analyze.py fit                 -> results/p3r/frozen_resource_model.json (dev only)

R4 (workloads W1-W6 vs W0, paired by block x ordering x request index; cluster = block):
  * latency: geometric-mean ratio Wk/W0 of TTFT, E2E and TPOT with a block-cluster bootstrap 95% CI; sign-flip
    permutation test on block means of log ratios, Holm over the 6 workloads (per metric).
    "No practical effect" = ratio CI inside [0.95, 1.05].
  * cache residency: share of pairs with identical server-reported cached tokens; frozen P2-G record-LRU estimator
    exact-match per workload (replayed over the whole run from the model load).
  * ordering under pressure: trial time (sum of E2E) chron/rel per workload, geometric mean + CI; interaction
    (chron/rel under Wk) / (chron/rel under W0).
  * cost model: frozen P2-G model MAE per workload; dev-fitted (a) W0 scale, (b) scale + allocation term.
  * metric reliability: per metric, Spearman rho vs allocator footprint, best lag (0-5 s), SNR = |slope x high| / SD
    under W0. Reliable = |rho| >= 0.8, SNR >= 5, lag <= 2 s. Also a dispatch-time variant on idle samples only
    (no request in flight): reliable_idle = |rho_idle| >= 0.8 and SNR_idle >= 5 (SD from idle W0 samples).
  * recovery: after release (end of trials holding memory, cooldown window), time until available memory,
    compressed memory, swap and pressure return to the block's W0 baseline.
R3 (context): idle footprint vs loaded context; transient (peak - pre) and residual (post - pre) footprint vs prompt
length, cold vs cached; cache budget and cache-file size vs loaded context; TTFT vs prompt length.
"""
from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.runtime.cache_state import RecordLRUEstimator  # noqa: E402
from adaptive_memory.runtime.cost_model import CachedCostModel  # noqa: E402

OUT = ROOT / "results" / "p3r"
FIG = ROOT / "reports" / "figures" / "p3r"
WK = ["W1", "W2", "W3", "W4", "W5", "W6"]
EQ = (0.95, 1.05)
P2G = json.loads((ROOT / "results/p2g/frozen_model.json").read_text())
P2G_MODEL = CachedCostModel(device="p2g", features=tuple(P2G["cost_model"]["features"]),
                            coef=tuple(P2G["cost_model"]["coef"]), n_fit=0, fit_rmse_s=0)
METRICS = ["available_mb", "free_mb", "inactive_mb", "compressed_mb", "swap_used_mb", "pressure", "llm_footprint_mb",
           "llm_resident_mb", "file_backed_mb", "cpu_sys_pct"]
B = 5000


# ------------------------------------------------------------------ statistics
def holm(ps):
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    adj, run = [0.0] * len(ps), 0.0
    for r, i in enumerate(order):
        run = max(run, min(1.0, (len(ps) - r) * ps[i]))
        adj[i] = run
    return adj


def sign_flip_p(x):
    """Exact two-sided sign-flip permutation p-value for mean(x) = 0 (n <= 16)."""
    x = np.asarray(x, float)
    n = len(x)
    obs = abs(x.mean())
    signs = ((np.arange(2**n)[:, None] >> np.arange(n)) & 1) * 2 - 1
    return float(np.mean(np.abs((signs * x).mean(1)) >= obs - 1e-12))


def geo_ratio_ci(logr, blocks, B=B, seed=0):
    """Geometric-mean ratio and block-cluster bootstrap 95% CI."""
    logr, blocks = np.asarray(logr, float), np.asarray(blocks)
    ub = np.unique(blocks)
    idx = {b: np.where(blocks == b)[0] for b in ub}
    rng = np.random.default_rng(seed)
    bs = []
    for _ in range(B):
        pick = rng.choice(ub, len(ub))
        bs.append(np.concatenate([logr[idx[b]] for b in pick]).mean())
    return float(np.exp(logr.mean())), float(np.exp(np.quantile(bs, .025))), float(np.exp(np.quantile(bs, .975)))


def spearman(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    ok = ~(np.isnan(a) | np.isnan(b))
    a, b = a[ok], b[ok]
    if len(a) < 5 or a.std() == 0 or b.std() == 0:
        return None
    ra, rb = a.argsort().argsort().astype(float), b.argsort().argsort().astype(float)
    return float(np.corrcoef(ra, rb)[0, 1])


def recovery_time(t, v, t_event, target, direction):
    """Seconds after t_event until v first reaches target (direction 'up': v >= target; 'down': v <= target)."""
    t, v = np.asarray(t, float), np.asarray(v, float)
    m = t >= t_event
    for ti, vi in zip(t[m], v[m]):
        if (vi >= target) if direction == "up" else (vi <= target):
            return float(ti - t_event)
    return None


def q(x, p):
    x = [v for v in x if v is not None]
    return float(np.quantile(x, p)) if x else None


# ------------------------------------------------------------------ loading
def load_r4(split):
    d = OUT / f"r4_{split}"
    rows = [json.loads(l) for l in open(d / f"annotated_{split}.jsonl")]
    rows.sort(key=lambda r: r["wall_start"])
    samples = [json.loads(l) for l in open(d / f"samples_{split}.jsonl")]
    samples = [s for s in samples if "pressure" in s]
    trials = [json.loads(l) for l in open(d / f"trials_{split}.jsonl")]
    status = json.loads((d / "status.json").read_text())
    return rows, samples, trials, status


def pairs(rows, key="ttft_s"):
    by = {(r["block"], r["ordering"], r["workload"], r["i"]): r for r in rows}
    out = defaultdict(list)
    for (b, o, w, i), r in by.items():
        if w == "W0":
            continue
        z = by.get((b, o, "W0", i))
        if z is not None:
            out[w].append((z, r))
    return out


# ------------------------------------------------------------------ R4
def analyze_r4(split, frozen_resource=None):
    rows, samples, trials, status = load_r4(split)
    res = {"split": split, "n_rows": len(rows), "errors": sum(bool(r.get("error")) for r in rows),
           "prompt_token_mismatch": sum(not r.get("prompt_token_match") for r in rows),
           "unaligned": sum(r.get("rt_cached") is None for r in rows),
           "power_rows": dict(sorted(defaultdict(int, {k: sum(r.get("power_source") == k for r in rows)
                                                        for k in {r.get("power_source") for r in rows}}).items())),
           "battery_min_pct": min((r.get("battery_pct") or 100) for r in rows),
           "low_power_rows": sum(bool(r.get("low_power_mode")) for r in rows),
           "n_trials": len(trials), "alloc_safety_events": [t for t in trials if t["alloc_safety"]],
           "alloc_nonzero_exit": [t for t in trials if t["alloc_rc"] not in (0, None)],
           "status_events": [e for e in status["events"] if e.get("event") not in ("sampler_overhead",)],
           "pressure_rows": {str(k): sum((r["res"].get("pressure_max") == k) for r in rows) for k in (1, 2, 4)},
           "swap_used_mb_range": [min(s["swap_used_mb"] for s in samples), max(s["swap_used_mb"] for s in samples)],
           "available_mb_min": min(s["available_mb"] for s in samples)}
    # ---- dose actually applied
    dose = defaultdict(list)
    for r in rows:
        dose[r["workload"]].append(max(r.get("alloc_fp_before_mb") or 0, r.get("alloc_fp_after_mb") or 0) - 76)
    res["alloc_held_mb_by_workload"] = {w: {"mean": float(np.mean(v)), "max": float(np.max(v))} for w, v in sorted(dose.items())}

    # ---- latency vs W0
    P = pairs(rows)
    lat = {}
    for metric in ("ttft_s", "e2e_s", "tpot_s"):
        M, ps = {}, []
        for w in WK:
            pr = [(z, r) for z, r in P.get(w, []) if z.get(metric) and r.get(metric)]
            if not pr:
                continue
            lr = np.array([math.log(r[metric] / z[metric]) for z, r in pr])
            bl = np.array([r["block"] for _, r in pr])
            gm, lo, hi = geo_ratio_ci(lr, bl)
            bm = [lr[bl == b].mean() for b in np.unique(bl)]
            p = sign_flip_p(bm)
            ps.append(p)
            cls = {}
            for c, f in (("cold", lambda z: (z["rt_cached"] or 0) < 256),
                         ("warm", lambda z: (z["rt_cached"] or 0) >= 0.5 * z["prompt_tokens"])):
                sel = [k for k, (z, _) in enumerate(pr) if f(z)]
                if len(sel) >= 4:
                    cls[c] = dict(zip(("ratio", "lo", "hi"), geo_ratio_ci(lr[sel], bl[sel])), n=len(sel))
            M[w] = {"n_pairs": len(pr), "ratio": gm, "ci95": [lo, hi], "p_signflip": p,
                    "equivalent_5pct": bool(EQ[0] <= lo and hi <= EQ[1]),
                    "mean_diff_s": float(np.mean([r[metric] - z[metric] for z, r in pr])), "by_class": cls}
        for w, ph in zip([w for w in WK if w in M], holm(ps)):
            M[w]["p_holm"] = ph
        lat[metric] = M
    # W5 split: before vs after release; W3 before vs after the sudden allocation
    seg = {}
    for w in ("W3", "W5"):
        for part, f in (("i<6", lambda i: i < 6), ("i>=6", lambda i: i >= 6), ("i==6", lambda i: i == 6)):
            pr = [(z, r) for z, r in P.get(w, []) if f(r["i"])]
            if pr:
                lr = np.array([math.log(r["ttft_s"] / z["ttft_s"]) for z, r in pr])
                seg[f"{w}:{part}"] = dict(zip(("ratio", "lo", "hi"), geo_ratio_ci(lr, [r["block"] for _, r in pr])), n=len(pr))
    lat["ttft_segments"] = seg
    res["latency_vs_W0"] = lat

    # ---- cache residency and the frozen P2-G estimator
    est = RecordLRUEstimator(budget_mib=P2G["estimator"]["budget_mib"])
    ok = defaultdict(lambda: [0, 0])
    for r in rows:
        p = est.predict_keys(r["ck"])
        est.observe_keys(r["ck"])
        r["_pred"] = p
        if r["prompt_token_match"] and r.get("rt_cached") is not None:
            for k in (r["workload"], f"{r['workload']}:{r['ordering']}", "all"):
                ok[k][0] += p == r["rt_cached"]; ok[k][1] += 1
    res["estimator_exact"] = {k: {"exact": v[0] / v[1], "n": v[1]} for k, v in sorted(ok.items())}
    same = {}
    for w in WK:
        pr = [(z, r) for z, r in P.get(w, []) if z.get("rt_cached") is not None and r.get("rt_cached") is not None]
        same[w] = {"n": len(pr), "identical_cached": float(np.mean([z["rt_cached"] == r["rt_cached"] for z, r in pr])) if pr else None,
                   "mean_cached_diff": float(np.mean([r["rt_cached"] - z["rt_cached"] for z, r in pr])) if pr else None}
    res["residency_vs_W0"] = same
    res["cached_fraction_by_cond"] = {f"{w}:{o}": float(np.mean([(r["rt_cached"] or 0) / r["prompt_tokens"] for r in rows
                                                                 if r["workload"] == w and r["ordering"] == o]))
                                      for w in ["W0"] + WK for o in ("chron", "rel")}
    res["cache_file_mb_max"] = max((r.get("cache_file_mb") or 0) for r in rows)
    res["llm_disk_read_mb"] = {w: float(np.sum([r["res"].get("llm_disk_read_mb_d", 0) for r in rows if r["workload"] == w]))
                               for w in ["W0"] + WK}

    # ---- ordering effect under each workload (trial time)
    tt = defaultdict(float)
    for r in rows:
        tt[(r["block"], r["workload"], r["ordering"])] += r["e2e_s"] or 0
    ordr = {}
    base = {}
    for w in ["W0"] + WK:
        bl = sorted({b for (b, ww, o) in tt if ww == w})
        lr = [math.log(tt[(b, w, "chron")] / tt[(b, w, "rel")]) for b in bl if (b, w, "chron") in tt and (b, w, "rel") in tt]
        if not lr:
            continue
        gm, lo, hi = geo_ratio_ci(lr, list(range(len(lr))))
        ordr[w] = {"n_blocks": len(lr), "chron_over_rel": gm, "ci95": [lo, hi],
                   "chron_s": float(np.mean([tt[(b, w, "chron")] for b in bl])), "rel_s": float(np.mean([tt[(b, w, "rel")] for b in bl])),
                   "effective": bool(hi < 1.0)}
        base[w] = dict(zip(bl, lr))
    for w in WK:
        if w in base:
            d = [base[w][b] - base["W0"][b] for b in base[w] if b in base["W0"]]
            gm, lo, hi = geo_ratio_ci(d, list(range(len(d))))
            ordr[w]["interaction_vs_W0"] = {"ratio": gm, "ci95": [lo, hi]}
    res["ordering_under_pressure"] = ordr
    res["ordering_effective_under_all"] = all(v["effective"] for v in ordr.values())

    # ---- cost model
    Pt = np.array([r["prompt_tokens"] for r in rows], float)
    Ct = np.array([r["rt_cached"] or 0 for r in rows], float)
    y = np.array([r["ttft_s"] for r in rows], float)
    pred = P2G_MODEL.predict_many(Pt, Ct)
    alloc_gb = np.array([max(r.get("alloc_fp_before_mb") or 0, r.get("alloc_fp_after_mb") or 0) / 1024 for r in rows])
    cm = {"p2g_frozen": {}}
    for w in ["W0"] + WK + ["all"]:
        m = np.array([(w == "all") or r["workload"] == w for r in rows])
        cm["p2g_frozen"][w] = {"mae_s": float(np.mean(np.abs(pred[m] - y[m]))), "bias_s": float(np.mean(pred[m] - y[m])), "n": int(m.sum())}
    # dev-fitted refinements (fit on dev only; evaluated as frozen on held-out)
    def fit(rows_mask):
        w0 = np.array([r["workload"] == "W0" for r in rows]) & rows_mask
        kappa = float(np.sum(pred[w0] * y[w0]) / np.sum(pred[w0] ** 2))
        X = np.c_[kappa * pred, kappa * pred * alloc_gb]
        coef, *_ = np.linalg.lstsq(X[rows_mask], y[rows_mask], rcond=None)
        return {"kappa": kappa, "scale": float(coef[0]), "gamma_per_gb": float(coef[1] / coef[0])}
    allm = np.ones(len(rows), bool)
    cm["dev_fit_here"] = fit(allm) if split == "dev" else None
    fr = frozen_resource or cm["dev_fit_here"]
    if fr:
        pa = fr["kappa"] * pred
        pb = fr["kappa"] * fr["scale"] * pred * (1 + fr["gamma_per_gb"] * alloc_gb)
        ea, eb = np.abs(pa - y), np.abs(pb - y)
        bl = np.array([r["block"] for r in rows])
        d = eb - ea
        ub = np.unique(bl)
        rng = np.random.default_rng(1)
        bs = [np.concatenate([d[bl == b] for b in rng.choice(ub, len(ub))]).mean() for _ in range(B)]
        cm["scaled"] = {"mae_s": float(ea.mean())}
        cm["scaled_plus_alloc"] = {"mae_s": float(eb.mean()), "mae_diff_vs_scaled": float(d.mean()),
                                   "ci95": [float(np.quantile(bs, .025)), float(np.quantile(bs, .975))]}
        cm["frozen_params_used"] = fr
    # residual association with resource readings
    resid = y / np.maximum(pred, 1e-3)
    cm["spearman_ratio_vs"] = {"alloc_gb": spearman(resid, alloc_gb),
                               "available_mb_min": spearman(resid, [r["res"].get("available_mb_min") or np.nan for r in rows]),
                               "pressure_max": spearman(resid, [r["res"].get("pressure_max") or np.nan for r in rows]),
                               "swapins_d": spearman(resid, [r["res"].get("swapins_d") or 0 for r in rows])}
    res["cost_model"] = cm

    # ---- metric reliability (sample level)
    S = samples
    alloc = np.array([s.get("alloc_footprint_mb") or 0.0 for s in S])
    alloc = np.where(alloc > 0, alloc - 76, 0)          # allocator process baseline ~76 MiB (template)
    tS = np.array([s["t"] for s in S])
    w0 = np.array([str(s.get("trial") or "").split(":")[1:2] == ["W0"] for s in S])
    idle = np.array([s.get("inflight", 0) == 0 for s in S])
    rel = {}
    H = 2048.0
    for mname in METRICS:
        v = np.array([s.get(mname) if s.get(mname) is not None else np.nan for s in S], float)
        rho_all, rho_idle = spearman(v, alloc), spearman(v[idle], alloc[idle])
        ok_ = ~np.isnan(v)
        slope = float(np.polyfit(alloc[ok_], v[ok_], 1)[0]) if ok_.sum() > 10 else None
        sd0 = float(np.nanstd(v[w0])) if w0.sum() > 10 else None
        snr = abs(slope * H) / sd0 if (slope is not None and sd0) else None
        # dispatch-time variant: idle samples only (no request in flight), i.e. what a controller reads before dispatch
        sd0i = float(np.nanstd(v[w0 & idle])) if (w0 & idle).sum() > 10 else None
        snr_i = abs(slope * H) / sd0i if (slope is not None and sd0i) else None
        # best lag: shift metric forward by k samples (0.25 s each), maximise |rho| up to 5 s
        best = (0, rho_all)
        dt = float(np.median(np.diff(tS))) if len(tS) > 2 else 0.25
        for k in range(1, int(5 / dt) + 1):
            r_ = spearman(v[k:], alloc[:-k])
            if r_ is not None and best[1] is not None and abs(r_) > abs(best[1]) + 0.01:
                best = (k, r_)
        lag = best[0] * dt
        rel[mname] = {"rho_all": rho_all, "rho_idle": rho_idle, "slope_per_mb": slope, "sd_W0": sd0, "snr": snr,
                      "best_lag_s": lag, "sd_W0_idle": sd0i, "snr_idle": snr_i,
                      "reliable": bool(rho_all is not None and abs(rho_all) >= 0.8 and snr is not None and snr >= 5 and lag <= 2),
                      "reliable_idle": bool(rho_idle is not None and abs(rho_idle) >= 0.8 and snr_i is not None and snr_i >= 5 and lag <= 2)}
    res["metric_reliability"] = rel

    # ---- recovery after release (cooldown after each trial that held memory at its end)
    rec = defaultdict(list)
    base_by_block = {}
    for t in trials:
        if t["cond"].startswith("W0"):
            m = (tS >= t["t_start"]) & (tS <= t["t_start"] + 9)       # W0 settle window (idle, no allocation)
            if m.sum() > 3:
                base_by_block.setdefault(t["block"], []).append({k: float(np.median([S[i][k] for i in np.where(m)[0]]))
                                                                 for k in ("available_mb", "compressed_mb", "swap_used_mb", "free_mb")})
    base_by_block = {b: {k: float(np.mean([x[k] for x in v])) for k in v[0]} for b, v in base_by_block.items()}
    for t in trials:
        w = t["cond"].split(":")[0]
        held_end = [s.get("alloc_footprint_mb") or 0 for s in S if t["t_end"] - 1 <= s["t"] <= t["t_end"]]
        if w == "W0" or not held_end or max(held_end) < 300 or t["block"] not in base_by_block:
            continue
        bb = base_by_block[t["block"]]
        m = (tS >= t["t_end"]) & (tS <= t["t_end"] + 40)
        ts = tS[m]
        def series(k):
            return np.array([S[i][k] for i in np.where(m)[0]], float)
        rec["available_mb"].append(recovery_time(ts, series("available_mb"), t["t_end"], bb["available_mb"] - 512, "up"))
        rec["free_mb"].append(recovery_time(ts, series("free_mb"), t["t_end"], bb["free_mb"] - 512, "up"))
        rec["compressed_mb"].append(recovery_time(ts, series("compressed_mb"), t["t_end"], bb["compressed_mb"] + 256, "down"))
        rec["swap_used_mb"].append(recovery_time(ts, series("swap_used_mb"), t["t_end"], bb["swap_used_mb"] + 64, "down"))
        rec["pressure"].append(recovery_time(ts, series("pressure"), t["t_end"], 1, "down"))
        rec["_held_mb"].append(float(max(held_end)))
    res["recovery"] = {k: {"n": len(v), "recovered_within_window": sum(x is not None for x in v),
                           "median_s": q(v, .5), "p90_s": q(v, .9)} for k, v in rec.items() if not k.startswith("_")}
    res["recovery_window_s"] = "release at trial end, observed to the end of the 15 s cooldown (+ next trial settle)"
    return res, rows, samples, trials


# ------------------------------------------------------------------ R3
def analyze_r3(split):
    d = OUT / f"r3_{split}"
    rows = [json.loads(l) for l in open(d / f"annotated_{split}.jsonl")]
    al = json.loads((d / f"alignment_{split}.json").read_text())
    loads = [r for r in rows if r["kind"] == "load"]
    req = [r for r in rows if r["kind"] == "req"]
    res = {"split": split, "n_requests": len(req), "errors": sum(bool(r.get("error")) for r in req),
           "unaligned": sum(r.get("rt_cached") is None for r in req),
           "power_rows": {k: sum(r.get("power_source") == k for r in req) for k in {r.get("power_source") for r in req}},
           "idle_after_load": {str(r["ctx"]): {"footprint_mb": r["idle"]["llm_footprint_mb"],
                                               "resident_mb": r["idle"]["llm_resident_mb"]} for r in loads}}
    fin = [b for b in al.get("budgets", []) if b["stage"] == "final"]
    res["cache_budget_lines"] = [b["detail"] for b in fin]
    ctxs = sorted({r["ctx"] for r in req})
    res["cache_file_mb_max_by_ctx"] = {str(c): max((r.get("cache_file_mb") or 0) for r in req if r["ctx"] == c) for c in ctxs}
    tab = {}
    for c in ctxs:
        for L in sorted({r["L"] for r in req if r["ctx"] == c}):
            for ph in ("cold", "cached"):
                rr = [r for r in req if r["ctx"] == c and r["L"] == L and r["phase"] == ph]
                if not rr:
                    continue
                tr = [r["win"]["llm_footprint_mb_max"] - r["pre"]["llm_footprint_mb"] for r in rr if r["win"].get("llm_footprint_mb_max")]
                rs = [r["post"]["llm_footprint_mb"] - r["pre"]["llm_footprint_mb"] for r in rr]
                tab[f"{c}:{L}:{ph}"] = {"ctx": c, "L": L, "phase": ph, "n": len(rr),
                                        "ttft_s": float(np.median([r["ttft_s"] for r in rr])),
                                        "transient_mb": float(np.median(tr)) if tr else None,
                                        "residual_mb": float(np.median(rs)),
                                        "peak_mb": float(np.median([r["win"].get("llm_footprint_mb_max") or np.nan for r in rr])),
                                        "available_min_mb": float(np.median([r["win"].get("available_mb_min") or np.nan for r in rr])),
                                        "swap_growth_mb": float(max(r["post"]["swap_used_mb"] - r["pre"]["swap_used_mb"] for r in rr)),
                                        "pressure_max": max(r["win"].get("pressure_max") or 1 for r in rr),
                                        "cached_tokens": float(np.median([r.get("rt_cached") or 0 for r in rr]))}
    res["table"] = tab
    # slopes of transient footprint vs prompt length (MiB per 1K tokens), pooled over loaded contexts
    for ph in ("cold", "cached"):
        rr = [r for r in req if r["phase"] == ph and r["win"].get("llm_footprint_mb_max")]
        x = np.array([r["L"] / 1024 for r in rr]); yv = np.array([r["win"]["llm_footprint_mb_max"] - r["pre"]["llm_footprint_mb"] for r in rr])
        if len(x) > 3:
            sl, ic = np.polyfit(x, yv, 1)
            rng = np.random.default_rng(2)
            bs = []
            for _ in range(2000):
                k = rng.integers(0, len(x), len(x))
                if np.unique(x[k]).size > 1:
                    bs.append(np.polyfit(x[k], yv[k], 1)[0])
            res[f"transient_slope_mb_per_1k_{ph}"] = {"slope": float(sl), "intercept": float(ic),
                                                      "ci95": [float(np.quantile(bs, .025)), float(np.quantile(bs, .975))]}
    # does the loaded context change idle footprint or TTFT at equal prompt length?
    fp_idle = [(int(k), v["footprint_mb"]) for k, v in res["idle_after_load"].items()]
    if len(fp_idle) > 2:
        res["idle_footprint_slope_mb_per_doubling"] = float(np.polyfit(np.log2([c for c, _ in fp_idle]), [v for _, v in fp_idle], 1)[0])
    same_L = {}
    for L in (1024, 2048):
        same_L[str(L)] = {str(c): tab.get(f"{c}:{L}:cold", {}).get("ttft_s") for c in ctxs}
    res["ttft_cold_same_L_by_ctx"] = same_L
    # theoretical KV of the cache-owning layers (4 MiB global KV per 256-token chunk + 2 window chunks of rotating)
    res["theoretical_kv_mb"] = {str(L): 4 * L / 256 + 20 for L in (1024, 2048, 4096, 8192, 16384)}
    # post-request footprint after the descending pass (does memory come back down?)
    desc = [r for r in req if r["dir"] == "desc" and r["ctx"] == max(ctxs)]
    res["post_footprint_desc_pass"] = [{"L": r["L"], "phase": r["phase"], "post_mb": r["post"]["llm_footprint_mb"]} for r in desc]
    return res, req, loads


# ------------------------------------------------------------------ figures
def figures(r4res, rows, samples, trials, r3res, r3req, split):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    FIG.mkdir(parents=True, exist_ok=True)
    ink, grid = "#333333", "#dddddd"
    c1, c2, c3 = "#2a6fdb", "#e07a1f", "#2e9e6b"

    def style(ax):
        ax.grid(True, color=grid, lw=0.6); ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)

    # 1. memory pressure vs TTFT: (a) TTFT ratio vs W0 by workload; (b) TTFT/P2G-prediction vs allocator held
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    L = r4res["latency_vs_W0"]["ttft_s"]
    ws = [w for w in WK if w in L]
    for k, w in enumerate(ws):
        v = L[w]
        ax[0].errorbar(k, v["ratio"], yerr=[[v["ratio"] - v["ci95"][0]], [v["ci95"][1] - v["ratio"]]], fmt="o", color=c1, ms=6, lw=2, capsize=3)
    ax[0].axhspan(*EQ, color="#eeeeee", zorder=0, label="±5% equivalence band")
    ax[0].axhline(1, color=ink, lw=0.8)
    ax[0].set_xticks(range(len(ws)), ws); ax[0].set_ylabel("TTFT ratio vs W0 (geometric mean, 95% CI)")
    ax[0].set_title("Paired TTFT ratio by background workload"); ax[0].legend(frameon=False, loc="upper left"); style(ax[0])
    pred = P2G_MODEL.predict_many([r["prompt_tokens"] for r in rows], [r["rt_cached"] or 0 for r in rows])
    held = [max(r.get("alloc_fp_before_mb") or 0, r.get("alloc_fp_after_mb") or 0) / 1024 for r in rows]
    cold = np.array([(r["rt_cached"] or 0) < 256 for r in rows])
    ratio = np.array([r["ttft_s"] for r in rows]) / np.maximum(pred, 1e-3)
    held = np.array(held)
    ax[1].scatter(held[cold], ratio[cold], s=10, color=c1, alpha=0.5, label="cold prefill")
    ax[1].scatter(held[~cold], ratio[~cold], s=10, color=c2, alpha=0.5, label="cached prefix")
    ax[1].set_xlabel("Background allocation held during the request (GiB)"); ax[1].set_ylabel("Observed TTFT / frozen P2-G prediction")
    ax[1].set_title("TTFT relative to the cost model vs background memory"); ax[1].legend(frameon=False); style(ax[1])
    fig.tight_layout(); fig.savefig(FIG / f"pressure_vs_ttft_{split}.png", dpi=150); plt.close(fig)

    # 2. context length vs physical footprint
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    tab = r3res["table"]
    cmax = max(v["ctx"] for v in tab.values())
    for ph, col in (("cold", c1), ("cached", c2)):
        pts = sorted((v["L"], v["peak_mb"], v["transient_mb"]) for v in tab.values() if v["ctx"] == cmax and v["phase"] == ph)
        ax[0].plot([p[0] / 1024 for p in pts], [p[2] / 1024 for p in pts], "o-", color=col, lw=2, ms=6, label=f"{ph}: peak − pre-request")
    kv = r3res["theoretical_kv_mb"]
    ax[0].plot([int(k) / 1024 for k in kv], [v / 1024 for v in kv.values()], "--", color=c3, lw=2, label="KV of cache-owning layers (theory)")
    ax[0].set_xscale("log", base=2); ax[0].set_xlabel("Prompt length (K tokens)"); ax[0].set_ylabel("GiB")
    ax[0].set_title(f"Transient inference memory (loaded context {cmax // 1024}K)"); ax[0].legend(frameon=False); style(ax[0])
    idle = sorted((int(k), v["footprint_mb"]) for k, v in r3res["idle_after_load"].items())
    ax[1].plot([c / 1024 for c, _ in idle], [v / 1024 for _, v in idle], "o-", color=c1, lw=2, ms=6, label="idle footprint after load")
    cf = sorted((int(k), v) for k, v in r3res["cache_file_mb_max_by_ctx"].items())
    ax[1].plot([c / 1024 for c, _ in cf], [v / 1024 for _, v in cf], "s-", color=c2, lw=2, ms=6, label="prompt-cache file size (disk)")
    ax[1].set_xscale("log", base=2); ax[1].set_xlabel("Loaded context length (K tokens)"); ax[1].set_ylabel("GiB")
    ax[1].set_title("Loaded context: resident memory vs cache capacity"); ax[1].legend(frameon=False); style(ax[1])
    fig.tight_layout(); fig.savefig(FIG / f"context_vs_footprint_{split}.png", dpi=150); plt.close(fig)

    # 3. recovery: median trajectories aligned at release (trials that held >= 1 GiB at their end)
    tS = np.array([s["t"] for s in samples])
    fig, ax = plt.subplots(1, 3, figsize=(13, 3.6))
    grid_t = np.arange(-5, 30, 0.5)
    for k, (key, lab, col) in enumerate((("available_mb", "available memory (GiB)", c1),
                                         ("compressed_mb", "compressor occupancy (GiB)", c2),
                                         ("alloc_footprint_mb", "allocator footprint (GiB)", c3))):
        traj = []
        for t in trials:
            held_end = [s.get("alloc_footprint_mb") or 0 for s in samples if t["t_end"] - 1 <= s["t"] <= t["t_end"]]
            if t["cond"].startswith("W0") or not held_end or max(held_end) < 1024:
                continue
            m = (tS >= t["t_end"] - 6) & (tS <= t["t_end"] + 31)
            if m.sum() < 10:
                continue
            x = tS[m] - t["t_end"]; yv = np.array([samples[i].get(key) or 0 for i in np.where(m)[0]], float) / 1024
            traj.append(np.interp(grid_t, x, yv))
            ax[k].plot(grid_t, traj[-1], color=col, lw=0.5, alpha=0.25)
        if traj:
            ax[k].plot(grid_t, np.median(traj, 0), color=col, lw=2.2, label=f"median of {len(traj)} releases")
        ax[k].axvline(0, color=ink, lw=0.8); ax[k].set_xlabel("seconds from release"); ax[k].set_title(lab)
        ax[k].legend(frameon=False); style(ax[k])
    fig.tight_layout(); fig.savefig(FIG / f"recovery_{split}.png", dpi=150); plt.close(fig)


def brief(r4, r3):
    print(f"R4 rows {r4['n_rows']} errors {r4['errors']} unaligned {r4['unaligned']} power {r4['power_rows']} "
          f"safety {len(r4['alloc_safety_events'])} pressure rows {r4['pressure_rows']}")
    print("held by workload", {w: round(v['mean']) for w, v in r4["alloc_held_mb_by_workload"].items()})
    for m in ("ttft_s", "e2e_s", "tpot_s"):
        print(m, {w: f"{v['ratio']:.3f} [{v['ci95'][0]:.3f},{v['ci95'][1]:.3f}] pH={v.get('p_holm', 1):.2f}"
                  for w, v in r4["latency_vs_W0"][m].items()})
    print("segments", {k: f"{v['ratio']:.3f} [{v['lo']:.3f},{v['hi']:.3f}]" for k, v in r4["latency_vs_W0"]["ttft_segments"].items()})
    print("estimator", {k: round(v["exact"], 3) for k, v in r4["estimator_exact"].items() if ":" not in k})
    print("residency identical", {w: v["identical_cached"] for w, v in r4["residency_vs_W0"].items()})
    print("ordering", {w: f"{v['chron_over_rel']:.3f} [{v['ci95'][0]:.3f},{v['ci95'][1]:.3f}]" for w, v in r4["ordering_under_pressure"].items()})
    print("cost", {w: round(v["mae_s"], 3) for w, v in r4["cost_model"]["p2g_frozen"].items()}, r4["cost_model"].get("scaled"),
          r4["cost_model"].get("scaled_plus_alloc"), r4["cost_model"]["spearman_ratio_vs"])
    print("reliable", {k: (round(v["rho_all"] or 0, 2), round(v["snr"] or 0, 1), v["best_lag_s"], v["reliable"],
                           round(v["rho_idle"] or 0, 2), round(v["snr_idle"] or 0, 1), v["reliable_idle"]) for k, v in r4["metric_reliability"].items()})
    print("recovery", r4["recovery"])
    if r3:
        print("R3 idle", {k: round(v["footprint_mb"]) for k, v in r3["idle_after_load"].items()}, "budgets", r3["cache_budget_lines"])
        print("R3 slopes", r3.get("transient_slope_mb_per_1k_cold"), r3.get("transient_slope_mb_per_1k_cached"))
        print("R3 cache file", r3["cache_file_mb_max_by_ctx"])


def main(split):
    if split == "fit":
        r4, *_ = analyze_r4("dev")
        fr = r4["cost_model"]["dev_fit_here"]
        (OUT / "frozen_resource_model.json").write_text(json.dumps({"fitted_on": "dev", **fr}, indent=1))
        print(fr)
        return
    frozen = json.loads((OUT / "frozen_resource_model.json").read_text()) if (OUT / "frozen_resource_model.json").exists() else None
    r4, rows, samples, trials = analyze_r4(split, frozen if split == "heldout" else None)
    r3 = r3req = None
    if (OUT / f"r3_{split}" / f"annotated_{split}.jsonl").exists():
        r3, r3req, _ = analyze_r3(split)
    (OUT / f"analysis_{split}.json").write_text(json.dumps({"r4": r4, "r3": r3}, indent=1, default=float))
    if r3:
        figures(r4, rows, samples, trials, r3, r3req, split)
    brief(r4, r3)


if __name__ == "__main__":
    main(sys.argv[1])
