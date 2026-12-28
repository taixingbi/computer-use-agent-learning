"""P4-D4 Phase F2 (EXPLORATORY, after the primary results; protocol section 6.5): long contexts under fixed limits.

  EPY experiments/p4d4/longctx.py <out.json> [--configs C512,C256,C1024] [--max 12288]

Run only through experiments/p4d4/run_p4d4.sh (P4D4_PHASE=F). The default configuration is NOT run (its cache would
grow without bound at these lengths). Per configuration: clear, set the limit, one session grown in 1,024-token
extension steps from 512 tokens to 8,192, and on to --max while headroom allows. Before every step: stop if headroom <
6,144 MiB, or if headroom minus 1.5 x the previous step's temporary growth (peak - active before) < 4,608 MiB. Per step: time, MLX cache / active / peak, footprint,
headroom. Then 16 greedy tokens, compared across configurations at the same length. No files written.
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
import common4 as C  # noqa: E402
import wl4  # noqa: E402
import mlx.core as mx  # noqa: E402
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402

MiB = C.MiB
STOP_HEADROOM_MB = 6144.0


def main():
    out_path = sys.argv[1]
    cfgs = (sys.argv[sys.argv.index("--configs") + 1] if "--configs" in sys.argv else "C512,C256,C1024").split(",")
    mxlen = int(sys.argv[sys.argv.index("--max") + 1]) if "--max" in sys.argv else 12288
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    default_b = mx.get_memory_limit()
    tr = C.Tracker(mx); tr.start()
    th = C.ThermalSampler(); th.start()
    swap0 = C.RM.swap()["swap_used_mb"]
    W0 = C.weights_fingerprint(mx, model); C.clear(mx)
    out = {"configs": cfgs, "runs": [], "max": mxlen}
    try:
        for cfg in cfgs:
            C.clear(mx)
            prev = C.set_limit(mx, C.limit_bytes(cfg, default_b))
            st = C.MemStore(mx, lm)
            steps, stop = [], None
            n = 0
            while n < mxlen:
                hr = C.headroom_mb()
                grow = 1.5 * (steps[-1]["peak_mb"] - steps[-1]["active_before_mb"]) if steps else 0.0
                if hr < STOP_HEADROOM_MB or hr - grow < 4608.0:
                    stop = f"headroom {hr:.0f} MB (projected {hr - grow:.0f}) before step to {n + 1024}"; break
                a_before = mx.get_active_memory() / MiB
                add = 512 if n == 0 else 1024
                tag = f"{cfg}:{n + add}"; tr.set_tag(tag); mx.reset_peak_memory()
                t0 = time.perf_counter(); st.extend("L", wl4.text_ids(tok, 1000 + n, add)); mx.synchronize()
                dt = time.perf_counter() - t0
                tr.set_tag(None)
                n += add
                s = C.sample3(mx)
                steps.append({"to": n, "s": dt, "active_before_mb": a_before, "cache_mb": s["mx_cache_mb"], "active_mb": s["mx_active_mb"],
                              "peak_mb": mx.get_peak_memory() / MiB, "cache_max_mb": tr.stats(tag).get("cache_max_mb"),
                              "active_max_mb": tr.stats(tag).get("active_max_mb"), "fp_mb": s["fp_mb"],
                              "headroom_mb": s["headroom_mb"], "kv_mb": st.nbytes(st.s["L"]["cache"]) / MiB})
            t0 = time.perf_counter(); toks = st.decode("L", 16); dd = time.perf_counter() - t0
            st.drop_all(); C.clear(mx); C.set_limit(mx, prev)
            ok = C.weights_fingerprint(mx, model) == W0; C.clear(mx)
            out["runs"].append({"config": cfg, "steps": steps, "stop": stop, "len": n, "decode16_s": dd, "toks": toks,
                                "weights_ok": ok})
            print(cfg, "len", n, "stop", stop, "peak", max(x["peak_mb"] for x in steps), "weights_ok", ok, flush=True)
            json.dump(out, open(out_path, "w"), default=str)
            if C.RM.swap()["swap_used_mb"] - swap0 >= 256:
                out["session_stop"] = "swap"; break
            time.sleep(10)
    finally:
        tr.stop(); th.stop()
        mx.set_cache_limit(default_b)
        out["thermal"] = th.rows
        pm = C.RM.proc_mem(os.getpid()) or {}
        out["proc_disk_written_mb"] = pm.get("disk_written_mb")
        out["store_bytes_written"] = 0
        out["session_swap_growth_mb"] = C.RM.swap()["swap_used_mb"] - swap0
        json.dump(out, open(out_path, "w"), default=str)


if __name__ == "__main__":
    main()
