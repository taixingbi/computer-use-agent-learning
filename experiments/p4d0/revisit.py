"""P4-D0 Phase B: revisit-probability prediction (docs/P4D0_PROTOCOL.md sections 4-6).

  .venv/bin/python experiments/p4d0/revisit.py dev        # fit on train, evaluate on dev, frozen selection rule
  .venv/bin/python experiments/p4d0/revisit.py holdout    # frozen models on holdout, bursty and shift conditions

Every model is fitted on the train split only and never refitted. The holdout command refuses to run unless
results/p4d0/revisit/models.json exists (written by `dev`) and its hash matches the one recorded in the protocol
freeze record (checked by the caller, see analyze notes in the protocol).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import statistics
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import predictor_rt as P  # noqa: E402
import traces as T  # noqa: E402

OUT = os.path.join(T.ROOT, "results", "p4d0", "revisit")
LABELS = ("y30", "y60", "y300", "y4")
PRIMARY_LABEL = "y60"
BASELINES = ("lru", "agetab", "lfu", "hist")
CANDIDATES = ("rf", "logit")
SMOOTH_M = 10.0
L2 = 1.0
HIST_GRID_A = (0.1, 0.25, 0.5, 1.0, 2.0)
HIST_GRID_B = (10.0, 30.0, 60.0, 120.0, 300.0, 600.0, 1200.0)
H_SECONDS = {"y30": 30.0, "y60": 60.0, "y300": 300.0, "y4": 60.0}   # hist model horizon (y4 uses 60 s)
LOGIT_MARGIN = 0.01        # logit is selected only if its dev PR-AUC beats rf's by at least this
TARGET_RECALL = 0.80
N_BOOT, BOOT_SEED = 1000, 1


# ------------------------------------------------------------------ metrics
def average_precision(y, s):
    y = np.asarray(y, float); s = np.asarray(s, float)
    if y.sum() == 0:
        return float("nan")
    o = np.argsort(-s, kind="mergesort")
    y, s = y[o], s[o]
    # group ties: precision evaluated at the end of each tie block
    last = np.r_[s[1:] != s[:-1], True]
    tp = np.cumsum(y)[last]; k = (np.arange(1, len(y) + 1))[last]
    prec = tp / k
    dtp = np.diff(np.r_[0.0, tp])
    return float((prec * dtp).sum() / y.sum())


def roc_auc(y, s):
    y = np.asarray(y, bool); s = np.asarray(s, float)
    n1, n0 = y.sum(), (~y).sum()
    if n1 == 0 or n0 == 0:
        return float("nan")
    o = np.argsort(s, kind="mergesort"); ss = s[o]
    ranks = np.empty(len(s)); i = 0
    r = np.arange(1, len(s) + 1, dtype=float)
    # average ranks for ties
    _, start, cnt = np.unique(ss, return_index=True, return_counts=True)
    avg = start + (cnt + 1) / 2.0
    ranks[o] = np.repeat(avg, cnt)
    del r, i
    return float((ranks[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def brier(y, p):
    y = np.asarray(y, float); p = np.asarray(p, float)
    return float(np.mean((p - y) ** 2))


def ece(y, p, bins=15):
    y = np.asarray(y, float); p = np.asarray(p, float)
    idx = np.minimum((p * bins).astype(int), bins - 1)
    e = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            e += m.mean() * abs(p[m].mean() - y[m].mean())
    return float(e)


def reliability(y, p, bins=10):
    y = np.asarray(y, float); p = np.asarray(p, float)
    idx = np.minimum((p * bins).astype(int), bins - 1)
    out = []
    for b in range(bins):
        m = idx == b
        if m.any():
            out.append({"bin": b, "n": int(m.sum()), "mean_p": float(p[m].mean()), "freq": float(y[m].mean())})
    return out


def at_threshold(y, s, thr):
    y = np.asarray(y, bool); s = np.asarray(s, float)
    pred = s >= thr
    tp = int((pred & y).sum()); fp = int((pred & ~y).sum()); fn = int((~pred & y).sum()); tn = int((~pred & ~y).sum())
    return {"thr": thr, "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": tp / (tp + fp) if tp + fp else float("nan"), "recall": tp / (tp + fn) if tp + fn else float("nan"),
            "fpr": fp / (fp + tn) if fp + tn else float("nan"), "fnr": fn / (fn + tp) if fn + tp else float("nan")}


def threshold_for_recall(y, s, target=TARGET_RECALL):
    """Largest score threshold whose recall on these rows is >= target."""
    y = np.asarray(y, bool); s = np.asarray(s, float)
    pos = np.sort(s[y])[::-1]
    if len(pos) == 0:
        return float("inf")
    k = int(math.ceil(target * len(pos))) - 1
    return float(pos[k])


# ------------------------------------------------------------------ fitting (train split only)
def _xy(rows, label):
    rs = [r for r in rows if r[label] is not None]
    return rs, np.array([r[label] for r in rs], float)


def fit_table1(rows, label, key, nb):
    rs, y = _xy(rows, label)
    g = float(y.mean())
    cnt, pos = np.zeros(nb), np.zeros(nb)
    for r, yi in zip(rs, y):
        b = key(r["feats"]); cnt[b] += 1; pos[b] += yi
    return [float((pos[b] + SMOOTH_M * g) / (cnt[b] + SMOOTH_M)) for b in range(nb)], g


def fit_models(rows, label):
    rs, y = _xy(rows, label)
    g = float(y.mean())
    na, nn = len(P.AGE_EDGES) + 1, len(P.N_EDGES) + 1
    m = {"base": {"kind": "base", "p": g}}
    age_tab, _ = fit_table1(rows, label, lambda f: P.age_bin(f["age"]), na)
    m["lru"] = {"kind": "lru", "table": age_tab}
    m["agetab"] = {"kind": "agetab", "table": age_tab}
    m["lfu"] = {"kind": "lfu", "table": fit_table1(rows, label, lambda f: P.n_bin(f["n"]), nn)[0]}
    # hist: empirical-Bayes per-session Poisson revisit rate, (a, b) by train Brier
    best = None
    H = H_SECONDS[label]
    for a in HIST_GRID_A:
        for b in HIST_GRID_B:
            mod = {"kind": "hist", "a": a, "b": b, "H": H}
            br = brier(y, [P.prob(mod, r["feats"]) for r in rs])
            if best is None or br < best[0]:
                best = (br, mod)
    m["hist"] = best[1]
    # rf: 2-D recency x frequency table, smoothed toward the age-bin marginal
    cnt, pos = np.zeros((na, nn)), np.zeros((na, nn))
    for r, yi in zip(rs, y):
        a_, n_ = P.age_bin(r["feats"]["age"]), P.n_bin(r["feats"]["n"])
        cnt[a_, n_] += 1; pos[a_, n_] += yi
    m["rf"] = {"kind": "rf", "table": [[float((pos[a_, n_] + SMOOTH_M * age_tab[a_]) / (cnt[a_, n_] + SMOOTH_M))
                                        for n_ in range(nn)] for a_ in range(na)]}
    # logit: L2-regularised logistic regression on standardised features (IRLS)
    X = np.array([P.logit_x(r["feats"]) for r in rs])
    mu, sd = X.mean(0), X.std(0)
    mu[0], sd[0] = 0.0, 1.0
    sd[sd == 0] = 1.0
    Z = (X - mu) / sd
    w = np.zeros(Z.shape[1]); w[0] = math.log(g / (1 - g))
    reg = np.full(Z.shape[1], L2); reg[0] = 0.0
    for _ in range(50):
        p = 1 / (1 + np.exp(-(Z @ w)))
        W = p * (1 - p)
        grad = Z.T @ (p - y) + reg * w
        Hm = (Z * W[:, None]).T @ Z + np.diag(reg) + 1e-9 * np.eye(len(w))
        step = np.linalg.solve(Hm, grad)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    m["logit"] = {"kind": "logit", "mu": mu.tolist(), "sd": sd.tolist(), "w": w.tolist()}
    return m


# ------------------------------------------------------------------ evaluation
def scores(model, rows):
    return np.array([P.score(model, r["feats"]) for r in rows]), np.array([P.prob(model, r["feats"]) for r in rows])


def evaluate(models, rows, label, base_train, thresholds=None):
    rs, y = _xy(rows, label)
    res = {"n": len(rs), "events": int(y.sum()), "base_rate": float(y.mean()) if len(y) else float("nan"),
           "devices": len({r["dev"] for r in rs}), "models": {}}
    ref = brier(y, np.full(len(y), base_train))
    cache = {}
    for name, mod in models.items():
        s, p = scores(mod, rs)
        cache[name] = (s, p)
        e = {"pr_auc": average_precision(y, s), "roc_auc": roc_auc(y, s), "brier": brier(y, p), "ece": ece(y, p),
             "bss": 1 - brier(y, p) / ref if ref > 0 else float("nan"), "reliability": reliability(y, p),
             "at_p50": at_threshold(y, p, 0.5)}
        if thresholds is not None and name in thresholds:
            e["at_dev_recall80"] = at_threshold(y, s, thresholds[name])
        res["models"][name] = e
    return res, rs, y, cache


def bootstrap(rs, y, cache, selected, names):
    devs = sorted({r["dev"] for r in rs})
    idx_by = {d: [] for d in devs}
    for i, r in enumerate(rs):
        idx_by[r["dev"]].append(i)
    idx_by = {d: np.array(v) for d, v in idx_by.items()}
    rng = np.random.default_rng(BOOT_SEED)
    stats = {n: [] for n in names}
    diffs = {n: [] for n in names if n != selected}
    for _ in range(N_BOOT):
        pick = rng.integers(0, len(devs), len(devs))
        ii = np.concatenate([idx_by[devs[k]] for k in pick])
        yy = y[ii]
        if yy.sum() == 0:
            continue
        ap = {n: average_precision(yy, cache[n][0][ii]) for n in names}
        for n in names:
            stats[n].append(ap[n])
        for n in diffs:
            diffs[n].append(ap[selected] - ap[n])
    q = lambda v: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] if v else [float("nan")] * 2
    return {"pr_auc_ci": {n: q(v) for n, v in stats.items()},
            "pr_auc_diff_vs": {n: {"mean": float(np.mean(v)), "ci": q(v)} for n, v in diffs.items()},
            "n_boot": N_BOOT, "clusters": len(devs)}


def overhead(models, rows, n=20000):
    out = {}
    sample = [r["feats"] for r in rows[:n]]
    for name, mod in models.items():
        ts = []
        for f in sample:
            t0 = time.perf_counter_ns(); P.prob(mod, f); ts.append(time.perf_counter_ns() - t0)
        ts.sort()
        out[name] = {"n": len(ts), "p50_us": ts[len(ts) // 2] / 1e3, "p99_us": ts[int(0.99 * len(ts))] / 1e3,
                     "mean_us": statistics.mean(ts) / 1e3}
    return out


def models_hash(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()[:16]


def _cache_reqs():
    return {"conversation": T.prepared("conversation"), "toolagent": T.prepared("toolagent")}


def describe(rows, devs):
    sess = {(r["dev"], r["sid"]) for r in rows}
    return {"devices": len(devs), "requests": sum(len(d) for d in devs), "rows": len(rows), "sessions": len(sess),
            "requests_per_device_median": statistics.median(len(d) for d in devs)}


def dev_cmd():
    os.makedirs(OUT, exist_ok=True)
    reqs = _cache_reqs()
    train, tdevs = T.condition_rows("normal", "train", reqs)
    dev, ddevs = T.condition_rows("normal", "dev", reqs)
    out = {"train": describe(train, tdevs), "dev": describe(dev, ddevs), "labels": {}}
    frozen = {"labels": {}, "selected": None}
    for label in LABELS:
        models = fit_models(train, label)
        base = models["base"]["p"]
        names = list(BASELINES) + list(CANDIDATES)
        res, rs, y, cache = evaluate({n: models[n] for n in names}, dev, label, base)
        thr = {n: threshold_for_recall(y, cache[n][0]) for n in names}
        res["dev_thresholds_recall80"] = thr
        out["labels"][label] = res
        frozen["labels"][label] = {"models": models, "thresholds": thr, "train_base_rate": base}
    d = out["labels"][PRIMARY_LABEL]["models"]
    sel = "logit" if d["logit"]["pr_auc"] >= d["rf"]["pr_auc"] + LOGIT_MARGIN else "rf"
    frozen["selected"] = sel
    out["selection"] = {"rule": f"logit if dev PR-AUC(logit) >= PR-AUC(rf) + {LOGIT_MARGIN} at {PRIMARY_LABEL}, else rf",
                        "rf": d["rf"]["pr_auc"], "logit": d["logit"]["pr_auc"], "selected": sel}
    mp = os.path.join(OUT, "models.json")
    json.dump(frozen, open(mp, "w"), indent=1)
    out["models_hash"] = models_hash(mp)
    json.dump(out, open(os.path.join(OUT, "dev.json"), "w"), indent=1)
    print(json.dumps({"selection": out["selection"], "models_hash": out["models_hash"], "train": out["train"], "dev": out["dev"],
                      "dev_pr_auc_y60": {n: round(v["pr_auc"], 4) for n, v in d.items()}}, indent=1))


def holdout_cmd():
    mp = os.path.join(OUT, "models.json")
    frozen = json.load(open(mp))
    sel = frozen["selected"]
    reqs = _cache_reqs()
    out = {"models_hash": models_hash(mp), "selected": sel, "conditions": {}}
    names = list(BASELINES) + list(CANDIDATES)
    for cond in ("normal", "bursty", "shift_toolagent"):
        rows, devs = T.condition_rows(cond, "holdout", reqs)
        c = {"describe": describe(rows, devs), "labels": {}}
        for label in LABELS:
            fz = frozen["labels"][label]
            models = {n: fz["models"][n] for n in names}
            res, rs, y, cache = evaluate(models, rows, label, fz["train_base_rate"], fz["thresholds"])
            res["bootstrap"] = bootstrap(rs, y, cache, sel, names)
            c["labels"][label] = res
        if cond == "normal":
            c["overhead"] = overhead({n: frozen["labels"][PRIMARY_LABEL]["models"][n] for n in names}, rows)
        out["conditions"][cond] = c
        print(cond, json.dumps({l: {n: round(m["pr_auc"], 3) for n, m in c["labels"][l]["models"].items()} for l in LABELS}), flush=True)
    out["gates"] = gates(out)
    json.dump(out, open(os.path.join(OUT, "holdout.json"), "w"), indent=1)
    print(json.dumps(out["gates"], indent=1))


def gates(out):
    """Frozen gates B1-B5 (docs/P4D0_PROTOCOL.md section 6)."""
    sel = out["selected"]
    n = out["conditions"]["normal"]["labels"][PRIMARY_LABEL]
    ms, bs = n["models"], n["bootstrap"]
    best_base = max(BASELINES, key=lambda b: ms[b]["pr_auc"])
    margin = ms[sel]["pr_auc"] - ms[best_base]["pr_auc"]
    ci_low = min(bs["pr_auc_diff_vs"][b]["ci"][0] for b in BASELINES)
    g = {"selected": sel, "best_baseline": best_base}
    g["B1"] = {"margin": margin, "min_ci_low_vs_baselines": ci_low, "pass": margin >= 0.03 and ci_low > 0}
    g["B1_ci_positive"] = ci_low > 0
    g["B2"] = {"roc_auc": ms[sel]["roc_auc"], "pr_auc": ms[sel]["pr_auc"], "base_rate": n["base_rate"],
               "pass": ms[sel]["roc_auc"] >= 0.75 and ms[sel]["pr_auc"] >= 2 * n["base_rate"]}
    g["B3"] = {"ece": ms[sel]["ece"], "bss": ms[sel]["bss"], "pass": ms[sel]["ece"] <= 0.05 and ms[sel]["bss"] > 0}
    oh = out["conditions"]["normal"]["overhead"][sel]
    g["B4"] = {"p99_us": oh["p99_us"], "pass": oh["p99_us"] <= 50.0}
    b5 = {}
    for cond in ("bursty", "shift_toolagent"):
        c = out["conditions"][cond]["labels"][PRIMARY_LABEL]["models"]
        bb = max(c[b]["pr_auc"] for b in BASELINES)
        b5[cond] = {"sel_pr_auc": c[sel]["pr_auc"], "best_baseline_pr_auc": bb, "bss": c[sel]["bss"],
                    "pass": c[sel]["pr_auc"] >= bb - 0.01 and c[sel]["bss"] > 0}
    g["B5"] = {**b5, "pass": all(v["pass"] for v in b5.values())}
    if all(g[k]["pass"] for k in ("B1", "B2", "B3", "B4", "B5")):
        dec = "GO"
    elif g["B1_ci_positive"] and g["B2"]["pass"] and g["B4"]["pass"]:
        dec = "CONDITIONAL GO"           # better than every baseline, but margin, calibration or robustness fails
    elif not g["B2"]["pass"] or not g["B1_ci_positive"]:
        dec = "NO-GO"
    else:
        dec = "INCONCLUSIVE"             # discriminates and beats baselines but overhead fails
    g["decision"] = dec
    return g


if __name__ == "__main__":
    {"dev": dev_cmd, "holdout": holdout_cmd}[sys.argv[1]]()
