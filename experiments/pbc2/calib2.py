"""PB-C2 trial orchestrator (protocol docs/PAPER_B_C2_CALIBRATION_PROTOCOL.md).

One feedback trial = LLM warm-up 60 s -> baseline 30 s -> control (stressor in auto mode; the controller ramps
into the band itself) until first band entry of the observed 6 s trough + 30 s settle + 120 s measurement window
-> release (stressor exit, munmap) -> 30 s recovery.
Workload: identical to PB-C1 (prompt, period, max_tokens imported from experiments/pbc1/calib.py), with a seeded
request nonce (seed = trial seed) instead of uuid4.
Orchestrator safety (in addition to the stressor's own rules and the independent watchdog):
  L1   raw headroom < 4,608 MiB          -> shed 256 MiB (at most every 2 s)
  L4b  raw headroom < 4,096 MiB          -> stop LLM requests at once, abort
  T    thermal level >= 2 (every 5 s)    -> abort (release)
  U    sampler loop lag > 2 s            -> abort (system unresponsive)
  W    watchdog process gone             -> stop the stressor, abort
  P    battery power or sleep jump       -> abort
Usage: calib2.py --tag F1 --seed 1001
"""
from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "pbc1"))
import metrics as M  # noqa: E402
from calib import MAX_TOKENS, MODEL, PROMPT_BODY, REQ_PERIOD_S, URL, ac_power, thermal  # noqa: E402  (PB-C1 workload)
from trough_controller import PARAMS  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.environ.get("PBC2_OUT") or os.path.join(ROOT, "results", "pbc2")
L, H = PARAMS["L"], PARAMS["H"]
SOFT_FLOOR, GUARD = 4608.0, 4096.0
T_WARM, T_BASE, T_SETTLE, T_WINDOW, T_RECOVER = 60.0, 30.0, 30.0, 120.0, 30.0
T_ENTRY_MAX = 120.0
# Run configuration. Defaults reproduce PB-C2; PB-C2b passes --period 12 --window-s 12 (--mode fixed|feedback).
RUN = {"period_s": REQ_PERIOD_S, "W": PARAMS["W"], "mode": "feedback", "llm": True, "preflight": False}
FIXED_STEP_MB, FIXED_DWELL_S = 256, 4.0
CAP = 4096.0
STRESSOR_CFG = {"tick_s": 0.1, "touch_period_s": 1.0, "grow_floor_mb": SOFT_FLOOR, "release_floor_mb": 4352.0,
                "max_swap_growth_mb": 64.0, "max_life_s": 420.0, "max_blocks_per_tick": 4, "cap_mb": CAP}
WATCHDOG = {"period_s": 0.25, "kill_headroom_mb": GUARD, "kill_swap_growth_mb": 128.0, "kill_after_s": 440.0,
            "sleep_jump_s": 10.0, "kill_fp_mb": CAP + 256.0, "heartbeat_stale_s": 3.0, "kill_thermal": 2,
            "thermal_every_s": 5.0}


class Abort(Exception):
    pass


