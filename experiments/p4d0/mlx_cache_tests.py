"""P4-D0 Phase C: MLX KV-cache control tests (docs/P4D0_PROTOCOL.md section 7).

  ~/.lmstudio/extensions/backends/vendor/_amphibian/app-mlx-generate-mac26-arm64@45/bin/python \
      experiments/p4d0/mlx_cache_tests.py <out.json> [--smoke]

Run only with every LM Studio model unloaded. Synthetic word-list text only; offline. Every file is ours, inside
the work directory next to the output, and removed at the end. Cold reads reuse the P4-C1 page-cache tooling
(mincore + msync on our own file; nothing system-wide).
"""
from __future__ import annotations

import json
import os
import random
import shutil
import statistics
import sys
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4c1"))

import mlx.core as mx  # noqa: E402
import offload_cost as OC  # noqa: E402  (P4-C1: text(), make_cold(), resident_fraction(), greedy())
from mlx_vlm import load  # noqa: E402
import kvctl as K  # noqa: E402

SUFFIX, DECODE = 64, 16


def ids_for(tok, seed, n):
    return tok.encode(OC.text(seed, n * 2))[:n]


def continuation(store, sid, suffix):
    lg = store.extend(sid, suffix)
    lg32 = lg.astype(mx.float32)
    toks = OC.greedy(store.lm, store.s[sid].cache, lg)
    return toks, lg32


def reference(store, sid, prefix, suffix):
    t = time.perf_counter()
    store.extend(sid, prefix)
    pre_s = time.perf_counter() - t
    toks, lg = continuation(store, sid, suffix)
    return toks, lg, pre_s


def settle(clear=True):
    """Memory sample at a settled point: allocator cache returned to the OS (unless clear=False), short wait."""
    if clear:
        mx.clear_cache()
    time.sleep(0.2)
    return K.mem()


def maxdelta(a, b):
    return float(mx.max(mx.abs(a - b)).item())


def trial(store, tok, L, rep):
    r = {"L": L, "rep": rep}
    seed = 10_000 * L + rep
    prefix, suffix = ids_for(tok, seed, L), ids_for(tok, seed + 1, SUFFIX)
    m0 = settle()
    sid = f"t{L}_{rep}"
    t = time.perf_counter(); store.extend(sid, prefix); r["prefill_s"] = time.perf_counter() - t
    m1 = settle()            # state resident, prefill transients returned
    r["state_mb"] = store.s[sid].state_bytes / K.MiB
    r["active_delta_mb"] = m1["active_mb"] - m0["active_mb"]
    r["footprint_delta_mb"] = m1["footprint_mb"] - m0["footprint_mb"]
    # OFFLOAD, separating logical release, allocator release and OS-visible reclamation
    store.clear_on_release = False
    wrote = store.offload(sid)
    m2 = settle(clear=False)
    m3 = settle()
    store.clear_on_release = True
    op = store.ops[-1]
    r.update({"file_mb": wrote / K.MiB, "offload_write_s": op["write_s"],
              "logical_release_active_drop_mb": m1["active_mb"] - m2["active_mb"],
              "logical_release_footprint_drop_mb": m1["footprint_mb"] - m2["footprint_mb"],
              "allocator_cache_after_release_mb": m2["allocator_cache_mb"],
              "os_footprint_drop_after_clear_mb": m1["footprint_mb"] - m3["footprint_mb"],
              "active_drop_after_clear_mb": m1["active_mb"] - m3["active_mb"]})
    path = store.s[sid].file
    # cold restore without verification, then cold restore with SHA-256 verification
    c = OC.make_cold(path); r["cold1_verified"] = c["resident_final"] == 0
    t = time.perf_counter(); store.restore(sid, verify=False); r["restore_cold_unverified_s"] = time.perf_counter() - t
    store.release(sid)
    c = OC.make_cold(path); r["cold2_verified"] = c["resident_final"] == 0
    t = time.perf_counter(); store.restore(sid, verify=True); r["restore_cold_verified_s"] = time.perf_counter() - t
    m4 = settle(); r["footprint_after_restore_delta_mb"] = m4["footprint_mb"] - m3["footprint_mb"]
    toks, lg = continuation(store, sid, suffix)
    store.evict(sid)
    ref_sid = sid + "_ref"
    rtoks, rlg, r["recompute_prefill_s"] = reference(store, ref_sid, prefix, suffix)
    store.evict(ref_sid)
    r["greedy_identical"] = toks == rtoks
    r["max_abs_logit_delta"] = maxdelta(lg, rlg)
    r["recompute_s"] = min(r["prefill_s"], r["recompute_prefill_s"])
    r["restore_over_recompute_verified"] = r["restore_cold_verified_s"] / r["recompute_s"]
    del store.s[sid], store.s[ref_sid]
    return r


