"""PB-C2b runner (protocol docs/PAPER_B_C2B_CALIBRATION_PROTOCOL.md).

  run_series2b.py pilot   thermal pilot: cool to level 0 (+120 s), then the 12 s workload for PILOT_S seconds with
                          thermal (5 s) and memory (1 s) sampling; stops at once at thermal level >= 2 (FAIL).
                          No stressor. Writes results/pbc2b/pilot/.
  run_series2b.py series  frozen series (only after a PASS pilot): 120 s discarded warm-up, then
                          F1 M1 M2 F2 F3 M3, each after a cooldown to level 0 (+120 s); stops on the first safety or
                          validity failure. F = feedback (seeds 2001-2003), M = fixed (seeds 2101-2103); both run by
                          calib2.py --period 12 --window-s 12, writing results/pbc2b/<tag>.
"""
import json
import os
import random
import subprocess
import sys
import time
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "pbc1"))
import metrics as M  # noqa: E402
from calib import MAX_TOKENS, MODEL, PROMPT_BODY, URL, ac_power, thermal  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(ROOT, "results", "pbc2b")
PERIOD, W = 12.0, 12.0
PILOT_S = 330.0
ORDER = [("F1", "feedback", 2001), ("M1", "fixed", 2101), ("M2", "fixed", 2102), ("F2", "feedback", 2002),
         ("F3", "feedback", 2003), ("M3", "fixed", 2103)]


def log(path, **d):
    d = {"t": time.time(), **d}
    print(json.dumps(d), flush=True)
    with open(path, "a") as f:
        f.write(json.dumps(d) + "\n")


def request(rng):
    body = {"model": MODEL, "temperature": 0, "max_tokens": MAX_TOKENS, "stream": False,
            "messages": [{"role": "user", "content": f"Request {uuid.UUID(int=rng.getrandbits(128), version=4)}.\n"
                          f"{PROMPT_BODY}\nIn one sentence, which sensor bank appears most often?"}]}
    s = time.monotonic()
    r = json.loads(urllib.request.urlopen(urllib.request.Request(URL, data=json.dumps(body).encode(), headers={
        "Content-Type": "application/json"}), timeout=120).read())
    return time.monotonic() - s, (r.get("usage") or {}).get("completion_tokens")


def cool():
    end = time.monotonic() + 900
    while time.monotonic() < end:
        if thermal() == 0:
            time.sleep(120)
            if thermal() == 0:
                return True
        time.sleep(10)
    return False


def pilot():
    d = os.path.join(OUT, "pilot")
    os.makedirs(d, exist_ok=False)
    lp = os.path.join(d, "pilot_log.jsonl")
    if not ac_power():
        log(lp, event="refused", reason="not on AC power"); sys.exit(3)
    log(lp, event="cooldown_start", thermal=thermal())
    if not cool():
        log(lp, event="result", verdict="FAIL", reason="thermal did not return to 0 within 15 min"); sys.exit(3)
    rng = random.Random(3001)
    t0 = time.monotonic()
    log(lp, event="pilot_start", thermal=thermal(), period_s=PERIOD, duration_s=PILOT_S)
    th_max, last_th, next_req, n = 0, -1e9, t0, 0
    llm = M.R.find_llm_pid()
    while time.monotonic() - t0 < PILOT_S:
        now = time.monotonic()
        if now - last_th >= 5.0:
            th = thermal(); last_th = now; th_max = max(th_max, th or 0)
            s = M.sample({"llm": llm})
            log(lp, event="sample", el=round(now - t0, 1), thermal=th, headroom_mb=round(s["headroom_mb"]),
                pressure=s["pressure"], swap_used_mb=round(s["swap_used_mb"]), llm_fp_mb=round(s["llm_fp_mb"] or 0))
            if th is not None and th >= 2:
                log(lp, event="result", verdict="FAIL", reason=f"thermal level {th} at {now - t0:.0f} s", requests=n)
                return False
        if now >= next_req:
            e2e, ct = request(rng); n += 1
            log(lp, event="request", el=round(now - t0, 1), e2e_s=round(e2e, 2), completion_tokens=ct)
            next_req += PERIOD
        time.sleep(0.2)
    log(lp, event="result", verdict="PASS", thermal_max=th_max, requests=n, duration_s=PILOT_S)
    return True


def stopped(tag):
    d = os.path.join(OUT, tag)
    if not os.path.exists(os.path.join(d, "meta.json")):
        return {"reason": "no meta"}
    m = json.load(open(os.path.join(d, "meta.json")))
    wd = os.path.join(d, "watchdog.jsonl")
    kill = os.path.exists(wd) and any('"watchdog_kill"' in x for x in open(wd))
    ev = [json.loads(x) for x in open(os.path.join(d, "events.jsonl"))]
    l2 = [e for e in ev if e.get("event") in ("safety_release", "released")]
    if m.get("abort") or kill or l2 or m.get("stressor_rc") not in (0, None) or m.get("stressor_alive_after"):
        return {"abort": m.get("abort"), "watchdog_kill": kill, "l2": len(l2), "stressor_rc": m.get("stressor_rc")}
    return None


def series():
    pr = os.path.join(OUT, "pilot", "pilot_log.jsonl")
    res = [json.loads(x) for x in open(pr)] if os.path.exists(pr) else []
    if not any(r.get("event") == "result" and r.get("verdict") == "PASS" for r in res):
        raise SystemExit("pilot has not passed: series refused")
    lp = os.path.join(OUT, "series_log.jsonl")
    t0 = time.monotonic()
    log(lp, event="series_start", order=ORDER)
    rng = random.Random(999)
    end = time.monotonic() + 120
    n = 0
    while time.monotonic() < end:
        s = time.monotonic(); request(rng); n += 1
        time.sleep(max(0.0, PERIOD - (time.monotonic() - s)))
    log(lp, event="warmup", requests=n)
    for i, (tag, mode, seed) in enumerate(ORDER):
        if time.monotonic() - t0 > 100 * 60:
            log(lp, event="series_stop", reason="runtime > 100 min"); sys.exit(3)
        if not cool():
            log(lp, event="series_stop", reason="thermal did not return to 0 within 15 min"); sys.exit(3)
        log(lp, event="trial_start", tag=tag, mode=mode, seed=seed, thermal=thermal())
        subprocess.run([sys.executable, os.path.join(HERE, "calib2.py"), "--tag", tag, "--seed", str(seed),
                        "--period", str(PERIOD), "--window-s", str(W), "--mode", mode, "--out", OUT])
        st = stopped(tag)
        log(lp, event="trial_done", tag=tag, stop=st)
        if st:
            log(lp, event="series_stop", reason="safety or validity failure", tag=tag,
                remaining=[o[0] for o in ORDER[i + 1:]]); sys.exit(3)
    log(lp, event="series_done")


if __name__ == "__main__":
    {"pilot": pilot, "series": series}[sys.argv[1]]()
