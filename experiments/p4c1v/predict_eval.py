"""P4-C1-V contention-prediction evaluation (docs/P4C1V_PROTOCOL.md sections 3 and 5).

  python experiments/p4c1v/predict_eval.py dev       development data: P4-C and P4-C1 evaluation logs (both already
                                                    analysed and frozen; used here only as development data) -> candidate
                                                    selection by the frozen rule, calibration table
  (holdout evaluation is called from analyze.py primary)

Every logged run is replayed offline at its logged decision times and in its logged dispatch order. Each predictor sees
only what was known at the decision (queued requests, its own dispatch history, model B advanced with dispatched
requests). Labels come only from server-reported cached tokens:

  event  a revisit whose server-reported cached tokens (whole chunks) fall short of its reusable prefix
  Yq     some request queued at the decision is an event when served (P4-C1 primary label; mostly residency
         arithmetic, because model B is exact on this runtime)
  Y4     one of the next 4 dispatched requests is an event (they may arrive after the decision)
  Yf     one of the next 4 dispatched requests that was NOT queued at the decision is an event (future arrivals only:
         the pure forecasting label)
"""
from __future__ import annotations

import importlib.util
import json
import random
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


D = _load("p4c1v_design_pe", HERE / "design.py")
PE1 = _load("p4c1_predict_eval_for_v", ROOT / "experiments/p4c1/predict_eval.py")
HORIZON = 4
LABELS = ("Yq", "Y4", "Yf")
LOW_WL = ("LS", "LN", "LC4")              # low-contention workloads (P4-C1-V, P4-C1 and P4-C names)
NB, SEED = 5000, 1
jl, is_event, confusion = PE1.jl, PE1.is_event, PE1.confusion


def runs_from_rows(rows, tag):
    return PE1.runs_from_rows(rows, tag)


def replay(run_rows, preds=D.PREDICTORS, budget_scale=1.0):
    reqs = {r["rid"]: D.Req(r["rid"], r["lsess"], r["arr_s"], r["L"], r.get("turn", 0),
                            r.get("n_tokens_local") or r.get("local_prompt_tokens"), list(r["ck"])) for r in run_rows}
    ev = {r["rid"]: is_event(r) for r in run_rows}
    est = D.estimator()
    if budget_scale != 1.0:
        est.budget = D.MODEL_B["budget_mib"] * budget_scale
    hists = {k: D.History() for k in preds}
    served, out = set(), []
    order = [r["rid"] for r in run_rows]
    for i, r in enumerate(run_rows):
        now = r["decision_s"]
        queue = [q for rid, q in reqs.items() if rid not in served and q.arr <= now + 1e-6]
        if r["rid"] not in [q.rid for q in queue]:
            queue.append(reqs[r["rid"]])
        qids = {q.rid for q in queue}
        rec = {"rid": r["rid"], "now": now, "n_queue": len(queue), "n_heads": len(D.heads(queue))}
        for k in preds:
            t0 = time.perf_counter()
            p = D.predict(k, queue, est, hists[k], now)
            if k == "static":
                p["flag"] = p["ws_mib"] > est.budget
            rec[k] = bool(p["flag"]); rec[f"{k}_us"] = (time.perf_counter() - t0) * 1e6
        qe = [ev[q.rid] for q in queue]
        rec["Yq"] = None if any(e is None for e in qe) else any(qe)
        nxt = order[i:i + HORIZON]
        full = len(nxt) == HORIZON and all(ev[x] is not None for x in nxt)
        rec["Y4"] = any(ev[x] for x in nxt) if full else None
        rec["Yf"] = any(ev[x] for x in nxt if x not in qids) if full else None
        out.append(rec)
        q = reqs[r["rid"]]
        for h in hists.values():
            h.served_with(q, now, est)
        served.add(r["rid"])
        est.observe_keys(q.keys)
    return out


def records(runs, policy="FIFO", preds=D.PREDICTORS):
    """Decision records of every run of one policy, tagged with workload and trace."""
    out = []
    for (w, s, p), rr in sorted(runs.items()):
        if p != policy:
            continue
        for x in replay(rr, preds):
            x["workload"], x["trace"] = w, f"{w}-{s}"
            out.append(x)
    return out


def f1(c):
    p, r = c.get("precision"), c.get("recall")
    return 2 * p * r / (p + r) if p and r else 0.0


def cluster_ci(recs, pk, lk, nb=NB, seed=SEED):
    """95% trace-cluster bootstrap CIs of precision and recall (traces resampled with replacement)."""
    by = defaultdict(list)
    for x in recs:
        by[x["trace"]].append(x)
    ts = sorted(by)
    rng = random.Random(seed)
    P, R = [], []
    for _ in range(nb):
        rs = [x for _ in ts for x in by[ts[rng.randrange(len(ts))]]]
        c = confusion(rs, pk, lk)
        if c["precision"] is not None:
            P.append(c["precision"])
        if c["recall"] is not None:
            R.append(c["recall"])
    ci = lambda v: [sorted(v)[int(0.025 * len(v))], sorted(v)[int(0.975 * len(v)) - 1]] if v else None
    return {"precision_ci": ci(P), "recall_ci": ci(R), "n_traces": len(ts)}


def calibration_table(recs, pk, lk="Yq"):
    """Empirical P(label | flag state) on development data: the frozen probabilities used to score calibration."""
    out = {}
    for s in (True, False):
        v = [x[lk] for x in recs if x[pk] == s and x[lk] is not None]
        out[str(s)] = {"n": len(v), "p": (sum(v) / len(v)) if v else None}
    return out


