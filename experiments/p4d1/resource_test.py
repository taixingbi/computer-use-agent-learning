"""P4-D1 Phase D: real resource-aware control under a bounded co-tenant (docs/P4D1_PROTOCOL.md section 7).

  EPY experiments/p4d1/resource_test.py <out.json> [--smoke]

Run only through experiments/p4d0/run_mlx.sh (AC check, every LM Studio model unloaded, restore). Synthetic text.
The co-tenant is the P3-R2 BackgroundWorkload (incompressible 64 MiB mmaps), capped at 2,048 MiB, with its own
guards; this harness adds the section 1 guard (swap growth > 256 MB or pressure >= 2 for 10 s -> stop co-tenant,
abort). State files are ours, under the output directory, deleted at the end.
"""
from __future__ import annotations

import json
import os
import shutil
import statistics
import sys
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4c1"))
import ossignals as O  # noqa: E402  (also puts src/ on sys.path)
import mlx.core as mx  # noqa: E402
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402
import kvdelta as D  # noqa: E402
from adaptive_memory.runtime.mem_workload import BackgroundWorkload  # noqa: E402

MiB = 2**20
COTENANT_MB, RAMP_MB_S = 2048.0, 512.0
CO_LIMITS = {"max_mb": 2048.0}
VENV_PY = os.path.join(O.ROOT, ".venv", "bin", "python")
N_SESS, PREFIX = 12, 1024
TICK_S = 0.25
GUARD_SWAP_MB, GUARD_PRESSURE_S = 256.0, 10.0


class Guard:
    def __init__(self):
        self.swap0 = O.RM.swap()["swap_used_mb"]
        self.p_since = None
        self.tripped = None

    def check(self, s):
        if s["swap_used_mb"] - self.swap0 > GUARD_SWAP_MB:
            self.tripped = f"swap growth {s['swap_used_mb'] - self.swap0:.0f} MB"
        if s["pressure"] >= 2:
            self.p_since = self.p_since or time.time()
            if time.time() - self.p_since > GUARD_PRESSURE_S:
                self.tripped = "pressure >= 2 for > 10 s"
        else:
            self.p_since = None
        if s["pressure"] >= 4:
            self.tripped = "pressure critical"
        return self.tripped


def schedule(smoke):
    # (t_start, target_mb): 0 until 20 s, 2048 until 60 s, then 0 until 100 s (smoke: 5/15/25 s)
    return ([(0, 0.0), (5, COTENANT_MB), (15, 0.0)], 25.0) if smoke else ([(0, 0.0), (20, COTENANT_MB), (60, 0.0)], 100.0)


