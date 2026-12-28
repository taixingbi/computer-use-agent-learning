"""P4-B-V runner (docs/P4BV_PROTOCOL.md). Reuses the P4-B Session: guards, end-of-block sentinel, reset, per-run
server-log verification and checkpoint, no overwrite.

  python experiments/p4bv/run.py smoke
  python experiments/p4bv/run.py val --session K      (K = 1..5)
  python experiments/p4bv/run.py drift --session K    (K = 1..2)
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


RB = _load("p4b_run_for_v", ROOT / "experiments/p4b/run.py")
D = _load("p4bv_design", HERE / "design.py")

DRIFT_ORDER = {1: ["THRASH", "LIGHT", "IDLE", "IDLE", "LIGHT", "THRASH", "LIGHT", "THRASH", "IDLE", "IDLE", "THRASH", "LIGHT"]}
DRIFT_ORDER[2] = DRIFT_ORDER[1][::-1]
HIST_S = 45
CYCLE_EST_S = 3.5 * 60
DRIFT_LIMIT_S = 42 * 60


def session(name, smoke=False):
    S = RB.Session(name, max_elapsed_s=45 * 60, fresh_only=not smoke, require_runtime=True, base="p4bv")
    S.sentinel_pos = "end"
    return S


def gap(S):
    S.ph.mark("GAP", block=S.block + 1); time.sleep(RB.GAP_S); S.ph.mark("GAP", "end")


def val_run(S, cell, rep, mode):
    """One cell run from an empty cache: reset, 60 s idle, blocks with end-of-block sentinels, verification."""
    L, n, p = cell
    order = D.seq(n, p, rep)
    RB.visits = lambda c, _o=order: list(_o)          # fresh ZIPF orders (design.seq); RR and ISO unchanged
    S.ph.mark("VRUN", cell=D.tag(cell), rep=rep, mode=mode, order=order)
    S.reset_cache()
    gap(S)
    S.block_t0 = None
    cm = S.run_cell(cell, rep, mode, force_new_block=True, sentinel_on=True, close_block=True)
    S.verify_cell(cm)


def drift_cycle(S, i, hist, x_prefix, light_prefix, mode):
    cm = {"cell": f"D-{hist}", "L": 4096, "N": 1, "pattern": "DRIFT", "rep": i, "mode": mode, "sentinel_cond": "ON", "hist": hist}
    S.ph.mark("CYCLE", **cm)
    if hist == "IDLE":
        S.ph.mark("HIST_IDLE"); time.sleep(HIST_S); S.ph.mark("HIST_IDLE", "end")
    else:
        S.new_block(cm, gap=False)
        t0, k = time.time(), 0
        while time.time() - t0 < HIST_S:
            if hist == "THRASH":
                sid = f"{mode}-thrash-c{i}-{k}-{os.urandom(3).hex()}"
                content = S.turn_prompt(S.session_prefix(sid, 8192, k), 8192)
            else:
                content = S.turn_prompt(light_prefix, 4096)
            S.one(f"h_{hist.lower()}", content, {"wl": "P4BV", **cm, "k": k})
            k += 1
        S.end_block(cm)
    gap(S)
    S.new_block(cm, gap=False)                                         # warm-up = first request after idle
    S.one("p_x", S.turn_prompt(x_prefix, 4096), {"wl": "P4BV", **cm})
    anchor = S.session_prefix(f"{mode}-anchor-c{i}-{os.urandom(3).hex()}", 4096, i)
    S.one("p_anchor_cold", S.turn_prompt(anchor, 4096), {"wl": "P4BV", **cm})
    for j in range(4):
        S.one("p_anchor_rev", S.turn_prompt(anchor, 4096), {"wl": "P4BV", **cm, "j": j})
    cold2k = S.session_prefix(f"{mode}-cold2k-c{i}-{os.urandom(3).hex()}", 2048, i)
    S.one("p_cold2k", S.turn_prompt(cold2k, 2048), {"wl": "P4BV", **cm})
    S.end_block(cm)
    S.verify_cell(cm)
    gap(S)


def _finish(S, ok):
    (S.out / "guard_checks.json").write_text(json.dumps({"n_checks": S.g.n_checks, "n_runner_checks": S.g.n_extra,
                                                         "n_requests": S.n_req}))
    S.finish(ok)


def smoke():
    S = session("smoke", smoke=True)
    ok = False
    try:
        S.ph.mark("RUN", mode="p4bv_smoke", runtime=RB.lms_json())
        S.cool_start(RB.COOL_SMOKE)
        for cell in ((4096, 4, "ZIPF"), (8192, 4, "RR")):
            val_run(S, cell, 1, "dev-v")
        S.reset_cache(); gap(S)
        x = S.session_prefix(f"dev-drift-X-{os.urandom(3).hex()}", 4096, 0)
        light = S.session_prefix(f"dev-drift-light-{os.urandom(3).hex()}", 4096, 1)
        for i, h in enumerate(("THRASH", "LIGHT", "IDLE"), 1):
            drift_cycle(S, i, h, x, light, "dev-drift")
        ok = True
    except RB.Stop as e:
        print(e, flush=True); S.run.save("aborted", event="p4bv_stop", reason=str(e))
    finally:
        _finish(S, ok)


def val(k):
    plan = D.plan()[k - 1]
    S = session(f"val_s{k}")
    ok = False
    try:
        S.ph.mark("RUN", mode="p4bv_val", session=k, runtime=RB.lms_json(), plan=[[x["tag"], x["rep"]] for x in plan])
        S.cool_start(RB.COOL)
        for x in plan:
            if time.time() - S.g.t0 + x["est_s"] > 44 * 60:
                S.ph.mark("SKIP_CELL", reason="would exceed 45 min", cell=x["tag"], rep=x["rep"]); continue
            val_run(S, tuple(x["cell"]), x["rep"], "val")
        ok = True
    except RB.Stop as e:
        print(e, flush=True); S.run.save("aborted", event="p4bv_stop", reason=str(e))
    finally:
        _finish(S, ok)


def drift(k):
    S = session(f"drift_s{k}")
    ok = False
    try:
        S.ph.mark("RUN", mode="p4bv_drift", session=k, runtime=RB.lms_json(), order=DRIFT_ORDER[k])
        S.cool_start(RB.COOL)
        S.reset_cache(); gap(S)
        x = S.session_prefix(f"drift{k}-X-{os.urandom(3).hex()}", 4096, 0)
        light = S.session_prefix(f"drift{k}-light-{os.urandom(3).hex()}", 4096, 1)
        for i, h in enumerate(DRIFT_ORDER[k], 1):
            if time.time() - S.g.t0 + CYCLE_EST_S > DRIFT_LIMIT_S:
                S.ph.mark("STOP_CYCLES", reason="42 min limit", done=i - 1); break
            drift_cycle(S, i, h, x, light, "drift")
        ok = True
    except RB.Stop as e:
        print(e, flush=True); S.run.save("aborted", event="p4bv_stop", reason=str(e))
    finally:
        _finish(S, ok)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["smoke", "val", "drift"])
    ap.add_argument("--session", type=int, default=1)
    a = ap.parse_args()
    {"smoke": lambda: smoke(), "val": lambda: val(a.session), "drift": lambda: drift(a.session)}[a.mode]()


if __name__ == "__main__":
    main()
