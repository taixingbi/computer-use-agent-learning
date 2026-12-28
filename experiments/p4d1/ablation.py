"""P4-D1 Phase E: measured controller ablation (docs/P4D1_PROTOCOL.md section 8).

  EPY experiments/p4d1/ablation.py <out_dir> <plan> [--part K/N]
      plan: dev (1 dev device, 12 requests, LRU/PRR/PRR-INC) | primary (6 holdout devices x 30 requests, 6 policies)

Run only through experiments/p4d0/run_mlx.sh. The execution model is the same as P4-D0: one worker, FIFO dispatch and
a virtual clock that skips idle gaps. Every prefill, restore, offload write, fsync and SHA-256 runs for real.

Labels:
  * Token content is synthetic, and the mixing of sessions onto devices is synthetic. Session timing comes from
    the public trace.
  * The memory budget of the reactive policies is the section 7.2 rule applied to LIVE OS signals.
  * A real bounded co-tenant (2,048 MiB) is held during requests [10, 20) of every run, for every policy.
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
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "p4c1"))
import ossignals as O  # noqa: E402
import controller as Ctl  # noqa: E402
import mlx.core as mx  # noqa: E402
import offload_cost as OC  # noqa: E402
from mlx_vlm import load  # noqa: E402
import kvdelta as D  # noqa: E402
import kvctl as K  # noqa: E402
from resource_test import Guard, CO_LIMITS, VENV_PY, COTENANT_MB, RAMP_MB_S  # noqa: E402
from adaptive_memory.runtime.mem_workload import BackgroundWorkload  # noqa: E402

T = Ctl.T
MiB = 2**20
LAM = 2.0
BUDGET_MB = 256.0
N_DEV, N_REQ = 6, 30
CO_ON, CO_OFF = 10, 20
D0_ABLATION_DEVICES = {37, 22, 28, 38, 58, 18}
RUN_WRITE_BUDGET_GB = 15.0
POLICY_SPECS = {   # name: (controller policy, store mode)
    "LRU": ("LRU", "full"), "REACT": ("REACT", "full"), "PRED": ("PRED", "full"),
    "PRED_REACT": ("PRED_REACT", "full"), "PRR": ("PRR", "full"), "PRR-INC": ("PRR", "compact")}
FROZEN = os.path.join(T.ROOT, "results", "p4d1", "utility", "frozen.json")


def select_devices(split, n_dev, n_req, exclude=()):
    reqs = T.prepared("conversation")
    devs = T.devices(reqs, split, T.CONDITIONS["normal"][2])

    def rank(k):
        d = devs[k][:n_req]
        sids = [r["sid"] for r in d]
        return (-(len(sids) - len(set(sids))), -len(devs[k]), k)
    order = [k for k in sorted(range(len(devs)), key=rank) if k not in exclude][:n_dev]
    out = []
    for k in order:
        d = devs[k][:n_req]
        t0 = d[0]["t"]
        out.append({"device": f"{split}:{k}", "requests": [{"rid": j, "sid": r["sid"], "arr": r["t"] - t0, "inp": r["inp"]}
                                                          for j, r in enumerate(d)]})
    return out


class Ids:
    def __init__(self, tok):
        self.tok, self.c = tok, {}

    def __call__(self, dev, sid, turn, n):
        key = (dev, sid, turn, n)
        if key not in self.c:
            s = Ctl.hseed(dev, sid, turn) % 10**6
            self.c[key] = self.tok.encode(OC.text(s, n * 2))[:n]
            assert len(self.c[key]) == n
        return self.c[key]


def one_run(lm, ids, tr, name, fz, work, written_so_far):
    pol, mode = POLICY_SPECS[name]
    predict, react, recover = Ctl.POLICIES[pol]
    st = D.DeltaStore(lm, os.path.join(work, f"{tr['device'].replace(':', '_')}_{name}"), mode=mode, verify=recover)
    sel = fz["selected"]
    opt = {"lam": LAM, "theta": fz["thetas"][str(LAM)][sel], "model": fz["models"][sel], "budget_mb": BUDGET_MB,
           "events": None, "inj_flip": 0.10, "inj_delete": 0.05, "defer": react,
           "write_budget_left_gb": min(RUN_WRITE_BUDGET_GB, 40.0 - written_so_far)}
    rb = None
    if react:
        rb = O.ResourceBudget(BUDGET_MB)
        opt["resource"] = rb
    run = Ctl.Run(st, ids, tr, pol, fz["costm"], opt)
    if rb is not None:
        rb.calibrate()
    guard = Guard()
    fp, co_log = [], []
    w = BackgroundWorkload({**CO_LIMITS}, log_path=os.path.join(work, f"co_{name}.jsonl"), python=VENV_PY).start()

    def hooks(n, when):
        if when == "before":
            if n == CO_ON:
                e = w.set_target(COTENANT_MB, RAMP_MB_S, wait_s=15)
                co_log.append({"n": n, "target": COTENANT_MB, "reached": e is not None, "t": time.time()})
                if rb is not None:
                    rb.tick(force=True)
            elif n == CO_OFF:
                e = w.set_target(0.0, 0.0, wait_s=15)
                co_log.append({"n": n, "target": 0.0, "reached": e is not None, "t": time.time()})
        else:
            s = O.sample()
            fp.append({"n": n, "footprint_mb": s["footprint_mb"], "avail_mb": s["avail_mb"], "pressure": s["pressure"],
                       "swap_mb": s["swap_used_mb"], "resident_mb": st.resident_bytes() / MiB,
                       "b": run.budget_trace[-1][1] if run.budget_trace else None, "co_on": CO_ON <= n < CO_OFF})
            if guard.check(s) or w.safety_events():
                raise RuntimeError(f"SAFETY {guard.tripped} {w.safety_events()}")
    err = None
    t0 = time.time()
    try:
        t_end = run.run(hooks=hooks)
    except Exception as e:  # noqa: BLE001
        err, t_end = f"{type(e).__name__}: {e}", None
    finally:
        w.set_target(0.0, 0.0, wait_s=10)
        safety = w.safety_events()
        w.stop()
    res = {"device": tr["device"], "policy": name, "mode": mode, "error": err, "t_end": t_end, "wall_s": time.time() - t0,
           "records": run.recs, "mem_trace": run.mem_trace, "budget_trace": run.budget_trace,
           "offload_log": run.offload_log, "evict_log": run.evict_log, "ctrl_s": run.ctrl_s,
           "deferred_steps": run.deferred_steps, "bytes_written": st.bytes_written, "files_written": st.files_written,
           "ops": st.ops, "footprint": fp, "cotenant": co_log, "cotenant_safety": safety, "guard": guard.tripped,
           "injected_left": dict(run.injected),
           "resource_log": [{k: x[k] for k in ("t", "avail_mb", "external_mb", "ext_hi", "ext_sd", "loss_mb", "pressure",
                                                "swap_used_mb", "b_applied_mb", "cost_s", "trigger")} for x in (rb.log if rb else [])]}
    st.drop_all()
    shutil.rmtree(st.work, ignore_errors=True)
    mx.clear_cache()
    return res


def main():
    out_dir, plan = sys.argv[1], sys.argv[2]
    part = sys.argv[sys.argv.index("--part") + 1] if "--part" in sys.argv else "1/1"
    k, n = map(int, part.split("/"))
    os.makedirs(out_dir, exist_ok=True)
    fz = json.load(open(FROZEN))
    if plan == "dev":
        devs = select_devices("dev", 1, 12)
        pols = ["LRU", "PRR", "PRR-INC"]
    else:
        devs = select_devices("holdout", N_DEV, N_REQ, exclude=D0_ABLATION_DEVICES)
        pols = list(POLICY_SPECS)
    devs = devs[k - 1::n]
    work = os.path.join(out_dir, f"work_{k}")
    os.makedirs(work, exist_ok=True)
    model, proc = load(OC.MODEL_DIR)
    lm = model.language_model
    tok = getattr(proc, "tokenizer", proc)
    ids = Ids(tok)
    w = D.DeltaStore(lm, work); w.extend("w", ids("warm", 0, 0, 1024)); w.evict("w"); mx.clear_cache()
    prior = 0.0
    for f in os.listdir(out_dir):
        if f.startswith("runs_") and f.endswith(".jsonl"):
            prior += sum(json.loads(l)["bytes_written"] for l in open(os.path.join(out_dir, f))) / 1e9
    path = os.path.join(out_dir, f"runs_{k}.jsonl")
    try:
        for tr in devs:
            for name in pols:
                r = one_run(lm, ids, tr, name, fz, work, prior)
                prior += r["bytes_written"] / 1e9
                with open(path, "a") as fh:
                    fh.write(json.dumps(r, default=str) + "\n")
                recs = r["records"]
                tt = sorted(x["ttft_s"] for x in recs)
                print(tr["device"], name, "err" if r["error"] else "ok", len(recs),
                      round(tt[len(tt) // 2], 3) if tt else None, round(r["bytes_written"] / 1e9, 3), r["error"], flush=True)
                if r["error"] and "SAFETY" in r["error"]:
                    print("SAFETY STOP", flush=True)
                    return 5
                if prior > 40.0:
                    print("PHASE E WRITE BUDGET REACHED", flush=True)
                    return 6
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
