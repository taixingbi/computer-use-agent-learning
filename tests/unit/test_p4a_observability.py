"""P4-A observability layer: parsers, provenance registry, probes and the sampler (no LLM needed)."""
import os
import time

import pytest

from adaptive_memory.runtime import observability as O
from adaptive_memory.runtime import resource_monitor as R

IOREG = ('+-o AGXAcceleratorG17X  <class AGXAcceleratorG17X>\n  {\n    "PerformanceStatistics" = {"In use system memory '
         '(driver)"=0,"Alloc system memory"=7980761088,"Tiler Utilization %"=4,"recoveryCount"=0,"Renderer Utilization %"=6,'
         '"Device Utilization %"=93,"In use system memory"=502185984}\n  }\n')


def test_parse_ioreg_extracts_and_converts():
    d = O.parse_ioreg(IOREG)
    assert d["gpu_device_util_pct"] == 93 and d["gpu_renderer_util_pct"] == 6 and d["gpu_tiler_util_pct"] == 4
    assert d["gpu_alloc_mb"] == pytest.approx(7980761088 / 2**20)
    assert d["gpu_in_use_mb"] == pytest.approx(502185984 / 2**20)
    assert "In use system memory (driver)" not in d


def test_parse_ioreg_missing_block():
    assert O.parse_ioreg("") == {} and O.parse_ioreg("no accelerator here") == {}


def test_iokit_reader_agrees_with_ioreg():
    a = O.gpu_stats_iokit()
    if not a:
        pytest.skip("IOKit accelerator statistics unavailable on this machine")
    b = O.gpu_stats_ioreg()
    assert set(a) == set(b)
    # memory counters move slowly; utilisation is instantaneous and is only range-checked
    assert a["gpu_alloc_mb"] == pytest.approx(b["gpu_alloc_mb"], rel=0.05, abs=64)
    assert 0 <= a["gpu_device_util_pct"] <= 100


def test_gpu_stats_falls_back_to_ioreg(monkeypatch):
    monkeypatch.setattr(O, "gpu_stats_iokit", lambda: {})
    monkeypatch.setattr(O, "gpu_stats_ioreg", lambda timeout_s=2.0: {"gpu_alloc_mb": 1.0})
    assert O.gpu_stats() == {"gpu_alloc_mb": 1.0, "gpu_src": "ioreg"}


def test_thermal_state_is_an_os_state():
    assert O.thermal_state() in (0, 1, 2, 3)


def test_display_asleep_is_bool():
    assert O.display_asleep() in (True, False)


def test_disk_io_cumulative():
    a = O.disk_io()
    assert a["disk_read_mb"] > 0 and a["disk_written_mb"] > 0
    assert O.disk_io()["disk_read_mb"] >= a["disk_read_mb"]


@pytest.mark.parametrize("name,exe,cmd,want", [
    ("node", "/Users/x/.lmstudio/.internal/utils/node", ["node", "/A/LM Studio.app/.webpack/lib/llmworker.js"], "llm"),
    ("node", "/Users/x/.lmstudio/.internal/utils/node", ["node", "/A/.webpack/lib/embeddingworker.js"], "emb"),
    ("LM Studio Helper (GPU)", "/Applications/LM Studio.app/Contents/Frameworks/x", ["helper"], "app"),
    ("python3.12", "/usr/bin/python3", ["python", "run.py"], None),
])
def test_classify_lmstudio_processes(name, exe, cmd, want):
    assert O.classify(name, exe, cmd) == want


def test_parse_cache_usage_lines():
    lines = ["[2026-12-20 21:10:15][DEBUG][cache_store][INFO]: VLM prompt cache disk usage: used_mib=12.5 cap_mib=1792.0 "
             "lifetime_evicted_mib=3.0 records=7 lifetime=model_load",
             "[2026-12-20 21:10:15][DEBUG][coordinator][INFO]: Prompt cache restore: cached_tokens=0 uncached_tokens=10"]
    u = O.parse_cache_usage(lines)
    assert len(u) == 1 and u[0]["used_mib"] == 12.5 and u[0]["records"] == 7 and u[0]["lifetime_evicted_mib"] == 3.0


def test_metric_registry_provenance():
    classes = {m["class"] for m in O.METRICS.values()}
    assert classes == {"measured", "inferred", "unavailable"}
    for k, m in O.METRICS.items():
        if m["class"] == "unavailable":
            assert "note" in m and "src" not in m, k          # nothing is filled in for unavailable metrics
        else:
            assert m.get("src"), k
    # the two views of the same memory are flagged as non-additive
    assert "never summed" in O.METRICS["gpu_in_use_mb"]["note"]
    assert O.METRICS["kv_cache_bytes"]["class"] == "unavailable"


def test_background_scan_excludes_tracked():
    me = os.getpid()
    a = O.background_scan(set())
    b = O.background_scan({me})
    assert a["bg_n_readable"] == b["bg_n_readable"] + 1
    assert len(a["bg_top"]) <= 5


def test_sampler_fields_rate_window_and_pause():
    s = O.ObservabilitySampler(0.1, scan_every_s=0.5).start()
    try:
        time.sleep(1.2)
        x = s.samples[-1]
        for k in ("available_mb", "pressure", "swap_growth_mb", "self_footprint_mb", "disk_read_mb", "thermal_state",
                  "display_asleep", "cpu_sys_pct"):
            assert k in x, k
        assert x["self_footprint_mb"] > 0
        ts = [y["t"] for y in s.samples]
        dts = sorted(b - a for a, b in zip(ts, ts[1:]))
        assert dts[len(dts) // 2] == pytest.approx(0.1, abs=0.05)
        t0, t1 = s.samples[4]["t"], s.samples[7]["t"]
        w = s.window3(t0, t1, pre_s=0.3, post_s=0.3)
        assert w["during"]["n"] == 4 and w["before"]["n"] >= 2 and w["after"]["n"] >= 2
        s.pause(); time.sleep(0.15); n = len(s.samples); time.sleep(0.5)
        assert len(s.samples) == n                              # nothing sampled while paused
        s.resume(); time.sleep(0.4)
        assert len(s.samples) > n
    finally:
        ov = s.stop()
    assert ov["fast"]["n"] > 0 and ov["slow"]["n"] > 0 and ov["fast"].get("errors", 0) == 0


def test_component_snapshot_self():
    c = O.component_snapshot()
    assert c["self_footprint_mb"] == pytest.approx(R.proc_mem(os.getpid())["footprint_mb"], rel=0.2)
    assert c["llm_n"] >= 0 and c["emb_n"] >= 0
