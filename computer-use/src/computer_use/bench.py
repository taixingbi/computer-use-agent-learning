"""Measurement harness: task success, tool-call success, actions, latency, recovery,
memory and CPU. Everything reported is measured in this run; nothing is estimated.

  python -m computer_use.bench --suite det   --trials 5   -o results/bench_det.json
  python -m computer_use.bench --suite llm   --trials 3   -o results/bench_llm.json
  python -m computer_use.bench --suite latency            -o results/bench_latency.json

Resource sampling (psutil, every 0.25 s, read-only):
  agent_tree: this process + all descendants (stdio MCP server, Playwright driver,
              the isolated Chrome processes). RSS is summed over processes, so shared
              pages are counted more than once: an upper bound.
  lmstudio:   the LM Studio app process tree (model worker included), only read.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import signal
import statistics
import threading
import time
from dataclasses import dataclass

import psutil

from . import workflows as wf
from .agent.loop import Budget
from .agent.mcp_client import McpSession
from .agent.planner import LMStudioPlanner
from .browser import chrome_pids
from .demo import make_case, run_case
from .fixtures.site_server import FixtureSite

MiB = 1024 * 1024


# ---------------------------------------------------------------- resource sampler
def _tree(root: psutil.Process) -> list[psutil.Process]:
    try:
        return [root] + root.children(recursive=True)
    except psutil.Error:
        return []


def _lmstudio_root() -> psutil.Process | None:
    for p in psutil.process_iter(["name"]):
        try:
            if p.info["name"] == "LM Studio":
                return p
        except psutil.Error:
            continue
    return None


class Sampler:
    def __init__(self, interval: float = 0.25):
        self.interval = interval
        self.samples: list[dict] = []
        self._stop = threading.Event()
        self._me = psutil.Process()
        self._lms = _lmstudio_root()
        self._cpu_prev: dict[int, psutil.Process] = {}

    def _measure(self, procs: list[psutil.Process]) -> tuple[float, float, int]:
        rss = cpu = 0.0
        n = 0
        for p in procs:
            try:
                q = self._cpu_prev.setdefault(p.pid, p)
                cpu += q.cpu_percent(None)
                rss += p.memory_info().rss
                n += 1
            except psutil.Error:
                continue
        return rss / MiB, cpu, n

    def _run(self):
        while not self._stop.is_set():
            a_rss, a_cpu, a_n = self._measure(_tree(self._me))
            rec = {"t": time.time(), "agent_rss_mib": round(a_rss, 1), "agent_cpu_pct": round(a_cpu, 1), "agent_procs": a_n,
                   "sys_avail_mib": round(psutil.virtual_memory().available / MiB), "swap_used_mib": round(psutil.swap_memory().used / MiB)}
            if self._lms is not None:
                l_rss, l_cpu, _ = self._measure(_tree(self._lms))
                rec.update(lms_rss_mib=round(l_rss, 1), lms_cpu_pct=round(l_cpu, 1))
            self.samples.append(rec)
            self._stop.wait(self.interval)

    def __enter__(self):
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()
        self._t.join(2)

    def window(self, t0: float, t1: float) -> dict:
        s = [x for x in self.samples if t0 <= x["t"] <= t1]
        if not s:
            return {}
        out = {"samples": len(s)}
        for k in ("agent_rss_mib", "agent_cpu_pct", "lms_rss_mib", "lms_cpu_pct"):
            vals = [x[k] for x in s if k in x]
            if vals:
                out[k + "_peak"] = round(max(vals), 1)
                out[k + "_mean"] = round(statistics.fmean(vals), 1)
        out["sys_avail_mib_min"] = min(x["sys_avail_mib"] for x in s)
        out["swap_used_mib_max"] = max(x["swap_used_mib"] for x in s)
        return out


# ---------------------------------------------------------------- fault injection
class FaultPlanner:
    """Wraps a planner and fires a fault right before decision number ``at``."""

    def __init__(self, inner, at: int, fault):
        self.inner, self.at, self.fault = inner, at, fault
        self.name, self.kind = inner.name + f"+fault@{at}", inner.kind
        self.n = 0
        self.fired = False

    async def decide(self, task, history, tools):
        self.n += 1
        if self.n == self.at and not self.fired:
            self.fired = True
            await self.fault()
        return await self.inner.decide(task, history, tools)

    def __getattr__(self, name):  # delegate aux calls (complete_json, requests, ...) to the wrapped planner
        return getattr(self.inner, name)


async def kill_chrome():
    for pid in chrome_pids():
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    await asyncio.sleep(0.8)


async def kill_server():
    for c in psutil.Process().children():
        try:
            if "computer_use.server" in " ".join(c.cmdline()):
                c.kill()
        except psutil.Error:
            pass
    await asyncio.sleep(0.5)


FAULTS = {"chrome_killed": kill_chrome, "server_killed": kill_server}


# ---------------------------------------------------------------- runs
@dataclass
class Cond:
    workflow: str
    planner: str  # det | llm
    layout: int = 1
    fault: str | None = None
    fault_at: int = 3
    live: bool = False


def summarize(runs: list[dict]) -> dict:
    n = len(runs)
    if not n:
        return {}
    ok = sum(r["verified_success"] for r in runs)
    calls = sum(r["tool_calls"] for r in runs)
    tool_ok = sum(r["tool_ok"] for r in runs)
    walls = [r["wall_ms"] for r in runs]
    rec_att = sum(r["recoveries_attempted"] for r in runs)
    rec_ok = sum(r["recoveries_succeeded"] for r in runs)
    decisions = sum(r["steps"] for r in runs)
    return {
        "n": n, "task_success": ok, "task_success_rate": round(ok / n, 3),
        "tool_calls": calls, "tool_call_success_rate": round(tool_ok / calls, 3) if calls else None,
        "invalid_decisions": sum(r["invalid_decisions"] for r in runs),
        "invalid_decision_rate": round(sum(r["invalid_decisions"] for r in runs) / decisions, 3) if decisions else None,
        "text_parsed_calls": sum(r["text_parsed_calls"] for r in runs),
        "actions_mean": round(statistics.fmean(r["tool_calls"] for r in runs), 2),
        "steps_mean": round(statistics.fmean(r["steps"] for r in runs), 2),
        "wall_ms_median": round(statistics.median(walls), 1), "wall_ms_max": round(max(walls), 1),
        "llm_ms_median": round(statistics.median(r["llm_ms"] for r in runs), 1),
        "tool_ms_median": round(statistics.median(r["tool_ms"] for r in runs), 1),
        "recoveries_attempted": rec_att, "recoveries_succeeded": rec_ok,
        "recovery_rate": round(rec_ok / rec_att, 3) if rec_att else None,
        "stop_reasons": {k: sum(1 for r in runs if r["stop_reason"] == k) for k in {r["stop_reason"] for r in runs}},
        "agent_rss_mib_peak": max((r["resources"].get("agent_rss_mib_peak", 0) for r in runs), default=None),
        "lms_rss_mib_peak": max((r["resources"].get("lms_rss_mib_peak", 0) for r in runs), default=None),
        "agent_cpu_pct_mean": round(statistics.fmean(r["resources"].get("agent_cpu_pct_mean", 0) for r in runs), 1),
        "lms_cpu_pct_mean": round(statistics.fmean(r["resources"].get("lms_cpu_pct_mean", 0) for r in runs), 1),
    }


async def run_condition(cond: Cond, trials: int, site, sampler: Sampler, model: str, verbose=False, orch=None) -> list[dict]:
    runs = []
    for i in range(trials):
        case = make_case(cond.workflow, site.base, layout=cond.layout, live=cond.live)
        async with McpSession.stdio({"CU_HEADLESS": "1"}) as sess:
            planner = wf.ScriptPlanner(case.name, case.policy) if cond.planner == "det" else LMStudioPlanner(model=model)
            if cond.fault:
                planner = FaultPlanner(planner, cond.fault_at, FAULTS[cond.fault])
            t0 = time.time()
            out = await run_case(case, sess, cond.planner, model, Budget(max_steps=20), verbose, planner=planner, orch=orch)
            t1 = time.time()
            await sess.call("browser_close", {})
            out["connect_ms"] = sess.connect_ms
        out["resources"] = sampler.window(t0, t1)
        out["trial"] = i
        out["condition"] = cond.__dict__
        if cond.fault:
            out["fault_fired"] = planner.fired
        runs.append(out)
        if verbose:
            print(f"  {cond} trial {i}: success={out['verified_success']} steps={out['steps']} wall={out['wall_ms']:.0f}ms", flush=True)
    return runs


DET_CONDS = [
    Cond("w1", "det"), Cond("w2", "det"), Cond("w3", "det"), Cond("w3", "det", layout=2),
    Cond("w3", "det", fault="chrome_killed", fault_at=4), Cond("w2", "det", fault="chrome_killed", fault_at=5),
    Cond("w3", "det", fault="server_killed", fault_at=4), Cond("w2", "det", fault="server_killed", fault_at=6),
    Cond("w4", "det"),
]
LLM_CONDS = [Cond("w1", "llm"), Cond("w2", "llm"), Cond("w3", "llm"), Cond("w3", "llm", layout=2),
             Cond("w3", "llm", fault="chrome_killed", fault_at=4), Cond("w4", "llm")]
# Added in Phase 2, only reachable via --only 6 (the default llm suite is unchanged):
# MCP-server restart recovery under the LLM planner.
LLM_EXTRA_CONDS = [Cond("w3", "llm", fault="server_killed", fault_at=4)]


async def latency_suite(site, sampler: Sampler, n: int = 20) -> dict:
    out: dict = {"n": n}
    t_conn = []
    t_open = []
    for _ in range(3):  # cold start: spawn server + list tools, first browser launch
        s = McpSession.stdio({"CU_HEADLESS": "1"})
        await s.connect()
        t_conn.append(s.connect_ms[-1])
        o = await s.call("browser_open", {"url": site.base + "/"})
        t_open.append(round(o.elapsed_ms, 1))
        await s.call("browser_close", {})
        await s.close()
    out["server_connect_ms"] = t_conn
    out["browser_launch_and_open_ms"] = t_open
    async with McpSession.stdio({"CU_HEADLESS": "1"}) as s:
        await s.call("browser_open", {"url": site.base + "/catalog"})
        per: dict[str, list[float]] = {}

        async def time_it(name, args):
            o = await s.call(name, args)
            assert o.ok, (name, o.error)
            per.setdefault(name, []).append(o.elapsed_ms)
            return o

        t0 = time.time()
        for i in range(n):
            await time_it("browser_navigate", {"url": site.base + f"/item/{1 + i % 18}"})
            await time_it("browser_get_page", {})
            await time_it("browser_click", {"selector": "#add"})
            await time_it("browser_scroll", {"direction": "down", "amount": 300})
            await time_it("browser_screenshot", {})
            await time_it("browser_get_state", {})
            await time_it("computer_list_windows", {})
            await time_it("browser_navigate", {"url": site.base + "/search"})
            await time_it("browser_type", {"text": "solar", "selector": "input[name=q]", "submit": True})
        t1 = time.time()
        await s.call("browser_close", {})
    out["tools"] = {k: {"median_ms": round(statistics.median(v), 1), "p90_ms": round(sorted(v)[int(0.9 * (len(v) - 1))], 1),
                        "max_ms": round(max(v), 1), "n": len(v)} for k, v in per.items()}
    out["resources"] = sampler.window(t0, t1)
    return out


def env_info() -> dict:
    return {"platform": platform.platform(), "machine": platform.machine(), "python": platform.python_version(),
            "cpu_count": psutil.cpu_count(), "mem_total_gib": round(psutil.virtual_memory().total / 2**30, 1),
            "on_ac_power": _on_ac(), "date": time.strftime("%Y-%m-%d %H:%M:%S")}


def _on_ac():
    try:
        b = psutil.sensors_battery()
        return None if b is None else bool(b.power_plugged)
    except Exception:
        return None


async def amain(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", choices=["det", "llm", "latency"], required=True)
    ap.add_argument("--trials", type=int, default=5)
    ap.add_argument("--model", default="qwen/qwen3-vl-8b")
    ap.add_argument("--only", default=None, help="comma list of condition indexes")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--orch", default=None, help="Phase 2 orchestrator variant (B1/B2/B3); default: none (Phase 1 loop)")
    a = ap.parse_args(argv)
    orch = None
    if a.orch:
        from .agent.orchestrator import VARIANTS
        orch = VARIANTS[a.orch]
    result: dict = {"suite": a.suite, "env": env_info(), "orch": a.orch}
    with FixtureSite() as site, Sampler() as sampler:
        if a.suite == "latency":
            result["latency"] = await latency_suite(site, sampler)
        else:
            conds = DET_CONDS if a.suite == "det" else LLM_CONDS
            if a.only:
                pool = conds + (LLM_EXTRA_CONDS if a.suite == "llm" else [])
                conds = [pool[int(i)] for i in a.only.split(",")]
            if a.suite == "llm":
                p = LMStudioPlanner(model=a.model)
                ok, why = await p.available()
                await p.aclose()
                if not ok:
                    raise SystemExit(why)
                result["model"] = a.model
            # interleave trials across conditions so thermal drift is spread evenly
            all_runs: dict[int, list] = {i: [] for i in range(len(conds))}
            for t in range(a.trials):
                for i, c in enumerate(conds):
                    if a.suite == "llm" and psutil.virtual_memory().available < 3 * 2**30:
                        raise SystemExit("memory headroom below 3 GiB; stopping")
                    all_runs[i] += await run_condition(c, 1, site, sampler, a.model, a.verbose, orch=orch)
            result["conditions"] = []
            for i, c in enumerate(conds):
                runs = all_runs[i]
                for r in runs:
                    r["trial_order"] = r.pop("trial")
                result["conditions"].append({"condition": c.__dict__, "summary": summarize(runs), "runs": runs})
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump(result, f, indent=1, default=str)
    for c in result.get("conditions", []):
        s = c["summary"]
        print(json.dumps(c["condition"]), "success", f"{s['task_success']}/{s['n']}", "tool_ok", s["tool_call_success_rate"],
              "actions", s["actions_mean"], "wall_med", s["wall_ms_median"], "recov", f"{s['recoveries_succeeded']}/{s['recoveries_attempted']}")
    if "latency" in result:
        print(json.dumps(result["latency"], indent=1)[:3000])


def main():
    asyncio.run(amain())


if __name__ == "__main__":
    main()
