"""P4-D6 Phase A audit (docs/P4D6_PROTOCOL.md section 3): the P4-D5 Phase A procedure on Qwen3-VL-8B, plus the
quantities the frozen rules need: T2k (2,048-token single-chunk prefill transient) and H0 (headroom after load).

  EPY experiments/p4d6/audit6.py <out.json>     (only through experiments/p4d6/run_p4d6.sh)

Differences from audit5.py: the model (env6.patch); the batched-rows probe is wrapped so an unsupported batched path
is recorded instead of aborting the audit (protocol D11); T2k is measured explicitly on a fresh 2,048-token state with
the allocator cache cleared first: T2k = MLX peak during the prefill - active memory before it.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
import traceback

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import env6  # noqa: E402

C, OC = env6.patch()
import mlx.core as mx  # noqa: E402

PREV, BACK = C.set_limit_before_load(mx)            # before the model exists
from mlx_vlm import load  # noqa: E402
import wl4  # noqa: E402

MiB = C.MiB
HEADROOM_STOP = 6144.0


def fp(cache):
    return C.C4.fingerprint(mx, cache, C.KVFP)


def main():
    out_path = sys.argv[1]
    out = {"limit_prev_bytes": PREV, "limit_readback_bytes": BACK, "limit_bytes": C.LIMIT_B, "mlx": mx.__version__,
           "model_dir": "~/.lmstudio/models/lmstudio-community/Qwen3-VL-8B-Instruct-MLX-4bit"}
    out["before_load"] = C.mem_now(mx)
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    mx.synchronize(); time.sleep(3)
    out["after_load"] = C.mem_now(mx)
    out["weights_active_mb"] = mx.get_active_memory() / MiB
    out["limit_readback_after_load"] = mx.set_cache_limit(C.LIMIT_B)
    W0 = C.C4.weights_fingerprint(mx, model)
    work = os.path.join(os.path.dirname(out_path), "audit_work")
    st = C.Store5(lm, work, mode="compact")
    # (2) structure
    cache = lm.make_cache()
    out["cache_classes"] = sorted({type(c).__name__ for c in cache})
    out["n_cache_objects"] = len(cache)
    out["n_layers_total"] = len(lm.model.layers) if hasattr(lm, "model") else None
    del cache
    # T2k: fresh 2,048-token state, cache cleared, single chunk
    mx.synchronize(); mx.clear_cache(); mx.reset_peak_memory()
    a0 = mx.get_active_memory()
    st.extend("t2k", wl4.text_ids(tok, 10, 2048)); mx.synchronize()
    out["t2k_mb"] = (mx.get_peak_memory() - a0) / MiB
    out["t2k_kv_mb"] = C.kv_bytes(st.s["t2k"].cache)[0] / MiB
    st.evict("t2k"); del st.s["t2k"]; mx.synchronize(); mx.clear_cache()
    # (3) KV bytes against length
    rows = []
    for L in (512, 1024, 2048, 4096):
        if C.mem_now(mx)["headroom_mb"] < HEADROOM_STOP:
            rows.append({"L": L, "skipped": "headroom"}); continue
        mx.reset_peak_memory()
        a0 = mx.get_active_memory()
        t0 = time.perf_counter()
        st.extend(f"len{L}", wl4.text_ids(tok, 11, L)); mx.synchronize()
        t1 = time.perf_counter()
        x = st.s[f"len{L}"]
        al, lo, n = C.kv_bytes(x.cache)
        shapes = [(type(c).__name__, list(c.keys.shape), str(c.keys.dtype)) for c in x.cache[:3]]
        st.decode(f"len{L}", 1)
        al1, lo1, _ = C.kv_bytes(x.cache)
        rows.append({"L": L, "prefill_s": t1 - t0, "kv_alloc_mb": al / MiB, "kv_logical_mb": lo / MiB,
                     "kv_alloc_after_1_decode_mb": al1 / MiB, "kv_logical_after_1_decode_mb": lo1 / MiB,
                     "layers_with_state": n, "active_delta_mb": (mx.get_active_memory() - a0) / MiB,
                     "peak_mb": mx.get_peak_memory() / MiB, "shapes_first3": shapes, "mem": C.mem_now(mx)})
        st.evict(f"len{L}"); del st.s[f"len{L}"]
    out["kv_vs_length"] = rows
    # (4) branching
    st.extend("par", wl4.text_ids(tok, 12, 2048)); mx.synchronize()
    fp_par = fp(st.s["par"].cache)
    a0 = mx.get_active_memory()
    st.branch("par", "br")
    a1 = mx.get_active_memory()
    st.extend("br", wl4.text_ids(tok, 13, 96)); mx.synchronize()
    a2 = mx.get_active_memory()
    out["branch"] = {"parent_kv_alloc_mb": C.kv_bytes(st.s["par"].cache)[0] / MiB,
                     "active_after_fork_delta_mb": (a1 - a0) / MiB, "active_after_first_write_delta_mb": (a2 - a0) / MiB,
                     "branch_kv_alloc_mb": C.kv_bytes(st.s["br"].cache)[0] / MiB,
                     "parent_fp_unchanged": fp(st.s["par"].cache) == fp_par}
    tb, _ = st.decode("br", 16)
    st.session("ref").tokens = list(st.s["par"].tokens) + wl4.text_ids(tok, 13, 96)
    v0 = st.s["ref"].version
    st.recompute("ref")
    out["recompute_bumps_version"] = st.s["ref"].version == v0 + 1          # D7 check on the real store
    tr, _ = st.decode("ref", 16)
    out["branch"]["tokens_equal_recompute"] = tb == tr
    for s_ in ("par", "br", "ref"):
        st.evict(s_); del st.s[s_]
    # (5) batched rows against single rows (D11: recorded, never fatal)
    bat, ok_all = [], True
    for B, L in ((2, 512), (2, 2048)):
        if C.mem_now(mx)["headroom_mb"] < HEADROOM_STOP:
            bat.append({"B": B, "L": L, "skipped": "headroom"}); continue
        try:
            ids = [wl4.text_ids(tok, 100 + j, L) for j in range(B)]
            single = []
            for j in range(B):
                cch, last = C.batch_prefill(lm, mx, [ids[j]])
                single.append(C.batch_decode(lm, mx, cch, last, 16)[0]); del cch, last
            mx.reset_peak_memory()
            cch, last = C.batch_prefill(lm, mx, ids, step=max(256, 2048 // B))
            al, lo, _ = C.kv_bytes(cch)
            multi = C.batch_decode(lm, mx, cch, last, 16)
            bat.append({"B": B, "L": L, "rows_equal": [multi[j] == single[j] for j in range(B)],
                        "first_divergence": [next((i for i, (a, b) in enumerate(zip(multi[j], single[j])) if a != b), None) for j in range(B)],
                        "kv_alloc_mb": al / MiB, "peak_mb": mx.get_peak_memory() / MiB})
            del cch, last
        except Exception as e:  # noqa: BLE001
            ok_all = False
            bat.append({"B": B, "L": L, "error": repr(e), "tb": traceback.format_exc()[-1500:]})
        mx.synchronize(); mx.clear_cache()
    out["batched"] = bat
    out["batched_ok"] = ok_all
    # (6) verified offload / restore round trip
    st.extend("rt", wl4.text_ids(tok, 14, 2048)); st.decode("rt", 4)
    fp0 = fp(st.s["rt"].cache)
    n, dto = st.offload("rt")
    ok, dtr, info = st.restore("rt")
    fp1 = fp(st.s["rt"].cache)
    st.extend("rt", wl4.text_ids(tok, 15, 96)); ta, _ = st.decode("rt", 16)
    st.session("rt_ref").tokens = list(st.s["rt"].tokens[:-16])
    st.recompute("rt_ref"); tb_, _ = st.decode("rt_ref", 16)
    out["roundtrip"] = {"bytes": n, "offload_s": dto, "restore_ok": ok, "restore_s": dtr, "info": info,
                        "fp_equal": fp0 == fp1, "continuation_equal_recompute": ta == tb_}
    # (6b) a delta round trip (base + 1 delta), the path OFF policies use for dirty re-offloads
    st.extend("rt", wl4.text_ids(tok, 16, 256)); st.decode("rt", 4)
    fp2 = fp(st.s["rt"].cache)
    n2, _ = st.offload("rt")
    ok2, _, info2 = st.restore("rt")
    out["roundtrip_delta"] = {"bytes": n2, "restore_ok": ok2, "info": info2, "fp_equal": fp(st.s["rt"].cache) == fp2}
    out["store_bytes_written"] = st.bytes_written
    st.drop_all()
    shutil.rmtree(work, ignore_errors=True)
    out["weights_ok"] = C.C4.weights_fingerprint(mx, model) == W0
    out["end"] = C.mem_now(mx)
    pm = C.RM.proc_mem(os.getpid()) or {}
    out["proc_disk_written_mb"] = pm.get("disk_written_mb")
    json.dump(out, open(out_path, "w"), indent=1, default=str)
    print(json.dumps({k: out.get(k) for k in ("cache_classes", "n_cache_objects", "weights_active_mb", "t2k_mb",
                                              "kv_vs_length", "branch", "batched_ok", "roundtrip", "roundtrip_delta",
                                              "recompute_bumps_version")}, default=str)[:4000])


if __name__ == "__main__":
    main()
