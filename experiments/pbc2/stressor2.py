"""PB-C2 feedback-controlled stressor (child process). Extends the PB-C1 stressor (experiments/pbc1/stressor.py,
left unchanged as frozen PB-C1 evidence) with the bounded TroughController running inside the stressor's own loop.

Memory: 64 MiB private anonymous mmaps, incompressible random content, every page re-written once per second.
Commands (JSON lines on stdin): {"auto": true|false}  {"target_mb": X} (manual)  {"shed_mb": X} (orchestrator L1:
lower both the held amount and the controller target)  {"watchdog_pid": N}  {"cmd": "exit"}.
Every tick (0.1 s) it reads system headroom, feeds the controller (auto mode), moves toward the target (growth
gated on observed headroom: a block is added only while headroom - 64 >= grow_floor_mb), writes a heartbeat file,
and checks its own safety rules:
  headroom < release_floor_mb | kernel level >= 2 | swap growth > max_swap_growth_mb | lifetime > max_life_s |
  parent (orchestrator) died | watchdog died after registration   -> release everything, exit (3/3/3/5/4/6)
All controller decisions with an action are emitted as {"event": "action", ...} with the observation behind them.
"""
from __future__ import annotations

import json
import mmap
import os
import select
import signal
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "pbc1"))
import numpy as np  # noqa: E402

import metrics as M  # noqa: E402  (experiments/pbc1/metrics.py, unchanged)
from trough_controller import PARAMS, TroughController  # noqa: E402

BLOCK_MB = 64
BLOCK = BLOCK_MB * 2**20
PAGE = os.sysconf("SC_PAGE_SIZE")


def pid_alive(pid):
    return M.pid_alive(pid)


