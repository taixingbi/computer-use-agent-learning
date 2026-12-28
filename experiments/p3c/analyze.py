"""P3-C analysis (frozen before the held-out run).

python experiments/p3c/analyze.py dev|heldout|dev_smoke

Unit of analysis: the *persona session* (10 turns); clusters for inference: the *unit* (a single persona, or an
interleaved pair). Every persona runs every strategy, so all comparisons are paired.

Primary (gated) comparisons: adaptive vs `full` (fixed full-evidence chronological) and adaptive vs `topk`.
  * Session latency = sum over the persona's 10 turns of (retrieval + selection + E2E) seconds.
    Statistic: geometric-mean ratio adaptive / baseline over personas; 95% CI by unit-cluster bootstrap (5,000).
    Test: exact sign-flip permutation on unit means of the log ratio; Holm over the 2 baselines.
  * Accuracy = strict LongMemEval score per turn (all 10 turns graded), mean per persona.
    Statistic: mean paired difference adaptive - baseline; 95% CI by unit-cluster bootstrap.
    Non-inferiority margin: -5 percentage points (lower CI bound must exceed -0.05).
Gate (revised after the dev run, before the freeze; the draft gate and its dev outcome are kept in the protocol):
  C1 vs topk : session-latency ratio upper CI < 1 and Holm p < 0.05, AND accuracy difference lower CI > -0.05
  C2 vs full : accuracy difference lower CI > 0, AND session-latency ratio upper CI <= 1.10
  C3 safety  : 0 SafetyGuard aborts, 0 prompts above the cap, 0 integrity violations (all strategies)
  (Holm over the 2 latency tests; accuracy CIs are 95% unit-cluster bootstrap.)
Decision (exhaustive): C3 fails -> NO-GO; else C1 and C2 -> GO; else exactly one of C1, C2 -> CONDITIONAL GO;
else -> NO-GO for the adaptive controller (keep the best fixed strategy).
Secondary (not gated): all metrics per strategy, adaptive vs compact/hybrid/stable, single vs interleaved, by turn
kind (first/repeat/return), estimator exact match (calibrated vs P2-G 1,600 MiB), cost-model MAE (frozen P2-G vs
corrected), controller decision mix, footprint, retrieval overhead.
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.runtime.cache_state import RecordLRUEstimator  # noqa: E402
from adaptive_memory.runtime.cost_model import CachedCostModel  # noqa: E402

OUT = ROOT / "results" / "p3c"
FIG = ROOT / "reports" / "figures" / "p3c"
STRATS = ["topk", "full", "compact", "hybrid", "stable", "adaptive"]
PRIMARY = ["full", "topk"]
SECONDARY = ["compact", "hybrid", "stable"]
B = 5000
NI_MARGIN = -0.05


def holm(ps):
    order = np.argsort(ps)
    out, run = [0.0] * len(ps), 0.0
    for r, i in enumerate(order):
        run = max(run, min(1.0, (len(ps) - r) * ps[i]))
        out[i] = run
    return out


def sign_flip_p(x):
    x = np.asarray(x, float)
    n = len(x)
    obs = abs(x.mean())
    if n <= 20:
        signs = ((np.arange(2 ** n)[:, None] >> np.arange(n)) & 1) * 2 - 1
        return float(np.mean(np.abs((signs * x).mean(1)) >= obs - 1e-12))
    rng = np.random.default_rng(0)
    s = rng.choice([-1, 1], size=(200000, n))
    return float(np.mean(np.abs((s * x).mean(1)) >= obs - 1e-12))


def cluster_boot(vals, clusters, stat=np.mean, seed=0):
    vals, clusters = np.asarray(vals, float), np.asarray(clusters)
    uc = np.unique(clusters)
    idx = {c: np.where(clusters == c)[0] for c in uc}
    rng = np.random.default_rng(seed)
    bs = [stat(np.concatenate([vals[idx[c]] for c in rng.choice(uc, len(uc))])) for _ in range(B)]
    return float(np.quantile(bs, .025)), float(np.quantile(bs, .975))


def load(tag):
    d = OUT / tag
    rows = [json.loads(l) for l in open(d / f"annotated_{tag}.jsonl")]
    skp = d / f"skipped_{tag}.jsonl"
    skipped = [json.loads(l) for l in open(skp)] if skp.exists() else []
    status = json.loads((d / "status.json").read_text())
    return rows, skipped, status


def pct(x, q):
    x = [v for v in x if v is not None]
    return float(np.percentile(x, q)) if x else None


def sessions(rows):
    """(persona, strategy) -> dict of session metrics."""
    g = defaultdict(list)
    for r in rows:
        g[(r["persona"], r["strategy"])].append(r)
    out = {}
    for k, v in g.items():
        v.sort(key=lambda r: r["turn"])
        out[k] = {"unit": v[0]["unit"], "mode": v[0]["mode"], "n": len(v),
                  "latency_s": sum((r["retrieval_s"] or 0) + (r["select_s"] or 0) + (r["e2e_s"] or 0) for r in v),
                  "e2e_s": sum(r["e2e_s"] or 0 for r in v), "ttft_s": sum(r["ttft_s"] or 0 for r in v),
                  "acc": float(np.mean([bool(r["strict"]) for r in v])),
                  "acc_norm": float(np.mean([bool(r["normalized"]) for r in v])),
                  "abst": float(np.mean([bool(r["abstained"]) for r in v])),
                  "coverage": float(np.mean([r["coverage"] for r in v if r["coverage"] is not None])) if any(r["coverage"] is not None for r in v) else None}
    return out


def compare(S, a, b, units_of):
    ps = sorted({p for (p, s) in S if s == a} & {p for (p, s) in S if s == b})
    lr = np.array([np.log(S[(p, a)]["latency_s"] / S[(p, b)]["latency_s"]) for p in ps])
    da = np.array([S[(p, a)]["acc"] - S[(p, b)]["acc"] for p in ps])
    cl = np.array([units_of[p] for p in ps])
    unit_means = [lr[cl == u].mean() for u in np.unique(cl)]
    lo, hi = cluster_boot(lr, cl)
    alo, ahi = cluster_boot(da, cl, seed=1)
    cov = [(S[(p, a)]["coverage"] or 0) - (S[(p, b)]["coverage"] or 0) for p in ps]
    return {"n_personas": len(ps), "n_units": int(len(np.unique(cl))),
            "latency_ratio": float(np.exp(lr.mean())), "latency_ci95": [float(np.exp(lo)), float(np.exp(hi))],
            "latency_p_signflip": sign_flip_p(unit_means),
            "mean_latency_s": [float(np.mean([S[(p, a)]["latency_s"] for p in ps])), float(np.mean([S[(p, b)]["latency_s"] for p in ps]))],
            "acc_diff": float(da.mean()), "acc_ci95": [alo, ahi], "acc": [float(np.mean([S[(p, a)]["acc"] for p in ps])), float(np.mean([S[(p, b)]["acc"] for p in ps]))],
            "noninferior": bool(alo > NI_MARGIN), "coverage_diff": float(np.mean(cov))}


def analyze(tag):
    rows, skipped, status = load(tag)
    cal = json.loads((OUT / "calibration.json").read_text())
    res = {"tag": tag, "n_rows": len(rows), "n_skipped": len(skipped),
           "errors": sum(1 for r in rows if r.get("error")), "prompt_token_mismatch": sum(1 for r in rows if not r.get("prompt_token_match")),
           "unaligned": sum(1 for r in rows if r.get("rt_cached") is None), "power": dict(Counter(r.get("power_source") for r in rows)),
           "battery_min": min((r.get("battery_pct") or 100) for r in rows) if rows else None,
           "low_power_rows": sum(1 for r in rows if r.get("low_power_mode")),
           "safety_aborts": [e for e in status["events"] if e.get("event") == "safety_abort"],
           "over_cap": sum(1 for r in rows if r.get("over_cap")),
           "integrity_violations": sum(len(r.get("integrity") or []) for r in rows),
           "guard_waits": sum(r.get("guard_waits") or 0 for r in rows),
           "truncated": sum(1 for r in rows if r.get("finish_reason") == "length"),
           "cap": cal["limits"]["max_prompt_tokens"]}
    units_of = {r["persona"]: r["unit"] for r in rows}

    # ---- per-strategy descriptives
    per = {}
    for s in STRATS:
        v = [r for r in rows if r["strategy"] == s]
        if not v:
            continue
        P = sum(r["prompt_tokens"] or 0 for r in v)
        per[s] = {"n": len(v), "acc": float(np.mean([bool(r["strict"]) for r in v])),
                  "acc_normalized": float(np.mean([bool(r["normalized"]) for r in v])),
                  "incorrect_abstention": float(np.mean([bool(r["abstained"]) for r in v])),
                  "coverage": float(np.mean([r["coverage"] for r in v if r["coverage"] is not None])),
                  "acc_by_kind": {k: float(np.mean([bool(r["strict"]) for r in v if r["kind"] == k])) for k in ("first", "repeat", "return")},
                  "ttft_p50": pct([r["ttft_s"] for r in v], 50), "ttft_p95": pct([r["ttft_s"] for r in v], 95),
                  "e2e_p50": pct([r["e2e_s"] for r in v], 50), "e2e_p95": pct([r["e2e_s"] for r in v], 95),
                  "retrieval_s_mean": float(np.mean([r["retrieval_s"] for r in v])), "select_s_mean": float(np.mean([r["select_s"] for r in v])),
                  "prompt_tokens_mean": float(np.mean([r["prompt_tokens"] or 0 for r in v])),
                  "prompt_tokens_max": int(max(r["prompt_tokens"] or 0 for r in v)),
                  "cached_ratio": float(sum(r["rt_cached"] or 0 for r in v) / P) if P else None,
                  "footprint_max_mb": pct([(r.get("res") or {}).get("llm_footprint_mb_max") for r in v], 100),
                  "footprint_p95_mb": pct([(r.get("res") or {}).get("llm_footprint_mb_max") for r in v], 95),
                  "available_min_mb": pct([(r.get("res") or {}).get("available_mb_min") for r in v], 0),
                  "by_mode": {}}
        for m in ("single", "interleaved"):
            vm = [r for r in v if r["mode"] == m]
            if vm:
                Pm = sum(r["prompt_tokens"] or 0 for r in vm)
                per[s]["by_mode"][m] = {"acc": float(np.mean([bool(r["strict"]) for r in vm])), "ttft_p50": pct([r["ttft_s"] for r in vm], 50),
                                        "ttft_p95": pct([r["ttft_s"] for r in vm], 95), "cached_ratio": float(sum(r["rt_cached"] or 0 for r in vm) / Pm) if Pm else None}
    res["per_strategy"] = per
    S = sessions(rows)
    res["session_latency_mean_s"] = {s: float(np.mean([v["latency_s"] for (p, ss), v in S.items() if ss == s])) for s in per}

    # ---- primary comparisons and gate
    cmp_ = {b: compare(S, "adaptive", b, units_of) for b in PRIMARY + SECONDARY if b in per and "adaptive" in per}
    ph = holm([cmp_[b]["latency_p_signflip"] for b in PRIMARY if b in cmp_])
    for b, p in zip([b for b in PRIMARY if b in cmp_], ph):
        cmp_[b]["latency_p_holm"] = p
    res["comparisons"] = cmp_
    by_mode = {}
    for m in ("single", "interleaved"):
        Sm = {k: v for k, v in S.items() if v["mode"] == m}
        if Sm:
            by_mode[m] = {b: compare(Sm, "adaptive", b, units_of) for b in PRIMARY if b in per}
    res["comparisons_by_mode"] = by_mode
    if all(b in cmp_ for b in PRIMARY):
        t, f = cmp_["topk"], cmp_["full"]
        c1 = t["latency_ci95"][1] < 1 and t["latency_p_holm"] < 0.05 and t["acc_ci95"][0] > NI_MARGIN
        c2 = f["acc_ci95"][0] > 0 and f["latency_ci95"][1] <= 1.10
        c3 = not res["safety_aborts"] and res["over_cap"] == 0 and res["integrity_violations"] == 0
        dec = ("NO-GO (safety)" if not c3 else "GO" if (c1 and c2) else "CONDITIONAL GO" if (c1 or c2)
               else "NO-GO for the adaptive controller")
        # draft gate (pre-dev; not used for the decision, reported for transparency)
        draft_c1 = all(cmp_[b]["latency_ci95"][1] < 1 and cmp_[b]["latency_p_holm"] < 0.05 for b in PRIMARY)
        draft_c2 = all(cmp_[b]["noninferior"] for b in PRIMARY)
        res["gate"] = {"C1_vs_topk": c1, "C2_vs_full": c2, "C3_safety": c3, "decision": dec,
                       "draft_gate": {"C1_faster_than_both": draft_c1, "C2_noninferior_both": draft_c2}}

    # ---- adaptive decisions, estimator and cost model
    ad = [r for r in rows if r["strategy"] == "adaptive" and r.get("decision")]
    if ad:
        res["adaptive_choices"] = dict(Counter(r["decision"]["cand"] for r in ad))
        res["adaptive_choices_by_turn"] = {t: dict(Counter(r["decision"]["cand"] for r in ad if r["turn"] == t)) for t in range(10)}
        res["adaptive_choices_by_mode"] = {m: dict(Counter(r["decision"]["cand"] for r in ad if r["mode"] == m)) for m in ("single", "interleaved")}
        ok = [r for r in ad if r.get("rt_cached") is not None]
        res["online_estimator_exact"] = float(np.mean([r["decision"]["C_pred"] == r["rt_cached"] for r in ok])) if ok else None
        res["online_cost_mae_s"] = float(np.mean([abs(r["decision"]["cost"] - r["ttft_s"]) for r in ok])) if ok else None
    # offline replay per (unit, strategy) session, in send order
    budget = cal["capacity"]["per_ctx"]["32768"]["budget_mib"]
    exact = {"calibrated": [], "p2g_1600": []}
    g = defaultdict(list)
    for r in rows:
        g[(r["unit"], r["strategy"])].append(r)
    for v in g.values():
        v.sort(key=lambda r: r["wall_start"])
        for name, bud in (("calibrated", budget), ("p2g_1600", 1600.0)):
            e = RecordLRUEstimator(budget_mib=bud)
            for r in v:
                p = e.predict_keys(r["ck"]); e.observe_keys(r["ck"])
                if r.get("rt_cached") is not None:
                    exact[name].append(p == r["rt_cached"])
    res["estimator_exact"] = {k: float(np.mean(v)) if v else None for k, v in exact.items()}
    P2G = json.loads((ROOT / "results/p2g/frozen_model.json").read_text())
    base = CachedCostModel("p2g", tuple(P2G["cost_model"]["features"]), tuple(P2G["cost_model"]["coef"]), 0, 0)
    d0, d1, d2 = cal["cost_correction"]["d"]
    ok = [r for r in rows if r.get("rt_cached") is not None and r.get("ttft_s")]
    Pp = np.array([r["prompt_tokens"] for r in ok], float); Cc = np.array([r["rt_cached"] for r in ok], float)
    y = np.array([r["ttft_s"] for r in ok], float)
    p0 = base.predict_many(Pp, Cc)
    p1 = p0 + (Cc > 0) * (d0 + d1 * Cc / 1e3 + d2 * (Pp - Cc) / 1e3)
    cm = {}
    for nm, m in (("cached", Cc > 0), ("cold", Cc == 0), ("all", np.ones(len(y), bool))):
        if m.sum():
            cm[nm] = {"n": int(m.sum()), "mae_frozen": float(np.mean(np.abs(p0[m] - y[m]))), "mae_corrected": float(np.mean(np.abs(p1[m] - y[m]))),
                      "bias_frozen": float(np.mean(y[m] - p0[m])), "bias_corrected": float(np.mean(y[m] - p1[m]))}
    res["cost_model"] = cm
    return res, rows, S


def figures(tag, res, rows, S):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    FIG.mkdir(parents=True, exist_ok=True)
    col = {"topk": "#257de0", "full": "#f47230", "compact": "#00b894", "hybrid": "#f2a600", "stable": "#ee7fac", "adaptive": "#008a17"}
    ink, grid = "#333333", "#e5e5e5"
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": ink, "axes.labelcolor": ink, "xtick.color": ink, "ytick.color": ink})
    per = res["per_strategy"]
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    for s in per:
        lat = [v["latency_s"] for (p, ss), v in S.items() if ss == s]
        acc = [v["acc"] for (p, ss), v in S.items() if ss == s]
        ax[0].scatter(np.mean(lat), np.mean(acc), s=70, color=col[s], edgecolor="white", linewidth=2, zorder=3)
        ax[0].annotate(s, (np.mean(lat), np.mean(acc)), xytext=(6, 4), textcoords="offset points", color=ink)
    ax[0].set_xlabel("Mean session latency (s, 10 turns incl. retrieval)"); ax[0].set_ylabel("Strict accuracy (mean over turns)")
    ax[0].set_title("Quality vs session latency")
    for s in per:
        t = sorted({r["turn"] for r in rows})
        med = [np.median([r["ttft_s"] for r in rows if r["strategy"] == s and r["turn"] == i]) for i in t]
        ax[1].plot(t, med, "-o", color=col[s], lw=2, ms=4, label=s)
    ax[1].set_xlabel("Turn"); ax[1].set_ylabel("Median TTFT (s)"); ax[1].set_title("TTFT by turn"); ax[1].legend(frameon=False, ncol=2)
    for a in ax:
        a.grid(True, color=grid, lw=0.6); a.set_axisbelow(True)
        for sp in ("top", "right"):
            a.spines[sp].set_visible(False)
    fig.tight_layout(); fig.savefig(FIG / f"quality_latency_{tag}.png", dpi=150); plt.close(fig)
    # cached ratio by turn, per mode
    fig, ax = plt.subplots(1, 2, figsize=(11, 3.8), sharey=True)
    for j, m in enumerate(("single", "interleaved")):
        for s in per:
            t = list(range(10))
            vals = []
            for i in t:
                v = [r for r in rows if r["strategy"] == s and r["turn"] == i and r["mode"] == m]
                P = sum(r["prompt_tokens"] or 0 for r in v)
                vals.append(sum(r["rt_cached"] or 0 for r in v) / P if P else np.nan)
            ax[j].plot(t, vals, "-o", color=col[s], lw=2, ms=4, label=s)
        ax[j].set_title(f"Cached-token share by turn ({m})"); ax[j].set_xlabel("Turn")
        ax[j].grid(True, color=grid, lw=0.6); ax[j].set_axisbelow(True)
        for sp in ("top", "right"):
            ax[j].spines[sp].set_visible(False)
    ax[0].set_ylabel("Server-reported cached / prompt tokens"); ax[1].legend(frameon=False, ncol=2)
    fig.tight_layout(); fig.savefig(FIG / f"cached_by_turn_{tag}.png", dpi=150); plt.close(fig)


def brief(res):
    keys = ["n_rows", "n_skipped", "errors", "prompt_token_mismatch", "unaligned", "power", "over_cap", "integrity_violations", "guard_waits", "truncated"]
    print({k: res[k] for k in keys})
    for s, v in res["per_strategy"].items():
        print(f"{s:8s} acc {v['acc']:.3f} cov {v['coverage']:.2f} abst {v['incorrect_abstention']:.2f} ttft p50/p95 {v['ttft_p50']:.2f}/{v['ttft_p95']:.2f} "
              f"e2e p50 {v['e2e_p50']:.2f} P {v['prompt_tokens_mean']:.0f}/{v['prompt_tokens_max']} cached {v['cached_ratio']:.2f} retr {v['retrieval_s_mean']:.3f} "
              f"fp {v['footprint_max_mb']} sess {res['session_latency_mean_s'][s]:.1f}")
    for b, c in res["comparisons"].items():
        print(f"adaptive vs {b:8s} lat {c['latency_ratio']:.3f} [{c['latency_ci95'][0]:.3f},{c['latency_ci95'][1]:.3f}] p {c['latency_p_signflip']:.4f} "
              f"pH {c.get('latency_p_holm', float('nan')):.4f} acc {c['acc_diff']:+.3f} [{c['acc_ci95'][0]:+.3f},{c['acc_ci95'][1]:+.3f}] NI {c['noninferior']}")
    print("gate", res.get("gate"))
    print("choices", res.get("adaptive_choices"), "online est", res.get("online_estimator_exact"), "online cost mae", res.get("online_cost_mae_s"))
    print("estimator", res["estimator_exact"], "cost", {k: (round(v["mae_frozen"], 3), round(v["mae_corrected"], 3)) for k, v in res["cost_model"].items()})


def main():
    tag = sys.argv[1]
    res, rows, S = analyze(tag)
    (OUT / f"analysis_{tag}.json").write_text(json.dumps(res, indent=1, default=str))
    figures(tag, res, rows, S)
    brief(res)


if __name__ == "__main__":
    main()
