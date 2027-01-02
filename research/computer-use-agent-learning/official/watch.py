"""D52: save the application data of a running task at fixed steps, and end a run that is stuck. Reads logs and copies files; the agent never sees it.
usage: watch.py NAME.context OUT_DIR RUNNER_PID       started by batch.sh when WATCH is set
Ends the run (writes OUT_DIR/stuck) after STUCK steps in a row with the same call and an unchanged screen. Rule from docs/D52_PROTOCOL.md."""
import json, os, signal, subprocess, sys, time
from pathlib import Path
from audit import norm

POINTS, STUCK = (25, 50, 75), 15
TAR = "cd /; find data home/user/Desktop home/user/Documents home/user/Downloads home/user/Maildir -newer /tmp/t0 -type f 2>/dev/null | grep -v -e data/worlds -e data/vms | tar czf - -T -"


def read(f): return [json.loads(x) for x in f.read_text().splitlines() if x.endswith("}")] if f.exists() else []


def stuck(calls, same):
    """calls: normalised call of each step; same: {step: screen unchanged after it}. Length of the current run of identical calls on an unchanged screen."""
    n = 0
    for k in range(len(calls) - 1, 0, -1):             # the newest step has no check yet
        if not same.get(k) or not calls[k - 1] or calls[k - 1] != calls[k]: break
        n += 1
    return n + 1 if n else 0


def main(context, out, pid):
    context, out, pid = Path(context), Path(out), int(pid); effect = context.with_suffix(".effect"); done = set()
    while True:
        try: os.kill(pid, 0)
        except ProcessLookupError: return
        C = read(context); E = {e["step"]: e["same_screen"] for e in read(effect)}
        for p in POINTS:
            if p not in done and len(E) >= p:          # the screen after step p has been taken, so the action has run
                done.add(p); d = subprocess.run([Path(__file__).with_name("boot.sh"), "ssh", TAR], capture_output=True, timeout=90).stdout
                out.mkdir(parents=True, exist_ok=True); (out / f"step{p}.tgz").write_bytes(d); print(time.strftime("%T"), "saved step", p, "seen at", len(C), len(d), flush=True)
        if stuck([norm(c["reply"]) for c in C], E) >= STUCK:
            (out / "stuck").write_text(str(len(C))); print(time.strftime("%T"), "stuck at", len(C), flush=True)
            subprocess.run(["pkill", "-TERM", "-P", str(pid)]); os.kill(pid, signal.SIGTERM); return
        time.sleep(2)


if __name__ == "__main__": main(*sys.argv[1:])
