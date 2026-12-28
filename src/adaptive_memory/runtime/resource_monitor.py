"""P3-R1: lightweight, timestamped resource monitoring on macOS without root and without subprocesses on the hot path.

Sources (all user-level APIs; nothing is estimated or invented):
  * host_statistics64(HOST_VM_INFO64)  page counts (free/active/inactive/speculative/wired/purgeable,
                                       compressor occupied/stored, file-backed/anonymous) and cumulative counters
                                       (pageins/outs, swapins/outs, compressions/decompressions)
  * sysctl kern.memorystatus_vm_pressure_level (1 normal, 2 warn, 4 critical) and vm.swapusage (xsw_usage)
  * proc_pid_rusage(RUSAGE_INFO_V6)    per-process phys_footprint (includes Metal/IOAccelerator memory, which is
                                       where MLX keeps weights and KV), resident size, lifetime max footprint,
                                       disk bytes read/written
  * psutil                             system and per-process CPU %
  * pmset (low rate, subprocess)       power source, battery %, Low Power Mode
Not measured (no user-level API; never filled in): GPU utilisation, GPU memory as a separate quantity, temperature,
power draw. KV-cache bytes are not reported separately from the process footprint.

Correction to the P0 note in monitor.py: per-process Metal memory IS attributable without root via phys_footprint
(`footprint -p` shows it under "IOAccelerator (graphics)"). It is still not split into weights vs KV vs buffer cache.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import psutil

from adaptive_memory.runtime import monitor as mon

MiB = 2**20
_libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
_libproc = ctypes.CDLL(ctypes.util.find_library("proc"))


# ---------------------------------------------------------------- system VM statistics
class _VMStat64(ctypes.Structure):
    _fields_ = [("free_count", ctypes.c_uint32), ("active_count", ctypes.c_uint32),
                ("inactive_count", ctypes.c_uint32), ("wire_count", ctypes.c_uint32),
                ("zero_fill_count", ctypes.c_uint64), ("reactivations", ctypes.c_uint64),
                ("pageins", ctypes.c_uint64), ("pageouts", ctypes.c_uint64), ("faults", ctypes.c_uint64),
                ("cow_faults", ctypes.c_uint64), ("lookups", ctypes.c_uint64), ("hits", ctypes.c_uint64),
                ("purges", ctypes.c_uint64), ("purgeable_count", ctypes.c_uint32),
                ("speculative_count", ctypes.c_uint32), ("decompressions", ctypes.c_uint64),
                ("compressions", ctypes.c_uint64), ("swapins", ctypes.c_uint64), ("swapouts", ctypes.c_uint64),
                ("compressor_page_count", ctypes.c_uint32), ("throttled_count", ctypes.c_uint32),
                ("external_page_count", ctypes.c_uint32), ("internal_page_count", ctypes.c_uint32),
                ("total_uncompressed_pages_in_compressor", ctypes.c_uint64)]


_libc.mach_host_self.restype = ctypes.c_uint32
_HOST = _libc.mach_host_self()
_HOST_VM_INFO64 = 4


def _sysctl_raw(name: str, ctype):
    v = ctype()
    n = ctypes.c_size_t(ctypes.sizeof(v))
    if _libc.sysctlbyname(name.encode(), ctypes.byref(v), ctypes.byref(n), None, ctypes.c_size_t(0)) != 0:
        raise OSError(f"sysctlbyname {name} failed")
    return v


PAGE = _sysctl_raw("hw.pagesize", ctypes.c_int64).value
TOTAL_MB = _sysctl_raw("hw.memsize", ctypes.c_uint64).value / MiB


def vm_stats() -> dict:
    s = _VMStat64()
    cnt = ctypes.c_uint32(ctypes.sizeof(s) // 4)
    if _libc.host_statistics64(_HOST, _HOST_VM_INFO64, ctypes.byref(s), ctypes.byref(cnt)) != 0:
        raise OSError("host_statistics64 failed")
    pg = PAGE / MiB
    d = {"free_mb": s.free_count * pg, "active_mb": s.active_count * pg, "inactive_mb": s.inactive_count * pg,
         "speculative_mb": s.speculative_count * pg, "wired_mb": s.wire_count * pg,
         "purgeable_mb": s.purgeable_count * pg, "compressed_mb": s.compressor_page_count * pg,
         "compressed_stored_mb": s.total_uncompressed_pages_in_compressor * pg,
         "file_backed_mb": s.external_page_count * pg, "anonymous_mb": s.internal_page_count * pg,
         "pageins": s.pageins, "pageouts": s.pageouts, "swapins": s.swapins, "swapouts": s.swapouts,
         "compressions": s.compressions, "decompressions": s.decompressions}
    # psutil's definition on macOS (inactive + free), kept so values compare with the existing SafetyGuard
    d["available_mb"] = d["inactive_mb"] + d["free_mb"]
    return d


class _XswUsage(ctypes.Structure):
    _fields_ = [("total", ctypes.c_uint64), ("avail", ctypes.c_uint64), ("used", ctypes.c_uint64),
                ("pagesize", ctypes.c_uint32), ("encrypted", ctypes.c_bool)]


def swap() -> dict:
    x = _sysctl_raw("vm.swapusage", _XswUsage)
    return {"swap_total_mb": x.total / MiB, "swap_used_mb": x.used / MiB}


def pressure_level() -> int:
    return int(_sysctl_raw("kern.memorystatus_vm_pressure_level", ctypes.c_int).value)


# ---------------------------------------------------------------- per-process
class _RUsageV6(ctypes.Structure):
    _fields_ = [("ri_uuid", ctypes.c_uint8 * 16)] + [(n, ctypes.c_uint64) for n in (
        "ri_user_time ri_system_time ri_pkg_idle_wkups ri_interrupt_wkups ri_pageins ri_wired_size "
        "ri_resident_size ri_phys_footprint ri_proc_start_abstime ri_proc_exit_abstime ri_child_user_time "
        "ri_child_system_time ri_child_pkg_idle_wkups ri_child_interrupt_wkups ri_child_pageins "
        "ri_child_elapsed_abstime ri_diskio_bytesread ri_diskio_byteswritten ri_cpu_time_qos_default "
        "ri_cpu_time_qos_maintenance ri_cpu_time_qos_background ri_cpu_time_qos_utility ri_cpu_time_qos_legacy "
        "ri_cpu_time_qos_user_initiated ri_cpu_time_qos_user_interactive ri_billed_system_time "
        "ri_serviced_system_time ri_logical_writes ri_lifetime_max_phys_footprint ri_instructions ri_cycles "
        "ri_billed_energy ri_serviced_energy ri_interval_max_phys_footprint ri_runnable_time ri_flags "
        "ri_user_ptime ri_system_ptime ri_pinstructions ri_pcycles ri_energy_nj ri_penergy_nj "
        "ri_secure_time_in_system ri_secure_ptime_in_system ri_neural_footprint "
        "ri_lifetime_max_neural_footprint ri_interval_max_neural_footprint").split()]


def proc_mem(pid: int | None) -> dict | None:
    """phys_footprint / resident / lifetime-max footprint (MiB) and cumulative disk I/O (MiB) of one process."""
    if not pid:
        return None
    buf = ctypes.create_string_buffer(4096)          # padded: newer kernels may write a larger rusage struct
    if _libproc.proc_pid_rusage(int(pid), 6, buf) != 0:
        return None
    r = _RUsageV6.from_buffer(buf)
    return {"footprint_mb": r.ri_phys_footprint / MiB, "resident_mb": r.ri_resident_size / MiB,
            "lifetime_max_footprint_mb": r.ri_lifetime_max_phys_footprint / MiB,
            "disk_read_mb": r.ri_diskio_bytesread / MiB, "disk_written_mb": r.ri_diskio_byteswritten / MiB}


def find_llm_pid(min_footprint_mb: float = 1500) -> int | None:
    """The LM Studio worker hosting the loaded model: the LM Studio-owned process with the largest footprint
    (on this version a bundled `node` under ~/.lmstudio/.internal). None when no model is loaded."""
    best, best_fp = None, 0.0
    for p in psutil.process_iter(["pid", "exe", "name"]):
        try:
            blob = (p.info.get("exe") or "") + " " + (p.info.get("name") or "")
            if ".lmstudio" not in blob and "LM Studio" not in blob:
                continue
            m = proc_mem(p.info["pid"])
            if m and m["footprint_mb"] > best_fp:
                best, best_fp = p.info["pid"], m["footprint_mb"]
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return best if best_fp >= min_footprint_mb else None


# ---------------------------------------------------------------- sampler
@dataclass
class ResourceSampler:
    """Background sampler. Writes one JSON line per sample (if `path` is given) and keeps samples in memory.

    External state is passed in through `state` (dict, written by the experiment thread): e.g. the number of
    in-flight requests and the allocator's reported held MiB. Power is sampled every `power_every_s` (subprocess)."""
    interval_s: float = 0.5
    path: Path | None = None
    llm_pid: int | None = None
    alloc_pid: int | None = None
    power_every_s: float = 15.0
    state: dict = field(default_factory=lambda: {"inflight": 0, "alloc_held_mb": 0.0, "phase": None})
    samples: list = field(default_factory=list)
    keep_in_memory: bool = True
    _stop: threading.Event = field(default_factory=threading.Event)
    _thread: threading.Thread | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)
    overhead: dict = field(default_factory=lambda: {"n": 0, "wall_s": 0.0, "thread_cpu_s": 0.0, "max_wall_s": 0.0})

    def start(self):
        self._fh = open(self.path, "a") if self.path else None
        self._llm_proc = psutil.Process(self.llm_pid) if self.llm_pid else None
        if self._llm_proc:
            self._llm_proc.cpu_percent(None)
        psutil.cpu_percent(None)
        self._power, self._t_power = mon.power_record(), time.time()
        self._thread = threading.Thread(target=self._run, daemon=True, name="resource-sampler")
        self._thread.start()
        return self

    def set_alloc_pid(self, pid):
        with self._lock:
            self.alloc_pid = pid

    def sample(self) -> dict:
        t = time.time()
        d = {"t": t, "pressure": pressure_level(), **vm_stats(), **swap(), "cpu_sys_pct": psutil.cpu_percent(None)}
        lm = proc_mem(self.llm_pid)
        if lm:
            d.update({f"llm_{k}": v for k, v in lm.items()})
            try:
                d["llm_cpu_pct"] = self._llm_proc.cpu_percent(None) if self._llm_proc else None
            except psutil.NoSuchProcess:
                d["llm_cpu_pct"] = None
        with self._lock:
            ap = self.alloc_pid
        am = proc_mem(ap)
        if am:
            d["alloc_footprint_mb"], d["alloc_resident_mb"] = am["footprint_mb"], am["resident_mb"]
        d.update({k: v for k, v in self.state.items()})
        if t - self._t_power >= self.power_every_s:
            self._power, self._t_power = mon.power_record(), t
        d.update(self._power)
        return d

    def _run(self):
        t_cpu0 = time.thread_time()
        while not self._stop.is_set():
            t0 = time.perf_counter()
            try:
                d = self.sample()
                d["sample_cost_ms"] = (time.perf_counter() - t0) * 1e3
                if self.keep_in_memory:
                    self.samples.append(d)
                if self._fh:
                    self._fh.write(json.dumps(d) + "\n")
            except Exception as e:  # monitoring must never kill the experiment; the gap is visible in the log
                if self._fh:
                    self._fh.write(json.dumps({"t": time.time(), "sampler_error": repr(e)[:200]}) + "\n")
            dt = time.perf_counter() - t0
            o = self.overhead
            o["n"] += 1; o["wall_s"] += dt; o["max_wall_s"] = max(o["max_wall_s"], dt)
            o["thread_cpu_s"] = time.thread_time() - t_cpu0
            self._stop.wait(max(0.0, self.interval_s - dt))

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        if self._fh:
            self._fh.flush(); self._fh.close()
        return self.overhead

    def window(self, t0: float, t1: float) -> dict:
        """Summary of samples with t in [t0, t1] (used per request)."""
        s = [x for x in self.samples if t0 <= x.get("t", 0) <= t1 and "pressure" in x]
        if not s:
            return {"n": 0}
        def mx(k):
            v = [x[k] for x in s if x.get(k) is not None]
            return max(v) if v else None
        def mn(k):
            v = [x[k] for x in s if x.get(k) is not None]
            return min(v) if v else None
        first, last = s[0], s[-1]
        return {"n": len(s), "pressure_max": mx("pressure"), "available_mb_min": mn("available_mb"),
                "free_mb_min": mn("free_mb"), "compressed_mb_max": mx("compressed_mb"),
                "swap_used_mb_max": mx("swap_used_mb"), "llm_footprint_mb_max": mx("llm_footprint_mb"),
                "llm_resident_mb_min": mn("llm_resident_mb"), "alloc_held_mb_max": mx("alloc_held_mb"),
                "swapins_d": last["swapins"] - first["swapins"], "swapouts_d": last["swapouts"] - first["swapouts"],
                "pageins_d": last["pageins"] - first["pageins"],
                "decompressions_d": last["decompressions"] - first["decompressions"],
                "llm_disk_read_mb_d": ((last.get("llm_disk_read_mb") or 0) - (first.get("llm_disk_read_mb") or 0)),
                "cpu_sys_pct_mean": sum(x["cpu_sys_pct"] for x in s) / len(s)}


def snapshot(llm_pid: int | None = None) -> dict:
    """One-off reading (no thread)."""
    d = {"t": time.time(), "pressure": pressure_level(), **vm_stats(), **swap()}
    lm = proc_mem(llm_pid)
    if lm:
        d.update({f"llm_{k}": v for k, v in lm.items()})
    return d
