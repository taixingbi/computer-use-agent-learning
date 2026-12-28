"""P4-D3 Phase B allocator characterisation (docs/P4D3_PROTOCOL.md section 5).

  EPY experiments/p4d3/char.py <out.json> --seed N        (only through experiments/p4d3/run_p4d3.sh)

One engine session, default MLX allocator (no proactive clearing inside a segment), segments in a fixed order:
  S0 idle      loaded model, no work                                    30 s
  S1 normal    3 resident sessions, round-robin turns (96 prefill + 16 decode)   60 s
  S2 recompute one session's history re-prefilled from scratch, history grows each time   60 s
  S3 restore   KV state of 2 sessions saved once (safetensors), then load -> eval -> fingerprint -> drop  10 cycles
  S4 sequential a new session per request (prefix 512..1152), evicted after   60 s
  S5 interleave 2 sessions decoded token-by-token alternately (bounded "concurrency": one Metal queue)   40 s
  S6 external  cache grown to >= 4 GiB, then idle under a co-tenant 1024 -> 2048 -> 3072 MiB (20 s each)
  S7 mixed     the Phase C/D trace generator, closed loop                 60 s  (service time for the frozen gap rule)
Each segment starts from a measured clear (its release is a clear record). SAFETY CAP inside a segment (Amendment 1): if
headroom (total - non-reclaimable) < 4096 MiB or own footprint > 14000 MiB, the cache is cleared at once and recorded as a safety clear.
S6 guard: available < 3072 MiB, pressure >= 2 for > 5 s, or swap growth >= 64 MiB -> co-tenant released, clear.
Synthetic token content only. S3 writes 2 small state files in this run's work dir, deleted at the end.
"""
from __future__ import annotations

import json
import os
import random
import shutil
import sys
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as C  # noqa: E402
import wl as TR  # noqa: E402
import mlx.core as mx  # noqa: E402
import offload_cost as OC  # noqa: E402
import kvdelta as KD  # noqa: E402
from mlx_vlm import load  # noqa: E402
from adaptive_memory.runtime.mem_workload import BackgroundWorkload  # noqa: E402

MiB = C.MiB
CAP_HEADROOM_MB, CAP_FP_MB = 4096.0, 14000.0          # Amendment 1 (was: available < 4096, fp > 15000)


