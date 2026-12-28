"""P4-C1 device-aware resource profiler (docs/P4C1_PROTOCOL.md section 11). Passive, no root, no setting changes.

  python experiments/p4c1/profiler.py inventory               classified metric inventory with a live reading
  python experiments/p4c1/profiler.py overhead [--s 600]      1 Hz profiler overhead and available-memory noise (idle)
  python experiments/p4c1/profiler.py sessions                per-session resource summary from the evaluation logs
                                                              and the KV-store view (runtime log vs model B)

Every metric is classified as measured (read directly from an OS interface), runtime-reported (LM Studio server log
or API), estimated (computed by a stated model, e.g. model B) or unavailable (no user-level interface; never filled).
On Apple Silicon the CPU and GPU share unified memory: the GPU driver's in-use memory and process footprints count
the same pages and are never summed.
"""
from __future__ import annotations

import gzip
import json
import os
import resource
import shutil
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.runtime import lms_cache_log as LCL  # noqa: E402
from adaptive_memory.runtime import observability as O  # noqa: E402
from adaptive_memory.runtime import resource_monitor as R  # noqa: E402

RES = ROOT / "results" / "p4c1"
MEAS, RT, EST, UNAV = "measured", "runtime-reported", "estimated", "unavailable"

INVENTORY = {
    "cpu": {
        "cpu_utilisation_pct": (MEAS, "psutil.cpu_percent (host_processor_info), all cores"),
        "cpu_load_1_5_15": (MEAS, "getloadavg(3)"),
        "core_counts": (MEAS, "sysctl hw.ncpu, hw.perflevel0/1.physicalcpu"),
        "per_process_cpu_pct": (MEAS, "psutil Process.cpu_percent (LM Studio workers, this process)"),
    },
    "gpu": {
        "gpu_device_util_pct": (MEAS, "IORegistry AGXAccelerator PerformanceStatistics 'Device Utilization %' (undocumented; system-wide)"),
        "gpu_renderer_tiler_util_pct": (MEAS, "same source"),
        "gpu_in_use_mb": (MEAS, "IORegistry 'In use system memory' (driver view of unified memory)"),
        "gpu_inference_latency": (MEAS, "client: first-token and stream timings per request; server log: cached/uncached tokens"),
        "gpu_power_temperature_clock": (UNAV, "powermetrics/SMC need root; not attempted"),
        "gpu_memory_per_process": (UNAV, "only inside the process phys_footprint"),
    },
    "memory": {
        "physical_memory_mb": (MEAS, "sysctl hw.memsize"),
        "process_footprint_mb": (MEAS, "proc_pid_rusage ri_phys_footprint (LM Studio LLM worker; includes Metal allocations)"),
        "available_mb": (EST, "host_statistics64 free + inactive pages (psutil definition): an OS estimate of reclaimable memory, noisy"),
        "memory_pressure": (MEAS, "sysctl kern.memorystatus_vm_pressure_level (1 normal, 2 warn, 4 critical)"),
        "swap_used_mb_and_growth": (MEAS, "sysctl vm.swapusage; growth relative to the session start"),
        "compressed_mb": (MEAS, "host_statistics64 compressor pages"),
    },
    "kv_cache": {
        "store_budget_mib": (RT, "server log 'VLM prompt cache disk budget' / 'disk usage cap_mib' (1,792 MiB)"),
        "store_used_mib_records_lifetime_evicted": (RT, "server log 'VLM prompt cache disk usage' line (logged sparsely, see report)"),
        "estimated_footprint_mib": (EST, "model B record-LRU accounting (4 + 10 MiB per 256-token chunk)"),
        "cached_tokens_per_request": (RT, "server log 'Prompt cache restore: cached_tokens=...' aligned per request"),
        "residency_per_session": (EST, "model B predicted restorable prefix (validated against cached_tokens)"),
        "eviction_events": (EST, "inferred: a revisit served with fewer cached tokens than its reusable prefix; runtime lifetime_evicted_mib where logged"),
        "kv_bytes_in_ram": (UNAV, "inside the LLM worker footprint; no split exposed"),
        "pin_evict_resize_controls": (UNAV, "no client API (P4-C capability audit)"),
    },
    "ssd": {
        "free_capacity": (MEAS, "statvfs (shutil.disk_usage) on the system volume"),
        "system_read_write_bytes": (MEAS, "psutil.disk_io_counters (IOKit block storage, cumulative)"),
        "kv_file_read_write_throughput": (MEAS, "offload_cost.py: timed writes/reads of KV files, cold reads verified by mincore"),
        "io_latency": (MEAS, "offload_cost.py: 16 KiB random F_NOCACHE preads on a cold KV file"),
        "engine_cache_file_size": (MEAS, "lsof size of the engine's unlinked /private/tmp store file, after each session"),
        "ssd_controller_cache": (UNAV, "outside the OS view"),
    },
    "thermal": {
        "os_thermal_state": (MEAS, "NSProcessInfo.thermalState (0-3): an OS indicator, not a temperature, not proof of throttling"),
        "time_under_load": (MEAS, "share of sampler ticks with a request in flight"),
        "first_after_idle_effect": (MEAS, "first-token time of the first request after >= 2 s idle vs same-class requests"),
        "temperature_clock": (UNAV, "needs root/SMC; not attempted"),
    },
}


