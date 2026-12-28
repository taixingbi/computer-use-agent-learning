"""Paper B R1: episode driver. Starts a fresh mock external system, runs attempt 0 of the agent, restarts it with
--recover after each crash or memory-pressure stop (up to max_attempts), then judges the episode with the oracle.

Only one agent process runs at a time (single resumer; the agent also takes a file lock).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import oracle  # noqa: E402
from toolserver import Client, W_MAX_S  # noqa: E402


def start_server(run_dir, python):
    os.makedirs(run_dir, exist_ok=True)
    db = os.path.join(run_dir, "external.db"); pf = os.path.join(run_dir, "port")
    if os.path.exists(pf):
        os.remove(pf)                                   # never read a stale port from an earlier server
    p = subprocess.Popen([python, os.path.join(HERE, "toolserver.py"), db, pf], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for _ in range(500):
            if os.path.exists(pf):
                break
            time.sleep(0.02)
        c = Client(int(open(pf).read()))
        c.ping()
    except BaseException:
        p.kill(); p.wait()
        raise
    return p, db, pf, c


def episode(task, strategy, run_dir, mode="scripted", fault=None, server_cfg=None, sim=None, damage_before=None,
            max_attempts=4, python=None, agent_python=None, interrupt_mb=0.0, between=None, timeout_s=900):
    """Returns the episode record. damage_before = attempt index before which the newest checkpoint is damaged
    (positive control). between(att, client) is called before each recovery attempt (e.g. start a co-tenant)."""
    python = python or sys.executable
    agent_python = agent_python or python
    if os.path.exists(run_dir):
        shutil.rmtree(run_dir)
    os.makedirs(run_dir)
    tp = os.path.join(run_dir, "task.json"); json.dump(task, open(tp, "w"))
    srv, db, pf, c = start_server(run_dir, python)
    if server_cfg:
        c.configure(**server_cfg)
    attempts, crash_times = [], []
    t0 = time.time()
    try:
        for att in range(max_attempts):
            if damage_before is not None and att == damage_before:
                ck = os.path.join(run_dir, "ckpt")
                if mode == "llm":
                    import kvckpt; kvckpt.damage(ck)
                else:
                    import agent as A; A.sstate_damage(ck)
            if att > 0 and between:
                between(att, c)
            cmd = [agent_python, os.path.join(HERE, "agent.py"), "--run-dir", run_dir, "--port-file", pf, "--task", tp,
                   "--strategy", strategy, "--mode", mode, "--attempt", str(att), "--interrupt-mb", str(interrupt_mb)]
            if fault:
                cmd += ["--fault", json.dumps(fault)]
            if sim:
                cmd += ["--sim", json.dumps(sim)]
            ta = time.time()
            try:
                p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout_s)
                rc, err = p.returncode, p.stderr[-800:]
            except subprocess.TimeoutExpired as ex:      # run() has killed the attempt; recorded, never replaced
                rc, err = "timeout", (ex.stderr or b"")[-800:].decode("utf-8", "replace") if isinstance(ex.stderr, bytes) else str(ex.stderr)[-800:]
            ap = os.path.join(run_dir, f"attempt_{att}.json")
            rec = json.load(open(ap)) if os.path.exists(ap) else {"attempt": att, "events": [], "status": "no_record"}
            if rc == "timeout":
                rec["status"] = "timeout"
            rec.update({"rc": rc, "wall_s": time.time() - ta, "stderr_tail": err})
            attempts.append(rec)
            if p.returncode in (-9, 75):
                crash_times.append(rec.get("t_end", time.time()))
                continue
            break
        if server_cfg and server_cfg.get("delay_s"):
            time.sleep(min(server_cfg["delay_s"], W_MAX_S) + 0.5)     # let a late commit land before judging
    finally:
        srv.terminate(); srv.wait(timeout=10)
    v = oracle.judge(task, db, os.path.join(run_dir, "journal.db"), os.path.join(run_dir, "claim.json"), crash_times, attempts)
    first_t = attempts[0].get("t_start", t0)
    rec_times = [a.get("recover_s") for a in attempts[1:] if a.get("recover_s") is not None]
    return {"task": task["id"], "family": task["family"], "seed": task["seed"], "strategy": strategy, "mode": mode,
            "fault": fault, "server_cfg": server_cfg, "sim": sim, "damage_before": damage_before,
            "n_attempts": len(attempts), "attempt_status": [(a.get("status"), a.get("rc")) for a in attempts],
            "verdict": v, "recover_s": rec_times, "episode_s": time.time() - first_t,
            "journal_bytes": sum(a.get("journal_bytes", 0) for a in attempts),
            "attempts": attempts}
