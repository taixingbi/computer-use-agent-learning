"""P4-D5 recovery fault tests (docs/P4D5_PROTOCOL.md section 10, gate R2). One engine session, C512 before load.

  EPY experiments/p4d5/fault5.py <out.json>     (only through experiments/p4d5/run_p4d5.sh)

A session (2,048-token prefix, then two 512-token turns, 4 decoded tokens each) is offloaded after each step in the
P4-D1 compact format (base + 2 deltas, SHA-256 manifest). The undamaged restore + one 96-token turn + 16 decoded
tokens is the reference. Cases x 3 repetitions, each on a freshly built session with identical content:
  delete_newest   newest chunk file removed           truncate_newest   newest chunk cut to half
  corrupt_delta   256 bytes flipped in the newest delta  corrupt_base    256 bytes flipped in the base
  missing_all     every chunk file removed              io_fail          the chunk loader raises OSError
Policy path (as pol5.Policy.materialize): verified restore; if it fails, forget the files and recompute.
Recorded: detection, path, restore time, KV fingerprint vs offload time, continuation vs the reference.
Positive control: the same corrupt_delta with verification disabled (the damage is real if outputs or the KV
fingerprint differ).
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
import common5 as C  # noqa: E402
import mlx.core as mx  # noqa: E402

PREV, BACK = C.set_limit_before_load(mx)
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402
import wl5  # noqa: E402

CASES = ["delete_newest", "truncate_newest", "corrupt_delta", "corrupt_base", "missing_all", "io_fail"]
REPS = 3


def flip(path, seed):
    size = os.path.getsize(path)
    r = random.Random(seed)
    with open(path, "r+b") as f:
        for _ in range(256):
            off = r.randrange(size // 2, size - 1)
            f.seek(off); b = f.read(1); f.seek(off); f.write(bytes([b[0] ^ 0xFF]))
        f.flush(); os.fsync(f.fileno())


def build(st, tok, sid):
    ids = lambda s, n: wl5.text_ids(tok, s, n)  # noqa: E731
    st.extend(sid, ids(31, 2048)); st.decode(sid, 4); st.offload(sid); st.restore(sid)
    st.extend(sid, ids(32, 512)); st.decode(sid, 4); st.offload(sid); st.restore(sid)
    st.extend(sid, ids(33, 512)); st.decode(sid, 4)
    fp = C.C4.fingerprint(mx, st.s[sid].cache, C.KVFP)
    st.offload(sid)
    return fp


def cont(st, tok, sid):
    st.extend(sid, wl5.text_ids(tok, 34, 96))
    return st.decode(sid, 16)[0]


def main():
    out_path = sys.argv[1]
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    W0 = C.C4.weights_fingerprint(mx, model)
    work = os.path.join(os.path.dirname(out_path), "fault_work")
    shutil.rmtree(work, ignore_errors=True)
    st = C.Store5(lm, work, mode="compact")
    out = {"limit_readback_bytes": BACK, "cases": [], "control": []}
    fp_ref = build(st, tok, "ref")
    ok, dt, info = st.restore("ref")
    assert ok and C.C4.fingerprint(mx, st.s["ref"].cache, C.KVFP) == fp_ref
    out["reference"] = {"chunks": [c["kind"] if "kind" in c else None for c in st.s["ref"].chunks] if st.s["ref"].chunks else None,
                        "restore_s": dt}
    ref_toks = cont(st, tok, "ref")
    st.evict("ref")
    n = 0
    for case in CASES:
        for rep in range(REPS):
            sid = f"{case}_{rep}"; n += 1
            fp0 = build(st, tok, sid)
            x = st.s[sid]
            chunks = list(x.chunks)
            saved_load = None
            if case == "delete_newest":
                os.remove(chunks[-1]["file"])
            elif case == "truncate_newest":
                with open(chunks[-1]["file"], "r+b") as f:
                    f.truncate(os.path.getsize(chunks[-1]["file"]) // 2)
            elif case == "corrupt_delta":
                flip(chunks[-1]["file"], 100 + n)
            elif case == "corrupt_base":
                flip(chunks[0]["file"], 200 + n)
            elif case == "missing_all":
                for c in chunks:
                    os.remove(c["file"])
            elif case == "io_fail":
                saved_load = st._load

                def boom(path):
                    raise OSError("injected I/O failure")
                st._load = boom
            t = time.perf_counter()
            ok, _, info = st.restore(sid)
            if saved_load is not None:
                st._load = saved_load
            if ok:
                path = "partial_restore" if info.get("partial") else "restore"
            else:
                st.forget_file(sid); st.recompute(sid); path = "recompute"
            dt = time.perf_counter() - t
            fp1 = C.C4.fingerprint(mx, st.s[sid].cache, C.KVFP)
            toks = cont(st, tok, sid)
            out["cases"].append({"case": case, "rep": rep, "n_chunks": len(chunks), "detected": (not ok) or bool(info.get("partial")),
                                 "path": path, "info": info, "recover_s": dt, "fp_equal_offload": fp1 == fp0,
                                 "continuation_equal_reference": toks == ref_toks})
            st.evict(sid)
            print(out["cases"][-1], flush=True)
    # positive control: verification off
    stn = C.Store5(lm, work + "_nv", mode="compact", verify=False)
    for rep in range(REPS):
        sid = f"ctl_{rep}"
        fp0 = build(stn, tok, sid)
        flip(stn.s[sid].chunks[-1]["file"], 300 + rep)
        ok, _, info = stn.restore(sid)
        fp1 = C.C4.fingerprint(mx, stn.s[sid].cache, C.KVFP) if ok else None
        toks = cont(stn, tok, sid) if ok else None
        out["control"].append({"rep": rep, "restore_ok": ok, "info": info, "fp_equal_offload": fp1 == fp0 if ok else None,
                               "continuation_equal_reference": toks == ref_toks if ok else None})
        stn.evict(sid)
        print(out["control"][-1], flush=True)
    out["store_bytes_written"] = st.bytes_written + stn.bytes_written
    st.drop_all(); stn.drop_all()
    shutil.rmtree(work, ignore_errors=True); shutil.rmtree(work + "_nv", ignore_errors=True)
    out["weights_ok"] = C.C4.weights_fingerprint(mx, model) == W0
    pm = C.RM.proc_mem(os.getpid()) or {}
    out["proc_disk_written_mb"] = pm.get("disk_written_mb")
    json.dump(out, open(out_path, "w"), indent=1, default=str)


if __name__ == "__main__":
    main()
