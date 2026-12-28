"""PB-C1 series runner: runs calib.py trials in order with a 60 s cooldown; stops the calibration on any L2/L3 stop
or abort (protocol section 4). Usage: run_series.py [--llm] TAG [TAG ...]"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "..", "results", "pbc1")


def stopped(tag):
    m = json.load(open(os.path.join(OUT, tag, "meta.json")))
    wd = os.path.join(OUT, tag, "watchdog.jsonl")
    kill = os.path.exists(wd) and any('"watchdog_kill"' in x for x in open(wd))
    if m.get("abort") or kill or m.get("stressor_rc") not in (0, None):
        return {"abort": m.get("abort"), "watchdog_kill": kill, "stressor_rc": m.get("stressor_rc")}
    return None


def main():
    args = sys.argv[1:]
    llm = "--llm" in args
    tags = [a for a in args if a != "--llm"]
    for i, tag in enumerate(tags):
        if i:
            time.sleep(60)
        cmd = [sys.executable, os.path.join(HERE, "calib.py"), "--tag", tag] + (["--llm"] if llm else [])
        print(time.strftime("%H:%M:%S"), "start", tag, flush=True)
        subprocess.run(cmd, check=False)
        s = stopped(tag)
        print(time.strftime("%H:%M:%S"), "done", tag, "STOP" if s else "ok", s or "", flush=True)
        if s:
            print("calibration stopped by safety rule; remaining trials cancelled:", tags[i + 1:], flush=True)
            sys.exit(3)


if __name__ == "__main__":
    main()
