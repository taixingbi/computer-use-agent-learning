"""Turn-taking on a model server shared with another project. Changes when calls run, never what they contain.

While another benchmark process exists, this one works in turns of TURN seconds (plus draining and a model swap), then closes every connection and stays off until the
other has had the server for REST seconds or has ended. It resumes only when no foreign client was connected for CLEAR seconds, which
is the gap between two paired runs of the other program. During a turn an open socket shows the other program that the server is taken.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import tempfile
import threading
import time

import psutil

PORT, TURN, REST, CLEAR = 1234, 1080, 1200, 7
OTHER = ("benchmarks.phase5a.run", "benchmarks.phase5a.webarena_run")   # the only programs of the other project that use the model


STATE = os.path.join(tempfile.gettempdir(), "cav_turns.json")       # start and end of the last turn, so that a new process does not begin a fresh turn


def last():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {"start": 0, "end": 0}


def foreign():
    out = subprocess.run(["lsof", "-nP", f"-iTCP:{PORT}", "-sTCP:ESTABLISHED", "-Fpn"], capture_output=True, text=True).stdout
    pid, found = None, set()
    for x in out.splitlines():
        if x[0] == "p":
            pid = int(x[1:])
        elif x[0] == "n" and x.endswith(f"->127.0.0.1:{PORT}"):
            found.add(pid)
    return found - {os.getpid()}


def other_alive():
    for p in psutil.process_iter(["cmdline"]):
        c = p.info["cmdline"] or []
        if any("python" in x.lower() for x in c[:1]) and "-m" in c and any(x in OTHER for x in c):
            return True
    return False


def swap(model, default="qwen/qwen3-vl-8b"):
    """Callbacks that load `model` for this turn and put the default back exactly as found (context 8192, parallel 4)."""
    lms = lambda *x: subprocess.run([os.path.expanduser("~/.lmstudio/bin/lms"), *x], capture_output=True, text=True, timeout=300)
    def load(m, old):
        if m in lms("ps").stdout:
            return
        lms("unload", old)
        r = lms("load", m, "--context-length", "8192", "--parallel", "4", "-y")
        if m not in lms("ps").stdout:
            raise RuntimeError(f"could not load {m}: {r.stderr[-300:]}")
    return (lambda: load(model, default)), (lambda: load(default, model))


class Turns:
    def __init__(self, on_take=None, on_yield=None):
        self.cv, self.active, self.open, self.sock = threading.Condition(), 0, False, None
        self.on_take, self.on_yield, self.waited, self.stop = on_take, on_yield, 0.0, False
        threading.Thread(target=self._loop, daemon=True).start()

    def __enter__(self):
        with self.cv:
            self.cv.wait_for(lambda: self.open)
            self.active += 1

    def __exit__(self, *a):
        with self.cv:
            self.active -= 1
            self.cv.notify_all()

    def _take(self):
        t, clear, p = time.time(), 0, last()
        self.began = p["start"] if p["end"] - p["start"] < TURN and t - p["end"] < 30 else None      # continue an unfinished turn
        while not self.stop and self.began is None and other_alive() and time.time() - p["end"] < REST:
            time.sleep(1)
        while clear < CLEAR:
            clear = 0 if foreign() else clear + 1
            time.sleep(1)
        self.sock = socket.create_connection(("127.0.0.1", PORT))
        if self.on_take:
            try:
                self.on_take()
            except Exception as e:                                     # never hold the server without the right model
                print(f"stopping: {e}", flush=True)
                self.on_yield()
                os._exit(3)
        self.began = self.began or time.time()
        self.waited += time.time() - t
        print(f"{time.strftime('%H:%M:%S')} turn taken", flush=True)
        with self.cv:
            self.open = True
            self.cv.notify_all()

    def release(self):
        with self.cv:
            self.open = False
            self.cv.wait_for(lambda: self.active == 0)
        if self.on_yield:
            self.on_yield()
        if self.sock:
            self.sock.close()
            self.sock = None
        json.dump({"start": self.began, "end": time.time()}, open(STATE, "w"))
        print(f"{time.strftime('%H:%M:%S')} turn given up", flush=True)

    def _loop(self):
        while not self.stop:
            self._take()
            t = self.began
            while not self.stop and not (time.time() - t > TURN and other_alive()):
                time.sleep(3)
                try:                                                   # an idle socket may be closed by the server
                    self.sock.setblocking(False)
                    if self.sock.recv(1) == b"":
                        raise OSError
                except BlockingIOError:
                    pass
                except OSError:
                    self.sock = socket.create_connection(("127.0.0.1", PORT))
            if self.stop:
                return
            self.release()
            t = time.time()
            while not self.stop and other_alive() and time.time() - t < REST:
                time.sleep(3)

    def close(self):
        self.stop = True
        if self.open:
            self.release()
