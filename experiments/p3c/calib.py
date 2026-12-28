"""P3-C calibration (development data only; frozen P2-G and P3-R artifacts are read, never modified).

python experiments/p3c/calib.py capacity --ctx 8192|16384|32768 [--reps 2]
    Prompt-cache capacity per loaded context with realistic requests (max_tokens 128, single user message):
    prime A, send k distinct prompts of the same size, probe A. Model is loaded fresh at the given context.
python experiments/p3c/calib.py fit
    Writes results/p3c/calibration.json:
      * capacity: RecordLRU budget (MiB) per loaded context, chosen by exact-match on the capacity runs; checked on
        the P3-R dev R4 traces (32K) as a separate development workload
      * cached-prefix TTFT correction to the frozen P2-G cost model, fitted on P3-R dev (R3 + R4) and validated on
        the capacity runs (separate dev workload)
      * transient-memory and available-memory-drawdown models from P3-R dev R3 (cold, loaded 32K)
      * fixed resource limits (prompt-length cap, headroom rule)
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
import uuid
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.runtime import monitor as mon  # noqa: E402
from adaptive_memory.runtime import resource_monitor as R  # noqa: E402
from adaptive_memory.runtime.cache_state import RecordLRUEstimator  # noqa: E402
from adaptive_memory.runtime.cost_model import CachedCostModel  # noqa: E402

OUT = ROOT / "results" / "p3c"
_spec = importlib.util.spec_from_file_location("p3r_run", ROOT / "experiments/p3r/run.py")
P3R = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P3R)

KS = [4, 5, 6, 7, 8, 9, 10, 12]
QUESTION = "Question: What is the first topic discussed in the text above? Answer in one sentence."


def capacity(ctx: int, reps: int):
    rcfg, client, tok = P3R.clients()
    out = OUT / "capacity"
    out.mkdir(parents=True, exist_ok=True)
    tag = f"ctx{ctx}"
    raw = out / f"raw_{tag}.jsonl"
    if (out / f"annotated_{tag}.jsonl").exists():
        raise SystemExit(f"{tag} already complete")
    ld = P3R.load_model(ctx)
    pf = P3R.preflight(client, ctx_min=ctx)
    (out / f"preflight_{tag}.json").write_text(json.dumps({"load": ld, "preflight": pf}, indent=1, default=str))
    if not pf["ok"]:
        raise SystemExit(f"preflight failed: {pf}")
    size = {8192: "1024", 16384: "2048", 32768: "4096"}[ctx]
    body = json.loads((ROOT / "datasets/p3r/ctx_bank.json").read_text())[size]
    guard = mon.SafetyGuard(rcfg["safety"])
    f = open(raw, "w")

    def go(content, **meta):
        if (r := guard.check()):
            raise SystemExit(f"SAFETY ABORT: {r}")
        r = P3R.request(client, tok, content)
        f.write(json.dumps({"ctx": ctx, **meta, **r, **mon.power_record()}) + "\n"); f.flush()
        return r

    try:
        for rep in range(reps):
            for k in KS:
                nA = uuid.uuid4().hex[:12]
                A = f"Conversation {nA}\n\n{body}\n\n{QUESTION}"
                go(A, rep=rep, k=k, kind="prime", nonce=nA)
                for j in range(k):
                    n = uuid.uuid4().hex[:12]
                    go(f"Conversation {n}\n\n{body}\n\n{QUESTION}", rep=rep, k=k, kind="other", j=j, nonce=n)
                go(A, rep=rep, k=k, kind="probe", nonce=nA)
                print(f"ctx {ctx} rep {rep} k {k} done", flush=True)
    finally:
        f.close()
    time.sleep(3)
    P3R.annotate(out, tag, raw.name)


# ------------------------------------------------------------------ fitting (dev only)
def _rows(p):
    return [json.loads(l) for l in open(p)] if Path(p).exists() else []


def est_exact(rows, budget):
    """Replay a sequential trace through RecordLRU; exact-match share and per-row predictions."""
    e = RecordLRUEstimator(budget_mib=budget)
    ok, n, preds = 0, 0, []
    for r in rows:
        p = e.predict_keys(r["ck"])
        e.observe_keys(r["ck"])
        preds.append(p)
        if r.get("rt_cached") is not None and r.get("prompt_token_match", True):
            n += 1
            ok += p == r["rt_cached"]
    return (ok / n if n else None), preds


def fit():
    P2G = json.loads((ROOT / "results/p2g/frozen_model.json").read_text())
    base = CachedCostModel("p2g", tuple(P2G["cost_model"]["features"]), tuple(P2G["cost_model"]["coef"]), 0, 0)
    res = {"fitted_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "data": "development only"}

    # ---- capacity per loaded context
    grid = list(range(64, 4001, 8))
    cap = {}
    for ctx in (8192, 16384, 32768):
        rows = _rows(OUT / "capacity" / f"annotated_ctx{ctx}.jsonl")
        if not rows:
            continue
        sc = {b: est_exact(rows, b)[0] for b in grid}
        probes = [r for r in rows if r["kind"] == "probe"]
        best = max(sc.values())
        arg = [b for b, v in sc.items() if v == best]
        cap[str(ctx)] = {"n_rows": len(rows), "best_exact": best, "argmax_range_mib": [min(arg), max(arg)],
                         "budget_mib": float(np.median(arg)),
                         "probe_survival": [{"k": r["k"], "rep": r["rep"], "cached": r.get("rt_cached"),
                                             "prompt": r.get("prompt_tokens")} for r in probes],
                         "exact_at_p2g_1600": sc.get(1600), "exact_at_source_1792": sc.get(1792)}
    # budget(ctx) = beta * engine desired budget (desired_gib = 1.75 * ctx / 32768, from the server log)
    if cap:
        ratios = [v["budget_mib"] / (1792.0 * int(c) / 32768) for c, v in cap.items()]
        res["capacity"] = {"per_ctx": cap, "beta_vs_engine_budget": float(np.median(ratios)),
                           "rule": "budget_mib(ctx) = beta * 1792 * ctx / 32768"}
        # separate dev check: P3-R dev R4 traces (32K load), chron + rel, max_tokens 128
        r4 = sorted(_rows(ROOT / "results/p3r/r4_dev/annotated_dev.jsonl"), key=lambda r: r["wall_start"])
        b32 = cap.get("32768", {}).get("budget_mib")
        res["capacity"]["check_p3r_dev_r4"] = {"p2g_1600": est_exact(r4, 1600.0)[0],
                                               "calibrated": est_exact(r4, b32)[0] if b32 else None, "n": len(r4)}

    # ---- cached-prefix TTFT correction (P3-R dev R3 + R4), validated on the capacity runs
    fit_rows = [r for r in _rows(ROOT / "results/p3r/r4_dev/annotated_dev.jsonl") + _rows(ROOT / "results/p3r/r3_dev/annotated_dev.jsonl")
                if r.get("rt_cached") is not None and r.get("ttft_s") and not r.get("error")]
    val_rows = [r for c in (8192, 16384, 32768) for r in _rows(OUT / "capacity" / f"annotated_ctx{c}.jsonl")
                if r.get("rt_cached") is not None and r.get("ttft_s") and not r.get("error")]

    def feats(rows):
        P = np.array([r["prompt_tokens"] for r in rows], float)
        C = np.array([r["rt_cached"] for r in rows], float)
        y = np.array([r["ttft_s"] for r in rows], float)
        return P, C, y, base.predict_many(P, C)

    P, C, y, p0 = feats(fit_rows)
    m = C > 0
    X = np.c_[np.ones(m.sum()), C[m] / 1e3, (P[m] - C[m]) / 1e3]
    d, *_ = np.linalg.lstsq(X, y[m] - p0[m], rcond=None)
    corr = {"form": "TTFT = P2G(P, C) + [C > 0] * (d0 + d1 * C/1e3 + d2 * U/1e3)", "d": [float(x) for x in d],
            "n_fit_cached": int(m.sum()), "n_fit_cold": int((~m).sum())}

    def evaluate(rows):
        P, C, y, p0 = feats(rows)
        m = C > 0
        p1 = p0 + m * (d[0] + d[1] * C / 1e3 + d[2] * (P - C) / 1e3)
        out = {}
        for name, mask in (("cached", m), ("cold", ~m), ("all", np.ones_like(m))):
            if mask.sum():
                out[name] = {"n": int(mask.sum()), "mae_frozen": float(np.mean(np.abs(p0[mask] - y[mask]))),
                             "mae_corrected": float(np.mean(np.abs(p1[mask] - y[mask]))),
                             "bias_frozen": float(np.mean(y[mask] - p0[mask])),
                             "bias_corrected": float(np.mean(y[mask] - p1[mask]))}
        return out

    trend = {}
    for c in (8192, 16384, 32768):
        rr = sorted(_rows(OUT / "capacity" / f"annotated_ctx{c}.jsonl"), key=lambda r: r["wall_start"])
        cold = [r for r in rr if r.get("rt_cached") == 0 and r.get("ttft_s")]
        if cold:
            y = [r["ttft_s"] for r in cold]
            trend[str(c)] = {"median_first15_s": float(np.median(y[:15])), "median_rest_s": float(np.median(y[15:])),
                             "pred_p2g_s": float(base.predict(int(np.median([r["prompt_tokens"] for r in cold])), 0)),
                             "tpot_first15_ms": float(np.median([r["tpot_s"] for r in cold[:15] if r["tpot_s"]]) * 1e3),
                             "tpot_rest_ms": float(np.median([r["tpot_s"] for r in cold[15:] if r["tpot_s"]]) * 1e3)}
    corr["cold_prefill_slowdown_capacity_runs"] = {
        "per_ctx": trend,
        "note": "back-to-back cold prefills slowed ~30% after ~15 requests and then plateaued (TPOT flat, no "
                "thermal warning recorded); onset coincides with the prompt cache reaching its budget. Cause not "
                "separable here (sustained-load throttling vs cache eviction/writes). Handled online by the "
                "controller's drift scale on uncached work (CorrectedTTFT)."}
    corr["fit_eval"] = evaluate(fit_rows)
    corr["validation_capacity_runs"] = evaluate(val_rows) if val_rows else None
    res["cost_correction"] = corr

    # ---- memory headroom from P3-R dev R3 (loaded 32K; cold and cached)
    r3 = json.loads((ROOT / "results/p3r/analysis_dev.json").read_text())["r3"]
    tab = [v for v in r3["table"].values() if v["ctx"] == 32768]
    raw3 = _rows(ROOT / "results/p3r/r3_dev/raw_dev.jsonl")
    drops = []
    for r in raw3:
        pre = (r.get("pre") or {}).get("available_mb")
        amin = (r.get("win") or {}).get("available_mb_min")
        if r.get("kind") == "req" and pre and amin and r.get("ctx") == 32768:
            drops.append((r["L"], r["phase"], pre - amin))
    out_mem = {"transient_slope_cold_mb_per_1k": r3["transient_slope_mb_per_1k_cold"],
               "transient_slope_cached_mb_per_1k": r3["transient_slope_mb_per_1k_cached"]}
    if drops:
        Ls = np.array([d[0] for d in drops if d[1] == "cold"], float)
        Ds = np.array([d[2] for d in drops if d[1] == "cold"], float)
        A = np.c_[np.ones_like(Ls), Ls / 1e3]
        c, *_ = np.linalg.lstsq(A, Ds, rcond=None)
        resid = Ds - A @ c
        out_mem["available_drop_cold"] = {"intercept_mb": float(c[0]), "slope_mb_per_1k": float(c[1]),
                                          "resid_sd_mb": float(np.std(resid)), "max_obs_mb": float(Ds.max()), "n": int(len(Ds))}
    out_mem["table_32k"] = [{k: v[k] for k in ("L", "phase", "transient_mb", "available_min_mb")} for v in tab]
    res["memory"] = out_mem

    # ---- fixed resource limits (conservative; no live resource signal is used for control, P3-R G-R1)
    TRANSIENT_HELDOUT_SLOPE = 112.0      # MB per 1K prompt tokens, P3-R held-out R3 (report); kept as measured
    TRANSIENT_HELDOUT_INTERCEPT = 794.0
    FLOOR, FACTOR, A_MIN = 2600.0, 1.25, 5000.0
    # Largest prompt whose cold transient (x safety factor) keeps available memory above the floor when the run
    # starts at the preflight minimum; rounded down to 500 tokens and never above the largest length measured (16,324).
    p_max = (A_MIN - FLOOR) / FACTOR
    l_max = int(min(16000, ((p_max - TRANSIENT_HELDOUT_INTERCEPT) / TRANSIENT_HELDOUT_SLOPE * 1000) // 500 * 500))
    res["limits"] = {
        "max_prompt_tokens": l_max,
        "transient_mb": {"intercept": TRANSIENT_HELDOUT_INTERCEPT, "slope_per_1k": TRANSIENT_HELDOUT_SLOPE,
                         "source": "P3-R held-out R3 cold fit (reports/P3R_dynamic_resource_pressure.md)"},
        "floor_available_mb": FLOOR, "safety_factor": FACTOR, "preflight_min_available_mb": A_MIN,
        "derivation": "max_prompt_tokens = largest P (multiple of 500, <= 16000) with A_MIN - FACTOR * "
                      "(794 + 112 * P/1000) >= FLOOR",
        "dispatch_guard": "before every request (all strategies): available_mb_now - FACTOR * transient_mb(P) >= FLOOR; "
                          "adaptive: drop to a smaller feasible candidate; fixed strategies and adaptive with no "
                          "feasible candidate: wait 5 s and re-check (3 times), then skip the turn (logged)",
        "note": "available memory is read once before dispatch as a coarse guard, not as a control signal (P3-R G-R1)",
        "check_available_drop_model": "P3-R dev R3 available drawdown (cold) is below the transient footprint at every "
                                      "length; see memory.available_drop_cold",
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "calibration.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "memory"}, indent=1)[:4000])
    print(json.dumps(res["memory"].get("available_drop_cold"), indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["capacity", "fit"])
    ap.add_argument("--ctx", type=int, default=32768)
    ap.add_argument("--reps", type=int, default=2)
    a = ap.parse_args()
    capacity(a.ctx, a.reps) if a.stage == "capacity" else fit()


if __name__ == "__main__":
    main()
