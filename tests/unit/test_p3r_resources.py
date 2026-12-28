"""P3-R: resource monitor readings, workload schedules and analysis statistics (no model, no allocation)."""
import importlib.util
import os
import re
import subprocess
import time
from pathlib import Path

import numpy as np
import pytest

from adaptive_memory.runtime import resource_monitor as R

ROOT = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


RUN = _load("p3r_run", "experiments/p3r/run.py")
AN = _load("p3r_analyze", "experiments/p3r/analyze.py")


def test_vm_stats_match_vm_stat_tool():
    d = R.vm_stats()
    out = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
    page = int(re.search(r"page size of (\d+)", out).group(1))
    assert page == R.PAGE
    occ = int(re.search(r"occupied by compressor:\s+(\d+)", out).group(1)) * page / R.MiB
    wired = int(re.search(r"wired down:\s+(\d+)", out).group(1)) * page / R.MiB
    assert abs(d["compressed_mb"] - occ) < 256 and abs(d["wired_mb"] - wired) < 256
    assert d["available_mb"] == pytest.approx(d["inactive_mb"] + d["free_mb"])
    # host_statistics64 free_count already includes speculative pages (vm_stat prints free minus speculative), so
    # speculative is not added again (the sum overshot RAM whenever speculative memory was large, e.g. 2.2 GB)
    assert d["free_mb"] >= d["speculative_mb"]
    tot = sum(d[k] for k in ("free_mb", "active_mb", "inactive_mb", "wired_mb", "compressed_mb"))
    assert 0 < tot <= R.TOTAL_MB * 1.01


def test_swap_and_pressure_are_sane():
    s = R.swap()
    assert 0 <= s["swap_used_mb"] <= s["swap_total_mb"] + 1
    assert R.pressure_level() in (1, 2, 4)


def test_proc_mem_own_process_and_missing_pid():
    m = R.proc_mem(os.getpid())
    assert m["footprint_mb"] > 1 and m["resident_mb"] > 1 and m["lifetime_max_footprint_mb"] >= m["footprint_mb"] * 0.5
    assert R.proc_mem(None) is None
    assert R.proc_mem(999_999) is None


def test_proc_mem_sees_new_allocation():
    a = R.proc_mem(os.getpid())["footprint_mb"]
    buf = bytearray(os.urandom(64 * R.MiB))          # touched, incompressible
    b = R.proc_mem(os.getpid())["footprint_mb"]
    assert b - a > 48
    del buf


def test_sampler_records_and_windows(tmp_path):
    s = R.ResourceSampler(0.05, path=tmp_path / "s.jsonl", llm_pid=os.getpid(), power_every_s=1e9).start()
    time.sleep(0.6)
    s.state["inflight"] = 1
    time.sleep(0.3)
    o = s.stop()
    assert o["n"] >= 8 and o["wall_s"] / o["n"] < 0.05
    lines = (tmp_path / "s.jsonl").read_text().splitlines()
    assert len(lines) == o["n"]
    w = s.window(s.samples[0]["t"], s.samples[-1]["t"])
    assert w["n"] == len(s.samples) and w["pressure_max"] in (1, 2, 4) and w["llm_footprint_mb_max"] > 0
    assert any(x["inflight"] == 1 for x in s.samples)


LV = {"low": 640, "mid": 1344, "high": 2048}


def test_workload_plans():
    n = 12
    w6 = ["0", "low", "mid", "high"] * 3
    assert all(RUN.workload_plan("W0", i, n, LV, w6) is None for i in range(n))
    assert all(RUN.workload_plan("W1", i, n, LV, w6) is None for i in range(n)) and RUN.pre_level("W1", LV) == 1344
    ramp = [RUN.workload_plan("W2", i, n, LV, w6)[0] for i in range(n)]
    assert ramp[0] == 0 and ramp[-1] == 2048 and all(np.diff(ramp) > 0)
    w3 = [RUN.workload_plan("W3", i, n, LV, w6) for i in range(n)]
    assert [i for i, p in enumerate(w3) if p] == [6] and w3[6][0] == 2048
    w4 = [RUN.workload_plan("W4", i, n, LV, w6)[0] for i in range(n)]
    assert w4[::2] == [2048] * 6 and w4[1::2] == [0] * 6
    w5 = [RUN.workload_plan("W5", i, n, LV, w6) for i in range(n)]
    assert RUN.pre_level("W5", LV) == 2048 and [i for i, p in enumerate(w5) if p] == [6] and w5[6][0] == 0
    assert [RUN.workload_plan("W6", i, n, LV, w6)[0] for i in range(4)] == [0, 640, 1344, 2048]
    assert RUN.pre_level("W0", LV) == 0


def test_sign_flip_and_holm():
    rng = np.random.default_rng(0)
    p_null = AN.sign_flip_p(rng.normal(0, 1, 8))
    assert 0 < p_null <= 1
    assert AN.sign_flip_p(np.ones(8)) == pytest.approx(2 / 256)
    assert AN.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_cluster_bootstrap_ratio():
    blocks = np.repeat(np.arange(8), 12)
    lr = np.log(np.full(96, 1.10))
    gm, lo, hi = AN.geo_ratio_ci(lr, blocks, B=500)
    assert gm == pytest.approx(1.10) and lo == pytest.approx(1.10) and hi == pytest.approx(1.10)


def test_recovery_time():
    t = np.arange(0, 30, 0.5)
    v = np.where(t < 10, 1000.0, 5000.0)
    assert AN.recovery_time(t, v, t_event=5.0, target=4800.0, direction="up") == pytest.approx(5.0)
    assert AN.recovery_time(t, v, t_event=5.0, target=9000.0, direction="up") is None
