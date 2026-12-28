"""P4-A: resource observability across the whole Personal LLM pipeline (system, component and request level).

Builds on the validated P3-R sampler (`resource_monitor.ResourceSampler`: host VM statistics, swap, pressure level,
per-process phys_footprint via proc_pid_rusage, CPU, power) and adds, still without root:

  * component attribution by process: LM Studio's LLM worker (`llmworker.js`), its embedding worker
    (`embeddingworker.js`), the LM Studio app and helpers, the experiment process itself (short-term memory, the
    SQLite LTM and the FAISS document store live here), the controlled background allocator, and every other
    readable user process ("background applications");
  * system-wide GPU utilisation and GPU driver memory from the AGX accelerator's IORegistry `PerformanceStatistics`
    (undocumented counters, readable without root; NOT attributable to a process);
  * the OS thermal state (NSProcessInfo.thermalState: 0 nominal, 1 fair, 2 serious, 3 critical);
  * system disk I/O (IOKit block-storage counters via psutil);
  * the LM Studio prompt-cache disk store as the server logs it (used MiB, cap, records, lifetime evicted MiB).

Every metric carries a provenance class in METRICS: "measured" (read directly from an OS or runtime interface),
"inferred" (derived from measured values by a stated rule) or "unavailable" (no user-level interface; never filled
in). Values of different interfaces are never added together: in particular the LLM worker's phys_footprint already
includes its Metal (IOAccelerator) allocations, and the GPU driver's "in use system memory" counts the same physical
pages again, so the two must not be summed.

GPU counters are read in-process through IOKit (the `ioreg` subprocess is a fallback: at 1 Hz its child processes cost
~5% of a core in the smoke run). The all-process scan and the LM Studio pid refresh run on their own thread every
`scan_every_s` so the fast sampler keeps its period; each fast sample carries the age of the scan it was merged with.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import psutil

from adaptive_memory.runtime import resource_monitor as R

MiB = 2**20

# ------------------------------------------------------------------ metric registry
M, I, U = "measured", "inferred", "unavailable"
METRICS: dict[str, dict] = {
    # system
    "available_mb": {"class": M, "src": "host_statistics64 (inactive + free pages)", "note": "psutil's macOS definition; kept for comparability with P3"},
    "free_mb": {"class": M, "src": "host_statistics64"},
    "wired_mb": {"class": M, "src": "host_statistics64"},
    "compressed_mb": {"class": M, "src": "host_statistics64 compressor_page_count"},
    "pressure": {"class": M, "src": "sysctl kern.memorystatus_vm_pressure_level", "note": "1 normal, 2 warn, 4 critical"},
    "swap_used_mb": {"class": M, "src": "sysctl vm.swapusage"},
    "swap_growth_mb": {"class": I, "src": "swap_used_mb minus its value at sampler start"},
    "pageins/pageouts/swapins/swapouts": {"class": M, "src": "host_statistics64 cumulative counters"},
    "cpu_sys_pct": {"class": M, "src": "psutil.cpu_percent (all cores, 0-100)"},
    "disk_read_mb/disk_written_mb": {"class": M, "src": "psutil.disk_io_counters (IOKit block storage, cumulative)"},
    "thermal_state": {"class": M, "src": "NSProcessInfo.thermalState", "note": "coarse OS state, not a temperature"},
    "display_asleep": {"class": M, "src": "CoreGraphics CGDisplayIsAsleep(main display)", "note": "added after P4-A"},
    "gpu_device_util_pct": {"class": M, "src": "IORegistry AGXAccelerator PerformanceStatistics 'Device Utilization %'",
                            "note": "undocumented, system-wide (includes WindowServer, browsers); not per process"},
    "gpu_in_use_mb": {"class": M, "src": "IORegistry PerformanceStatistics 'In use system memory'",
                      "note": "GPU driver view of unified memory; overlaps process footprints, never summed with them"},
    # component (per process)
    "<comp>_footprint_mb": {"class": M, "src": "proc_pid_rusage ri_phys_footprint", "note": "includes Metal allocations; comps: llm, emb, app, self, alloc"},
    "<comp>_resident_mb": {"class": M, "src": "proc_pid_rusage ri_resident_size"},
    "<comp>_cpu_pct": {"class": M, "src": "psutil Process.cpu_percent (100 = one core)"},
    "llm_disk_read_mb": {"class": M, "src": "proc_pid_rusage ri_diskio_bytesread", "note": "weights paged in from the SSD"},
    "bg_footprint_mb": {"class": M, "src": "sum of phys_footprint over readable user processes outside the tracked set",
                        "note": "root-owned processes are not readable without root and are excluded"},
    "bg_top": {"class": M, "src": "the 5 largest background processes by footprint (names only)"},
    # KV cache / prompt cache
    "rt_cached_tokens": {"class": M, "src": "LM Studio server log 'Prompt cache restore' line, aligned per request", "note": "runtime-reported"},
    "pred_reusable_prefix": {"class": I, "src": "common token prefix with the previous request (exact computation)"},
    "cache_disk_used_mib/records/lifetime_evicted_mib": {"class": M, "src": "server log 'VLM prompt cache disk usage' line"},
    "kv_cache_bytes": {"class": U, "note": "KV memory is inside the LLM worker footprint; LM Studio exposes no split"},
    "kv_eviction_in_ram": {"class": U, "note": "only the disk store's lifetime_evicted_mib is reported; RAM eviction is inferred from cached-token shortfalls"},
    "kv_eviction_inferred": {"class": I, "src": "rt_cached_tokens < pred_reusable_prefix - 1 for a request that repeats a prefix"},
    # in-process components
    "stm_tokens": {"class": M, "src": "tokenizer count of the recent-conversation section"},
    "ltm_db_bytes": {"class": M, "src": "SQLite file size"},
    "faiss_vectors_bytes": {"class": I, "src": "n_vectors x dim x 4 (IndexFlat stores float32)"},
    "component_open_delta_mb": {"class": M, "src": "experiment-process footprint after minus before opening the component"},
    # request
    "ttft_probe_s": {"class": M, "src": "E2E of a non-streamed max_tokens=1 request (P2-F rule; no stream holdback)"},
    "ttft_stream_s": {"class": M, "src": "first streamed content chunk", "note": "includes the output-dependent server holdback (P2-C section 5); relative use only"},
    "e2e_s / tpot_s": {"class": M, "src": "client clock; TPOT = (E2E - streamed TTFT) / (completion tokens - 1)"},
    # not available
    "gpu_power/energy/temperature": {"class": U, "note": "powermetrics requires root; not reported"},
    "gpu_memory_per_process": {"class": U, "note": "the driver total is system-wide; per-process Metal memory is only visible inside phys_footprint"},
}


# ------------------------------------------------------------------ GPU (IORegistry)
_IOREG_KEYS = {"Device Utilization %": "gpu_device_util_pct", "Renderer Utilization %": "gpu_renderer_util_pct",
               "Tiler Utilization %": "gpu_tiler_util_pct", "In use system memory": "gpu_in_use_mb",
               "Alloc system memory": "gpu_alloc_mb"}
_PS_RE = re.compile(r'"PerformanceStatistics" = \{([^}]*)\}')
_KV_RE = re.compile(r'"([^"]+)"=(\d+)')


def parse_ioreg(text: str) -> dict:
    """GPU statistics from `ioreg -r -d 1 -c IOAccelerator -w0` output. Bytes are converted to MiB. Returns {} when
    the block is absent (e.g. a GPU without the AGX driver)."""
    m = _PS_RE.search(text or "")
    if not m:
        return {}
    out = {}
    for k, v in _KV_RE.findall(m.group(1)):
        if k in _IOREG_KEYS:
            name = _IOREG_KEYS[k]
            out[name] = int(v) / MiB if name.endswith("_mb") else int(v)
    return out


class _IOKitGPU:
    """In-process reader of the accelerator's PerformanceStatistics (IOKit + CoreFoundation via ctypes): the same
    IORegistry property `ioreg` prints, without a subprocess (the smoke run measured ioreg's children at ~5% of a
    core at 1 Hz)."""
    _UTF8, _SINT64 = 0x08000100, 4

    def __init__(self):
        c = ctypes
        self.io = c.cdll.LoadLibrary("/System/Library/Frameworks/IOKit.framework/IOKit")
        self.cf = c.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        io, cf = self.io, self.cf
        io.IOServiceMatching.restype, io.IOServiceMatching.argtypes = c.c_void_p, [c.c_char_p]
        io.IOServiceGetMatchingServices.argtypes = [c.c_uint32, c.c_void_p, c.POINTER(c.c_uint32)]
        io.IOIteratorNext.restype, io.IOIteratorNext.argtypes = c.c_uint32, [c.c_uint32]
        io.IORegistryEntryCreateCFProperty.restype = c.c_void_p
        io.IORegistryEntryCreateCFProperty.argtypes = [c.c_uint32, c.c_void_p, c.c_void_p, c.c_uint32]
        io.IOObjectRelease.argtypes = [c.c_uint32]
        cf.CFStringCreateWithCString.restype = c.c_void_p
        cf.CFStringCreateWithCString.argtypes = [c.c_void_p, c.c_char_p, c.c_uint32]
        cf.CFDictionaryGetValue.restype, cf.CFDictionaryGetValue.argtypes = c.c_void_p, [c.c_void_p, c.c_void_p]
        cf.CFNumberGetValue.argtypes = [c.c_void_p, c.c_int, c.c_void_p]
        cf.CFRelease.argtypes = [c.c_void_p]
        self._s = lambda b: cf.CFStringCreateWithCString(None, b, self._UTF8)
        self.prop = self._s(b"PerformanceStatistics")
        self.keys = {k: self._s(k.encode()) for k in _IOREG_KEYS}
        it = c.c_uint32()
        if io.IOServiceGetMatchingServices(0, io.IOServiceMatching(b"IOAccelerator"), c.byref(it)) != 0:
            raise OSError("IOServiceGetMatchingServices failed")
        self.entries = []
        while (e := io.IOIteratorNext(it.value)):
            self.entries.append(e)
        io.IOObjectRelease(it.value)
        if not self.entries:
            raise OSError("no IOAccelerator service")

    def read(self) -> dict:
        for e in self.entries:
            d = self.io.IORegistryEntryCreateCFProperty(e, self.prop, None, 0)
            if not d:
                continue
            out = {}
            try:
                for k, cfk in self.keys.items():
                    v = self.cf.CFDictionaryGetValue(d, cfk)
                    if v:
                        x = ctypes.c_int64()
                        if self.cf.CFNumberGetValue(v, self._SINT64, ctypes.byref(x)):
                            name = _IOREG_KEYS[k]
                            out[name] = x.value / MiB if name.endswith("_mb") else int(x.value)
            finally:
                self.cf.CFRelease(d)
            if out:
                return out
        return {}


_iokit_gpu: _IOKitGPU | None | bool = None


def gpu_stats_iokit() -> dict:
    """{} if IOKit is unavailable (falls back to nothing; gpu_stats() then uses ioreg)."""
    global _iokit_gpu
    if _iokit_gpu is None:
        try:
            _iokit_gpu = _IOKitGPU()
        except (OSError, AttributeError):
            _iokit_gpu = False
    if not _iokit_gpu:
        return {}
    try:
        return _iokit_gpu.read()
    except (OSError, ValueError):
        return {}


def gpu_stats(timeout_s: float = 2.0, prefer_iokit: bool = True) -> dict:
    if prefer_iokit:
        d = gpu_stats_iokit()
        if d:
            return {**d, "gpu_src": "iokit"}
    return {**gpu_stats_ioreg(timeout_s), "gpu_src": "ioreg"}


def gpu_stats_ioreg(timeout_s: float = 2.0) -> dict:
    try:
        r = subprocess.run(["ioreg", "-r", "-d", "1", "-c", "IOAccelerator", "-w0"], capture_output=True, text=True,
                           timeout=timeout_s)
        return parse_ioreg(r.stdout)
    except (OSError, subprocess.SubprocessError):
        return {}


# ------------------------------------------------------------------ thermal state (Foundation, via the ObjC runtime)
_objc = None


def thermal_state() -> int | None:
    """NSProcessInfo.processInfo.thermalState (0 nominal .. 3 critical), or None if Foundation is unavailable."""
    global _objc
    try:
        if _objc is None:
            lib = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
            ctypes.cdll.LoadLibrary("/System/Library/Frameworks/Foundation.framework/Foundation")
            lib.objc_getClass.restype = ctypes.c_void_p
            lib.sel_registerName.restype = ctypes.c_void_p
            send_p = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", lib))
            send_l = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", lib))
            pinfo = send_p(lib.objc_getClass(b"NSProcessInfo"), lib.sel_registerName(b"processInfo"))
            _objc = (send_l, pinfo, lib.sel_registerName(b"thermalState"))
        send_l, pinfo, sel = _objc
        return int(send_l(pinfo, sel))
    except (OSError, AttributeError, TypeError):
        return None


# ------------------------------------------------------------------ display sleep (CoreGraphics)
_cg = None


def display_asleep() -> bool | None:
    """CGDisplayIsAsleep(main display); None if CoreGraphics is unavailable. Added after P4-A, where an inferred
    display sleep (idle GPU baseline 14% -> 0%) coincided with a latency change."""
    global _cg
    try:
        if _cg is None:
            _cg = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
            _cg.CGMainDisplayID.restype = ctypes.c_uint32
            _cg.CGDisplayIsAsleep.restype = ctypes.c_bool
            _cg.CGDisplayIsAsleep.argtypes = [ctypes.c_uint32]
        return bool(_cg.CGDisplayIsAsleep(_cg.CGMainDisplayID()))
    except (OSError, AttributeError):
        return None


# ------------------------------------------------------------------ disk I/O
def disk_io() -> dict:
    try:
        d = psutil.disk_io_counters()
        return {"disk_read_mb": d.read_bytes / MiB, "disk_written_mb": d.write_bytes / MiB}
    except (RuntimeError, AttributeError, OSError):
        return {}


# ------------------------------------------------------------------ process classification
def classify(name: str, exe: str, cmdline: list[str] | None) -> str | None:
    """'llm' | 'emb' | 'app' for LM Studio processes, None otherwise."""
    blob = f"{exe or ''} {name or ''}"
    if ".lmstudio" not in blob and "LM Studio" not in blob:
        return None
    cmd = " ".join(cmdline or [])
    if "llmworker" in cmd:
        return "llm"
    if "embeddingworker" in cmd:
        return "emb"
    return "app"


def lmstudio_pids() -> dict[str, list[int]]:
    out: dict[str, list[int]] = {"llm": [], "emb": [], "app": []}
    for p in psutil.process_iter(["pid", "name", "exe", "cmdline"]):
        try:
            c = classify(p.info.get("name"), p.info.get("exe"), p.info.get("cmdline"))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if c:
            out[c].append(p.info["pid"])
    return out


def background_scan(exclude: set[int], top_n: int = 5) -> dict:
    """Footprint of every readable process outside `exclude` (root-owned processes are unreadable without root)."""
    tot, n, top = 0.0, 0, []
    for pid in psutil.pids():
        if pid in exclude or pid == 0:
            continue
        m = R.proc_mem(pid)
        if not m:
            continue
        tot += m["footprint_mb"]
        n += 1
        top.append((m["footprint_mb"], pid))
    top.sort(reverse=True)
    names = []
    for fp, pid in top[:top_n]:
        try:
            names.append([psutil.Process(pid).name()[:40], round(fp, 1)])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            names.append(["?", round(fp, 1)])
    return {"bg_footprint_mb": tot, "bg_n_readable": n, "bg_top": names}


# ------------------------------------------------------------------ LM Studio prompt-cache disk store (server log)
_USAGE = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\]\[DEBUG\]\[cache_store\]\[INFO\]: VLM prompt cache disk usage: "
                    r"used_mib=([\d.]+) cap_mib=([\d.]+) lifetime_evicted_mib=([\d.]+) records=(\d+)")


def parse_cache_usage(lines) -> list[dict]:
    out = []
    for l in lines:
        m = _USAGE.match(l)
        if m:
            out.append({"log_ts": datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").timestamp(),
                        "used_mib": float(m.group(2)), "cap_mib": float(m.group(3)),
                        "lifetime_evicted_mib": float(m.group(4)), "records": int(m.group(5))})
    return out


def read_cache_usage(files: list[Path]) -> list[dict]:
    out = []
    for f in files:
        with open(f, errors="replace") as fh:
            out += parse_cache_usage(fh)
    return out


# ------------------------------------------------------------------ sampler
COMPS = ("llm", "emb", "app", "self", "alloc")


@dataclass
class ObservabilitySampler(R.ResourceSampler):
    """ResourceSampler plus component, GPU (in-process IOKit), thermal, disk and background metrics, all in the fast
    loop at `interval_s`; the process scan (pid refresh, background footprint) every `scan_every_s` on a second
    thread. Compatible with ResourceSampler.window()."""
    scan_every_s: float = 5.0          # LM Studio pid refresh + background-process scan (the costly probe)
    gpu: bool = True
    background: bool = True
    _slow: dict = field(default_factory=dict)
    _slow_t: float = 0.0
    _pids: dict = field(default_factory=dict)
    _procs: dict = field(default_factory=dict)
    slow_overhead: dict = field(default_factory=lambda: {"n": 0, "wall_s": 0.0, "thread_cpu_s": 0.0, "max_wall_s": 0.0,
                                                          "gpu_fail": 0})
    _slow_thread: threading.Thread | None = None

    def start(self):
        self._refresh_pids()
        self._swap0 = R.swap()["swap_used_mb"]
        super().start()
        self._slow_thread = threading.Thread(target=self._run_slow, daemon=True, name="resource-sampler-slow")
        self._slow_thread.start()
        return self

    def _refresh_pids(self):
        ls = lmstudio_pids()
        pids = {"self": os.getpid()}
        # the model worker hosting the loaded LLM (largest llm worker if several exist)
        for c in ("llm", "emb"):
            cand = [(R.proc_mem(p) or {}).get("footprint_mb", 0) for p in ls[c]]
            pids[c] = ls[c][cand.index(max(cand))] if ls[c] else None
        pids["app_all"] = ls["app"]
        with self._lock:
            if self.alloc_pid:
                pids["alloc"] = self.alloc_pid
            changed = {k: v for k, v in pids.items() if self._pids.get(k) != v}
            self._pids = pids
            self.llm_pid = pids["llm"]
        for k in changed:
            if k in ("llm", "emb", "self", "alloc") and pids.get(k):
                try:
                    pr = psutil.Process(pids[k])
                    pr.cpu_percent(None)
                    self._procs[k] = pr
                except psutil.NoSuchProcess:
                    self._procs.pop(k, None)
            elif k in ("llm", "emb"):
                self._procs.pop(k, None)
        if "llm" in changed:              # the parent sampler reads llm CPU through _llm_proc
            self._llm_proc = self._procs.get("llm")

    def set_alloc_pid(self, pid):
        super().set_alloc_pid(pid)
        with self._lock:
            self._pids["alloc"] = pid
        if pid:
            try:
                pr = psutil.Process(pid); pr.cpu_percent(None); self._procs["alloc"] = pr
            except psutil.NoSuchProcess:
                pass
        else:
            self._procs.pop("alloc", None)

    def _run_slow(self):
        """Every scan_every_s: LM Studio pid refresh and the background-process scan."""
        t_cpu0 = time.thread_time()
        while not self._stop.is_set():
            if getattr(self, "_paused", False):
                self._stop.wait(0.05)
                continue
            t0 = time.perf_counter()
            d = {}
            try:
                self._refresh_pids()
                if self.background:
                    with self._lock:
                        p = dict(self._pids)
                    excl = {x for k, x in p.items() if k != "app_all" and x} | set(p.get("app_all") or [])
                    d.update(background_scan(excl))
            except Exception as e:  # never kill the experiment
                d["slow_error"] = repr(e)[:200]
            with self._lock:
                self._slow, self._slow_t = d, time.time()
            dt = time.perf_counter() - t0
            o = self.slow_overhead
            o["n"] += 1; o["wall_s"] += dt; o["max_wall_s"] = max(o["max_wall_s"], dt)
            o["thread_cpu_s"] = time.thread_time() - t_cpu0
            self._stop.wait(max(0.0, self.scan_every_s - dt))

    # -- pause switch (monitoring-overhead A/B): both loops idle while paused
    def pause(self):
        self._paused = True

    def resume(self):
        self._paused = False

    def _run(self):
        import json as _json
        t_cpu0 = time.thread_time()
        while not self._stop.is_set():
            if getattr(self, "_paused", False):
                self._stop.wait(0.05)
                continue
            t0 = time.perf_counter()
            try:
                d = self.sample()
                d["sample_cost_ms"] = (time.perf_counter() - t0) * 1e3
                if self.keep_in_memory:
                    self.samples.append(d)
                if self._fh:
                    self._fh.write(_json.dumps(d) + "\n")
            except Exception as e:  # monitoring must never kill the experiment; the gap is visible in the log
                if self._fh:
                    self._fh.write(_json.dumps({"t": time.time(), "sampler_error": repr(e)[:200]}) + "\n")
                self.overhead["errors"] = self.overhead.get("errors", 0) + 1
            dt = time.perf_counter() - t0
            o = self.overhead
            o["n"] += 1; o["wall_s"] += dt; o["max_wall_s"] = max(o["max_wall_s"], dt)
            o["thread_cpu_s"] = time.thread_time() - t_cpu0
            self._stop.wait(max(0.0, self.interval_s - dt))

    def sample(self) -> dict:
        d = super().sample()                     # system + llm_* (+ alloc) + state + power
        d["swap_growth_mb"] = d["swap_used_mb"] - self._swap0
        d.update(disk_io())
        if self.gpu:
            g = gpu_stats()
            if not g.get("gpu_device_util_pct") and "gpu_alloc_mb" not in g:
                self.slow_overhead["gpu_fail"] += 1
            d.update(g)
        d["thermal_state"] = thermal_state()
        d["display_asleep"] = display_asleep()
        with self._lock:
            pids = dict(self._pids)
            slow, slow_t = dict(self._slow), self._slow_t
        for c in ("emb", "self"):
            m = R.proc_mem(pids.get(c))
            if m:
                d[f"{c}_footprint_mb"], d[f"{c}_resident_mb"] = m["footprint_mb"], m["resident_mb"]
        app = [R.proc_mem(p) for p in pids.get("app_all") or []]
        app = [m for m in app if m]
        if app:
            d["app_footprint_mb"] = sum(m["footprint_mb"] for m in app)
        for c in ("emb", "self", "alloc"):
            pr = self._procs.get(c)
            if pr:
                try:
                    d[f"{c}_cpu_pct"] = pr.cpu_percent(None)
                except psutil.NoSuchProcess:
                    d[f"{c}_cpu_pct"] = None
        d["llm_pid"], d["emb_pid"] = pids.get("llm"), pids.get("emb")
        if slow:
            d.update({k: v for k, v in slow.items()})
            d["slow_age_s"] = d["t"] - slow_t
        return d

    def stop(self):
        o = super().stop()
        if self._slow_thread:
            self._slow_thread.join(timeout=5)
        return {"fast": o, "slow": self.slow_overhead}

    # -- per-request summaries
    def window3(self, t0: float, t1: float, pre_s: float = 1.0, post_s: float = 1.0) -> dict:
        """Memory state before ([t0-pre_s, t0)), during ([t0, t1]) and after ((t1, t1+post_s]) a request."""
        def summ(a, b):
            s = [x for x in self.samples if a <= x.get("t", 0) <= b and "pressure" in x]
            if not s:
                return {"n": 0}
            def agg(k, f):
                v = [x[k] for x in s if x.get(k) is not None]
                return f(v) if v else None
            mean = lambda v: sum(v) / len(v)
            return {"n": len(s), "available_mb_min": agg("available_mb", min), "available_mb_mean": agg("available_mb", mean),
                    "pressure_max": agg("pressure", max), "compressed_mb_max": agg("compressed_mb", max),
                    "swap_used_mb_max": agg("swap_used_mb", max),
                    "llm_footprint_mb_max": agg("llm_footprint_mb", max), "llm_resident_mb_min": agg("llm_resident_mb", min),
                    "emb_footprint_mb_max": agg("emb_footprint_mb", max), "self_footprint_mb_max": agg("self_footprint_mb", max),
                    "alloc_held_mb_max": agg("alloc_held_mb", max), "gpu_util_mean": agg("gpu_device_util_pct", mean),
                    "gpu_util_max": agg("gpu_device_util_pct", max), "cpu_sys_pct_mean": agg("cpu_sys_pct", mean),
                    "llm_cpu_pct_mean": agg("llm_cpu_pct", mean), "thermal_max": agg("thermal_state", max)}
        return {"before": summ(t0 - pre_s, t0 - 1e-6), "during": summ(t0, t1), "after": summ(t1 + 1e-6, t1 + post_s),
                **{"during_" + k: v for k, v in self.window(t0, t1).items() if k.endswith("_d")}}


def component_snapshot() -> dict:
    """One-off component reading (no thread): footprints of the LM Studio workers, the app and this process."""
    ls = lmstudio_pids()
    out = {}
    for c in ("llm", "emb"):
        ms = [R.proc_mem(p) for p in ls[c]]
        ms = [m for m in ms if m]
        out[f"{c}_footprint_mb"] = max((m["footprint_mb"] for m in ms), default=None)
        out[f"{c}_n"] = len(ms)
    out["app_footprint_mb"] = sum((R.proc_mem(p) or {}).get("footprint_mb", 0) for p in ls["app"])
    out["self_footprint_mb"] = (R.proc_mem(os.getpid()) or {}).get("footprint_mb")
    return out
