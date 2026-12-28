"""P4-D1 Phase B: does revisit prediction change KEEP/OFFLOAD/EVICT decisions usefully? (docs/P4D1_PROTOCOL.md s.4)

  .venv/bin/python experiments/p4d1/utility.py dev       # fit on train; select predictor and calibrate theta on dev
  .venv/bin/python experiments/p4d1/utility.py holdout   # frozen choices on holdout; bootstrap; gates B1-B3

Controller-level utility is SIMULATED: the real controller code (controller.py) on the modeled store (sim.py) over
every personal-device trace of a split. Predictors are fitted on train only (label y600 = next access within the
600 s retention window); dev selects the cost-aware predictor and calibrates theta per lambda by net cost.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import controller as Ctl  # noqa: E402  (puts experiments/p4d0 on sys.path)
import sim as S  # noqa: E402
import traces as T  # noqa: E402
import predictor_rt as P  # noqa: E402
import revisit as R0  # noqa: E402

OUT = os.path.join(T.ROOT, "results", "p4d1", "utility")
LAMBDAS = (0.5, 2.0, 8.0)
THETAS = (0.125, 0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0)
LABEL = "y600"
N_REQ = 40
MIN_REQ = 12
BUDGET_MB = 256.0
D0_MODELS = os.path.join(T.ROOT, "results", "p4d0", "revisit", "models.json")
N_BOOT, SEED = 2000, 1


def cost_model():
    sz = json.load(open(os.path.join(T.ROOT, "results", "p4d0", "mlx", "full_gates.json")))["sizes"]
    Ls = sorted(int(k) for k in sz)
    def lin(key):
        ys = [sz[str(L)][key] for L in Ls]
        mx_, my = sum(Ls) / len(Ls), sum(ys) / len(ys)
        b = sum((x - mx_) * (y - my) for x, y in zip(Ls, ys)) / sum((x - mx_) ** 2 for x in Ls)
        return {"a": my - b * mx_, "b": b}
    return {"recompute": lin("recompute_s"), "restore": lin("restore_cold_verified_s")}


# ------------------------------------------------------------------ predictors for the decision label
def rows_with_600(cond, split, reqs):
    T.HORIZONS_S = (30.0, 60.0, 300.0, 600.0)
    return T.condition_rows(cond, split, reqs)


def fit_logit_damped(rows, label, l2=1.0, iters=100):
    """L2 logistic regression by Newton steps with step halving on the penalised log-likelihood (fixes the
    P4-D0 y300 divergence)."""
    rs = [r for r in rows if r[label] is not None]
    y = np.array([r[label] for r in rs], float)
    X = np.array([P.logit_x(r["feats"]) for r in rs])
    mu, sd = X.mean(0), X.std(0); mu[0], sd[0] = 0.0, 1.0; sd[sd == 0] = 1.0
    Z = (X - mu) / sd
    g = y.mean()
    w = np.zeros(Z.shape[1]); w[0] = math.log(g / (1 - g))
    reg = np.full(Z.shape[1], l2); reg[0] = 0.0

    def obj(w):
        z = Z @ w
        return float(np.sum(np.logaddexp(0, z) - y * z) + 0.5 * np.sum(reg * w * w))
    f = obj(w)
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(Z @ w, -30, 30)))
        grad = Z.T @ (p - y) + reg * w
        H = (Z * (p * (1 - p))[:, None]).T @ Z + np.diag(reg) + 1e-9 * np.eye(len(w))
        step = np.linalg.solve(H, grad)
        a = 1.0
        while a > 1e-6:
            w2 = w - a * step
            f2 = obj(w2)
            if f2 <= f:
                break
            a /= 2
        if f - f2 < 1e-9 * max(1.0, abs(f)):
            w, f = w2, f2
            break
        w, f = w2, f2
    return {"kind": "logit", "mu": mu.tolist(), "sd": sd.tolist(), "w": w.tolist(), "converged_obj": f}


def fit_predictors(train_rows):
    R0.H_SECONDS[LABEL] = 600.0                   # register the decision horizon (P4-D0 file unchanged)
    m = R0.fit_models(train_rows, LABEL)          # agetab, lfu, hist, rf (and the undamped logit, unused)
    d0 = json.load(open(D0_MODELS))["labels"]["y60"]["models"]["logit"]
    return {"recency": m["agetab"], "lfu": m["lfu"], "hist": {**m["hist"], "H": 600.0}, "logit_d0": d0,
            "rf600": m["rf"], "logit600": fit_logit_damped(train_rows, LABEL)}


# ------------------------------------------------------------------ simulated controller runs
def device_traces(split, reqs):
    devs = T.devices(reqs["conversation"], split, T.CONDITIONS["normal"][2])
    out = []
    for k, d in enumerate(devs):
        if len(d) < MIN_REQ:
            continue
        d = d[:N_REQ]
        t0 = d[0]["t"]
        out.append({"device": f"{split}:{k}", "requests": [{"rid": j, "sid": r["sid"], "arr": r["t"] - t0, "inp": r["inp"]}
                                                          for j, r in enumerate(d)]})
    return out


def ids_fn(dev, sid, turn, n):
    return [0] * n          # token content is irrelevant to the simulation store


def sim_run(tr, policy, costm, lam, model=None, theta=1.0, oracle=False):
    st = S.SimStore(costm)
    opt = {"lam": lam, "theta": theta, "budget_mb": BUDGET_MB, "pressure_mb": BUDGET_MB / 2, "events": "sim",
           "inj_flip": 0.10, "inj_delete": 0.05}
    if model is not None:
        opt["model"] = model
    if oracle:
        arr = {}
        for q in tr["requests"]:
            arr.setdefault(q["sid"], []).append(q["arr"])
        opt["oracle_arrivals"] = arr
    pol = policy if policy in Ctl.POLICIES else "PRR"
    r = Ctl.Run(st, ids_fn, tr, pol, costm, opt)
    t = r.run()
    s = S.summary(r, t, costm)
    s["net_cost"] = S.net_cost(s, lam)
    return s


def arms(models, sel, thetas):
    """name -> (policy, model, theta, oracle) for one lambda. thetas: dict predictor -> calibrated theta."""
    a = {"LRU": ("LRU", None, 1.0, False), "REACT_R": ("REACT_R", None, 1.0, False)}
    for k in ("recency", "lfu", "hist", "logit_d0", "rf600", "logit600"):
        a[f"{k}@1"] = ("PRR", models[k], 1.0, False)
        a[f"{k}@cal"] = ("PRR", models[k], thetas[k], False)
    a["COST"] = ("PRR", models[sel], thetas[sel], False)
    a["ORACLE"] = ("PRR", None, 1.0, True)
    return a


def run_arm(tr, arm, costm, lam):
    pol, model, theta, oracle = arm
    if pol == "REACT_R":            # reactive-only (LRU victims, always offload) with the same verified recovery
        return sim_run(tr, "REACT_REC", costm, lam)
    return sim_run(tr, pol, costm, lam, model=model, theta=theta, oracle=oracle)


def total(devs, arm, costm, lam):
    return [run_arm(tr, arm, costm, lam) for tr in devs]


def _reqs():
    return {"conversation": T.prepared("conversation")}


def dev_cmd():
    os.makedirs(OUT, exist_ok=True)
    reqs = _reqs()
    costm = cost_model()
    train, _ = rows_with_600("normal", "train", reqs)
    models = fit_predictors(train)
    devs = device_traces("dev", reqs)
    out = {"costm": costm, "dev_devices": len(devs), "calibration": {}, "selection": {}}
    thetas = {}
    for lam in LAMBDAS:
        thetas[str(lam)] = {}
        for k in ("recency", "lfu", "hist", "logit_d0", "rf600", "logit600"):
            best = None
            for th in THETAS:
                nc = sum(s["net_cost"] for s in total(devs, ("PRR", models[k], th, False), costm, lam))
                if best is None or nc < best[1] - 1e-9:
                    best = (th, nc)
            thetas[str(lam)][k] = best[0]
            out["calibration"].setdefault(str(lam), {})[k] = {"theta": best[0], "dev_net_cost": best[1]}
    # cost-aware predictor: the candidate (rf600 / logit600) with the lower dev net cost summed over lambdas
    sc = {k: sum(out["calibration"][str(l)][k]["dev_net_cost"] for l in LAMBDAS) for k in ("rf600", "logit600")}
    sel = min(sc, key=lambda k: (sc[k], k))
    out["selection"] = {"rule": "argmin over {rf600, logit600} of dev net cost summed over lambdas", "scores": sc, "selected": sel}
    frozen = {"models": models, "thetas": thetas, "selected": sel, "costm": costm}
    p = os.path.join(OUT, "frozen.json")
    json.dump(frozen, open(p, "w"), indent=1)
    out["frozen_hash"] = hashlib.sha256(open(p, "rb").read()).hexdigest()[:16]
    json.dump(out, open(os.path.join(OUT, "dev.json"), "w"), indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != "costm"}, indent=1))


def boot_rel(a, b, ref):
    """Paired cluster bootstrap over devices of (sum a - sum b) / sum ref."""
    a, b, ref = map(np.asarray, (a, b, ref))
    rng = np.random.default_rng(SEED)
    pt = (a.sum() - b.sum()) / ref.sum()
    bs = []
    for _ in range(N_BOOT):
        i = rng.integers(0, len(a), len(a))
        bs.append((a[i].sum() - b[i].sum()) / ref[i].sum())
    return {"rel": float(pt), "ci": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]}


def holdout_cmd():
    fz = json.load(open(os.path.join(OUT, "frozen.json")))
    reqs = _reqs()
    costm, models, sel = fz["costm"], fz["models"], fz["selected"]
    devs = device_traces("holdout", reqs)
    out = {"frozen_hash": hashlib.sha256(open(os.path.join(OUT, "frozen.json"), "rb").read()).hexdigest()[:16],
           "selected": sel, "holdout_devices": len(devs), "lambdas": {}}
    # decision-label prediction quality (snapshot rows, as in P4-D0)
    hold, _ = rows_with_600("normal", "holdout", reqs)
    names = ["recency", "lfu", "hist", "logit_d0", "rf600", "logit600"]
    res, rs, y, cache = R0.evaluate({k: models[k] for k in names}, hold, LABEL,
                                    float(np.mean([r[LABEL] for r in rows_with_600("normal", "train", reqs)[0] if r[LABEL] is not None])))
    out["prediction"] = {"n": res["n"], "events": res["events"], "base_rate": res["base_rate"],
                         "models": {k: {m: v[m] for m in ("pr_auc", "roc_auc", "brier", "ece", "bss")} for k, v in res["models"].items()}}
    for lam in LAMBDAS:
        A = arms(models, sel, fz["thetas"][str(lam)])
        per = {name: total(devs, arm, costm, lam) for name, arm in A.items()}
        agg = {}
        for name, ss in per.items():
            agg[name] = {k: sum(s[k] for s in ss) for k in ("net_cost", "sum_ttft_s", "bytes_written", "unused_offload_bytes",
                                                          "missed_reuse", "revisits", "offload_writes", "unused_offload_writes",
                                                          "failed", "tainted_outputs", "evictions", "evict_then_revisit")}
            agg[name]["gb_written"] = agg[name]["bytes_written"] / 1e9
            agg[name]["unused_gb"] = agg[name]["unused_offload_bytes"] / 1e9
            agg[name]["restore_s"] = sum(s.get("restore_s", 0.0) for s in ss)
        nc = lambda n: [s["net_cost"] for s in per[n]]
        ref = nc("REACT_R")
        recency_best = min(("recency@1", "recency@cal"), key=lambda n: agg[n]["net_cost"])
        comp = {"COST_vs_REACT": boot_rel(nc("COST"), nc("REACT_R"), ref),
                "COST_vs_recency": boot_rel(nc("COST"), nc("recency@cal"), ref),
                "COST_vs_LRU": boot_rel(nc("COST"), nc("LRU"), ref),
                "ORACLE_vs_REACT": boot_rel(nc("ORACLE"), nc("REACT_R"), ref),
                "recency_cal_vs_REACT": boot_rel(nc("recency@cal"), nc("REACT_R"), ref)}
        out["lambdas"][str(lam)] = {"aggregate": agg, "comparisons": comp, "recency_best_arm": recency_best}
        print(lam, json.dumps({n: (round(v["net_cost"], 1), round(v["gb_written"], 2), v["missed_reuse"]) for n, v in agg.items()}), flush=True)
        print("   ", json.dumps(comp), flush=True)
    out["gates"] = gates(out)
    json.dump(out, open(os.path.join(OUT, "holdout.json"), "w"), indent=1)
    print(json.dumps(out["gates"], indent=1))


def gates(out):
    g = {"per_lambda": {}}
    n_both = n_react = 0
    for lam, d in out["lambdas"].items():
        c = d["comparisons"]
        vs_react = c["COST_vs_REACT"]["rel"] <= -0.03 and c["COST_vs_REACT"]["ci"][1] < 0
        vs_rec = c["COST_vs_recency"]["ci"][1] < 0
        a = d["aggregate"]
        miss_ok = a["COST"]["missed_reuse"] <= a["REACT_R"]["missed_reuse"] + 0.10 * max(1, a["REACT_R"]["revisits"])
        g["per_lambda"][lam] = {"B1_vs_react": vs_react, "B2_vs_recency": vs_rec, "B3_missed_reuse": miss_ok}
        n_react += vs_react and miss_ok
        n_both += vs_react and vs_rec and miss_ok
    g["regimes_passing_all"] = n_both
    g["regimes_beating_react"] = n_react
    if n_both >= 2:
        g["decision"] = "GO"
    elif n_react >= 2 or n_both == 1:
        g["decision"] = "CONDITIONAL GO"
    else:
        g["decision"] = "NO-GO"
    return g


if __name__ == "__main__":
    {"dev": dev_cmd, "holdout": holdout_cmd}[sys.argv[1]]()
