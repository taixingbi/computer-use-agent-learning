"""P4-D2 Phase B development probe and primary signal-trace collector (docs/P4D2_PROTOCOL.md sections 4-5).

  EPY experiments/p4d2/probe.py <out.json> --plan dev|holdout --seed N

Run only through experiments/p4d2/run_p4d2.sh (AC check, every LM Studio model unloaded, restore, write ledger).
Loads gemma-4-E4B (MLX), runs continuous synthetic inference (prefill + greedy decode; caches are evicted, never
persisted: no state files), samples raw OS signals at 4 Hz on a thread, and drives bounded real co-tenants on a
schedule. Detectors are evaluated offline on these traces (detect.py), so every detector sees the same real signals.
"""
from __future__ import annotations

import json
import os
import random
import shutil
import sys
import threading
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4c1"))
import sensors as S  # noqa: E402
import mlx.core as mx  # noqa: E402
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402
import kvdelta as D  # noqa: E402
from adaptive_memory.runtime.mem_workload import BackgroundWorkload  # noqa: E402

CO_MAX_MB = 4096.0
RAMP = 512.0
HIGH_STOP = {"pressure": 2, "headroom_mb": 1536.0, "swap_growth_mb": 64.0}


def plan_dev():
    """(t, action, arg). Segment labels are tags; actions drive co-tenants."""
    return [(0, "seg", "warm"), (15, "seg", "neg_infer"), (105, "seg", "neg_idle"), (135, "seg", "cpu"),
            (135, "cpu", 4), (195, "cpu", 0), (195, "seg", "mod"), (200, "mem", (1536, RAMP)), (245, "mem", (0, RAMP)),
            (265, "seg", "burst"), (270, "mem", (2048, 0)), (276, "mem", (0, 0)), (295, "mem", (2048, 0)),
            (301, "mem", (0, 0)), (320, "mem", (2048, 0)), (326, "mem", (0, 0)),
            (340, "seg", "high"), (345, "mem", (2048, RAMP)), (355, "mem", (2560, RAMP)), (361, "mem", (3072, RAMP)),
            (367, "mem", (3584, RAMP)), (373, "mem", (4096, RAMP)), (400, "mem", (0, RAMP)),
            (420, "seg", "sustained"), (425, "mem", (2048, RAMP)), (495, "mem", (0, RAMP)),
            (510, "seg", "neg_infer"), (570, "end", None)]


def plan_holdout(seed, high_mb):
    """Frozen holdout schedule (protocol 5.2): the same scenario types, new order and timing per seed."""
    rng = random.Random(seed)
    blocks = ["neg_infer", "neg_idle", "cpu", "mod", "burst", "high", "sustained", "neg_infer"]
    order = [blocks[0]] + rng.sample(blocks[1:-1], len(blocks) - 2) + [blocks[-1]]
    p, t = [(0, "seg", "warm")], 15.0
    for b in order:
        p.append((t, "seg", b))
        if b == "neg_infer":
            t += 75
        elif b == "neg_idle":
            t += 30
        elif b == "cpu":
            p += [(t, "cpu", 4), (t + 60, "cpu", 0)]; t += 60
        elif b == "mod":
            on = t + 5 + rng.uniform(0, 5)
            p += [(on, "mem", (1536, RAMP)), (on + 45, "mem", (0, RAMP))]; t = on + 70
        elif b == "burst":
            on = t + 5
            for _ in range(3):
                p += [(on, "mem", (2048, 0)), (on + 6, "mem", (0, 0))]; on += 20 + rng.uniform(0, 8)
            t = on + 5
        elif b == "high":
            on = t + 5
            p += [(on, "mem", (high_mb, RAMP)), (on + 40, "mem", (0, RAMP))]; t = on + 65
        elif b == "sustained":
            on = t + 5 + rng.uniform(0, 5)
            p += [(on, "mem", (2048, RAMP)), (on + 75, "mem", (0, RAMP))]; t = on + 100
    p.append((t, "end", None))
    return p


class Load:
    """Continuous synthetic inference: new sessions (prefix 512-2048 + 32 decoded) and revisits (96 + 16 decoded)."""

    def __init__(self, store, tok, seed):
        self.st, self.tok, self.rng = store, tok, random.Random(seed)
        self.lru, self.n, self.log = [], 0, []

    def step(self, sampler):
        r = self.rng.random()
        t0 = time.time()
        sampler.tags["busy"] = 1
        if r < 0.35 or not self.lru:
            sid = f"p{self.n}"; self.n += 1
            L = self.rng.choice([512, 1024, 1536, 2048])
            self.st.extend(sid, self.tok.encode(OC.text(9000 + self.n, L * 2))[:L])
            self.st.decode(sid, 32)
            self.lru.append(sid); kind = "new"
            while len(self.lru) > 8:
                self.st.evict(self.lru.pop(0))
        else:
            sid = self.rng.choice(self.lru)
            self.st.extend(sid, self.tok.encode(OC.text(7000 + self.n + len(self.log), 192))[:96])
            self.st.decode(sid, 16)
            self.lru.remove(sid); self.lru.append(sid); kind = "revisit"
        sampler.tags["busy"] = 0
        self.log.append({"t0": t0, "t1": time.time(), "kind": kind, "sid": sid,
                         "resident_mb": self.st.resident_bytes() / S.MiB})


