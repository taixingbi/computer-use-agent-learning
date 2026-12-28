"""P4-D2 Phase F: recovery validation under isolated, bounded failures (docs/P4D2_PROTOCOL.md section 9).

  EPY experiments/p4d2/faults.py <out.json> [--reps N]

Run only through experiments/p4d2/run_p4d2.sh. Only our own state files (under the output directory) are damaged.
Cases (each repeated N times on fresh sessions, prefix 512 + one 96-token turn, so restores use base + delta):
  missing      every chunk file of the session deleted
  truncated    newest chunk truncated to half
  corrupted    256 byte flips in the newest chunk
  corrupt_base 256 byte flips in the base chunk (no valid prefix: full recompute)
  failed_io    the store's file loader raises OSError once (an I/O failure during restore)
  press_restore  a real 2,048 MiB co-tenant starts (max rate) immediately before the restore; the frozen D2
               detector runs on live samples; after the restore the controller sheds other sessions to B_min
  press_gone_offload  co-tenant held at 1,536 MiB, detector ON, shed begins; the co-tenant is released after the
               first victim's offload; the remaining offloads must complete with valid files, and the budget may only
               rise after the frozen cooldown
Positive control: `corrupted` with an UNVERIFIED store (verify=False): the oracle must flag silent wrong outputs.

Oracle (independent of the file checksums): the in-memory fingerprint of the K/V buffers at offload must equal the
fingerprint after a full restore, and the session's token history must be unchanged. A fallback (partial restore
or recompute) is correct when it is served from a recompute of the true token history. A restore accepted with a
mismatching fingerprint is a SILENT WRONG output and counts as failure.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4c1"))
import sensors as S  # noqa: E402
import detect as DT  # noqa: E402
import mlx.core as mx  # noqa: E402
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402
import kvdelta as KD  # noqa: E402
import rtc as R  # noqa: E402
from adaptive_memory.runtime.mem_workload import BackgroundWorkload  # noqa: E402

CASES = ["missing", "truncated", "corrupted", "corrupt_base", "failed_io", "press_restore", "press_gone_offload"]
N_NEXT = 8


def build(store, tok, sid, seed):
    store.extend(sid, R.text_ids(tok, seed, 512))
    store.decode(sid, 4)
    store.persist(sid)                                        # base
    store.extend(sid, R.text_ids(tok, seed + 1, 96))          # one more turn -> delta at offload
    store.decode(sid, 4)


def run_case(case, rep, store, tok, lm, w, smp, fz, log):
    sid = f"{case}_{rep}"
    build(store, tok, sid, 100 * rep + CASES.index(case) * 7 + 5)
    x = store.s[sid]
    fp_ref = R.fingerprint(x.cache)
    tokens_ref = list(x.tokens)
    rec = {"case": case, "rep": rep, "verify": store.verify}
    others = []
    if case in ("press_restore", "press_gone_offload"):
        for j in range(3):                                    # other resident sessions the controller may shed
            o = f"{sid}_o{j}"
            store.extend(o, R.text_ids(tok, 5000 + 31 * rep + j, 512)); others.append(o)
    n, _ = store.offload(sid)
    rec["offload_bytes"] = n
    # ---- inject
    if case == "missing":
        for c in x.chunks:
            os.remove(c["file"])
    elif case == "truncated":
        store.damage(sid, "truncate", rep)
    elif case == "corrupted":
        store.damage(sid, "flip", rep)
    elif case == "corrupt_base":
        base = x.chunks[0]["file"]
        saved = x.chunks
        x.chunks = [x.chunks[0]]; store.damage(sid, "flip", rep); x.chunks = saved
    elif case == "failed_io":
        orig = store._load
        state = {"n": 0}

        def bad(path):
            state["n"] += 1
            if state["n"] == 1:
                raise OSError("injected I/O failure")
            return orig(path)
        store._load = bad
    # ---- pressure scenarios (real co-tenant, frozen detector on live samples)
    det = None
    if case in ("press_restore", "press_gone_offload"):
        cal = DT.calibrate(smp.rows[-10:])
        det = DT.KINDS[fz["detector"]["kind"]](cal, fz["detector"]["params"])
        trace = []

        def lis(s):
            s["co_held_mb"] = next((e.get("held_mb") for e in reversed(w.events) if "held_mb" in e), 0.0)
            on, _ = det.update(s); trace.append((s["t"], on, s["co_held_mb"]))
        smp.listeners[:] = [lis]
        if case == "press_restore":
            w.set_target(2048.0, 0.0)
            time.sleep(0.3)                                   # pressure is arriving while the restore runs
    t0 = time.perf_counter()
    ok, d, info = store.restore(sid)
    rec.update({"restore_ok": ok, "restore_s": d, "info": info})
    if case == "failed_io":
        store._load = orig
    if ok and not info.get("partial"):
        rec["path"] = "restore"
        rec["fp_match"] = R.fingerprint(x.cache) == fp_ref
    elif ok:
        rec["path"] = "partial"
    else:
        rec["path"] = "recompute"
        store.forget_file(sid); store.recompute(sid)
    rec["serve_s"] = time.perf_counter() - t0
    rec["tokens_match"] = list(x.tokens) == tokens_ref
    if case == "press_restore":
        # wait for detection, then shed others (the restored, active session is protected)
        t_end = time.time() + 12
        while time.time() < t_end and not (det and trace and trace[-1][1]):
            time.sleep(0.25)
        rec["detected"] = bool(trace and trace[-1][1])
        fp0 = S.RM.proc_mem(os.getpid())["footprint_mb"]
        shed = 0
        for o in others:
            shed += store.offload(o)[0] >= 0
        mx.clear_cache(); time.sleep(0.3)
        rec["shed_sessions"] = shed
        rec["fp_release_mb"] = fp0 - S.RM.proc_mem(os.getpid())["footprint_mb"]
        rec["active_still_resident"] = store.resident(sid)
        w.set_target(0.0, 0.0, wait_s=10)
    # correctness of the served state
    if rec["path"] == "restore":
        rec["success"] = bool(rec["fp_match"]) and rec["tokens_match"]
        rec["silent_wrong"] = not rec["fp_match"]
    else:
        rec["success"] = rec["tokens_match"] and store.resident(sid)
        rec["silent_wrong"] = False
    for o in others:
        if store.has_file(o) and not store.resident(o):
            ok2, _, i2 = store.restore(o)
            rec.setdefault("others_restore_ok", []).append(ok2)
    smp.listeners[:] = []
    log.append(rec)
    for v in [sid] + others:
        if v in store.s:
            store.evict(v)
    mx.clear_cache()
    return rec


def press_gone_offload(rep, store, tok, w, smp, fz, log):
    """Shed under real pressure; the pressure disappears after the first offload. Offloads in flight must finish
    with valid files; the frozen D2 budget may rise only after COOLDOWN_S with the detector OFF."""
    sids = []
    for j in range(4):
        sid = f"pgo_{rep}_{j}"
        store.extend(sid, R.text_ids(tok, 7100 + 13 * rep + j, 512)); store.decode(sid, 4); sids.append(sid)
    fps = {v: R.fingerprint(store.s[v].cache) for v in sids}
    cal = DT.calibrate(smp.rows[-10:])
    ctl = R.Controller("D2", store, fz["b_cfg_mb"], fz["detector"], cal)
    tr = []

    def lis(s):
        s["co_held_mb"] = next((e.get("held_mb") for e in reversed(w.events) if "held_mb" in e), 0.0)
        ctl.on_sample(s); tr.append((s["t"], ctl.on2, s["co_held_mb"], ctl.budget()))
    smp.listeners[:] = [lis]
    w.set_target(1536.0, 512.0)
    t_end = time.time() + 15
    while time.time() < t_end and not ctl.on2:
        time.sleep(0.25)
    rec = {"case": "press_gone_offload", "rep": rep, "detected": ctl.on2}
    t_shed = time.time()
    done = []
    for k, v in enumerate(sids[:-1]):                 # the last session is the active one: protected
        n, d = store.offload(v); done.append({"sid": v, "bytes": n, "s": d})
        if k == 0:
            w.set_target(0.0, 0.0)                     # pressure disappears mid-shed
    rec["offloads"] = done
    # budget must not rise before cooldown after detector OFF
    t_wait = time.time() + 20
    while time.time() < t_wait and ctl.budget() < ctl.b_cfg:
        time.sleep(0.25)
    rises = [(t, b) for (t, on, h, b) in tr if t > t_shed]
    first_rise = next((t2 for (t, b), (t2, b2) in zip(rises, rises[1:]) if b2 > b), None)   # first sample at the higher budget
    rec["t_off_after_release_s"] = (ctl.t_off - t_shed) if ctl.t_off else None
    rec["rise_after_off_s"] = (first_rise - ctl.t_off) if (first_rise and ctl.t_off) else None
    rec["cooldown_respected"] = rec["rise_after_off_s"] is None or rec["rise_after_off_s"] >= R.COOLDOWN_S - 0.3
    oks = []
    for v in sids[:-1]:
        ok, _, info = store.restore(v)
        full = ok and not info.get("partial")
        oks.append(full and R.fingerprint(store.s[v].cache) == fps[v])
    rec["restores_verified_match"] = oks
    rec["success"] = rec["detected"] and all(oks) and rec["cooldown_respected"]
    rec["silent_wrong"] = False
    smp.listeners[:] = []
    for v in sids:
        store.evict(v)
    mx.clear_cache()
    log.append(rec)
    return rec


def main():
    out_path = sys.argv[1]
    reps = int(sys.argv[sys.argv.index("--reps") + 1]) if "--reps" in sys.argv else 5
    out_dir = os.path.dirname(out_path)
    fz = json.load(open(os.environ.get("P4D2_FROZEN") or os.path.join(S.ROOT, "results", "p4d2", "frozen.json")))
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    smp = S.Sampler(mx=mx); smp.start()
    w = BackgroundWorkload({"max_mb": 2048.0}, log_path=os.path.join(out_dir, "cotenant_faults.jsonl"),
                           python=S.VENV_PY).start()
    guard = S.Guard()
    log, written = [], 0
    out = {"reps": reps, "cases": CASES, "log": log}
    try:
        for verify in (True, False):
            work = os.path.join(out_dir, f"work_faults_{int(verify)}")
            store = KD.DeltaStore(lm, work, mode="compact", verify=verify)
            cases = CASES if verify else ["corrupted"]
            for rep in range(reps):
                for c in cases:
                    if smp.rows and guard.check(smp.rows[-1]):
                        raise RuntimeError("guard: " + guard.tripped)
                    if c == "press_gone_offload":
                        r = press_gone_offload(rep, store, tok, w, smp, fz, log)
                    else:
                        r = run_case(c, rep, store, tok, lm, w, smp, fz, log)
                    print(c, verify, rep, r.get("path"), "success", r.get("success"), "silent", r.get("silent_wrong"), flush=True)
                    if c.startswith("press"):
                        w.set_target(0.0, 0.0, wait_s=10); time.sleep(8)
            written += store.bytes_written
            store.drop_all(); shutil.rmtree(work, ignore_errors=True)
    finally:
        out["cotenant_safety"] = w.safety_events()
        out["guard"] = guard.tripped
        w.set_target(0.0, 0.0, wait_s=10); w.stop(); smp.stop()
        pm = S.RM.proc_mem(os.getpid()) or {}
        out["proc_disk_written_mb"] = pm.get("disk_written_mb"); out["store_bytes_written"] = written
        json.dump(out, open(out_path, "w"), indent=1, default=str)


if __name__ == "__main__":
    main()
