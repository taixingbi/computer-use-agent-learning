"""P4-D1 Phase C: KV-state persistence formats for the MLX harness (docs/P4D1_PROTOCOL.md section 6).

Validated cache semantics (mlx_vlm 0.8.3, mlx_vlm/models/cache.py):
  * KVCache (full-attention layers): update_and_fetch writes only positions [offset, offset + S); earlier positions
    are never modified, so the state is append-only and a delta is keys/values[..., p0:offset, :].
  * RotatingKVCache (sliding-window layers, max_size 512, keep 0 in gemma-4-E4B): a multi-token update
    (_update_concat) puts the buffer in temporal order, keeps the newest max_size - 1 entries and appends the S new
    ones (_idx == buffer length L); a 1-token update (_update_in_place) trims to max_size and overwrites slot _idx
    (rotation). In both cases the physical buffer is a fixed function of the temporal entry history and
    (L, _idx): with T = the newest L entries, buf = T if _idx == L else T[L-_idx:] ++ T[:L-_idx]. So a delta needs
    only the newest min(S, L) entries (in temporal order) plus (offset, _idx, L). Each entry's K/V is computed
    once when its token is processed and is never rewritten, so old entries are reused unchanged.
    Bit-exactness of the reconstruction is TESTED (experiments/p4d1/cache_probe.py, persist_tests.py), not assumed.
  * Other cache types: saved in full in every chunk.

Modes:
  full     one safetensors file per save (the P4-D0 format)
  chunked  KVCache layers as 256-token content chunks (only new or changed chunks are written; the last partial
           chunk is rewritten); every other layer saved whole in each save
  append   a base snapshot, then per-save deltas holding only the entries added since the last save
  compact  append, plus a fresh base after every COMPACT_EVERY deltas (older chunks deleted)

Integrity: every chunk has a SHA-256 in the in-memory manifest (the manifest is also written and fsynced, and its
bytes are counted). A verified restore checks chunks in order; at the first bad or missing chunk it restores the
valid prefix and recomputes the remaining tokens from the session's token history (partial recovery), or fails
if the base itself is bad.
"""
from __future__ import annotations

import json
import os
import random
import sys
import time

import mlx.core as mx
import mlx_vlm.models.cache as C

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4d0"))
import kvctl as K  # noqa: E402  (P4-D0: mem(), sha256_file(), proc_self())

CHUNK_TOKENS = 256
COMPACT_EVERY = 4
PREFILL_STEP = 2048


def _logits(out):
    return getattr(out, "logits", out)


def _is_kv(c):
    return type(c) is C.KVCache


def _is_rot(c):
    return type(c) is C.RotatingKVCache


def _temporal(c):
    """True if a RotatingKVCache buffer is in temporal order (state == last L entries in time order)."""
    return c.keys is None or c._idx == c.keys.shape[2] or c.offset < c.max_size


def _state(c):
    k, v = c.state
    return k, v


class Sess:
    __slots__ = ("sid", "tokens", "cache", "version", "chunks", "persisted", "persisted_version", "state_bytes",
                 "deltas_since_base", "last_logits", "chunk_marks")

    def __init__(self, sid):
        self.sid, self.tokens, self.cache, self.version = sid, [], None, 0
        self.chunks, self.persisted, self.persisted_version = [], 0, None
        self.state_bytes, self.deltas_since_base, self.last_logits = 0, 0, None
        self.chunk_marks = {}            # chunked mode: layer -> number of complete 256-token chunks written


