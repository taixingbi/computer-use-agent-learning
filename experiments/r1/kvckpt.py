"""Paper B R1: a verified KV checkpoint that survives a process crash (Paper A's verified-restore discipline, made
cross-process: Paper A's DeltaStore keeps its manifest in memory and cannot be reopened by a new process).

Layout in <dir>: ckpt_<seq>.safetensors and MANIFEST.json (written tmp + fsync + rename, so it is replaced atomically).
The manifest keeps the newest two valid checkpoints. Each entry: file, sha256 of the file, KV fingerprint (sum of raw
16-bit words per layer, the P4-D2/D3 oracle), token count, and the agent's transcript at that point.

save(): writes the tensor file to a temp name, fsyncs it, calls the fault hook 'ckpt_write' (a memory-pressure
interruption here leaves a torn temp file that no manifest references), renames it, then replaces the manifest.
restore(verify=True): newest entry first; file sha256 and, after loading, the KV fingerprint must match; otherwise the
next older entry is tried; if none is valid -> (None, info) and the caller recomputes. verify=False is the positive
control: the newest entry is loaded with no check.
"""
from __future__ import annotations

import hashlib
import json
import os
import time


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _fsync_dir(d):
    fd = os.open(d, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def fingerprint(cache):
    import mlx.core as mx
    out = []
    for c in cache:
        k, v = c.state
        out.append([int(mx.view(k, mx.uint16).astype(mx.uint32).sum().item()),
                    int(mx.view(v, mx.uint16).astype(mx.uint32).sum().item())])
    return out


def read_manifest(d):
    p = os.path.join(d, "MANIFEST.json")
    if not os.path.exists(p):
        return {"entries": []}
    try:
        return json.load(open(p))
    except ValueError:
        return {"entries": []}


def _write_manifest(d, man):
    p = os.path.join(d, "MANIFEST.json"); tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(man, f); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, p); _fsync_dir(d)


def save(d, cache, n_tokens, transcript, hook=lambda point: None):
    """Returns {bytes, seconds, seq}."""
    import mlx.core as mx
    os.makedirs(d, exist_ok=True)
    t0 = time.perf_counter()
    man = read_manifest(d)
    seq = (man["entries"][0]["seq"] + 1) if man["entries"] else 1
    arrays = {}
    for i, c in enumerate(cache):
        k, v = c.state
        arrays[f"{i}.k"], arrays[f"{i}.v"] = k, v
    fp = fingerprint(cache)
    final = os.path.join(d, f"ckpt_{seq}.safetensors"); tmp = final + ".tmp.safetensors"
    mx.save_safetensors(tmp, arrays, metadata={"n_tokens": str(n_tokens)})
    with open(tmp, "rb+") as f:
        os.fsync(f.fileno())
    hook("ckpt_write")                       # memory-pressure interruption during checkpointing (scenario d)
    os.replace(tmp, final); _fsync_dir(d)
    entry = {"seq": seq, "file": os.path.basename(final), "sha256": _sha(final), "fp": fp, "n_tokens": n_tokens,
             "transcript": transcript, "t": time.time()}
    keep = [entry] + man["entries"][:1]
    _write_manifest(d, {"entries": keep})
    for e in man["entries"][1:]:             # drop checkpoints older than the newest two
        try:
            os.remove(os.path.join(d, e["file"]))
        except FileNotFoundError:
            pass
    return {"bytes": os.path.getsize(final), "seconds": time.perf_counter() - t0, "seq": seq}


def load_entry(d, e, verify=True, hook=lambda point: None):
    import mlx.core as mx
    import mlx_vlm.models.cache as C
    path = os.path.join(d, e["file"])
    if not os.path.exists(path):
        return None, "missing"
    if verify and _sha(path) != e["sha256"]:
        return None, "sha256 mismatch"
    try:
        arrays = mx.load(path)
    except Exception as ex:  # noqa: BLE001
        return None, f"load error {type(ex).__name__}"
    hook("restore")                          # memory-pressure interruption during restoration (scenario e)
    n = len(e["fp"])
    cache = [C.KVCache.from_state((arrays[f"{i}.k"], arrays[f"{i}.v"]), ()) for i in range(n)]
    mx.eval([c.state for c in cache])
    if verify and fingerprint(cache) != e["fp"]:
        return None, "fingerprint mismatch"
    return cache, "ok"


def restore(d, verify=True, hook=lambda point: None):
    """(cache, entry, info). Never raises for state problems."""
    t0 = time.perf_counter()
    man = read_manifest(d)
    tried = []
    for e in (man["entries"] if verify else man["entries"][:1]):
        cache, why = load_entry(d, e, verify, hook)
        tried.append({"seq": e["seq"], "result": why})
        if cache is not None:
            return cache, e, {"tried": tried, "seconds": time.perf_counter() - t0}
    return None, None, {"tried": tried, "seconds": time.perf_counter() - t0}


def damage(d, seed=0):
    """Positive control: flip bytes inside the tensor data of the newest checkpoint (header intact), as a torn or
    corrupted write that still loads."""
    import random
    man = read_manifest(d)
    path = os.path.join(d, man["entries"][0]["file"])
    size = os.path.getsize(path)
    with open(path, "rb+") as f:
        hdr = int.from_bytes(f.read(8), "little")
        r = random.Random(seed)
        for _ in range(64):
            off = 8 + hdr + r.randrange(max(1, size - 8 - hdr))
            f.seek(off); b = f.read(1); f.seek(off); f.write(bytes([b[0] ^ 0x5A]))
    return path
