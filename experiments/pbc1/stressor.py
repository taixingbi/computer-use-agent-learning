"""PB-C1 controlled memory stressor (child process).

Allocates anonymous memory in 64 MiB blocks (one private anonymous mmap each), fills every page with
incompressible random bytes, and keeps every held page ACTIVE by re-writing one byte per page of every block
once per `touch_period_s` (an XOR, so the content stays incompressible). Driven over stdin by JSON lines
{"target_mb": X} / {"cmd": "exit"}; reports JSON lines on stdout.

Growth is gated on OBSERVED headroom, not on the allocated amount: a block is only added while
headroom - 64 MiB >= grow_floor_mb. The amount held never exceeds cap_mb.

Self-safety (every tick, independent of the controller; the watchdog is a further, separate layer):
  * headroom < release_floor_mb                -> release everything, exit 3
  * kernel pressure level >= 2 (warn/critical) -> release everything, exit 3
  * swap used grew > max_swap_growth_mb        -> release everything, exit 3
  * lifetime > max_life_s                      -> release everything, exit 5
  * parent (controller) died                   -> release everything, exit 4
  * SIGTERM / SIGINT / SIGHUP / stdin closed   -> release everything, exit 0
Release is munmap of every block, so memory returns to the OS at once. SIGKILL (watchdog) also frees it all.
"""
from __future__ import annotations

import json
import mmap
import os
import select
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

import metrics as M  # noqa: E402

BLOCK_MB = 64
BLOCK = BLOCK_MB * 2**20
PAGE = os.sysconf("SC_PAGE_SIZE")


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
    state = {"target": 0.0, "exit": None, "acked": True}

    def held():
        return len(blocks) * BLOCK_MB

    def drop(n=None):
        n = len(blocks) if n is None else min(n, len(blocks))
        for _ in range(n):
            blocks.pop().close()

    def on_signal(sig, _f):
        state["exit"] = 0
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, on_signal)

    swap0 = M.R.swap()["swap_used_mb"]
    emit(event="ready", pid=os.getpid(), cfg=cfg, swap0_mb=swap0)
    last_touch = last_status = time.monotonic()
    holding = False
    touch_s = []
    while state["exit"] is None:
        r, _, _ = select.select([sys.stdin], [], [], cfg["tick_s"])
        if r:
            line = sys.stdin.readline()
            if not line:
                state["exit"] = 0; break
            try:
                c = json.loads(line)
                if c.get("cmd") == "exit":
                    state["exit"] = 0; break
                state["target"] = max(0.0, min(float(c["target_mb"]), cfg["cap_mb"]))
                state["acked"] = False
            except (ValueError, KeyError) as e:
                emit(event="bad_command", error=str(e)[:100])
        if os.getppid() != parent:
            drop(); emit(event="released", reason="parent_died"); state["exit"] = 4; break
        if time.monotonic() - t0 > cfg["max_life_s"]:
            drop(); emit(event="released", reason="max_life"); state["exit"] = 5; break
        # ---- self-safety on observed system state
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
            state["exit"] = 3; break
        # ---- move toward target, gated on observed headroom
        tgt = state["target"]
        grew = 0
        while held() + BLOCK_MB <= tgt and grew < cfg["max_blocks_per_tick"]:
            if M.sample()["headroom_mb"] - BLOCK_MB < cfg["grow_floor_mb"]:
                if not holding:
                    emit(event="hold", reason="headroom at grow floor", held_mb=held()); holding = True
                break
            b = mmap.mmap(-1, BLOCK, flags=mmap.MAP_PRIVATE | mmap.MAP_ANON)
            b[:] = template                                     # touch (write) every page
            blocks.append(b); grew += 1
        else:
            holding = False
        if held() - BLOCK_MB >= tgt and blocks:
            drop(int((held() - tgt) // BLOCK_MB))
        if not state["acked"] and (abs(held() - tgt) < BLOCK_MB or (holding and held() < tgt)):
            state["acked"] = True
            emit(event="reached", held_mb=held(), target_mb=tgt, holding=holding)
        # ---- keep pages active: re-write one byte per page of every block
        now = time.monotonic()
        if blocks and now - last_touch >= cfg["touch_period_s"]:
            a = time.perf_counter()
            for b in blocks:
                v = np.frombuffer(b, dtype=np.uint8)
                v[::PAGE] ^= 0x5A
                del v
            touch_s.append(time.perf_counter() - a)
            last_touch = now
        if now - last_status >= 1.0:
            emit(event="status", held_mb=held(), target_mb=tgt, holding=holding,
                 touch_ms=round(1000 * (touch_s[-1] if touch_s else 0.0), 1))
            last_status = now
    if blocks:
        drop()
    emit(event="exit", code=state["exit"] or 0, held_mb=0,
         touch_ms_max=round(1000 * max(touch_s), 1) if touch_s else None)
    sys.exit(state["exit"] or 0)


if __name__ == "__main__":
    main(json.loads(sys.argv[1]), int(sys.argv[2]))
