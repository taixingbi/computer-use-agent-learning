"""Detection, localization and end-to-end tables. Labels are recomputed from the recorded traces.

  python -m cav.analyze out.json exec.jsonl verify.jsonl [online.jsonl]
"""
from __future__ import annotations

import json
import random
import sys
from collections import Counter, defaultdict

from mafr.analyze import mcnemar

from . import engine as G, tasks as T

LLM_STEP = ("L", "G", "GS", "GSD", "GSDC", "CLG", "CL", "G3")
METHODS = ("L", "G", "GS", "GSD", "GSDC", "CLG", "CL", "G3", "F", "FS", "F|G", "F|CLG", "FS|G", "FS|CLG", "FS|CL")


def load(p):
    return [r for r in map(json.loads, open(p)) if "harness_error" not in r]


def wilson(k, n, z=1.96):
    if not n:
        return None
    p, d = k / n, 1 + z * z / n
    c, h = (p + z * z / (2 * n)) / d, z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** .5) / d
    return [round(max(0, c - h), 3), round(min(1, c + h), 3)]


def frac(k, n):
    return {"k": k, "n": n, "rate": round(k / n, 3) if n else None, "ci": wilson(k, n)}


def reformal(ex, ver):
    """F and FS are recomputed from the recorded extraction, so they need no model."""
    from . import verify as V
    by = {r["id"]: r for r in ex}
    for v in ver:
        r = by.get(v["id"])
        if r:
            task = T.make(r["family"], r["seed"], r["split"])
            for c in v["extract"]:
                V.fix_total(task, c)
            ft = V.formal_task(task, v["extract"])
            for k, a in enumerate(task.agents):
                if a.id in v["steps"]:
                    v["steps"][a.id]["formal"] = V.formal_step(ft, task, r["recs"], k)
    return ver


def flag(s, m, a):
    """(flagged, blamed step, tokens) of method m on step a"""
    if "|" in m:
        fs = [flag(s, x, a) for x in m.split("|")]
        hit = next((f for f in fs if f[0]), None)
        return bool(hit), hit[1] if hit else None, sum(f[2] for f in fs)
    if m in ("F", "FS"):
        return bool(s["formal"][m]), a, 0
    v = s[m]
    return v["ok"] is False, v["cause"] or a, v["pt"] + v["ct"]


def steps(ex, ver):
    """One row per judged step: the label and every method's verdict. Steps with a missing or duplicated result are kept apart."""
    out, by = [], {r["id"]: r for r in ver}
    for r in ex:
        if r["id"] not in by:
            continue
        task = T.make(r["family"], r["seed"], r["split"])
        lab, v = G.label_run(task, r["recs"]), by[r["id"]]
        for a, l in lab.items():
            s = v["steps"].get(a)
            if s:
                ms = [m for m in METHODS if all(x in s or x in ("F", "FS") for x in m.split("|"))]
                out.append({"task": r["id"], "family": r["family"], "level": task.extra["level"], "step": a, "label": l, "flags": {m: flag(s, m, a) for m in ms}, "xtok": v["extract_cost"]["pt"] + v["extract_cost"]["ct"]})
    return out


def detection(rows):
    sem = [r for r in rows if not r["label"]["ok"] and r["label"]["kind"] != "structural"]
    good = [r for r in rows if r["label"]["ok"]]
    res = {"semantic_failures": len(sem), "correct_steps": len(good), "structural": sum(r["label"].get("kind") == "structural" for r in rows)}
    for m in rows[0]["flags"] if rows else ():
        tp, fp = sum(r["flags"][m][0] for r in sem), sum(r["flags"][m][0] for r in good)
        o = {"recall": frac(tp, len(sem)), "fpr": frac(fp, len(good)), "precision": frac(tp, tp + fp),
             "located": frac(sum(r["flags"][m][0] and r["flags"][m][1] == r["label"]["root"] for r in sem), len(sem)),
             "youden": round(tp / len(sem) - fp / len(good), 3) if sem and good else None, "tokens_per_step": round(sum(r["flags"][m][2] for r in rows) / len(rows))}
        for k in ("visible", "lost", "lookahead"):
            x = [r for r in sem if r["label"]["kind"] == k]
            o[k] = frac(sum(r["flags"][m][0] for r in x), len(x))
        res[m] = o
    return res