def isolation(store, tok, n=4, L=1024):
    refs, out = {}, {"n": n, "L": L}
    for k in range(n):
        p, s = ids_for(tok, 777 + k, L), ids_for(tok, 888 + k, SUFFIX)
        toks, lg, _ = reference(store, f"ref{k}", p, s)
        refs[k] = (p, s, toks, lg); store.evict(f"ref{k}"); del store.s[f"ref{k}"]
    m0 = settle()
    for k in range(n):
        store.extend(f"iso{k}", refs[k][0])
    m1 = settle()
    out["keep_all_footprint_delta_mb"] = m1["footprint_mb"] - m0["footprint_mb"]
    out["keep_all_state_mb"] = sum(store.s[f"iso{k}"].state_bytes for k in range(n)) / K.MiB
    for k in range(n):
        store.offload(f"iso{k}")
    m2 = settle()
    out["offload_all_footprint_drop_mb"] = m1["footprint_mb"] - m2["footprint_mb"]
    order = list(range(n)); random.Random(5).shuffle(order)
    out["restore_order"] = order
    res = []
    for k in order:
        OC.make_cold(store.s[f"iso{k}"].file)
        store.restore(f"iso{k}")
        toks, lg = continuation(store, f"iso{k}", refs[k][1])
        others = [j for j in range(n) if j != k and refs[j][2] == toks]
        res.append({"k": k, "identical_to_own": toks == refs[k][2], "max_abs_logit_delta": maxdelta(lg, refs[k][3]),
                    "matches_other_refs": others})
        store.evict(f"iso{k}")
    out["results"] = res
    out["pass"] = all(x["identical_to_own"] and not x["matches_other_refs"] for x in res)
    for k in range(n):
        del store.s[f"iso{k}"]
    return out


def amplification(store, tok, L=2048, rounds=5):
    out = {"L": L, "rounds": rounds}
    prefix = ids_for(tok, 4242, L)
    for mode in ("naive", "skip_clean"):
        store.skip_clean = mode == "skip_clean"
        sid = f"amp_{mode}"
        store.extend(sid, prefix)
        d0, b0 = K.mem()["disk_written_mb"], store.bytes_written
        for i in range(rounds):
            store.offload(sid)
            store.restore(sid)
        d1, b1 = K.mem()["disk_written_mb"], store.bytes_written
        out[mode] = {"file_bytes_written_mb": (b1 - b0) / K.MiB, "proc_disk_written_mb": d1 - d0,
                     "state_mb": store.s[sid].state_bytes / K.MiB}
        store.evict(sid); del store.s[sid]
    store.skip_clean = True
    # dirty appends: every append forces a full rewrite (no delta format)
    sid = "amp_dirty"
    store.extend(sid, prefix)
    rows = []
    for i in range(3):
        b0 = store.bytes_written
        before = store.s[sid].state_bytes
        store.extend(sid, ids_for(tok, 5000 + i, 128))
        added = store.s[sid].state_bytes - before
        store.offload(sid)
        rows.append({"append_tokens": 128, "state_growth_mb": added / K.MiB, "written_mb": (store.bytes_written - b0) / K.MiB})
        store.restore(sid)
    out["dirty_append"] = rows
    store.evict(sid); del store.s[sid]
    out["naive_over_skip_ratio"] = out["naive"]["file_bytes_written_mb"] / max(1e-9, out["skip_clean"]["file_bytes_written_mb"])
    return out


def allocator_reuse(store, tok, L=2048):
    """Release without clear_cache, then build a same-size state: does the allocator reuse the freed buffers?"""
    store.clear_on_release = False
    m0 = settle()
    store.extend("ar0", ids_for(tok, 61, L)); m1 = settle(clear=False)
    store.evict("ar0"); m2 = settle(clear=False)
    store.extend("ar1", ids_for(tok, 62, L)); m3 = settle(clear=False)
    store.evict("ar1"); m4 = settle()
    store.clear_on_release = True
    for s in ("ar0", "ar1"):
        del store.s[s]
    return {"first_footprint_delta_mb": m1["footprint_mb"] - m0["footprint_mb"],
            "after_evict_no_clear": {"active_drop_mb": m1["active_mb"] - m2["active_mb"],
                                     "allocator_cache_mb": m2["allocator_cache_mb"],
                                     "footprint_drop_mb": m1["footprint_mb"] - m2["footprint_mb"]},
            "second_state_footprint_delta_mb": m3["footprint_mb"] - m2["footprint_mb"],
            "after_clear_footprint_vs_start_mb": m4["footprint_mb"] - m0["footprint_mb"]}


