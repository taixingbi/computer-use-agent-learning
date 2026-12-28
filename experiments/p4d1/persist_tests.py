"""P4-D1 Phase C: incremental persistence tests on the MLX cache (docs/P4D1_PROTOCOL.md section 6.3-6.4).

  EPY experiments/p4d1/persist_tests.py <out.json> [--smoke]

Run only through experiments/p4d0/run_mlx.sh. Synthetic word-list text, primary seeds >= 7000. Every file is ours,
under the output directory, and removed at the end.
"""
from __future__ import annotations

import json
import os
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
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402
import kvdelta as D  # noqa: E402
import kvctl as K  # noqa: E402

MiB = 2**20
MODES = ("full", "chunked", "append", "compact")
LENGTHS = (1024, 2048, 4096)
SEEDS = (7001, 7002, 7003)
TURNS, TURN_TOKENS, DECODE = 8, 96, 16
WRITE_BUDGET_GB = 10.0


def ids(tok, seed, n):
    return tok.encode(OC.text(seed, n * 2))[:n]


def layers_equal(c1, c2):
    bad = 0
    for a, b in zip(c1, c2):
        sa, sb = a.state, b.state
        if (sa[0] is None) != (sb[0] is None):
            bad += 1; continue
        if sa[0] is None:
            continue
        if sa[0].shape != sb[0].shape or not (mx.array_equal(sa[0], sb[0]).item() and mx.array_equal(sa[1], sb[1]).item()):
            bad += 1; continue
        if getattr(a, "offset", None) != getattr(b, "offset", None) or getattr(a, "_idx", None) != getattr(b, "_idx", None):
            bad += 1
    return bad


def new_state_bytes(store, sid, n_new):
    """Per-token K/V bytes of the n_new tokens appended since the previous save (all cache layers)."""
    per = 0
    for c in store.s[sid].cache:
        k, v = c.state
        if k is not None:
            per += (k.nbytes + v.nbytes) // max(1, k.shape[2])
    return per * n_new


def run_case(lm, tok, work, mode, L, seed):
    st = D.DeltaStore(lm, os.path.join(work, f"{mode}_{L}_{seed}"), mode=mode, verify=True)
    ref = D.DeltaStore(lm, os.path.join(work, f"ref_{mode}_{L}_{seed}"), mode="full", verify=True)
    rows = []
    for k in range(TURNS + 1):
        if k == 0:
            chunk = ids(tok, seed, L)
            st.extend("a", chunk); ref.extend("a", chunk)
            n_new = L
        else:
            chunk = ids(tok, seed * 100 + k, TURN_TOKENS)
            st.extend("a", chunk); ref.extend("a", chunk)
            st.decode("a", DECODE); ref.decode("a", DECODE)
            n_new = TURN_TOKENS + DECODE
        nsb = new_state_bytes(st, "a", n_new)
        state_b = st.s["a"].state_bytes
        n, save_s = st.offload("a")
        disk = st.disk_bytes("a")
        ok, rs, info = st.restore("a")
        bad = layers_equal(st.s["a"].cache, ref.s["a"].cache) if ok else None
        rows.append({"turn": k, "tokens": len(st.s["a"].tokens), "written": n, "new_state_bytes": nsb, "state_bytes": state_b,
                     "wa": n / nsb if nsb else None, "save_s": save_s, "restore_s": rs, "ok": ok, "bad_layers": bad,
                     "disk_bytes": disk, "n_files": len(st.s["a"].chunks), "info": info})
    # continuation
    suf = ids(tok, seed + 55, 8)
    st.extend("a", suf); ref.extend("a", suf)
    g1, _ = st.decode("a", DECODE); g2, _ = ref.decode("a", DECODE)
    # recompute time of the same history (for gate C3)
    t = time.perf_counter(); st.recompute("a"); rec_s = time.perf_counter() - t
    out = {"mode": mode, "L": L, "seed": seed, "rows": rows, "cont_equal": g1 == g2, "recompute_s": rec_s,
           "bytes_written": st.bytes_written}
    st.drop_all(); ref.drop_all()
    return out, st.bytes_written + ref.bytes_written


