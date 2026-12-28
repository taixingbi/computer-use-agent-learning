"""P4-D3 Phase A audit probe (docs/P4D3_PROTOCOL.md section 3): what mx.clear_cache() releases, whether live KV and
weights survive it, whether outputs change, whether the release is OS-visible, and whether a concurrent clear from
another thread corrupts anything (stress only; no policy clears concurrently).

  EPY experiments/p4d3/audit_probe.py <out.json>        (only through experiments/p4d3/run_p4d3.sh)
"""
from __future__ import annotations

import json
import os
import sys
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as C  # noqa: E402
import mlx.core as mx  # noqa: E402
import offload_cost as OC  # noqa: E402
import kvdelta as KD  # noqa: E402
from mlx_vlm import load  # noqa: E402

MiB = C.MiB


def snap(tag):
    p = C.RM.proc_mem(os.getpid()) or {}
    s = C.sample3(mx)
    return {"tag": tag, "active_mb": mx.get_active_memory() / MiB, "cache_mb": mx.get_cache_memory() / MiB,
            "peak_mb": mx.get_peak_memory() / MiB, "fp_mb": p.get("footprint_mb"), "rss_mb": p.get("resident_mb"),
            "used_nr_mb": s["used_nr_mb"], "avail_mb": s["avail_mb"], "pressure": s["pressure"], "swap_mb": s["swap_mb"]}


def ids_for(tok, seed, n):
    return tok.encode(OC.text(seed, n * 2))[:n]


def main():
    out_path = sys.argv[1]
    o = {"mlx_version": mx.__version__, "memory_limit_gb": mx.get_memory_limit() / 2**30,
         "device": {k: v for k, v in mx.device_info().items() if k != "device_name"}, "snaps": [], "checks": {}}
    o["snaps"].append(snap("before_load"))
    t = time.perf_counter()
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    o["load_s"] = time.perf_counter() - t
    o["snaps"].append(snap("loaded"))
    W0 = C.weights_fingerprint(mx, model)
    o["snaps"].append(snap("after_weights_fp"))
    st = C.MemStore(mx, lm)
    fpk = lambda sid: C.fingerprint(mx, st.s[sid]["cache"], KD._state)   # noqa: E731

    # 1. reference: two identical sessions, 1024 prefill + 32 decode, no clear
    ids = ids_for(tok, 7, 1024)
    st.extend("ref", ids); ref = st.decode("ref", 32); F_ref = fpk("ref")
    o["snaps"].append(snap("after_ref"))

    # 2. same session with clears between every step; plus a clear between prefill and decode
    st.extend("a", ids); r1 = C.clear(mx); F_a0 = fpk("a")
    toks = st.decode("a", 16); r2 = C.clear(mx); toks += st.decode("a", 16); r3 = C.clear(mx)
    F_a = fpk("a")
    o["checks"]["tokens_identical_with_clears"] = toks == ref
    o["checks"]["kv_fp_identical_with_clears"] = F_a == F_ref
    o["checks"]["clears"] = [r1, r2, r3]
    o["checks"]["cache_zero_after_clear"] = all(r["cache_after_mb"] == 0 for r in (r1, r2, r3))
    o["checks"]["active_unchanged_by_clear"] = all(abs(r["active_after_mb"] - r["active_before_mb"]) < 1e-6 for r in (r1, r2, r3))
    o["snaps"].append(snap("after_clear_seq"))

    # 3. weights intact after clears
    o["checks"]["weights_fp_identical"] = C.weights_fingerprint(mx, model) == W0

    # 4. concurrent-clear stress (audit only): another thread clears every 5 ms during prefill + decode
    sx = C.Stress(mx, 0.005); sx.start()
    err = None
    try:
        st.extend("b", ids); tb = st.decode("b", 32)
    except Exception as e:  # noqa: BLE001
        err = repr(e); tb = None
    sx.stop()
    o["checks"]["stress"] = {"n_clears": sx.n, "error": err, "tokens_identical": tb == ref,
                             "kv_fp_identical": (fpk("b") == F_ref) if tb is not None else None}
    for sid in ("a", "b"):
        st.evict(sid)

    # 5. growth: 12 new-session prefills of varying length, evicted after each, no clear; then the same with clears
    lens = [512, 1152, 768, 1024, 640, 1120, 896, 576, 1088, 704, 992, 832]
    for mode in ("noclear", "clear"):
        C.clear(mx); mx.reset_peak_memory()
        g = []
        for i, n in enumerate(lens):
            t = time.perf_counter()
            sid = f"g{mode}{i}"
            st.extend(sid, ids_for(tok, 100 + i, n)); st.decode(sid, 8)
            dt = time.perf_counter() - t
            st.evict(sid)
            rec = None
            if mode == "clear":
                rec = C.clear(mx)
            p = C.RM.proc_mem(os.getpid()) or {}
            g.append({"i": i, "n": n, "s": dt, "active_mb": mx.get_active_memory() / MiB,
                      "cache_mb": (rec["cache_before_mb"] if rec else mx.get_cache_memory() / MiB),
                      "peak_mb": mx.get_peak_memory() / MiB, "fp_mb": p.get("footprint_mb"), "clear": rec})
        o["checks"][f"growth_{mode}"] = g
    o["snaps"].append(snap("after_growth"))

    # 6. OS-visible release: grow the cache, wait, clear, wait, compare footprint / system used (non-reclaimable)
    for i, n in enumerate(lens[:6]):
        sid = f"h{i}"; st.extend(sid, ids_for(tok, 200 + i, n)); st.evict(sid)
    time.sleep(1.0)
    s0 = snap("grown"); r = C.clear(mx); time.sleep(1.0); s1 = snap("cleared_1s")
    o["checks"]["os_visible"] = {"before": s0, "after": s1, "clear": r,
                                 "fp_drop_mb": s0["fp_mb"] - s1["fp_mb"], "used_nr_drop_mb": s0["used_nr_mb"] - s1["used_nr_mb"],
                                 "cache_mb": r["cache_before_mb"]}

    # 7. does the cache shrink by itself when idle? (no external pressure)
    for i, n in enumerate(lens[:6]):
        sid = f"k{i}"; st.extend(sid, ids_for(tok, 300 + i, n)); st.evict(sid)
    idle = []
    for k in range(20):
        idle.append(snap(f"idle_{k}")); time.sleep(1.0)
    o["checks"]["idle_cache_trace"] = idle
    # 8. first prefill after a clear vs after no clear (reallocation cost), 4 alternations
    rl = []
    for k in range(4):
        for mode in ("warm", "cleared"):
            if mode == "cleared":
                C.clear(mx)
            sid = f"r{k}{mode}"; t = time.perf_counter()
            st.extend(sid, ids_for(tok, 400 + k, 1024)); dt = time.perf_counter() - t
            st.evict(sid)
            rl.append({"k": k, "mode": mode, "prefill_s": dt})
    o["checks"]["realloc"] = rl
    o["checks"]["weights_fp_identical_end"] = C.weights_fingerprint(mx, model) == W0
    st.evict("ref")
    C.clear(mx)
    o["snaps"].append(snap("end"))
    p = C.RM.proc_mem(os.getpid()) or {}
    o["proc_disk_written_mb"] = p.get("disk_written_mb")
    o["store_bytes_written"] = 0
    json.dump(o, open(out_path, "w"), indent=1, default=str)
    print("AUDIT", json.dumps({k: v for k, v in o["checks"].items() if isinstance(v, (bool, dict)) and k != "os_visible"}, default=str)[:1500])


if __name__ == "__main__":
    main()
