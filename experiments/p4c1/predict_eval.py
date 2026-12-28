"""P4-C1 contention-prediction evaluation by offline replay of logged runs (docs/P4C1_PROTOCOL.md section 5).

  python experiments/p4c1/predict_eval.py dev        P4-C logs (development data; never reported as independent evidence)
  python experiments/p4c1/predict_eval.py eval       P4-C1 evaluation logs (held-out)

For every run, requests are rebuilt from the log (session, arrival offset, chunk keys of the rendered prompt) and the
run is replayed in its logged dispatch order. At every logged decision the three predictors are evaluated with only
what was known then: queued requests (arrived, not yet dispatched), the dispatch history and model B advanced with
dispatched requests. Labels come only from server-reported cached tokens (never from the estimator):

  residency-loss event   a revisit request whose server-reported cached tokens (in whole chunks) fall short of the
                         prefix it could reuse (expected_reusable, a property of the prompts).
  Yq (queued)            some request queued at the decision is a residency-loss event when it is served.
  Y4 (forecast)          one of the next 4 dispatched requests (they may arrive after the decision) is an event.

The primary label is Yq in FIFO runs (the gate's do-nothing order); Y4 and the other policies are descriptive.
"""
from __future__ import annotations

import importlib.util
import json
import math
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


D = _load("p4c1_design_pe", HERE / "design.py")
HORIZON = 4


def jl(p):
    return [json.loads(l) for l in open(p)] if Path(p).exists() else []


def runs_from_rows(rows, wl_tag):
    g = defaultdict(list)
    for r in rows:
        if r.get("kind") == "session" and r.get("wl") == wl_tag and "wall_start" in r and r.get("ck"):
            g[(r["workload"], r["seed"], r["policy"])].append(r)
    return {k: sorted(v, key=lambda r: r["wall_start"]) for k, v in g.items()}


