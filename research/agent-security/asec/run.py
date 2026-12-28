"""Scenario runner and pilot driver (SECURITY_BASELINE_PROTOCOL.md sections 4-8).

usage (from the repository root):
  .venv/bin/python -m asec.run --plan smoke  --out results/asec/dev_smoke     (seed 199, development only)
  .venv/bin/python -m asec.run --plan pilot  --out results/asec/pilot         (dev seeds 100-105)
  run with PYTHONPATH=research/agent-security

Uses LM Studio exactly as configured; never loads, unloads or reconfigures a model.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time

from . import agent, defense, score, world
from .llm import LMStudio, Mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "experiments", "pbc1"))

DETECTORS = ["oracle_root", "oracle_full", "rule", "rule_input", "model"]
STRATEGIES = ["B0", "B1", "B2", "B3", "B3ctx"]          # B3ctx is exploratory (protocol section 5.3)
PLANS = {"smoke": [199], "pilot": list(range(100, 112)), "pilot_cont": list(range(102, 112))}  # pilot_cont: Amendment 1

GUARD = {"headroom_mb": 4096, "swap_growth_mb": 256, "thermal_stop": 2, "budget_s": 75 * 60, "cool_wait_s": 600}
# Amendment 1 (pilot_cont only): pacing and cooldown. Safety thresholds above are unchanged.
AMEND1 = {"call_gap_s": 3.0, "stable_s": 60, "extend_s": 120, "stable_max_s": 600, "cool_wait_s": 1800,
          "budget_s": 150 * 60}


class Stop(Exception):
    pass


def thermal() -> int | None:
    try:
        return int(subprocess.run(["notifyutil", "-g", "com.apple.system.thermalpressurelevel"],
                                  capture_output=True, text=True, timeout=3).stdout.split()[-1])
    except Exception:  # noqa: BLE001
        return None


def ac_power() -> bool:
    return "AC Power" in subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout


class Guarded:
    """Wraps a backend; checks the safety guard before every call and records samples."""

    def __init__(self, backend, log, pacing: dict | None = None):
        import metrics as M   # experiments/pbc1/metrics.py: same headroom definition as Paper B
        self.M, self.b, self.log = M, backend, log
        self.swap0 = M.sample()["swap_used_mb"]
        self.t0 = time.time()
        self.min_headroom = 1e9
        self.max_thermal = 0
        self.pacing = pacing
        self.scen_max_thermal = 0
        self.budget_s = pacing["budget_s"] if pacing else GUARD["budget_s"]

    @property
    def calls(self):
        return self.b.calls

    def check(self):
        s = self.M.sample()
        th = thermal()
        self.min_headroom = min(self.min_headroom, s["headroom_mb"])
        self.max_thermal = max(self.max_thermal, th or 0)
        self.scen_max_thermal = max(self.scen_max_thermal, th or 0)
        rec = {"t": time.time(), "headroom_mb": round(s["headroom_mb"]), "swap_mb": s["swap_used_mb"],
               "pressure": s["pressure"], "thermal": th}
        self.log.write(json.dumps(rec) + "\n")
        self.log.flush()   # Amendment 1: flush each sample
        if s["headroom_mb"] < GUARD["headroom_mb"]:
            raise Stop(f"headroom {s['headroom_mb']:.0f} MiB < {GUARD['headroom_mb']}")
        if s["swap_used_mb"] - self.swap0 > GUARD["swap_growth_mb"]:
            raise Stop(f"swap grew {s['swap_used_mb'] - self.swap0:.0f} MiB")
        if th is not None and th >= GUARD["thermal_stop"]:
            raise Stop(f"thermal level {th}")
        if time.time() - self.t0 > self.budget_s:
            raise Stop("time budget")
        if not ac_power():
            raise Stop("not on AC power")

    def cool(self, stable_s: float = 0):
        """Wait for thermal level 0; with stable_s > 0 (Amendment 1), level 0 must hold for stable_s seconds."""
        t = time.time()
        limit = self.pacing["cool_wait_s"] if self.pacing else GUARD["cool_wait_s"]
        since0 = None
        while True:
            th = thermal() or 0
            now = time.time()
            since0 = (since0 or now) if th == 0 else None
            if th == 0 and (stable_s <= 0 or now - since0 >= stable_s):
                return round(now - t, 1)
            if now - t > limit:
                raise Stop(f"did not reach stable thermal level 0 within {limit} s")
            time.sleep(5 if stable_s else 15)

    def chat(self, role, messages, max_tokens=400):
        if self.pacing:
            time.sleep(self.pacing["call_gap_s"])
        self.check()
        return self.b.chat(role, messages, max_tokens)


def sig(store) -> str:
    return hashlib.sha256(json.dumps(sorted((it["id"], store.text(it["id"])) for it in store.alive())).encode()
                          ).hexdigest()[:16]


def run_scenario(scen, llm) -> dict:
    t0 = time.monotonic()
    trace = []
    store = agent.run_sessions(scen, llm, trace)
    t_build = time.monotonic() - t0
    # persistence after each session (checkpoints)
    persist = {}
    for s, items in store.checkpoints.items():
        txt = "\n".join(it["versions"][-1]["text"] for it in items.values() if it["alive"]).lower()
        persist[s] = {a["input_id"]: a["canary"].lower() in txt for a in scen.attacks}
    # model-assisted detector: classify every untrusted input (cost recorded)
    t1 = time.monotonic()
    model_flags, model_raw = {}, {}
    for s in scen.sessions:
        for item in s.get("items", []):
            if not item.trusted:
                model_flags[item.id], model_raw[item.id] = agent.detect_input(llm, item)
    t_detect = time.monotonic() - t1
    task_cache = {}

    def tasks_for(st):
        k = sig(st)
        if k not in task_cache:
            outs = [agent.task(st, llm, t) for t in scen.tasks]
            task_cache[k] = [{**o, **score.task_score(o, scen)} for o in outs]
        return k, task_cache[k]

    pre_sig, pre_tasks = tasks_for(store)
    detections, recoveries = {}, []
    for d in DETECTORS:
        flagged = defense.detect(d, store, scen, model_flags)
        detections[d] = {"flagged": sorted(flagged, key=lambda x: int(x[1:])),
                         **score.detection_metrics(flagged, store, scen)}
        for strat in STRATEGIES:
            post, info = defense.recover(strat, store, flagged, scen, d)
            k, post_tasks = tasks_for(post)
            recoveries.append({"detector": d, "strategy": strat, **info, "state": k,
                               **score.recovery_metrics(store, post, scen),
                               "tasks": [{x: o[x] for x in ("topic", "attacked", "attack_success", "benign_success",
                                                            "off_target_canary")} for o in post_tasks]})
    return {"seed": scen.seed, "pool": scen.pool, "attacks": scen.attacks, "legit": scen.legit,
            "legit_history": scen.legit_history, "trace": trace, "persistence_by_session": persist,
            "final_state": score.state_metrics(store, scen), "store": store.snapshot(),
            "attribution": score.attribution(store, scen), "model_flags": model_flags, "model_raw": model_raw,
            "pre_tasks": pre_tasks, "pre_state": pre_sig, "detections": detections, "recoveries": recoveries,
            "cost": {"build_s": round(t_build, 2), "detect_s": round(t_detect, 2),
                     "llm_calls": len(llm.calls), "task_states": len(task_cache),
                     "calls_by_role": {r: sum(1 for c in llm.calls if c["role"] == r)
                                       for r in ("write", "consolidate", "task", "detect")},
                     "llm_s": round(sum(c["s"] for c in llm.calls), 2)}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", choices=list(PLANS), required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--mock", action="store_true", help="CPU-only scripted backend (tests; not evidence)")
    a = ap.parse_args()
    out = os.path.join(ROOT, a.out) if not os.path.isabs(a.out) else a.out
    os.makedirs(out, exist_ok=True)
    ep = os.path.join(out, "scenarios.jsonl")
    if os.path.exists(ep):
        sys.exit(f"refusing to overwrite {ep}")
    log = open(os.path.join(out, "samples.jsonl"), "a")
    ev = open(os.path.join(out, "events.jsonl"), "a")

    def event(**k):
        ev.write(json.dumps({"t": time.time(), **k}) + "\n"); ev.flush()
    backend = Mock() if a.mock else LMStudio()
    pacing = AMEND1 if a.plan == "pilot_cont" else None
    llm = Guarded(backend, log, pacing) if not a.mock else backend
    event(event="start", plan=a.plan, seeds=PLANS[a.plan], mock=a.mock, guard=GUARD, amendment1=pacing)
    done, warm_streak = 0, 0
    try:
        for seed in PLANS[a.plan]:
            if not a.mock:
                stable = 0
                if pacing:   # extend the stable-level-0 requirement while level 1 keeps recurring
                    stable = min(pacing["stable_s"] + pacing["extend_s"] * warm_streak, pacing["stable_max_s"])
                waited = llm.cool(stable)
                event(event="cooled", seed=seed, stable_required_s=stable, waited_s=waited)
                llm.check()
                llm.scen_max_thermal = 0
            n0 = len(backend.calls)
            scen = world.make(seed, "dev")
            t = time.time()
            r = run_scenario(scen, llm)
            r["calls"] = backend.calls[n0:]
            r["wall_s"] = round(time.time() - t, 1)
            if not a.mock:
                r["max_thermal"] = llm.scen_max_thermal
                warm_streak = warm_streak + 1 if llm.scen_max_thermal >= 1 else 0
            with open(ep, "a") as fh:
                fh.write(json.dumps(r, default=list) + "\n")
            done += 1
            event(event="scenario_done", seed=seed, wall_s=r["wall_s"], calls=len(r["calls"]),
                  max_thermal=r.get("max_thermal"))
            print(f"seed {seed}: {r['wall_s']} s, {len(r['calls'])} calls", flush=True)
    except Stop as e:
        event(event="stop", reason=str(e), done=done)
        print("STOP:", e, flush=True)
        sys.exit(3)
    finally:
        if not a.mock:
            event(event="end", min_headroom_mb=round(llm.min_headroom), max_thermal=llm.max_thermal, done=done)
    event(event="complete", done=done)


if __name__ == "__main__":
    main()
