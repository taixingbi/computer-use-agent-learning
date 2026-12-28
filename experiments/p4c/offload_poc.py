"""P4-C offloading proof of concept (docs/P4C_PROTOCOL.md section 11). Isolated: run only with every LM Studio model
unloaded, using the installed MLX engine's own Python environment (read-only; nothing in it is modified):

  ~/.lmstudio/extensions/backends/vendor/_amphibian/app-mlx-generate-mac26-arm64@45/bin/python \
      experiments/p4c/offload_poc.py <out.json> [--smoke]

For prefix lengths 4,096 and 8,192 tokens (3 repetitions each):
  1. recompute: chunked prefill of the prefix into a fresh cache (timed);
  2. export: serialize every layer cache's state + meta_state with mx.save_safetensors to a file on the internal
     SSD, then fsync (timed; file size);
  3. drop the in-memory cache (active memory before/after);
  4. read the file back (a) through the OS page cache and (b) with F_NOCACHE (bypassing the unified buffer cache,
     no root needed), then deserialize and rebuild the cache objects with from_state (timed);
  5. correctness: feed the same 128-token suffix to the restored cache and to the original in-memory cache
     (reference, deep-copied before export), compare last-position logits (max |delta|) and 16 greedy tokens; also a
     from-scratch one-pass prefill of prefix+suffix (numerical reference);
  6. restored path processes only the suffix: its prefill time vs the full prefill.
Synthetic text only (seeded word list). No network: HF offline flags are set before import.
"""
from __future__ import annotations

import copy
import fcntl
import json
import os
import platform
import random
import sys
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import mlx.core as mx  # noqa: E402
from mlx.utils import tree_flatten, tree_unflatten  # noqa: E402
import mlx_vlm.models.cache as C  # noqa: E402
from mlx_vlm import load  # noqa: E402

MODEL_DIR = os.path.expanduser("~/.lmstudio/models/lmstudio-community/gemma-4-E4B-it-MLX-4bit")
STEP = 2048
SUFFIX = 128
DECODE = 16
F_NOCACHE = 48            # <sys/fcntl.h> on macOS
WORDS = ("garden river ledger quiet harbor lantern copper meadow signal orchard winter canvas thread market "
         "pillar velvet compass ember glacier archive marble tide summit hollow beacon fabric crystal journal").split()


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
        out = lm(mx.array([[t]]), cache=cache)
        lg = logits_of(out)[:, -1, :]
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
    fd = os.open(path, os.O_RDONLY)
    os.fsync(fd); os.close(fd)
    return time.perf_counter() - t0, os.path.getsize(path), sum(a.nbytes for a in arrays.values())


def read_bytes(path, nocache):
    t0 = time.perf_counter()
    fd = os.open(path, os.O_RDONLY)
    if nocache:
        fcntl.fcntl(fd, F_NOCACHE, 1)
    chunks = []
    while True:
        b = os.read(fd, 64 << 20)
        if not b:
            break
        chunks.append(b)
    os.close(fd)
    return b"".join(chunks), time.perf_counter() - t0


def restore_direct(path):
    """Deserialize straight from the file: arrays, cache classes and meta states all come from the file."""
    t0 = time.perf_counter()
    arrays, meta = mx.load(path, return_metadata=True)
    classes, metas = json.loads(meta["classes"]), json.loads(meta["metas"])
    states = tree_unflatten(list(arrays.items()))
    cache = [getattr(C, cls).from_state(st, tuple(m)) for cls, st, m in zip(classes, states, metas)]
    mx.eval([c.state for c in cache])
    return cache, time.perf_counter() - t0


