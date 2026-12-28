"""P4-D5 Phase A runtime audit (docs/P4D5_PROTOCOL.md section 4). Small and bounded (<= 4,096-token states).

  EPY experiments/p4d5/audit5.py <out.json>     (only through experiments/p4d5/run_p4d5.sh)

Answers, on the installed runtime: (1) the cache limit is set before load and reads back; (2) which layers hold their
own KV (cache classes, counts, shapes); (3) KV bytes per state against context length (allocated vs logical);
(4) whether a branch of a state is a separate KV state (memory before and after its first write; parent intact);
(5) whether batched rows (genuinely concurrent inference) give the same greedy tokens as one row at a time;
(6) one verified offload / restore round trip through Store5 (fingerprint and continuation).
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common5 as C  # noqa: E402
import mlx.core as mx  # noqa: E402

PREV, BACK = C.set_limit_before_load(mx)            # before the model exists
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402
import wl4  # noqa: E402  (text_ids)

MiB = C.MiB
HEADROOM_STOP = 6144.0


def main():
    out_path = sys.argv[1]
    out = {"limit_prev_bytes": PREV, "limit_readback_bytes": BACK, "limit_bytes": C.LIMIT_B, "mlx": mx.__version__}
    out["before_load"] = C.mem_now(mx)
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    out["after_load"] = C.mem_now(mx)
    out["limit_readback_after_load"] = mx.set_cache_limit(C.LIMIT_B)
    work = os.path.join(os.path.dirname(out_path), "audit_work")
    st = C.Store5(lm, work, mode="compact")
    # (2) structure
    cache = lm.make_cache()
    out["cache_classes"] = [type(c).__name__ for c in cache]
    out["n_layers_total"] = len(lm.model.layers) if hasattr(lm, "model") else None
    del cache
    # (3) KV bytes against length (one state each, then dropped)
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
        shapes = [(type(c).__name__, list(c.keys.shape), str(c.keys.dtype)) for c in x.cache[:6]]
        st.decode(f"len{L}", 1)
        al1, lo1, _ = C.kv_bytes(x.cache)
        rows.append({"L": L, "prefill_s": t1 - t0, "kv_alloc_mb": al / MiB, "kv_logical_mb": lo / MiB,
                     "kv_alloc_after_1_decode_mb": al1 / MiB, "kv_logical_after_1_decode_mb": lo1 / MiB,
                     "layers_with_state": n, "active_delta_mb": (mx.get_active_memory() - a0) / MiB,
                     "peak_mb": mx.get_peak_memory() / MiB, "shapes_first6": shapes, "mem": C.mem_now(mx)})
        st.evict(f"len{L}"); del st.s[f"len{L}"]
    out["kv_vs_length"] = rows
    # (4) branching
    st.extend("par", wl4.text_ids(tok, 12, 2048)); mx.synchronize()
    fp_par = C4fp(st.s["par"].cache)
    a0 = mx.get_active_memory()
    st.branch("par", "br")
    a1 = mx.get_active_memory()
    st.extend("br", wl4.text_ids(tok, 13, 96)); mx.synchronize()
    a2 = mx.get_active_memory()
    out["branch"] = {"parent_kv_alloc_mb": C.kv_bytes(st.s["par"].cache)[0] / MiB,
                     "active_after_fork_delta_mb": (a1 - a0) / MiB, "active_after_first_write_delta_mb": (a2 - a0) / MiB,
                     "branch_kv_alloc_mb": C.kv_bytes(st.s["br"].cache)[0] / MiB,
                     "parent_fp_unchanged": C4fp(st.s["par"].cache) == fp_par}
    # branch continuation equals a fresh session with the same history (recompute oracle)
    tb, _ = st.decode("br", 16)
    st.session("ref").tokens = list(st.s["par"].tokens) + wl4.text_ids(tok, 13, 96)
    st.recompute("ref")
    tr, _ = st.decode("ref", 16)
    out["branch"]["tokens_equal_recompute"] = tb == tr
    for s_ in ("par", "br", "ref"):
        st.evict(s_); del st.s[s_]
    # (5) batched rows against single rows
    bat = []
    for B, L in ((2, 512), (4, 512), (2, 2048)):
        if C.mem_now(mx)["headroom_mb"] < HEADROOM_STOP:
            bat.append({"B": B, "L": L, "skipped": "headroom"}); continue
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
    out["batched"] = bat
    # (6) verified offload / restore round trip
    st.extend("rt", wl4.text_ids(tok, 14, 2048)); st.decode("rt", 4)
    fp0 = C4fp(st.s["rt"].cache)
    n, dto = st.offload("rt")
    ok, dtr, info = st.restore("rt")
    fp1 = C4fp(st.s["rt"].cache)
    st.extend("rt", wl4.text_ids(tok, 15, 96)); ta, _ = st.decode("rt", 16)
    st.session("rt_ref").tokens = list(st.s["rt"].tokens[:-16])
    st.recompute("rt_ref"); tb_, _ = st.decode("rt_ref", 16)
    out["roundtrip"] = {"bytes": n, "offload_s": dto, "restore_ok": ok, "restore_s": dtr, "info": info,
                        "fp_equal": fp0 == fp1, "continuation_equal_recompute": ta == tb_}
    out["store_bytes_written"] = st.bytes_written
    st.drop_all()
    shutil.rmtree(work, ignore_errors=True)
    out["end"] = C.mem_now(mx)
    pm = C.RM.proc_mem(os.getpid()) or {}
    out["proc_disk_written_mb"] = pm.get("disk_written_mb")
    json.dump(out, open(out_path, "w"), indent=1, default=str)
    print(json.dumps({k: out[k] for k in ("kv_vs_length", "branch", "batched", "roundtrip")}, default=str)[:3000])


def C4fp(cache):
    return C.C4.fingerprint(mx, cache, C.KVFP)


if __name__ == "__main__":
    main()