class Run:
    def __init__(self, seed, out_dir):
        self.seed, self.out_dir = seed, out_dir
        self.rng = random.Random(5000 + seed)
        self.clears, self.reqs, self.segs = [], [], []
        self.safety = []

    def ids(self, n):
        return self.tok.encode(OC.text(self.rng.randrange(10**6), n * 2))[:n]

    def last(self):
        return self.smp.rows[-1] if self.smp.rows else C.sample3(mx)

    def cap(self, seg):
        s = C.sample3(mx)
        if s["headroom_mb"] < CAP_HEADROOM_MB or s["fp_mb"] > CAP_FP_MB:
            r = C.clear(mx); r.update(reason="safety_cap", seg=seg, avail_mb=s["avail_mb"], headroom_mb=s["headroom_mb"]); self.clears.append(r)
            self.safety.append(r)
            return True
        return False

    def seg_start(self, name):
        r = C.clear(mx); r.update(reason="segment_start", seg=name); self.clears.append(r)
        mx.reset_peak_memory()
        self.smp.tags["seg"] = name
        self.t_seg = time.time()
        return r

    def seg_end(self, name, extra=None):
        d = {"seg": name, "t0": self.t_seg, "t1": time.time(), "cache_end_mb": mx.get_cache_memory() / MiB,
             "active_end_mb": mx.get_active_memory() / MiB, "peak_mb": mx.get_peak_memory() / MiB,
             "fp_end_mb": (C.RM.proc_mem(os.getpid()) or {}).get("footprint_mb")}
        if extra:
            d.update(extra)
        self.segs.append(d)

    def req(self, seg, sid, kind, n_pre, fn):
        c0 = mx.get_cache_memory() / MiB
        t = time.time()
        fn()
        t1 = time.time()
        toks = self.st.decode(sid, TR.DECODE)
        t2 = time.time()
        self.reqs.append({"seg": seg, "sid": sid, "kind": kind, "n_pre": n_pre, "ttft": t1 - t, "done": t2 - t,
                          "cache_before_mb": c0, "cache_after_mb": mx.get_cache_memory() / MiB,
                          "active_mb": mx.get_active_memory() / MiB, "toks": toks})

    def main(self, out_path):
        model, proc = load(OC.MODEL_DIR)
        self.lm = model.language_model
        self.tok = getattr(proc, "tokenizer", proc)
        self.st = st = C.MemStore(mx, self.lm)
        self.smp = C.Sampler3(mx=mx); self.smp.start()
        self.gpu = C.GpuSampler(); self.gpu.start()
        w = None                       # Amendment 1: the co-tenant is started fresh at S6 (its swap reference = S6 start)
        work = os.path.join(self.out_dir, f"work_char_{self.seed}")
        os.makedirs(work, exist_ok=True)
        W0 = C.weights_fingerprint(mx, model)
        out = {"seed": self.seed}
        try:
            # S0 idle
            self.seg_start("S0_idle"); time.sleep(30); self.seg_end("S0_idle")
            # S1 normal
            self.seg_start("S1_normal")
            for k in range(3):
                n = 1024; self.req("S1_normal", f"n{k}", "new", n, lambda k=k, n=n: st.extend(f"n{k}", self.ids(n)))
            k = 0
            while time.time() - self.t_seg < 60:
                sid = f"n{k % 3}"; self.req("S1_normal", sid, "turn", TR.TURN, lambda sid=sid: st.extend(sid, self.ids(TR.TURN)))
                k += 1; self.cap("S1_normal")
            self.seg_end("S1_normal")
            # S2 recompute (session n0's history grows by a turn each cycle)
            self.seg_start("S2_recompute")
            while time.time() - self.t_seg < 60:
                st.extend("n0", self.ids(TR.TURN)); st.decode("n0", TR.DECODE)
                st.evict("n0")
                self.req("S2_recompute", "n0", "recompute", len(st.s["n0"]["tokens"]), lambda: st.recompute("n0"))
                self.cap("S2_recompute")
                if len(st.s["n0"]["tokens"]) > 3000:
                    break
            self.seg_end("S2_recompute", {"final_tokens": len(st.s["n0"]["tokens"])})
            # S3 restore: save KV of n1, n2 once; then 10 load cycles each, no clear
            self.seg_start("S3_restore")
            fps, files = {}, {}
            for sid in ("n1", "n2"):
                arrs = {}
                for li, c in enumerate(st.s[sid]["cache"]):
                    k_, v_ = KD._state(c)
                    if k_ is not None:
                        arrs[f"k{li}"] = k_; arrs[f"v{li}"] = v_
                files[sid] = os.path.join(work, f"{sid}.safetensors")
                mx.save_safetensors(files[sid], arrs)
                fps[sid] = sum(int(mx.view(a, mx.uint16).astype(mx.uint32).sum().item()) for a in arrs.values())
            cyc = []
            for i in range(10):
                for sid in ("n1", "n2"):
                    t = time.perf_counter(); a = mx.load(files[sid]); mx.eval(list(a.values()))
                    dt = time.perf_counter() - t
                    ok = sum(int(mx.view(x, mx.uint16).astype(mx.uint32).sum().item()) for x in a.values()) == fps[sid]
                    del a
                    cyc.append({"i": i, "sid": sid, "load_s": dt, "fp_ok": ok, "cache_mb": mx.get_cache_memory() / MiB})
                self.cap("S3_restore")
            self.seg_end("S3_restore", {"cycles": cyc, "file_bytes": sum(os.path.getsize(f) for f in files.values())})
            store_bytes = sum(os.path.getsize(f) for f in files.values())
            # S4 sequential sessions
            self.seg_start("S4_sequential")
            lens = TR.PREFIX_LENS
            k = 0
            while time.time() - self.t_seg < 60:
                n = lens[self.rng.randrange(len(lens))]; sid = f"q{k}"
                self.req("S4_sequential", sid, "new", n, lambda sid=sid, n=n: st.extend(sid, self.ids(n)))
                st.evict(sid); k += 1
                self.cap("S4_sequential")
            self.seg_end("S4_sequential", {"n": k})
            # S5 interleaved decode of two sessions
            self.seg_start("S5_interleave")
            for sid in ("i0", "i1"):
                st.extend(sid, self.ids(768))
            nt, t = 0, time.time()
            while time.time() - self.t_seg < 40:
                for sid in ("i0", "i1"):
                    st.decode(sid, 1); nt += 1
                if len(st.s["i0"]["tokens"]) > 1500:
                    for sid in ("i0", "i1"):
                        st.evict(sid); st.s.pop(sid); st.extend(sid, self.ids(768))
                self.cap("S5_interleave")
            self.seg_end("S5_interleave", {"tokens": nt, "tok_s": nt / (time.time() - t)})
            for sid in ("i0", "i1"):
                st.evict(sid)
            # S6 external competition with a grown cache
            self.seg_start("S6_external")
            k = 0
            while mx.get_cache_memory() / MiB < 4096 and k < 12 and not self.cap("S6_external"):
                n = lens[k % len(lens)]; sid = f"e{k}"; st.extend(sid, self.ids(n)); st.evict(sid); k += 1
            grown = {"cache_mb": mx.get_cache_memory() / MiB, "fp_mb": (C.RM.proc_mem(os.getpid()) or {}).get("footprint_mb")}
            w = BackgroundWorkload({"max_mb": 4096.0, "max_swap_growth_mb": 256.0},
                                   log_path=os.path.join(self.out_dir, f"cotenant_char_{self.seed}.jsonl"), python=C.S.VENV_PY).start()
            swap0 = C.RM.swap()["swap_used_mb"]
            steps, abort = [], None
            for tgt in (1024, 2048, 3072):
                self.smp.tags["co_target_mb"] = tgt
                w.set_target(tgt, 512.0)
                t, p_since = time.time(), None
                while time.time() - t < 20 and not abort:
                    s = C.sample3(mx)
                    if s["pressure"] >= 2:
                        p_since = p_since or time.time()
                    else:
                        p_since = None
                    if s["avail_mb"] < 3072 or s["headroom_mb"] < 4096 or (p_since and time.time() - p_since > 5) or s["swap_mb"] - swap0 >= 64 \
                            or s["pressure"] >= 4:
                        abort = {"tgt": tgt, "avail_mb": s["avail_mb"], "pressure": s["pressure"], "swap_growth_mb": s["swap_mb"] - swap0}
                    time.sleep(0.25)
                held = next((e.get("held_mb") for e in reversed(w.events) if "held_mb" in e), None)
                s = C.sample3(mx)
                steps.append({"tgt": tgt, "held_mb": held, "co_fp_mb": (C.RM.proc_mem(w.pid) or {}).get("footprint_mb"),
                              "mx_cache_mb": mx.get_cache_memory() / MiB, "fp_mb": s["fp_mb"], "rss_mb": s["rss_mb"],
                              "comp_mb": s["comp_mb"], "swap_mb": s["swap_mb"], "pressure": s["pressure"], "avail_mb": s["avail_mb"]})
                if abort:
                    break
            w.set_target(0.0, 0.0, wait_s=10); self.smp.tags["co_target_mb"] = 0
            # first prefill after the pressure period (decompression / re-fault cost), before clearing
            t = time.perf_counter(); st.extend("e_post", self.ids(1024)); post_s = time.perf_counter() - t; st.evict("e_post")
            rel = C.clear(mx); rel.update(reason="S6_release", seg="S6_external"); self.clears.append(rel)
            self.seg_end("S6_external", {"grown": grown, "steps": steps, "abort": abort, "post_prefill_s": post_s,
                                         "cotenant_safety": w.safety_events()})
            # S7 mixed trace, closed loop (service time for the frozen arrival-gap rule)
            self.seg_start("S7_mixed")
            tr = TR.make_trace(self.seed, 400, gap=1.0)
            sv = TR.Server(st, self.tok, tr)
            k = 0
            while time.time() - self.t_seg < 60 and k < len(tr["reqs"]):
                t = time.time(); rec = sv.serve(tr["reqs"][k]); rec["service_s"] = time.time() - t
                rec["cache_after_mb"] = mx.get_cache_memory() / MiB; rec["seg"] = "S7_mixed"
                self.reqs.append(rec); k += 1
                self.cap("S7_mixed")
            self.seg_end("S7_mixed", {"n": k})
            out["weights_fp_identical"] = C.weights_fingerprint(mx, model) == W0
        finally:
            if w is not None:
                w.set_target(0.0, 0.0, wait_s=10)
                out["cotenant_safety"] = w.safety_events()
                w.stop()
            self.smp.stop(); self.gpu.stop()
            st.drop_all(); shutil.rmtree(work, ignore_errors=True)
            out.update({"segments": self.segs, "clears": self.clears, "requests": self.reqs, "safety_clears": self.safety,
                        "gpu": self.gpu.rows,
                        "samples": [{k: r.get(k) for k in ("t", "seg", "co_target_mb", "headroom_mb", "external_mb", "fp_mb",
                                    "rss_mb", "pressure", "swap_mb", "avail_mb", "comp_mb", "wired_mb", "anon_mb",
                                    "mx_active_mb", "mx_cache_mb", "mx_peak_mb")} for r in self.smp.rows]})
            p = C.RM.proc_mem(os.getpid()) or {}
            out["proc_disk_written_mb"] = p.get("disk_written_mb")
            out["store_bytes_written"] = locals().get("store_bytes", 0)
            json.dump(out, open(out_path, "w"), default=str)
            print("CHAR done segs", [(s["seg"], round(s["cache_end_mb"]), round(s["peak_mb"])) for s in self.segs],
                  "safety", len(self.safety), flush=True)


if __name__ == "__main__":
    o = sys.argv[1]
    Run(int(sys.argv[sys.argv.index("--seed") + 1]), os.path.dirname(o)).main(o)
