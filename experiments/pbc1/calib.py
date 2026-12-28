"""PB-C1 calibration controller (protocol: docs/PAPER_B_C1_CALIBRATION_PROTOCOL.md).

One trial = baseline -> stepped ramp (gated on OBSERVED headroom) -> passive hold (allocation fixed) ->
maintained hold (bounded feedback on observed headroom) -> release (munmap) -> recovery window.
Optional LLM workload (--llm): a fixed, bounded request stream to the already-loaded LM Studio model.

Safety layers (protocol section 4):
  L1 controller : drops 256 MiB whenever a 4 Hz sample shows headroom < SOFT_FLOOR (4,608 MiB)
  L2 stressor   : never grows below 4,608 + 64; releases everything at headroom < 4,352, pressure >= 2,
                  swap growth > 128 MiB, lifetime limit, controller death
  L3 watchdog   : separate process; SIGKILLs the stressor at headroom < 4,096, pressure >= 2, swap growth
                  > 256 MiB, footprint > cap + 256, time limit, controller death, sleep jump
  L4 controller : after a stressor stop, if headroom stays < 4,096 for 5 s the LLM workload stops and the run
                  aborts; also aborts on battery power, thermal level >= 2 before a trial, or a sleep jump.
Usage:  .venv/bin/python experiments/pbc1/calib.py --tag N1 [--llm] [--cap-mb 9216]
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import metrics as M  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.environ.get("PBC1_OUT") or os.path.join(ROOT, "results", "pbc1")   # override: development runs only
SCALE = float(os.environ.get("PBC1_TIME_SCALE", "1"))                        # != 1: development runs only

BAND_LO, BAND_HI = 4864.0, 5632.0      # target headroom band (protocol section 3)
SOFT_FLOOR = 4608.0                    # L1
GUARD = 4096.0                         # Paper A guard; L3/L4
STEP_MB, MAINT_STEP_MB = 256, 128
T_WARM, T_BASE, T_PASSIVE, T_MAINT, T_RELEASE = (x * SCALE for x in (60.0, 30.0, 60.0, 60.0, 60.0))
RAMP_MAX_S, DWELL_S = 300.0, 4.0
STRESSOR_CFG = {"tick_s": 0.1, "touch_period_s": 1.0, "grow_floor_mb": SOFT_FLOOR, "release_floor_mb": 4352.0,
                "max_swap_growth_mb": 128.0, "max_life_s": 560.0, "max_blocks_per_tick": 4}
WATCHDOG = {"period_s": 0.25, "kill_headroom_mb": GUARD, "kill_swap_growth_mb": 256.0, "kill_after_s": 580.0,
            "sleep_jump_s": 10.0}
MODEL = "qwen/qwen3-vl-8b"
URL = "http://127.0.0.1:1234/v1/chat/completions"
PROMPT_BODY = "\n".join(
    f"Record {i:03d}: sensor bank {i % 7} reported reading {(i * 37) % 101} at step {i * 3}; status nominal, "
    f"calibration offset {(i * 13) % 17} units, operator note {(i * 29) % 53}." for i in range(60))
REQ_PERIOD_S, MAX_TOKENS = 6.0, 64


def ac_power() -> bool:
    try:
        return "AC Power" in subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=5).stdout
    except Exception:  # noqa: BLE001
        return False


def thermal() -> int | None:
    try:
        return int(subprocess.run(["notifyutil", "-g", "com.apple.system.thermalpressurelevel"], capture_output=True,
                                  text=True, timeout=3).stdout.split()[-1])
    except Exception:  # noqa: BLE001
        return None


class Abort(Exception):
    pass


class Trial:
    def __init__(self, tag: str, llm: bool, cap_mb: float):
        self.tag, self.llm, self.cap = tag, llm, cap_mb
        self.dir = os.path.join(OUT, tag)
        os.makedirs(self.dir, exist_ok=False)
        self.phase = "init"
        self.held = 0.0
        self.samples: list[dict] = []
        self.events: list[dict] = []
        self.requests: list[dict] = []
        self.halt = threading.Event()
        self.llm_halt = threading.Event()
        self.lock = threading.Lock()
        self.stressor = None
        self.llm_pid = M.R.find_llm_pid() if llm else None
        self.wall0, self.mono0 = time.time(), time.monotonic()
        self.abort_reason = None
        self._target = 0.0
        self.holding = False
        self.l1_drops = 0
        self._sf = open(os.path.join(self.dir, "samples.jsonl"), "w")
        self._ef = open(os.path.join(self.dir, "events.jsonl"), "w")

    # ---------------------------------------------------------------- logging
    def ev(self, **d):
        d = {"t": time.time(), "phase": self.phase, **d}
        with self.lock:
            self.events.append(d)
            self._ef.write(json.dumps(d) + "\n"); self._ef.flush()

    # ---------------------------------------------------------------- sampler (4 Hz) + L1/L4 checks
    def _sampler(self):
        last_wall, last_mono = time.time(), time.monotonic()
        low_since = None
        last_l1 = 0.0
        while not self.halt.is_set():
            pids = {"llm": self.llm_pid}
            if self.stressor and self.stressor.poll() is None:
                pids["stressor"] = self.stressor.pid
            s = M.sample(pids)
            s.update(phase=self.phase, held_mb=self.held, el=s["mono"] - self.mono0)
            with self.lock:
                self.samples.append(s)
                self._sf.write(json.dumps(s) + "\n")
            wall, mono = s["t"], s["mono"]
            if (wall - last_wall) - (mono - last_mono) > 10.0:
                self.abort_reason = "wall-clock jump (sleep?)"
            last_wall, last_mono = wall, mono
            if (s["headroom_mb"] < SOFT_FLOOR and self._target > 0 and self.stressor_alive()
                    and mono - last_l1 > 2.0):
                last_l1 = mono
                self.l1_drops += 1
                self.set_target(max(0.0, self._target - STEP_MB), why="L1 soft floor")
            stressor_live = self.stressor is not None and self.stressor.poll() is None
            if s["headroom_mb"] < GUARD and self.llm and not self.llm_halt.is_set():
                self.llm_halt.set()
                self.abort_reason = self.abort_reason or f"headroom {s['headroom_mb']:.0f} < guard: LLM requests stopped (L4b)"
            if s["headroom_mb"] < GUARD and not stressor_live:
                low_since = low_since or mono
                if mono - low_since > 5.0:
                    self.abort_reason = "headroom < guard for 5 s with no stressor (L4)"
            else:
                low_since = None
            time.sleep(0.25)

    def recent(self, seconds: float, key="headroom_mb"):
        with self.lock:
            now = time.monotonic()
            xs = [s[key] for s in self.samples if now - s["mono"] <= seconds]
        return statistics.median(xs) if xs else None

    # ---------------------------------------------------------------- LLM workload
    def _llm(self):
        k = 0
        while not (self.halt.is_set() or self.llm_halt.is_set()):
            start = time.monotonic()
            body = {"model": MODEL, "temperature": 0, "max_tokens": MAX_TOKENS, "stream": True,
                    "stream_options": {"include_usage": True},
                    "messages": [{"role": "user", "content": f"Request {uuid.uuid4()}.\n{PROMPT_BODY}\n"
                                  "In one sentence, which sensor bank appears most often?"}]}
            rec = {"k": k, "phase": self.phase, "t": time.time(), "el": start - self.mono0, "held_mb": self.held}
            try:
                req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                                             headers={"Content-Type": "application/json"})
                ttft = None; ntok = 0; usage = None
                with urllib.request.urlopen(req, timeout=120) as r:
                    for raw in r:
                        line = raw.decode().strip()
                        if not line.startswith("data:") or line == "data: [DONE]":
                            continue
                        d = json.loads(line[5:])
                        if d.get("usage"):
                            usage = d["usage"]
                        ch = d.get("choices") or []
                        if ch and (ch[0].get("delta") or {}).get("content"):
                            ttft = ttft or time.monotonic() - start
                            ntok += 1
                rec.update(ok=True, ttft_s=ttft, e2e_s=time.monotonic() - start, chunks=ntok,
                           prompt_tokens=(usage or {}).get("prompt_tokens"),
                           completion_tokens=(usage or {}).get("completion_tokens"))
            except Exception as e:  # noqa: BLE001
                rec.update(ok=False, error=str(e)[:200], e2e_s=time.monotonic() - start)
            rec["phase_end"] = self.phase
            with self.lock:
                self.requests.append(rec)
            k += 1
            self.halt.wait(max(0.0, REQ_PERIOD_S - (time.monotonic() - start)))

    # ---------------------------------------------------------------- stressor control
    def _reader(self):
        for line in self.stressor.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                d = {"raw": line.strip()}
            if "held_mb" in d:
                self.held = float(d["held_mb"])
            if d.get("event") == "hold":
                self.holding = True
            elif d.get("event") in ("status", "reached"):
                self.holding = bool(d.get("holding"))
            if d.get("event") != "status":
                self.ev(src="stressor", **{k: v for k, v in d.items() if k != "t"})

    def start_stressor(self):
        py = sys.executable
        self.stressor = subprocess.Popen([py, os.path.join(HERE, "stressor.py"),
                                          json.dumps({**STRESSOR_CFG, "cap_mb": self.cap}), str(os.getpid())],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        threading.Thread(target=self._reader, daemon=True).start()
        t = time.time() + 30
        while time.time() < t and not any(e.get("event") == "ready" for e in self.events):
            time.sleep(0.1)
        wd = {**WATCHDOG, "kill_fp_mb": self.cap + 256.0}
        self.watchdog = subprocess.Popen([py, os.path.join(HERE, "watchdog.py"), json.dumps(wd),
                                          str(self.stressor.pid), str(os.getpid()),
                                          os.path.join(self.dir, "watchdog.jsonl")])

    def set_target(self, mb: float, why: str):
        if not self.stressor or self.stressor.poll() is not None:
            return
        try:
            self.stressor.stdin.write(json.dumps({"target_mb": mb}) + "\n"); self.stressor.stdin.flush()
        except (BrokenPipeError, OSError):
            return
        self.ev(src="controller", event="set_target", target_mb=mb, why=why)
        self._target = mb

    def stressor_alive(self):
        return self.stressor is not None and self.stressor.poll() is None

    def check(self):
        if self.abort_reason:
            raise Abort(self.abort_reason)

    def wait(self, seconds: float, tick=None):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.check()
            if tick:
                tick()
            time.sleep(0.25)

    # ---------------------------------------------------------------- the trial
    def run(self):
        meta = {"tag": self.tag, "llm": self.llm, "cap_mb": self.cap, "band": [BAND_LO, BAND_HI],
                "soft_floor": SOFT_FLOOR, "guard": GUARD, "stressor_cfg": STRESSOR_CFG, "watchdog": WATCHDOG,
                "time_scale": SCALE, "dev_out": bool(os.environ.get("PBC1_OUT")), "ac_power": ac_power(), "thermal_start": thermal(), "llm_found": bool(self.llm_pid),
                "start": time.time()}
        if not meta["ac_power"]:
            raise Abort("not on AC power")
        if (meta["thermal_start"] or 0) >= 2:
            raise Abort("thermal level >= 2 before trial")
        if self.llm and not self.llm_pid:
            raise Abort("LLM process not found")
        threading.Thread(target=self._sampler, daemon=True).start()
        if self.llm:
            threading.Thread(target=self._llm, daemon=True).start()
        stop = {}
        try:
            if self.llm:
                self.phase = "warmup"; self.ev(src="controller", event="phase")
                self.wait(T_WARM)
            self.phase = "baseline"; self.ev(src="controller", event="phase")
            self.wait(T_BASE)
            meta["baseline_headroom_mb"] = self.recent(T_BASE)
            if meta["baseline_headroom_mb"] < BAND_HI + STEP_MB:
                meta["note"] = "baseline already near/in band"
            self.start_stressor()
            # ---- ramp
            self.phase = "ramp"; self.ev(src="controller", event="phase")
            t0 = time.monotonic(); ramp_end = "time"
            while time.monotonic() - t0 < RAMP_MAX_S:
                if not self.stressor_alive():
                    ramp_end = "stressor stopped"; break
                h = self.recent(2.0)
                if h is not None and h <= BAND_HI:
                    ramp_end = "band"; break
                if self._target >= self.cap:
                    ramp_end = "cap"; break
                if self.holding:
                    ramp_end = "grow floor"; break
                self.set_target(min(self.cap, self._target + STEP_MB), why="ramp step")
                self.wait(DWELL_S)
            meta.update(ramp_end=ramp_end, ramp_s=time.monotonic() - t0, band_entry_held_mb=self.held,
                        band_entry_headroom_mb=self.recent(2.0))
            # ---- passive hold: allocation fixed (only the L1 soft floor may lower it)
            self.phase = "hold_passive"; self.ev(src="controller", event="phase")
            self.wait(T_PASSIVE)
            # ---- maintained hold: bounded feedback on observed headroom
            self.phase = "hold_maint"; self.ev(src="controller", event="phase")
            corr = {"up": 0, "down": 0}
            last = [time.monotonic()]

            def maint():
                if time.monotonic() - last[0] < 3.0 or not self.stressor_alive():
                    return
                last[0] = time.monotonic()
                h = self.recent(3.0)
                if h > BAND_HI and self._target + MAINT_STEP_MB <= self.cap:
                    self.set_target(self._target + MAINT_STEP_MB, why="maint up"); corr["up"] += 1
                elif h < BAND_LO and self._target > 0:
                    self.set_target(max(0.0, self._target - MAINT_STEP_MB), why="maint down"); corr["down"] += 1
            self.wait(T_MAINT, tick=maint)
            meta["maint_corrections"] = corr
            meta["held_end_mb"] = self.held
            # ---- release
            self.phase = "release"; self.ev(src="controller", event="phase")
            meta["release_t"] = time.time()
            self.stop_stressor()
            self.wait(T_RELEASE)
        except Abort as e:
            stop["abort"] = str(e)
            self.ev(src="controller", event="abort", reason=str(e))
        finally:
            self.stop_stressor()
            self.phase = "end"
            self.halt.set()
            time.sleep(1.0)
            meta.update(stop, end=time.time(), thermal_end=thermal(), ac_power_end=ac_power(),
                        stressor_rc=self.stressor.returncode if self.stressor else None,
                        n_requests=len(self.requests), l1_drops=self.l1_drops)
            with open(os.path.join(self.dir, "requests.jsonl"), "w") as f:
                for r in self.requests:
                    f.write(json.dumps(r) + "\n")
            with open(os.path.join(self.dir, "meta.json"), "w") as f:
                json.dump(meta, f, indent=1)
            self._sf.close(); self._ef.close()
        return meta

    def stop_stressor(self):
        if self.stressor and self.stressor.poll() is None:
            try:
                self.stressor.stdin.write(json.dumps({"cmd": "exit"}) + "\n"); self.stressor.stdin.flush()
            except (BrokenPipeError, OSError):
                pass
            try:
                self.stressor.wait(10)
            except subprocess.TimeoutExpired:
                self.stressor.kill(); self.stressor.wait(5)
            self.ev(src="controller", event="stressor_stopped", rc=self.stressor.returncode)
        wd = getattr(self, "watchdog", None)
        if wd:
            try:
                wd.wait(5)
            except subprocess.TimeoutExpired:
                wd.terminate()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--llm", action="store_true")
    ap.add_argument("--cap-mb", type=float, default=None)
    a = ap.parse_args()
    cap = a.cap_mb if a.cap_mb is not None else (4096.0 if a.llm else 9216.0)
    tr = Trial(a.tag, a.llm, cap)
    meta = tr.run()
    print(json.dumps({k: meta.get(k) for k in ("tag", "ramp_end", "band_entry_held_mb", "band_entry_headroom_mb",
                                               "baseline_headroom_mb", "maint_corrections", "abort",
                                               "stressor_rc", "n_requests")}, default=str))


if __name__ == "__main__":
    main()