def calibration(recs, pk, table, lk="Yq"):
    """Brier score and reliability of the flag-state probabilities (frozen from development data) on new data."""
    pairs = [(table[str(x[pk])]["p"], x[lk]) for x in recs if x[lk] is not None and table[str(x[pk])]["p"] is not None]
    base = [x[lk] for x in recs if x[lk] is not None]
    br = statistics.mean([(p - y) ** 2 for p, y in pairs]) if pairs else None
    clim = statistics.mean(base) if base else None
    ref = statistics.mean([(clim - y) ** 2 for y in base]) if base else None
    rel = {s: {"pred": table[s]["p"], "obs": (lambda v: sum(v) / len(v) if v else None)([x[lk] for x in recs if str(x[pk]) == s and x[lk] is not None]),
               "n": sum(1 for x in recs if str(x[pk]) == s and x[lk] is not None)} for s in ("True", "False")}
    return {"brier": br, "brier_climatology": ref, "skill": (1 - br / ref) if br is not None and ref else None, "reliability": rel}


def low_false_activation(recs, pk):
    lo = [x for x in recs if x["workload"] in LOW_WL]
    return {"n": len(lo), "share": (sum(x[pk] for x in lo) / len(lo)) if lo else None}


def stability(runs, preds):
    out = {}
    for sc in (0.95, 1.05):
        a, n = defaultdict(int), 0
        for (w, s, p), rr in runs.items():
            if p != "FIFO":
                continue
            for x, y in zip(replay(rr, preds), replay(rr, preds, budget_scale=sc)):
                n += 1
                for k in preds:
                    a[k] += x[k] == y[k]
        out[str(sc)] = {k: a[k] / n for k in preds} if n else None
    return out


def summarize(recs, preds=D.PREDICTORS):
    out = {}
    for k in preds:
        out[k] = {lk: confusion(recs, k, lk) for lk in LABELS}
        out[k]["low_false_activation"] = low_false_activation(recs, k)
        out[k]["activation_share"] = sum(x[k] for x in recs) / len(recs) if recs else None
        out[k]["overhead_us"] = {"median": statistics.median(x[f"{k}_us"] for x in recs),
                                 "p99": sorted(x[f"{k}_us"] for x in recs)[max(0, int(0.99 * len(recs)) - 1)]}
    return out


# ------------------------------------------------------------------ development: frozen selection rule (protocol 3.3)
def dev_rows():
    rows = []
    for s in ("eval_s1", "eval_s2", "eval_s3", "eval_s4"):
        rows += jl(ROOT / f"results/p4c/{s}/annotated_{s}.jsonl")
    runs = runs_from_rows(rows, "P4C")
    rows1 = []
    for k in range(1, 6):
        rows1 += jl(ROOT / f"results/p4c1/eval_s{k}/annotated_eval_s{k}.jsonl")
    runs.update(runs_from_rows(rows1, "P4C1"))
    return runs


def select(summ):
    """Eligible: dev FIFO Yq precision >= 0.95, recall >= 0.80, low-contention activation <= 0.05. Among eligible:
    highest Y4 F1; ties (within 0.005) by lower activation share, then fewer components (dict order is simplest-first)."""
    elig = [k for k in D.CANDIDATES if (summ[k]["Yq"]["precision"] or 0) >= 0.95 and (summ[k]["Yq"]["recall"] or 0) >= 0.80
            and (summ[k]["low_false_activation"]["share"] or 0) <= 0.05]
    if not elig:
        return None, elig
    best = max(f1(summ[k]["Y4"]) for k in elig)
    tied = [k for k in elig if f1(summ[k]["Y4"]) >= best - 0.005]
    order = list(D.CANDIDATES)
    tied.sort(key=lambda k: (summ[k]["activation_share"], len(D.CANDIDATES[k]), order.index(k)))
    return tied[0], elig


def dev():
    runs = dev_rows()
    recs = records(runs, "FIFO")
    summ = summarize(recs)
    sel, elig = select(summ)
    out = {"note": "development data: P4-C and P4-C1 evaluation logs (FIFO runs). Not independent evidence.",
           "n_runs_fifo": sum(1 for k in runs if k[2] == "FIFO"), "summary": summ, "eligible": elig, "selected": sel,
           "calibrated_variant_justified": sel is None,
           "calibration_tables": {k: calibration_table(recs, k) for k in D.PREDICTORS},
           "ci_selected": cluster_ci(recs, sel, "Yq") if sel else None,
           "by_source": {src: summarize([x for x in recs if x["workload"] in wls]) for src, wls in
                         (("P4C", ("HC8C", "LC4", "MIXC", "NC8Z")), ("P4C1", ("HS", "LS", "LN", "NZ", "MN", "HO")))}}
    p = ROOT / "results/p4c1v/dev/predictor_dev.json"; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=1, default=str))
    show(summ)
    print("eligible", elig, "selected", sel)


def show(summ):
    g = lambda v: "  -  " if v is None else f"{v:.2f}"
    for k, v in summ.items():
        print(f"{k:8s} " + " | ".join(f"{lk} P {g(v[lk]['precision'])} R {g(v[lk]['recall'])} FPR {g(v[lk]['fpr'])}" for lk in LABELS)
              + f" | low {g(v['low_false_activation']['share'])} act {g(v['activation_share'])} {v['overhead_us']['median']:.0f}us")


if __name__ == "__main__":
    if sys.argv[1:] == ["dev"]:
        dev()
