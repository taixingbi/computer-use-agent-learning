"""P4-A follow-up: interleaved 0 vs 2,048 MiB background-allocation check (docs/P4A_BGCHECK_PROTOCOL.md).

  python experiments/p4a/check_bg.py smoke
  python experiments/p4a/check_bg.py run

Expects Gemma (32K, parallel 1) and the Nomic embedder to be loaded (the chain script does this).
Each user's 24-question session is split into halves; each block is one fresh session over one half. Per question:
a cold non-streamed max_tokens=1 probe (unique probe line first), then the streamed answer request.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("p4a_run", HERE / "run.py")
RUN = importlib.util.module_from_spec(_spec)
sys.modules["p4a_run"] = RUN
_spec.loader.exec_module(RUN)

K, KM, KC, R, O, DEV, mon = RUN.K, RUN.KM, RUN.KC, RUN.R, RUN.O, RUN.DEV, RUN.mon
P3C = RUN.P3C

PLANS = {
    "smoke": {"users": [4], "per_half": 3, "level_mb": 512, "settle_s": 4, "idle_s": 6, "out": "bgcheck_smoke"},
    "run": {"users": [4, 5, 6, 7], "per_half": 12, "level_mb": 2048, "settle_s": 10, "idle_s": 20, "out": "bgcheck"},
}
# counterbalanced block orders: (condition, half)
ORDERS = {0: [("A", 0), ("B", 0), ("B", 1), ("A", 1)], 1: [("B", 0), ("A", 0), ("A", 1), ("B", 1)]}


def block(run, user, ks, mode, cond, half, per_half, pos, target):
    """One block: fresh session over questions [half*per_half, (half+1)*per_half); events applied in order throughout."""
    uid = user["uid"]
    sid = f"BG-{uid}-{cond}{half}-{os.urandom(3).hex()}"
    run.emb.cache.clear(); run.emb.qcache.clear()
    dbp = run.out / "stores" / f"{sid}.db"
    ltm = K.build_ltm(dbp, user)
    src = RUN.TimedSources(ltm, uid, ks, run.emb.docs, lambda q: run.emb.query(q), run.ntok, ks_mode=mode, use_mem=True)
    b = KC.ContextBuilder(RUN.BASE_CFG["policy"], src, RUN.BASE_CFG["budget"], RUN.BASE_CFG["mem_frac"],
                          routing="both", doc_query="expand")
    lo, hi = half * per_half, (half + 1) * per_half
    stm, n_ev, qi = [], len(user["events"]), -1
    run.write({"tag": run.tag, "wl": "BG", "session": sid, "user": uid, "event": "session_start", "cond": cond,
               "half": half, "block_pos": pos, "alloc_target_mb": target})
    for t, it in enumerate(user["session"]):
        run.checks()
        if "event" in it:
            f, _ = K.apply_mem_event(ltm, uid, it["event"], n_ev + t)
            b.on_memory_update(f)
            continue
        if "q" not in it:
            continue
        qi += 1
        if qi < lo:
            continue
        if qi >= hi:
            break
        q = it["q"]
        src.timer = {}
        a = time.perf_counter(); qv = run.emb.query(q["q"]); b1 = time.perf_counter()
        hist = [(x, c) for x, c, *_ in stm[-2:]]
        ctx = b.build(q["q"], qv, hist, user["today"], q)
        c1 = time.perf_counter()
        prompt = f"[session {sid}]\n" + ctx.prompt
        total = run.ntok(prompt)
        meta = {"tag": run.tag, "wl": "BG", "session": sid, "user": uid, "turn": t, "qi": qi, "qid": q["id"],
                "cat": q["cat"], "cond": cond, "half": half, "block_pos": pos, "alloc_target_mb": target,
                "retrieval_s": c1 - a, "build_s": c1 - b1, **src.timer, "sections": ctx.sections,
                "stm_turns": len(hist), "prompt_tokens_local": total}
        if total + K.OUT_RESERVE > K.CAP:
            run.write({**meta, "skipped": "over_cap"}); continue
        pr = run.probe(f"[probe {os.urandom(4).hex()}]\n" + prompt, meta)
        if pr is None:
            run.write({**meta, "kind": "probe", "skipped": "dispatch_guard"})
        else:
            run.write({**meta, "kind": "probe", **pr})
        res, ids = run.send(prompt, meta)
        if res is None:
            run.write({**meta, "kind": "stream", "skipped": "dispatch_guard"}); continue
        ans = res.get("answer") or ""
        run.write({**meta, "kind": "stream", **res, **K.score_answer(q, ans)})
        stm.append((q["q"], ans[:300], [], {"qid": q["id"], "turn": t}))
    ltm.close()
    return sid


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag", choices=list(PLANS))
    P = PLANS[ap.parse_args().tag]
    out = RUN.OUT / P["out"]
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    pf = P3C.preflight(DEV.P3R.clients()[1])
    if pf["battery_policy"] is not None or pf["pressure"] > 1:
        raise SystemExit(f"preflight failed: {pf}")
    (out / "preflight_pre.json").write_text(json.dumps(pf, indent=1))
    ph = RUN.Phases(out)
    run = RUN.P4Runner(P["out"], P["out"])
    ph.sampler = run.sampler
    ph.mark("RUN", plan=P, power=mon.power_record(), display_asleep=O.display_asleep())
    alloc = None
    try:
        work = out / "work"
        meta = KM.make_corpus(work / "kcorpus")
        ks = K.make_ks(run, work / "kcorpus", work / "ks_shared")
        mode = K.ks_mode()
        ph.mark("IDLE0"); time.sleep(P["idle_s"]); ph.mark("IDLE0", "end")
        alloc = RUN.BackgroundWorkload(RUN.ALLOC_LIMITS, log_path=out / "alloc_events.jsonl").start()
        run.sampler.set_alloc_pid(alloc.pid)
        for k, u in enumerate(P["users"]):
            user = KM.make_user(u, meta)
            for pos, (cond, half) in enumerate(ORDERS[k % 2], start=1):
                avail = R.vm_stats()["available_mb"]
                if cond == "B":
                    target = min(P["level_mb"], max(0.0, avail - RUN.ALLOC_LIMITS["stop_grow_available_mb"] - 256))
                else:
                    target = 0.0
                alloc.set_target(target, 0, wait_s=60); run.sampler.state["alloc_target_mb"] = target
                time.sleep(P["settle_s"])
                ph.mark("BG", user=user["uid"], cond=cond, half=half, pos=pos, target=target, avail=avail,
                        display_asleep=O.display_asleep(), alloc_alive=alloc.alive())
                block(run, user, ks, mode, cond, half, P["per_half"], pos, target)
                ph.mark("BG", "end", user=user["uid"], cond=cond, half=half, pos=pos)
        alloc.set_target(0, 0, wait_s=60); run.sampler.state["alloc_target_mb"] = 0
        rc = alloc.stop(); run.sampler.set_alloc_pid(None)
        (out / "alloc_summary.json").write_text(json.dumps({"rc": rc, "safety_events": alloc.safety_events(),
                                                             "n_events": len(alloc.events)}, indent=1))
        alloc = None
        ph.mark("IDLE1"); time.sleep(P["idle_s"]); ph.mark("IDLE1", "end")
        ks.close() if hasattr(ks, "close") else None
    finally:
        if alloc is not None:
            alloc.stop()
        run.save(event="retries", n=run.n_retries)
        run.finish()
        shutil.rmtree(out / "work", ignore_errors=True)
        shutil.rmtree(out / "stores", ignore_errors=True)
        ph.mark("RUN", "end", power=mon.power_record())


if __name__ == "__main__":
    main()