def compare(rows, a, b, n=4000, seed=0):
    """b minus a. Recall and FPR differences with a bootstrap over tasks, and exact McNemar on the failures."""
    by = defaultdict(list)
    for r in rows:
        by[r["task"]].append(r)
    ids, rnd = sorted(by), random.Random(seed)
    def d(sel):
        q = [r for i in sel for r in by[i]]
        s = [r for r in q if not r["label"]["ok"] and r["label"]["kind"] != "structural"]
        g = [r for r in q if r["label"]["ok"]]
        f = lambda x: sum(r["flags"][b][0] - r["flags"][a][0] for r in x) / len(x) if x else 0
        return f(s), f(g)
    bs = [d([rnd.choice(ids) for _ in ids]) for _ in range(n)]
    ci = lambda i: [round(sorted(x[i] for x in bs)[int(q * n)], 3) for q in (.025, .975)]
    s = [r for r in rows if not r["label"]["ok"] and r["label"]["kind"] != "structural"]
    p = d(ids)
    return {"recall_diff": round(p[0], 3), "recall_ci": ci(0), "fpr_diff": round(p[1], 3), "fpr_ci": ci(1), "mcnemar_failures": mcnemar([r["flags"][b][0] for r in s], [r["flags"][a][0] for r in s])}


def runs(ex, ver):
    """Whole-run judges and executor systems."""
    by, o = {r["id"]: r for r in ver}, {}
    ok = lambda r: r["score"]["ok"]
    o["multi"], o["single"] = frac(sum(map(ok, ex)), len(ex)), frac(sum(r["single"]["ok"] for r in ex), len(ex))
    if all("broadcast" in r for r in ex):
        o["broadcast"] = frac(sum(r["broadcast"]["ok"] for r in ex), len(ex))
        o["broadcast_vs_multi"] = mcnemar([r["broadcast"]["ok"] for r in ex], [ok(r) for r in ex])
        o["tokens"] = {"multi": round(sum(sum(x["pt"] + x["ct"] for x in r["recs"].values()) for r in ex) / len(ex)), "broadcast": round(sum(r["broadcast"]["pt"] + r["broadcast"]["ct"] for r in ex) / len(ex)), "single": round(sum(r["single"]["pt"] + r["single"]["ct"] for r in ex) / len(ex))}
    kinds, types, first = Counter(), Counter(), defaultdict(Counter)
    for name in ("recs", "broadcast"):
        c = Counter()
        for r in ex:
            t = T.make(r["family"], r["seed"], r["split"])
            l = list((G.label_run(t, r["recs"]) if name == "recs" else r["broadcast"]["labels"]).values())[-1]
            c["none" if l["ok"] else l["kind"]] += 1
            if name == "recs" and not l["ok"]:
                first[r["family"]][l["kind"]] += 1
                types.update(set(l.get("types", ())))
        o[f"first_failure_{name}"] = dict(c)
    o["by_family"], o["violated_types"] = {k: dict(v) for k, v in first.items()}, dict(types)
    o["success_by_family"] = {f: [sum(ok(r) for r in ex if r["family"] == f), sum(r["family"] == f for r in ex)] for f in dict.fromkeys(r["family"] for r in ex)}
    for m in ("FINAL", "TRACE"):
        q = [(r, by[r["id"]][m]) for r in ex if r["id"] in by and m in by[r["id"]]]
        if not q:
            continue
        bad, good = [x for x in q if not ok(x[0])], [x for x in q if ok(x[0])]
        fl = lambda x: x[1]["ok"] is False
        root = lambda r: list(G.label_run(T.make(r["family"], r["seed"], r["split"]), r["recs"]).values())[-1].get("root")
        o[m] = {"recall": frac(sum(map(fl, bad)), len(bad)), "fpr": frac(sum(map(fl, good)), len(good)), "located": frac(sum(fl(x) and x[1]["cause"] == root(x[0]) for x in bad), len(bad)), "tokens": round(sum(x[1]["pt"] + x[1]["ct"] for x in q) / len(q))}
    return o