def trial(store, names, sizes, b_cfg, cotenant, smoke, tag, out_dir):
    rb = O.ResourceBudget(b_cfg)
    cal = rb.calibrate()
    guard = Guard()
    sched, T_END = schedule(smoke)
    lru = list(names)                       # resident, oldest first
    offloaded = []                          # most recently offloaded last
    ticks, sheds, readmits, restore_fail = [], [], [], 0
    w = None
    if cotenant:
        w = BackgroundWorkload({**CO_LIMITS}, log_path=os.path.join(out_dir, f"cotenant_{tag}.jsonl"), python=VENV_PY).start()
    t0 = time.time()
    k_sched = 0
    try:
        while True:
            el = time.time() - t0
            if el >= T_END:
                break
            while k_sched < len(sched) and el >= sched[k_sched][0]:
                if w is not None:
                    w.set_target(sched[k_sched][1], RAMP_MB_S)
                k_sched += 1
            target = sched[k_sched - 1][1] if cotenant else 0.0
            td = time.perf_counter()
            b = rb.tick(force=True)
            dec_s = time.perf_counter() - td
            s = rb.log[-1]
            if guard.check(s):
                break
            res = store.resident_bytes() / MiB
            shed_mb, f_before = 0.0, s["footprint_mb"]
            op_s = 0.0
            while res > b and lru:
                v = lru.pop(0)
                n, d = store.offload(v)
                op_s += d
                shed_mb += sizes[v]; offloaded.append(v)
                res = store.resident_bytes() / MiB
            if shed_mb:
                mx.clear_cache(); time.sleep(0.3)
                f_after = O.RM.proc_mem(os.getpid())["footprint_mb"]
                sheds.append({"el": el, "b": b, "shed_mb": shed_mb, "fp_before": f_before, "fp_after": f_after, "op_s": op_s})
            # re-admission (restore on budget recovery, most recently offloaded first, verified)
            while offloaded and res + sizes[offloaded[-1]] <= b:
                v = offloaded.pop()
                ok, d, info = store.restore(v)
                if not ok:
                    restore_fail += 1
                    store.forget_file(v); store.recompute(v)
                lru.append(v)
                res = store.resident_bytes() / MiB
                readmits.append({"el": el, "sid": v, "ok": ok, "s": d, "info": info})
            held = None
            if w is not None and w.events:
                held = next((e.get("held_mb") for e in reversed(w.events) if "held_mb" in e), None)
            ticks.append({"el": el, "target_mb": target, "held_mb": held, "b": b, "resident_mb": res, "dec_s": dec_s,
                          "avail_mb": s["avail_mb"], "external_mb": s["external_mb"], "ext_hi": s["ext_hi"], "ext_sd": s["ext_sd"],
                          "pressure": s["pressure"], "swap_mb": s["swap_used_mb"], "footprint_mb": s["footprint_mb"],
                          "trigger": s["trigger"]})
            time.sleep(max(0.0, TICK_S - (time.time() - t0 - el)))
    finally:
        safety = []
        if w is not None:
            safety = w.safety_events()
            w.set_target(0.0, 0.0, wait_s=10)
            w.stop()
    # restore everything for the next trial (not part of the measurement)
    for v in list(offloaded):
        ok, _, _ = store.restore(v)
        if not ok:
            store.forget_file(v); store.recompute(v)
    return {"tag": tag, "cotenant": cotenant, "calibration": cal, "b_cfg_mb": b_cfg, "ticks": ticks, "sheds": sheds,
            "readmits": readmits, "restore_fail": restore_fail, "guard": guard.tripped, "cotenant_safety": safety,
            "signal_cost_s": rb.cost_s}


def analyze(tr):
    b_cfg = tr["b_cfg_mb"]
    ticks = tr["ticks"]
    held = [x for x in ticks if x["target_mb"] >= COTENANT_MB and (x["held_mb"] or 0) >= COTENANT_MB - 64]
    a = {"n_ticks": len(ticks), "held_ticks": len(held)}
    a["min_b_during_hold"] = min((x["b"] for x in held), default=None)
    a["b_below_075"] = a["min_b_during_hold"] is not None and a["min_b_during_hold"] < 0.75 * b_cfg
    # response: after each tick where the budget dropped below resident, ticks until resident <= b
    lags, over = [], 0
    for i, x in enumerate(ticks):
        if x["resident_mb"] > x["b"] + 1e-6:
            over += 1
    a["ticks_resident_over_b"] = over
    a["response_within_2_ticks"] = over == 0     # shedding is applied in the same tick as the budget update
    fps = [(s["fp_before"] - s["fp_after"]) / s["shed_mb"] for s in tr["sheds"] if s["shed_mb"] > 0 and s["fp_before"]]
    a["footprint_release_ratio_median"] = statistics.median(fps) if fps else None
    tot_shed = sum(s["shed_mb"] for s in tr["sheds"])
    tot_fp = sum(s["fp_before"] - s["fp_after"] for s in tr["sheds"] if s["fp_before"])
    a["footprint_release_ratio_total"] = tot_fp / tot_shed if tot_shed else None
    a["shed_mb_total"] = tot_shed
    a["n_sheds"] = len(tr["sheds"])
    a["frac_ticks_b_ge_09"] = sum(x["b"] >= 0.9 * b_cfg for x in ticks) / max(1, len(ticks))
    a["swap_growth_mb"] = max(x["swap_mb"] for x in ticks) - ticks[0]["swap_mb"] if ticks else None
    a["max_pressure"] = max(x["pressure"] for x in ticks) if ticks else None
    a["readmits"] = len(tr["readmits"])
    a["readmit_ok"] = sum(r["ok"] for r in tr["readmits"])
    cs = sorted(tr["signal_cost_s"])
    ds = sorted(x["dec_s"] for x in ticks)
    a["signal_p99_ms"] = 1000 * cs[int(0.99 * (len(cs) - 1))] if cs else None
    a["decision_p99_ms"] = 1000 * ds[int(0.99 * (len(ds) - 1))] if ds else None
    a["ext_sd_median_mb"] = statistics.median(x["ext_sd"] for x in ticks) if ticks else None
    a["ext_rise_max_mb"] = (max(x["external_mb"] for x in ticks) - tr["calibration"]["baseline_external_mb"]) if ticks else None
    a["ext_rise_during_hold_med_mb"] = (statistics.median(x["external_mb"] for x in held) - tr["calibration"]["baseline_external_mb"]) if held else None
    return a


