"""P4-C1 KV-offloading cost validation (docs/P4C1_PROTOCOL.md section 12). Extends experiments/p4c/offload_poc.py.

Isolated: run only with every LM Studio model unloaded, in the installed MLX engine's own Python (read-only):

  ~/.lmstudio/extensions/backends/vendor/_amphibian/app-mlx-generate-mac26-arm64@45/bin/python \
      experiments/p4c1/offload_cost.py <out.json> [--smoke]

New relative to P4-C:
  * page-cache residency of the KV file is measured with mincore(2) on a read-only mapping before every read;
  * cold reads: after an F_NOCACHE rewrite + fsync, if any page is still resident, our own clean pages are dropped
    with msync(MS_INVALIDATE) and then msync(MS_KILLPAGES) (Darwin; our file only, after fsync, nothing system-wide);
    a read counts as verified cold only if mincore shows 0 resident pages immediately before it;
  * the cold restore is timed end to end as mx.load + from_state + mx.eval from a non-resident file (mx.load does its
    own read, so this is the real restore path), and separately as a raw F_NOCACHE byte read;
  * serialization (save_safetensors) and fsync are timed separately; 2K/4K/8K x 5 repetitions; 5 warm restores of
    one file for repeat variability; small random 16 KiB reads for I/O latency.
Correctness: suffix prefill + 16 greedy tokens on the cold-restored cache vs a cache recomputed from scratch.
Synthetic text only. No network (HF offline flags). Every file is ours, under the output directory, and removed.
"""
from __future__ import annotations

import ctypes
import fcntl
import json
import mmap
import os
import platform
import random
import statistics
import sys
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import mlx.core as mx  # noqa: E402
from mlx.utils import tree_flatten, tree_unflatten  # noqa: E402
import mlx_vlm.models.cache as C  # noqa: E402
from mlx_vlm import load  # noqa: E402

MODEL_DIR = os.path.expanduser("~/.lmstudio/models/lmstudio-community/gemma-4-E4B-it-MLX-4bit")
STEP, SUFFIX, DECODE = 2048, 128, 16
F_NOCACHE = 48
PROT_READ, MAP_SHARED = 0x1, 0x1
MS_INVALIDATE, MS_KILLPAGES = 0x2, 0x4
PAGE = mmap.PAGESIZE
WORDS = ("garden river ledger quiet harbor lantern copper meadow signal orchard winter canvas thread market "
         "pillar velvet compass ember glacier archive marble tide summit hollow beacon fabric crystal journal").split()

libc = ctypes.CDLL(None, use_errno=True)
libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
libc.mincore.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p]
libc.msync.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]


def _map(path):
    size = os.path.getsize(path)
    fd = os.open(path, os.O_RDONLY)
    addr = libc.mmap(None, size, PROT_READ, MAP_SHARED, fd, 0)
    os.close(fd)
    if addr in (None, ctypes.c_void_p(-1).value):
        raise OSError(ctypes.get_errno(), "mmap failed")
    return addr, size


def resident_fraction(path):
    """Share of the file's pages resident in the page cache (mincore on a fresh read-only mapping; no page is
    touched, so the measurement itself faults nothing in)."""
    addr, size = _map(path)
    n = (size + PAGE - 1) // PAGE
    vec = ctypes.create_string_buffer(n)
    rc = libc.mincore(addr, size, vec)
    libc.munmap(addr, size)
    if rc != 0:
        return None
    return sum(b & 1 for b in vec.raw) / n


def drop_own_pages(path):
    """Ask the kernel to drop clean cached pages of our own (fsynced) file. Returns the residency after each step."""
    steps = {}
    for name, flag in (("invalidate", MS_INVALIDATE), ("killpages", MS_KILLPAGES)):
        addr, size = _map(path)
        rc = libc.msync(addr, size, flag)
        libc.munmap(addr, size)
        steps[name] = {"rc": rc, "resident_after": resident_fraction(path)}
        if steps[name]["resident_after"] == 0:
            break
    return steps


def text(seed, n_words):
    r = random.Random(seed)
    return " ".join(r.choice(WORDS) for _ in range(n_words))