def live():
    vm = R.vm_stats()
    du = shutil.disk_usage("/")
    g = O.gpu_stats()
    cores = {k: int(subprocess.run(["sysctl", "-n", k], capture_output=True, text=True).stdout.strip() or 0)
             for k in ("hw.ncpu", "hw.perflevel0.physicalcpu", "hw.perflevel1.physicalcpu")}
    import psutil
    return {"cpu_utilisation_pct": psutil.cpu_percent(0.5), "cpu_load_1_5_15": os.getloadavg(), "core_counts": cores,
            "physical_memory_mb": int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout) / 2**20,
            "available_mb": vm["available_mb"], "memory_pressure": R.pressure_level(), "swap": R.swap(),
            "gpu_device_util_pct": g.get("gpu_device_util_pct"), "gpu_in_use_mb": g.get("gpu_in_use_mb"),
            "os_thermal_state": O.thermal_state(), "free_capacity_gib": du.free / 2**30, "total_capacity_gib": du.total / 2**30}


def inventory():
    out = {"inventory": {c: {k: {"class": v[0], "source": v[1]} for k, v in d.items()} for c, d in INVENTORY.items()},
           "live_reading": live(), "t": time.time()}
    counts = {}
    for d in INVENTORY.values():
        for v in d.values():
            counts[v[0]] = counts.get(v[0], 0) + 1
    out["class_counts"] = counts
    p = RES / "profiler" / "inventory.json"; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str))


