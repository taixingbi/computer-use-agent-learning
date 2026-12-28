"""PB-C1 shared measurement helpers (user-level macOS APIs only; no root, no subprocess on the hot path).

headroom_mb uses the same definition as P4-D2..P4-D6 and R1/R2 (experiments/p4d2/sensors.py):
    headroom = total RAM - (wired + anonymous - purgeable + compressor occupied)
All values are MiB (2**20 bytes).
"""
from __future__ import annotations

import ctypes
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src"))
from adaptive_memory.runtime import resource_monitor as R  # noqa: E402

TOTAL_MB = R.TOTAL_MB


def memorystatus_level() -> int | None:
    """kern.memorystatus_level: the kernel's system-wide 'memory free' percentage (0-100), the quantity behind
    `memory_pressure`'s 'System-wide memory free percentage'. None if unreadable."""
    try:
        return int(R._sysctl_raw("kern.memorystatus_level", ctypes.c_int).value)
    except OSError:
        return None


def sample(pids: dict | None = None) -> dict:
    """One system sample, plus phys_footprint / resident size of the named processes ({name: pid})."""
    vm = R.vm_stats()
    sw = R.swap()
    used = vm["wired_mb"] + vm["anonymous_mb"] - vm["purgeable_mb"] + vm["compressed_mb"]
    d = {"t": time.time(), "mono": time.monotonic(), "pressure": R.pressure_level(), "mslevel": memorystatus_level(),
         "headroom_mb": TOTAL_MB - used, "available_mb": vm["available_mb"], "free_mb": vm["free_mb"],
         "wired_mb": vm["wired_mb"], "anon_mb": vm["anonymous_mb"], "file_mb": vm["file_backed_mb"],
         "purg_mb": vm["purgeable_mb"], "comp_mb": vm["compressed_mb"], "comp_stored_mb": vm["compressed_stored_mb"],
         "swap_used_mb": sw["swap_used_mb"], "swap_total_mb": sw["swap_total_mb"],
         "pageins": vm["pageins"], "pageouts": vm["pageouts"], "swapins": vm["swapins"], "swapouts": vm["swapouts"],
         "compressions": vm["compressions"], "decompressions": vm["decompressions"]}
    for name, pid in (pids or {}).items():
        m = R.proc_mem(pid) if pid else None
        d[f"{name}_fp_mb"] = m["footprint_mb"] if m else None
        d[f"{name}_rss_mb"] = m["resident_mb"] if m else None
    return d


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
