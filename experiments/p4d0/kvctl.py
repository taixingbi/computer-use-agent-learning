"""P4-D0 programmable KV-cache control for an MLX language model (docs/P4D0_PROTOCOL.md section 7).

A minimal experiment harness, not a server. It holds per-session KV state of one mlx_vlm model and exposes the
five operations of the tiering design:

  KEEP       the state stays resident (MLX arrays referenced by the store)
  OFFLOAD    serialise the state to a safetensors file (+ fsync), record its SHA-256, drop the arrays and return
             the allocator's free buffers to the OS (mx.clear_cache)
  RESTORE    load the file back (optionally verifying the SHA-256 first) and rebuild the cache objects
  EVICT      drop the arrays and delete the file
  RECOMPUTE  rebuild the state by prefilling the session's token history from scratch

Memory is observed at three levels and never inferred from a Python `del`:
  logical    the store no longer references the arrays
  allocator  mx.get_active_memory() / mx.get_cache_memory() (MLX's own counters)
  OS         this process's phys_footprint and resident size (proc_pid_rusage), which on Apple silicon include
             Metal buffers
Disk writes are measured as file bytes and as this process's cumulative ri_diskio_byteswritten.

Runs only in the installed MLX engine's own Python (read-only use of its packages and of the model files).
"""
from __future__ import annotations

import ctypes
import ctypes.util
import hashlib
import json
import os
import time

import mlx.core as mx
from mlx.utils import tree_flatten, tree_unflatten
import mlx_vlm.models.cache as C

MiB = 2**20
PREFILL_STEP = 2048
_libproc = ctypes.CDLL(ctypes.util.find_library("proc"))


class _RU(ctypes.Structure):           # prefix of rusage_info_v6 (the fields used here)
    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [(n, ctypes.c_uint64) for n in (
        "user_time system_time pkg_idle_wkups interrupt_wkups pageins wired_size resident_size phys_footprint "
        "proc_start_abstime proc_exit_abstime child_user_time child_system_time child_pkg_idle_wkups "
        "child_interrupt_wkups child_pageins child_elapsed_abstime diskio_bytesread diskio_byteswritten "
        "cpu_time_qos_default cpu_time_qos_maintenance cpu_time_qos_background cpu_time_qos_utility "
        "cpu_time_qos_legacy cpu_time_qos_user_initiated cpu_time_qos_user_interactive billed_system_time "
        "serviced_system_time logical_writes lifetime_max_phys_footprint").split()]


def proc_self():
    buf = ctypes.create_string_buffer(4096)
    if _libproc.proc_pid_rusage(os.getpid(), 6, buf) != 0:
        return None
    r = _RU.from_buffer(buf)
    return {"footprint_mb": r.phys_footprint / MiB, "resident_mb": r.resident_size / MiB,
            "disk_written_mb": r.diskio_byteswritten / MiB, "logical_writes_mb": r.logical_writes / MiB}


def mem():
    p = proc_self() or {}
    return {"active_mb": mx.get_active_memory() / MiB, "allocator_cache_mb": mx.get_cache_memory() / MiB, **p}


class StateError(Exception):
    kind = "error"


class MissingState(StateError):
    kind = "missing"


class CorruptState(StateError):
    kind = "corrupt"


def _logits(out):
    return getattr(out, "logits", out)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(16 << 20)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


class Session:
    __slots__ = ("sid", "tokens", "cache", "file", "file_sha", "file_version", "version", "state_bytes", "last_logits")

    def __init__(self, sid):
        self.sid, self.tokens, self.cache = sid, [], None
        self.file = self.file_sha = self.file_version = None
        self.version, self.state_bytes, self.last_logits = 0, 0, None


