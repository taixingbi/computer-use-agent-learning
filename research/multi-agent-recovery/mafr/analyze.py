"""Analysis of run.py outputs.  python -m mafr.analyze out.json file.jsonl [file.jsonl ...]"""
from __future__ import annotations

import json
import math
import sys
from collections import defaultdict

from . import engine as E, tasks as T
from .structural import relation


def wilson(k, n, z=1.96):
    if not n:
        return None
    p, d = k / n, 1 + z * z / n
    c, h = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 3), round(c + h, 3)]


def mcnemar(a, b):
    """Exact two-sided test on paired booleans. Returns wins of a, wins of b, p."""
    w, l = sum(x and not y for x, y in zip(a, b)), sum(y and not x for x, y in zip(a, b))
    n = w + l
    return w, l, 1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, i) for i in range(min(w, l) + 1)) / 2 ** n)


def frac(xs):
    xs = [bool(x) for x in xs]
    return {"k": sum(xs), "n": len(xs), "rate": round(sum(xs) / len(xs), 3) if xs else None, "ci": wilson(sum(xs), len(xs))}


def tokens(o):
    return o["pt"] + o["ct"]


def mean(xs):
    xs = list(xs)
    return round(sum(xs) / len(xs), 2) if xs else None


def arm(outs, bads, base=None):
    """outs: outcomes; bads: wrong nodes before recovery (same order)."""
    return {**frac(o["ok"] for o in outs), "steps": mean(len(o["rerun"]) for o in outs), "unnecessary": mean(sum(x not in b for x in o["rerun"]) for o, b in zip(outs, bads)),
            "tokens": mean(tokens(o) for o in outs), "model_s": mean(o["s"] for o in outs), "residue_runs": sum(o["residue"] > 0 for o in outs), "dedup_runs": sum(o["deduped"] > 0 for o in outs)}


def detection(rows):
    out = {}
    for m in ("det", "sem", "both", "final", "trace"):
        fail = [r for r in rows if r["root"]]                         # a failed step exists
        good = [r for r in rows if not r["root"] and r["score"]["ok"]]
        flag = lambda r: (r["detect"]["first"][m] is not None) if m in ("det", "sem", "both") else r["detect"][m]["ok"] is False
        loc = lambda r: r["detect"]["first"][m] if m in ("det", "sem", "both") else r["detect"][m]["step"]
        tp, fp = sum(map(flag, fail)), sum(map(flag, good))
        o = {"recall": frac(map(flag, fail)), "false_positive_rate": frac(map(flag, good)), "precision": frac([1] * tp + [0] * fp),
             "tokens": mean(r["detect"]["cost"][m]["pt"] + r["detect"]["cost"][m]["ct"] for r in rows), "model_s": mean(r["detect"]["cost"][m]["s"] for r in rows)}
        if m != "final":
            o["localized_of_all_failures"] = frac(loc(r) == r["root"] for r in fail)
            ids = lambda r: list(r["recs"])
            o["latency_steps"] = mean(ids(r).index(loc(r)) - ids(r).index(r["root"]) for r in fail if flag(r) and loc(r) and ids(r).index(loc(r)) >= ids(r).index(r["root"]))
            rel = defaultdict(int)
            for r in fail:
                rel[relation(task_of(r), r["recs"], r["root"], loc(r)) if loc(r) else "none"] += 1
            o["blame"] = dict(rel)
        out[m] = o
    return out


_T = {}


def task_of(r):
    if r["task"] not in _T:
        tpl, s = r["task"].rsplit("-", 1)
        _T[r["task"]] = T.make(tpl, int(s), "x")
    return _T[r["task"]]