def main(cfg: dict, parent: int):
    t0 = time.monotonic()
    out = sys.stdout

    def emit(**d):
        try:
            out.write(json.dumps({"t": time.time(), **d}) + "\n"); out.flush()
        except (BrokenPipeError, OSError):
            pass

    template = os.urandom(BLOCK)
    blocks: list[mmap.mmap] = []
    ctl = TroughController(p={**PARAMS, **cfg.get("controller", {}), "cap_mb": cfg["cap_mb"]})
    st = {"target": 0.0, "auto": False, "exit": None, "wd": None}

    def held():
        return len(blocks) * BLOCK_MB

    def drop(n=None):
        n = len(blocks) if n is None else min(n, len(blocks))
        for _ in range(n):
            blocks.pop().close()

    def on_signal(sig, _f):
        st["exit"] = 0
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, on_signal)

    swap0 = M.R.swap()["swap_used_mb"]
    emit(event="ready", pid=os.getpid(), swap0_mb=swap0,       # post-data fix: no absolute paths in logs
         cfg={**cfg, "heartbeat": os.path.basename(cfg["heartbeat"]) if cfg.get("heartbeat") else None})
    last_touch = last_status = time.monotonic()
    hb_path = cfg.get("heartbeat")
    touch_ms = []
    last_y = None
    while st["exit"] is None:
        r, _, _ = select.select([sys.stdin], [], [], cfg["tick_s"])
        if r:
            line = sys.stdin.readline()
            if not line:
                st["exit"] = 0; break
            try:
                c = json.loads(line)
                if c.get("cmd") == "exit":
                    st["exit"] = 0; break
                if "auto" in c:
                    st["auto"] = bool(c["auto"]); ctl.target = float(held())
                if "target_mb" in c:
                    st["auto"] = False; st["target"] = max(0.0, min(float(c["target_mb"]), cfg["cap_mb"]))
                if "shed_mb" in c:
                    st["target"] = max(0.0, held() - float(c["shed_mb"])); ctl.target = st["target"]
                    emit(event="shed", shed_mb=c["shed_mb"], target_mb=st["target"])
                if "watchdog_pid" in c:
                    st["wd"] = int(c["watchdog_pid"])
            except (ValueError, KeyError, TypeError) as e:
                emit(event="bad_command", error=str(e)[:100])
        now = time.monotonic()
        if hb_path:
            try:                                               # post-data fix: atomic replace, never an empty file
                with open(hb_path + ".tmp", "w") as f:
                    f.write(f"{time.time():.3f}")
                os.replace(hb_path + ".tmp", hb_path)
            except OSError:
                pass
        if os.getppid() != parent:
            drop(); emit(event="released", reason="parent_died"); st["exit"] = 4; break
        if st["wd"] and not pid_alive(st["wd"]):
            drop(); emit(event="released", reason="watchdog_died"); st["exit"] = 6; break
        if now - t0 > cfg["max_life_s"]:
            drop(); emit(event="released", reason="max_life"); st["exit"] = 5; break
        s = M.sample()
        reason = None
        if s["pressure"] >= 2:
            reason = f"kernel pressure level {s['pressure']}"
        elif s["headroom_mb"] < cfg["release_floor_mb"]:
            reason = f"headroom {s['headroom_mb']:.0f} < {cfg['release_floor_mb']:.0f}"
        elif s["swap_used_mb"] - swap0 > cfg["max_swap_growth_mb"]:
            reason = f"swap growth {s['swap_used_mb'] - swap0:.0f} > {cfg['max_swap_growth_mb']:.0f}"
        if reason:
            h = held(); drop()
            emit(event="safety_release", reason=reason, held_mb_before=h, headroom_mb=s["headroom_mb"],
                 pressure=s["pressure"], swap_growth_mb=s["swap_used_mb"] - swap0)
            st["exit"] = 3; break
        # ---- feedback controller (auto mode)
        if st["auto"]:
            before = st["target"]
            tgt, act, y = ctl.update(now, s["headroom_mb"], float(held()))
            last_y = y
            st["target"] = tgt
            if act:
                emit(event="action", action=act, y_mb=round(y, 1), headroom_mb=round(s["headroom_mb"], 1),
                     held_mb=held(), target_before=before, target_mb=tgt)
        # ---- move toward target, growth gated on observed headroom
        tgt = st["target"]
        grew = 0
        while held() + BLOCK_MB <= tgt and grew < cfg["max_blocks_per_tick"]:
            if M.sample()["headroom_mb"] - BLOCK_MB < cfg["grow_floor_mb"]:
                emit(event="grow_blocked", held_mb=held(), target_mb=tgt)
                st["target"] = float(held()); ctl.target = st["target"]
                break
            b = mmap.mmap(-1, BLOCK, flags=mmap.MAP_PRIVATE | mmap.MAP_ANON)
            b[:] = template
            blocks.append(b); grew += 1
        if blocks and held() - BLOCK_MB >= tgt:
            drop(int((held() - tgt) // BLOCK_MB))
        # ---- keep pages active
        if blocks and now - last_touch >= cfg["touch_period_s"]:
            a = time.perf_counter()
            for b in blocks:
                v = np.frombuffer(b, dtype=np.uint8)
                v[::PAGE] ^= 0x5A
                del v
            touch_ms.append(1000 * (time.perf_counter() - a)); last_touch = now
        if now - last_status >= 1.0:
            emit(event="status", held_mb=held(), target_mb=st["target"], auto=st["auto"],  # post-data fix: y logged
                 y_mb=None if last_y is None else round(last_y, 1), headroom_mb=round(s["headroom_mb"], 1),
                 touch_ms=round(touch_ms[-1], 1) if touch_ms else 0.0)
            last_status = now
    if blocks:
        drop()
    emit(event="exit", code=st["exit"] or 0, held_mb=0, touch_ms_max=round(max(touch_ms), 1) if touch_ms else None)
    sys.exit(st["exit"] or 0)


if __name__ == "__main__":
    main(json.loads(sys.argv[1]), int(sys.argv[2]))