class DeltaStore:
    measured = True

    def __init__(self, lm, work, mode="full", verify=True):
        assert mode in ("full", "chunked", "append", "compact")
        self.lm, self.work, self.mode, self.verify = lm, work, mode, verify
        os.makedirs(work, exist_ok=True)
        self.s, self.ops, self.bytes_written, self.files_written = {}, [], 0, 0
        self.seq = 0
        self.per_token_bytes = None      # measured from the first delta (for bytes_to_persist estimates)

    # ------------------------------------------------------------ basics
    def session(self, sid):
        if sid not in self.s:
            self.s[sid] = Sess(sid)
        return self.s[sid]

    def resident(self, sid):
        return sid in self.s and self.s[sid].cache is not None

    def has_file(self, sid):
        return sid in self.s and bool(self.s[sid].chunks)

    def resident_bytes(self):
        return sum(x.state_bytes for x in self.s.values() if x.cache is not None)

    def disk_bytes(self, sid=None):
        xs = [self.s[sid]] if sid is not None else self.s.values()
        return sum(os.path.getsize(c["file"]) for x in xs for c in x.chunks if os.path.exists(c["file"]))

    @staticmethod
    def _nbytes(cache):
        n = 0
        for c in cache:
            k, v = _state(c)
            if k is not None:
                n += k.nbytes + v.nbytes
        return n

    def _prefill(self, cache, ids):
        out = None
        for i in range(0, len(ids), PREFILL_STEP):
            out = self.lm(mx.array([ids[i:i + PREFILL_STEP]]), cache=cache)
            mx.eval(_logits(out), [c.state for c in cache])
        last = mx.contiguous(_logits(out)[:, -1, :]); mx.eval(last)
        return last

    def bytes_to_persist(self, sid):
        x = self.s[sid]
        if x.chunks and x.persisted_version == x.version:
            return 0
        if self.mode in ("append", "compact", "chunked") and x.chunks and self.per_token_bytes:
            return int(self.per_token_bytes * (len(x.tokens) - x.persisted))
        return x.state_bytes

    # ------------------------------------------------------------ compute ops (return seconds)
    def extend(self, sid, ids):
        x = self.session(sid)
        t = time.perf_counter()
        if x.cache is None:
            assert not x.tokens, "extend on a non-resident session"
            x.cache = self.lm.make_cache()
        x.last_logits = self._prefill(x.cache, list(ids))
        x.tokens = x.tokens + list(ids)
        x.version += 1
        x.state_bytes = self._nbytes(x.cache)
        d = time.perf_counter() - t
        self.ops.append(("extend", d)); return d

    def decode(self, sid, n):
        """Greedy-decode n tokens (1-token updates), appending them to the session's token history."""
        x = self.s[sid]
        t = time.perf_counter()
        out, lg = [], x.last_logits
        for _ in range(n):
            tk = int(mx.argmax(lg, axis=-1).item()); out.append(tk)
            lg = _logits(self.lm(mx.array([[tk]]), cache=x.cache))[:, -1, :]; mx.eval(lg)
        x.last_logits = lg
        x.tokens = x.tokens + out
        x.version += 1
        x.state_bytes = self._nbytes(x.cache)
        d = time.perf_counter() - t
        self.ops.append(("decode", d)); return out, d

    def recompute(self, sid):
        x = self.s[sid]
        t = time.perf_counter()
        x.cache = self.lm.make_cache()
        x.last_logits = self._prefill(x.cache, x.tokens)
        x.state_bytes = self._nbytes(x.cache)
        d = time.perf_counter() - t
        self.ops.append(("recompute", d)); return d

    # ------------------------------------------------------------ serialisation
    def _write(self, x, arrays, meta, kind, t_from, t_to):
        self.seq += 1
        path = os.path.join(self.work, f"s{x.sid}_{self.seq:06d}_{kind}.safetensors")
        mx.save_safetensors(path, arrays, {"meta": json.dumps(meta)})
        fd = os.open(path, os.O_RDONLY); os.fsync(fd); os.close(fd)
        n = os.path.getsize(path)
        sha = K.sha256_file(path) if self.verify else None
        x.chunks.append({"file": path, "sha": sha, "kind": kind, "from": t_from, "to": t_to, "bytes": n})
        self.bytes_written += n; self.files_written += 1
        return n

    def _write_manifest(self, x):
        path = os.path.join(self.work, f"s{x.sid}_manifest.json")
        blob = json.dumps([{k: c[k] for k in ("file", "sha", "kind", "from", "to")} for c in x.chunks]).encode()
        with open(path, "wb") as f:
            f.write(blob); f.flush(); os.fsync(f.fileno())
        self.bytes_written += len(blob)
        return len(blob)

    def _layer_meta(self, c):
        if _is_kv(c):
            return {"t": "kv", "offset": c.offset}
        if _is_rot(c):
            return {"t": "rot", "keep": c.keep, "max_size": c.max_size, "offset": c.offset, "_idx": c._idx,
                    "L": 0 if c.keys is None else int(_state(c)[0].shape[2]), "temporal": _temporal(c)}
        return {"t": "other", "cls": type(c).__name__, "meta": list(c.meta_state)}

    def _base(self, x):
        arrays, metas = {}, []
        for i, c in enumerate(x.cache):
            k, v = _state(c)                     # raw physical buffer (bit-exact; no reordering)
            if k is not None:
                arrays[f"{i}.k"], arrays[f"{i}.v"] = k, v
            metas.append(self._layer_meta(c))
        return self._write(x, arrays, {"layers": metas, "n_tokens": len(x.tokens)}, "base", 0, len(x.tokens))

    def _delta(self, x):
        S = len(x.tokens) - x.persisted
        arrays, metas = {}, []
        for i, c in enumerate(x.cache):
            m = self._layer_meta(c)
            k, v = _state(c)
            if k is None:
                metas.append(m); continue
            if _is_kv(c):
                p0 = c.offset - S
                arrays[f"{i}.k"], arrays[f"{i}.v"] = k[..., p0:, :], v[..., p0:, :]
                m["n"] = S
            elif _is_rot(c):                         # newest entries in temporal order (any physical layout)
                T = c._temporal_order(c.keys)
                n = min(S, int(k.shape[2]))
                arrays[f"{i}.k"], arrays[f"{i}.v"] = T[..., -n:, :], c._temporal_order(c.values)[..., -n:, :]
                m["n"] = n
            else:                                    # other cache types: whole layer
                arrays[f"{i}.k"], arrays[f"{i}.v"] = k, v
                m["n"] = None
            metas.append(m)
        n = self._write(x, arrays, {"layers": metas, "n_tokens": len(x.tokens)}, "delta", x.persisted, len(x.tokens))
        if S > 0:
            self.per_token_bytes = n / S
        return n

    def _chunked(self, x):
        """KVCache layers: 256-token chunks; write chunks not yet complete-on-disk; the rest of the layers whole."""
        total = 0
        if not x.chunks:
            x.chunk_marks = {}
        # drop superseded partial chunks and the previous 'rest' file
        keep = []
        for ch in x.chunks:
            if ch["kind"] in ("rest", "partial"):
                if os.path.exists(ch["file"]):
                    os.remove(ch["file"])
            else:
                keep.append(ch)
        x.chunks = keep
        rest, rest_meta = {}, []
        for i, c in enumerate(x.cache):
            k, v = _state(c)
            rest_meta.append(self._layer_meta(c))
            if k is None:
                continue
            if _is_kv(c):
                done = x.chunk_marks.get(i, 0)
                full = c.offset // CHUNK_TOKENS
                for j in range(done, full):
                    a, b = j * CHUNK_TOKENS, (j + 1) * CHUNK_TOKENS
                    total += self._write(x, {"k": k[..., a:b, :], "v": v[..., a:b, :]}, {"layer": i, "j": j}, "chunk", a, b)
                x.chunk_marks[i] = full
                if c.offset % CHUNK_TOKENS:
                    a = full * CHUNK_TOKENS
                    total += self._write(x, {"k": k[..., a:, :], "v": v[..., a:, :]}, {"layer": i, "j": full}, "partial", a, c.offset)
            else:
                rest[f"{i}.k"], rest[f"{i}.v"] = k, v
        total += self._write(x, rest, {"layers": rest_meta, "n_tokens": len(x.tokens)}, "rest", 0, len(x.tokens))
        if len(x.tokens) > x.persisted:
            self.per_token_bytes = None
        return total

    def persist(self, sid):
        """Write what the mode requires for the current version. Returns bytes written (0 if already clean)."""
        x = self.s[sid]
        if x.chunks and x.persisted_version == x.version:
            return 0
        if self.mode == "full":
            self._drop_files(x)
            n = self._base(x)
        elif self.mode == "chunked":
            n = self._chunked(x)
        else:
            if not x.chunks or (self.mode == "compact" and x.deltas_since_base >= COMPACT_EVERY):
                self._drop_files(x)
                n = self._base(x); x.deltas_since_base = 0
            else:
                n = self._delta(x); x.deltas_since_base += 1
        n += self._write_manifest(x)
        x.persisted, x.persisted_version = len(x.tokens), x.version
        return n

    # ------------------------------------------------------------ controller interface
    def offload(self, sid):
        t = time.perf_counter()
        n = self.persist(sid)
        x = self.s[sid]
        x.cache, x.last_logits = None, None
        mx.clear_cache()
        d = time.perf_counter() - t
        self.ops.append(("offload", d)); return n, d

    def _drop_files(self, x):
        for c in x.chunks:
            if os.path.exists(c["file"]):
                os.remove(c["file"])
        x.chunks = []
        x.chunk_marks = {}
        m = os.path.join(self.work, f"s{x.sid}_manifest.json")
        if os.path.exists(m):
            os.remove(m)

    def forget_file(self, sid):
        x = self.s[sid]
        self._drop_files(x)
        x.persisted, x.persisted_version, x.deltas_since_base = 0, None, 0

    def evict(self, sid):
        t = time.perf_counter()
        x = self.s[sid]
        x.cache, x.last_logits = None, None
        self.forget_file(sid)
        mx.clear_cache()
        d = time.perf_counter() - t
        self.ops.append(("evict", d)); return d

    def damage(self, sid, kind, seed):
        """Failure injection on the most recently written chunk of this session (our own file only)."""
        x = self.s[sid]
        data = [c for c in x.chunks]
        if not data:
            return
        p = data[-1]["file"]
        if kind == "delete":
            if os.path.exists(p):
                os.remove(p)
        elif kind == "truncate":
            with open(p, "r+b") as f:
                f.truncate(os.path.getsize(p) // 2)
        else:
            size = os.path.getsize(p)
            r = random.Random(seed)
            with open(p, "r+b") as f:
                for _ in range(256):
                    off = r.randrange(size // 2, size - 1)
                    f.seek(off); b = f.read(1); f.seek(off); f.write(bytes([b[0] ^ 0xFF]))
                f.flush(); os.fsync(f.fileno())

    # ------------------------------------------------------------ restore
    def _check(self, ch):
        if not os.path.exists(ch["file"]):
            return "missing"
        if self.verify and K.sha256_file(ch["file"]) != ch["sha"]:
            return "corrupt"
        return None

    def _load(self, path):
        arrays, meta = mx.load(path, return_metadata=True)
        return arrays, json.loads(meta["meta"])

    def _assemble(self, chunks):
        """Rebuild the layer caches from an ordered, valid chunk list (append/compact/full/chunked)."""
        if self.mode == "chunked":
            return self._assemble_chunked(chunks)
        base_a, base_m = self._load(chunks[0]["file"])
        layers = base_m["layers"]
        ks, vs = {}, {}
        for i, lm in enumerate(layers):
            if f"{i}.k" not in base_a:
                continue
            k, v = base_a[f"{i}.k"], base_a[f"{i}.v"]
            if lm["t"] == "rot":                     # raw buffer -> temporal order
                tmp = C.RotatingKVCache.from_state((k, v), tuple(map(str, (lm["keep"], lm["max_size"], lm["offset"], lm["_idx"]))))
                k, v = tmp._temporal_order(tmp.keys), tmp._temporal_order(tmp.values)
            ks[i], vs[i] = [k], [v]
        last_meta = list(layers)
        for ch in chunks[1:]:
            a, m = self._load(ch["file"])
            for i, lm in enumerate(m["layers"]):
                if f"{i}.k" in a:
                    if lm.get("n") is None:
                        ks[i], vs[i] = [a[f"{i}.k"]], [a[f"{i}.v"]]
                    else:
                        ks.setdefault(i, []).append(a[f"{i}.k"]); vs.setdefault(i, []).append(a[f"{i}.v"])
                last_meta[i] = lm
        cache = []
        for i, lm in enumerate(last_meta):
            if i not in ks:
                cache.append(self._empty_layer(lm)); continue
            k = mx.concatenate(ks[i], axis=2) if len(ks[i]) > 1 else ks[i][0]
            v = mx.concatenate(vs[i], axis=2) if len(vs[i]) > 1 else vs[i][0]
            if lm["t"] == "kv":
                cache.append(C.KVCache.from_state((k, v), ()))
            elif lm["t"] == "rot":
                cache.append(self._rot_from(k, v, lm))
            else:
                cache.append(getattr(C, lm["cls"]).from_state((k, v), tuple(lm["meta"])))
        mx.eval([c.state for c in cache])
        return cache

    @staticmethod
    def _rot_from(k, v, lm):
        """Physical RotatingKVCache buffer from its temporal entry history: T = last L entries; for keep = 0 the
        buffer is T when _idx == L, otherwise T[L-_idx:] ++ T[:L-_idx] (slot _idx holds the oldest entry)."""
        assert lm["keep"] == 0, "keep > 0 not supported (gemma-4 uses keep = 0)"
        L, idx = lm["L"], lm["_idx"]
        k, v = k[..., -L:, :], v[..., -L:, :]
        if idx != L:
            k = mx.concatenate([k[..., L - idx:, :], k[..., :L - idx, :]], axis=2)
            v = mx.concatenate([v[..., L - idx:, :], v[..., :L - idx, :]], axis=2)
        return C.RotatingKVCache.from_state((mx.contiguous(k), mx.contiguous(v)),
                                            tuple(map(str, (lm["keep"], lm["max_size"], lm["offset"], idx))))

    def _empty_layer(self, lm):
        if lm["t"] == "rot":
            c = C.RotatingKVCache(max_size=lm["max_size"], keep=lm["keep"])
            return c
        return C.KVCache()

    def _assemble_chunked(self, chunks):
        rest = [c for c in chunks if c["kind"] == "rest"][-1]
        ra, rm = self._load(rest["file"])
        parts = {}
        for ch in chunks:
            if ch["kind"] in ("chunk", "partial"):
                a, m = self._load(ch["file"])
                parts.setdefault(m["layer"], []).append((m["j"], a["k"], a["v"]))
        cache = []
        for i, lm in enumerate(rm["layers"]):
            if lm["t"] == "kv":
                ps = sorted(parts.get(i, []), key=lambda z: z[0])
                if not ps:
                    cache.append(C.KVCache()); continue
                k = mx.concatenate([p[1] for p in ps], axis=2); v = mx.concatenate([p[2] for p in ps], axis=2)
                cache.append(C.KVCache.from_state((k, v), ()))
            elif f"{i}.k" not in ra:
                cache.append(self._empty_layer(lm))
            elif lm["t"] == "rot":
                cache.append(C.RotatingKVCache.from_state((ra[f"{i}.k"], ra[f"{i}.v"]),
                                                          tuple(map(str, (lm["keep"], lm["max_size"], lm["offset"], lm["_idx"])))))
            else:
                cache.append(getattr(C, lm["cls"]).from_state((ra[f"{i}.k"], ra[f"{i}.v"]), tuple(lm["meta"])))
        mx.eval([c.state for c in cache])
        return cache

    def restore(self, sid):
        """(ok, seconds, info). Never raises for state problems. Verified mode checks every chunk; on the first bad
        chunk (append/compact) restores the valid prefix and recomputes the rest (partial recovery)."""
        x = self.s[sid]
        t = time.perf_counter()
        info = {}
        chunks = list(x.chunks)
        bad = None
        for j, ch in enumerate(chunks):
            e = self._check(ch)
            if e:
                bad = (j, e); break
        try:
            if bad is None:
                cache = self._assemble(chunks)
            elif self.verify and self.mode in ("append", "compact") and bad[0] > 0:
                good = chunks[:bad[0]]
                cache = self._assemble(good)
                upto = good[-1]["to"]
                rest = x.tokens[upto:]
                x.last_logits = self._prefill(cache, rest) if rest else None
                info = {"partial": True, "recomputed": len(rest), "error": bad[1]}
            else:
                raise RuntimeError(bad[1])
            n_tok = cache[0].offset if hasattr(cache[0], "offset") else None
            x.cache = cache
            x.state_bytes = self._nbytes(cache)
            if info.get("partial"):
                self.forget_file(sid)                     # next offload writes a fresh base
            d = time.perf_counter() - t
            self.ops.append(("restore", d))
            return True, d, info
        except Exception as e:                            # missing / truncated / malformed / unverifiable
            d = time.perf_counter() - t
            return False, d, {"error": (bad[1] if bad else type(e).__name__)}

    def drop_all(self):
        for x in self.s.values():
            self._drop_files(x)