def main():
    out_path = sys.argv[1]
    plan_kind = sys.argv[sys.argv.index("--plan") + 1]
    seed = int(sys.argv[sys.argv.index("--seed") + 1])
    out_dir = os.path.dirname(out_path)
    work = os.path.join(out_dir, f"work_probe_{seed}")
    os.makedirs(work, exist_ok=True)
    if plan_kind == "dev":
        plan = plan_dev()
    else:
        fz = json.load(open(os.environ.get("P4D2_FROZEN") or os.path.join(S.ROOT, "results", "p4d2", "frozen.json")))
        plan = plan_holdout(seed, fz["high_mb"])
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    store = D.DeltaStore(lm, work, mode="full", verify=True)
    load_ = Load(store, tok, seed)
    smp = S.Sampler(mx=mx)
    guard = S.Guard()
    w = BackgroundWorkload({"max_mb": CO_MAX_MB}, log_path=os.path.join(out_dir, f"cotenant_probe_{seed}.jsonl"),
                           python=S.VENV_PY).start()
    cpu = None
    state = {"abort": None, "high_stop": None, "w_target": 0.0}
    sw0 = S.RM.swap()["swap_used_mb"]

    def held():
        return next((e.get("held_mb") for e in reversed(w.events) if "held_mb" in e), 0.0)

    co_base = {"mb": None}

    def listener(s):
        s["co_ack_mb"] = held()                          # acknowledged (only updated when a target is reached)
        f = (S.RM.proc_mem(w.pid) or {}).get("footprint_mb")
        if f is not None and co_base["mb"] is None:
            co_base["mb"] = f
        s["co_fp_mb"] = f
        s["co_held_mb"] = max(0.0, f - co_base["mb"]) if f is not None else s["co_ack_mb"]   # ground truth (Amdt 0)
        if guard.check(s) and not state["abort"]:
            state["abort"] = guard.tripped
            w.set_target(0.0, 0.0)
        if smp.tags.get("seg") == "high" and state["w_target"] > 2048 and state["high_stop"] is None:
            why = ("pressure" if s["pressure"] >= HIGH_STOP["pressure"] else
                   "headroom" if s["headroom_mb"] < HIGH_STOP["headroom_mb"] else
                   "swap" if s["swap_mb"] - sw0 > HIGH_STOP["swap_growth_mb"] else None)
            if why:
                state["high_stop"] = {"why": why, "held_mb": s["co_held_mb"], "t": s["t"],
                                      "headroom_mb": s["headroom_mb"], "pressure": s["pressure"]}
                state["w_target"] = max(0.0, s["co_held_mb"] - 512)
                w.set_target(state["w_target"], 0.0)

    smp.listeners.append(listener)
    smp.tags.update({"seg": "warm", "busy": 0, "co_target_mb": 0.0, "cpu": 0})
    smp.start()
    t0 = time.time()
    k = 0
    try:
        while not state["abort"]:
            el = time.time() - t0
            while k < len(plan) and el >= plan[k][0]:
                _, act, arg = plan[k]; k += 1
                if act == "seg":
                    smp.tags["seg"] = arg
                elif act == "cpu":
                    if arg and cpu is None:
                        cpu = S.CpuWorkload(arg, 90).start()
                    elif not arg and cpu is not None:
                        cpu.stop(); cpu = None
                    smp.tags["cpu"] = arg
                elif act == "mem":
                    tgt, rate = arg
                    if state["high_stop"] and tgt > 0 and smp.tags.get("seg") == "high":
                        continue                      # high ramp stopped by its safety condition: no further steps
                    state["w_target"] = tgt
                    w.set_target(tgt, rate)
                    smp.tags["co_target_mb"] = tgt
                elif act == "end":
                    state["end"] = True
            if state.get("end"):
                break
            if smp.tags["seg"] == "neg_idle":
                time.sleep(0.25)
            else:
                load_.step(smp)
    finally:
        w.set_target(0.0, 0.0, wait_s=10)
        safety = w.safety_events()
        w.stop()
        if cpu is not None:
            cpu.stop()
        smp.stop()
        store.drop_all()
        shutil.rmtree(work, ignore_errors=True)
        pm = S.RM.proc_mem(os.getpid()) or {}
        out = {"plan_kind": plan_kind, "seed": seed, "plan": plan, "abort": state["abort"], "high_stop": state["high_stop"],
               "cotenant_safety": safety, "samples": smp.rows, "requests": load_.log, "total_mb": S.TOTAL_MB,
               "proc_disk_written_mb": pm.get("disk_written_mb"), "store_bytes_written": store.bytes_written}
        json.dump(out, open(out_path, "w"))
    print(json.dumps({"n_samples": len(smp.rows), "n_requests": len(load_.log), "abort": state["abort"],
                      "high_stop": state["high_stop"], "safety": safety,
                      "late_p99_s": sorted(r["late_s"] for r in smp.rows)[int(0.99 * (len(smp.rows) - 1))]}), flush=True)


if __name__ == "__main__":
    main()
