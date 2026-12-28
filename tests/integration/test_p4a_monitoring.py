"""P4-A integration: the observability sampler attributes a controlled background allocation to the allocator
process and sees it in system memory. Small sizes only (256 MiB). Not to be run while an experiment is running."""
import time

import pytest

from adaptive_memory.runtime import observability as O
from adaptive_memory.runtime.mem_workload import BackgroundWorkload


def test_sampler_attributes_allocator_footprint():
    s = O.ObservabilitySampler(0.1, scan_every_s=1.0).start()
    try:
        with BackgroundWorkload({"max_mb": 512}) as w:
            s.set_alloc_pid(w.pid)
            time.sleep(0.5)
            base = [x["alloc_footprint_mb"] for x in s.samples[-3:] if x.get("alloc_footprint_mb") is not None]
            assert base, "allocator footprint not sampled"
            assert w.set_target(256, 0, wait_s=10)["held_mb"] == 256
            time.sleep(0.5)
            held = [x["alloc_footprint_mb"] for x in s.samples[-3:]]
            assert min(held) - max(base) == pytest.approx(256, abs=24)
            w.set_target(0, 0, wait_s=10)
            time.sleep(0.5)
            assert s.samples[-1]["alloc_footprint_mb"] - max(base) == pytest.approx(0, abs=24)
            s.set_alloc_pid(None)
    finally:
        s.stop()


def test_window3_brackets_a_request_like_interval():
    s = O.ObservabilitySampler(0.1, scan_every_s=1.0).start()
    try:
        time.sleep(0.6)
        t0 = time.time(); s.state["inflight"] = 1; time.sleep(0.5); s.state["inflight"] = 0; t1 = time.time()
        time.sleep(0.6)
        w = s.window3(t0, t1, pre_s=0.5, post_s=0.5)
        assert all(w[k]["n"] >= 3 for k in ("before", "during", "after"))
        during = [x for x in s.samples if t0 <= x["t"] <= t1]
        assert all(x["inflight"] == 1 for x in during[1:-1])
    finally:
        s.stop()
