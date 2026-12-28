"""P4-D4 shared pieces (docs/P4D4_PROTOCOL.md): fixed MLX allocator-cache limits.

Reuses P4-D3 (experiments/p4d3/common.py: sensors, MemStore, fingerprints, clear) and adds
  * Tracker: a 50 Hz thread reading MLX cache / active memory (cheap, mutex-guarded getters) so transient overshoots
    above a configured limit are seen between 4 Hz system samples; plus 4 Hz system samples for headroom and footprint;
  * set_limit(): the only place a cache limit is changed (always at a safe point; returns the previous value);
  * KV export / restore into a MemStore session (P4-C1 safetensors format, checksum = P4-D2 integer fingerprint);
  * a weights fingerprint in 32 MB slices (never whole-array copies).

Installed semantics (MLX 0.32.5, include/mlx/memory.h + backend/metal/allocator.h, upstream allocator.cpp at tag
v0.32.5; see reports/P4D4_initial_audit.md):
  free(buf):   recycled into the cache iff cache_size < max_pool_size (the cache limit), else released;
  malloc(n):   after taking a buffer, if cache_size > max_pool_size -> release LRU cached buffers down to the limit;
               on a cache miss, if active + cache + n >= gc_limit (0.95 x recommended working set) -> release too;
  set_cache_limit(L): swaps max_pool_size under the allocator mutex; trims nothing by itself.
So the limit bounds the cache only up to one freed buffer, until the next allocation.
"""
from __future__ import annotations

import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4d3"))
import common as C3  # noqa: E402  (P4-D3; puts p4d2 / p4c1 / p4d1 / src on sys.path)

S = C3.S
RM = C3.RM
MiB = C3.MiB
sample3 = C3.sample3
MemStore = C3.MemStore
fingerprint = C3.fingerprint
weights_fingerprint = C3.weights_fingerprint
clear = C3.clear
GpuSampler = C3.GpuSampler
Sampler3 = C3.Sampler3

DEFAULT = "default"


def limit_bytes(cfg, default_bytes):
    """Config name -> bytes. 'default' is the installed default (= MLX's memory limit)."""
    if cfg == DEFAULT:
        return int(default_bytes)
    assert cfg.startswith("C"), cfg
    return int(cfg[1:]) * MiB


def set_limit(mx, nbytes):
    """Set the cache limit at a safe point (serving thread, no pending lazy graph). Returns the previous limit."""
    mx.synchronize()
    return mx.set_cache_limit(int(nbytes))


class Tracker(threading.Thread):
    """50 Hz MLX cache / active reads with running maxima per stage tag. Not a policy: observation only."""

    def __init__(self, mx, period=0.02):
        super().__init__(daemon=True)
        self.mx, self.period = mx, period
        self.tag, self.max = None, {}
        self.n = 0
        self._halt = threading.Event()
        self.lock = threading.Lock()

    def set_tag(self, tag):
        with self.lock:
            self.tag = tag
            if tag is not None:
                self.max.setdefault(tag, {"cache_max_mb": 0.0, "active_max_mb": 0.0, "n": 0, "over": {}})

    def run(self):
        while not self._halt.is_set():
            c = self.mx.get_cache_memory() / MiB
            a = self.mx.get_active_memory() / MiB
            with self.lock:
                if self.tag is not None:
                    m = self.max[self.tag]
                    m["n"] += 1
                    if c > m["cache_max_mb"]:
                        m["cache_max_mb"] = c
                    if a > m["active_max_mb"]:
                        m["active_max_mb"] = a
            self.n += 1
            self._halt.wait(self.period)

    def stats(self, tag):
        with self.lock:
            return dict(self.max.get(tag, {}))

    def stop(self):
        self._halt.set(); self.join(5)


def kv_export(st, sid, path):
    import offload_cost as OC
    r = OC.export(st.s[sid]["cache"], path)
    r["fp"] = fingerprint(st.mx, st.s[sid]["cache"], lambda c: c.state)
    return r


def kv_restore(st, sid, path, tokens):
    """Restore an exported KV state into session sid (replacing any cache), with its token history. The last
    logits are not stored, so the caller continues with extend() (a new turn) before decoding."""
    import offload_cost as OC
    cache, dt = OC.restore(path)
    x = st.s.setdefault(sid, {"cache": None, "tokens": [], "last": None, "bytes": 0})
    x["cache"], x["tokens"], x["last"] = cache, list(tokens), None
    x["bytes"] = st.nbytes(cache)
    return {"restore_s": dt, "fp": fingerprint(st.mx, cache, lambda c: c.state)}


def headroom_mb():
    return S.sample(None)["headroom_mb"]


class ThermalSampler(threading.Thread):
    """OS thermal pressure level (com.apple.system.thermalpressurelevel via notifyutil, user-level; 0 = nominal) every
    period seconds. Amendment 1: Phase B showed service time rising with session time; this is the only thermal
    signal available without root (temperatures and power need powermetrics)."""

    def __init__(self, period=5.0):
        super().__init__(daemon=True)
        self.period, self.rows = period, []
        self._halt = threading.Event()

    def run(self):
        import subprocess
        while not self._halt.is_set():
            try:
                out = subprocess.run(["notifyutil", "-g", "com.apple.system.thermalpressurelevel"], capture_output=True,
                                     text=True, timeout=3).stdout.split()
                self.rows.append((time.time(), int(out[-1])))
            except Exception:  # noqa: BLE001
                self.rows.append((time.time(), None))
            self._halt.wait(self.period)

    def stop(self):
        self._halt.set(); self.join(5)
