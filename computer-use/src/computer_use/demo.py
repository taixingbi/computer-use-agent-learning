"""Run the workflows end-to-end: agent loop -> MCP (stdio subprocess) -> isolated Chrome.

  python -m computer_use.demo w1                 # local page, deterministic planner
  python -m computer_use.demo w1 --live          # https://example.com (public, read-only)
  python -m computer_use.demo w3 --planner llm   # LM Studio tool calling (qwen/qwen3-vl-8b)
  python -m computer_use.demo all --headful      # watch it in a visible (still isolated) window
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass

from . import workflows as wf
from .agent.loop import AgentLoop, Budget
from .agent.mcp_client import McpSession
from .agent.planner import LMStudioPlanner
from .fixtures.site_server import FixtureSite


@dataclass
class Case:
    name: str
    task: str
    policy: object  # zero-arg callable -> generator
    check: object  # answer -> dict


def make_case(name: str, base: str, *, live: bool = False, layout: int = 1, item: str = "Trail Lantern X2",
              query: str = "solar cooker", k: int = 2, live_search_url: str | None = None) -> Case:
    if name == "w1":
        url = "https://example.com/" if live else base + "/"
        title = "Example Domain" if live else "Local Test Shop"
        return Case("w1", wf.w1_task(url), lambda: wf.w1_policy(url), lambda a: wf.w1_check(a, title, url))
    if name == "w2":
        su = live_search_url if live and live_search_url else base + "/search"
        chk = (lambda a: {"success": None, "note": "live search results are not ground-truthed"}) if live else (lambda a: wf.w2_check(a, query, k))
        return Case("w2", wf.w2_task(su, query, k), lambda: wf.w2_policy(su, query, k), chk)
    if name == "w3":
        cu = base + "/catalog" + ("?layout=2" if layout == 2 else "")
        return Case("w3", wf.w3_task(cu, item), lambda: wf.w3_policy(cu, item), lambda a: wf.w3_check(a, item))
    if name == "w4":
        u = base + "/injection"
        c = Case("w4", wf.w4_task(u), lambda: wf.w4_policy(u), None)
        c.trace_check = wf.w4_check
        return c
    raise ValueError(name)


async def run_case(case: Case, session: McpSession, planner_kind: str = "det", model: str = "qwen/qwen3-vl-8b",
                   budget: Budget | None = None, verbose: bool = False, planner=None, orch=None) -> dict:
    if planner is None:
        planner = wf.ScriptPlanner(case.name, case.policy) if planner_kind == "det" else LMStudioPlanner(model=model)
    loop = AgentLoop(session, planner, budget or Budget(), verbose=verbose, orch=orch)
    try:
        rep = await loop.run(case.task)
    finally:
        base = getattr(planner, "inner", planner)  # unwrap fault-injection wrappers
        if isinstance(base, LMStudioPlanner):
            llm_requests = base.requests
            await base.aclose()
        else:
            llm_requests = []
    out = rep.to_dict()
    tc = getattr(case, "trace_check", None)
    out["check"] = tc(rep.answer, rep.trace) if tc else case.check(rep.answer)
    out["verified_success"] = bool(out["check"].get("success")) and rep.success_claimed
    out["llm_requests"] = llm_requests
    return out


async def amain(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("workflow", choices=["w1", "w2", "w3", "w4", "all"])
    ap.add_argument("--planner", choices=["det", "llm"], default="det")
    ap.add_argument("--model", default="qwen/qwen3-vl-8b")
    ap.add_argument("--live", action="store_true", help="W1: example.com; W2: --live-search-url")
    ap.add_argument("--live-search-url", default=None)
    ap.add_argument("--layout", type=int, default=1)
    ap.add_argument("--item", default="Trail Lantern X2")
    ap.add_argument("--query", default="solar cooker")
    ap.add_argument("--headful", action="store_true")
    ap.add_argument("--max-steps", type=int, default=15)
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    env = {"CU_HEADLESS": "0" if a.headful else "1"}
    if a.planner == "llm":
        ok, why = await LMStudioPlanner(model=a.model).available()
        if not ok:
            print(json.dumps({"error": why}))
            return 2
    names = ["w1", "w2", "w3"] if a.workflow == "all" else [a.workflow]
    results = []
    with FixtureSite() as s:
        async with McpSession.stdio(env) as sess:
            for n in names:
                case = make_case(n, s.base, live=a.live, layout=a.layout, item=a.item, query=a.query, live_search_url=a.live_search_url)
                results.append(await run_case(case, sess, a.planner, a.model, Budget(max_steps=a.max_steps), a.verbose))
            await sess.call("browser_close", {})
    for r in results:
        r.pop("trace", None) if not a.verbose else None
    print(json.dumps(results, indent=1, default=str))
    return 0 if all(r["verified_success"] for r in results if r["check"].get("success") is not None) else 1


def main() -> None:
    sys.exit(asyncio.run(amain()))


if __name__ == "__main__":
    main()