def logits_of(out):
    return getattr(out, "logits", out)


def prefill(lm, ids, cache):
    out = None
    for i in range(0, len(ids), STEP):
        out = lm(mx.array([ids[i:i + STEP]]), cache=cache)
        mx.eval(logits_of(out), [c.state for c in cache])
    return logits_of(out)[:, -1, :]


def greedy(lm, cache, last_logits, n=DECODE):
    toks, lg = [], last_logits
    for _ in range(n):
        t = int(mx.argmax(lg, axis=-1).item())
        toks.append(t)
        lg = logits_of(lm(mx.array([[t]]), cache=cache))[:, -1, :]
        mx.eval(lg)
    return toks


def active_mb():
    f = getattr(mx, "get_active_memory", None) or getattr(mx.metal, "get_active_memory")
    return f() / 2**20


def export(cache, path):
    arrays = dict(tree_flatten([c.state for c in cache]))
    meta = {"classes": json.dumps([type(c).__name__ for c in cache]), "metas": json.dumps([list(c.meta_state) for c in cache])}
    t0 = time.perf_counter()
    mx.save_safetensors(path, arrays, meta)
    t1 = time.perf_counter()
    fd = os.open(path, os.O_RDONLY); os.fsync(fd); os.close(fd)
    t2 = time.perf_counter()
    return {"serialize_write_s": t1 - t0, "fsync_s": t2 - t1, "export_total_s": t2 - t0,
            "file_bytes": os.path.getsize(path), "state_bytes": sum(a.nbytes for a in arrays.values())}


def read_bytes(path, nocache):
    t0 = time.perf_counter()
    fd = os.open(path, os.O_RDONLY)
    if nocache:
        fcntl.fcntl(fd, F_NOCACHE, 1)
    n = 0
    while True:
        b = os.read(fd, 64 << 20)
        if not b:
            break
        n += len(b)
    os.close(fd)
    return n, time.perf_counter() - t0


def rewrite_nocache(src, dst):
    with open(src, "rb") as f:
        blob = f.read()
    fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    fcntl.fcntl(fd, F_NOCACHE, 1)
    t = time.perf_counter(); os.write(fd, blob); os.fsync(fd); dt = time.perf_counter() - t
    os.close(fd)
    return dt, len(blob)


def make_cold(path):
    r0 = resident_fraction(path)
    steps = drop_own_pages(path) if r0 else {}
    return {"resident_before_drop": r0, "drop_steps": steps, "resident_final": resident_fraction(path)}


def restore(path):
    t0 = time.perf_counter()
    arrays, meta = mx.load(path, return_metadata=True)
    classes, metas = json.loads(meta["classes"]), json.loads(meta["metas"])
    states = tree_unflatten(list(arrays.items()))
    cache = [getattr(C, cls).from_state(st, tuple(m)) for cls, st, m in zip(classes, states, metas)]
    mx.eval([c.state for c in cache])
    return cache, time.perf_counter() - t0


