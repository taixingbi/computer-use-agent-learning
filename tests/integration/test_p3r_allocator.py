"""P3-R2 integration: the background allocator process allocates, releases, obeys its safety rules and never
outlives its parent. Small sizes only (<= 256 MiB). Not to be run while a P3-R experiment is running."""
import os
import signal
import subprocess
import sys
import textwrap
import time

import pytest

from adaptive_memory.runtime import resource_monitor as R
from adaptive_memory.runtime.mem_workload import BackgroundWorkload


def fp(pid):
    return R.proc_mem(pid)["footprint_mb"]


def test_allocate_and_release_returns_memory():
    with BackgroundWorkload({"max_mb": 512}) as w:
        base = fp(w.pid)
        assert w.set_target(256, 0, wait_s=10)["held_mb"] == 256
        assert fp(w.pid) - base == pytest.approx(256, abs=24)
        w.set_target(0, 0, wait_s=10)
        assert fp(w.pid) - base == pytest.approx(0, abs=24)
    assert w.proc.returncode == 0 and not w.alive()


def test_rate_limit_and_max_clip():
    with BackgroundWorkload({"max_mb": 192}) as w:
        t = time.time()
        e = w.set_target(1024, 256, wait_s=10)         # clipped to 192 MiB, at <= 256 MiB/s
        assert e["held_mb"] == 192 and time.time() - t >= 0.4


def test_safety_release_on_available_floor():
    av = R.vm_stats()["available_mb"]
    with BackgroundWorkload({"floor_available_mb": av + 1e6, "stop_grow_available_mb": 0}) as w:
        w.set_target(128, 0)
        e = w.wait_event("safety_release", 10)
        assert e and "available" in e["reason"]
        w.proc.wait(10)
        assert w.proc.returncode == 3


def test_stop_growing_below_stop_level():
    av = R.vm_stats()["available_mb"]
    with BackgroundWorkload({"stop_grow_available_mb": av + 1e6, "floor_available_mb": 0}) as w:
        e = w.set_target(256, 0, wait_s=10)
        assert e["held_mb"] == 0 and e["holding"] is True
        assert w.safety_events()[0]["event"] == "hold"


def test_child_exits_when_parent_is_killed(tmp_path):
    script = tmp_path / "parent.py"
    src = str(R.__file__).rsplit("/adaptive_memory/", 1)[0]
    script.write_text(textwrap.dedent(f"""
        import sys, time
        sys.path.insert(0, {src!r})
        from adaptive_memory.runtime.mem_workload import BackgroundWorkload
        w = BackgroundWorkload().start()
        w.set_target(128, 0, wait_s=10)
        print(w.pid, flush=True)
        time.sleep(60)
    """))
    p = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE, text=True)
    child = int(p.stdout.readline())
    assert R.proc_mem(child)["footprint_mb"] > 100
    os.kill(p.pid, signal.SIGKILL)
    p.wait(5)
    for _ in range(50):
        if R.proc_mem(child) is None:
            break
        time.sleep(0.1)
    assert R.proc_mem(child) is None