class KVStore:
    def __init__(self, lm, work_dir, verify=True, skip_clean=True, clear_on_release=True):
        self.lm, self.work, self.verify, self.skip_clean = lm, work_dir, verify, skip_clean
        self.clear_on_release = clear_on_release
        os.makedirs(work_dir, exist_ok=True)
        self.s = {}
        self.ops = []                       # (op, sid, seconds, bytes_written, extra)
        self.bytes_written = 0

    # -------------------------------------------------------------- helpers
    def session(self, sid):
        if sid not in self.s:
            self.s[sid] = Session(sid)
        return self.s[sid]

    def resident(self, sid):
        return sid in self.s and self.s[sid].cache is not None

    def offloaded(self, sid):
        return sid in self.s and self.s[sid].file is not None and os.path.exists(self.s[sid].file)

    def resident_bytes(self):
        return sum(x.state_bytes for x in self.s.values() if x.cache is not None)

    def _prefill(self, cache, ids):
        out = None
        for i in range(0, len(ids), PREFILL_STEP):
            out = self.lm(mx.array([ids[i:i + PREFILL_STEP]]), cache=cache)
            mx.eval(_logits(out), [c.state for c in cache])
        # copy the last position: a slice would keep the whole [1, n, vocab] logits buffer alive
        last = mx.contiguous(_logits(out)[:, -1, :])
        mx.eval(last)
        return last

    @staticmethod
    def _bytes(cache):
        return sum(a.nbytes for _, a in tree_flatten([c.state for c in cache]))

    def _log(self, op, sid, dt, nbytes=0, **extra):
        self.ops.append({"op": op, "sid": sid, "s": dt, "bytes": nbytes, **extra})

    # -------------------------------------------------------------- operations
    def extend(self, sid, new_ids):
        """Append tokens to a resident (or new, empty) session state; returns last-position logits."""
        x = self.session(sid)
        if x.cache is None:
            if x.tokens:
                raise StateError(f"session {sid} not resident")
            x.cache = self.lm.make_cache()
        t = time.perf_counter()
        x.last_logits = self._prefill(x.cache, list(new_ids))
        x.tokens.extend(new_ids)
        x.version += 1
        x.state_bytes = self._bytes(x.cache)
        self._log("extend", sid, time.perf_counter() - t, n_tokens=len(new_ids))
        return x.last_logits

    def recompute(self, sid):
        """RECOMPUTE: rebuild the state from the full token history (the state must not be resident)."""
        x = self.session(sid)
        assert x.cache is None
        t = time.perf_counter()
        x.cache = self.lm.make_cache()
        x.last_logits = self._prefill(x.cache, x.tokens)
        x.state_bytes = self._bytes(x.cache)
        self._log("recompute", sid, time.perf_counter() - t, n_tokens=len(x.tokens))
        return x.last_logits

    def offload(self, sid, release=True):
        """OFFLOAD: write the state (unless an intact file of this exact version exists and skip_clean is on)."""
        x = self.s[sid]
        assert x.cache is not None
        t = time.perf_counter()
        wrote = 0
        if not (self.skip_clean and x.file_version == x.version and x.file and os.path.exists(x.file)):
            path = os.path.join(self.work, f"kv_{sid}.safetensors")
            arrays = dict(tree_flatten([c.state for c in x.cache]))
            meta = {"classes": json.dumps([type(c).__name__ for c in x.cache]),
                    "metas": json.dumps([list(c.meta_state) for c in x.cache]), "n_tokens": str(len(x.tokens))}
            mx.save_safetensors(path, arrays, meta)
            fd = os.open(path, os.O_RDONLY); os.fsync(fd); os.close(fd)
            wrote = os.path.getsize(path)
            x.file, x.file_version = path, x.version
            x.file_sha = sha256_file(path) if self.verify else None
            self.bytes_written += wrote
        dt_write = time.perf_counter() - t
        if release:
            self.release(sid)
        self._log("offload", sid, time.perf_counter() - t, wrote, write_s=dt_write, skipped=wrote == 0)
        return wrote

    def release(self, sid):
        x = self.s[sid]
        x.cache = None
        x.last_logits = None
        if self.clear_on_release:
            mx.clear_cache()

    def restore(self, sid, verify=None):
        """RESTORE: raises MissingState / CorruptState / StateError; never falls back by itself."""
        verify = self.verify if verify is None else verify
        x = self.s[sid]
        assert x.cache is None
        t = time.perf_counter()
        if not x.file or not os.path.exists(x.file):
            raise MissingState(f"no state file for session {sid}")
        if verify:
            if x.file_sha is None or sha256_file(x.file) != x.file_sha:
                raise CorruptState(f"checksum mismatch for session {sid}")
        try:
            arrays, meta = mx.load(x.file, return_metadata=True)
            classes, metas = json.loads(meta["classes"]), json.loads(meta["metas"])
            states = tree_unflatten(list(arrays.items()))
            cache = [getattr(C, cls).from_state(st, tuple(m)) for cls, st, m in zip(classes, states, metas)]
            mx.eval([c.state for c in cache])
            if int(meta.get("n_tokens", -1)) != len(x.tokens):
                raise CorruptState("token count mismatch")
        except StateError:
            raise
        except Exception as e:                     # unreadable / truncated / malformed file
            raise CorruptState(f"load failed: {type(e).__name__}") from e
        x.cache = cache
        x.state_bytes = self._bytes(cache)
        self._log("restore", sid, time.perf_counter() - t, verified=verify)
        return cache

    def evict(self, sid, delete_file=True):
        """EVICT: discard the resident state and (by default) its file. The token history is kept (it is the
        application's conversation, needed for RECOMPUTE)."""
        x = self.s[sid]
        t = time.perf_counter()
        x.cache, x.last_logits = None, None
        if delete_file and x.file and os.path.exists(x.file):
            os.remove(x.file)
        if delete_file:
            x.file = x.file_sha = x.file_version = None
        if self.clear_on_release:
            mx.clear_cache()
        self._log("evict", sid, time.perf_counter() - t)

    def drop_files(self):
        for x in self.s.values():
            if x.file and os.path.exists(x.file):
                os.remove(x.file)
            x.file = x.file_sha = x.file_version = None
