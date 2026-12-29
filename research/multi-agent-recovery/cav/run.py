"""Runner. Executor outputs are fixed first; every verifier then judges the same runs.

  python -m cav.run exec   --split dev --seeds 0:5 --out ../../results/cav/dev_exec_qwen.jsonl
  python -m cav.run verify --runs ../../results/cav/dev_exec_qwen.jsonl --out ../../results/cav/dev_verify_qwen_qwen.jsonl
  python -m cav.run online --runs ... --methods L,G,GS,F,FS --out ...
MAFR_MODEL selects the model (executor in exec and online, verifier in verify and online). Resumable.
"""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import psutil

from mafr.llm import LLM, MODEL

from . import engine as G, tasks as T, turns, verify as V


def load(path):
    return [json.loads(x) for x in open(path)] if os.path.exists(path) else []


def do_exec(llm, job, a):
    task = T.make(*job, a.split)
    recs = G.run_multi(llm, task)
    one, bc = G.run_single(llm, task), G.run_multi(llm, task, broadcast=True)
    ids = [x.id for x in task.agents]
    return {"id": task.id, "family": task.family, "seed": job[1], "split": a.split, "executor": llm.model, "labels": G.label_run(task, recs), "score": G.score(task, [e for i in ids for e in recs[i]["effects"]]),
            "broadcast": {**G.score(task, [e for i in ids for e in bc[i]["effects"]]), "labels": G.label_run(task, bc), **{x: round(sum(r[x] for r in bc.values()), 3) for x in ("calls", "pt", "ct", "s")}},
            "recs": {k: G.slim(r) for k, r in recs.items()}, "single": {**G.score(task, one["effects"], True), **G.slim(one)}}


def do_verify(llm, r, a):
    task = T.make(r["family"], r["seed"], r["split"])
    recs, out = r["recs"], {"id": r["id"], "family": r["family"], "executor": r["executor"], "verifier": llm.model, "steps": {}}
    clist, xc = V.extract(llm, task, recs)
    ft = V.formal_task(task, clist)
    out |= {"extract": clist, "extract_cost": xc, "formal_kept": [c.id for c in ft.cons]}
    modes = a.modes.split(",")
    for k, ag in enumerate(task.agents):
        if ag.id not in r["labels"]:
            break
        s = {"formal": V.formal_step(ft, task, recs, k)}
        for m in modes:
            s[m] = V.vote3(llm, task, recs, k) if m == "G3" else V.step_llm(llm, task, recs, k, m, clist)
        out["steps"][ag.id] = s
    if not a.no_whole:
        out["FINAL"], out["TRACE"] = V.final(llm, task, recs), V.trace(llm, task, recs)
    return out


def do_online(llm, r, a):
    task = T.make(r["family"], r["seed"], r["split"])
    zero = {"calls": 0, "pt": 0, "ct": 0, "s": 0.0}
    clist, xc = V.extract(llm, task, r["recs"])
    ft = V.formal_task(task, clist)
    out = {"id": r["id"], "family": r["family"], "model": llm.model, "base": r["score"], "methods": {}}
    for m in a.methods.split(","):
        def check(k, recs, m=m):
            f, cost, why = V.formal_step(ft, task, recs, k), dict(zero), None
            if k == 0 and any(x in m.split("+") for x in ("F", "FS", "GSDC", "CL")):
                cost = {x: cost[x] + xc[x] for x in cost}
            if f["structural"]:                                    # the free completeness check is part of every arm except "none"
                return f["structural"], cost
            for p in m.split("+"):
                if p in ("F", "FS"):
                    why = why or f[p]
                elif p not in ("contract",) and not why:
                    v = V.vote3(llm, task, recs, k) if p == "G3" else V.step_llm(llm, task, recs, k, p, clist)
                    cost = {x: cost[x] + v[x] for x in cost}
                    why = (v["why"] or "the step does not meet the request") if v["ok"] is False else None
            return why, cost
        out["methods"][m] = G.run_online(llm, task, r["recs"], check)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("exec", "verify", "online"))
    p.add_argument("--split", default="dev")
    p.add_argument("--seeds", default="0:5")
    p.add_argument("--families", default="")
    p.add_argument("--runs")
    p.add_argument("--out", required=True)
    p.add_argument("--modes", default="L,G,GS,GSDC,CLG,CL,G3")
    p.add_argument("--no-whole", action="store_true")
    p.add_argument("--methods", default="contract,L,G,GS,F,FS")
    p.add_argument("--swap", action="store_true", help="load MAFR_MODEL for each turn and restore the default model before giving the server up")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--deadline", type=float, default=1e9, help="minutes")
    a = p.parse_args()
    done = {r["id"] for r in load(a.out)}
    if a.mode == "exec":
        lo, hi = map(int, a.seeds.split(":"))
        fam = a.families.split(",") if a.families else list(T.DEV if a.split == "dev" else T.HELDOUT)
        jobs = [(f, s) for s in range(lo, hi) for f in fam if f"{f}-{s}" not in done]
    else:
        jobs = [r for r in load(a.runs) if r["id"] not in done and "harness_error" not in r]
    fn = {"exec": do_exec, "verify": do_verify, "online": do_online}[a.mode]
    llm = LLM(os.path.join(os.path.dirname(a.out), f"cache_{MODEL.split('/')[-1]}.sqlite"))
    take, give = turns.swap(MODEL) if a.swap else (None, None)
    gate = turns.Turns(take, give)
    post = llm._post

    def gated(body):
        with gate:
            return post(body)
    llm._post = gated
    lock, t0, n = threading.Lock(), time.time(), [0]

    def go(j):
        if time.time() - t0 > a.deadline * 60:
            return
        while psutil.virtual_memory().available / 2**30 < 4:
            time.sleep(5)
        try:
            r = fn(llm, j, a)
        except Exception as e:                                      # recorded, never silently dropped
            r = {"id": j["id"] if isinstance(j, dict) else f"{j[0]}-{j[1]}", "harness_error": repr(e), "tb": traceback.format_exc()[-1500:]}
        with lock:
            n[0] += 1
            open(a.out, "a").write(json.dumps(r) + "\n")
            print(f"{time.time() - t0:6.0f}s {n[0]}/{len(jobs)} {r['id']} {r.get('harness_error', '')} calls={llm.new_calls}", flush=True)

    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(go, jobs))
    gate.close()
    print(f"waited for the server {gate.waited:.0f}s", flush=True)


if __name__ == "__main__":
    main()