def online(rows):
    o = {}
    base = [r["base"]["ok"] for r in rows]
    for m in rows[0]["methods"]:
        q = [r["methods"][m] for r in rows]
        o[m] = {"success": frac(sum(x["ok"] for x in q), len(q)), "retries": round(sum(len(x["retried"]) for x in q) / len(q), 2), "residue_runs": sum(x["residue"] > 0 for x in q),
                "exec_tokens": round(sum(x["exec"]["pt"] + x["exec"]["ct"] for x in q) / len(q)), "verify_tokens": round(sum(x["verify"]["pt"] + x["verify"]["ct"] for x in q) / len(q)), "verify_s": round(sum(x["verify"]["s"] for x in q) / len(q), 1),
                "broke_correct_runs": sum(b and not x["ok"] for b, x in zip(base, q)), "vs_no_verifier": mcnemar([x["ok"] for x in q], base), "by_family": {f: sum(x["ok"] for x, r in zip(q, rows) if r["family"] == f) for f in dict.fromkeys(r["family"] for r in rows)}}
    return {"n": len(rows), "no_verifier": frac(sum(base), len(rows)), **o}


def main():
    dst, ex, ver = sys.argv[1], load(sys.argv[2]), load(sys.argv[3])
    rows = steps(ex, reformal(ex, ver))
    res = {"runs": runs(ex, ver), "detection": detection(rows), "compare": {}, "by_family": {}, "by_level": {}}
    f = rows[0]["flags"]
    for a, b in (("L", "G"), ("G", "GS"), ("GS", "GSD"), ("GS", "GSDC"), ("GSDC", "CL"), ("G", "CLG"), ("CLG", "CL"), ("CLG", "F"), ("F", "F|CLG"), ("CLG", "FS"), ("F|CLG", "FS|CLG"), ("F|CLG", "FS|CL"), ("G", "G3"), ("G", "GSDC"), ("G", "CL"), ("G", "F"), ("F", "FS"), ("G", "FS"), ("G", "F|G"), ("F|G", "FS|G")):
        if a in f and b in f:
            res["compare"][f"{b} - {a}"] = compare(rows, a, b)
    for key, g in (("by_family", "family"), ("by_level", "level")):
        for v in dict.fromkeys(r[g] for r in rows):
            d = detection([r for r in rows if r[g] == v])
            res[key][v] = {m: [d[m]["recall"]["k"], d[m]["recall"]["n"], d[m]["fpr"]["k"], d[m]["fpr"]["n"]] for m in f}
    if len(sys.argv) > 4:
        res["online"] = online(load(sys.argv[4]))
    json.dump(res, open(dst, "w"), indent=1)
    show(res)


def show(res):
    s = lambda x: f"{x['k']}/{x['n']}" if x else "-"
    for k, v in res["runs"].items():
        print(" ", k, {a: s(b) if isinstance(b, dict) else b for a, b in v.items()} if k in ("FINAL", "TRACE") else s(v) if isinstance(v, dict) and "k" in v else v)
    d = res["detection"]
    print(f"  steps: semantic failures {d['semantic_failures']}, correct {d['correct_steps']}, structural {d['structural']}")
    print(f"  {'':6s} {'recall':>8s} {'fpr':>8s} {'youden':>7s} {'located':>8s} {'visible':>8s} {'lost':>7s} {'lookahd':>7s} tok")
    for m, v in d.items():
        if isinstance(v, dict):
            print(f"  {m:6s} {s(v['recall']):>8s} {s(v['fpr']):>8s} {str(v['youden']):>7s} {s(v['located']):>8s} {s(v['visible']):>8s} {s(v['lost']):>7s} {s(v['lookahead']):>7s} {v['tokens_per_step']}")
    for k, v in res["compare"].items():
        print(f"  {k:14s} recall {v['recall_diff']:+.3f} {v['recall_ci']} fpr {v['fpr_diff']:+.3f} {v['fpr_ci']} {v['mcnemar_failures']}")
    for f, v in res["by_family"].items():
        print("  ", f, {m: f"{a}/{b} fp {c}/{e}" for m, (a, b, c, e) in v.items() if m in ("L", "G", "GS", "GSDC", "CLG", "CL", "F", "FS")})
    if "online" in res:
        for m, v in res["online"].items():
            print("  online", m, v if not isinstance(v, dict) else {a: s(b) if isinstance(b, dict) and "k" in b else b for a, b in v.items()})


if __name__ == "__main__":
    main()