def corrupt_bitflip(path, n=256, seed=3):
    size = os.path.getsize(path)
    r = random.Random(seed)
    with open(path, "r+b") as f:
        for _ in range(n):
            off = r.randrange(size // 2, size - 1)
            f.seek(off); b = f.read(1); f.seek(off); f.write(bytes([b[0] ^ 0xFF]))
        f.flush(); os.fsync(f.fileno())


def failures(store, tok, L=2048):
    prefix, suffix = ids_for(tok, 9090, L), ids_for(tok, 9091, SUFFIX)
    rtoks, rlg, _ = reference(store, "fref", prefix, suffix)
    store.evict("fref"); del store.s["fref"]
    cases = {}
    for case in ("missing", "truncated", "bitflip", "header"):
        for verify in (True, False):
            sid = f"f_{case}_{int(verify)}"
            store.extend(sid, prefix)
            store.offload(sid)
            p = store.s[sid].file
            if case == "missing":
                os.remove(p)
            elif case == "truncated":
                with open(p, "r+b") as f:
                    f.truncate(os.path.getsize(p) // 2)
            elif case == "bitflip":
                corrupt_bitflip(p)
            elif case == "header":
                with open(p, "r+b") as f:
                    f.seek(0); f.write(b"\x00" * 64)
            c = {"verify": verify}
            try:
                store.restore(sid, verify=verify)
                c["restore_raised"] = None
                toks, lg = continuation(store, sid, suffix)
                c["output_identical"] = toks == rtoks
                c["max_abs_logit_delta"] = maxdelta(lg, rlg)
                c["silent_wrong_output"] = toks != rtoks
            except K.StateError as e:
                c["restore_raised"] = e.kind
                # RECOVER: recompute from the token history, then continue
                t = time.perf_counter(); store.recompute(sid); c["recompute_s"] = time.perf_counter() - t
                toks, lg = continuation(store, sid, suffix)
                c["recovered_output_identical"] = toks == rtoks
                c["silent_wrong_output"] = False
            store.evict(sid); del store.s[sid]
            cases[f"{case}_verify{int(verify)}"] = c
    detected = all(cases[f"{k}_verify1"]["restore_raised"] is not None for k in ("missing", "truncated", "bitflip", "header"))
    recovered = all(cases[f"{k}_verify1"].get("recovered_output_identical") for k in ("missing", "truncated", "bitflip", "header"))
    return {"cases": cases, "verified_all_detected": detected, "verified_all_recovered": recovered,
            "unverified_silent_wrong": [k for k, v in cases.items() if v.get("silent_wrong_output")]}


def main():
    out_path = sys.argv[1]
    smoke = "--smoke" in sys.argv
    work = os.path.join(os.path.dirname(os.path.abspath(out_path)), "work_" + ("smoke" if smoke else "full"))
    t_start = time.perf_counter()
    d_start = K.mem()["disk_written_mb"]
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    store = K.KVStore(lm, work)
    store.extend("warm", ids_for(tok, 1, 1024)); store.evict("warm"); del store.s["warm"]; mx.clear_cache()
    res = {"model": "gemma-4-E4B-it-MLX-4bit (LM Studio copy, read-only)", "mlx": mx.__version__, "smoke": smoke,
           "suffix": SUFFIX, "decode": DECODE, "mem_after_load": K.mem(), "trials": []}
    sizes, reps = ((1024,), 1) if smoke else ((1024, 2048, 4096), 5)
    for L in sizes:
        for rep in range(reps):
            r = trial(store, tok, L, rep)
            res["trials"].append(r)
            print(json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()}), flush=True)
    res["allocator_reuse"] = allocator_reuse(store, tok, 1024 if smoke else 2048)
    print("allocator_reuse", json.dumps(res["allocator_reuse"]), flush=True)
    res["isolation"] = isolation(store, tok, n=2 if smoke else 4)
    print("isolation", res["isolation"]["pass"], flush=True)
    res["amplification"] = amplification(store, tok, L=1024 if smoke else 2048, rounds=2 if smoke else 5)
    print("amplification", json.dumps({k: v for k, v in res["amplification"].items() if k != "dirty_append"}), flush=True)
    res["failures"] = failures(store, tok, L=1024 if smoke else 2048)
    print("failures", json.dumps({k: v for k, v in res["failures"].items() if k != "cases"}), flush=True)
    store.drop_files()
    res["file_bytes_written_mb"] = store.bytes_written / K.MiB
    res["proc_disk_written_mb"] = K.mem()["disk_written_mb"] - d_start
    res["elapsed_s"] = time.perf_counter() - t_start
    res["mem_end"] = K.mem()
    shutil.rmtree(work, ignore_errors=True)
    json.dump(res, open(out_path, "w"), indent=1)
    print("done", round(res["elapsed_s"], 1), "s; file MB", round(res["file_bytes_written_mb"]), flush=True)


if __name__ == "__main__":
    main()
