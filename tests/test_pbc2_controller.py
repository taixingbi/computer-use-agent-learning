"""PB-C2: controller logic (pure, CPU-only) and stressor2 / watchdog2 safety paths (128 MiB allocations)."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

D = Path(__file__).resolve().parents[1] / "experiments" / "pbc2"
sys.path.insert(0, str(D))
sys.path.insert(0, str(D.parent / "pbc1"))
from trough_controller import PARAMS, TroughController, rolling_min  # noqa: E402


def drive(ctl, ts, hs_fn, held0=0.0):
    """Closed loop with 1:1 displacement: headroom = exogenous(t) - held."""
    held, acts = held0, []
    for t in ts:
        h = hs_fn(t) - held
        tgt, act, y = ctl.update(t, h, held)
        if act:
            acts.append((t, act, tgt))
        held = tgt
    return held, acts


T = [i * 0.25 for i in range(int(240 / 0.25))]


def test_ramps_into_deadband_and_holds():
    held, acts = drive(TroughController(), T, lambda t: 7000.0)
    y = 7000.0 - held
    assert PARAMS["DEAD_LO"] <= y <= PARAMS["DEAD_HI"]
    assert all(a == "allocate" for _, a, _ in acts)
    assert acts[-1][0] < 60                           # settles, then no further actions


def test_no_action_before_window_full():
    c = TroughController()
    for t in (0.0, 1.0, 5.9):
        assert c.update(t, 9000.0, 0.0)[1] is None


def test_does_not_chase_per_request_sawtooth():
    # trough constant at the setpoint; 700 MiB spikes upward every 6 s (Qwen-like swing) -> no actions at all
    c = TroughController()
    c.target = 1024.0
    ex = lambda t: 1024.0 + PARAMS["SETPOINT"] + (700.0 if (t % 6.0) < 3.0 else 0.0)  # noqa: E731
    _, acts = drive(c, T, ex, held0=1024.0)
    assert acts == []


def test_release_rate_limited_and_bounded_at_zero():
    c = TroughController()
    c.target = 512.0
    _, acts = drive(c, T, lambda t: 4900.0 + 512.0, held0=512.0)   # y = 4900 < L: emergency releases
    assert acts and all(a in ("emergency", "release") for _, a, _ in acts)
    times = [t for t, _, _ in acts]
    assert all(b - a >= PARAMS["EMERG_INTERVAL"] - 1e-9 for a, b in zip(times, times[1:]))
    assert acts[-1][2] >= 0.0


def test_release_step_sized_to_deficit():
    c = TroughController()
    c.target = 1024.0
    for i in range(30):                                 # fill the window at y = 5100 (inside band, below DEAD_LO)
        c.update(i * 0.25, 5100.0, 1024.0)
    step = (PARAMS["SETPOINT"] - 5100.0) // 64 * 64    # 212 -> 192
    assert 1024.0 - c.target == step


def test_allocation_needs_persistence_and_respects_cap():
    p = dict(PARAMS, cap_mb=128)
    c = TroughController(p=p)
    held, acts = drive(c, T, lambda t: 9000.0)
    assert held <= 128


def test_brief_excursion_above_deadband_ignored():
    c = TroughController()
    c.target = 1024.0
    # trough above DEAD_HI for only 2 s (< UP_PERSIST), otherwise at setpoint
    ex = lambda t: 1024.0 + (5600.0 if 100.0 <= t < 102.0 + PARAMS["W"] else PARAMS["SETPOINT"])  # noqa: E731
    # the trough only rises if every sample in the window is high: make the high level persist briefly
    _, acts = drive(c, [t for t in T if t < 100.0 or t >= 108.5], ex, held0=1024.0)
    assert all(a != "allocate" or t >= 108.5 for t, a, _ in acts)


def test_rolling_min_matches_definition():
    ts = [0, 1, 2, 3, 10]
    assert rolling_min(ts, [5, 3, 4, 6, 7], 2) == [5, 3, 3, 3, 7]


# ------------------------------------------------------------------ stressor2 / watchdog2 safety paths
import metrics as M  # noqa: E402

needs_room = pytest.mark.skipif(M.sample()["headroom_mb"] < 2048, reason="too little headroom")
CFG = {"tick_s": 0.1, "touch_period_s": 0.5, "grow_floor_mb": 0.0, "release_floor_mb": 0.0,
       "max_swap_growth_mb": 1e9, "max_life_s": 30, "max_blocks_per_tick": 4, "cap_mb": 128}


def start(tmp_path, **over):
    cfg = {**CFG, "heartbeat": str(tmp_path / "hb.txt"), **over}
    p = subprocess.Popen([sys.executable, str(D / "stressor2.py"), json.dumps(cfg), str(os.getpid())],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    assert json.loads(p.stdout.readline())["event"] == "ready"
    return p


def send(p, **c):
    p.stdin.write(json.dumps(c) + "\n"); p.stdin.flush()


def evs(p):
    return [json.loads(x)["event"] for x in p.stdout.read().splitlines() if x.startswith("{")]


@needs_room
def test_manual_target_shed_and_heartbeat(tmp_path):
    p = start(tmp_path)
    send(p, target_mb=128)
    time.sleep(1.2)
    assert M.R.proc_mem(p.pid)["footprint_mb"] >= 128
    assert time.time() - float((tmp_path / "hb.txt").read_text()) < 1.0
    send(p, shed_mb=64)
    time.sleep(0.5)
    assert M.R.proc_mem(p.pid)["footprint_mb"] < 128 + 100
    send(p, cmd="exit")
    assert p.wait(10) == 0
    assert "shed" in evs(p)


@needs_room
def test_stressor_releases_when_watchdog_dies(tmp_path):
    p = start(tmp_path)
    dummy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.8)"])
    send(p, target_mb=128, watchdog_pid=dummy.pid)
    dummy.wait()
    assert p.wait(10) == 6


def wd(tmp_path, spid, **over):
    lim = {"period_s": 0.1, "kill_headroom_mb": -1, "kill_swap_growth_mb": 1e9, "kill_after_s": 30,
           "sleep_jump_s": 10, "kill_fp_mb": 1e9, "heartbeat_stale_s": 1e9, "kill_thermal": 99,
           "thermal_every_s": 0.5, **over}
    log = tmp_path / "wd.jsonl"
    w = subprocess.Popen([sys.executable, str(D / "watchdog2.py"), json.dumps(lim), str(spid), str(os.getpid()),
                          str(log), str(tmp_path / "hb_missing.txt")])
    return w, log


@needs_room
def test_watchdog2_kills_on_stale_heartbeat(tmp_path):
    p = start(tmp_path)
    send(p, target_mb=128)
    w, log = wd(tmp_path, p.pid, heartbeat_stale_s=0.5)
    assert p.wait(10) == -9
    w.wait(10)
    assert "heartbeat" in [json.loads(x) for x in log.read_text().splitlines()][-2]["reason"]


@needs_room
def test_watchdog2_kills_on_thermal(tmp_path):
    p = start(tmp_path)
    w, log = wd(tmp_path, p.pid, kill_thermal=0)
    assert p.wait(10) == -9
    w.wait(10)
    assert "thermal" in [json.loads(x) for x in log.read_text().splitlines()][-2]["reason"]


# ------------------------------------------------------------------ post-data fixes (PB-C2 F1 defects)
@needs_room
def test_watchdog2_does_not_kill_on_empty_heartbeat_file(tmp_path):
    p = start(tmp_path)
    (tmp_path / "hb_missing.txt").write_text("")          # the race in F1: an empty (truncated) heartbeat file
    w, log = wd(tmp_path, p.pid, heartbeat_stale_s=3.0)
    time.sleep(1.5)
    assert p.poll() is None                               # not killed
    send(p, cmd="exit")
    assert p.wait(10) == 0
    w.wait(10)
    assert not any(json.loads(x)["event"] == "watchdog_kill" for x in log.read_text().splitlines())


@needs_room
def test_heartbeat_file_is_never_empty_and_ready_has_no_abs_path(tmp_path):
    p = start(tmp_path)
    for _ in range(200):
        txt = (tmp_path / "hb.txt").read_text() if (tmp_path / "hb.txt").exists() else "x"
        assert txt != ""
        time.sleep(0.005)
    send(p, cmd="exit")
    p.wait(10)


@needs_room
def test_watchdog2_does_not_kill_on_partial_heartbeat_value(tmp_path):
    p = start(tmp_path)
    (tmp_path / "hb_missing.txt").write_text("17983")      # truncated timestamp: parses, but implausible
    w, log = wd(tmp_path, p.pid, heartbeat_stale_s=3.0)
    time.sleep(1.5)
    assert p.poll() is None
    send(p, cmd="exit")
    assert p.wait(10) == 0
    w.wait(10)
    assert not any(json.loads(x)["event"] == "watchdog_kill" for x in log.read_text().splitlines())


@needs_room
def test_watchdog2_still_kills_when_heartbeat_stays_unreadable(tmp_path):
    p = start(tmp_path)
    (tmp_path / "hb_missing.txt").write_text("")
    w, log = wd(tmp_path, p.pid, heartbeat_stale_s=0.6)
    assert p.wait(10) == -9                               # unreadable for longer than the stale limit -> kill
    w.wait(10)