def main():
    out_path = sys.argv[1]
    smoke = "--smoke" in sys.argv
    out_dir = os.path.dirname(out_path)
    work = os.path.join(out_dir, "work_resource")
    os.makedirs(work, exist_ok=True)
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    store = D.DeltaStore(lm, work, mode="append", verify=True)
    names, sizes = [], {}
    n = 3 if smoke else N_SESS
    for k in range(n):
        sid = f"r{k}"
        store.extend(sid, tok.encode(OC.text(8000 + k, (PREFIX + 96) * 2))[:PREFIX + 96])
        names.append(sid); sizes[sid] = store.s[sid].state_bytes / MiB
    mx.clear_cache(); time.sleep(1.0)
    b_cfg = 1.25 * sum(sizes.values())        # 25% headroom: not binding at baseline (protocol 7.3)
    out = {"smoke": smoke, "n_sessions": n, "b_cfg_mb": b_cfg, "session_mb": sizes, "trials": [], "analysis": {}}
    plan = [("control", False), ("t1", True)] if smoke else [("control", False), ("t1", True), ("t2", True), ("t3", True)]
    try:
        for tag, co in plan:
            tr = trial(store, names, sizes, b_cfg, co, smoke, tag, out_dir)
            out["trials"].append(tr)
            out["analysis"][tag] = analyze(tr)
            print(tag, json.dumps(out["analysis"][tag]), flush=True)
            if tr["guard"] or tr["cotenant_safety"]:
                print("SAFETY STOP", tr["guard"], tr["cotenant_safety"], flush=True)
                break
            time.sleep(10)
    finally:
        out["file_bytes_written"] = store.bytes_written
        store.drop_all()
        shutil.rmtree(work, ignore_errors=True)
        json.dump(out, open(out_path, "w"), indent=1, default=str)
    A = out["analysis"]
    trials = [A[t] for t in ("t1", "t2", "t3") if t in A]
    d1 = [x["b_below_075"] and x["response_within_2_ticks"] and (x["footprint_release_ratio_total"] or 0) >= 0.5 for x in trials]
    c = A.get("control", {})
    g = {"D1_per_trial": d1,
         "D2_no_false_trigger": c.get("frac_ticks_b_ge_09", 0) >= 0.95 and c.get("n_sheds", 1) == 0,
         "D3_safety": all(not t["guard"] and not t["cotenant_safety"] for t in out["trials"])
                      and all((x["swap_growth_mb"] or 0) <= 256 and (x["max_pressure"] or 0) < 4 for x in A.values()),
         "D4_overhead": all((x["decision_p99_ms"] or 0) <= 5.0 for x in A.values())}
    n1 = sum(d1)
    if not smoke:
        if g["D2_no_false_trigger"] and g["D3_safety"] and g["D4_overhead"] and n1 == 3:
            g["phase_d"] = "PASS (GO pending E7)"
        elif g["D2_no_false_trigger"] and g["D3_safety"] and g["D4_overhead"] and n1 >= 2:
            g["phase_d"] = "PARTIAL (CONDITIONAL GO)"
        else:
            g["phase_d"] = "FAIL (NO-GO)"
    out["gates"] = g
    json.dump(out, open(out_path, "w"), indent=1, default=str)
    print(json.dumps(g), flush=True)


if __name__ == "__main__":
    main()
