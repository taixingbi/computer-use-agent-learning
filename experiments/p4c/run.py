"""P4-C runner: queue-based scheduling of multi-session requests (docs/P4C_PROTOCOL.md).

  python experiments/p4c/run.py smoke                 development smoke (dev seed, short traces)
  python experiments/p4c/run.py eval --session K      evaluation session K (1-4), frozen plan in design.py

Reuses the P4-B Session: guards before every request, one request in flight, non-streamed max_tokens=1 probes,
end-of-block sentinel, cache reset by reload, per-run server-log verification and checkpoint, no overwrite.

One policy run = cache reset, 60 s idle, block warm-up (first request after idle; never scored), then the trace:
requests become visible to the scheduler at fixed offsets from the run start (t0), whatever the scheduler does; the
policy picks among queued head-of-line requests; dispatch is synchronous (one in flight); after the last request,
the end-of-block sentinel, then verification against the server log.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


RB = _load("p4b_run_for_c", ROOT / "experiments/p4b/run.py")
D = _load("p4c_design", HERE / "design.py")
from adaptive_memory.runtime.cache_state import key_hex  # noqa: E402  (src on path via design)

SMOKE_PLAN = [("HC8C", 1, ("CA", "FIFO", "RR"), 12), ("LC4", 2, ("FIFO", "CA"), 8)]


def session(name, smoke=False):
    S = RB.Session(name, max_elapsed_s=45 * 60, fresh_only=not smoke, require_runtime=True, base="p4c")
    S.sentinel_pos = "end"
    return S


def gap(S):
    S.ph.mark("GAP", block=S.block + 1); time.sleep(RB.GAP_S); S.ph.mark("GAP", "end")


def turn_prompt(S, prefix, L, nonce):
    """Deterministic version of the P4-B turn prompt: the unique tail depends only on (trace, request)."""
    q = f"\n\n[turn {nonce}] Question: which topic in the notes matters most here, and why?\n"
    pad = max(0, L - S.run.ntok(prefix) - S.run.ntok(q) - 4)
    return prefix + q + S.text(pad, offset=7000)


def build(S, trace):
    """Prompts and chunk keys of every request; identical for every policy run of the trace."""
    w = D.WORKLOADS[trace["workload"]]
    pre = {s: S.session_prefix(f"p4c-{trace['workload']}-{trace['seed']}-s{s}", L, s) for s, L in enumerate(w["lengths"])}
    reqs, content = [], {}
    for q in trace["requests"]:
        c = turn_prompt(S, pre[q["sid"]], q["L"], f"{trace['workload']}-{trace['seed']}-{q['rid']}")
        ids = S.RUN.P3R.render(S.run.tok, c)
        reqs.append(D.Req(q["rid"], q["sid"], q["arr"], q["L"], q["turn"], len(ids), key_hex(ids)))
        content[q["rid"]] = c
    return reqs, content


def policy_run(S, trace, reqs, content, policy, mode, pos):
    wl, seed = trace["workload"], trace["seed"]
    cm = {"cell": f"{wl}-{seed}", "rep": policy, "mode": mode, "workload": wl, "seed": seed, "policy": policy,
          "order_pos": pos, "L": None, "N": len(D.WORKLOADS[wl]["lengths"]), "pattern": D.WORKLOADS[wl]["pop"]}
    S.ph.mark("PRUN", **cm)
    S.reset_cache()
    gap(S)
    S.block_t0 = None
    S.new_block(cm, gap=False)                         # warm-up = first request after idle (not scored)
    est = D.estimator()
    st = D.SchedState(policy, len(D.WORKLOADS[wl]["lengths"]))
    t0 = time.time()
    S.ph.mark("TRACE_T0", t0=t0, **cm)
    pending, i, served, last_end = [], 0, 0, t0
    while served < len(reqs):
        now = time.time() - t0
        while i < len(reqs) and reqs[i].arr <= now:
            pending.append(reqs[i]); i += 1
        if not pending:
            time.sleep(max(0.0, min(0.05, reqs[i].arr - now)))
            continue
        q, info = D.choose(pending, now, st, est)
        pending.remove(q)
        before_mib = est.total
        meta = {"wl": "P4C", **cm, "session": f"{wl}-{seed}-s{q.sid}", "lsess": q.sid, "rid": q.rid, "turn": q.turn,
                "L": q.L, "arr_s": q.arr, "arrival_wall": t0 + q.arr, "decision_s": now, "decision_wall": t0 + now,
                "idle_before_s": max(0.0, (t0 + now) - last_end), "revisit": q.turn > 0,
                "expected_reusable": ((q.L - D.SUFFIX) // 256) * 256 if q.turn > 0 else 0,
                "pred_cached_B": info["pred_cached"], "est_store_mib_before": round(before_mib, 1),
                "n_queue": info["n_queue"], "n_heads": info["n_heads"], "head_sids": info["head_sids"],
                "pred_cached_heads": info["pred_cached_heads"], "override": info["override"],
                "differs_from_fifo": info["differs_from_fifo"], "n_tokens_local": q.n_tokens}
        row, _ = S.one("session", content[q.rid], meta)
        est.observe_keys(q.keys)
        S.ph.mark("DISPATCH", rid=q.rid, sid=q.sid, policy=policy, est_store_mib_after=round(est.total, 1),
                  wall_start=row.get("wall_start") if row else None)
        last_end = time.time()
        served += 1
    S.end_block(cm)
    S.verify_cell(cm)
    return cm


def run_trace(S, workload, seed, order, mode, n=None):
    trace = D.make_trace(workload, seed)
    if n is not None:
        trace["requests"] = trace["requests"][:n]
    tdir = S.out / "traces"; tdir.mkdir(exist_ok=True)
    (tdir / f"{workload}-{seed}.json").write_text(json.dumps({**trace, "order": list(order), "w_max_s": D.W_MAX_S,
                                                              "code_hash": D.code_hash(), "workload_spec": D.WORKLOADS[workload]}, indent=1))
    reqs, content = build(S, trace)
    for pos, pol in enumerate(order):
        policy_run(S, trace, reqs, content, pol, mode, pos)


def _finish(S, ok):
    (S.out / "guard_checks.json").write_text(json.dumps({"n_checks": S.g.n_checks, "n_runner_checks": S.g.n_extra,
                                                         "n_requests": S.n_req}))
    S.finish(ok)


def smoke():
    S = session("smoke", smoke=True)
    ok = False
    try:
        S.ph.mark("RUN", mode="p4c_smoke", runtime=RB.lms_json(), code_hash=D.code_hash())
        S.cool_start(RB.COOL_SMOKE)
        for wl, seed, order, n in SMOKE_PLAN:
            run_trace(S, wl, seed, order, "dev-c", n=n)
        ok = True
    except RB.Stop as e:
        print(e, flush=True); S.run.save("aborted", event="p4c_stop", reason=str(e))
    finally:
        _finish(S, ok)


def evaluate(k):
    plan = D.eval_plan()[k]
    S = session(f"eval_s{k}")
    ok = False
    try:
        S.ph.mark("RUN", mode="p4c_eval", session=k, runtime=RB.lms_json(), code_hash=D.code_hash(),
                  plan=[[x["workload"], x["seed"], x["order"]] for x in plan])
        S.cool_start(RB.COOL)
        for x in plan:
            if time.time() - S.g.t0 + x["est_s"] * D.EST_MARGIN > D.SESSION_LIMIT_S:
                S.ph.mark("SKIP_TRACE", reason="would exceed 44 min", workload=x["workload"], seed=x["seed"]); continue
            run_trace(S, x["workload"], x["seed"], x["order"], "eval")
        ok = True
    except RB.Stop as e:
        print(e, flush=True); S.run.save("aborted", event="p4c_stop", reason=str(e))
    finally:
        _finish(S, ok)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["smoke", "eval"])
    ap.add_argument("--session", type=int, default=1)
    a = ap.parse_args()
    smoke() if a.mode == "smoke" else evaluate(a.session)


if __name__ == "__main__":
    main()