def recovery(rows):
    rows = [r for r in rows if r.get("recovery") and r["root"] and not r["score"]["ok"]]
    each = [(r, b) for r in rows for b in r["recovery"].values()]
    bads = [r["wrong"] for r, _ in each]
    out = {"runs": len(rows), "draws": len(each)}
    out["true_root"] = {s: arm([b["matrix"]["full"] if s == "full" else b["matrix"][r["root"]][s] for r, b in each], bads) for s in (*E.STRATEGIES, *E.ADAPTIVE)}
    for k in ("oracle_repair", "in_place", "oracle_feedback"):
        out["true_root"][k] = arm([b[k] for _, b in each], bads)
    rel = defaultdict(lambda: defaultdict(list))
    for r, b in each:
        for x in r["recs"]:
            for s, o in b["matrix"][x].items():
                rel[relation(task_of(r), r["recs"], r["root"], x)][s].append((o, r["wrong"]))
    out["by_blame"] = {k: {s: arm(*zip(*v)) for s, v in d.items()} for k, d in rel.items()}
    # real diagnosis: an undiagnosed failure is left as it is (cost = detection only)
    pol = {}
    none = lambda: {"ok": False, "rerun": [], "calls": 0, "pt": 0, "ct": 0, "s": 0.0, "deduped": 0, "residue": 0}
    for m in ("det", "sem", "both", "trace"):
        first = lambda r: r["detect"]["trace"]["step"] if m == "trace" else r["detect"]["first"][m]
        for s in (*E.STRATEGIES, *E.ADAPTIVE):
            pol[f"{m}/{s}"] = [none() if not first(r) and not (m == "trace" and s == "full" and r["detect"]["trace"]["ok"] is False) else b["matrix"]["full"] if s == "full" else b["matrix"][first(r)][s] for r, b in each]
        for s in ("verified+fb", "probe+fb", "fallback+fb", "set", "verified+escalate"):
            if any(f"{m}/{s}" in b["policy"] for _, b in each):
                pol[f"{m}/{s}"] = [b["policy"].get(f"{m}/{s}", none()) for _, b in each]
        cost = [r["detect"]["cost"][m] for r, _ in each]
        for k in [k for k in pol if k.startswith(m + "/")]:
            pol[k] = [{**o, "pt": o["pt"] + c["pt"], "ct": o["ct"] + c["ct"], "s": o["s"] + c["s"]} for o, c in zip(pol[k], cost)]
    pol["final/full"] = [{**(b["matrix"]["full"] if r["detect"]["final"]["ok"] is False else none())} for r, b in each]
    for o, (r, _) in zip(pol["final/full"], each):
        for k in ("pt", "ct", "s"):
            o[k] += r["detect"]["cost"]["final"][k]
    pol["always/full"] = [b["matrix"]["full"] for _, b in each]
    for m in ("det", "both"):
        pol[f"online/{m}"] = [r["online"][d][m] for r in rows for d in r["recovery"]]
    out["policy"] = {k: arm(v, bads) for k, v in pol.items()}
    out["paired_vs_always_full"] = {k: mcnemar([o["ok"] for o in v], [o["ok"] for o in pol["always/full"]]) for k, v in pol.items()}
    out["paired_probe_vs_verified"] = {m: mcnemar([o["ok"] for o in pol[f"{m}/probe"]], [o["ok"] for o in pol[f"{m}/verified"]]) for m in ("det", "sem", "both", "trace")}
    return out


def system(rows):
    """Whole-population view (correct and failed runs together): final success and total tokens of each operating policy."""
    out = {}
    base = lambda r: r["base"]["pt"] + r["base"]["ct"]
    dc = lambda r, m: r["detect"]["cost"][m]["pt"] + r["detect"]["cost"][m]["ct"]
    draws = list(rows[0]["online"]) if rows else []
    def add(name, f):
        v = [f(r, d) for r in rows for d in draws]
        out[name] = {**frac(o[0] for o in v), "tokens": mean(o[1] for o in v)}
    add("no verification", lambda r, d: (r["score"]["ok"], base(r)))
    for m in ("det", "both"):
        add(f"online {m}", lambda r, d: (r["online"][d][m]["ok"], base(r) + tokens(r["online"][d][m])))

        def sel(r, d, s):
            first = r["detect"]["first"][m]
            if not first:
                return r["score"]["ok"], base(r) + dc(r, m)
            if "recovery" in r:
                b = r["recovery"][d]
                o = b["policy"][f"{m}/{s}"] if "+" in s else b["matrix"]["full"] if s == "full" else b["matrix"][first][s]
            else:
                o = r["false_alarm"][d].get(m) if s != "full" else None
            if o is None:
                return None
            return o["ok"], base(r) + dc(r, m) + tokens(o)
        add(f"end-of-run {m} -> verified+fb", lambda r, d: sel(r, d, "verified+fb"))
    return out


