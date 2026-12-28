"""PB-C2b live safety preflight (no LLM requests, short phases; never data). Protocol PB-C2b section 6.

P0 normal      : a full preflight trial completes; stressor exits rc 0; memory released; no orphans
P1 stressor death: SIGKILL the stressor in the window -> orchestrator aborts ("stressor exited unexpectedly")
P2 unresponsive : SIGSTOP the stressor -> watchdog kills it on a stale heartbeat -> orchestrator aborts
P3 watchdog death: SIGKILL the watchdog -> stressor self-releases (exit 6) -> orchestrator aborts
Each check: time from injection to the abort event, stressor and watchdog processes gone afterwards, and the
stressor held memory (> 0 MiB) at injection. Writes results/pbc2b/preflight/summary.json.
"""
import json
import os
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(ROOT, "results", "pbc2b", "preflight")


def jl(p):
    try:
        return [json.loads(x) for x in open(p)]
    except (OSError, ValueError):
        return []


def pids_alive(*pids):
    out = []
    for p in pids:
        try:
            os.kill(p, 0); out.append(p)
        except ProcessLookupError:
            pass
        except PermissionError:
            out.append(p)
    return out


def scenario(tag, inject):
    d = os.path.join(OUT, tag)
    proc = subprocess.Popen([sys.executable, os.path.join(HERE, "calib2.py"), "--tag", tag, "--seed", "1",
                             "--period", "12", "--window-s", "12", "--mode", "feedback", "--no-llm", "--preflight",
                             "--out", OUT], stdout=subprocess.DEVNULL)
    res = {"tag": tag, "inject": inject}
    spid = wpid = None
    t_inj = None
    while proc.poll() is None:
        time.sleep(0.2)
        ev = jl(os.path.join(d, "events.jsonl"))
        spid = spid or next((e.get("pid") for e in ev if e.get("event") == "ready"), None)
        wpid = wpid or next((w.get("pid") for w in jl(os.path.join(d, "watchdog.jsonl"))
                             if w.get("event") == "watchdog_start"), None)
        in_window = any(e.get("event") == "phase" and e.get("phase") == "window" for e in ev)
        held = max([e.get("held_mb", 0) or 0 for e in ev if e.get("event") == "status"] or [0])
        if inject and t_inj is None and in_window and spid and wpid and time.time() > 0:
            if (time.time() - next(e["t"] for e in ev if e.get("event") == "phase" and e["phase"] == "window")) > 5:
                res["held_at_injection_mb"] = held
                t_inj = time.time()
                if inject == "kill_stressor":
                    os.kill(spid, signal.SIGKILL)
                elif inject == "stop_stressor":
                    os.kill(spid, signal.SIGSTOP)
                elif inject == "kill_watchdog":
                    os.kill(wpid, signal.SIGKILL)
    proc.wait()
    time.sleep(1.0)
    meta = json.load(open(os.path.join(d, "meta.json")))
    ev = jl(os.path.join(d, "events.jsonl"))
    ab = next((e for e in ev if e.get("event") == "abort"), None)
    res.update(abort=meta.get("abort"), stressor_rc=meta.get("stressor_rc"),
               abort_after_injection_s=round(ab["t"] - t_inj, 2) if ab and t_inj else None,
               watchdog_kill=[w.get("reason") for w in jl(os.path.join(d, "watchdog.jsonl"))
                              if w.get("event") == "watchdog_kill"],
               stressor_events=[e.get("event") + (":" + e.get("reason", "") if e.get("reason") else "")
                                for e in ev if e.get("src") == "stressor" and e.get("event") in
                                ("released", "safety_release", "exit")],
               held_max_mb=max([e.get("held_mb", 0) or 0 for e in ev if e.get("event") == "status"] or [0]),
               orphans=pids_alive(*(p for p in (spid, wpid) if p)),
               orchestrator_rc=proc.returncode)
    if inject == "stop_stressor" and spid and pids_alive(spid):      # never leave a stopped process behind
        os.kill(spid, signal.SIGKILL)
    hb = [f for f in os.listdir(d) if f.startswith("heartbeat")]
    res["heartbeat_files_left"] = hb
    return res


def main():
    os.makedirs(OUT, exist_ok=False)
    R = [scenario("P0_normal", None), scenario("P1_stressor_death", "kill_stressor"),
         scenario("P2_unresponsive", "stop_stressor"), scenario("P3_watchdog_death", "kill_watchdog")]
    ok = {
        "P0": R[0]["abort"] is None and R[0]["stressor_rc"] == 0 and not R[0]["orphans"] and R[0]["held_max_mb"] > 0,
        "P1": "stressor exited unexpectedly" in (R[1]["abort"] or "") and (R[1]["abort_after_injection_s"] or 99) <= 1.0
              and not R[1]["orphans"] and (R[1].get("held_at_injection_mb") or 0) > 0,
        "P2": any("heartbeat" in k for k in R[2]["watchdog_kill"]) and R[2]["abort"] is not None
              and (R[2]["abort_after_injection_s"] or 99) <= 5.0 and not R[2]["orphans"],
        "P3": any("watchdog_died" in e for e in R[3]["stressor_events"]) and R[3]["abort"] is not None
              and (R[3]["abort_after_injection_s"] or 99) <= 2.0 and not R[3]["orphans"]}
    s = {"scenarios": R, "pass": ok, "all_pass": all(ok.values())}
    json.dump(s, open(os.path.join(OUT, "summary.json"), "w"), indent=1)
    print(json.dumps(s, indent=1))


if __name__ == "__main__":
    main()
