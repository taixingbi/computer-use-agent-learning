"""Tier M calibration (R1_PROTOCOL.md Amendment 1 item 4). LFR-cal seeds only.

1. Timing: 3 fault-free repetitions of every request of the 60 LFR-cal reference conversations against the mock
   (connect time, time to first content, max inter-chunk gap).
2. T_connect = clamp(10*p99(connect), 0.1, 0.5); T_read = clamp(10*max(p99 ttfc, p99 gap), 0.1, 0.5).
3. Validation: 480 fault-free LFR-cal episodes (8 baselines x 60 tasks); false-timeout rate (episodes with any
   timeout/partial symptom) must be <= 1%, else T_read doubles (max 3 times).
Writes results/lfr/r1_calibration.json (to be committed before LFR-test opens).

usage (from research/llm-failure-recovery): python -m lfr.calibrate
"""
from __future__ import annotations

import http.client
import json
import os
import shutil
import tempfile
import time

from lfr.episode import run_episode
from lfr.mock_llm import MockLLMServer, reference_output
from lfr.r1m import BASELINE_ORDER, CAL_PATH, SEEDS, recovery_latency  # noqa: F401
from lfr.runtime import SYSTEM
from lfr.tasks import FAMILIES, make_task


def p99(xs):
    s = sorted(xs)
    return s[min(len(s) - 1, int(0.99 * len(s)))]


def clamp(x, lo, hi):
    return round(min(hi, max(lo, x)), 4)


def time_request(url_port: int, messages):
    t0 = time.perf_counter()
    c = http.client.HTTPConnection("127.0.0.1", url_port, timeout=5)
    c.connect()
    t1 = time.perf_counter()
    c.request("POST", "/v1/chat/completions", body=json.dumps({"model": "m", "messages": messages, "stream": True}),
              headers={"Content-Type": "application/json"})
    sent = time.perf_counter()
    r = c.getresponse()
    first, last, gap = None, None, 0.0
    while True:
        line = r.fp.readline()
        if not line:
            break
        if line.startswith(b"data: "):
            now = time.perf_counter()
            if first is None:
                first = now
            elif last is not None:
                gap = max(gap, now - last)
            last = now
            if line.strip() == b"data: [DONE]":
                break
    c.close()
    return t1 - t0, (first or sent) - sent, gap


def main():
    tmp = tempfile.mkdtemp(prefix="lfr_cal_")
    conn, ttfc, gaps = [], [], []
    for fam in FAMILIES:
        for seed in SEEDS["cal"]:
            task = make_task(fam, seed, allow="LFR-cal")
            srv = MockLLMServer({"plan": task["plan"], "logdir": os.path.join(tmp, f"t-{fam}-{seed}")}).start()
            port = srv.httpd.server_address[1]
            for _rep in range(3):
                msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": task["instruction"]}]
                for i in range(len(task["plan"]) + 1):
                    a, b, g = time_request(port, msgs)
                    conn.append(a); ttfc.append(b); gaps.append(g)
                    msgs = msgs + [{"role": "assistant", "content": reference_output(task["plan"], i)},
                                   {"role": "tool", "content": "{\"ok\": true}"}]
            srv.stop()
    meas = {"n_requests": len(conn), "p99_connect_s": round(p99(conn), 6), "p99_ttfc_s": round(p99(ttfc), 6),
            "p99_gap_s": round(p99(gaps), 6), "max_connect_s": round(max(conn), 6), "max_ttfc_s": round(max(ttfc), 6),
            "max_gap_s": round(max(gaps), 6)}
    t_connect = clamp(10 * meas["p99_connect_s"], 0.1, 0.5)
    t_read = clamp(10 * max(meas["p99_ttfc_s"], meas["p99_gap_s"]), 0.1, 0.5)
    rounds = []
    for _doubling in range(4):
        timeouts = {"connect_timeout_s": t_connect, "read_timeout_s": t_read}
        n, false_to, lat = 0, 0, []
        for fam in FAMILIES:
            for seed in SEEDS["cal"]:
                task = make_task(fam, seed, allow="LFR-cal")
                for b in BASELINE_ORDER:
                    wd = tempfile.mkdtemp(dir=tmp)
                    r = run_episode(task, b, None, wd, seed=seed, timeouts=timeouts)
                    syms = {e["symptom"] for e in r["trace"] if e["kind"] == "llm_err"}
                    n += 1
                    false_to += bool(syms & {"timeout", "partial"})
                    lat.append(r["timing"][-1]["t"])
                    shutil.rmtree(wd, ignore_errors=True)
        rate = false_to / n
        rounds.append({"timeouts": timeouts, "episodes": n, "false_timeout_episodes": false_to, "rate": rate,
                       "median_episode_s": sorted(lat)[len(lat) // 2]})
        if rate <= 0.01:
            break
        t_read = round(t_read * 2, 4)
    out = {"frozen_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "rule": "R1_PROTOCOL.md section 13, Amendment 1 item 4",
           "measurements": meas, "validation_rounds": rounds, "timeouts": rounds[-1]["timeouts"],
           "passed": rounds[-1]["rate"] <= 0.01,
           "retry_policy_fixed": {"base_s": 0.02, "cap_s": 0.5, "max_attempts": 4, "budget_max_tokens": 10, "budget_ratio": 0.1,
                                  "fallback": "after the primary's attempt budget"}}
    os.makedirs(os.path.dirname(CAL_PATH), exist_ok=True)
    json.dump(out, open(CAL_PATH, "w"), indent=1)
    shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
