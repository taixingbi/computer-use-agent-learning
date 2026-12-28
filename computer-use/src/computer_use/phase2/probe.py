"""Counterfactual decision probes on a replayed trace (diagnosis only).

Rebuilds the exact history (decisions + replayed observations) of a recorded run,
then asks the model for the decision at chosen points. With temperature 0 the
model should reproduce the recorded decision (fidelity check); the reply is saved.

  python -m computer_use.phase2.probe results/bench_llm_v2.json --run 0 --at 7,9,11 -o results/phase2/probe_v2.json
"""

from __future__ import annotations

import argparse
import asyncio
import json

from ..agent.loop import AgentLoop, Budget
from ..agent.mcp_client import McpSession
from ..agent.planner import Decision, LMStudioPlanner, Step, as_tool_specs
from ..fixtures.site_server import FixtureSite
from ..server import build_server
from .replay import PORT_RE, Replayer


async def rebuild(run: dict, site, query: str):
    steps = [t for t in run["trace"] if t.get("tool") and "invalid" not in t]
    srv, _ = build_server()
    sess = McpSession.in_process(srv)
    await sess.connect()
    rp = Replayer(steps, site.base, query)
    loop = AgentLoop(sess, rp, Budget(max_steps=len(steps) + 2))
    await loop.run(run["task"])
    hist = []
    for i, (st, obs) in enumerate(zip(steps, rp.log)):
        d = Decision("call", tool=st["tool"], args=obs.args, call_id=f"call_{i:03d}")
        hist.append(Step(d, obs))
    specs = as_tool_specs(sess.tool_specs())
    await sess.call("browser_close", {})
    await sess.close()
    return steps, hist, specs


async def amain(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--workflow", default="w2")
    ap.add_argument("--run", type=int, default=0)
    ap.add_argument("--at", default="", help="comma list of 0-based decision indices")
    ap.add_argument("--query", default="solar cooker")
    ap.add_argument("--model", default="qwen/qwen3-vl-8b")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args(argv)
    r = json.load(open(a.file))
    run = next(c for c in r["conditions"] if c["condition"]["workflow"] == a.workflow)["runs"][a.run]
    out = []
    with FixtureSite() as site:
        run = dict(run, task=PORT_RE.sub(site.base, run["task"]))
        steps, hist, specs = await rebuild(run, site, a.query)
        p = LMStudioPlanner(model=a.model)
        for k in [int(x) for x in a.at.split(",") if x]:
            d = await p.decide(run["task"], hist[:k], specs)
            rec = dict(steps[k], args=json.loads(PORT_RE.sub(site.base, json.dumps(steps[k]["args"]))))
            msgs = p.build_messages(run["task"], hist[:k])
            out.append({"at": k, "recorded": {"tool": rec["tool"], "args": rec["args"]},
                        "probe": {"kind": d.kind, "tool": d.tool, "args": d.args},
                        "same_decision": d.tool == rec["tool"] and (d.args == rec["args"] or rec["tool"] == "browser_type"),
                        "reply": p.requests[-1].get("reply"), "prompt_tokens": p.requests[-1].get("prompt_tokens"),
                        "last_messages": msgs[-3:]})
            print(k, "recorded", rec["tool"], json.dumps(rec["args"])[:60], "| probe", d.tool, json.dumps(d.args)[:60])
        await p.aclose()
    json.dump(out, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    asyncio.run(amain())
