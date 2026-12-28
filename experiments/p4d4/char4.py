"""P4-D4 Phase B (and Phase D correctness data): fixed-limit characterisation, closed loop
(docs/P4D4_PROTOCOL.md section 6.1).

  EPY experiments/p4d4/char4.py <out.json> [--configs default,C2048,C1024,C512,C256,C0] [--passes 2]

Run only through experiments/p4d4/run_p4d4.sh (P4D4_PHASE=B). One engine session; pass 1 in the listed order, pass 2
reversed. Per configuration: clear, set the limit at a safe point, run B1..B7, check the weights, restore default.
Segments: B1 normal turns, B2 repeated recompute, B3 long context (to 4,608 tokens in 1,024-token steps), B4 sequential
sessions, B5 KV export + 4 restore cycles, B6 interleaved decoding of 3 sessions, B7 repeated allocation/reuse.
Safety cap after every request / extension step: headroom < 5120 MiB or footprint > 13000 MiB -> safety clear
(recorded). Synthetic token content only; KV files only in a work dir under results/p4d4/char/, deleted per config.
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
import common4 as C  # noqa: E402
import wl4  # noqa: E402
import mlx.core as mx  # noqa: E402
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402

MiB = C.MiB
CAP_HEADROOM_MB, CAP_FP_MB = 5120.0, 13000.0
TURN, DEC = wl4.TURN, wl4.DECODE
B4_LENS = [512, 1152, 768, 1024, 640, 1088, 896, 576]
B7_LENS = [512, 768, 1024, 1280]
KVFP = lambda c: c.state  # noqa: E731


class Char:
    def __init__(self, lm, tok, smp, tr, work, default_b):
        self.lm, self.tok, self.smp, self.tr, self.work, self.default_b = lm, tok, smp, tr, work, default_b

    def ids(self, seed, n):
        return wl4.text_ids(self.tok, seed, n)

    # ------------------------------------------------------------------ helpers
    def cap(self, where):
        s = C.sample3(mx)
        if s["headroom_mb"] < CAP_HEADROOM_MB or s["fp_mb"] > CAP_FP_MB:
            r = C.clear(mx); r.update(where=where, headroom_mb=s["headroom_mb"], fp_mb=s["fp_mb"])
            self.caps.append(r)

    def req(self, seg, sid, kind, pre_fn, n_tok, dec=DEC):
        c0 = mx.get_cache_memory() / MiB
        t0 = time.perf_counter(); pre_fn(); mx.synchronize(); t1 = time.perf_counter()
        toks = self.st.decode(sid, dec) if dec else []
        t2 = time.perf_counter()
        r = {"seg": seg, "sid": sid, "kind": kind, "ttft_s": t1 - t0, "service_s": t2 - t0, "n_tokens": n_tok + dec,
             "toks": toks, "cache_before_mb": c0, "cache_after_mb": mx.get_cache_memory() / MiB,
             "active_after_mb": mx.get_active_memory() / MiB}
        self.recs.append(r)
        self.cap(f"{seg}:{sid}")
        return r

    def seg(self, name):
        if self.cur is not None:
            self.seg_end()
        self.cur = name
        self.tr.set_tag(f"{self.key}:{name}")
        self.smp.tags["seg"] = name
        mx.reset_peak_memory()
        self.seg_info[name] = {"t0": time.time(), "n0": len(self.smp.rows)}

    def seg_end(self):
        name = self.cur
        info = self.seg_info[name]
        mx.synchronize()
        info.update({"t1": time.time(), "peak_mb": mx.get_peak_memory() / MiB, "cache_end_mb": mx.get_cache_memory() / MiB,
                     "tracker": self.tr.stats(f"{self.key}:{name}")})
        info["n1"] = len(self.smp.rows)
        self.tr.set_tag(None)
        self.cur = None

    # ------------------------------------------------------------------ one configuration
    def run(self, cfg, pas):
        self.key = f"p{pas}:{cfg}"
        self.recs, self.caps, self.checks, self.seg_info, self.cur = [], [], {}, {}, None
        C.clear(mx)
        lim = C.limit_bytes(cfg, self.default_b) if cfg != "C0" else 0
        prev = C.set_limit(mx, lim)
        self.smp.tags.update({"config": cfg, "pass": pas})
        st = self.st = C.MemStore(mx, self.lm)
        work = os.path.join(self.work, self.key.replace(":", "_")); os.makedirs(work, exist_ok=True)
        err = None
        t_start = time.time()
        try:
            # B1 normal
            self.seg("B1_normal")
            self.req("B1_normal", "n1", "new", lambda: st.extend("n1", self.ids(11, 512 + TURN)), 512 + TURN)
            for k in range(10):
                self.req("B1_normal", "n1", "turn", lambda k=k: st.extend("n1", self.ids(100 + k, TURN)), TURN)
            # B2 recompute x3, each + a turn
            self.seg("B2_recompute")
            for k in range(3):
                n = len(st.s["n1"]["tokens"])
                st.evict("n1")
                self.req("B2_recompute", "n1", "recompute", lambda: st.recompute("n1"), n, dec=0)
                self.req("B2_recompute", "n1", "turn", lambda k=k: st.extend("n1", self.ids(200 + k, TURN)), TURN)
            fp_n1 = C.fingerprint(mx, st.s["n1"]["cache"], KVFP)
            # B3 long context
            self.seg("B3_long")
            ext = []
            t0 = time.perf_counter(); st.extend("L", self.ids(31, 512)); mx.synchronize()
            ext.append({"to": 512, "s": time.perf_counter() - t0, "cache_mb": mx.get_cache_memory() / MiB})
            self.cap("B3:512")
            for k in range(4):
                t0 = time.perf_counter(); st.extend("L", self.ids(32 + k, 1024)); mx.synchronize()
                ext.append({"to": 512 + 1024 * (k + 1), "s": time.perf_counter() - t0, "cache_mb": mx.get_cache_memory() / MiB,
                            "active_mb": mx.get_active_memory() / MiB})
                self.cap(f"B3:{512 + 1024 * (k + 1)}")
            toksL = st.decode("L", DEC)
            self.req("B3_long", "L", "turn", lambda: st.extend("L", self.ids(39, TURN)), TURN)
            self.checks["B3_ext"] = ext; self.checks["B3_decode_toks"] = toksL
            self.checks["B3_kv_mb"] = st.s["L"]["bytes"] / MiB
            st.evict("L")
            # B4 sequential sessions
            self.seg("B4_sequential")
            prev_sid = None
            for i, n in enumerate(B4_LENS):
                sid = f"s{i}"
                if prev_sid:
                    st.evict(prev_sid)
                self.req("B4_sequential", sid, "new", lambda sid=sid, n=n, i=i: st.extend(sid, self.ids(400 + i, n + TURN)), n + TURN)
                prev_sid = sid
            self.checks["K2_n1_live_fp_ok"] = C.fingerprint(mx, st.s["n1"]["cache"], KVFP) == fp_n1
            # B5 KV export + restore cycles
            self.seg("B5_restore")
            ex = {}
            for sid in ("n1", "s7"):
                p = os.path.join(work, f"{sid}.safetensors")
                ex[sid] = C.kv_export(st, sid, p); ex[sid]["path"] = p
                ex[sid]["tokens"] = list(st.s[sid]["tokens"])
                st.evict(sid)
            cyc = []
            for c in range(4):
                for sid in ("n1", "s7"):
                    rs = C.kv_restore(st, sid, ex[sid]["path"], ex[sid]["tokens"])
                    r = self.req("B5_restore", sid, "restore_turn", lambda sid=sid: st.extend(sid, self.ids(500, TURN)), TURN)
                    cyc.append({"c": c, "sid": sid, "restore_s": rs["restore_s"], "fp_ok": rs["fp"] == ex[sid]["fp"],
                                "toks": r["toks"]})
                    st.evict(sid)
            self.checks["B5_cycles"] = cyc
            self.checks["B5_file_bytes"] = sum(ex[s]["file_bytes"] for s in ex)
            for s in ex:
                os.remove(ex[s]["path"])
            # B6 interleaved decoding
            self.seg("B6_interleaved")
            for k in range(3):
                self.req("B6_interleaved", f"i{k}", "new", lambda k=k: st.extend(f"i{k}", self.ids(600 + k, 640)), 640, dec=0)
            il = {f"i{k}": [] for k in range(3)}
            t0 = time.perf_counter()
            for _ in range(24):
                for k in range(3):
                    il[f"i{k}"] += st.decode(f"i{k}", 1)
            self.checks["B6_decode_s"] = time.perf_counter() - t0
            self.checks["B6_toks"] = il
            for k in range(3):
                st.evict(f"i{k}")
            # B7 repeated allocation / reuse
            self.seg("B7_reuse")
            b7 = []
            for rep in range(4):
                for n in B7_LENS:
                    sid = f"r{n}_{rep}"
                    t0 = time.perf_counter(); st.extend(sid, self.ids(700 + n, n)); mx.synchronize(); t1 = time.perf_counter()
                    fp = C.fingerprint(mx, st.s[sid]["cache"], KVFP)
                    toks = st.decode(sid, 8)
                    b7.append({"rep": rep, "n": n, "prefill_s": t1 - t0, "fp": fp, "toks": toks,
                               "cache_mb": mx.get_cache_memory() / MiB})
                    st.evict(sid)
                    self.cap(f"B7:{sid}")
            self.checks["B7"] = b7
            self.seg_end()
        except Exception as e:  # noqa: BLE001
            import traceback
            err = traceback.format_exc()[-1500:]
            if self.cur:
                self.seg_end()
        finally:
            st.drop_all()
            C.clear(mx)
            C.set_limit(mx, prev)
            shutil.rmtree(work, ignore_errors=True)
        return {"config": cfg, "pass": pas, "limit_bytes": lim, "error": err, "records": self.recs, "caps": self.caps,
                "checks": self.checks, "segments": self.seg_info, "wall_s": time.time() - t_start}


def main():
    out_path = sys.argv[1]
    cfgs = (sys.argv[sys.argv.index("--configs") + 1] if "--configs" in sys.argv else "default,C2048,C1024,C512,C256,C0").split(",")
    passes = int(sys.argv[sys.argv.index("--passes") + 1]) if "--passes" in sys.argv else 2
    out_dir = os.path.dirname(os.path.abspath(out_path))
    work = os.path.join(out_dir, "work_char"); os.makedirs(work, exist_ok=True)
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    default_b = mx.get_memory_limit()
    smp = C.Sampler3(mx=mx); smp.start()
    tr = C.Tracker(mx); tr.start()
    swap0 = C.RM.swap()["swap_used_mb"]
    W0 = C.weights_fingerprint(mx, model); C.clear(mx)
    out = {"mlx_version": mx.__version__, "default_limit_bytes": default_b, "runs": [], "weights_fp_checks": [],
           "session_stop": None}
    ch = Char(lm, tok, smp, tr, work, default_b)
    try:
        for pas in range(1, passes + 1):
            order = cfgs if pas % 2 == 1 else list(reversed(cfgs))
            for cfg in order:
                res = ch.run(cfg, pas)
                ok = C.weights_fingerprint(mx, model) == W0; C.clear(mx)
                out["weights_fp_checks"].append({"config": cfg, "pass": pas, "ok": ok})
                out["runs"].append(res)
                print(pas, cfg, "reqs", len(res["records"]), "caps", len(res["caps"]), "err", bool(res["error"]),
                      "weights_ok", ok, "wall %.0f s" % res["wall_s"], flush=True)
                json.dump(out, open(out_path, "w"), default=str)
                sw = C.RM.swap()["swap_used_mb"] - swap0
                if sw >= 256.0 or C.sample3(mx)["pressure"] >= 4:
                    out["session_stop"] = {"after": f"{pas}:{cfg}", "swap_growth_mb": sw}
                    print("SESSION STOP", out["session_stop"], flush=True)
                    break
                time.sleep(5)
            if out["session_stop"]:
                break
    finally:
        smp.stop(); tr.stop()
        mx.set_cache_limit(default_b)
        out["samples"] = [{k: r.get(k) for k in ("t", "seg", "config", "pass", "headroom_mb", "fp_mb", "pressure", "swap_mb",
                                                 "avail_mb", "comp_mb", "mx_active_mb", "mx_cache_mb", "mx_peak_mb")}
                          for r in smp.rows]
        pm = C.RM.proc_mem(os.getpid()) or {}
        out["proc_disk_written_mb"] = pm.get("disk_written_mb")
        out["store_bytes_written"] = sum((r["checks"].get("B5_file_bytes") or 0) for r in out["runs"])
        out["session_swap_growth_mb"] = C.RM.swap()["swap_used_mb"] - swap0
        shutil.rmtree(work, ignore_errors=True)
        json.dump(out, open(out_path, "w"), default=str)


if __name__ == "__main__":
    main()
