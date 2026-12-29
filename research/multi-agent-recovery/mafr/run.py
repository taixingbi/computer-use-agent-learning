"""Experiment runner. One JSON line per unit (task x fault, or task x natural run). Resumable (response cache + skip done).

  python -m mafr.run clean  --split heldout --seeds 900:920 --out ../../results/mafr/heldout_clean.jsonl [--single]
  python -m mafr.run inject --split heldout --seeds 900:903 --out ../../results/mafr/heldout_inject.jsonl
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import psutil

from . import detect as D, engine as E, tasks as T
from .llm import LLM, MODEL
from .world import IRREVERSIBLE, World

RETRY_T = 0.7


def slim(r):
    return {k: r[k] for k in ("node", "inputs", "reads", "writes", "handoff", "effects", "calls", "pt", "ct", "s", "status", "local_ok", "local_why", "text_calls") if k in r}


def outcome(task, gold, new, world, c):
    gh, ge = gold
    return {**E.score(task, world, ge), "rerun": c["rerun"], "wrong": E.wrong_nodes(task, new, gh, ge), **{k: c[k] for k in ("calls", "pt", "ct", "s", "deduped", "residue")}}


def det_cost(d, which):
    xs = list(d["sem"].values()) if which in ("sem", "both") else [d[which]] if which in ("final", "trace") else []
    return {k: round(sum(x[k] for x in xs), 3) for k in ("calls", "pt", "ct", "s")}


def recheck(llm, task, new, rerun):
    """Verify only what was re-executed. Returns (flagged nodes, cost)."""
    bad, cost = [], {"calls": 0, "pt": 0, "ct": 0, "s": 0.0}
    for n in task.nodes:
        if n.id in rerun:
            v = D.sem_node(llm, n, new[n.id])
            for k in cost:
                cost[k] += v[k]
            if D.det_node(task, n, new[n.id]) or v["ok"] is False:
                bad.append(n.id)
    return bad, cost


def recovery_block(llm, task, gold, recs, d, true_root, seed):
    ids = [n.id for n in task.nodes]
    run = lambda root, strat, **k: E.recover(llm, task, recs, root, strat, temperature=RETRY_T, seed=seed, **k)
    res = {"matrix": {}, "policy": {}}
    full = run(None, "full")
    res["matrix"]["full"] = outcome(task, gold, *full)
    for r in ids:                                          # every possible diagnosis, right or wrong
        res["matrix"][r] = {s: outcome(task, gold, *run(r, s)) for s in E.STRATEGIES if s != "full"}
        for a, f in E.ADAPTIVE.items():
            res["matrix"][r][a] = outcome(task, gold, *f(llm, task, recs, r, RETRY_T, seed))
    if true_root:
        res["oracle_repair"] = outcome(task, gold, *run(true_root, "verified", oracle_repair=True))
        res["in_place"] = outcome(task, gold, *run(true_root, "verified", in_place=True))
        res["oracle_feedback"] = outcome(task, gold, *run(true_root, "verified", feedback={true_root: "the result is wrong"}))
    flagged = {"det": [i for i in ids if d["det"][i]], "sem": [i for i in ids if d["sem"][i]["ok"] is False]}
    flagged["both"] = [i for i in ids if i in flagged["det"] or i in flagged["sem"]]
    for m in ("det", "sem", "both", "trace"):
        first = d["trace"]["step"] if m == "trace" else d["first"][m]
        if not first:
            continue
        fb = {first: D.reason(d, m, first)}
        new, w, c = run(first, "verified", feedback=fb)
        res["policy"][f"{m}/verified+fb"] = outcome(task, gold, new, w, c)
        for a, f in E.ADAPTIVE.items():
            res["policy"][f"{m}/{a}+fb"] = outcome(task, gold, *f(llm, task, recs, first, RETRY_T, seed, feedback=fb))
        if m != "trace":
            res["policy"][f"{m}/set"] = outcome(task, gold, *run(flagged[m], "verified", feedback={i: D.reason(d, m, i) for i in flagged[m]}))
        if m == "both":                                    # verify the repair; escalate to a restart if it is still rejected
            bad, vc = recheck(llm, task, new, c["rerun"])
            o = copy.deepcopy(res["policy"][f"{m}/verified+fb"])
            if bad:
                o = copy.deepcopy(outcome(task, gold, *E.recover(llm, task, recs, None, "full", temperature=RETRY_T, seed=seed + 10)))
                for k in ("calls", "pt", "ct", "s"):
                    o[k] += c[k]
                o["rerun"] = c["rerun"] + o["rerun"]
            for k in vc:
                o[k] += vc[k]
            res["policy"]["both/verified+escalate"] = {**o, "escalated": bool(bad)}
    return res


def online(llm, task, fault, method, gold, seed):
    """Check every node right after it runs (before anything downstream), one retry with feedback when rejected."""
    recs, hand, inj, retried = {}, {}, E.Injector(fault), []
    world, cost = World(task.state), {k: 0 for k in ("calls", "pt", "ct", "s", "deduped", "residue")}
    for n in task.nodes:
        r = E.run_node(llm, task, n, world, hand, fault, inj=inj)
        why, s = "; ".join(D.det_node(task, n, r).values()), None
        if method == "both":
            s = D.sem_node(llm, n, r)
            for k in ("calls", "pt", "ct", "s"):
                cost[k] += s[k]
            why = why or (s["why"] if s["ok"] is False else "")
        if why:
            retried.append(n.id)
            world = World(task.state)
            for m in recs.values():
                world.apply(m["effects"])
            ghosts = [dict(e) for e in r["effects"] if e["coll"] in IRREVERSIBLE]
            r = E.run_node(llm, task, n, world, hand, temperature=RETRY_T, seed=seed, feedback=why, ghosts=ghosts)
            cost["residue"] += sum(1 for g in ghosts if not g.get("used"))
            for k in ("calls", "pt", "ct", "s", "deduped"):
                cost[k] += r[k]
        recs[n.id], hand[n.id] = r, r["handoff"]
    return outcome(task, gold, recs, world, {"rerun": retried, **cost})


def unit(llm, task, kind, args):
    gold = E.gold_run(task)
    clean, cw = E.run_workflow(llm, task)
    clean_score = E.score(task, cw, gold[1])
    out = {"id": f"{task.id}|{kind}", "task": task.id, "template": task.template, "fault_kind": kind, "model": llm.model, "n_nodes": len(task.nodes)}
    if kind == "natural":
        fault, recs, world = None, clean, cw
    else:
        if not clean_score["ok"] or E.wrong_nodes(task, clean, *gold):
            return {**out, "skipped": "clean run not correct"}      # injection only on a correct baseline
        fault = E.plan_fault(task, clean, kind)
        if fault is None:
            return {**out, "skipped": "no eligible site"}
        recs, world = E.run_workflow(llm, task, fault)
    sc = E.score(task, world, gold[1])
    bad = E.wrong_nodes(task, recs, *gold)
    local = [n.id for n in task.nodes if recs[n.id]["local_ok"] is False]
    root = fault["node"] if fault else (local[0] if local else None)
    out |= {"fault": fault, "score": sc, "wrong": bad, "local_faults": local, "root": root, "base": {k: round(sum(r[k] for r in recs.values()), 3) for k in ("calls", "pt", "ct", "s")},
            "recs": {k: slim(r) for k, r in recs.items()}}
    if args.single:
        r, w = E.run_single(llm, task, fault if fault and kind in ("tool_wrong_read", "tool_silent_noop") else None)
        if not fault or kind in ("tool_wrong_read", "tool_silent_noop"):
            out["single"] = {**E.score(task, w, gold[1]), "fired": r["fired"], "status": r["status"], **{k: r[k] for k in ("calls", "pt", "ct", "s")}}
    if not args.no_detect:
        d = D.detect_all(llm, task, recs, world)
        out["detect"] = {**d, "cost": {m: det_cost(d, m) for m in ("det", "sem", "both", "final", "trace")}}
        out["online"] = {str(s): {m: online(llm, task, fault, m, gold, s) for m in ("det", "both")} for s in args.draws}
        if not sc["ok"] or bad:
            out["recovery"] = {str(s): recovery_block(llm, task, gold, recs, d, root, s) for s in args.draws}
        else:                                              # false alarms on a correct run: what acting on them does
            out["false_alarm"] = {str(s): {k: v for k, v in recovery_block_fp(llm, task, gold, recs, d, s).items()} for s in args.draws}
    return out


def recovery_block_fp(llm, task, gold, recs, d, seed):
    o = {}
    for m in ("det", "both", "trace"):
        first = d["trace"]["step"] if m == "trace" else d["first"][m]
        if first:
            o[m] = outcome(task, gold, *E.recover(llm, task, recs, first, "verified", RETRY_T, seed, feedback={first: D.reason(d, m, first)}))
    return o


def headroom_ok():
    return psutil.virtual_memory().available / 2**30 >= 4


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("clean", "inject"))
    ap.add_argument("--split", required=True, choices=("dev", "heldout"))
    ap.add_argument("--seeds", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--single", action="store_true")
    ap.add_argument("--no-detect", action="store_true")
    ap.add_argument("--draws", type=lambda s: [int(x) for x in s.split(",")], default=[1])
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--deadline", type=float, default=1e9, help="minutes")
    a = ap.parse_args()
    lo, hi = map(int, a.seeds.split(":"))
    tasks = [T.make(t, s, a.split) for s in range(lo, hi) for t in (T.DEV if a.split == "dev" else T.HELDOUT)]
    kinds = ("natural",) if a.mode == "clean" else E.FAULTS
    done = set()
    if os.path.exists(a.out):
        done = {json.loads(x)["id"] for x in open(a.out)}
    jobs = [(t, k) for t in tasks for k in kinds if f"{t.id}|{k}" not in done]
    llm = LLM(os.path.join(os.path.dirname(a.out), f"cache_{MODEL.split('/')[-1]}.sqlite"))
    lock, t0, n = threading.Lock(), time.time(), [0]

    def go(job):
        if time.time() - t0 > a.deadline * 60:
            return
        while not headroom_ok():
            time.sleep(10)
        try:
            r = unit(llm, *job, a)
        except Exception as e:                              # harness error: recorded, never silently dropped
            import traceback
            r = {"id": f"{job[0].id}|{job[1]}", "task": job[0].id, "fault_kind": job[1], "harness_error": repr(e), "tb": traceback.format_exc()[-1500:]}
        with lock:
            n[0] += 1
            with open(a.out, "a") as f:
                f.write(json.dumps(r) + "\n")
            print(f"{time.time() - t0:7.0f}s {n[0]}/{len(jobs)} {r['id']} {r.get('skipped') or r.get('harness_error') or r['score']} root={r.get('root')} new_calls={llm.new_calls}", flush=True)
    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(go, jobs))


if __name__ == "__main__":
    main()
