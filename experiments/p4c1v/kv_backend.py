"""P4-C1-V programmable KV-cache backend feasibility (docs/P4C1V_PROTOCOL.md section 12).

  python experiments/p4c1v/kv_backend.py audit                  capability audit of the installed llama-server
  python experiments/p4c1v/kv_backend.py poc [--reps 5]         save / restore / erase proof of concept

Backend: the llama.cpp server that LM Studio already ships (its llama.cpp engine extension), run as a separate,
temporary process on a local port, with LM Studio's models unloaded. No runtime file is modified; nothing is built or
forked. Model: one small public GGUF (Qwen2.5-0.5B-Instruct Q4_K_M) in a scratch directory (path in $KV_MODEL).

The server's own RAM prompt cache is disabled (--cache-ram 0) so that a "recompute" is a real prefill, and slot state
is saved only through the explicit slot API (POST /slots/{id}?action=save|restore|erase, enabled by --slot-save-path).
Absolute latencies of this backend and model are never compared with the MLX/LM Studio numbers; only within-backend
ratios are interpreted.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import mmap
import os
import random
import shutil
import signal
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.runtime import resource_monitor as R  # noqa: E402

BIN = Path(os.path.expanduser("~/.lmstudio/extensions/backends/llama.cpp-mac-arm64-apple-metal-advsimd-2.87.0/llama-server"))
MODEL = Path(os.environ.get("KV_MODEL", ""))
WORK = Path(os.environ.get("KV_WORK", str(ROOT / "results/p4c1v/backend/work")))
OUT = ROOT / "results" / "p4c1v" / "backend"
PORT = 18089
SIZES = (1024, 2048, 4096)
N_PRED = 16
WORDS = ("garden river ledger quiet harbor lantern copper meadow signal orchard winter canvas thread market "
         "pillar velvet compass ember glacier archive marble tide summit hollow beacon fabric crystal journal").split()

PROT_READ, MAP_SHARED, MS_INVALIDATE, MS_KILLPAGES = 0x1, 0x1, 0x2, 0x4
PAGE = mmap.PAGESIZE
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
    addr, size = _map(path)
    n = (size + PAGE - 1) // PAGE
    vec = ctypes.create_string_buffer(n)
    rc = libc.mincore(addr, size, vec)
    libc.munmap(addr, size)
    return None if rc != 0 else sum(b & 1 for b in vec.raw) / n


def make_cold(path):
    """Drop our own clean cached pages of the state file (the P4-C1 method) and verify with mincore."""
    before = resident_fraction(path)
    for flag in (MS_INVALIDATE, MS_KILLPAGES):
        addr, size = _map(path)
        libc.msync(addr, size, flag)
        libc.munmap(addr, size)
        if resident_fraction(path) == 0:
            break
    return {"resident_before": before, "resident_after": resident_fraction(path)}


def text(seed, n_words):
    r = random.Random(seed)
    return " ".join(r.choice(WORDS) for _ in range(n_words))


# ------------------------------------------------------------------ server
def call(method, path, body=None, timeout=600):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.loads(r.read() or b"null")
    return out, (time.perf_counter() - t0) * 1e3


def start(ctx=16384, n_parallel=2, extra=()):
    WORK.mkdir(parents=True, exist_ok=True)
    args = [str(BIN), "-m", str(MODEL), "-c", str(ctx), "-np", str(n_parallel), "--port", str(PORT), "--host", "127.0.0.1",
            "-ngl", "99", "--slot-save-path", str(WORK), "--cache-ram", "0", "--no-webui", "--seed", "1", *extra]
    log = open(WORK / "server.log", "w")
    p = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, cwd=str(BIN.parent))
    for _ in range(240):
        try:
            h, _ = call("GET", "/health", timeout=2)
            if (h or {}).get("status") == "ok":
                return p
        except Exception:
            pass
        if p.poll() is not None:
            raise RuntimeError(f"llama-server exited rc={p.returncode}")
        time.sleep(0.5)
    p.terminate()
    raise RuntimeError("llama-server did not become healthy")


def stop(p):
    if p and p.poll() is None:
        p.send_signal(signal.SIGTERM)
        try:
            p.wait(20)
        except subprocess.TimeoutExpired:
            p.kill()


def tokenize(s):
    return call("POST", "/tokenize", {"content": s})[0]["tokens"]


def prompt_of(n_tokens, seed):
    """A deterministic synthetic prompt (token ids) of exactly n_tokens."""
    ids = tokenize(text(seed, int(n_tokens * 1.2)))
    return ids[:n_tokens]


def complete(ids, slot):
    out, ms = call("POST", "/completion", {"prompt": ids, "n_predict": N_PRED, "temperature": 0, "top_k": 1, "id_slot": slot,
                                           "cache_prompt": True, "n_probs": 1, "return_tokens": True, "seed": 1})
    t = out.get("timings") or {}
    toks = out.get("tokens") or []
    probs = [p.get("top_logprobs", p.get("probs", [{}]))[0].get("logprob", None) if isinstance(p, dict) else None
             for p in out.get("completion_probabilities") or []]
    return {"tokens": toks, "content": out.get("content"), "prompt_n": t.get("prompt_n"), "prompt_ms": t.get("prompt_ms"),
            "predicted_n": t.get("predicted_n"), "client_ms": ms, "tokens_cached": out.get("tokens_cached"), "logprobs": probs}


def slot_action(slot, action, filename=None):
    body = {"filename": filename} if filename else {}
    out, ms = call("POST", f"/slots/{slot}?action={action}", body)
    return {"resp": out, "client_ms": ms}


def mem(p):
    m = R.proc_mem(p.pid) or {}
    return {k: m.get(k) for k in ("footprint_mb", "resident_mb", "disk_written_mb", "disk_read_mb")}


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# ------------------------------------------------------------------ audit
def audit():
    """Capability audit from the installed binary (help text and version) and a live probe of the endpoints."""
    hp = subprocess.run([str(BIN), "--help"], capture_output=True, text=True, timeout=60, cwd=str(BIN.parent))
    vp = subprocess.run([str(BIN), "--version"], capture_output=True, text=True, timeout=60, cwd=str(BIN.parent))
    help_txt = hp.stdout + hp.stderr
    flags = {f: f in help_txt for f in ("--slot-save-path", "--cache-ram", "--cache-idle-slots", "--kv-unified-per-slot", "--slots",
                                        "--parallel", "--ctx-size", "--cache-reuse", "--swa-full", "--ctx-checkpoints",
                                        "--kv-offload", "--cache-type-k")}
    manifest = json.loads((BIN.parent / "backend-manifest.json").read_text())
    p = start()
    try:
        slots, _ = call("GET", "/slots")
        props, _ = call("GET", "/props")
        probe = {"slots_n": len(slots or []), "slot_fields": sorted((slots or [{}])[0].keys()),
                 "props_fields": sorted((props or {}).keys()), "n_ctx_per_slot": (slots or [{}])[0].get("n_ctx")}
        e = slot_action(0, "erase")
        probe["erase_resp_fields"] = sorted((e["resp"] or {}).keys())
    finally:
        stop(p)
    out = {"binary": "LM Studio llama.cpp engine extension llama-server", "version": (vp.stdout + vp.stderr).strip().splitlines()[:2],
           "manifest_version": manifest.get("version"), "flags_in_help": flags, "probe": probe}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audit_probe.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


# ------------------------------------------------------------------ proof of concept
def poc(reps=5):
    OUT.mkdir(parents=True, exist_ok=True)
    if WORK.exists():
        shutil.rmtree(WORK)
    p = start()
    rows, iso, amp = [], [], {}
    try:
        m_idle = mem(p)
        # slot 1: an independent session kept resident for the isolation check
        other = prompt_of(1024, 777)
        ref1 = complete(other, 1)
        for n in SIZES:
            ids = prompt_of(n, 1000 + n)
            complete(prompt_of(256, 5), 0); slot_action(0, "erase")            # warm-up (discarded)
            for r in range(reps + 1):
                rec = {"n_tokens": n, "rep": r, "warmup": r == 0}
                slot_action(0, "erase")
                m0 = mem(p)
                fresh = complete(ids, 0)                                       # recompute (prefill from scratch)
                rec["recompute"] = {k: fresh[k] for k in ("prompt_n", "prompt_ms", "client_ms")}
                m1 = mem(p)
                fn = f"s0_{n}_{r}.bin"
                sv = slot_action(0, "save", fn)
                m2 = mem(p)
                path = WORK / fn
                rec["save"] = {"client_ms": sv["client_ms"], "resp": sv["resp"], "file_bytes": path.stat().st_size,
                               "proc_disk_written_mb": (m2["disk_written_mb"] or 0) - (m1["disk_written_mb"] or 0)}
                er = slot_action(0, "erase")
                m3 = mem(p)
                rec["erase"] = {"client_ms": er["client_ms"], "resp": er["resp"]}
                rec["mem"] = {"before_prefill": m0, "after_prefill": m1, "after_save": m2, "after_erase": m3,
                              "reclaimed_on_erase_mb": (m2["footprint_mb"] or 0) - (m3["footprint_mb"] or 0)}
                rec["cold"] = make_cold(path)
                rs = slot_action(0, "restore", fn)
                rec["restore"] = {"client_ms": rs["client_ms"], "resp": rs["resp"]}
                after = complete(ids, 0)                                       # continue from the restored state
                rec["after_restore"] = {k: after[k] for k in ("prompt_n", "prompt_ms", "client_ms")}
                rec["identical_tokens"] = after["tokens"] == fresh["tokens"] and len(fresh["tokens"]) == N_PRED
                lp = [abs(a - b) for a, b in zip(after["logprobs"], fresh["logprobs"]) if a is not None and b is not None]
                rec["max_abs_dlogprob"] = max(lp) if lp else None
                o1 = complete(other, 1)                                        # isolation: slot 1 untouched
                rec["isolation_identical"] = o1["tokens"] == ref1["tokens"]
                rec["isolation_prompt_n"] = o1["prompt_n"]
                rows.append(rec)
                print(n, r, "pre", round(fresh["prompt_ms"] or 0, 1), "save", round(sv["client_ms"], 1), "restore",
                      round(rs["client_ms"], 1), "cold", rec["cold"]["resident_after"], "ident", rec["identical_tokens"],
                      "reclaim", round(rec["mem"]["reclaimed_on_erase_mb"], 1), "iso", rec["isolation_identical"], flush=True)
                if r > 0:
                    path.unlink()                                             # keep the scratch small
        # repeated-save amplification: the same 4K state saved 5 times
        ids = prompt_of(4096, 1000 + 4096)
        slot_action(0, "erase"); complete(ids, 0)
        m_a = mem(p)
        files = []
        for k in range(5):
            fn = f"amp_{k}.bin"
            slot_action(0, "save", fn)
            files.append(WORK / fn)
        m_b = mem(p)
        sizes = [f.stat().st_size for f in files]
        amp = {"n_saves": 5, "file_bytes": sizes, "identical_files": len({sha(f) for f in files}) == 1,
               "proc_disk_written_mb": (m_b["disk_written_mb"] or 0) - (m_a["disk_written_mb"] or 0),
               "amplification_vs_one_state": ((m_b["disk_written_mb"] or 0) - (m_a["disk_written_mb"] or 0)) * 2**20 / max(1, sizes[0])}
        for f in files:
            f.unlink()
        # capacity: n_ctx per slot as reported
        slots, _ = call("GET", "/slots")
        cap = {"n_ctx_per_slot": [s.get("n_ctx") for s in slots or []], "server_args": {"ctx": 16384, "n_parallel": 2, "cache_ram_mib": 0}}
        m_end = mem(p)
    finally:
        stop(p)
    res = {"backend": "llama.cpp llama-server (LM Studio engine extension 2.87.0)", "model": MODEL.name,
           "model_bytes": MODEL.stat().st_size if MODEL.exists() else None, "reps": reps, "sizes": SIZES, "n_predict": N_PRED,
           "rows": rows, "amplification": amp, "capacity": cap, "mem_idle": m_idle, "mem_end": m_end,
           "isolation_reference_prompt_n": ref1["prompt_n"]}
    res["summary"] = summarize(rows)
    (OUT / "poc.json").write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res["summary"], indent=1, default=str))
    print(json.dumps(amp, indent=1))


def pool():
    """Capacity reclaim inside a fixed, shared KV pool: 2 slots over one unified 8,192-token pool. Slot 0 holds a
    5,000-token prefix; a 5,000-token request on slot 1 cannot fit beside it. Then slot 0 is saved and erased (OFFLOAD)
    and slot 1 is retried; finally slot 1 is erased and slot 0 restored. Outcomes are recorded as observed."""
    if WORK.exists():
        shutil.rmtree(WORK)
    p = start(ctx=8192, n_parallel=2, extra=("--kv-unified",))
    steps = []
    def step(name, f):
        t0 = time.perf_counter()
        try:
            r = f(); ok = True
        except urllib.error.HTTPError as e:
            r = {"http_status": e.code, "body": e.read()[:400].decode(errors="replace")}; ok = False
        except Exception as e:
            r = {"error": repr(e)[:300]}; ok = False
        steps.append({"step": name, "ok": ok, "ms": (time.perf_counter() - t0) * 1e3, "result": r, "mem": mem(p)})
        print(name, ok, str(r)[:160], flush=True)
        return r
    try:
        a, b = prompt_of(5000, 31), prompt_of(5000, 32)
        ref = step("slot0_prefill_5000", lambda: complete(a, 0))
        step("slot1_prefill_5000_while_slot0_resident", lambda: complete(b, 1))
        step("slot0_after_slot1_attempt", lambda: complete(a, 0))
        step("slot0_save", lambda: slot_action(0, "save", "pool_s0.bin"))
        step("slot0_erase", lambda: slot_action(0, "erase"))
        step("slot1_prefill_5000_after_offload", lambda: complete(b, 1))
        step("slot1_erase", lambda: slot_action(1, "erase"))
        step("slot0_restore", lambda: slot_action(0, "restore", "pool_s0.bin"))
        after = step("slot0_after_restore", lambda: complete(a, 0))
        res = {"steps": steps, "slot0_identical_after_restore": isinstance(after, dict) and isinstance(ref, dict)
               and after.get("tokens") == ref.get("tokens")}
    finally:
        stop(p)
    (OUT / "pool.json").write_text(json.dumps(res, indent=1, default=str))
    print("identical after restore", res["slot0_identical_after_restore"])


def summarize(rows):
    out = {}
    for n in SIZES:
        rs = [r for r in rows if r["n_tokens"] == n and not r["warmup"]]
        if not rs:
            continue
        md = lambda f: statistics.median(f(r) for r in rs)
        rt = lambda r: (r["restore"]["resp"] or {}).get("timings", {}).get("restore_ms")
        st = lambda r: (r["save"]["resp"] or {}).get("timings", {}).get("save_ms")
        out[str(n)] = {"n": len(rs),
                       "recompute_prompt_ms_median": md(lambda r: r["recompute"]["prompt_ms"] or 0),
                       "save_client_ms_median": md(lambda r: r["save"]["client_ms"]),
                       "save_server_ms_median": md(lambda r: st(r) or 0),
                       "restore_client_ms_median": md(lambda r: r["restore"]["client_ms"]),
                       "restore_server_ms_median": md(lambda r: rt(r) or 0),
                       "state_file_bytes_median": md(lambda r: r["save"]["file_bytes"]),
                       "proc_disk_written_mb_median": md(lambda r: r["save"]["proc_disk_written_mb"]),
                       "after_restore_prompt_n": sorted({r["after_restore"]["prompt_n"] for r in rs}),
                       "after_restore_prompt_ms_median": md(lambda r: r["after_restore"]["prompt_ms"] or 0),
                       "identical_all": all(r["identical_tokens"] for r in rs), "n_identical": sum(r["identical_tokens"] for r in rs),
                       "max_abs_dlogprob": max((r["max_abs_dlogprob"] or 0) for r in rs),
                       "cold_verified": sum(1 for r in rs if r["cold"]["resident_after"] == 0),
                       "reclaimed_on_erase_mb_median": md(lambda r: r["mem"]["reclaimed_on_erase_mb"]),
                       "isolation_all": all(r["isolation_identical"] for r in rs),
                       "restore_over_recompute": md(lambda r: r["restore"]["client_ms"]) / max(1e-9, md(lambda r: r["recompute"]["prompt_ms"] or 0))}
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    if not MODEL.exists():
        sys.exit("set KV_MODEL to the GGUF test model")
    if a[0] == "audit":
        audit()
    elif a[0] == "pool":
        pool()
    elif a[0] == "poc":
        poc(int(a[a.index("--reps") + 1]) if "--reps" in a else 5)
