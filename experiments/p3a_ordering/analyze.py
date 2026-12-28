"""P3-A analysis (statistics and gate criteria fixed before the held-out run; see docs/P3A_PROTOCOL.md).

python experiments/p3a_ordering/analyze.py dev|heldout

Quality (graded rows; one graded question per user):
  primary   strict accuracy on answerable questions, per regime x ordering
  paired    each ordering vs chron (reference = P2-B ordering): exact McNemar, Holm over the 4 comparisons per regime;
            bootstrap 95% CI of the accuracy difference (resampling questions = users = clusters)
  omnibus   Cochran's Q over the 5 orderings per regime
  margin    "no meaningful loss" only if the CI lower bound of (ordering - reference) > -0.05
  secondary normalized accuracy; incorrect-abstention rate (answerable); correct abstention (dev only: held-out has none)
  position  accuracy by relative position of the first answer-bearing round in the raw block (thirds)
  coverage  share of answer-bearing rounds included (identical across orderings by construction; verified)
Latency (all rows):
  session latency = sum over the 3 queries of (query embedding + context build + E2E); paired per user and regime
  vs rel (dynamic baseline): mean difference with bootstrap CI over users; TTFT and E2E P50/P95; measured cached
  tokens (server log); P2-G record-LRU estimator exact-match vs measured cached tokens (replayed from an empty state)
Power: power source is a covariate. Latency comparisons are reported pooled AND restricted to sessions whose 3
requests share one power source (AC-only, battery-only); quality is not power-dependent (deterministic decoding).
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

OUT = ROOT / "results" / "p3a"
ORD = ["rel", "chron", "stable", "spds", "rev"]
REG = ["retrieved", "full"]
MARGIN = 0.05
P2G_BUDGET = 1600.0


def mcnemar(a, b):
    """Exact two-sided McNemar on paired booleans. Returns (n10, n01, p)."""
    n10 = sum(x and not y for x, y in zip(a, b)); n01 = sum(y and not x for x, y in zip(a, b))
    n = n10 + n01
    if n == 0:
        return n10, n01, 1.0
    k = min(n10, n01)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n * 2
    return n10, n01, min(1.0, p)


def holm(ps):
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    adj, run = [0.0] * len(ps), 0.0
    for r, i in enumerate(order):
        run = max(run, min(1.0, (len(ps) - r) * ps[i]))
        adj[i] = run
    return adj


def cochran_q(mat):
    """mat: n x k booleans. Q statistic and p (chi-square, df = k-1; closed form for even df, else normal approx)."""
    X = np.asarray(mat, int)
    if X.ndim != 2 or X.shape[0] == 0:
        return float("nan"), float("nan")
    k = X.shape[1]
    C, R, N = X.sum(0), X.sum(1), X.sum()
    den = k * N - (R ** 2).sum()
    if den == 0:
        return 0.0, 1.0
    Q = (k - 1) * (k * (C ** 2).sum() - N ** 2) / den
    df = k - 1
    if df % 2 == 0:
        x = Q / 2
        p = math.exp(-x) * sum(x ** i / math.factorial(i) for i in range(df // 2))
    else:
        p = float("nan")
    return float(Q), float(p)


def boot_ci(diff_fn, n, B=5000, seed=0):
    rng = np.random.default_rng(seed)
    vals = [diff_fn(rng.integers(0, n, n)) for _ in range(B)]
    return [float(np.quantile(vals, .025)), float(np.quantile(vals, .975))]


def q(v, p):
    v = [x for x in v if x is not None]
    return float(np.quantile(v, p)) if v else None


def analyze(split):
    tag = split
    rows = [json.loads(l) for l in open(OUT / tag / f"annotated_{tag}.jsonl")]
    rows.sort(key=lambda r: r["wall_start"])
    res = {"split": split, "n_rows": len(rows), "errors": sum(bool(r["error"]) for r in rows),
           "prompt_token_mismatch": sum(not r["prompt_token_match"] for r in rows),
           "unaligned": sum(r.get("rt_cached") is None for r in rows),
           "power_rows": dict(sorted(defaultdict(int, {k: sum(r["power_source"] == k for r in rows)
                                                       for k in {r["power_source"] for r in rows}}).items())),
           "battery_min_pct": min((r["battery_pct"] for r in rows if r["battery_pct"] is not None), default=None),
           "low_power_mode_rows": sum((r.get("low_power_mode") or 0) == 1 for r in rows)}
    G = [r for r in rows if r["graded"]]
    users = sorted({r["user"] for r in G})
    res["n_users"] = len(users)
    acc = {}
    for reg in REG:
        g = {(r["user"], r["ordering"]): r for r in G if r["regime"] == reg}
        ans = [u for u in users if not g[(u, "chron")]["abs"]]
        absq = [u for u in users if g[(u, "chron")]["abs"]]
        R = {"n_answerable": len(ans), "n_abstention": len(absq), "by_ordering": {}, "vs_chron": {}, "vs_rel": {}}
        for o in ORD:
            s = [g[(u, o)]["strict"] for u in ans]
            nz = [g[(u, o)]["normalized"] for u in ans]
            ia = [bool(g[(u, o)].get("abstained")) for u in ans]
            ca = [g[(u, o)]["strict"] for u in absq]
            cov = [sum(x for x in (g[(u, o)]["raw_has_answer"] or [])) / max(1, g[(u, o)]["n_answer_rounds_total"])
                   for u in ans if g[(u, o)]["n_answer_rounds_total"]]
            R["by_ordering"][o] = {"strict": float(np.mean(s)) if s else None, "normalized": float(np.mean(nz)) if nz else None,
                                   "incorrect_abstention": float(np.mean(ia)) if ia else None,
                                   "correct_abstention": float(np.mean(ca)) if ca else None,
                                   "answer_round_coverage": float(np.mean(cov)) if cov else None}
        for ref, key in ((("chron", "vs_chron"), ("rel", "vs_rel")) if ans else ()):
            ps, comps = [], [o for o in ORD if o != ref]
            for o in comps:
                a = np.array([g[(u, o)]["strict"] for u in ans]); b = np.array([g[(u, ref)]["strict"] for u in ans])
                n10, n01, p = mcnemar(a, b)
                ci = boot_ci(lambda ix: a[ix].mean() - b[ix].mean(), len(ans))
                R[key][o] = {"diff": float(a.mean() - b.mean()), "ci95": ci, "only_this_correct": int(n10),
                             "only_ref_correct": int(n01), "p_exact": p, "no_meaningful_loss": ci[0] > -MARGIN}
                ps.append(p)
            for o, pa in zip(comps, holm(ps)):
                R[key][o]["p_holm"] = pa
        Qs, Qp = cochran_q([[g[(u, o)]["strict"] for o in ORD] for u in ans])
        R["cochran_q"] = {"Q": Qs, "p": Qp, "df": len(ORD) - 1}
        identical = sum(len({(g[(u, o)]["answer"] or "").strip() for o in ORD}) == 1 for u in users)
        R["identical_answer_across_orderings"] = identical
        # position sensitivity (answerable, first answer-bearing round's relative position in the raw block)
        pos = defaultdict(list)
        for u in ans:
            for o in ORD:
                r = g[(u, o)]
                ha = r["raw_has_answer"] or []
                if True in ha and len(ha) > 1:
                    f = ha.index(True) / (len(ha) - 1)
                    pos["early" if f < 1 / 3 else "middle" if f < 2 / 3 else "late"].append(r["strict"])
        R["position"] = {k: {"n": len(v), "strict": float(np.mean(v))} for k, v in pos.items()}
        acc[reg] = R
    res["quality"] = acc

    # ---- latency
    sess = defaultdict(list)
    for r in rows:
        sess[(r["regime"], r["ordering"], r["user"])].append(r)
    lat = {}
    for reg in REG:
        L = {"by_ordering": {}, "vs_rel": {}}
        for o in ORD:
            rs = [r for r in rows if r["regime"] == reg and r["ordering"] == o]
            later = [r for r in rs if r["pos"] > 0]
            st = [sum(x["embed_s"] + x["build_s"] + x["e2e_s"] for x in sess[(reg, o, u)]) for u in users]
            L["by_ordering"][o] = {
                "ttft_p50": q([r["ttft_s"] for r in rs], .5), "ttft_p95": q([r["ttft_s"] for r in rs], .95),
                "e2e_p50": q([r["e2e_s"] for r in rs], .5), "e2e_p95": q([r["e2e_s"] for r in rs], .95),
                "session_mean_s": float(np.mean(st)), "session_p50_s": q(st, .5),
                "prompt_tokens_mean": float(np.mean([r["prompt_tokens"] for r in rs])),
                "cached_frac_followup_mean": float(np.mean([(r["rt_cached"] or 0) / r["prompt_tokens"] for r in later])),
                "embed_build_s_mean": float(np.mean([r["embed_s"] + r["build_s"] for r in rs]))}
        base = np.array([sum(x["embed_s"] + x["build_s"] + x["e2e_s"] for x in sess[(reg, "rel", u)]) for u in users])
        for o in ORD:
            if o == "rel":
                continue
            v = np.array([sum(x["embed_s"] + x["build_s"] + x["e2e_s"] for x in sess[(reg, o, u)]) for u in users])
            d = v - base
            ent = {"mean_diff_s": float(d.mean()), "ci95": boot_ci(lambda ix: d[ix].mean(), len(d)),
                   "rel_change": float(v.mean() / base.mean() - 1)}
            for src in ("AC Power", "Battery Power"):
                keep = [i for i, u in enumerate(users)
                        if all(x["power_source"] == src for x in sess[(reg, o, u)] + sess[(reg, "rel", u)])]
                if len(keep) >= 5:
                    dd = d[keep]
                    ent[f"only_{src.split()[0].lower()}"] = {"n_users": len(keep), "mean_diff_s": float(dd.mean()),
                                                              "ci95": boot_ci(lambda ix: dd[ix].mean(), len(dd))}
            L["vs_rel"][o] = ent
        lat[reg] = L
    res["latency"] = lat

    # ---- P2-G estimator vs measured cached tokens (replayed over this run from an empty estimator state)
    est = RecordLRUEstimator(budget_mib=P2G_BUDGET)
    ok = n = 0
    by = defaultdict(lambda: [0, 0])
    for r in rows:
        p = est.predict_keys(r["ck"])
        est.observe_keys(r["ck"])
        if r["prompt_token_match"] and r.get("rt_cached") is not None:
            n += 1; ok += p == r["rt_cached"]
            k = f"{r['regime']}:{r['ordering']}"
            by[k][0] += p == r["rt_cached"]; by[k][1] += 1
    res["p2g_estimator"] = {"exact": ok / n if n else None, "n": n,
                            "by_condition": {k: v[0] / v[1] for k, v in sorted(by.items())}}
    (OUT / f"analysis_{tag}.json").write_text(json.dumps(res, indent=1, default=float))
    return res


def brief(res):
    print("rows", res["n_rows"], "errors", res["errors"], "unaligned", res["unaligned"], "power", res["power_rows"],
          "est_exact", round(res["p2g_estimator"]["exact"], 3))
    for reg in REG:
        Q = res["quality"][reg]
        print(f"== {reg}: answerable n={Q['n_answerable']} abs n={Q['n_abstention']} CochranQ p={Q['cochran_q']['p']:.3f} "
              f"identical answers {Q['identical_answer_across_orderings']}/{res['n_users']}")
        for o in ORD:
            b = Q["by_ordering"][o]; v = Q["vs_chron"].get(o, {})
            Lo = res["latency"][reg]["by_ordering"][o]; vr = res["latency"][reg]["vs_rel"].get(o, {})
            print(f"  {o:6s} strict {b['strict'] or float('nan'):.3f} norm {b['normalized'] or float('nan'):.3f} | vs chron {v.get('diff', 0):+.3f} "
                  f"CI {[round(x, 3) for x in v.get('ci95', [0, 0])]} pHolm {v.get('p_holm', 1):.3f} | "
                  f"session {Lo['session_mean_s']:.2f}s cachedfrac {Lo['cached_frac_followup_mean']:.2f} "
                  f"vs rel {vr.get('mean_diff_s', 0):+.2f}s CI {[round(x, 2) for x in vr.get('ci95', [0, 0])]}")
        print("  position", Q["position"])


if __name__ == "__main__":
    brief(analyze(sys.argv[1]))