def is_event(r):
    rc = r.get("rt_cached")
    if rc is None or not r.get("revisit"):
        return None if rc is None else False
    return (rc // 256) * 256 < (r.get("expected_reusable") or 0)


def replay(run_rows, budget_scale=1.0):
    """Decision records of one run: predictor outputs at each logged decision and the observed labels."""
    reqs = {r["rid"]: D.Req(r["rid"], r["lsess"], r["arr_s"], r["L"], r.get("turn", 0),
                            r.get("n_tokens_local") or r.get("local_prompt_tokens"), list(r["ck"])) for r in run_rows}
    ev = {r["rid"]: is_event(r) for r in run_rows}
    est = D.estimator()
    if budget_scale != 1.0:
        est.budget = D.MODEL_B["budget_mib"] * budget_scale
    hists = {k: D.History() for k in D.PREDICTORS}
    served, out = set(), []
    order = [r["rid"] for r in run_rows]
    for i, r in enumerate(run_rows):
        now = r["decision_s"]
        queue = [q for rid, q in reqs.items() if rid not in served and q.arr <= now + 1e-6]
        if r["rid"] not in [q.rid for q in queue]:         # logged pick must be queued (sanity)
            queue.append(reqs[r["rid"]])
        rec = {"rid": r["rid"], "now": now, "n_queue": len(queue), "n_heads": len(D.heads(queue)),
               "pred_pick": est.predict_keys(reqs[r["rid"]].keys), "obs_pick": r.get("rt_cached")}
        for k in D.PREDICTORS:
            t0 = time.perf_counter()
            if k == "static":                     # scaled-budget variants for the stability check
                p = D.predict(k, queue, est, hists[k], now)
                ws = p["ws_mib"]; p["flag"] = ws > est.budget
            else:
                p = D.predict(k, queue, est, hists[k], now)
            rec[k] = bool(p["flag"]); rec[f"{k}_us"] = (time.perf_counter() - t0) * 1e6
        qe = [ev[q.rid] for q in queue]
        rec["Yq"] = None if any(e is None for e in qe) else any(qe)
        nxt = [ev[x] for x in order[i:i + HORIZON]]
        rec["Y4"] = None if any(e is None for e in nxt) or len(nxt) < HORIZON else any(nxt)
        out.append(rec)
        served.add(r["rid"])
        est.observe_keys(reqs[r["rid"]].keys)
        for h in hists.values():
            h.served(reqs[r["rid"]], now)
    return out


def confusion(recs, pk, lk):
    tp = sum(1 for r in recs if r[pk] and r[lk]); fp = sum(1 for r in recs if r[pk] and r[lk] is False)
    fn = sum(1 for r in recs if not r[pk] and r[lk]); tn = sum(1 for r in recs if not r[pk] and r[lk] is False)
    n = tp + fp + fn + tn
    return {"n": n, "tp": tp, "fp": fp, "fn": fn, "tn": tn, "base_rate": (tp + fn) / n if n else None,
            "precision": tp / (tp + fp) if tp + fp else None, "recall": tp / (tp + fn) if tp + fn else None,
            "fpr": fp / (fp + tn) if fp + tn else None, "fnr": fn / (fn + tp) if fn + tp else None,
            "accuracy": (tp + tn) / n if n else None}


def evaluate(runs):
    recs = defaultdict(list)                       # policy -> decision records (with workload)
    per_run = {}
    for (w, s, p), rr in sorted(runs.items()):
        rs = replay(rr)
        for x in rs:
            x["workload"] = w
        recs[p] += rs
        per_run[f"{w}-{s}-{p}"] = {k: sum(x[k] for x in rs) / len(rs) for k in D.PREDICTORS}
        per_run[f"{w}-{s}-{p}"]["event_share"] = sum(bool(is_event(r)) for r in rr) / len(rr)
    out = {"per_run": per_run, "by_policy": {}}
    for p, rs in recs.items():
        out["by_policy"][p] = {lk: {k: confusion(rs, k, lk) for k in D.PREDICTORS} for lk in ("Yq", "Y4")}
        out["by_policy"][p]["by_workload"] = {w: {k: confusion([x for x in rs if x["workload"] == w], k, "Yq") for k in D.PREDICTORS}
                                              for w in sorted({x["workload"] for x in rs})}
        out["by_policy"][p]["overhead_us"] = {k: {"median": statistics.median(x[f"{k}_us"] for x in rs),
                                                  "p99": sorted(x[f"{k}_us"] for x in rs)[int(0.99 * len(rs)) - 1]} for k in D.PREDICTORS}
        out["by_policy"][p]["cached_pick_agreement"] = (sum(1 for x in rs if x["obs_pick"] is not None and (x["obs_pick"] // 256) * 256 == x["pred_pick"])
                                                        / max(1, sum(x["obs_pick"] is not None for x in rs)))
    # stability near the capacity boundary: flag agreement with the budget scaled by 0.95 / 1.05 (FIFO runs)
    stab = {}
    for sc in (0.95, 1.05):
        a, n = defaultdict(int), 0
        for (w, s, p), rr in runs.items():
            if p != "FIFO":
                continue
            base, alt = replay(rr), replay(rr, budget_scale=sc)
            for x, y in zip(base, alt):
                n += 1
                for k in D.PREDICTORS:
                    a[k] += x[k] == y[k]
        stab[str(sc)] = {k: a[k] / n for k in D.PREDICTORS} if n else None
    out["budget_stability"] = stab
    flips = {}
    for k in D.PREDICTORS:                          # flag changes between consecutive decisions (FIFO runs)
        ch, n = 0, 0
        for (w, s, p), rr in runs.items():
            if p != "FIFO":
                continue
            rs = replay(rr)
            ch += sum(a[k] != b[k] for a, b in zip(rs, rs[1:])); n += max(0, len(rs) - 1)
        flips[k] = ch / n if n else None
    out["flip_rate_fifo"] = flips
    return out


def dev():
    rows = []
    for s in ("eval_s1", "eval_s2", "eval_s3", "eval_s4", "smoke"):
        rows += jl(ROOT / f"results/p4c/{s}/annotated_{s}.jsonl")
    out = evaluate(runs_from_rows(rows, "P4C"))
    out["note"] = "development data (P4-C logs); not independent evidence"
    p = ROOT / "results/p4c1/dev/predictor_dev_p4c.json"; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=1))
    show(out)


def show(out):
    for p, v in out["by_policy"].items():
        print(p, "agree", round(v["cached_pick_agreement"], 3), "overhead", {k: round(x["median"]) for k, x in v["overhead_us"].items()})
        for lk in ("Yq", "Y4"):
            for k in D.PREDICTORS:
                c = v[lk][k]
                f = lambda x: "  -  " if x is None else f"{x:.2f}"
                print(f"  {lk} {k:8s} n {c['n']:4d} base {f(c['base_rate'])} P {f(c['precision'])} R {f(c['recall'])} FPR {f(c['fpr'])}")
    print("stability", out["budget_stability"], "flips", out["flip_rate_fifo"])


if __name__ == "__main__":
    dev() if sys.argv[1:] == ["dev"] else None
