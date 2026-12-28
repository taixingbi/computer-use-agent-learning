"""PB-C2 independent watchdog (separate process; own measurements; acts only on the stressor).
Extends the PB-C1 watchdog (experiments/pbc1/watchdog.py, unchanged) with a stressor-heartbeat check and a thermal
check. Usage: python watchdog2.py '<json limits>' <stressor_pid> <orchestrator_pid> <log_path> <heartbeat_path>
SIGKILLs the stressor when any of:
  headroom < kill_headroom_mb (4,096) | kernel level >= 2 | swap growth > kill_swap_growth_mb | stressor footprint
  > kill_fp_mb | lifetime > kill_after_s | orchestrator gone | wall-clock jump > sleep_jump_s |
  stressor heartbeat older than heartbeat_stale_s (stressor loop unresponsive) |
  OS thermal pressure level >= kill_thermal (sampled every thermal_every_s)
It exits when the stressor is gone. If the orchestrator crashes, this process keeps running and kills the stressor.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "pbc1"))
import metrics as M  # noqa: E402


def thermal():
    try:
        return int(subprocess.run(["notifyutil", "-g", "com.apple.system.thermalpressurelevel"], capture_output=True,
                                  text=True, timeout=3).stdout.split()[-1])
    except Exception:  # noqa: BLE001
        return None


def main(lim, spid, opid, log_path, hb_path):
    t0 = time.monotonic()
    swap0 = M.R.swap()["swap_used_mb"]
    fh = open(log_path, "a")

    def log(**d):
        fh.write(json.dumps({"t": time.time(), **d}) + "\n"); fh.flush()
    log(event="watchdog_start", pid=os.getpid(), stressor=spid, orchestrator=opid, limits=lim, swap0_mb=swap0)
    last_wall, last_mono, last_th, th = time.time(), time.monotonic(), -1e9, None
    last_hb_ok = time.time()          # post-data fix: an unreadable heartbeat is not a stale one
    n = 0
    while M.pid_alive(spid):
        s = M.sample({"stressor": spid})
        wall, mono = time.time(), time.monotonic()
        if mono - last_th >= lim["thermal_every_s"]:
            th, last_th = thermal(), mono
        try:
            hb_t = float(open(hb_path).read())
            if not (wall - 3600.0 <= hb_t <= wall + 60.0):     # PB-C2b preflight: implausible (partial) value
                raise ValueError("implausible heartbeat")
            last_hb_ok = wall
            hb_age = wall - hb_t
        except (OSError, ValueError):
            hb_age = wall - last_hb_ok            # unreadable this round: age since the last good read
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
        elif not M.pid_alive(opid):
            reason = "orchestrator gone"
        elif (wall - last_wall) - (mono - last_mono) > lim["sleep_jump_s"]:
            reason = "wall-clock jump (sleep?)"
        elif hb_age > lim["heartbeat_stale_s"]:
            reason = f"stressor heartbeat stale {hb_age:.1f} s"
        elif th is not None and th >= lim["kill_thermal"]:
            reason = f"thermal level {th}"
        last_wall, last_mono = wall, mono
        if reason:
            try:
                os.kill(spid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            log(event="watchdog_kill", reason=reason, headroom_mb=s["headroom_mb"], pressure=s["pressure"],
                swap_growth_mb=s["swap_used_mb"] - swap0, stressor_fp_mb=s["stressor_fp_mb"], thermal=th)
            break
        n += 1
        if n % 20 == 0:
            log(event="watchdog_ok", headroom_mb=round(s["headroom_mb"]), pressure=s["pressure"], thermal=th,
                swap_growth_mb=round(s["swap_used_mb"] - swap0, 1), hb_age_s=round(hb_age, 2))
        time.sleep(lim["period_s"])
    log(event="watchdog_exit")
    fh.close()


if __name__ == "__main__":
    main(json.loads(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5])