class Trial:
    def __init__(self, tag, seed):
        self.tag, self.seed = tag, seed
        self.dir = os.path.join(OUT, tag)
        os.makedirs(self.dir, exist_ok=False)
        self.rng = random.Random(seed)
        self.phase, self.held = "init", 0.0
        self.samples, self.events, self.requests, self.thermals = [], [], [], []
        self.lock = threading.Lock()
        self.halt, self.llm_halt = threading.Event(), threading.Event()
        self.stressor = self.watchdog = None
        self.abort_reason = None
        self.llm_pid = M.R.find_llm_pid()
        self.mono0 = time.monotonic()
        self._sf = open(os.path.join(self.dir, "samples.jsonl"), "w")
        self._ef = open(os.path.join(self.dir, "events.jsonl"), "w")
        self.hb = os.path.join(self.dir, "heartbeat.txt")

    def ev(self, **d):
        d = {"t": time.time(), "phase": self.phase, **d}
        with self.lock:
            self.events.append(d); self._ef.write(json.dumps(d) + "\n"); self._ef.flush()

    def alive(self):
        return self.stressor is not None and self.stressor.poll() is None

    # ---------------------------------------------------------------- sampler (4 Hz) and orchestrator safety
    def _sampler(self):
        last_wall, last_mono, last_l1, last_th = time.time(), time.monotonic(), 0.0, -1e9
        while not self.halt.is_set():
            pids = {"llm": self.llm_pid}
            if self.alive():
                pids["stressor"] = self.stressor.pid
            s = M.sample(pids)
            s.update(phase=self.phase, held_mb=self.held, el=s["mono"] - self.mono0)
            with self.lock:
                self.samples.append(s); self._sf.write(json.dumps(s) + "\n")
            wall, mono = s["t"], s["mono"]
            if (wall - last_wall) - (mono - last_mono) > 10.0:
                self.abort_reason = self.abort_reason or "wall-clock jump (sleep?)"
            if mono - last_mono > 2.0:
                self.abort_reason = self.abort_reason or f"sampler lag {mono - last_mono:.1f} s (unresponsive)"
            last_wall, last_mono = wall, mono
            if mono - last_th >= 5.0:
                th = thermal(); last_th = mono
                self.thermals.append((wall, self.phase, th))
                if th is not None and th >= 2 and self.phase not in ("init", "end"):
                    self.abort_reason = self.abort_reason or f"thermal level {th}"
            if s["headroom_mb"] < SOFT_FLOOR and self.alive() and self.held > 0 and mono - last_l1 > 2.0:
                last_l1 = mono; self.send(shed_mb=256); self.ev(src="orchestrator", event="L1_shed")
            if s["headroom_mb"] < GUARD and not self.llm_halt.is_set():
                self.llm_halt.set()
                self.abort_reason = self.abort_reason or f"headroom {s['headroom_mb']:.0f} < guard (L4b)"
            if self.watchdog is not None and self.watchdog.poll() is not None and self.alive():
                self.abort_reason = self.abort_reason or "watchdog gone"
            if (self.stressor is not None and not self.alive() and self.phase in ("control", "settle", "window")
                    and not self.abort_reason):        # post-data fix: an unexpected stressor exit ends the trial
                self.abort_reason = f"stressor exited unexpectedly (rc {self.stressor.returncode})"
            time.sleep(0.25)

    # ---------------------------------------------------------------- workload (PB-C1, seeded nonce)
    def _llm(self):
        k = 0
        while not (self.halt.is_set() or self.llm_halt.is_set()):
            start = time.monotonic()
            nonce = uuid.UUID(int=self.rng.getrandbits(128), version=4)
            body = {"model": MODEL, "temperature": 0, "max_tokens": MAX_TOKENS, "stream": True,
                    "stream_options": {"include_usage": True},
                    "messages": [{"role": "user", "content": f"Request {nonce}.\n{PROMPT_BODY}\n"
                                  "In one sentence, which sensor bank appears most often?"}]}
            rec = {"k": k, "phase": self.phase, "t": time.time(), "el": start - self.mono0, "held_mb": self.held}
            try:
                req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                                             headers={"Content-Type": "application/json"})
                ttft, usage = None, None
                with urllib.request.urlopen(req, timeout=120) as r:
                    for raw in r:
                        line = raw.decode().strip()
                        if not line.startswith("data:") or line == "data: [DONE]":
                            continue
                        d = json.loads(line[5:])
                        if d.get("usage"):
                            usage = d["usage"]
                        ch = d.get("choices") or []
                        if ch and (ch[0].get("delta") or {}).get("content") and ttft is None:
                            ttft = time.monotonic() - start
                rec.update(ok=True, ttft_s=ttft, e2e_s=time.monotonic() - start,
                           prompt_tokens=(usage or {}).get("prompt_tokens"),
                           completion_tokens=(usage or {}).get("completion_tokens"))
            except Exception as e:  # noqa: BLE001
                rec.update(ok=False, error=str(e)[:200], e2e_s=time.monotonic() - start)
            rec["phase_end"] = self.phase
            with self.lock:
                self.requests.append(rec)
            k += 1
            self.halt.wait(max(0.0, RUN["period_s"] - (time.monotonic() - start)))

    # ---------------------------------------------------------------- stressor
    def _reader(self):
        for line in self.stressor.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                d = {"raw": line.strip()}
            if "held_mb" in d:
                self.held = float(d["held_mb"])
            self.ev(src="stressor", **{k: v for k, v in d.items() if k != "t"})   # post-data fix: status logged too

    def send(self, **c):
        if self.alive():
            try:
                self.stressor.stdin.write(json.dumps(c) + "\n"); self.stressor.stdin.flush()
            except (BrokenPipeError, OSError):
                pass

    def start_stressor(self):
        py = sys.executable
        self.stressor = subprocess.Popen([py, os.path.join(HERE, "stressor2.py"),
                                          json.dumps({**STRESSOR_CFG, "heartbeat": self.hb,
                                                      "controller": {"W": RUN["W"]}}), str(os.getpid())],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        threading.Thread(target=self._reader, daemon=True).start()
        end = time.time() + 30
        while time.time() < end and not any(e.get("event") == "ready" for e in self.events):
            time.sleep(0.1)
        self.watchdog = subprocess.Popen([py, os.path.join(HERE, "watchdog2.py"), json.dumps(WATCHDOG),
                                          str(self.stressor.pid), str(os.getpid()),
                                          os.path.join(self.dir, "watchdog.jsonl"), self.hb])
        time.sleep(0.5)
        self.send(watchdog_pid=self.watchdog.pid)

    def stop_stressor(self):
        t = None
        if self.alive():
            t = time.time()
            self.send(cmd="exit")
            try:
                self.stressor.wait(10)
            except subprocess.TimeoutExpired:
                self.stressor.kill(); self.stressor.wait(5)
            self.ev(src="orchestrator", event="stressor_stopped", rc=self.stressor.returncode,
                    exit_s=round(time.time() - t, 3))
        if self.watchdog is not None:
            try:
                self.watchdog.wait(5)
            except subprocess.TimeoutExpired:
                self.watchdog.terminate()
        return t

    def wait(self, seconds, until=None):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.abort_reason:
                raise Abort(self.abort_reason)
            if until and until():
                return True
            time.sleep(0.25)
        return False

    def trough_now(self):
        with self.lock:
            xs = [(s["mono"], s["headroom_mb"]) for s in self.samples if s["mono"] >= self.mono0]
        if not xs:
            return None
        now = xs[-1][0]
        return min(h for t, h in xs if now - t <= RUN["W"])

    # ---------------------------------------------------------------- trial
    def run(self):
        meta = {"tag": self.tag, "seed": self.seed, "mode": RUN["mode"], "run": RUN, "out": os.path.basename(OUT),
                "params": {**PARAMS, "W": RUN["W"]}, "stressor_cfg": STRESSOR_CFG,
                "watchdog": WATCHDOG, "ac_power": ac_power(), "thermal_start": thermal(), "llm_pid_found":
                bool(self.llm_pid), "start": time.time()}
        if not meta["ac_power"]:
            raise SystemExit("not on AC power")
        if RUN["llm"] and not self.llm_pid:
            raise SystemExit("LLM process not found")
        threading.Thread(target=self._sampler, daemon=True).start()
        if RUN["llm"]:                     # --no-llm exists for safety preflights only (no inference, no data)
            threading.Thread(target=self._llm, daemon=True).start()
        try:
            self.phase = "warmup"; self.ev(src="orchestrator", event="phase"); self.wait(T_WARM)
            self.phase = "baseline"; self.ev(src="orchestrator", event="phase"); self.wait(T_BASE)
            with self.lock:
                meta["baseline_headroom_mb"] = statistics.median(
                    s["headroom_mb"] for s in self.samples if s["phase"] == "baseline")
            self.start_stressor()
            self.phase = "control"; self.ev(src="orchestrator", event="phase")
            t_ctl = time.time()
            if RUN["mode"] == "feedback":
                self.send(auto=True)
                time.sleep(RUN["W"] + 0.5)
                entered = self.wait(T_ENTRY_MAX, until=lambda: (self.trough_now() or 1e9) <= H)
            else:   # fixed: measurement-sized ramp on the same cycle-low metric, then the allocation is held constant
                time.sleep(RUN["W"] + 0.5)
                entered, tgt = False, 0.0
                while time.time() - t_ctl < T_ENTRY_MAX:
                    if (self.trough_now() or 1e9) <= H:
                        entered = True; break
                    if tgt + FIXED_STEP_MB > CAP or not self.alive():
                        break
                    tgt += FIXED_STEP_MB
                    self.send(target_mb=tgt); self.ev(src="orchestrator", event="set_target", target_mb=tgt, why="fixed ramp")
                    self.wait(FIXED_DWELL_S)
                meta["fixed_held_mb"] = tgt
            meta["band_entry_s"] = round(time.time() - t_ctl, 1) if entered else None
            if not entered:
                raise Abort("band not entered within T_ENTRY_MAX")
            self.phase = "settle"; self.ev(src="orchestrator", event="phase"); self.wait(T_SETTLE)
            self.phase = "window"; self.ev(src="orchestrator", event="phase")
            meta["window_start"] = time.time(); self.wait(T_WINDOW); meta["window_end"] = time.time()
            self.phase = "release"; self.ev(src="orchestrator", event="phase")
            meta["held_at_release_mb"] = self.held
            meta["release_t"] = self.stop_stressor()
            self.wait(T_RECOVER)
        except Abort as e:
            meta["abort"] = str(e); self.ev(src="orchestrator", event="abort", reason=str(e))
        finally:
            if self.alive():
                meta.setdefault("held_at_release_mb", self.held)
                meta.setdefault("release_t", self.stop_stressor())
            self.phase = "end"; self.halt.set(); self.llm_halt.set(); time.sleep(1.0)
            meta.update(end=time.time(), thermal_end=thermal(), ac_power_end=ac_power(),
                        stressor_rc=self.stressor.returncode if self.stressor else None,
                        stressor_alive_after=self.alive(), thermal_samples=self.thermals,
                        n_requests=len(self.requests))
            with open(os.path.join(self.dir, "requests.jsonl"), "w") as f:
                for r in self.requests:
                    f.write(json.dumps(r) + "\n")
            with open(os.path.join(self.dir, "meta.json"), "w") as f:
                json.dump(meta, f, indent=1, default=str)
            self._sf.close(); self._ef.close()
            try:
                os.remove(self.hb)
            except OSError:
                pass
        return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--period", type=float, default=REQ_PERIOD_S)
    ap.add_argument("--window-s", type=float, default=PARAMS["W"])
    ap.add_argument("--mode", choices=("feedback", "fixed"), default="feedback")
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-llm", action="store_true", help="preflight only")
    ap.add_argument("--preflight", action="store_true", help="short phases; safety preflight only, never data")
    a = ap.parse_args()
    global OUT
    global T_WARM, T_BASE, T_SETTLE, T_WINDOW, T_RECOVER
    RUN.update(period_s=a.period, W=a.window_s, mode=a.mode, llm=not a.no_llm, preflight=a.preflight)
    if a.preflight:
        T_WARM, T_BASE, T_SETTLE, T_WINDOW, T_RECOVER = 0.0, 10.0, 5.0, 40.0, 5.0
    if a.out:
        OUT = a.out
    m = Trial(a.tag, a.seed).run()
    print(json.dumps({k: m.get(k) for k in ("tag", "band_entry_s", "held_at_release_mb", "abort", "stressor_rc",
                                            "thermal_start", "thermal_end", "n_requests")}))


if __name__ == "__main__":
    main()