def overhead(duration_s=600.0, interval_s=1.0):
    """Run the P4-A observability sampler at 1 Hz for duration_s in this otherwise idle process and measure its CPU
    time, peak RSS, delivered samples and the idle noise of the available-memory estimate."""
    r0 = resource.getrusage(resource.RUSAGE_SELF)
    t0 = time.time()
    path = RES / "profiler" / "overhead_samples.jsonl"; path.parent.mkdir(parents=True, exist_ok=True)
    s = O.ObservabilitySampler(interval_s, path=path, keep_in_memory=True).start()
    time.sleep(duration_s)
    ov = s.stop()
    wall = time.time() - t0
    r1 = resource.getrusage(resource.RUSAGE_SELF)
    rows = [json.loads(l) for l in open(path)]
    rows = [r for r in rows if "available_mb" in r]
    av = [r["available_mb"] for r in rows]
    steps = [abs(b - a) for a, b in zip(av, av[1:])]
    cpu_s = (r1.ru_utime + r1.ru_stime) - (r0.ru_utime + r0.ru_stime)
    out = {"duration_s": wall, "interval_s": interval_s, "scheduled": int(wall / interval_s), "delivered": len(rows),
           "delivered_share": len(rows) / max(1, int(wall / interval_s)), "cpu_s": cpu_s, "cpu_pct_of_one_core": 100 * cpu_s / wall,
           "maxrss_mb": r1.ru_maxrss / 2**20, "sampler_overhead": ov,
           "available_mb": {"mean": statistics.mean(av), "sd": statistics.pstdev(av), "min": min(av), "max": max(av),
                            "p95_abs_step": sorted(steps)[int(0.95 * len(steps)) - 1] if steps else None},
           "pressure_values": sorted({r.get("pressure") for r in rows}), "swap_growth_mb": rows[-1]["swap_used_mb"] - rows[0]["swap_used_mb"],
           "gpu_util_idle_mean": statistics.mean([r.get("gpu_device_util_pct") or 0 for r in rows]),
           "thermal_values": sorted({r.get("thermal_state") for r in rows if r.get("thermal_state") is not None})}
    out["gate"] = {"cpu_le_1pct": out["cpu_pct_of_one_core"] <= 1.0, "rss_le_60mb": out["maxrss_mb"] <= 60,
                   "delivered_ge_99pct": out["delivered_share"] >= 0.99}
    with open(path, "rb") as f, gzip.open(str(path) + ".gz", "wb") as g:
        g.write(f.read())
    path.unlink()
    (RES / "profiler" / "overhead.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str))


def _samples(d, name):
    p = d / f"samples_{name}.jsonl"
    if p.exists():
        return [json.loads(l) for l in open(p)]
    pz = d / f"samples_{name}.jsonl.gz"
    return [json.loads(l) for l in gzip.open(pz, "rt")] if pz.exists() else []


def _growth(F, k, per_pid=False):
    """Growth of a cumulative counter over a session. Per-process counters restart when the worker restarts (each
    cache reset reloads the model), so they are summed over the segments of each llm_pid."""
    v = [(s.get("llm_pid"), s[k]) for s in F if s.get(k) is not None]
    if not v:
        return None
    if not per_pid:
        return v[-1][1] - v[0][1]
    tot, seg = 0.0, {}
    for pid, x in v:
        lo, hi = seg.get(pid, (x, x))
        seg[pid] = (min(lo, x), max(hi, x))
    return sum(hi - lo for lo, hi in seg.values())


def sessions():
    out = {}
    for d in sorted(RES.glob("eval_s*")):
        name = d.name
        S = _samples(d, name)
        F = [s for s in S if "pressure" in s]
        G = [s for s in S if "gpu_device_util_pct" in s]
        ph = [json.loads(l) for l in open(d / "phases.jsonl")]
        t0, t1 = ph[0]["t"], ph[-1]["t"]
        files = LCL.log_files(t0, t1, 0.0)
        usage = [u for u in O.read_cache_usage(files) if t0 - 5 <= u["log_ts"] <= t1 + 5]
        budgets = [b for b in LCL.read_budgets(files) if t0 - 5 <= b.get("log_ts", t0) <= t1 + 5] if hasattr(LCL, "read_budgets") else []
        disp = [p for p in ph if p["phase"] == "DISPATCH"]
        inflight = [s.get("inflight", 0) for s in F]
        cf = (d / "engine_cache_files.txt").read_text().split() if (d / "engine_cache_files.txt").exists() else []
        out[name] = {
            "n_fast_samples": len(F), "span_s": (F[-1]["t"] - F[0]["t"]) if F else None,
            "cpu_sys_pct_mean": statistics.mean([s.get("cpu_sys_pct") or 0 for s in F]) if F else None,
            "llm_cpu_pct_mean": statistics.mean([s.get("llm_cpu_pct") or 0 for s in F if "llm_cpu_pct" in s] or [0]),
            "gpu_util_mean": statistics.mean([s["gpu_device_util_pct"] or 0 for s in G]) if G else None,
            "gpu_util_inflight_mean": statistics.mean([s["gpu_device_util_pct"] or 0 for s in G if s.get("inflight")] or [0]) if G else None,
            "gpu_in_use_mb_max": max((s.get("gpu_in_use_mb") or 0 for s in G), default=None),
            "llm_footprint_mb_max": max((s.get("llm_footprint_mb") or 0 for s in F), default=None),
            "available_mb_min": min((s["available_mb"] for s in F), default=None),
            "available_mb_sd": statistics.pstdev([s["available_mb"] for s in F]) if len(F) > 1 else None,
            "pressure_max": max((s["pressure"] for s in F), default=None),
            "swap_used_mb_start_end": [F[0]["swap_used_mb"], F[-1]["swap_used_mb"]] if F else None,
            "thermal_states": sorted({s.get("thermal_state") for s in F if s.get("thermal_state") is not None}),
            "time_under_load_share": (sum(1 for v in inflight if v) / len(inflight)) if inflight else None,
            "disk_written_mb_system": _growth(F, "disk_written_mb"), "disk_read_mb_system": _growth(F, "disk_read_mb"),
            "llm_disk_written_mb": _growth(F, "llm_disk_written_mb", per_pid=True), "llm_disk_read_mb": _growth(F, "llm_disk_read_mb", per_pid=True),
            "sample_cost_ms_mean": statistics.mean([s["sample_cost_ms"] for s in F if s.get("sample_cost_ms") is not None] or [0]),
            "runtime_usage_lines": usage, "runtime_budget_lines": len(budgets),
            "model_b_store_mib_max": max((p.get("est_store_mib_after") or 0 for p in disp), default=None),
            "engine_cache_file": cf,
        }
    p = RES / "profiler" / "sessions.json"; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "runtime_usage_lines"} for k, v in out.items()}, indent=1, default=str))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "inventory":
        inventory()
    elif a[0] == "overhead":
        overhead(float(a[a.index("--s") + 1]) if "--s" in a else 600.0)
    elif a[0] == "sessions":
        sessions()
