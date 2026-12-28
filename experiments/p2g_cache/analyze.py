"""P2-G analysis.

python experiments/p2g_cache/analyze.py dev       # fit + select on development data only, write results/p2g/frozen_model.json
python experiments/p2g_cache/analyze.py heldout   # evaluate the FROZEN choices on the held-out traces (run once)

History: the server's prompt cache persists across phases within one model load, so every estimator replays the
complete request history of the load in time order (smoke, chunk, capacity, lru, grid, traces_dev[, traces_heldout]).
Only the client's own request history is used for prediction; runtime-reported cached tokens (server log) are used
for (a) scoring estimators, (b) fitting the cost model on development data, (c) the oracle ceiling.

Predictors compared on held-out (fixed before the held-out run; see frozen_model.json):
  M0  P2-F cost model, frozen coefficients, U = prompt - LCP(previous request)        [original]
  M1  P2-F form (a + bU + cU^2) refit on P2-G dev data, previous-request U         [isolates the cost-model refit]
  M2  proposed: record-level cache-state estimator + selected cached/uncached cost model
  M2c ablation: chunk-level LRU estimator (dev-fitted token budget) + same cost model
  M3  oracle: runtime-reported cached tokens + same cost model                      [ceiling, not deployable]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.runtime.cache_state import ChunkLRUEstimator, RecordLRUEstimator  # noqa: E402
from adaptive_memory.runtime.cost_model import FEATURES, CachedCostModel, CostModel, errors  # noqa: E402

OUT = ROOT / "results" / "p2g"
DEV_PHASES = ["smoke", "chunk", "capacity", "lru", "grid", "traces_dev"]
FIT_PHASES = ["chunk", "capacity", "lru", "grid", "traces_dev"]       # smoke excluded from fitting (design input)
FROZEN = OUT / "frozen_model.json"
CHUNK_BUDGETS = list(range(96, 133, 2))                                # chunk-LRU budget grid (chunks)
REC_BUDGETS = list(range(1400, 1801, 8))                               # record-LRU byte budget grid (MiB)


def load(phases):
    rows = []
    for ph in phases:
        p = OUT / ph / f"annotated_{ph}.jsonl"
        if not p.exists():
            raise SystemExit(f"missing {p}")
        rows += [{**json.loads(l), "_phase": ph} for l in open(p)]
    rows.sort(key=lambda r: r["wall_start"])
    return rows


def usable(r):
    return r.get("error") is None and r.get("ttft_s") and r.get("rt_cached") is not None and r.get("prompt_token_match") is True


def replay(rows, est):
    out = []
    for r in rows:
        out.append(est.predict_keys(r["ck"]))
        est.observe_keys(r["ck"])
    return out


def est_scores(pred, rows, mask):
    p = np.array([x for x, m in zip(pred, mask) if m])
    t = np.array([r["rt_cached"] for r, m in zip(rows, mask) if m])
    P = np.array([r["prompt_tokens"] for r, m in zip(rows, mask) if m])
    hit_t, hit_p = t >= 0.5 * P, p >= 0.5 * P
    return {"n": int(len(t)), "exact": float(np.mean(p == t)), "within_256": float(np.mean(np.abs(p - t) <= 256)),
            "mae_tokens": float(np.mean(np.abs(p - t))), "hit_accuracy": float(np.mean(hit_t == hit_p)),
            "over_predicted": int(np.sum(p > t)), "under_predicted": int(np.sum(p < t))}


def prev_cached(rows):
    return [min(r["common_prefix_tokens"] or 0, r["prompt_tokens"]) for r in rows]


def p2f_model():
    d = json.loads((ROOT / "results/p2f/comparison/cost_model.json").read_text())["models"]["macbook_air_m5"]
    return CostModel(**d)


def lopo(rows, feats, key="_phase"):
    """Leave-one-group-out errors of a cost model fitted on oracle cached tokens."""
    groups = sorted({r[key] for r in rows})
    pred, obs = np.zeros(len(rows)), np.array([r["ttft_s"] for r in rows])
    for g in groups:
        tr = [r for r in rows if r[key] != g]
        te = [i for i, r in enumerate(rows) if r[key] == g]
        m = CachedCostModel.fit("dev", feats, [r["prompt_tokens"] for r in tr], [r["rt_cached"] for r in tr],
                                [r["ttft_s"] for r in tr])
        pred[te] = m.predict_many([rows[i]["prompt_tokens"] for i in te], [rows[i]["rt_cached"] for i in te])
    return errors(pred, obs)


def git_head():
    return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()


# ---------------------------------------------------------------------------------------------------------- dev
def dev():
    rows = load(DEV_PHASES)
    ok = [usable(r) for r in rows]
    fit_mask = [o and r["_phase"] in FIT_PHASES for o, r in zip(ok, rows)]
    res = {"n_rows": len(rows), "n_usable": int(sum(ok)), "phases": {ph: sum(r["_phase"] == ph for r in rows) for ph in DEV_PHASES}}

    # --- estimators on the whole dev history
    # Dev revision (capacity phase): the source-derived budget (1792 MiB) over-predicts survival; the effective
    # budget is fitted on the fit phases (argmax exact-match; ties -> median of the argmax set).
    rgrid = {Bm: est_scores(replay(rows, RecordLRUEstimator(budget_mib=Bm)), rows, fit_mask)["exact"] for Bm in REC_BUDGETS}
    top = max(rgrid.values())
    best_set = [Bm for Bm in REC_BUDGETS if rgrid[Bm] == top]
    bestRec = best_set[len(best_set) // 2]
    res["record_budget_grid"] = rgrid
    res["record_budget_argmax_set"] = [min(best_set), max(best_set)]
    rec = replay(rows, RecordLRUEstimator(budget_mib=bestRec))
    rec_src = replay(rows, RecordLRUEstimator())
    res["estimators"] = {"prev_request": est_scores(prev_cached(rows), rows, ok),
                         "record_lru": {**est_scores(rec, rows, ok), "budget_mib": bestRec},
                         "record_lru_source_budget_1792": est_scores(rec_src, rows, ok)}
    grid = {}
    for B in CHUNK_BUDGETS:
        grid[B] = est_scores(replay(rows, ChunkLRUEstimator(B * 256)), rows, ok)
    bestB = max(CHUNK_BUDGETS, key=lambda B: (grid[B]["exact"], -abs(B - 128)))
    res["estimators"]["chunk_lru"] = {**grid[bestB], "budget_chunks": bestB}
    res["chunk_lru_budget_grid"] = {B: grid[B]["exact"] for B in CHUNK_BUDGETS}
    by_phase = {}
    for ph in DEV_PHASES:
        m = [o and r["_phase"] == ph for o, r in zip(ok, rows)]
        if any(m):
            by_phase[ph] = {"prev_request": est_scores(prev_cached(rows), rows, m), "record_lru": est_scores(rec, rows, m)}
    res["estimators_by_phase"] = by_phase

    # --- cost model selection (oracle cached tokens, dev only)
    fr = [r for r, m in zip(rows, fit_mask) if m]
    res["cost_lopo"] = {f: lopo(fr, f) for f in FEATURES}
    best_f = min(FEATURES, key=lambda f: res["cost_lopo"][f]["mae_s"])
    cm = CachedCostModel.fit("macbook_air_m5", best_f, [r["prompt_tokens"] for r in fr], [r["rt_cached"] for r in fr],
                             [r["ttft_s"] for r in fr])
    old_refit = CostModel.fit("macbook_air_m5_p2g_dev", [r["prompt_tokens"] - c for r, c in zip(fr, prev_cached(fr))],
                              [r["ttft_s"] for r in fr])
    # dev-set (in-sample) comparison of the deployable predictors
    P = np.array([r["prompt_tokens"] for r in fr]); y = np.array([r["ttft_s"] for r in fr])
    recd = np.array([c for c, m in zip(rec, fit_mask) if m])
    prevd = np.array(prev_cached(fr))
    m0 = p2f_model()
    res["dev_in_sample"] = {
        "M0_p2f_prev": errors([m0.predict(p, c) for p, c in zip(P, prevd)], y),
        "M1_refit_prev": errors([old_refit.predict(p, c) for p, c in zip(P, prevd)], y),
        "M2_record": errors(cm.predict_many(P, recd), y),
        "M3_oracle": errors(cm.predict_many(P, [r["rt_cached"] for r in fr]), y)}
    frozen = {
        "frozen_at_commit_parent": git_head(),
        "selection_rules": {"estimator": "record_lru: kv/rot sizes and window from source+config; budget_mib = median of argmax dev exact-match set; chunk_lru budget = argmax dev exact-match",
                            "cost_features": "argmin leave-one-phase-out MAE on dev (oracle cached tokens)"},
        "estimator": {"name": "record_lru", "kv_mib": 4.0, "rot_mib": 10.0, "budget_mib": float(bestRec), "window_chunks": 2,
                      "budget_note": "fitted on dev (source-derived 1792 MiB over-predicted survival in the capacity phase)"},
        "ablation_estimator": {"name": "chunk_lru", "budget_chunks": bestB},
        "cost_model": cm.to_dict(), "M1_old_form_refit": json.loads(old_refit.to_json()),
        "M0_p2f": json.loads(m0.to_json()),
        "heldout_traces_sha256": json.loads((ROOT / "datasets/p2g/heldout_MANIFEST.json").read_text())["sha256"],
        "primary_metrics": ["mae_s", "median_ape", "session_total_rel_error", "estimator exact-match"],
    }
    FROZEN.write_text(json.dumps(frozen, indent=1))
    (OUT / "dev_results.json").write_text(json.dumps(res, indent=1, default=float))
    print(json.dumps({"estimators": res["estimators"], "cost_lopo": {f: {k: round(v, 3) for k, v in e.items() if k != 'n'}
                                                                    for f, e in res["cost_lopo"].items()},
                      "selected": best_f, "coef": cm.coef, "dev_in_sample": res["dev_in_sample"]}, indent=1, default=float))


# ------------------------------------------------------------------------------------------------------ heldout
def boot_diff(a, b, n=5000, seed=0):
    """Paired bootstrap CI of mean(a - b)."""
    rng = np.random.default_rng(seed)
    d = np.asarray(a) - np.asarray(b)
    idx = rng.integers(0, len(d), (n, len(d)))
    m = d[idx].mean(1)
    return {"mean": float(d.mean()), "ci95": [float(np.quantile(m, .025)), float(np.quantile(m, .975))]}


def heldout():
    fz = json.loads(FROZEN.read_text())
    rows = load(DEV_PHASES + ["traces_heldout"])
    ok = [usable(r) for r in rows]
    H = [o and r["_phase"] == "traces_heldout" for o, r in zip(ok, rows)]
    e = fz["estimator"]
    rec = replay(rows, RecordLRUEstimator(e["kv_mib"], e["rot_mib"], e["budget_mib"], e["window_chunks"]))
    chk = replay(rows, ChunkLRUEstimator(fz["ablation_estimator"]["budget_chunks"] * 256))
    prv = prev_cached(rows)
    cm = CachedCostModel(**{**fz["cost_model"], "features": tuple(fz["cost_model"]["features"]),
                            "coef": tuple(fz["cost_model"]["coef"])})
    m0, m1 = CostModel(**fz["M0_p2f"]), CostModel(**fz["M1_old_form_refit"])
    hr = [r for r, m in zip(rows, H) if m]
    P = np.array([r["prompt_tokens"] for r in hr]); y = np.array([r["ttft_s"] for r in hr])
    sel = lambda v: np.array([x for x, m in zip(v, H) if m])  # noqa: E731
    preds = {"M0_p2f_prev": np.array([m0.predict(p, c) for p, c in zip(P, sel(prv))]),
             "M1_refit_prev": np.array([m1.predict(p, c) for p, c in zip(P, sel(prv))]),
             "M2_record": cm.predict_many(P, sel(rec)),
             "M2c_chunk": cm.predict_many(P, sel(chk)),
             "M3_oracle": cm.predict_many(P, [r["rt_cached"] for r in hr])}
    res = {"n_heldout": int(len(hr)), "frozen": fz,
           "estimators": {"prev_request": est_scores(prv, rows, H), "record_lru": est_scores(rec, rows, H),
                          "chunk_lru": est_scores(chk, rows, H)},
           "ttft": {k: errors(v, y) for k, v in preds.items()}}
    ae = {k: np.abs(v - y) for k, v in preds.items()}
    res["paired_abs_error_diff_s"] = {"M2_minus_M0": boot_diff(ae["M2_record"], ae["M0_p2f_prev"]),
                                      "M2_minus_M1": boot_diff(ae["M2_record"], ae["M1_refit_prev"]),
                                      "M2_minus_M3": boot_diff(ae["M2_record"], ae["M3_oracle"])}
    # per trace: session total latency (sum of TTFT) error, and per-trace errors
    tr = defaultdict(list)
    for i, r in enumerate(hr):
        tr[r["trace"]].append(i)
    res["per_trace"] = {}
    for t, ix in sorted(tr.items()):
        obs = float(y[ix].sum())
        res["per_trace"][t] = {"n": len(ix), "observed_total_s": obs,
                               **{f"{k}_total_rel_err": float((v[ix].sum() - obs) / obs) for k, v in preds.items()},
                               **{f"{k}_mae_s": float(np.mean(np.abs(v[ix] - y[ix]))) for k, v in preds.items()}}
    # by event type
    ev = defaultdict(list)
    for i, r in enumerate(hr):
        e_ = r["event"].split("@")[0]
        ev["trunc" if "trunc" in r["event"] else e_.split("+")[0]].append(i)
    res["by_event"] = {k: {"n": len(ix), **{m: float(np.mean(np.abs(v[ix] - y[ix]))) for m, v in preds.items()}}
                       for k, ix in sorted(ev.items())}
    # residual drift over the held-out run (proposed model)
    t0 = hr[0]["wall_start"]
    mins = np.array([(r["wall_start"] - t0) / 60 for r in hr])
    resid = preds["M2_record"] - y
    big = P - sel(rec) >= 2048
    res["residual_vs_time"] = {"slope_s_per_min_all": float(np.polyfit(mins, resid, 1)[0]),
                               "slope_s_per_min_uncached_ge_2048": float(np.polyfit(mins[big], resid[big], 1)[0]) if big.sum() > 3 else None,
                               "minutes": float(mins[-1])}
    (OUT / "heldout_results.json").write_text(json.dumps(res, indent=1, default=float))
    print(json.dumps({k: res[k] for k in ("n_heldout", "estimators", "ttft", "paired_abs_error_diff_s", "per_trace")},
                     indent=1, default=float))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["dev", "heldout"])
    a = ap.parse_args()
    dev() if a.stage == "dev" else heldout()
