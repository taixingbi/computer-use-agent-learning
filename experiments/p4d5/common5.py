"""P4-D5 shared pieces (docs/P4D5_PROTOCOL.md): live-KV accounting, branching, batched (concurrent) inference and a
KV store for policy comparisons, all under a fixed 512 MiB MLX allocator-cache limit set BEFORE the model is loaded.

Memory quantities (protocol section 3; never summed with each other):
  live KV     sum over live KV states of the bytes of the K/V buffers they hold. 'allocated' = the cache objects'
              own buffers (KVCache grows in 256-token steps; a RotatingKVCache holds up to window + chunk - 1
              entries right after a multi-token prefill chunk); 'logical' = the bytes of c.state (used positions).
              A KV state = one cache list (one row of it in batched mode). Layers 24..41 of gemma-4-E4B reuse
              (share) the KV of earlier layers and hold none of their own: they are not counted twice.
  active      mx.get_active_memory(): every live MLX buffer (weights + live KV + live temporaries).
  cache       mx.get_cache_memory(): freed buffers kept by the allocator for reuse (bounded by the limit).
  footprint   the process phys_footprint (OS view; includes Metal buffers and compressed pages).
  headroom    OS headroom = total - (wired + anonymous - purgeable + compressed) (P4-D2 sensors).

Reuses P4-D4 common4 (sensors, Tracker, ThermalSampler, fingerprints) and the P4-D1 DeltaStore (verified chunked
persistence with SHA-256 manifests and partial recovery). Store5 removes the DeltaStore's mx.clear_cache() calls on
offload / evict: under P4-D5 the only allocator control is the fixed limit.
"""
from __future__ import annotations

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4d4"))
import common4 as C4  # noqa: E402  (puts p4d3 / p4d2 / p4c1 / p4d1 / src on sys.path)

S = C4.S
RM = C4.RM
MiB = C4.MiB
LIMIT_MB = 512
LIMIT_B = LIMIT_MB * MiB
KVFP = lambda c: c.state  # noqa: E731


def set_limit_before_load(mx):
    """Protocol 9.2: the fixed limit is applied before any model weights exist. Returns (previous, readback)."""
    prev = mx.set_cache_limit(LIMIT_B)
    back = mx.set_cache_limit(LIMIT_B)          # set_cache_limit returns the previous value: a readback
    return prev, back


def kv_bytes(cache):
    """(allocated, logical, n_layers_with_state) for one cache list (any batch size)."""
    al = lo = n = 0
    for c in cache:
        k = getattr(c, "keys", None)
        if k is None:
            continue
        n += 1
        al += c.keys.nbytes + c.values.nbytes
        sk, sv = c.state
        lo += sk.nbytes + sv.nbytes
    return al, lo, n


def fork(cache):
    """A branch of a KV state: new cache objects over the parent's current state arrays (shared until the first
    write, which reallocates: KVCache concatenates into a new buffer, RotatingKVCache re-trims; protocol 4.4)."""
    import mlx_vlm.models.cache as MC
    out = []
    for c in cache:
        if c.keys is None:
            out.append(type(c)() if type(c) is MC.KVCache else MC.RotatingKVCache(max_size=c.max_size, keep=c.keep))
            continue
        k, v = c.state
        out.append(type(c).from_state((k, v), c.meta_state))
    return out


def batch_prefill(lm, mx, ids_rows, step=2048):
    """Genuinely concurrent prefill of B equal-length rows in one batched cache. step = tokens per row per chunk;
    the caller passes step // B to keep the full-vocabulary logits buffer the size of a single-row chunk."""
    B, L = len(ids_rows), len(ids_rows[0])
    assert all(len(r) == L for r in ids_rows)
    cache = lm.make_cache()
    out = None
    for i in range(0, L, step):
        out = lm(mx.array([r[i:i + step] for r in ids_rows]), cache=cache)
        lg = getattr(out, "logits", out)
        mx.eval(lg, [c.state for c in cache])
    last = mx.contiguous(getattr(out, "logits", out)[:, -1, :]); mx.eval(last)
    return cache, last


def batch_decode(lm, mx, cache, last, n):
    toks = []
    lg = last
    for _ in range(n):
        tk = mx.argmax(lg, axis=-1)                  # (B,)
        mx.eval(tk); toks.append(tk.tolist())
        out = lm(tk[:, None], cache=cache)
        lg = getattr(out, "logits", out)[:, -1, :]; mx.eval(lg)
    return [list(r) for r in zip(*toks)]            # per-row token lists


def mem_now(mx):
    s = S.sample(None)
    p = RM.proc_mem(os.getpid()) or {}
    return {"t": time.time(), "active_mb": mx.get_active_memory() / MiB, "cache_mb": mx.get_cache_memory() / MiB,
            "peak_mb": mx.get_peak_memory() / MiB, "fp_mb": p.get("footprint_mb"), "headroom_mb": s["headroom_mb"],
            "swap_mb": s["swap_mb"], "pressure": s["pressure"], "avail_mb": s["avail_mb"]}


def _store_base():
    import kvdelta as KD
    return KD


class Store5(_store_base().DeltaStore):
    """P4-D1 DeltaStore without allocator clearing; adds branching and live-KV accounting."""

    def offload(self, sid):
        t = time.perf_counter()
        n = self.persist(sid)
        x = self.s[sid]
        x.cache, x.last_logits = None, None
        d = time.perf_counter() - t
        self.ops.append(("offload", d)); return n, d

    def evict(self, sid):
        t = time.perf_counter()
        x = self.s[sid]
        x.cache, x.last_logits = None, None
        self.forget_file(sid)
        d = time.perf_counter() - t
        self.ops.append(("evict", d)); return d

    def branch(self, parent, child):
        """child = a branch of the RESIDENT parent (same token history; its own cache objects)."""
        p = self.s[parent]
        assert p.cache is not None
        x = self.session(child)
        x.cache, x.tokens, x.last_logits = fork(p.cache), list(p.tokens), p.last_logits
        x.version += 1
        x.state_bytes = self._nbytes(x.cache)

    def live_kv(self):
        """(n_states, allocated_bytes, logical_bytes) over resident states. Shared (not yet written) branch buffers
        are counted once per holder here: an upper bound, reported next to MLX active memory, which is exact."""
        n = al = lo = 0
        for x in self.s.values():
            if x.cache is not None:
                a, b, _ = kv_bytes(x.cache); n += 1; al += a; lo += b
        return n, al, lo