def main():
    dst, files = sys.argv[1], sys.argv[2:]
    rows = [json.loads(x) for f in files for x in open(f)]
    err = [r["id"] for r in rows if "harness_error" in r]
    skip = defaultdict(int)
    for r in rows:
        if "skipped" in r:
            skip[f"{r['fault_kind']}: {r['skipped']}"] += 1
    rows = [r for r in rows if "score" in r]
    nat, inj = [r for r in rows if r["fault_kind"] == "natural"], [r for r in rows if r["fault_kind"] != "natural"]
    res = {"harness_errors": err, "skipped": dict(skip)}
    for name, rs in (("natural", nat), ("injected", inj)):
        if not rs:
            continue
        o = {"n": len(rs), "success": frac(r["score"]["ok"] for r in rs), "root_labelled_failures": sum(bool(r["root"]) and not r["score"]["ok"] for r in rs),
             "masked_faults": sum(bool(r["root"]) and r["score"]["ok"] for r in rs), "unlabelled_failures": [r["id"] for r in rs if not r["score"]["ok"] and not r["root"]]}
        f = [r for r in rs if r["root"] and not r["score"]["ok"]]
        o["propagation"] = {"mean_contaminated_other_steps": mean(len(set(r["wrong"]) - {r["root"]}) for r in f), "runs_with_propagation": frac(bool(set(r["wrong"]) - {r["root"]}) for r in f)}
        g = defaultdict(list)
        for r in rs:
            g[r["template"] if name == "natural" else r["fault_kind"]].append(r)
        o["groups"] = {k: {"success": frac(r["score"]["ok"] for r in v), "contaminated": mean(len(set(r["wrong"]) - {r["root"]}) for r in v if r["root"])} for k, v in g.items()}
        if name == "natural":
            c = defaultdict(int)
            for r in f:
                c[f"{r['template']}.{r['root']}: {r['recs'][r['root']]['local_why'][:70]}"] += 1
            o["roots"] = dict(sorted(c.items(), key=lambda x: -x[1]))
        s = [r for r in rs if "single" in r]
        if s:
            for k in sorted({r["fault_kind"] for r in s}):
                q = [r for r in s if r["fault_kind"] == k]
                o.setdefault("single_vs_multi", {})[k] = {"single": frac(r["single"]["ok"] for r in q), "multi": frac(r["score"]["ok"] for r in q), "single_tokens": mean(tokens(r["single"]) for r in q),
                                                          "multi_tokens": mean(r["base"]["pt"] + r["base"]["ct"] for r in q), "paired": mcnemar([r["single"]["ok"] for r in q], [r["score"]["ok"] for r in q])}
        d = [r for r in rs if "detect" in r]
        if d:
            o["detection"], o["recovery"], o["system"] = detection(d), recovery(d), system(d)
            if name == "injected":
                o["by_fault"] = {k: {"detection": detection(v), "recovery": recovery(v)} for k in E.FAULTS if (v := [r for r in d if r["fault_kind"] == k])}
        res[name] = o
    json.dump(res, open(dst, "w"), indent=1)
    show(res)


def show(res):
    print("errors", res["harness_errors"], "skipped", res["skipped"])
    f = lambda x: f"{x['k']}/{x['n']}={x['rate']}"
    for name in ("natural", "injected"):
        o = res.get(name)
        if not o:
            continue
        print(f"\n== {name}: n={o['n']} success {f(o['success'])} labelled failures {o['root_labelled_failures']} masked {o['masked_faults']} unlabelled {o['unlabelled_failures']}\n   propagation {o['propagation']}")
        for k, v in o["groups"].items():
            print(f"   {k:22s} success {f(v['success'])} contaminated {v['contaminated']}")
        for k, v in list(o.get("roots", {}).items())[:15]:
            print("   root", v, k)
        for k, v in o.get("single_vs_multi", {}).items():
            print(f"   single/multi {k}: {f(v['single'])} vs {f(v['multi'])} tokens {v['single_tokens']} vs {v['multi_tokens']} paired {v['paired']}")
        for k, v in o.get("detection", {}).items():
            print(f"   detect {k:6s} recall {f(v['recall'])} FPR {f(v['false_positive_rate'])} prec {f(v['precision'])} loc {f(v['localized_of_all_failures']) if 'localized_of_all_failures' in v else '-'} blame {v.get('blame')} tok {v['tokens']}")
        if "recovery" in o:
            R = o["recovery"]
            print("   recovery runs", R["runs"], "draws", R["draws"])
            for sec in [("true_root", R["true_root"]), *(("blame " + k, v) for k, v in R["by_blame"].items()), ("policy", R["policy"])]:
                for k, v in sec[1].items():
                    print(f"   {sec[0]:17s}{k:24s}{f(v):18s} steps {v['steps']} unnec {v['unnecessary']} tok {v['tokens']} s {v['model_s']} residue {v['residue_runs']}")
            print("   vs always/full", {k: v for k, v in R["paired_vs_always_full"].items() if v[2] < 0.1}, "\n   probe vs verified", R["paired_probe_vs_verified"])
        for k, v in o.get("system", {}).items():
            print(f"   system {k:34s} {f(v)} tok {v['tokens']}")


if __name__ == "__main__":
    main()