def small_reads(path, n=64, size=16384, seed=0):
    r = random.Random(seed)
    fsize = os.path.getsize(path)
    fd = os.open(path, os.O_RDONLY)
    fcntl.fcntl(fd, F_NOCACHE, 1)
    lat = []
    for _ in range(n):
        off = r.randrange(0, fsize - size) // PAGE * PAGE
        t = time.perf_counter(); os.pread(fd, size, off); lat.append(time.perf_counter() - t)
    os.close(fd)
    lat.sort()
    return {"n": n, "bytes": size, "p50_ms": lat[n // 2] * 1e3, "p95_ms": lat[int(0.95 * n) - 1] * 1e3, "max_ms": lat[-1] * 1e3}


def main():
    out_path = sys.argv[1]
    smoke = "--smoke" in sys.argv
    lengths = [1024] if smoke else [2048, 4096, 8192]
    reps = 1 if smoke else 5
    out_dir = os.path.join(os.path.dirname(os.path.abspath(out_path)), "cost_work")
    os.makedirs(out_dir, exist_ok=True)
    t0 = time.perf_counter()
    model, proc = load(MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    warm = lm.make_cache(); prefill(lm, tok.encode(text(7, 3000))[:2048], warm); del warm      # discarded warm-up
    mx.clear_cache()
    res = {"model_dir": "~/.lmstudio/models/lmstudio-community/gemma-4-E4B-it-MLX-4bit", "load_s": time.perf_counter() - t0,
           "mlx": mx.__version__, "python": platform.python_version(), "page_bytes": PAGE, "step": STEP, "suffix": SUFFIX,
           "decode": DECODE, "runs": [], "repeat_restore": {}, "small_reads": {}}
    for L in lengths:
        for rep in range(reps):
            ids_all = tok.encode(text(1000 * L + rep, L * 2))
            prefix, suffix = ids_all[:L], ids_all[L:L + SUFFIX]
            r = {"L": L, "rep": rep}
            mx.clear_cache(); mem0 = active_mb()
            cache = lm.make_cache()
            t = time.perf_counter(); prefill(lm, prefix, cache); r["recompute_prefill_s"] = time.perf_counter() - t
            r["kv_mb_in_memory_delta"] = active_mb() - mem0
            path = os.path.join(out_dir, f"kv_L{L}_r{rep}.safetensors")
            r.update(export(cache, path))
            r["resident_after_export"] = resident_fraction(path)
            a = active_mb(); del cache; mx.clear_cache(); r["reclaimed_mb"] = a - active_mb()
            _, r["read_warm_s"] = read_bytes(path, nocache=False)
            r["resident_after_warm_read"] = resident_fraction(path)
            cold = path.replace(".safetensors", ".cold.safetensors")
            r["write_nocache_fsync_s"], _ = rewrite_nocache(path, cold)
            os.remove(path)
            c1 = make_cold(cold); r["cold_raw"] = c1
            n, r["read_nocache_s"] = read_bytes(cold, nocache=True)
            r["read_cold_verified"] = c1["resident_final"] == 0
            r["resident_after_nocache_read"] = resident_fraction(cold)
            c2 = make_cold(cold); r["cold_restore"] = c2
            restored, r["restore_s"] = restore(cold)
            r["restore_cold_verified"] = c2["resident_final"] == 0
            r["resident_after_restore"] = resident_fraction(cold)
            t = time.perf_counter(); lg_res = prefill(lm, suffix, restored); r["suffix_prefill_restored_s"] = time.perf_counter() - t
            r["greedy_restored"] = greedy(lm, restored, lg_res)
            del restored; mx.clear_cache()
            if rep == 0:                                     # repeated warm restores of the same file
                ts = []
                for _ in range(5):
                    c, dt = restore(cold); ts.append(dt); del c; mx.clear_cache()
                res["repeat_restore"][str(L)] = {"s": ts, "mean_s": statistics.mean(ts), "cv": statistics.pstdev(ts) / statistics.mean(ts),
                                                 "resident_during": resident_fraction(cold)}
                cs = make_cold(cold)
                res["small_reads"][str(L)] = {"cold": cs, **small_reads(cold)}
            ref = lm.make_cache()
            t = time.perf_counter(); prefill(lm, prefix, ref); r["recompute_prefill_again_s"] = time.perf_counter() - t
            lg_ref = prefill(lm, suffix, ref)
            r["max_abs_logit_delta"] = float(mx.max(mx.abs(lg_res.astype(mx.float32) - lg_ref.astype(mx.float32))).item())
            r["greedy_reference"] = greedy(lm, ref, lg_ref)
            r["greedy_identical"] = r["greedy_restored"] == r["greedy_reference"]
            del ref; mx.clear_cache()
            r["recompute_s"] = min(r["recompute_prefill_s"], r["recompute_prefill_again_s"])
            os.remove(cold)
            res["runs"].append(r)
            print(json.dumps({k: v for k, v in r.items() if not k.startswith("greedy_r")}), flush=True)
    os.rmdir(out_dir)
    with open(out_path, "w") as f:
        json.dump(res, f, indent=1)


if __name__ == "__main__":
    main()
