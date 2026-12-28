"""P4-D3 shared pieces (docs/P4D3_PROTOCOL.md): sensors with MLX allocator counters, an in-memory KV store whose
eviction does NOT clear the allocator cache, the allocator-clearing action, and fingerprints.

Reuses the P4-D2 sensors (experiments/p4d2/sensors.py) and adds per-sample: MLX active / cache / peak bytes, and the
process resident size (resident excludes compressed pages; phys_footprint includes them), so OS-side compression of
our idle allocator cache is visible as resident falling while footprint stays.

Synthetic token content only. No state files are written by MemStore.
"""
from __future__ import annotations

import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4d2"))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4c1"))
import sensors as S  # noqa: E402  (P4-D2; also puts src/ and p4d1 on sys.path)

MiB = S.MiB
RM = S.RM


def sample3(mx=None):
    s = S.sample(mx)
    p = RM.proc_mem(os.getpid()) or {}
    s["rss_mb"] = p.get("resident_mb")
    if mx is not None:
        s["mx_peak_mb"] = mx.get_peak_memory() / MiB
    return s


class Sampler3(S.Sampler):
    """P4-D2 Sampler with sample3()."""

    def run(self):
        nxt = time.perf_counter()
        while not self._halt.is_set():
            s = sample3(self.mx)
            s.update(self.tags)
            s["late_s"] = time.perf_counter() - nxt
            self.rows.append(s)
            for f in list(self.listeners):
                f(s)
            nxt += self.period
            d = nxt - time.perf_counter()
            if d < 0:
                nxt = time.perf_counter(); d = 0
            self._halt.wait(d)


def clear(mx):
    """The P4-D3 reaction: release MLX's unused allocator cache at a safe point. The caller guarantees no lazy graph
    is pending in this thread; mx.synchronize() waits for any submitted GPU work first. Returns a record."""
    c0 = mx.get_cache_memory(); a0 = mx.get_active_memory()
    f0 = (RM.proc_mem(os.getpid()) or {}).get("footprint_mb")
    t0 = time.perf_counter()
    mx.synchronize()
    mx.clear_cache()
    dt = time.perf_counter() - t0
    f1 = (RM.proc_mem(os.getpid()) or {}).get("footprint_mb")
    return {"t": time.time(), "cache_before_mb": c0 / MiB, "cache_after_mb": mx.get_cache_memory() / MiB,
            "active_before_mb": a0 / MiB, "active_after_mb": mx.get_active_memory() / MiB,
            "fp_before_mb": f0, "fp_after_mb": f1, "clear_s": dt}


def fingerprint(mx, cache, state_fn):
    """Order-invariant integer fingerprint of every K/V buffer (P4-D2 oracle): sum of raw 16-bit words."""
    out = []
    for c in cache:
        k, v = state_fn(c)
        if k is None:
            out.append(None); continue
        out.append((mx.view(k, mx.uint16).astype(mx.uint32).sum().item(),
                    mx.view(v, mx.uint16).astype(mx.uint32).sum().item()))
    return out


def weights_fingerprint(mx, model, slice_bytes=32 * MiB):
    """Integer fingerprint of every parameter array: raw bytes viewed as uint8 and summed in uint32, in slices of at
    most slice_bytes so the temporaries stay small (the P4-D3 audit's first version cast whole arrays at once and
    put 7.5 GB into the allocator cache)."""
    from mlx.utils import tree_flatten
    tot = 0
    for _, p in tree_flatten(model.parameters()):
        b = mx.view(p.reshape(-1), mx.uint8)
        for i in range(0, b.size, slice_bytes):
            tot += int(b[i:i + slice_bytes].astype(mx.uint32).sum().item())
    return tot


