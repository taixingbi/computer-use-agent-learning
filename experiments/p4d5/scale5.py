"""P4-D5 Phase B: live-KV and active-memory scaling under the fixed 512 MiB allocator-cache limit
(docs/P4D5_PROTOCOL.md section 5). One engine session; synthetic token content only.

  EPY experiments/p4d5/scale5.py <out.json> [--smoke]     (only through experiments/p4d5/run_p4d5.sh)

Segments (each ends by dropping its states):
  B1 one state, context L in LENS_B1 (2,048-token prefill chunks); 32 greedy tokens decoded
  B2 N resident 2K "chat" states, N = 1..N_B2 (memory recorded at each N in COUNTS); hit / recompute / restore turns
  B3 N resident 8K "agent" states, N = 1..N_B3
  B4 one session, repeated turns (512 new tokens + 32 decoded) from 2K up to ~14K tokens
  B5 branching: a 4K parent and k branches (each first written with 256 new tokens + 32 decoded)
  B6 sequential vs genuinely concurrent (batched) inference: B rows x L tokens, 32 decoded tokens
  B7 KV restore vs recomputation by context length (warm and cold page cache; fingerprint and continuation)

Safety (protocol 9): before every step that grows memory, a projected headroom (now - predicted growth - transient)
must stay >= PROJ_STOP_MB, else the segment stops there ("not safe -> not run", recorded). A 4 Hz guard (headroom
< 4096 MiB, swap growth >= 64 MiB, pressure >= 2 for > 5 s, critical) aborts the current segment and drops its states.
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

PREV, BACK = C.set_limit_before_load(mx)
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402
import wl4  # noqa: E402

MiB = C.MiB
S = C.S
PROJ_STOP_MB = 5120.0
TRANSIENT_MB = 1800.0             # Phase A: prefill peak - weights at a 2,048-token chunk = 1.73 GB
G_HEADROOM_MB, G_SWAP_MB = 4096.0, 64.0
DEC = 32
LENS_B1 = [1024, 2048, 4096, 8192, 16384, 32768]
N_B2, COUNTS = 32, (1, 2, 4, 8, 16, 24, 32)
N_B3 = 12
B4_START, B4_TURN, B4_MAX = 2048, 512, 14336
B5_K = (1, 2, 4, 8)
B6 = [(1024, (1, 2, 4, 8)), (4096, (1, 2, 4, 8))]
B7_LENS = [1024, 2048, 4096, 8192, 16384]


def kv_mb_est(L):
    return 20.0 + L * 16384 / MiB


class Guard:
    def __init__(self):
        self.swap0 = S.RM.swap()["swap_used_mb"]
        self.trip, self.p_since = None, None

    def __call__(self, s):
        why = None
        if s["headroom_mb"] < G_HEADROOM_MB:
            why = f"headroom {s['headroom_mb']:.0f}"
        if s["swap_mb"] - self.swap0 >= G_SWAP_MB:
            why = why or f"swap +{s['swap_mb'] - self.swap0:.0f}"
        if s["pressure"] >= 2:
            self.p_since = self.p_since or time.time()
            if time.time() - self.p_since > 5:
                why = why or "pressure>=2 >5s"
        else:
            self.p_since = None
        if s["pressure"] >= 4:
            why = "pressure critical"
        if why and not self.trip:
            self.trip = {"why": why, "t": time.time(), "headroom_mb": s["headroom_mb"], "mx_active_mb": s.get("mx_active_mb")}


class Abort(Exception):
    pass


def main():
    out_path = sys.argv[1]
    smoke = "--smoke" in sys.argv
    out = {"limit_prev_bytes": PREV, "limit_readback_bytes": BACK, "smoke": smoke, "segments": {}, "mlx": mx.__version__}
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    out["after_load"] = C.mem_now(mx)
    W0 = C.C4.weights_fingerprint(mx, model)
    smp = C.C4.Sampler3(mx=mx); g = Guard(); smp.listeners.append(g); smp.start()
    th = C.C4.ThermalSampler(); th.start()
    work = os.path.join(os.path.dirname(out_path), "scale_work")
    os.makedirs(work, exist_ok=True)
    st = C.Store5(lm, work, mode="full")
    ids = lambda seed, n: wl4.text_ids(tok, seed, n)  # noqa: E731

    def check(growth_mb, what):
        if g.trip:
            raise Abort(f"guard {g.trip['why']}")
        h = C.mem_now(mx)["headroom_mb"]
        if h - growth_mb - TRANSIENT_MB < PROJ_STOP_MB:
            raise Abort(f"projection: headroom {h:.0f} - {growth_mb:.0f} - {TRANSIENT_MB:.0f} < {PROJ_STOP_MB:.0f} before {what}")

    def drop():
        for sid in list(st.s):
            st.evict(sid); del st.s[sid]
        mx.synchronize()

    def snap(extra=None):
        n, al, lo = st.live_kv()
        m = C.mem_now(mx); m.update({"n_states": n, "kv_alloc_mb": al / MiB, "kv_logical_mb": lo / MiB})
        if extra:
            m.update(extra)
        return m

    def seg(name, fn):
        t0 = time.time(); res = {"rows": []}
        mx.reset_peak_memory()
        try:
            fn(res)
            res["stopped"] = None
        except Abort as e:
            res["stopped"] = str(e)
            print(name, "STOP", e, flush=True)
            g.trip = None
        drop()
        res["wall_s"] = time.time() - t0
        res["thermal"] = [x for x in th.rows if x[0] >= t0]
        out["segments"][name] = res
        json.dump(out, open(out_path, "w"), default=str)
        print(name, "done", round(res["wall_s"], 1), "s", res["stopped"], flush=True)
        time.sleep(3 if smoke else 10)

    # warm-up (not analysed): P4-D4 Amendment 1
    t_w = time.time() + (10 if smoke else 60)
    k = 0
    while time.time() < t_w:
        st.extend("_w", ids(900 + k, 1024)); st.decode("_w", 16); st.evict("_w"); del st.s["_w"]; k += 1

    def b1(res):
        for L in (LENS_B1[:3] if smoke else LENS_B1):
            check(2 * kv_mb_est(L) + (0 if L <= 8192 else 0.12 * L / 1024 * 64), f"B1 L={L}")
            mx.reset_peak_memory()
            t0 = time.perf_counter(); st.extend("a", ids(21, L)); mx.synchronize(); t1 = time.perf_counter()
            r = snap({"L": L, "prefill_s": t1 - t0, "phase": "after_prefill", "peak_prefill_mb": mx.get_peak_memory() / MiB})
            out_t, dd = st.decode("a", DEC)
            r2 = snap({"decode_s": dd, "decode_tok_s": DEC / dd})
            r.update({"after_decode": r2})
            res["rows"].append(r)
            drop()

    def b2(res):
        n = 4 if smoke else N_B2
        for i in range(n):
            check(kv_mb_est(2048) * 2, f"B2 state {i + 1}")
            t0 = time.perf_counter(); st.extend(f"c{i}", ids(300 + i, 2048)); st.decode(f"c{i}", 1); t1 = time.perf_counter()
            if (i + 1) in COUNTS or i + 1 == n:
                res["rows"].append(snap({"N": i + 1, "last_new_s": t1 - t0}))
        # cache reuse at the largest N: a 96-token turn on a resident state (hit) vs recompute vs restore
        N = len([x for x in st.s.values() if x.cache is not None])
        hit = []
        for i in range(min(4, N)):
            t0 = time.perf_counter(); st.extend(f"c{i}", ids(400 + i, 96)); mx.synchronize(); hit.append(time.perf_counter() - t0)
            st.decode(f"c{i}", 1)
        rec = []
        for i in range(4, min(8, N)):
            st.evict(f"c{i}"); t0 = time.perf_counter(); st.recompute(f"c{i}"); st.extend(f"c{i}", ids(400 + i, 96))
            mx.synchronize(); rec.append(time.perf_counter() - t0)
        rst = []
        for i in range(8, min(12, N)):
            st.offload(f"c{i}"); t0 = time.perf_counter(); ok, _, _ = st.restore(f"c{i}"); st.extend(f"c{i}", ids(400 + i, 96))
            mx.synchronize(); rst.append((time.perf_counter() - t0, ok))
        res["reuse"] = {"N": N, "hit_ttft_s": hit, "recompute_ttft_s": rec, "restore_ttft_s": rst,
                        "store_bytes": st.bytes_written}

    def b3(res):
        n = 2 if smoke else N_B3
        for i in range(n):
            check(kv_mb_est(8192) * 2, f"B3 state {i + 1}")
            t0 = time.perf_counter(); st.extend(f"g{i}", ids(500 + i, 8192)); st.decode(f"g{i}", 1); t1 = time.perf_counter()
            res["rows"].append(snap({"N": i + 1, "last_new_s": t1 - t0}))

    def b4(res):
        st.extend("t", ids(600, B4_START)); st.decode("t", DEC)
        k = 0
        while len(st.s["t"].tokens) + B4_TURN <= (4096 if smoke else B4_MAX):
            check(kv_mb_est(len(st.s["t"].tokens) + B4_TURN), f"B4 turn {k}")
            t0 = time.perf_counter(); st.extend("t", ids(601 + k, B4_TURN)); mx.synchronize(); t1 = time.perf_counter()
            _, dd = st.decode("t", DEC)
            res["rows"].append(snap({"turn": k, "tokens": len(st.s["t"].tokens), "ttft_s": t1 - t0, "decode_s": dd}))
            k += 1

    def b5(res):
        st.extend("p", ids(700, 4096)); st.decode("p", 1)
        fp_p = C.C4.fingerprint(mx, st.s["p"].cache, C.KVFP)
        base = snap({"k": 0})
        res["rows"].append(base)
        made = 0
        for k in (B5_K[:2] if smoke else B5_K):
            while made < k:
                check(kv_mb_est(4096) * 2, f"B5 branch {made + 1}")
                st.branch("p", f"b{made}")
                a0 = mx.get_active_memory()
                t0 = time.perf_counter(); st.extend(f"b{made}", ids(710 + made, 256)); mx.synchronize(); t1 = time.perf_counter()
                st.decode(f"b{made}", DEC)
                res.setdefault("first_write", []).append({"branch": made, "active_delta_mb": (mx.get_active_memory() - a0) / MiB,
                                                          "ttft_s": t1 - t0})
                made += 1
            res["rows"].append(snap({"k": k}))
        res["parent_fp_unchanged"] = C.C4.fingerprint(mx, st.s["p"].cache, C.KVFP) == fp_p

    def b6(res):
        for L, Bs in (B6[:1] if smoke else B6):
            rows_ids = [ids(800 + j, L) for j in range(max(Bs))]
            for B in (Bs[:2] if smoke else Bs):
                check(B * kv_mb_est(L) * 2, f"B6 B={B} L={L}")
                # sequential: B single requests one after another (FIFO); TTFT of row j includes its wait
                mx.synchronize(); mx.reset_peak_memory()
                t0 = time.perf_counter(); seq_ttft, seq_toks = [], []
                for j in range(B):
                    cch, last = C.batch_prefill(lm, mx, [rows_ids[j]]); seq_ttft.append(time.perf_counter() - t0)
                    seq_toks.append(C.batch_decode(lm, mx, cch, last, DEC)[0]); del cch, last
                t_seq = time.perf_counter() - t0; pk_seq = mx.get_peak_memory() / MiB
                mx.synchronize(); mx.reset_peak_memory()
                a0 = mx.get_active_memory()
                t0 = time.perf_counter()
                cch, last = C.batch_prefill(lm, mx, rows_ids[:B], step=max(256, 2048 // B)); t_tt = time.perf_counter() - t0
                kvb = C.kv_bytes(cch)
                bt = C.batch_decode(lm, mx, cch, last, DEC); t_bat = time.perf_counter() - t0
                kvb2 = C.kv_bytes(cch)
                res["rows"].append({"L": L, "B": B, "seq_wall_s": t_seq, "seq_ttft_mean_s": sum(seq_ttft) / B,
                                    "seq_ttft_max_s": max(seq_ttft), "seq_peak_mb": pk_seq,
                                    "bat_wall_s": t_bat, "bat_ttft_s": t_tt, "bat_peak_mb": mx.get_peak_memory() / MiB,
                                    "bat_active_delta_mb": (mx.get_active_memory() - a0) / MiB,
                                    "bat_kv_alloc_mb": kvb[0] / MiB, "bat_kv_alloc_after_decode_mb": kvb2[0] / MiB,
                                    "seq_tok_s": B * (L + DEC) / t_seq, "bat_tok_s": B * (L + DEC) / t_bat,
                                    "seq_decode_tok_s": None, "rows_equal": [bt[j] == seq_toks[j] for j in range(B)],
                                    "mem": C.mem_now(mx)})
                del cch, last

    def b7(res):
        for L in (B7_LENS[:2] if smoke else B7_LENS):
            check(3 * kv_mb_est(L), f"B7 L={L}")
            sid = f"r{L}"
            t0 = time.perf_counter(); st.extend(sid, ids(900 + L, L)); st.decode(sid, 4); t_pre = time.perf_counter() - t0
            fp0 = C.C4.fingerprint(mx, st.s[sid].cache, C.KVFP)
            nb, t_off = st.offload(sid)
            ok_w, t_rw, _ = st.restore(sid)
            fp_w = C.C4.fingerprint(mx, st.s[sid].cache, C.KVFP)
            st.s[sid].cache = None
            cold = [OC.make_cold(c["file"]) for c in st.s[sid].chunks]
            ok_c, t_rc, _ = st.restore(sid)
            fp_c = C.C4.fingerprint(mx, st.s[sid].cache, C.KVFP)
            st.extend(sid, ids(950 + L, 96)); ta, _ = st.decode(sid, 16)
            ref = sid + "_ref"; st.session(ref).tokens = list(st.s[sid].tokens[:-16])
            t0 = time.perf_counter(); st.recompute(ref); t_rec = time.perf_counter() - t0
            tb, _ = st.decode(ref, 16)
            res["rows"].append({"L": L, "prefill_incremental_s": t_pre, "bytes": nb, "offload_s": t_off,
                                "restore_warm_s": t_rw, "restore_cold_s": t_rc, "recompute_s": t_rec,
                                "restore_ok": [ok_w, ok_c], "fp_equal": [fp_w == fp0, fp_c == fp0],
                                "cold_resident_final": [c["resident_final"] for c in cold],
                                "continuation_equal_recompute": ta == tb})
            drop()

    try:
        for name, fn in (("B1", b1), ("B2", b2), ("B3", b3), ("B4", b4), ("B5", b5), ("B6", b6), ("B7", b7)):
            seg(name, fn)
    finally:
        smp.stop(); th.stop()
        out["weights_ok"] = C.C4.weights_fingerprint(mx, model) == W0
        out["store_bytes_written"] = st.bytes_written
        st.drop_all(); shutil.rmtree(work, ignore_errors=True)
        out["samples"] = [{k: r.get(k) for k in ("t", "headroom_mb", "fp_mb", "mx_active_mb", "mx_cache_mb", "swap_mb",
                                                 "pressure", "avail_mb")} for r in smp.rows]
        out["thermal_all"] = th.rows
        pm = C.RM.proc_mem(os.getpid()) or {}
        out["proc_disk_written_mb"] = pm.get("disk_written_mb")
        out["end"] = C.mem_now(mx)
        json.dump(out, open(out_path, "w"), default=str)


if __name__ == "__main__":
    main()
