"""PB-C1 stressor and watchdog safety paths (small allocations: 128 MiB)."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

D = Path(__file__).resolve().parents[1] / "experiments" / "pbc1"
sys.path.insert(0, str(D))
import metrics as M  # noqa: E402

BASE = {"tick_s": 0.1, "touch_period_s": 0.5, "grow_floor_mb": 0.0, "release_floor_mb": 0.0,
        "max_swap_growth_mb": 1e9, "max_life_s": 30, "max_blocks_per_tick": 4, "cap_mb": 128}
pytestmark = pytest.mark.skipif(M.sample()["headroom_mb"] < 2048, reason="too little headroom for the test")


def start(**over):
    p = subprocess.Popen([sys.executable, str(D / "stressor.py"), json.dumps({**BASE, **over}), str(os.getpid())],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    assert json.loads(p.stdout.readline())["event"] == "ready"
    return p


def send(p, **c):
    p.stdin.write(json.dumps(c) + "\n"); p.stdin.flush()


def events(p):
    return [json.loads(x)["event"] for x in p.stdout.read().splitlines() if x.startswith("{")]


def test_reach_hold_and_exit_release():
    p = start()
    send(p, target_mb=128)
    assert json.loads(p.stdout.readline())["event"] == "reached"
    time.sleep(1.2)
    fp = M.R.proc_mem(p.pid)["footprint_mb"]
    assert fp >= 128
    send(p, cmd="exit")
    assert p.wait(10) == 0
    assert events(p)[-1] == "exit"


def test_cap_clips_target():
    p = start(cap_mb=64)
    send(p, target_mb=10_000)
    d = json.loads(p.stdout.readline())
    assert d["event"] == "reached" and d["held_mb"] == 64
    send(p, cmd="exit"); p.wait(10)


def test_self_release_on_headroom_floor():
    p = start(release_floor_mb=1e9)
    send(p, target_mb=128)
    assert p.wait(10) == 3
    assert "safety_release" in events(p)


def test_lifetime_limit():
    p = start(max_life_s=0.5)
    assert p.wait(10) == 5


def test_grow_floor_blocks_growth():
    p = start(grow_floor_mb=1e9)
    send(p, target_mb=128)
    time.sleep(0.5)
    send(p, cmd="exit")
    p.wait(10)
    ev = events(p)
    assert "hold" in ev


def test_watchdog_sigkills_stressor(tmp_path):
    p = start()
    send(p, target_mb=128)
    p.stdout.readline()
    lim = {"period_s": 0.1, "kill_headroom_mb": 1e9, "kill_swap_growth_mb": 1e9, "kill_after_s": 30,
           "sleep_jump_s": 10, "kill_fp_mb": 1e9}
    log = tmp_path / "wd.jsonl"
    w = subprocess.Popen([sys.executable, str(D / "watchdog.py"), json.dumps(lim), str(p.pid), str(os.getpid()),
                          str(log)])
    assert p.wait(10) == -9
    w.wait(10)
    assert any(json.loads(x)["event"] == "watchdog_kill" for x in log.read_text().splitlines())