class GpuSampler(threading.Thread):
    """1 Hz OS-reported GPU utilisation (IOKit AGXAccelerator PerformanceStatistics, user-level, via ioreg).
    Its own thread, so the 4 Hz memory sampler never waits on a subprocess."""

    def __init__(self, period=1.0):
        super().__init__(daemon=True)
        self.period, self.rows = period, []
        self._halt = threading.Event()

    def run(self):
        import re
        import subprocess
        while not self._halt.is_set():
            try:
                out = subprocess.run(["ioreg", "-r", "-c", "AGXAccelerator", "-d", "1"], capture_output=True,
                                     text=True, timeout=3).stdout
                m = re.search(r'"Device Utilization %"=(\d+)', out)
                self.rows.append((time.time(), int(m.group(1)) if m else None))
            except Exception:  # noqa: BLE001
                self.rows.append((time.time(), None))
            self._halt.wait(self.period)

    def stop(self):
        self._halt.set(); self.join(5)


class MemStore:
    """In-memory sessions (no files). extend / decode / evict / recompute. evict() drops the cache object only:
    the freed buffers go back to MLX's allocator cache and nothing is cleared (the clearing policy decides that)."""

    def __init__(self, mx, lm, step=2048):
        self.mx, self.lm, self.step = mx, lm, step
        self.s = {}

    @staticmethod
    def _logits(out):
        return getattr(out, "logits", out)

    def nbytes(self, cache):
        import kvdelta as KD
        n = 0
        for c in cache:
            k, v = KD._state(c)
            if k is not None:
                n += k.nbytes + v.nbytes
        return n

    def resident(self, sid):
        return sid in self.s and self.s[sid]["cache"] is not None

    def resident_bytes(self):
        return sum(x["bytes"] for x in self.s.values() if x["cache"] is not None)

    def _prefill(self, cache, ids):
        mx, out = self.mx, None
        for i in range(0, len(ids), self.step):
            out = self.lm(mx.array([ids[i:i + self.step]]), cache=cache)
            mx.eval(self._logits(out), [c.state for c in cache])
        last = mx.contiguous(self._logits(out)[:, -1, :]); mx.eval(last)
        return last

    def extend(self, sid, ids):
        x = self.s.setdefault(sid, {"cache": None, "tokens": [], "last": None, "bytes": 0})
        if x["cache"] is None:
            assert not x["tokens"]
            x["cache"] = self.lm.make_cache()
        x["last"] = self._prefill(x["cache"], list(ids))
        x["tokens"] = x["tokens"] + list(ids)
        x["bytes"] = self.nbytes(x["cache"])

    def decode(self, sid, n):
        mx, x = self.mx, self.s[sid]
        out, lg = [], x["last"]
        for _ in range(n):
            tk = int(mx.argmax(lg, axis=-1).item()); out.append(tk)
            lg = self._logits(self.lm(mx.array([[tk]]), cache=x["cache"]))[:, -1, :]; mx.eval(lg)
        x["last"] = lg
        x["tokens"] = x["tokens"] + out
        x["bytes"] = self.nbytes(x["cache"])
        return out

    def evict(self, sid):
        x = self.s[sid]
        x["cache"], x["last"], x["bytes"] = None, None, 0

    def recompute(self, sid):
        x = self.s[sid]
        x["cache"] = self.lm.make_cache()
        x["last"] = self._prefill(x["cache"], x["tokens"])
        x["bytes"] = self.nbytes(x["cache"])

    def drop_all(self):
        for x in self.s.values():
            x["cache"], x["last"] = None, None
        self.s = {}


class Stress(threading.Thread):
    """Audit only: call mx.clear_cache() from another thread every period_s (NOT a policy)."""

    def __init__(self, mx, period_s=0.005):
        super().__init__(daemon=True)
        self.mx, self.p, self.n = mx, period_s, 0
        self._halt = threading.Event()

    def run(self):
        while not self._halt.is_set():
            self.mx.clear_cache(); self.n += 1
            self._halt.wait(self.p)

    def stop(self):
        self._halt.set(); self.join(5)
