"""PB-C1 independent watchdog (separate process; its own measurements; acts only on the stressor).

Usage: python watchdog.py '<json limits>' <stressor_pid> <controller_pid> <log_path>
Every period_s it samples the system itself and SIGKILLs the stressor (SIGKILL cannot be ignored; the kernel frees
the stressor's anonymous memory at once) when any of:
  * headroom < kill_headroom_mb (the Paper A 4 GiB guard)
  * kernel pressure level >= 2
  * swap used grew > kill_swap_growth_mb since the watchdog started
  * stressor phys_footprint > kill_fp_mb
  * watchdog lifetime > kill_after_s (trial time limit)
  * controller process gone
  * a wall-clock jump > sleep_jump_s between samples (sleep / lid close)
It never touches any other process. It exits when the stressor is gone. Each check result is logged as JSON lines.
"""
from __future__ import annotations

import json
import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import metrics as M  # noqa: E402


def main(lim: dict, spid: int, cpid: int, log_path: str):
    t0 = time.monotonic()
    swap0 = M.R.swap()["swap_used_mb"]
    fh = open(log_path, "a")

    def log(**d):
        fh.write(json.dumps({"t": time.time(), **d}) + "\n"); fh.flush()
    log(event="watchdog_start", pid=os.getpid(), stressor=spid, controller=cpid, limits=lim, swap0_mb=swap0)
    last_wall, last_mono = time.time(), time.monotonic()
    n = 0
    while M.pid_alive(spid):
        s = M.sample({"stressor": spid})
        wall, mono = time.time(), time.monotonic()
        reason = None
        if s["headroom_mb"] < lim["kill_headroom_mb"]:
            reason = f"headroom {s['headroom_mb']:.0f} < {lim['kill_headroom_mb']}"
        elif s["pressure"] >= 2:
            reason = f"kernel pressure level {s['pressure']}"
        elif s["swap_used_mb"] - swap0 > lim["kill_swap_growth_mb"]:
            reason = f"swap growth {s['swap_used_mb'] - swap0:.0f} > {lim['kill_swap_growth_mb']}"
        elif (s["stressor_fp_mb"] or 0) > lim["kill_fp_mb"]:
            reason = f"stressor footprint {s['stressor_fp_mb']:.0f} > {lim['kill_fp_mb']}"
        elif mono - t0 > lim["kill_after_s"]:
            reason = f"time limit {lim['kill_after_s']} s"
        elif not M.pid_alive(cpid):
            reason = "controller gone"
        elif (wall - last_wall) - (mono - last_mono) > lim["sleep_jump_s"]:
            reason = "wall-clock jump (sleep?)"
        last_wall, last_mono = wall, mono
        if reason:
            try:
                os.kill(spid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            log(event="watchdog_kill", reason=reason, headroom_mb=s["headroom_mb"], pressure=s["pressure"],
                swap_growth_mb=s["swap_used_mb"] - swap0, stressor_fp_mb=s["stressor_fp_mb"])
            break
        n += 1
        if n % 20 == 0:
            log(event="watchdog_ok", headroom_mb=round(s["headroom_mb"]), pressure=s["pressure"],
                swap_growth_mb=round(s["swap_used_mb"] - swap0, 1))
        time.sleep(lim["period_s"])
    log(event="watchdog_exit")
    fh.close()


if __name__ == "__main__":
    main(json.loads(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4])
