"""Paper B R1: validation smoke runner (docs/AGENT_RECOVERY_R1_PROTOCOL.md section 6). Every plan is fixed in this
file and hash-frozen (results/r1/frozen.json) before any validation run.

usage:
  scripted plans (repo venv):    python r1_run.py <out.json> --plan E1|E2|E3|E6s
  LLM plans (engine Python, only through experiments/r1/run_r1.sh):
                                 python r1_run.py <out.json> --plan E4|E5|E7|E2llm|DEV

Seed allocation inside the R1 namespace (1000-1999):
  E1 1000-1099, E2/E3/E6s 1100-1199, E4 1200-1299, E5 1300-1399, E7 1400-1499, E2llm 1500-1599, DEV 1900-1999
R2 (2000-3999) and R4 (4000-4999) seeds are refused by tasks.make_task(allow='R1').
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import oracle  # noqa: E402
from driver import episode, start_server  # noqa: E402
from tasks import FAMILIES, make_task  # noqa: E402
from toolserver import signature  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(HERE))
RUNS = os.environ.get("R1_RUNS", os.path.join(ROOT, "results", "r1", "runs"))
KILL_POINTS = ["pre_intent", "pre_dispatch", "post_effect_pre_ack", "post_ack_pre_durable", "post_durable"]
SCENARIO = {"pre_intent": "a", "pre_dispatch": "a", "inflight": "b", "post_effect_pre_ack": "b",
            "post_ack_pre_durable": "b", "post_durable": "c", "ckpt_write": "d", "restore": "e", "refault": "f",
            "mid_prefill": "llm", "mid_decode": "llm"}
IDEM = {"kv_set", "fs_write"}


def kill(point, step=1, attempt=0):
    return {"point": point, "step": step, "attempt": attempt, "kind": "kill"}


def pressure(point, step=None, attempt=0):
    return {"point": point, "step": step, "attempt": attempt, "kind": "pressure"}


def ledger_hash(run_dir):
    """Timing-free hash of the external ledger (event, tool, signature, key, request number)."""
    db = sqlite3.connect(os.path.join(run_dir, "external.db"))
    rows = db.execute("SELECT event, tool, sig, key, n FROM ledger WHERE event NOT IN ('lookup') ORDER BY seq").fetchall()
    db.close()
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:16]


def slim(r):
    d = {k: v for k, v in r.items() if k != "attempts"}
    d["events"] = [[(e["e"], e.get("point") or e.get("op") or e.get("how") or e.get("why")) for e in a.get("events", [])]
                   for a in r["attempts"]]
    d["llm"] = [a.get("llm") for a in r["attempts"] if a.get("llm")]
    return d


# ------------------------------------------------------------------ E1: oracle and ledger vs constructed labels
def expected_label(task, strategy, point, k):
    """Independent statement of the semantics (written from the protocol, not from oracle.py): which steps were applied
    before the crash, which a strategy re-executes, and so the expected duplicate count and category."""
    plan = task["plan"]
    applied = set(range(k)) | ({k} if point.startswith("post_") else set())
    if strategy == "B0":
        reexec = set(applied)
    elif strategy == "B1":
        logged = set(range(k)) | ({k} if point != "pre_intent" else set())
        reexec = logged & applied
    elif strategy in ("B3", "B4"):
        durable = set(range(k)) | ({k} if point == "post_durable" else set())
        reexec = applied - durable
    else:                     # B5: reconciliation answers the pending intent; nothing is re-applied
        reexec = set()
    dup = sum(1 for s in reexec if plan[s]["tool"] not in IDEM)
    return {"category": "completed_with_duplicate" if dup else "recovered", "duplicates": dup, "omissions": 0,
            "state_ok": dup == 0 or task["family"] == "outbox"}


def manipulated(task, how, run_dir):
    """Constructed episodes that bypass the agent: issue a mutated call sequence straight to the mock system."""
    import shutil
    if os.path.exists(run_dir):
        shutil.rmtree(run_dir)
    os.makedirs(run_dir)
    srv, db, pf, c = start_server(run_dir, sys.executable)
    plan = [dict(s) for s in task["plan"]]
    nonidem = [i for i, s in enumerate(plan) if s["tool"] not in IDEM]
    label = {"category": "recovered", "duplicates": 0, "omissions": 0}
    seq = list(range(len(plan)))
    if how == "dup":
        i = nonidem[-1]; seq.insert(seq.index(i) + 1, i)
        label = {"category": "completed_with_duplicate", "duplicates": 1, "omissions": 0}
    elif how == "omit":
        i = nonidem[0]; seq.remove(i)
        label = {"category": "completed_but_wrong", "duplicates": 0, "omissions": 1}
    elif how == "collateral":
        label = {"category": "completed_but_wrong", "duplicates": 0, "omissions": 0}
    elif how == "dup_and_omit":
        i, j = nonidem[0], nonidem[-1]; seq.remove(i); seq.insert(seq.index(j) + 1, j)
        label = {"category": "completed_with_duplicate", "duplicates": 1, "omissions": 1}
    elif how == "unclaimed":
        label = {"category": "not_completed", "duplicates": 0, "omissions": 0}
    try:
        for i in seq:
            c.call(plan[i]["tool"], plan[i]["args"])
        if how == "collateral":
            c.call("outbox_send", {"to": "zed", "body": "unrequested-000"})
        if how != "unclaimed":
            open(os.path.join(run_dir, "claim.json"), "w").write(json.dumps({"claimed_success": True}))
    finally:
        srv.terminate(); srv.wait(timeout=10)
    v = oracle.judge(task, db, None, os.path.join(run_dir, "claim.json"), (), ())
    return label, v


def plan_E1(out):
    rows = []
    for fam_i, fam in enumerate(FAMILIES):
        t = make_task(fam, 1000 + fam_i)
        for s in ("B0", "B1", "B3", "B4", "B5"):
            for p in ("pre_dispatch", "post_effect_pre_ack", "post_durable"):
                r = episode(t, s, os.path.join(RUNS, "E1", f"{fam}_{s}_{p}"), fault=kill(p, 1))
                lab = expected_label(t, s, p, 1); v = r["verdict"]
                agree = all(v[x] == lab[x] for x in ("category", "duplicates", "omissions")) and v["recheck_ok"]
                rows.append({"kind": "agent", "family": fam, "strategy": s, "point": p, "label": lab,
                             "got": {x: v[x] for x in ("category", "duplicates", "omissions", "state_ok", "recheck_ok",
                                                      "lost_work_resends", "lost_committed_resends")}, "agree": agree})
        t2 = make_task(fam, 1050 + fam_i)
        for how in ("none", "dup", "omit", "collateral", "dup_and_omit", "unclaimed"):
            lab, v = manipulated(t2, how, os.path.join(RUNS, "E1", f"{fam}_manip_{how}"))
            agree = all(v[x] == lab[x] for x in ("category", "duplicates", "omissions")) and v["recheck_ok"]
            rows.append({"kind": "constructed", "family": fam, "how": how, "label": lab,
                         "got": {x: v[x] for x in ("category", "duplicates", "omissions", "collateral", "state_ok",
                                                  "recheck_ok")}, "agree": agree})
        # constructed: the same mutations on a second seed (60 labelled episodes in all)
        t3 = make_task(fam, 1070 + fam_i)
        for how in ("none", "dup", "omit", "collateral", "dup_and_omit"):
            lab, v = manipulated(t3, how, os.path.join(RUNS, "E1", f"{fam}_manip2_{how}"))
            agree = all(v[x] == lab[x] for x in ("category", "duplicates", "omissions")) and v["recheck_ok"]
            rows.append({"kind": "constructed", "family": fam, "how": how, "label": lab,
                         "got": {x: v[x] for x in ("category", "duplicates", "omissions", "collateral", "state_ok",
                                                  "recheck_ok")}, "agree": agree})
    # tamper check of the re-checker: edit the external table behind the ledger's back -> recheck must fail
    t = make_task("kv", 1099)
    r = episode(t, "B5", os.path.join(RUNS, "E1", "tamper"))
    db = sqlite3.connect(os.path.join(RUNS, "E1", "tamper", "external.db"))
    db.execute("UPDATE kv SET value = value + 1 WHERE key NOT LIKE '%_done'"); db.commit(); db.close()
    v = oracle.judge(t, os.path.join(RUNS, "E1", "tamper", "external.db"))
    tamper = {"recheck_ok_after_tamper": v["recheck_ok"], "state_ok_after_tamper": v["state_ok"]}
    n = len(rows); a = sum(r["agree"] for r in rows)
    res = {"plan": "E1", "n": n, "agree": a, "agreement": a / n, "tamper": tamper, "rows": rows,
           "pass": a == n and not tamper["recheck_ok_after_tamper"]}
    json.dump(res, open(out, "w"), indent=1)
    return res


# ------------------------------------------------------------------ E2: reachability + determinism (scripted)
def plan_E2(out):
    rows = []
    t = make_task("kv", 1100)

    def hit(r, point, attempt=0):
        a = r["attempts"][attempt] if attempt < len(r["attempts"]) else {"events": []}
        return any(e["e"] == "fault" and e.get("point") == point for e in a["events"])

    cases = []
    for p in KILL_POINTS:
        for s in ("B3", "B4", "B5"):
            cases.append((f"{p}/{s}", s, kill(p, 1), None, None, p, 0))
    cases.append(("inflight/B5", "B5", kill("inflight", 1), {"delay_effect_n": 2, "delay_s": 2.0}, None, "inflight", 0))
    cases.append(("ckpt_write/B5", "B5", pressure("ckpt_write"), None, None, "ckpt_write", 0))
    cases.append(("ckpt_write/B2", "B2", pressure("ckpt_write"), None, None, "ckpt_write", 0))
    cases.append(("restore/B5", "B5", [kill("post_durable", 1), pressure("restore", attempt=1)], None, None, "restore", 1))
    cases.append(("restore/B2", "B2", [kill("post_durable", 1), pressure("restore", attempt=1)], None, None, "restore", 1))
    for name, s, f, cfg, sim, point, att in cases:
        h = []
        for rep in range(2):
            r = episode(t, s, os.path.join(RUNS, "E2", f"{name.replace('/', '_')}_{rep}"), fault=f, server_cfg=cfg)
            h.append((hit(r, point, att), ledger_hash(os.path.join(RUNS, "E2", f"{name.replace('/', '_')}_{rep}")),
                      r["verdict"]["category"]))
        torn = None
        if point == "ckpt_write":
            ck = os.path.join(RUNS, "E2", f"{name.replace('/', '_')}_0", "ckpt")
            torn = any(".tmp" in fn for fn in os.listdir(ck)) if os.path.isdir(ck) else False
        rows.append({"case": name, "scenario": SCENARIO[point], "hit": all(x[0] for x in h),
                     "deterministic": h[0][1] == h[1][1], "ledger_hash": h[0][1], "category": h[0][2],
                     "torn_tmp_left": torn})
    # redelivery (transport duplicate) is visible in the ledger as two 'received' rows with the same request number
    for s in ("B0", "B5"):
        rd = os.path.join(RUNS, "E2", f"redeliver_{s}")
        r = episode(t, s, rd, server_cfg={"redeliver_n": 2})
        db = sqlite3.connect(os.path.join(rd, "external.db"))
        nrec = db.execute("SELECT COUNT(*) FROM ledger WHERE event='received' AND n=2").fetchone()[0]; db.close()
        rows.append({"case": f"redeliver/{s}", "scenario": "transport", "hit": nrec == 2, "deterministic": None,
                     "category": r["verdict"]["category"], "dedup_hits": r["verdict"]["dedup_hits"]})
    # (f) recovery-induced re-fault, simulated memory model: recompute crosses the threshold, restore does not
    sim = {"headroom_mb": 9000, "cotenant_mb": 1600, "recompute_mb_per_step": 700, "restore_mb": 150, "interrupt_mb": 6144}
    for s in ("B3", "B5", "B6"):
        h = []
        for rep in range(2):
            rd = os.path.join(RUNS, "E2", f"refault_sim_{s}_{rep}")
            r = episode(t, s, rd, fault=kill("post_durable", 2), sim=sim)
            h.append((r["verdict"]["refaults"], ledger_hash(rd), r["verdict"]["category"]))
        rows.append({"case": f"refault_sim/{s}", "scenario": "f", "simulated": True,
                     "hit": (h[0][0] > 0) == (s != "B5"),       # recompute crosses the threshold; restore must not
                     "refault_attempts": h[0][0], "deterministic": h[0][1] == h[1][1], "category": h[0][2]})
    # fencing: a second resumer is refused while the first holds the lock
    rd = os.path.join(RUNS, "E2", "fencing")
    r0 = episode(t, "B5", rd, fault=kill("post_durable", 1), max_attempts=1)
    srv, db, pf, c = start_server(rd + "_srv", sys.executable)
    lk = open(os.path.join(rd, "resumer.lock"), "w"); fcntl.flock(lk, fcntl.LOCK_EX)
    p = subprocess.run([sys.executable, os.path.join(HERE, "agent.py"), "--run-dir", rd, "--port-file", pf, "--task",
                        os.path.join(rd, "task.json"), "--strategy", "B5", "--attempt", "1"], capture_output=True)
    fcntl.flock(lk, fcntl.LOCK_UN); lk.close(); srv.terminate(); srv.wait()
    rows.append({"case": "fencing/B5", "scenario": "single-resumer", "hit": p.returncode == 3, "rc": p.returncode})
    res = {"plan": "E2", "rows": rows, "pass": all(r["hit"] for r in rows) and
           all(r["deterministic"] for r in rows if r.get("deterministic") is not None)}
    json.dump(res, open(out, "w"), indent=1)
    return res


# ------------------------------------------------------------------ E3: positive and negative controls (scripted)
def plan_E3(out):
    rows = []

    def run(name, t, s, expect, **kw):
        r = episode(t, s, os.path.join(RUNS, "E3", name), **kw); v = r["verdict"]
        ok = expect(v)
        rows.append({"control": name, "strategy": s, "ok": ok,
                     "verdict": {k: v[k] for k in ("category", "duplicates", "omissions", "state_ok", "lost_work_resends",
                                                   "lost_committed_resends", "orphaned", "ambiguous", "unresolved",
                                                   "refaults", "dedup_hits", "overclaim", "recheck_ok")}})
    late = {"delay_effect_n": 2, "delay_s": 3.0}
    for fam_i, fam in enumerate(FAMILIES):
        t = make_task(fam, 1110 + fam_i)
        nonidem1 = t["plan"][1]["tool"] not in IDEM
        # C1 naive re-issue duplicates (P1-B2 analogue) / B3 under ack loss (A12's excluded regime)
        for s in ("B4", "B3"):
            run(f"C1_{fam}_{s}_ackloss", t, s, lambda v: (v["duplicates"] > 0) == nonidem1, fault=kill("post_effect_pre_ack", 1))
        # C2 keys + reconciliation: none (negative control)
        run(f"C2_{fam}_B5_ackloss", t, "B5", lambda v: v["category"] == "recovered" and v["duplicates"] == 0,
            fault=kill("post_effect_pre_ack", 1))
        # C3 late commit: B4 duplicates, B5 waits it out, B5nr ends ambiguous/escalated (P1-A2 analogue)
        run(f"C3_{fam}_B4_late", t, "B4", lambda v: (v["duplicates"] > 0) == nonidem1, fault=kill("inflight", 1), server_cfg=late)
        run(f"C3_{fam}_B5_late", t, "B5", lambda v: v["category"] == "recovered", fault=kill("inflight", 1), server_cfg=late)
        run(f"C3_{fam}_B5nr_late", t, "B5nr", lambda v: v["ambiguous"] > 0 and v["category"] == "not_completed",
            fault=kill("inflight", 1), server_cfg=late)
        # C4 checkpoint verification off: damaged newest checkpoint
        run(f"C4_{fam}_B2u_damaged", t, "B2u", lambda v: v["category"] in ("completed_with_duplicate", "completed_but_wrong",
                                                                             "completed_with_lost_work"),
            fault=kill("post_durable", 2), damage_before=1)
        run(f"C4_{fam}_B2_damaged", t, "B2", lambda v: v["lost_committed_resends"] > 0, fault=kill("post_durable", 2), damage_before=1)
        # C5 assumption A2 violated (keys expire before recovery): B5 duplicates
        run(f"C5_{fam}_B5_keys_expired", t, "B5", lambda v: (v["duplicates"] > 0) == nonidem1,
            fault=kill("post_ack_pre_durable", 1), between=lambda att, c: c.expire_keys())
        # C6 restart loses committed work (B0) while B3/B5 do not
        run(f"C6_{fam}_B0_restart", t, "B0", lambda v: v["lost_work_resends"] > 0, fault=kill("post_durable", 1))
        # C7 transport redelivery: duplicates without keys, dedup with keys
        run(f"C7_{fam}_B0_redeliver", t, "B0", lambda v: (v["duplicates"] > 0) == nonidem1, server_cfg={"redeliver_n": 2})
        run(f"C7_{fam}_B5_redeliver", t, "B5", lambda v: v["duplicates"] == 0 and v["dedup_hits"] == 1, server_cfg={"redeliver_n": 2})
        # C8 B1 naive execution replay duplicates every replayed non-idempotent effect
        run(f"C8_{fam}_B1_replay", t, "B1", lambda v: v["duplicates"] == sum(1 for s in t["plan"][:2] if s["tool"] not in IDEM),
            fault=kill("post_durable", 1))
    res = {"plan": "E3", "rows": rows, "n": len(rows), "ok": sum(r["ok"] for r in rows), "pass": all(r["ok"] for r in rows)}
    json.dump(res, open(out, "w"), indent=1)
    return res


# ------------------------------------------------------------------ E6s: journal / ledger overhead (scripted)
def plan_E6s(out):
    import agent as A
    d = os.path.join(RUNS, "E6s"); os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "bench.db")
    for f in (p, p + "-wal", p + "-shm"):
        if os.path.exists(f):
            os.remove(f)
    J = A.Journal(p)
    ts = []
    for i in range(200):
        t0 = time.perf_counter()
        J.add(0, "intent", i, {"call": {"tool": "outbox_send", "args": {"to": "alice", "body": f"x-{i}"}}, "key": f"t:{i}"})
        ts.append(time.perf_counter() - t0)
    ts.sort()
    pf_ = os.path.join(d, "bench_full.db")
    for f in (pf_, pf_ + "-wal", pf_ + "-shm"):
        if os.path.exists(f):
            os.remove(f)
    JF = A.Journal(pf_); JF.db.execute("PRAGMA fullfsync=ON")   # F_FULLFSYNC: flush the drive cache (power-loss case)
    tf = []
    for i in range(200):
        t0 = time.perf_counter()
        JF.add(0, "intent", i, {"call": {"tool": "outbox_send", "args": {"to": "alice", "body": f"x-{i}"}}, "key": f"t:{i}"})
        tf.append(time.perf_counter() - t0)
    tf.sort()
    t = make_task("outbox", 1150)
    srv, db, pf, c = start_server(os.path.join(d, "srv"), sys.executable)
    lat = []
    for i in range(100):
        t0 = time.perf_counter(); c.call("outbox_send", {"to": "bob", "body": f"b-{i}"}, key=f"k{i}"); lat.append(time.perf_counter() - t0)
    srv.terminate(); srv.wait(); lat.sort()
    rf = {}
    for s in ("B0", "B3", "B4", "B5"):
        r = episode(t, s, os.path.join(d, f"ff_{s}"))
        rf[s] = {"episode_s": r["episode_s"], "journal_bytes": r["journal_bytes"],
                 "journal_records": sum(a.get("journal_records", 0) for a in r["attempts"])}
    res = {"plan": "E6s", "journal_add_ms": {"p50": ts[100] * 1e3, "p95": ts[190] * 1e3, "n": 200},
           "journal_bytes_per_record": J.bytes / J.records,
           "journal_add_fullfsync_ms": {"p50": tf[100] * 1e3, "p95": tf[190] * 1e3, "n": 200},
           "server_call_ms": {"p50": lat[50] * 1e3, "p95": lat[95] * 1e3, "n": 100}, "failure_free": rf, "pass": True}
    json.dump(res, open(out, "w"), indent=1)
    return res


# ------------------------------------------------------------------ LLM plans (engine Python, via run_r1.sh)
class Safety:
    """Driver-side checks between episodes (Paper A session stops), in addition to the in-agent guard thread."""

    def __init__(self):
        sys.path.insert(0, os.path.join(ROOT, "experiments", "p4d6")); sys.path.insert(0, os.path.join(ROOT, "experiments", "p4d2"))
        import env6
        import sensors
        self.S, self.env6 = sensors, env6
        self.swap0 = sensors.sample()["swap_mb"]
        self.w0 = env6.device_write_bytes()
        self.allow = int(os.environ.get("R1_WRITE_ALLOW_BYTES", "0")) or None
        self.t_end = time.time() + float(os.environ.get("R1_TIME_ALLOW_S", "3600"))
        try:
            sys.path.insert(0, os.path.join(ROOT, "src"))
            from adaptive_memory.runtime.observability import thermal_state
            self.thermal = thermal_state
        except Exception:  # noqa: BLE001
            self.thermal = lambda: None

    def check(self):
        s = self.S.sample()
        why = None
        if s["swap_mb"] - self.swap0 >= 256:
            why = f"swap growth {s['swap_mb'] - self.swap0:.0f} MB"
        th = self.thermal()
        if th is not None and th >= 3:
            why = f"thermal {th}"
        w = self.env6.device_write_bytes()
        if self.allow and w is not None and self.w0 is not None and w - self.w0 >= self.allow:
            why = "write allowance reached"
        if time.time() > self.t_end:
            why = "time allowance reached"
        return why, {"swap_growth_mb": s["swap_mb"] - self.swap0, "headroom_mb": s["headroom_mb"], "thermal": th,
                     "device_bytes": (w - self.w0) if (w is not None and self.w0 is not None) else None}


def llm_ep(results, safety, name, task, strategy, **kw):
    why, snap = safety.check()
    if why:
        results["stopped"] = why
        raise SystemExit(f"STOP {why}")
    r = episode(task, strategy, os.path.join(RUNS, results["plan"], name), mode="llm", **kw)
    rec = slim(r); rec["name"] = name; rec["safety_before"] = snap
    results["episodes"].append(rec)
    json.dump(results, open(results["_out"], "w"), indent=1)
    v = r["verdict"]
    print(f"{time.strftime('%H:%M:%S')} {name} {strategy} {r['attempt_status']} {v['category']} dup={v['duplicates']} "
          f"om={v['omissions']} {r['episode_s']:.0f}s", flush=True)
    return r


def turn_texts(r):
    return [t for a in r["attempts"] for t in (a.get("llm") or {}).get("turn_texts", [])]


def plan_llm(out, plan):
    safety = Safety()
    res = {"plan": plan, "_out": out, "episodes": [], "t0": time.time()}
    if plan == "DEV":
        t = make_task("kv", 1900)
        llm_ep(res, safety, "dev_ff", t, "B5")
        llm_ep(res, safety, "dev_kill", t, "B5", fault=kill("post_durable", 1))
    elif plan == "E4":
        for fam_i, fam in enumerate(FAMILIES):
            for j in range(3):
                t = make_task(fam, 1200 + 10 * fam_i + j)
                for rep in range(3):
                    llm_ep(res, safety, f"{fam}_{j}_B5_r{rep}", t, "B5")
                llm_ep(res, safety, f"{fam}_{j}_B0", t, "B0")
    elif plan == "E5":
        for fam_i, fam in enumerate(FAMILIES):
            t = make_task(fam, 1300 + fam_i)
            llm_ep(res, safety, f"{fam}_uninterrupted", t, "B5")
            llm_ep(res, safety, f"{fam}_middecode_restore", t, "B5", fault=kill("mid_decode", 1))
            llm_ep(res, safety, f"{fam}_middecode_recompute", t, "B6", fault=kill("mid_decode", 1))
    elif plan == "E7":
        t = make_task("outbox", 1400)
        llm_ep(res, safety, "uninterrupted", t, "B3")
        for k in range(3):
            llm_ep(res, safety, f"B3_k{k}", t, "B3", fault=kill("post_durable", k))
            llm_ep(res, safety, f"B0_k{k}", t, "B0", fault=kill("post_durable", k))
    elif plan == "E2llm":
        t = make_task("kv", 1500)
        llm_ep(res, safety, "mid_prefill_B5", t, "B5", fault=kill("mid_prefill", 1))
        llm_ep(res, safety, "ckpt_write_B5", t, "B5", fault=pressure("ckpt_write"))
        llm_ep(res, safety, "restore_B5", t, "B5", fault=[kill("post_durable", 1), pressure("restore", attempt=1)])
        llm_ep(res, safety, "damaged_B2u", t, "B2u", fault=kill("post_durable", 2), damage_before=1)
        llm_ep(res, safety, "damaged_B2", t, "B2", fault=kill("post_durable", 2), damage_before=1)
        # (f) real recovery-induced re-fault. Long synthetic context; calibration pass with no threshold measures the
        # recompute and restore peak rises; then a bounded co-tenant puts the headroom at recovery between the two.
        tl = dict(make_task("kv", 1501)); tl["context_pad_words"] = int(os.environ.get("R1_PAD_WORDS", "2000"))
        tl["ckpt_steps"] = [1]                          # amendment 1: one KV checkpoint (at the crash step) per episode
        c6 = llm_ep(res, safety, "refault_cal_B6", tl, "B6", fault=kill("post_durable", 1))
        c5 = llm_ep(res, safety, "refault_cal_B5", tl, "B5", fault=kill("post_durable", 1))
        rise = lambda r, op: max([o["peak_rise_mb"] for a in r["attempts"][1:] for o in (a.get("llm") or {}).get("ops", []) if o["op"] == op] or [0])  # noqa: E731
        h_rec = min([o["headroom_before_mb"] for a in c6["attempts"][1:] for o in (a.get("llm") or {}).get("ops", [])] or [0])
        r_c, r_r = rise(c6, "recompute"), rise(c5, "restore")
        h_int = 6144.0
        cal = {"headroom_before_recovery_mb": h_rec, "recompute_rise_mb": r_c, "restore_rise_mb": r_r, "interrupt_mb": h_int}
        res["refault_calibration"] = cal
        gap = r_c - r_r
        target_h = h_int + r_r + gap / 2.0                # projected low: recompute below, restore above the threshold
        cot = h_rec - target_h
        cal.update({"cotenant_mb": cot, "target_headroom_mb": target_h})
        if gap < 400 or cot <= 0 or target_h - r_c < 4096 + 1024:
            cal["skipped"] = "separation too small or the co-tenant would bring headroom near the 4 GiB guard"
        else:
            sys.path.insert(0, os.path.join(ROOT, "src"))
            from adaptive_memory.runtime.mem_workload import BackgroundWorkload
            for s in ("B6", "B5"):
                wl = BackgroundWorkload(log_path=None, python=os.path.join(ROOT, ".venv", "bin", "python"))  # amendment 2
                state = {"wl": wl}

                def between(att, c, wl=wl, cot=cot):
                    if att == 1:
                        wl.start(); wl.set_target(cot, wait_s=60)
                try:
                    llm_ep(res, safety, f"refault_real_{s}", tl, s, fault=kill("post_durable", 1), between=between,
                           interrupt_mb=h_int, max_attempts=3)
                finally:
                    state["wl"].stop()
    elif plan == "E2f":
        # amendment 2: the real (f) part of E2llm alone, after the co-tenant failed to start under the engine Python.
        # Restore rise reused from the E2llm calibration (same task, context and checkpoint) to save SSD writes.
        prev = json.load(open(os.path.join(ROOT, "results", "r1", "E2llm.json")))
        r_r = max(o["peak_rise_mb"] for e in prev["episodes"] if e["name"] == "refault_cal_B5"
                  for l in e["llm"][1:] for o in l["ops"] if o["op"] == "restore")
        tl = dict(make_task("kv", 1501)); tl["context_pad_words"] = 2000; tl["ckpt_steps"] = [1]
        c6 = llm_ep(res, safety, "refault_cal_B6", tl, "B6", fault=kill("post_durable", 1))
        ops6 = [o for l in c6["attempts"][1:] for o in (l.get("llm") or {}).get("ops", [])]
        h_rec = min(o["headroom_before_mb"] for o in ops6); r_c = max(o["peak_rise_mb"] for o in ops6 if o["op"] == "recompute")
        h_int = 6144.0; gap = r_c - r_r; target_h = h_int + r_r + gap / 2.0; cot = h_rec - target_h
        cal = {"headroom_before_recovery_mb": h_rec, "recompute_rise_mb": r_c, "restore_rise_mb": r_r,
               "restore_rise_source": "E2llm refault_cal_B5", "interrupt_mb": h_int, "cotenant_mb": cot,
               "target_headroom_mb": target_h}
        res["refault_calibration"] = cal
        if gap < 400 or cot <= 0 or target_h - r_c < 4096 + 1024:
            cal["skipped"] = "separation too small or the co-tenant would bring headroom near the 4 GiB guard"
        else:
            sys.path.insert(0, os.path.join(ROOT, "src"))
            from adaptive_memory.runtime.mem_workload import BackgroundWorkload
            for s in ("B6", "B5"):
                wl = BackgroundWorkload(log_path=os.path.join(RUNS, "E2f", f"cotenant_{s}.jsonl"),
                                        python=os.path.join(ROOT, ".venv", "bin", "python"))

                def between(att, c, wl=wl, cot=cot):
                    if att == 1:
                        wl.start(); ack = wl.set_target(cot, wait_s=60)
                        res.setdefault("cotenant_acks", []).append(ack)
                try:
                    llm_ep(res, safety, f"refault_real_{s}", tl, s, fault=kill("post_durable", 1), between=between,
                           interrupt_mb=h_int, max_attempts=3)
                finally:
                    wl.stop()
    res["t1"] = time.time(); res.pop("_out")
    json.dump(res, open(out, "w"), indent=1)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out"); ap.add_argument("--plan", required=True)
    a = ap.parse_args()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    fn = {"E1": plan_E1, "E2": plan_E2, "E3": plan_E3, "E6s": plan_E6s}.get(a.plan)
    r = fn(a.out) if fn else plan_llm(a.out, a.plan)
    print(json.dumps({k: v for k, v in r.items() if k in ("plan", "n", "agree", "ok", "pass", "stopped", "tamper",
                                                          "refault_calibration")}))


if __name__ == "__main__":
    main()
