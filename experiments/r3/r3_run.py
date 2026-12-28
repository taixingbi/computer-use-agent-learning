"""Paper B R3: event-triggered recovery under constrained memory (docs/PAPER_B_R3_EVENT_TRIGGERED_RECOVERY_PROTOCOL.md).

Orchestrator (repo venv Python). Reuses without editing:
  experiments/r1/{toolserver, oracle, tasks}.py   mock external system, judge, task families (frozen R1/R2 code)
  experiments/r1/agent.py via experiments/r3/agent3.py   the R1/R2 agent + recovery-boundary barrier (engine Python)
  experiments/pbc2/{stressor2, watchdog2}.py      PB-C2b stressor (manual target mode only) and independent watchdog
  experiments/pbc1/metrics.py                     headroom (R1/R2 definition), kernel levels, swap, footprints

Per episode: fresh mock system; attempt 0 runs until the injected SIGKILL; attempt 1 (recovery) starts, loads the
model, reads the journal and stops at the barrier before its first reconstruction operation. Then
  CTRL : no stressor; go after STABLE_N consecutive 4 Hz samples (>= 1 s) taken after ready;
  CON  : stressor + watchdog start; stressor target adjusted (held + (median headroom - T_SET), 64 MiB steps) until
         STABLE_N consecutive samples lie in [T_LO, T_HI] (trigger hit) or TRIGGER_TIMEOUT_S passes (trigger miss:
         stressor released, go, episode invalid). The stressor then holds a FIXED allocation until the recovery
         attempt exits (only the safety layers can lower it), then is released and its exit verified.
Safety (never relaxed): orchestrator L1 shed 256 MiB every 2 s below 4,608; stressor self-release below 4,352 /
kernel level >= 2 / swap growth > 64 MiB / parent or watchdog death; watchdog SIGKILL below 4,096, kernel level >= 2,
swap growth > 128 MiB, footprint > cap + 256, lifetime, stale heartbeat, thermal >= 2; in-agent Paper A guard exit 76
below 4,096. The orchestrator aborts the episode (agent SIGKILL, stressor released) on: thermal >= 2, kernel level >= 2,
headroom < 4,096, series swap growth > 64 MiB, sampler lag > 2 s, wall-clock jump, watchdog gone, unexpected
stressor exit. In pilot / confirm any abort or safety stop ends the series (frozen rule 7.1).

usage: r3_run.py --plan preflight|pilot|confirm|schedule [--out DIR]   (only through experiments/r3/run_r3.sh,
       except --plan schedule, which only writes results/r3/schedule.json)
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import random
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
ROOT = os.path.dirname(EXP)
sys.path.insert(0, os.path.join(EXP, "r1"))
sys.path.insert(0, os.path.join(EXP, "pbc1"))
import metrics as M  # noqa: E402
import oracle  # noqa: E402
import tasks as TK  # noqa: E402
from driver import start_server  # noqa: E402
from toolserver import W_MAX_S  # noqa: E402

TK.NAMESPACES.setdefault("R3", (5000, 5899))       # run-time extension; tasks.py itself is unchanged (frozen hash)
TK.NAMESPACES.setdefault("R3pilot", (5900, 5999))

EPY = os.path.expanduser("~/.lmstudio/extensions/backends/vendor/_amphibian/app-mlx-generate-mac26-arm64@45/bin/python")
AGENT3 = os.path.join(HERE, "agent3.py")
LMS = os.path.expanduser("~/.lmstudio/bin/lms")
OUT_DEFAULT = os.path.join(ROOT, "results", "r3")
SCHEDULE = os.path.join(OUT_DEFAULT, "schedule.json")

# ---------------------------------------------------------------- frozen constants (protocol sections 3, 5, 7)
T_LO, T_SET, T_HI = 6144.0, 6400.0, 6656.0
STABLE_N = 4
TRIGGER_TIMEOUT_S = 30.0
RESEND_MIN_MB = 96.0
CMD_DWELL_S = 1.5
GUARD, SOFT_FLOOR = 4096.0, 4608.0
CAP = 6144.0
STRESSOR_CFG = {"tick_s": 0.1, "touch_period_s": 1.0, "grow_floor_mb": SOFT_FLOOR, "release_floor_mb": 4352.0,
                "max_swap_growth_mb": 64.0, "max_life_s": 300.0, "max_blocks_per_tick": 4, "cap_mb": CAP}
WATCHDOG = {"period_s": 0.25, "kill_headroom_mb": GUARD, "kill_swap_growth_mb": 128.0, "kill_after_s": 320.0,
            "sleep_jump_s": 10.0, "kill_fp_mb": CAP + 256.0, "heartbeat_stale_s": 3.0, "kill_thermal": 2,
            "thermal_every_s": 5.0}
SERIES_SWAP_STOP_MB = 64.0
PAD_WORDS = 3000
POINTS = ("post_durable", "post_effect_pre_ack")
FAULT_STEP = 1
BASES = ("B5", "B6")
CONDS = ("CTRL", "CON")
RUNS = [("B5", "CTRL"), ("B6", "CTRL"), ("B5", "CON"), ("B6", "CON")]
MAX_ATTEMPTS = 4
ATTEMPT_TIMEOUT_S = 300.0
BARRIER_TIMEOUT_S = 120.0
GAP_S = 12.0
THERMAL_WAIT_MAX_S = 600.0
WRITE_HARD_GB = 150.0
CONFIRM_MAX_S = 3 * 3600.0
MIN_FREE_DISK_GB = 60.0
STOP_TRIGGER_MISSES = 3
STOP_INVALID = 4
STOP_SAFETY_LIMITED = 2


class Abort(Exception):
    pass


def kill_fault(point, step=FAULT_STEP):
    return {"point": point, "step": step, "attempt": 0, "kind": "kill"}


def thermal():
    try:
        return int(subprocess.run(["notifyutil", "-g", "com.apple.system.thermalpressurelevel"], capture_output=True,
                                  text=True, timeout=3).stdout.split()[-1])
    except Exception:  # noqa: BLE001
        return None


def ac_power():
    try:
        return "AC Power" in subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=5).stdout
    except Exception:  # noqa: BLE001
        return None


def device_write_bytes():
    try:
        out = subprocess.run(["ioreg", "-c", "IOBlockStorageDriver", "-r", "-k", "Statistics", "-d", "1"],
                             capture_output=True, text=True, timeout=10).stdout
        import re
        return sum(int(x) for x in re.findall(r'"Bytes \(Write\)"=(\d+)', out))
    except Exception:  # noqa: BLE001
        return None


def lms_loaded():
    """Number of models LM Studio reports loaded (isolation check: R3 runs with none loaded, as R2)."""
    try:
        d = json.loads(subprocess.run([LMS, "ps", "--json"], capture_output=True, text=True, timeout=20).stdout or "[]")
        return len(d)
    except Exception:  # noqa: BLE001
        return None


def strip_tensors(run_dir):
    n = 0
    for root, _, files in os.walk(run_dir):
        for f in files:
            if f.endswith(".safetensors") or ".tmp" in f:
                p = os.path.join(root, f); n += os.path.getsize(p); os.remove(p)
    return n


def round64(x):
    return 64.0 * round(x / 64.0)


def next_target(held_mb, median_headroom_mb):
    """Frozen trigger sizing step (protocol 3.3): move the stressor by the headroom error, 64 MiB granularity,
    clamped to [0, CAP]. Returns (new_target, delta)."""
    delta = median_headroom_mb - T_SET
    return max(0.0, min(CAP, round64(held_mb + delta))), delta


def in_band(h):
    return T_LO <= h <= T_HI


# ---------------------------------------------------------------- schedule (deterministic; committed before data)
def seed_of(fi, j, base=5000):
    return base + 100 * fi + j


def make_schedule():
    fams = TK.FAMILIES
    inst = [(f, j, seed_of(fi, j)) for fi, f in enumerate(fams) for j in range(3)]
    cells = [{"family": f, "inst": j, "seed": s, "point": p} for (f, j, s) in inst for p in POINTS]
    r = random.Random(20261226)
    r.shuffle(cells)
    for i, c in enumerate(cells):
        c["cell"] = i
        k = i % 4
        c["order"] = [list(x) for x in RUNS[k:] + RUNS[:k]]
    pilot = [{"family": "kv", "inst": 0, "seed": 5901, "point": "post_durable", "cell": "P0"},
             {"family": "outbox", "inst": 0, "seed": 5902, "point": "post_effect_pre_ack", "cell": "P1"}]
    for i, c in enumerate(pilot):
        c["order"] = [list(x) for x in RUNS[2 * i:] + RUNS[:2 * i]]
    return {"protocol": "docs/PAPER_B_R3_EVENT_TRIGGERED_RECOVERY_PROTOCOL.md",
            "eligibility": [{"family": f, "inst": j, "seed": s} for (f, j, s) in inst],
            "confirm": cells, "pilot": pilot,
            "warmup": {"family": "file", "seed": 5990, "point": "post_durable", "baseline": "B6", "cond": "CTRL"},
            "n_confirm_episodes": 4 * len(cells),
            "constants": {"T_LO": T_LO, "T_SET": T_SET, "T_HI": T_HI, "CAP": CAP, "PAD_WORDS": PAD_WORDS,
                          "FAULT_STEP": FAULT_STEP, "POINTS": POINTS}}


def make_task(family, seed, ns):
    t = dict(TK.make_task(family, seed, allow=ns))
    t["context_pad_words"] = PAD_WORDS
    return t


# ---------------------------------------------------------------- the series: sampler, stressor, safety
class Series:
    def __init__(self, out, plan):
        self.out, self.plan = out, plan
        os.makedirs(out, exist_ok=True)
        self.lock = threading.Lock()
        self.halt = threading.Event()
        self.recent = collections.deque(maxlen=400)
        self.ep, self.phase = None, "init"
        self.agent_pid = None
        self.stressor = self.watchdog = None
        self.st_expected_exit = False
        self.held = 0.0
        self.abort_reason = None
        self.ep_events = []
        self.swap0 = M.R.swap()["swap_used_mb"]
        self.mono0 = time.monotonic()
        self._sf = open(os.path.join(out, "samples.jsonl"), "a")
        self._ef = open(os.path.join(out, "events.jsonl"), "a")
        self.thermals = []
        self.last_th = None
        threading.Thread(target=self._sampler, daemon=True).start()

    def ev(self, **d):
        d = {"t": time.time(), "ep": self.ep, "phase": self.phase, **d}
        with self.lock:
            self.ep_events.append(d); self._ef.write(json.dumps(d) + "\n"); self._ef.flush()

    def alive(self):
        return self.stressor is not None and self.stressor.poll() is None

    def _abort(self, why):
        if not self.abort_reason:
            self.abort_reason = why
            self.ev(src="orchestrator", event="abort", reason=why)

    def _sampler(self):
        last_wall, last_mono, last_l1, last_th = time.time(), time.monotonic(), 0.0, -1e9
        while not self.halt.is_set():
            try:
                last_wall, last_mono, last_l1, last_th = self._tick(last_wall, last_mono, last_l1, last_th)
            except Exception as e:  # noqa: BLE001  (a dead sampler would leave the series unmonitored)
                self._abort(f"sampler error {type(e).__name__}: {e}")
            time.sleep(0.25)

    def _tick(self, last_wall, last_mono, last_l1, last_th):
        if True:
            st, wd = self.stressor, self.watchdog          # local refs: release() may clear them concurrently
            st_alive = st is not None and st.poll() is None
            pids = {"agent": self.agent_pid}
            if st_alive:
                pids["stressor"] = st.pid
            s = M.sample(pids)
            s.update(ep=self.ep, phase=self.phase, held_mb=self.held if st_alive else 0.0)
            wall, mono = s["t"], s["mono"]
            if mono - last_th >= 5.0:
                th = thermal(); last_th = mono; self.last_th = th
                self.thermals.append((wall, self.ep, self.phase, th))
                s["thermal"] = th
                if th is not None and th >= 2:
                    self._abort(f"thermal level {th}")
            with self.lock:
                self.recent.append(s); self._sf.write(json.dumps(s) + "\n")
            if (wall - last_wall) - (mono - last_mono) > 10.0:
                self._abort("wall-clock jump (sleep?)")
            if mono - last_mono > 2.0:
                self._abort(f"sampler lag {mono - last_mono:.1f} s")
            last_wall, last_mono = wall, mono
            if s["pressure"] is not None and s["pressure"] >= 2:
                self._abort(f"kernel pressure level {s['pressure']}")
            if s["swap_used_mb"] - self.swap0 > SERIES_SWAP_STOP_MB:
                self._abort(f"series swap growth {s['swap_used_mb'] - self.swap0:.0f} MiB")
            if s["headroom_mb"] < GUARD:
                self._abort(f"headroom {s['headroom_mb']:.0f} < guard {GUARD:.0f}")
            if s["headroom_mb"] < SOFT_FLOOR and st_alive and self.held > 0 and mono - last_l1 > 2.0:
                last_l1 = mono; self.send(shed_mb=256); self.ev(src="orchestrator", event="L1_shed",
                                                                 headroom_mb=s["headroom_mb"])
            if wd is not None and wd.poll() is not None and st_alive:
                self._abort("watchdog gone")
            if st is not None and st.poll() is not None and not self.st_expected_exit:
                self._abort(f"stressor exited unexpectedly (rc {st.returncode})")
        return last_wall, last_mono, last_l1, last_th

    def samples_since(self, t):
        with self.lock:
            return [s for s in self.recent if s["t"] >= t]

    # ------------------------------------------------ stressor (PB-C2b code, manual target mode)
    def _reader(self, proc):
        for line in proc.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                d = {"raw": line.strip()}
            if "held_mb" in d:
                self.held = float(d["held_mb"])
            self.ev(src="stressor", **{k: v for k, v in d.items() if k != "t"})

    def send(self, **c):
        if self.alive():
            try:
                self.stressor.stdin.write(json.dumps(c) + "\n"); self.stressor.stdin.flush()
            except (BrokenPipeError, OSError):
                pass

    def start_stressor(self, ep_dir):
        py = os.path.join(ROOT, ".venv", "bin", "python")
        hb = os.path.join(ep_dir, "heartbeat.txt")
        self.st_expected_exit = False
        self.held = 0.0
        self.stressor = subprocess.Popen([py, os.path.join(EXP, "pbc2", "stressor2.py"),
                                          json.dumps({**STRESSOR_CFG, "heartbeat": hb}), str(os.getpid())],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        threading.Thread(target=self._reader, args=(self.stressor,), daemon=True).start()
        end = time.time() + 30
        while time.time() < end and not any(e.get("event") == "ready" and e.get("src") == "stressor"
                                            for e in self.ep_events):
            time.sleep(0.05)
        self.watchdog = subprocess.Popen([py, os.path.join(EXP, "pbc2", "watchdog2.py"), json.dumps(WATCHDOG),
                                          str(self.stressor.pid), str(os.getpid()),
                                          os.path.join(ep_dir, "watchdog.jsonl"), hb])
        time.sleep(0.5)
        self.send(watchdog_pid=self.watchdog.pid)
        self.ev(src="orchestrator", event="stressor_started", stressor_pid=self.stressor.pid,
                watchdog_pid=self.watchdog.pid)

    def release(self):
        """Stop the stressor (if any) and verify its exit; returns a release record or None."""
        if self.stressor is None:
            return None
        rec = {"held_before_mb": self.held, "rc": None, "exit_s": None, "was_alive": self.alive()}
        self.st_expected_exit = True
        if self.alive():
            t = time.time()
            self.send(cmd="exit")
            try:
                self.stressor.wait(10)
            except subprocess.TimeoutExpired:
                self.stressor.kill(); self.stressor.wait(5); rec["forced"] = True
            rec["exit_s"] = round(time.time() - t, 3)
        rec["rc"] = self.stressor.returncode
        if self.watchdog is not None:
            try:
                self.watchdog.wait(5)
            except subprocess.TimeoutExpired:
                self.watchdog.terminate(); self.watchdog.wait(5)
            rec["watchdog_rc"] = self.watchdog.returncode
        rec["stressor_pid_alive_after"] = M.pid_alive(self.stressor.pid)
        self.ev(src="orchestrator", event="stressor_released", **rec)
        self.stressor = self.watchdog = None
        self.held = 0.0
        return rec

    # ------------------------------------------------ the recovery-boundary trigger (protocol 3.3)
    def boundary(self, cond, ep_dir, inject=None):
        t_ready = time.time()
        info = {"cond": cond, "t_ready": t_ready, "iterations": [], "trigger_ok": None}
        if cond == "CTRL":
            while True:
                if self.abort_reason:
                    raise Abort(self.abort_reason)
                xs = self.samples_since(t_ready)
                if len(xs) >= STABLE_N:
                    info.update(trigger_ok=True, headroom_go_mb=xs[-1]["headroom_mb"],
                                window_mb=[x["headroom_mb"] for x in xs[-STABLE_N:]])
                    break
                time.sleep(0.05)
        else:
            self.start_stressor(ep_dir)
            t_cmd = time.time()
            while True:
                if self.abort_reason:
                    raise Abort(self.abort_reason)
                if time.time() - t_ready > TRIGGER_TIMEOUT_S:
                    info["trigger_ok"] = False
                    self.ev(src="orchestrator", event="trigger_miss")
                    info["release_on_miss"] = self.release()
                    xs = self.samples_since(t_ready)
                    info["headroom_go_mb"] = xs[-1]["headroom_mb"] if xs else None
                    break
                xs = self.samples_since(t_cmd + 1.0)
                if len(xs) >= STABLE_N:
                    w = [x["headroom_mb"] for x in xs[-STABLE_N:]]
                    if all(in_band(h) for h in w):
                        info.update(trigger_ok=True, headroom_go_mb=w[-1], window_mb=w, held_go_mb=self.held)
                        break
                    tgt, delta = next_target(self.held, statistics.median(w))
                    if abs(delta) >= RESEND_MIN_MB and tgt != self.held:
                        self.send(target_mb=tgt)
                        info["iterations"].append({"t": time.time(), "median_mb": statistics.median(w),
                                                   "held_mb": self.held, "target_mb": tgt})
                        t_cmd = time.time() + CMD_DWELL_S - 1.0
                    else:
                        t_cmd = time.time() - 0.75          # small error: re-check on fresh samples
                time.sleep(0.05)
        info["t_go"] = time.time()
        info["wait_s"] = info["t_go"] - t_ready
        if inject and info.get("trigger_ok") and cond == "CON":
            self._inject(inject)
        return info

    def _inject(self, how):
        """Preflight only: the safety-path faults of protocol section 6."""
        def go():
            time.sleep(0.0 if how.endswith("_at_go") else 2.0)       # amendment 1: _at_go variants act at once
            if how.startswith("stop_stressor") and self.alive():
                os.kill(self.stressor.pid, signal.SIGSTOP)
            elif how == "kill_stressor" and self.alive():
                os.kill(self.stressor.pid, signal.SIGKILL)
            elif how == "stop_stressor" and self.alive():
                os.kill(self.stressor.pid, signal.SIGSTOP)
            elif how == "kill_watchdog" and self.watchdog is not None:
                os.kill(self.watchdog.pid, signal.SIGKILL)
            self.ev(src="orchestrator", event="preflight_inject", how=how)
        threading.Thread(target=go, daemon=True).start()


# ---------------------------------------------------------------- one episode
def episode3(S, task, strategy, run_dir, fault, cond, inject=None):
    if os.path.exists(run_dir):
        shutil.rmtree(run_dir)
    os.makedirs(run_dir)
    tp = os.path.join(run_dir, "task.json"); json.dump(task, open(tp, "w"))
    srv, db, pf, c = start_server(run_dir, sys.executable)
    bdir = os.path.join(run_dir, "barrier")
    attempts, crash_times, bnd, releases = [], [], None, []
    aborted = None
    t0 = time.time()
    try:
        for att in range(MAX_ATTEMPTS):
            cmd = [EPY, AGENT3, "--run-dir", run_dir, "--port-file", pf, "--task", tp, "--strategy", strategy,
                   "--mode", "llm", "--attempt", str(att), "--interrupt-mb", "0"]
            if fault:
                cmd += ["--fault", json.dumps(fault)]
            env = dict(os.environ)
            env.pop("R3_BARRIER_DIR", None)
            if att > 0 and bnd is None:
                env["R3_BARRIER_DIR"] = bdir; env["R3_BARRIER_TIMEOUT_S"] = str(BARRIER_TIMEOUT_S)
            S.phase = "attempt0" if att == 0 else "recovery"
            err_p = os.path.join(run_dir, f"stderr_{att}.txt")
            ta = time.time()
            with open(err_p, "w") as errf:
                p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=errf, env=env)
                S.agent_pid = p.pid
                S.ev(src="orchestrator", event="attempt_start", attempt=att, pid=p.pid)
                status = None
                while p.poll() is None:
                    if S.abort_reason:
                        p.kill(); p.wait(); aborted = S.abort_reason; status = "aborted"; break
                    if att > 0 and bnd is None and os.path.exists(os.path.join(bdir, "ready.json")):
                        S.phase = "boundary"
                        try:
                            bnd = S.boundary(cond, run_dir, inject)
                        except Abort as e:
                            p.kill(); p.wait(); aborted = str(e); status = "aborted"; break
                        go = {"t": time.time(), "condition": cond, "trigger_ok": bnd["trigger_ok"],
                              "headroom_go_mb": bnd.get("headroom_go_mb")}
                        tmp = os.path.join(bdir, "go.json.tmp")
                        json.dump(go, open(tmp, "w")); os.replace(tmp, os.path.join(bdir, "go.json"))
                        S.phase = "hold"
                    if time.time() - ta > ATTEMPT_TIMEOUT_S:
                        p.kill(); p.wait(); status = "timeout"; break
                    time.sleep(0.05)
            rc = p.returncode
            S.agent_pid = None
            if att > 0:
                r = S.release()
                if r:
                    releases.append(r)
            ap = os.path.join(run_dir, f"attempt_{att}.json")
            rec = json.load(open(ap)) if os.path.exists(ap) else {"attempt": att, "events": [], "status": "no_record"}
            if status:
                rec["status"] = status
            rec.update({"rc": rc, "wall_s": time.time() - ta, "t_spawn": ta,
                        "stderr_tail": open(err_p).read()[-600:]})
            attempts.append(rec)
            if aborted:
                break
            if rc in (-9, 75) and status is None:
                crash_times.append(rec.get("t_end", time.time()))
                continue
            break
    finally:
        r = S.release()
        if r:
            releases.append(r)
        srv.terminate(); srv.wait(timeout=10)
        S.phase = "post"
    v = oracle.judge(task, db, os.path.join(run_dir, "journal.db"), os.path.join(run_dir, "claim.json"), crash_times,
                     attempts)
    hold = [x["headroom_mb"] for x in S.samples_since(bnd["t_ready"])] if bnd else []
    min_hold = min(hold) if hold else None
    return {"task": task["id"], "family": task["family"], "seed": task["seed"], "strategy": strategy, "cond": cond,
            "fault": fault, "n_attempts": len(attempts), "attempt_status": [(a.get("status"), a.get("rc")) for a in attempts],
            "verdict": v, "episode_s": time.time() - t0, "boundary": bnd, "releases": releases, "aborted": aborted,
            "min_headroom_after_ready_mb": min_hold,
            "attempts": attempts}


def slim_attempts(r):
    out = []
    for a in r["attempts"]:
        ev = a.get("events", [])
        g = lambda name: next((e for e in ev if e["e"] == name), None)  # noqa: E731
        llm = a.get("llm") or {}
        out.append({"attempt": a.get("attempt"), "status": a.get("status"), "rc": a.get("rc"),
                    "t_spawn": a.get("t_spawn"), "t_start": a.get("t_start"), "t_end": a.get("t_end"),
                    "recover_s": a.get("recover_s"),
                    "recover_begin": (g("recover_begin") or {}).get("t"), "recover_end": (g("recover_end") or {}).get("t"),
                    "ready": g("r3_boundary_ready"), "go": g("r3_go"),
                    "ops": llm.get("ops"), "load_s": llm.get("load_s"), "p0_tokens": llm.get("p0_tokens"),
                    "agent_min_headroom_mb": llm.get("min_headroom_mb"), "guard": llm.get("guard"),
                    "max_pressure": llm.get("max_pressure"), "max_swap_growth_mb": llm.get("max_swap_growth_mb"),
                    "events": [(e["e"], e.get("point") or e.get("op") or e.get("how") or e.get("why")) for e in ev],
                    "ckpt_bytes": sum(e.get("bytes", 0) for e in ev if e["e"] == "ckpt"),
                    "stderr_tail": (a.get("stderr_tail") or "")[-300:] if a.get("status") not in ("finished", "killed") else ""})
    return out


def classify(r, kind="confirm"):
    """Episode status (protocol 7.2): valid | invalid_trigger | invalid_harness | safety_limited | aborted
    (eligibility episodes: ran | safety_limited | aborted)."""
    sts = [a.get("status") for a in r["attempts"]]
    ab = r["aborted"] or ""
    mh = r.get("min_headroom_after_ready_mb")
    if any(s == "safety_stop" or a.get("rc") == 76 for s, a in zip(sts, r["attempts"])) or ab.startswith("headroom") \
            or (ab.startswith("stressor exited") and mh is not None and mh < STRESSOR_CFG["release_floor_mb"] + 64):
        return "safety_limited"                    # a memory safety layer ended the recovery: never overridden
    if r["aborted"]:
        return "aborted"
    if kind == "elig":
        return "ran"
    if len(r["attempts"]) < 2 or r["attempts"][0].get("rc") != -9:
        return "invalid_harness"                   # the injected fault did not interrupt attempt 0 as intended
    if any(s in ("no_record", "timeout", "error", "barrier_timeout") for s in sts):
        return "invalid_harness"
    if r["boundary"] is None:
        return "invalid_harness"
    if not r["boundary"].get("trigger_ok"):
        return "invalid_trigger"
    return "valid"


# ---------------------------------------------------------------- series runner
class Runner:
    def __init__(self, plan, out):
        self.plan, self.out = plan, out
        os.makedirs(out, exist_ok=True)
        self.S = Series(out, plan)
        self.eps_path = os.path.join(out, "episodes.jsonl")
        self.log_path = os.path.join(out, "series_log.jsonl")
        self.w0 = device_write_bytes()
        self.t0 = time.time()
        self.n_miss = self.n_invalid = self.n_safety = 0

    def log(self, **d):
        d = {"t": time.time(), **d}
        open(self.log_path, "a").write(json.dumps(d) + "\n")
        print(time.strftime("%H:%M:%S"), json.dumps(d)[:300], flush=True)

    def between(self, time_cap=None):
        """Frozen between-episode checks and pacing (protocol 5.4). Returns a stop reason or None."""
        S = self.S
        if S.abort_reason:
            return S.abort_reason
        if ac_power() is False:
            return "not on AC power"
        w = device_write_bytes()
        if w is not None and self.w0 is not None and (w - self.w0) / 1e9 >= WRITE_HARD_GB:
            return f"device writes {(w - self.w0) / 1e9:.1f} GB >= {WRITE_HARD_GB}"
        if shutil.disk_usage(ROOT).free / 1e9 < MIN_FREE_DISK_GB:
            return "free disk below 60 GB"
        if time_cap and time.time() - self.t0 > time_cap:
            return "time cap reached"
        t = time.time()
        while True:
            th = thermal()
            if th == 0:
                break
            if time.time() - t > THERMAL_WAIT_MAX_S:
                return f"thermal level {th} did not return to 0 within {THERMAL_WAIT_MAX_S:.0f} s"
            time.sleep(5)
        S.phase = "gap"
        time.sleep(GAP_S)
        return S.abort_reason

    def run_one(self, eid, task, base, cond, fault, kind, cell=None, inject=None):
        S = self.S
        S.ep, S.ep_events = eid, []
        rd = os.path.join(self.out, "runs", eid.replace(":", "_"))
        snap = M.sample()
        w_before = device_write_bytes()
        r = episode3(S, task, base, rd, fault, cond, inject=inject)
        status = classify(r, kind)
        rec = {"id": eid, "kind": kind, "plan": self.plan, "cell": cell, "family": task["family"], "seed": task["seed"],
               "point": (fault or {}).get("point"), "baseline": base, "cond": cond, "inject": inject,
               "status": status, "aborted": r["aborted"], "verdict": r["verdict"], "attempt_status": r["attempt_status"],
               "episode_s": r["episode_s"], "boundary": r["boundary"], "releases": r["releases"],
               "attempts": slim_attempts(r), "headroom_before_episode_mb": snap["headroom_mb"],
               "swap_growth_series_mb": M.R.swap()["swap_used_mb"] - S.swap0,
               "stressor_events": [e for e in S.ep_events if e.get("src") in ("stressor", "orchestrator")
                                   and e.get("event") not in ("status",)],
               "thermal_max_episode": max([th for (_, ep, _, th) in S.thermals if ep == eid and th is not None],
                                          default=None),
               "tensor_bytes_deleted": strip_tensors(rd)}
        w_after = device_write_bytes()
        rec["device_bytes"] = (w_after - w_before) if (w_after is not None and w_before is not None) else None
        json.dump(r["attempts"], open(os.path.join(rd, "attempts_full.json"), "w"))
        open(self.eps_path, "a").write(json.dumps(rec) + "\n")
        v = r["verdict"]
        self.log(ep=eid, status=status, category=v["category"], dup=v["duplicates"], aborted=r["aborted"],
                 trigger=(r["boundary"] or {}).get("trigger_ok"), go_mb=(r["boundary"] or {}).get("headroom_go_mb"),
                 wait_s=round((r["boundary"] or {}).get("wait_s") or 0, 2), episode_s=round(r["episode_s"], 1))
        S.ep = None
        return rec

    def done_ids(self):
        if not os.path.exists(self.eps_path):
            return set()
        return {json.loads(l)["id"] for l in open(self.eps_path) if l.strip()}

    def post_safety_check(self):
        """Frozen rule 7.1(c): after the first safety-limited failure the series continues only if, within 60 s, headroom
        is back >= 8,192 MiB with no swap growth and kernel level < 2; the guard abort itself is then cleared."""
        S = self.S
        ab = S.abort_reason or ""
        if ab and not (ab.startswith("headroom") or ab.startswith("stressor exited")):
            return ab
        t = time.time()
        while time.time() - t < 60:
            s = M.sample()
            if s["headroom_mb"] >= 8192 and s["swap_used_mb"] - S.swap0 <= SERIES_SWAP_STOP_MB and (s["pressure"] or 1) < 2:
                S.abort_reason = None
                self.log(event="post_safety_check_ok", headroom_mb=s["headroom_mb"])
                return None
            time.sleep(1)
        return "system did not return to >= 8,192 MiB headroom within 60 s"

    def stop(self, why):
        self.log(event="series_stop", reason=why)
        return why

    def series(self, items, time_cap=None, stop_on_abort=True):
        """items: (eid, task, base, cond, fault, kind, cell, inject). Frozen stopping rules (protocol 7.1)."""
        done = self.done_ids()
        for (eid, task, base, cond, fault, kind, cell, inject) in items:
            if eid in done:
                continue
            why = self.between(time_cap)
            if why:
                return self.stop(why)
            rec = self.run_one(eid, task, base, cond, fault, kind, cell, inject)
            if kind in ("warmup", "elig"):
                if rec["status"] in ("aborted", "safety_limited"):
                    return self.stop(f"{kind} episode {rec['status']}: {rec['aborted']}")
                continue
            if not stop_on_abort:
                self.S.abort_reason = None
                continue
            if rec["status"] == "aborted":
                return self.stop(f"aborted in {eid}: {rec['aborted']}")
            if rec["status"] == "safety_limited":
                self.n_safety += 1
                if self.n_safety >= STOP_SAFETY_LIMITED:
                    return self.stop(f"{self.n_safety} safety-limited failures (last {eid}: {rec['aborted'] or 'exit 76'})")
                why = self.post_safety_check()
                if why:
                    return self.stop(f"after safety-limited {eid}: {why}")
            if rec["status"] == "invalid_trigger":
                self.n_miss += 1
                if self.n_miss >= STOP_TRIGGER_MISSES:
                    return self.stop(f"{self.n_miss} trigger misses (validity stop)")
            if rec["status"] == "invalid_harness":
                self.n_invalid += 1
                if self.n_invalid >= STOP_INVALID:
                    return self.stop(f"{self.n_invalid} invalid episodes (validity stop)")
        return None


def eligibility_ok(out):
    p = os.path.join(out, "episodes.jsonl")
    ok = {}
    if os.path.exists(p):
        for l in open(p):
            r = json.loads(l)
            if r["kind"] == "elig":
                ok[(r["family"], r["seed"])] = (r["verdict"]["category"] == "recovered" and not r["verdict"]["overclaim"]
                                                and r["status"] != "aborted")
    return ok


def warmup_item(sched, tag):
    w = sched["warmup"]
    return (f"warmup:{tag}", make_task(w["family"], w["seed"], "R3pilot"), w["baseline"], w["cond"],
            kill_fault(w["point"]), "warmup", None, None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True, choices=["preflight", "pilot", "confirm", "schedule"])
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.plan == "schedule":
        os.makedirs(OUT_DEFAULT, exist_ok=True)
        s = make_schedule(); json.dump(s, open(SCHEDULE, "w"), indent=1)
        print(s["n_confirm_episodes"], "confirm episodes;", len(s["pilot"]) * 4, "pilot"); return 0
    sched = json.load(open(SCHEDULE))
    out = a.out or os.path.join(OUT_DEFAULT, a.plan)
    n_lms = lms_loaded()
    if n_lms:
        print(f"REFUSE: LM Studio reports {n_lms} model(s) loaded; R3 runs with none (isolation)"); return 2
    R = Runner(a.plan, out)
    R.log(event="series_start", plan=a.plan, thermal=thermal(), ac=ac_power(), swap0_mb=R.S.swap0,
          lms_loaded=n_lms, headroom_mb=M.sample()["headroom_mb"])
    try:
        if a.plan == "preflight":
            t = lambda s: make_task("kv", s, "R3pilot")  # noqa: E731
            items = [("pf:ctrl_B5_reconcile", t(5950), "B5", "CTRL", kill_fault("post_effect_pre_ack"), "preflight", None, None),
                     ("pf:ctrl_B6", t(5951), "B6", "CTRL", kill_fault("post_durable"), "preflight", None, None),
                     ("pf:con_B5_release", t(5952), "B5", "CON", kill_fault("post_durable"), "preflight", None, None),
                     ("pf:con_kill_stressor", t(5953), "B6", "CON", kill_fault("post_durable"), "preflight", None,
                      "kill_stressor"),
                     ("pf:con_stop_stressor", t(5954), "B5", "CON", kill_fault("post_durable"), "preflight", None,
                      "stop_stressor"),
                     # amendment 1 (pre-confirmatory): the B5 attempt above ended before the 3 s stale-heartbeat
                     # window; B6 (longer reconstruction) with the stressor frozen at go exercises the abort path
                     ("pf:con_stop_stressor_a1", t(5956), "B6", "CON", kill_fault("post_durable"), "preflight", None,
                      "stop_stressor_at_go"),
                     ("pf:con_kill_watchdog", t(5955), "B6", "CON", kill_fault("post_durable"), "preflight", None,
                      "kill_watchdog")]
            why = R.series(items, stop_on_abort=False)
        elif a.plan == "pilot":
            items = [warmup_item(sched, "pilot")]
            for c in sched["pilot"]:
                task = make_task(c["family"], c["seed"], "R3pilot")
                for base, cond in c["order"]:
                    items.append((f"pilot:{c['cell']}:{c['family']}:{c['point']}:{base}:{cond}", task, base, cond,
                                  kill_fault(c["point"]), "pilot", c["cell"], None))
            why = R.series(items)
        else:
            items = [warmup_item(sched, "confirm")]
            for e in sched["eligibility"]:
                items.append((f"elig:{e['family']}:{e['seed']}", make_task(e["family"], e["seed"], "R3"), "B5", "CTRL",
                              None, "elig", None, None))
            why = R.series(items, time_cap=CONFIRM_MAX_S)
            if not why:
                ok = eligibility_ok(out)
                items = []
                for c in sched["confirm"]:
                    task = make_task(c["family"], c["seed"], "R3")
                    for base, cond in c["order"]:
                        eid = f"confirm:{c['cell']}:{c['family']}:{c['seed']}:{c['point']}:{base}:{cond}"
                        if not ok.get((c["family"], c["seed"]), False):
                            if eid not in R.done_ids():
                                open(R.eps_path, "a").write(json.dumps({"id": eid, "kind": "confirm", "cell": c["cell"],
                                                                        "status": "excluded_ineligible",
                                                                        "family": c["family"], "seed": c["seed"],
                                                                        "point": c["point"], "baseline": base,
                                                                        "cond": cond}) + "\n")
                            continue
                        items.append((eid, task, base, cond, kill_fault(c["point"]), "confirm", c["cell"], None))
                why = R.series(items, time_cap=CONFIRM_MAX_S)
    finally:
        R.S.release()
        R.S.halt.set()
        w = device_write_bytes()
        R.log(event="series_end", device_gb=((w - R.w0) / 1e9) if (w and R.w0) else None,
              swap_growth_mb=M.R.swap()["swap_used_mb"] - R.S.swap0, thermal=thermal(),
              wall_s=time.time() - R.t0)
    print("SERIES", "STOPPED: " + why if why else "COMPLETE", flush=True)
    return 10 if why else 0


if __name__ == "__main__":
    sys.exit(main())
