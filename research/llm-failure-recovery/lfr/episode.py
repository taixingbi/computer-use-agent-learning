"""One episode: frozen R1 tool server (own process) + mock LLM (thread, or own process for F6) + optional fallback
mock + the runtime under one baseline and at most one injected fault; then the independent checker.

CPU-only, loopback only, a few KB of files per episode in `workdir`. For smoke tests and (after approval) tier M.
Agent restarts are simulated in-process: a new Runtime object that sees only the on-disk journal and the servers.
That is weaker than the process kills of Paper B R1 and is stated as such in the protocol.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request

from lfr import checker
from lfr.client import LLMClient, RetryBudget, RetryPolicy
from lfr.faults import LLM_SIDE, Fault
from lfr.journal import Journal
from lfr.mock_llm import MockLLMServer
from lfr.r1bridge import ToolServer
from lfr.runtime import BASELINES, AgentCrash, EpisodeFailed, Runtime
from lfr.trace import Trace

PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ServiceProcess:
    """The mock model service as a restartable process (needed for F6 crash faults). Restart keeps the port."""

    def __init__(self, cfg: dict, workdir: str, load_s: float = 0.0):
        self.cfg, self.workdir, self.load_s = dict(cfg), workdir, load_s
        self.cfg_path = os.path.join(workdir, "llm_cfg.json")
        self.port_file = os.path.join(workdir, "llm.port")
        self.proc, self.port, self.restarts = None, 0, 0

    def start(self):
        json.dump(self.cfg, open(self.cfg_path, "w"))
        if os.path.exists(self.port_file):
            os.remove(self.port_file)
        env = dict(os.environ, PYTHONPATH=PKG_ROOT + os.pathsep + os.environ.get("PYTHONPATH", ""))
        self.proc = subprocess.Popen([sys.executable, os.path.join(PKG_ROOT, "lfr", "mock_llm.py"), "--config", self.cfg_path,
                                      "--port-file", self.port_file, "--port", str(self.port)], env=env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        t0 = time.monotonic()
        while not os.path.exists(self.port_file):
            if self.proc.poll() is not None or time.monotonic() - t0 > 10:
                raise RuntimeError("mock LLM service did not start")
            time.sleep(0.01)
        self.port = int(open(self.port_file).read())
        return self

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def restart(self):
        self.stop()
        self.restarts += 1
        self.cfg["loading_s_on_start"] = self.load_s         # a restarted model has to load again
        self.start()

    def ready(self) -> bool:
        try:
            with urllib.request.urlopen(self.url + "/health", timeout=0.5) as r:
                return r.status == 200
        except Exception:  # noqa: BLE001
            return False

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill(); self.proc.wait()


def run_episode(task: dict, baseline: str, fault: Fault | None, workdir: str, seed: int = 0, profile: dict | None = None,
                policy: dict | None = None, timeouts: dict | None = None, max_restarts: int = 3, stream: bool = True) -> dict:
    os.makedirs(workdir, exist_ok=True)
    cfg = BASELINES[baseline]
    ts = ToolServer(workdir).start()
    servers, service = [], None
    try:
        llm_cfg = {"plan": task["plan"], "model": "mock-primary", "profile": profile or {}, "tool_port": ts.port,
                   "faults": [fault.to_dict()] if fault is not None and fault.cls in LLM_SIDE else [],
                   "logdir": os.path.join(workdir, "llm_primary")}
        if fault is not None and fault.cls == "F6":
            service = ServiceProcess(llm_cfg, workdir, load_s=float(fault.params.get("load_s", 0.2))).start()
            url = service.url
        else:
            srv = MockLLMServer(llm_cfg).start(); servers.append(srv); url = srv.url
        to = {"connect_timeout_s": 0.5, "read_timeout_s": 0.4, **(timeouts or {})}
        llm = LLMClient(url, "mock-primary", stream=stream, **to)
        fb = None
        if cfg.fallback:
            fsrv = MockLLMServer({**llm_cfg, "model": "mock-fallback", "faults": [],
                                  "logdir": os.path.join(workdir, "llm_fallback")}).start()
            servers.append(fsrv)
            fb = LLMClient(fsrv.url, "mock-fallback", stream=stream, **to)
        journal = Journal(os.path.join(workdir, "journal.db"))
        trace, rp, budget = Trace(), RetryPolicy(seed=seed, **(policy or {})), RetryBudget()
        claim = os.path.join(workdir, "claim.json")
        crash_times, status, attempt = [], "running", 0
        trace.add("start", task=task["id"], baseline=baseline, fault=fault.to_dict() if fault else None)
        while True:
            attempt += 1
            af = fault if (fault is not None and fault.cls in ("F10", "F9t") and attempt == 1) else None
            rt = Runtime(task, cfg, llm, ts.client(), journal, trace, rp, budget, attempt_no=attempt, service=service,
                         fallback_llm=fb, agent_fault=af, claim_path=claim)
            try:
                rt.run(); status = "finished"; break
            except AgentCrash as e:
                crash_times.append(time.time())
                trace.add("agent_down", why=str(e)[:60])
                if cfg.restart is None:
                    status = "agent_down"; break
                if attempt > max_restarts:
                    status = "restart_budget_exhausted"; break
                trace.add("agent_restart", attempt=attempt + 1, mode=cfg.restart)
            except EpisodeFailed as e:
                status = f"failed:{e}"; trace.add("failed", why=str(e)); break
        journal.close()
        verdict = checker.check(task, workdir, crash_times)
        trace.add("end", status=status)
        return {"task": task["id"], "baseline": baseline, "fault": fault.to_dict() if fault else None, "status": status,
                "verdict": verdict, "trace_digest": trace.digest(), "trace": trace.events, "timing": trace.timing,
                "first_error_t": trace.first_time("llm_err"), "service_restarts": service.restarts if service else 0}
    finally:
        for s in servers:
            s.stop()
        if service:
            service.stop()
        ts.stop()
