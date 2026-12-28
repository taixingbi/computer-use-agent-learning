"""P4-D4 Phase A audit probe (docs/P4D4_PROTOCOL.md section 3): what mx.set_cache_limit() does in the installed MLX.

  EPY experiments/p4d4/audit_probe.py <out.json>      (only through experiments/p4d4/run_p4d4.sh, P4D4_PHASE=A)

Questions (brief section 3): Q1 cached vs total; Q2 active / weights / live KV excluded; Q3 settable before model
initialisation; Q4 synchronisation; Q5 minimum value; Q6 enforcement in prefill / decode / KV restore; Q7 transient
overshoot; Q8 process-local.

Bounded by design (P4-D3 lesson): the only stage that runs with the default (unbounded) cache grows it by at most
~3 prefills and clears between stages; every stage is skipped / stopped if system headroom < SAFE_MB. Weight
fingerprints are sliced (32 MB). KV state files go to a work dir under results/p4d4/audit/ and are deleted.
Synthetic token content only.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common4 as C  # noqa: E402
import mlx.core as mx  # noqa: E402
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402

MiB = C.MiB
SAFE_MB = 5120.0          # stop a stage below this system headroom (guard elsewhere is 4096)
CHILD = ("import mlx.core as mx, json; d=mx.set_cache_limit(0); "
         "print(json.dumps({'child_default_cache_limit': d, 'child_memory_limit': mx.get_memory_limit(), "
         "'child_after_set0': mx.set_cache_limit(d)}))")


def ids_for(tok, seed, n):
    return tok.encode(OC.text(seed, n * 2))[:n]


def child():
    r = subprocess.run([sys.executable, "-c", CHILD], capture_output=True, text=True, timeout=60)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return {"error": r.stderr[-500:]}


def snap(tag):
    s = C.sample3(mx)
    return {"tag": tag, "active_mb": s["mx_active_mb"], "cache_mb": s["mx_cache_mb"], "peak_mb": s["mx_peak_mb"],
            "fp_mb": s["fp_mb"], "headroom_mb": s["headroom_mb"], "swap_mb": s["swap_mb"], "pressure": s["pressure"]}


def main():
    out_path = sys.argv[1]
    work = os.path.join(os.path.dirname(os.path.abspath(out_path)), "work_audit")
    os.makedirs(work, exist_ok=True)
    o = {"mlx_version": mx.__version__, "device": {k: v for k, v in mx.device_info().items() if k != "device_name"},
         "memory_limit_bytes": mx.get_memory_limit(), "q": {}, "snaps": [], "stages": []}
    tr = C.Tracker(mx); tr.start()
    try:
        # Q8 (part 1) + Q3: a child process sees the default; then set our limit BEFORE loading the model.
        o["q"]["child_before"] = child()
        o["snaps"].append(snap("before_load"))
        default = mx.set_cache_limit(512 * MiB)
        o["q"]["default_cache_limit_bytes"] = default
        o["q"]["default_equals_memory_limit"] = default == mx.get_memory_limit()
        tr.set_tag("load_under_512")
        t = time.perf_counter()
        model, proc = load(OC.MODEL_DIR)
        lm = model.language_model
        tok = getattr(proc, "tokenizer", proc)
        mx.eval(model.parameters())
        o["load_s"] = time.perf_counter() - t
        o["snaps"].append(snap("loaded_under_512"))
        o["q"]["load_under_512"] = tr.stats("load_under_512")
        o["q"]["returns_previous"] = mx.set_cache_limit(512 * MiB) == 512 * MiB
        # Q8 (part 2): while our limit is 512 MiB, a child still sees the default, and our limit is unchanged after.
        o["q"]["child_while_parent_512"] = child()
        o["q"]["parent_limit_after_child_bytes"] = mx.set_cache_limit(512 * MiB)
        # Q5: minimum and invalid values
        mins = {}
        for v in (0, 1, 4096):
            try:
                mx.set_cache_limit(v); mins[str(v)] = "accepted"
            except Exception as e:  # noqa: BLE001
                mins[str(v)] = repr(e)
        for v in (-1, 2**70):
            try:
                mx.set_cache_limit(v); mins[str(v)] = "accepted"
            except Exception as e:  # noqa: BLE001
                mins[str(v)] = type(e).__name__ + ": " + str(e)[:120]
        o["q"]["values"] = mins
        mx.set_cache_limit(default)
        W0 = C.weights_fingerprint(mx, model)
        C.clear(mx)
        o["snaps"].append(snap("after_weights_fp"))
        st = C.MemStore(mx, lm)

        # Q1 / Q7 lazy enforcement: grow the cache under the default limit (3 prefills, bounded), lower the limit,
        # read the cache before and after the next allocations.
        lz = {"grow": []}
        for i, n in enumerate((640, 960, 1152)):
            if C.headroom_mb() < SAFE_MB + 2048:
                lz["stopped"] = "headroom"; break
            sid = f"z{i}"; st.extend(sid, ids_for(tok, 50 + i, n)); st.decode(sid, 4); st.evict(sid)
            lz["grow"].append({"n": n, "cache_mb": mx.get_cache_memory() / MiB, "active_mb": mx.get_active_memory() / MiB})
        mx.synchronize()
        lz["cache_before_set_mb"] = mx.get_cache_memory() / MiB
        a0 = mx.get_active_memory() / MiB
        fp0 = snap("lazy_before")
        lz["prev"] = mx.set_cache_limit(256 * MiB)
        lz["cache_right_after_set_mb"] = mx.get_cache_memory() / MiB
        time.sleep(0.5)
        lz["cache_0p5s_after_set_no_alloc_mb"] = mx.get_cache_memory() / MiB
        x = mx.zeros((16,), dtype=mx.float32); mx.eval(x)          # tiny allocation (heap path, < 256 bytes)
        lz["cache_after_tiny_alloc_mb"] = mx.get_cache_memory() / MiB
        y = mx.zeros((4 * MiB // 4,), dtype=mx.float32); mx.eval(y)   # 4 MiB allocation (device path)
        lz["cache_after_4mib_alloc_mb"] = mx.get_cache_memory() / MiB
        lz["active_change_mb"] = mx.get_active_memory() / MiB - a0
        del x, y
        time.sleep(0.5)
        lz["os_before"] = fp0; lz["os_after"] = snap("lazy_after")
        o["stages"].append({"name": "lazy_enforcement", **lz})
        mx.set_cache_limit(default); C.clear(mx)

        # Q6 / Q7 / Q2: enforcement per phase, and correctness against a reference, for each limit.
        # REF = installed default, with a clear between stages (clears are proven output-neutral, P4-D3).
        plan = [("default", default), ("C1024", 1024 * MiB), ("C256", 256 * MiB), ("C0", 0)]
        ref = None
        for name, L in plan:
            C.clear(mx); mx.set_cache_limit(L); mx.reset_peak_memory()
            rec = {"name": name, "limit_mb": L / MiB, "phases": {}, "skipped": None}
            toks = {}

            def phase(p, fn, need=0.0):
                if C.headroom_mb() < SAFE_MB + need:
                    rec["skipped"] = rec["skipped"] or f"headroom before {p}"
                    return None
                tag = f"{name}:{p}"; tr.set_tag(tag)
                mx.reset_peak_memory(); t0 = time.perf_counter()
                v = fn()
                mx.synchronize()
                dt = time.perf_counter() - t0
                tr.set_tag(None)
                s = tr.stats(tag)
                rec["phases"][p] = {"s": dt, "cache_max_mb": s.get("cache_max_mb"), "active_max_mb": s.get("active_max_mb"),
                                    "peak_mb": mx.get_peak_memory() / MiB, "cache_end_mb": mx.get_cache_memory() / MiB,
                                    "active_end_mb": mx.get_active_memory() / MiB, "n_reads": s.get("n"),
                                    "fp_mb": (C.RM.proc_mem(os.getpid()) or {}).get("footprint_mb"),
                                    "headroom_mb": C.headroom_mb()}
                if name == "default":
                    C.clear(mx)
                return v

            sid = f"s_{name}"
            phase("prefill1024", lambda: st.extend(sid, ids_for(tok, 7, 1024)))
            toks["decode32"] = phase("decode32", lambda: st.decode(sid, 32))
            fpa = C.fingerprint(mx, st.s[sid]["cache"], lambda c: c.state)
            toks["kv_fp_after_decode"] = fpa
            phase("extend_to_4096", lambda: st.extend(sid, ids_for(tok, 8, 3072 - 32)), need=(5120.0 if name == "default" else 0.0))
            toks["decode16_long"] = phase("decode16_long", lambda: st.decode(sid, 16))
            n_hist = len(st.s[sid]["tokens"])
            path = os.path.join(work, f"{sid}.safetensors")
            ex = phase("kv_export", lambda: C.kv_export(st, sid, path))
            st.evict(sid)
            rs = phase("kv_restore", lambda: C.kv_restore(st, sid, path, st.s[sid]["tokens"]))
            rec["restore_fp_ok"] = (rs is not None and ex is not None and rs["fp"] == ex["fp"])
            rec["file_bytes"] = os.path.getsize(path) if os.path.exists(path) else None
            phase("turn_after_restore", lambda: st.extend(sid, ids_for(tok, 9, 96)))
            toks["decode16_after_restore"] = phase("decode16_after_restore", lambda: st.decode(sid, 16))
            st.evict(sid)
            phase("recompute", lambda: st.recompute(sid))
            toks["kv_fp_after_recompute"] = C.fingerprint(mx, st.s[sid]["cache"], lambda c: c.state)
            st.evict(sid); del st.s[sid]
            if os.path.exists(path):
                os.remove(path)
            rec["n_hist"] = n_hist
            rec["tokens"] = toks
            if ref is None:
                ref = toks
            rec["identical_to_default"] = {k: toks.get(k) == ref.get(k) for k in ref}
            rec["weights_fp_ok"] = C.weights_fingerprint(mx, model) == W0
            o["stages"].append(rec)
            mx.set_cache_limit(default)

        # Q4: change the limit from another thread every 5 ms during inference (stress only, not a policy).
        C.clear(mx)
        stop = threading.Event(); nset = [0]

        def flip():
            vals = (0, 256 * MiB, 1024 * MiB, default)
            while not stop.is_set():
                mx.set_cache_limit(vals[nset[0] % 4]); nset[0] += 1; stop.wait(0.005)
        th = threading.Thread(target=flip, daemon=True); th.start()
        err = None
        try:
            st.extend("q4", ids_for(tok, 7, 1024)); tq = st.decode("q4", 32)
        except Exception as e:  # noqa: BLE001
            err = repr(e); tq = None
        stop.set(); th.join(5)
        mx.set_cache_limit(default)
        o["q"]["concurrent_set_stress"] = {"n_sets": nset[0], "error": err, "tokens_identical": tq == ref["decode32"]}
        st.drop_all(); C.clear(mx)
        o["q"]["weights_fp_ok_end"] = C.weights_fingerprint(mx, model) == W0
        C.clear(mx)
        o["snaps"].append(snap("end"))
    finally:
        tr.stop()
        shutil.rmtree(work, ignore_errors=True)
        p = C.RM.proc_mem(os.getpid()) or {}
        o["proc_disk_written_mb"] = p.get("disk_written_mb")
        o["store_bytes_written"] = sum(s.get("file_bytes") or 0 for s in o["stages"] if isinstance(s, dict))
        json.dump(o, open(out_path, "w"), indent=1, default=str)
    print("AUDIT", json.dumps(o["q"], default=str)[:3000])
    for s in o["stages"]:
        print(s.get("name"), json.dumps({k: v for k, v in s.items() if k in ("skipped", "restore_fp_ok", "identical_to_default", "weights_fp_ok")}, default=str))


if __name__ == "__main__":
    main()