def damage_case(lm, tok, work, mode, seed, case, verify):
    """Build base + 4 turns (5 saves), damage one file, restore, then compare a continuation with the reference."""
    st = D.DeltaStore(lm, os.path.join(work, f"dmg_{mode}_{seed}_{case}_{int(verify)}"), mode=mode, verify=verify)
    ref = D.DeltaStore(lm, os.path.join(work, f"dmgref_{mode}_{seed}_{case}_{int(verify)}"), mode="full", verify=True)
    L = 2048
    for k in range(5):
        chunk = ids(tok, seed, L) if k == 0 else ids(tok, seed * 100 + k, TURN_TOKENS)
        st.extend("a", chunk); ref.extend("a", chunk)
        if k:
            st.decode("a", DECODE); ref.decode("a", DECODE)
        if k < 4:
            st.offload("a"); st.restore("a")
    st.offload("a")
    ch = st.s["a"].chunks
    pick = {"flip_base": 0, "flip_mid": len(ch) // 2, "delete_mid": len(ch) // 2, "truncate_last": len(ch) - 1,
            "flip_newest": len(ch) - 1, "delete_newest": len(ch) - 1}[case]
    p = ch[pick]["file"]
    kind = case.split("_")[0]
    import random
    if kind == "delete":
        os.remove(p)
    elif kind == "truncate":
        with open(p, "r+b") as f:
            f.truncate(os.path.getsize(p) // 2)
    else:
        size = os.path.getsize(p); r = random.Random(seed)
        with open(p, "r+b") as f:
            for _ in range(256):
                off = r.randrange(size // 2, size - 1)
                f.seek(off); b = f.read(1); f.seek(off); f.write(bytes([b[0] ^ 0xFF]))
            f.flush(); os.fsync(f.fileno())
    ok, rs, info = st.restore("a")
    outcome = None
    if ok and info.get("partial"):
        outcome = "partial_restore"
    elif ok:
        outcome = "restored_undetected" if not verify or case else "restored"
    else:
        outcome = "failed_then_recompute"
        st.forget_file("a"); st.recompute("a")
    try:
        suf = ids(tok, seed + 77, 8)
        st.extend("a", suf); ref.extend("a", suf)
        g1, _ = st.decode("a", DECODE); g2, _ = ref.decode("a", DECODE)
        cont = g1 == g2
        err = None
    except Exception as e:                              # a silently wrong state may also break the forward pass
        cont, err = False, type(e).__name__
    bad = None
    res = {"mode": mode, "seed": seed, "case": case, "verify": verify, "file_kind": ch[pick]["kind"], "restore_ok": ok,
           "detected": (not ok) or bool(info.get("partial")), "outcome": outcome, "info": info, "cont_equal": cont,
           "error": err, "restore_s": rs}
    res["silent_wrong"] = (not res["detected"]) and (not cont)
    res["silent_any"] = not res["detected"]
    st.drop_all(); ref.drop_all()
    return res, st.bytes_written + ref.bytes_written


def memory_release(lm, tok, work):
    rows = []
    for mode in MODES:
        st = D.DeltaStore(lm, os.path.join(work, f"mem_{mode}"), mode=mode, verify=True)
        st.extend("a", ids(tok, 7100, 2048))
        for k in range(3):
            st.extend("a", ids(tok, 7100 + k, TURN_TOKENS)); st.offload("a"); st.restore("a")
        mx.clear_cache(); time.sleep(0.3)
        m0 = K.mem()
        sb = st.s["a"].state_bytes
        st.offload("a"); mx.clear_cache(); time.sleep(0.3)
        m1 = K.mem()
        rows.append({"mode": mode, "state_mb": sb / MiB, "footprint_drop_mb": m0["footprint_mb"] - m1["footprint_mb"],
                     "active_drop_mb": m0["active_mb"] - m1["active_mb"]})
        st.drop_all()
    return rows


def med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def analyze(out):
    A = {"per_length": {}}
    cases = out["cases"]
    allrows = [r for c in cases for r in c["rows"]]
    A["C1_bit_equal_saves"] = sum(r["ok"] and r["bad_layers"] == 0 for r in allrows)
    A["C1_saves"] = len(allrows)
    A["C1_cont_equal"] = sum(c["cont_equal"] for c in cases)
    A["C1_cases"] = len(cases)
    c2, c3 = True, True
    for L in sorted({c["L"] for c in cases}):
        d = {}
        for mode in MODES:
            cs = [c for c in cases if c["mode"] == mode and c["L"] == L]
            turns = [r for c in cs for r in c["rows"] if r["turn"] > 0]
            last = [c["rows"][-1] for c in cs]
            d[mode] = {"bytes_per_turn_med": med([r["written"] for r in turns]),
                       "bytes_per_turn_mean": statistics.fmean([r["written"] for r in turns]),
                       "wa_med": med([r["wa"] for r in turns]),
                       "save_s_med": med([r["save_s"] for r in turns]),
                       "restore_s_med_last": med([r["restore_s"] for r in last]),
                       "restore_s_med_all": med([r["restore_s"] for r in turns]),
                       "disk_bytes_last_med": med([r["disk_bytes"] for r in last]),
                       "files_last_med": med([r["n_files"] for r in last]),
                       "recompute_s_med": med([c["recompute_s"] for c in cs]),
                       "base_bytes_med": med([c["rows"][0]["written"] for c in cs])}
        f = d["full"]
        for m in ("chunked", "append", "compact"):
            x = d[m]
            d[f"{m}_vs_full_bytes_mean"] = x["bytes_per_turn_mean"] / f["bytes_per_turn_mean"]
            d[f"{m}_vs_full_bytes_med"] = x["bytes_per_turn_med"] / f["bytes_per_turn_med"]
            d[f"{m}_vs_full_restore"] = x["restore_s_med_last"] / f["restore_s_med_last"]
            d[f"{m}_restore_vs_recompute"] = x["restore_s_med_last"] / x["recompute_s_med"]
            d[f"{m}_vs_full_disk"] = x["disk_bytes_last_med"] / f["disk_bytes_last_med"]
        d["compact_vs_full_disk"] = d["compact_vs_full_disk"]
        d["recon_overhead_s"] = {m: (d[m]["restore_s_med_last"] - f["restore_s_med_last"]) for m in MODES}
        c2 &= d["compact_vs_full_bytes_mean"] <= 0.30          # primary incremental format: COMPACT (protocol 6.4)
        c3 &= d["compact_vs_full_restore"] <= 2.0 and d["compact_restore_vs_recompute"] <= 0.25
        A["per_length"][str(L)] = d
    dm = [x for x in out["damage"] if x["verify"]]
    A["C4_damage_cases"] = len(dm)
    A["C4_detected"] = sum(x["detected"] for x in dm)
    A["C4_silent_wrong"] = sum(x["silent_wrong"] for x in dm)
    A["C4_recovered"] = sum(x["outcome"] in ("partial_restore", "failed_then_recompute") and x["error"] is None for x in dm)
    uv = [x for x in out["damage"] if not x["verify"]]
    A["unverified_undetected"] = sum(not x["detected"] for x in uv)
    A["unverified_silent_wrong"] = sum(x["silent_wrong"] for x in uv)
    A["unverified_cases"] = len(uv)
    g = {"C1": A["C1_bit_equal_saves"] == A["C1_saves"] and A["C1_cont_equal"] == A["C1_cases"],
         "C2": c2, "C3": c3,
         "C4": A["C4_detected"] == A["C4_damage_cases"] and A["C4_silent_wrong"] == 0 and A["C4_recovered"] == A["C4_damage_cases"],
         "C5_secondary": all(A["per_length"][L]["compact_vs_full_disk"] <= 1.5 for L in A["per_length"])}
    g["phase_c"] = "PASS C1-C4" if all(g[k] for k in ("C1", "C2", "C3", "C4")) else (
        "CORRECTNESS FAIL" if not (g["C1"] and g["C4"]) else "PERFORMANCE FAIL")
    return A, g


def main():
    out_path = sys.argv[1]
    smoke = "--smoke" in sys.argv
    work = os.path.join(os.path.dirname(out_path), "work_persist")
    os.makedirs(work, exist_ok=True)
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    w = D.DeltaStore(lm, work); w.extend("w", ids(tok, 1, 1024)); w.evict("w"); mx.clear_cache()
    lengths, seeds = ((1024,), (6001,)) if smoke else (LENGTHS, SEEDS)   # smoke: dev seed
    out = {"smoke": smoke, "cases": [], "damage": [], "written_total": 0}
    try:
        for L in lengths:
            for seed in seeds:
                for mode in MODES:
                    c, b = run_case(lm, tok, work, mode, L, seed)
                    out["cases"].append(c); out["written_total"] += b
                    print(mode, L, seed, [(r["written"] // 1000, r["bad_layers"]) for r in c["rows"]], c["cont_equal"], flush=True)
                    if out["written_total"] / 1e9 > WRITE_BUDGET_GB:
                        raise RuntimeError("Phase C write budget exceeded")
        dseeds = seeds[:1] if smoke else seeds
        for verify in (True, False):
            for seed in dseeds:
                for mode in MODES:
                    cs = ("flip_base", "flip_mid", "delete_mid", "truncate_last") if mode in ("append", "compact") else ("flip_newest", "delete_newest")
                    for case in cs:
                        r, b = damage_case(lm, tok, work, mode, seed, case, verify)
                        out["damage"].append(r); out["written_total"] += b
                        print("dmg", mode, seed, case, verify, r["outcome"], r["detected"], r["cont_equal"], flush=True)
        out["memory_release"] = memory_release(lm, tok, work)
        print("mem", out["memory_release"], flush=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)
        json.dump(out, open(out_path, "w"), indent=1, default=str)
    out["analysis"], out["gates"] = analyze(out)
    json.dump(out, open(out_path, "w"), indent=1, default=str)
    print(json.dumps(out["gates"]), flush=True)


if __name__ == "__main__":
    main()
