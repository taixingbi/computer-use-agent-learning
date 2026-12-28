"""P4-A follow-up 2: thermal soak, continuous load (A) vs load with cooling gaps (B). docs/P4A_THERMAL_PROTOCOL.md.

  python experiments/p4a/thermal_soak.py smoke
  python experiments/p4a/thermal_soak.py run

Expects Gemma (32K, parallel 1) and the Nomic embedder loaded (the chain script does this). Fixed 4,096-token
prompts with a unique first line: every request is a cold prefill by construction. No allocator, no retrieval.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("p4a_run", HERE / "run.py")
RUN = importlib.util.module_from_spec(_spec)
sys.modules["p4a_run"] = RUN
_spec.loader.exec_module(RUN)

KM, R, O, DEV, mon, P3C = RUN.KM, RUN.R, RUN.O, RUN.DEV, RUN.mon, RUN.P3C

ORDER = "ABBABAAB"
PLANS = {
    "smoke": {"order": "AB", "blocks_per_seg": 1, "units": 2, "gap_s": {"A": 3, "B": 6}, "prompt_tokens": 4096,
              "idle_s": 5, "cool_min_s": 5, "cool_max_s": 10, "max_elapsed_s": 600, "out": "thermal_smoke"},
    "run": {"order": ORDER, "blocks_per_seg": 3, "units": 6, "gap_s": {"A": 10, "B": 60}, "prompt_tokens": 4096,
            "idle_s": 120, "cool_min_s": 120, "cool_max_s": 600, "max_elapsed_s": 3000, "out": "thermal"},
}
SWAP_GROWTH_ABORT_MB = 512
MAX_ERRORS = 3


def schedule(order: str, blocks_per_seg: int):
    """[(block_index, segment_index, condition)] in run order."""
    out, b = [], 0
    for s, c in enumerate(order):
        for _ in range(blocks_per_seg):
            out.append((b, s, c)); b += 1
    return out


class Clock:
    """The three time axes of the protocol: elapsed wall time, cumulative active inference time, time since previous."""
    def __init__(self):
        self.t0 = None
        self.active = 0.0
        self.prev_end = None

    def before(self, t):
        if self.t0 is None:
            self.t0 = t
        return {"elapsed_s": t - self.t0, "cum_active_s": self.active,
                "since_prev_s": (t - self.prev_end) if self.prev_end is not None else None}

    def after(self, t_start, t_end):
        self.active += t_end - t_start
        self.prev_end = t_end


class Stop(SystemExit):
    pass


class Guards:
    def __init__(self, ph, max_elapsed_s):
        self.swap0 = R.swap()["swap_used_mb"]
        self.serious_prev = False
        self.errors = 0
        self.ph = ph
        self.max_elapsed_s = max_elapsed_s
        self.t0 = time.time()

    def check(self, run):
        run.checks()                                    # SafetyGuard, power change, battery policy (existing)
        th = O.thermal_state()
        if th is not None and th >= 3:
            self._stop("thermal_critical", th=th)
        if th is not None and th >= 2 and self.serious_prev:
            self._stop("thermal_serious_twice", th=th)
        self.serious_prev = th is not None and th >= 2
        sw = R.swap()["swap_used_mb"]
        if sw - self.swap0 > SWAP_GROWTH_ABORT_MB:
            self._stop("swap_growth", swap_mb=sw, swap0_mb=self.swap0)
        if self.errors >= MAX_ERRORS:
            self._stop("errors", n=self.errors)
        if time.time() - self.t0 > self.max_elapsed_s:
            self._stop("elapsed_cap", elapsed_s=time.time() - self.t0)
        return th

    def _stop(self, reason, **kw):
        self.ph.mark("STOP", reason=reason, **kw)
        raise Stop(f"STOP: {reason} {kw}")


def cool_start(ph, P):
    """Idle until the OS thermal state is nominal: at least cool_min_s, at most cool_max_s."""
    ph.mark("COOL", thermal=O.thermal_state())
    t0 = time.time()
    time.sleep(P["cool_min_s"])
    while O.thermal_state() not in (0, None) and time.time() - t0 < P["cool_max_s"]:
        time.sleep(10)
    th = O.thermal_state()
    ph.mark("COOL", "end", waited_s=time.time() - t0, thermal=th, nominal=th == 0)
    return th == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag", choices=list(PLANS))
    P = PLANS[ap.parse_args().tag]
    out = RUN.OUT / P["out"]
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    pf = P3C.preflight(DEV.P3R.clients()[1])
    if pf["battery_policy"] is not None or pf["pressure"] > 1 or pf["power"].get("power_source") != "AC Power":
        raise SystemExit(f"preflight failed: {pf}")
    (out / "preflight_pre.json").write_text(json.dumps(pf, indent=1))
    ph = RUN.Phases(out)
    run = RUN.P4Runner(P["out"], P["out"])
    ph.sampler = run.sampler
    ph.mark("RUN", plan=P, power=mon.power_record(), display_asleep=O.display_asleep())
    try:
        work = out / "work"
        meta = KM.make_corpus(work / "kcorpus")
        base = RUN.filler(work / "kcorpus")
        nominal = cool_start(ph, P)
        ph.mark("IDLE0"); time.sleep(P["idle_s"]); ph.mark("IDLE0", "end")
        g = Guards(ph, P["max_elapsed_s"])
        clk = Clock()

        def one(kind, meta_):
            nonce = os.urandom(6).hex()
            prompt = RUN.make_prompt(run, base, P["prompt_tokens"], nonce)
            th0 = g.check(run)
            t = clk.before(time.time())
            m = {**meta_, **t, "kind": kind, "req_id": nonce, "thermal_before": th0}
            if kind == "probe":
                res = run.probe(prompt, m)
            else:
                res, _ = run.send(prompt, m)
            if res is None:
                run.write({**m, "skipped": "dispatch_guard"}); return
            clk.after(res["wall_start"], res["wall_end"])
            if res.get("error"):
                g.errors += 1
            run.write({**m, **res})

        for b, s, c in schedule(P["order"], P["blocks_per_seg"]):
            gap = P["gap_s"][c]
            ph.mark("GAP", cond=c, block=b, gap_s=gap); time.sleep(gap); ph.mark("GAP", "end", block=b)
            bid = f"T-{b:02d}{c}-{os.urandom(3).hex()}"
            ph.mark("BLOCK", block=b, seg=s, cond=c, session=bid, thermal=O.thermal_state(),
                    display_asleep=O.display_asleep())
            for u in range(P["units"]):
                base_meta = {"tag": run.tag, "wl": "TS", "session": bid, "block": b, "seg": s, "cond": c,
                             "gap_s": gap, "pos": u + 1}
                one("probe", base_meta)
                one("stream", base_meta)
            ph.mark("BLOCK", "end", block=b)
        ph.mark("IDLE1"); time.sleep(P["idle_s"]); ph.mark("IDLE1", "end")
        ph.mark("RUN_OK", cool_start_nominal=nominal)
    except Stop as e:
        print(e, flush=True)
        run.save("aborted", event="soak_stop", reason=str(e))
    finally:
        run.save(event="retries", n=run.n_retries)
        run.finish()
        shutil.rmtree(out / "work", ignore_errors=True)
        shutil.rmtree(out / "stores", ignore_errors=True)
        ph.mark("RUN", "end", power=mon.power_record())


if __name__ == "__main__":
    main()
