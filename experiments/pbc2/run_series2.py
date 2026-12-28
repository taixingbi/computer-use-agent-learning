"""PB-C2 series runner (protocol section 5).

Order (balanced session position): F1 M1 M2 F2 F3 M3.
  F = feedback trial (calib2.py, seeds 1001-1003); M = PB-C1 measurement-sized trial, run with the unchanged PB-C1
  code (experiments/pbc1/calib.py --llm) writing to results/pbc2/<tag> via PBC1_OUT (PB-C1 evidence untouched).
Before the series: a 120 s discarded warm-up of the PB-C1 workload. Before each trial: wait until the OS thermal
level is 0, then 120 s more (give up after 15 min -> stop the series).
During M trials (whose frozen code has no in-trial thermal stop) the runner polls the thermal level every 5 s and
SIGTERMs the trial at level >= 2; the stressor then exits on parent death and the watchdog kills it if not.
The series stops on any safety stop or abort in any trial, and on total runtime > 100 min.
"""
import json
import os
import random
import signal
import subprocess
import sys
import time
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "pbc1"))
from calib import MAX_TOKENS, MODEL, PROMPT_BODY, URL, thermal  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(ROOT, "results", "pbc2")
ORDER = [("F1", "F", 1001), ("M1", "M", None), ("M2", "M", None), ("F2", "F", 1002), ("F3", "F", 1003),
         ("M3", "M", None)]
T0 = time.monotonic()


def log(**d):
    d = {"t": time.time(), **d}
    print(json.dumps(d), flush=True)
    with open(os.path.join(OUT, "series_log.jsonl"), "a") as f:
        f.write(json.dumps(d) + "\n")


def warmup(seconds=120.0):
    rng, end, n = random.Random(999), time.monotonic() + seconds, 0
    while time.monotonic() < end:
        body = {"model": MODEL, "temperature": 0, "max_tokens": MAX_TOKENS,
                "messages": [{"role": "user", "content": f"Request {uuid.UUID(int=rng.getrandbits(128), version=4)}."
                              f"\n{PROMPT_BODY}\nIn one sentence, which sensor bank appears most often?"}]}
        s = time.monotonic()
        urllib.request.urlopen(urllib.request.Request(URL, data=json.dumps(body).encode(),
                                                      headers={"Content-Type": "application/json"}), timeout=120).read()
        n += 1
        time.sleep(max(0.0, 6.0 - (time.monotonic() - s)))
    return n


def cool():
    end = time.monotonic() + 900
    while time.monotonic() < end:
        if thermal() == 0:
            time.sleep(120)
            if thermal() == 0:
                return True
        time.sleep(10)
    return False


def stopped(tag, kind):
    d = os.path.join(OUT, tag)
    if not os.path.exists(os.path.join(d, "meta.json")):
        return {"reason": "no meta (trial terminated)"}
    m = json.load(open(os.path.join(d, "meta.json")))
    wd = os.path.join(d, "watchdog.jsonl")
    kill = os.path.exists(wd) and any('"watchdog_kill"' in x for x in open(wd))
    ev = [json.loads(x) for x in open(os.path.join(d, "events.jsonl"))]
    l2 = [e for e in ev if e.get("event") in ("safety_release", "released")]
    if m.get("abort") or kill or l2 or m.get("stressor_rc") not in (0, None):
        return {"abort": m.get("abort"), "watchdog_kill": kill, "l2": len(l2), "stressor_rc": m.get("stressor_rc")}
    return None


def run(tag, kind, seed):
    if kind == "F":
        cmd = [sys.executable, os.path.join(HERE, "calib2.py"), "--tag", tag, "--seed", str(seed)]
        env = dict(os.environ)
    else:
        cmd = [sys.executable, os.path.join(HERE, "..", "pbc1", "calib.py"), "--tag", tag, "--llm"]
        env = {**os.environ, "PBC1_OUT": OUT}
    p = subprocess.Popen(cmd, env=env)
    th_stop = None
    while p.poll() is None:
        time.sleep(5)
        if kind == "M":
            th = thermal()
            if th is not None and th >= 2:
                th_stop = th
                p.send_signal(signal.SIGTERM)
                p.wait(30)
    if th_stop is not None:
        json.dump({"runner_thermal_stop": th_stop, "t": time.time()},
                  open(os.path.join(OUT, tag, "runner_stop.json"), "w"))
    return th_stop


def main():
    os.makedirs(OUT, exist_ok=True)
    log(event="series_start", order=ORDER)
    log(event="warmup", requests=warmup())
    for tag, kind, seed in ORDER:
        if time.monotonic() - T0 > 100 * 60:
            log(event="series_stop", reason="runtime > 100 min"); sys.exit(3)
        if not cool():
            log(event="series_stop", reason="thermal level did not return to 0 within 15 min"); sys.exit(3)
        log(event="trial_start", tag=tag, kind=kind, seed=seed, thermal=thermal())
        th = run(tag, kind, seed)
        s = stopped(tag, kind)
        if th is not None:
            s = {**(s or {}), "runner_thermal_stop": th}
        log(event="trial_done", tag=tag, stop=s)
        if s:
            log(event="series_stop", reason="safety stop or abort", tag=tag, remaining=[o[0] for o in ORDER
                                                                                        [ORDER.index((tag, kind, seed)) + 1:]])
            sys.exit(3)
    log(event="series_done")


if __name__ == "__main__":
    main()