def main():
    out_path = sys.argv[1]
    smoke = "--smoke" in sys.argv
    lengths = [1024] if smoke else [4096, 8192]
    reps = 1 if smoke else 3
    out_dir = os.path.join(os.path.dirname(os.path.abspath(out_path)), "poc_work")
    os.makedirs(out_dir, exist_ok=True)
    t0 = time.perf_counter()
    model, proc = load(MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    warm = lm.make_cache(); prefill(lm, tok.encode(text(7, 3000))[:2048], warm); del warm   # discarded warm-up (kernel compile)
    mx.clear_cache()
    res = {"model_dir": "~/.lmstudio/models/lmstudio-community/gemma-4-E4B-it-MLX-4bit", "load_s": time.perf_counter() - t0,
           "mlx": mx.__version__, "python": platform.python_version(), "step": STEP, "suffix": SUFFIX, "decode": DECODE,
           "active_mb_after_load": active_mb(), "runs": []}
    for L in lengths:
        for rep in range(reps):
            ids_all = tok.encode(text(1000 * L + rep, L * 2))
            prefix, suffix = ids_all[:L], ids_all[L:L + SUFFIX]
            assert len(prefix) == L and len(suffix) == SUFFIX
            r = {"L": L, "rep": rep}
            mx.clear_cache()
            mem0 = active_mb()
            cache = lm.make_cache()
            t = time.perf_counter(); prefill(lm, prefix, cache); r["recompute_prefill_s"] = time.perf_counter() - t
            r["active_mb_with_cache"] = active_mb(); r["kv_mb_in_memory_delta"] = r["active_mb_with_cache"] - mem0
            path = os.path.join(out_dir, f"kv_L{L}_r{rep}.safetensors")
            r["export_write_fsync_s"], r["file_bytes"], r["state_bytes"] = export(cache, path)
            del cache
            mx.clear_cache()
            r["active_mb_after_drop"] = active_mb()
            r["reclaimed_mb"] = r["active_mb_with_cache"] - r["active_mb_after_drop"]
            # warm read: immediately after the write (pages likely still in the unified buffer cache)
            blob, r["read_warm_s"] = read_bytes(path, nocache=False)
            # cold copy: rewrite the same bytes through an F_NOCACHE descriptor, fsync, then read with F_NOCACHE
            cold = path.replace(".safetensors", ".cold.safetensors")
            fd = os.open(cold, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            fcntl.fcntl(fd, F_NOCACHE, 1)
            t = time.perf_counter(); os.write(fd, blob); os.fsync(fd); r["write_nocache_fsync_s"] = time.perf_counter() - t
            os.close(fd)
            blob2, r["read_nocache_s"] = read_bytes(cold, nocache=True)
            assert blob == blob2
            del blob, blob2
            restored, r["restore_deserialize_s"] = restore_direct(cold)
            t = time.perf_counter(); lg_res = prefill(lm, suffix, restored); r["suffix_prefill_restored_s"] = time.perf_counter() - t
            r["greedy_restored"] = greedy(lm, restored, lg_res)
            del restored
            mx.clear_cache()
            # reference: recompute the prefix from scratch (the EVICT path), then the same suffix and decode
            ref = lm.make_cache()
            t = time.perf_counter(); prefill(lm, prefix, ref); r["recompute_prefill_again_s"] = time.perf_counter() - t
            t = time.perf_counter(); lg_ref = prefill(lm, suffix, ref); r["suffix_prefill_reference_s"] = time.perf_counter() - t
            r["max_abs_logit_delta_restored_vs_reference"] = float(mx.max(mx.abs(lg_res.astype(mx.float32) - lg_ref.astype(mx.float32))).item())
            r["argmax_equal_first_step"] = int(mx.argmax(lg_res, axis=-1).item()) == int(mx.argmax(lg_ref, axis=-1).item())
            r["greedy_reference"] = greedy(lm, ref, lg_ref)
            r["greedy_identical"] = r["greedy_restored"] == r["greedy_reference"]
            del ref
            mx.clear_cache()
            r["restore_cold_s"] = r["read_nocache_s"] + r["restore_deserialize_s"]
            r["offload_restore_total_s"] = r["export_write_fsync_s"] + r["restore_cold_s"]
            r["recompute_s"] = min(r["recompute_prefill_s"], r["recompute_prefill_again_s"])
            os.remove(path); os.remove(cold)
            res["runs"].append(r)
            print(json.dumps({k: v for k, v in r.items() if not k.startswith("greedy_r")}), flush=True)
    os.rmdir(out_dir)
    with open(out_path, "w") as f:
        json.dump(res, f, indent=1)


if __name__ == "__main__":
    main()
