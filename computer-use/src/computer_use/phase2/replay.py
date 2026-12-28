"""Reconstruct the observations behind recorded agent traces by deterministic replay.

Phase 1 traces record (tool, args, ok, error kind) per step but not the page the
model saw. The fixture site and the ref numbering are deterministic, so replaying
the same call sequence through the unchanged AgentLoop (same auto-restore and
auto-reobserve behaviour) rebuilds each observation. Fidelity is checked per
step: the replayed ok / error kind must equal the recorded one.

  python -m computer_use.phase2.replay results/bench_llm_v1.json ... -o results/phase2/w2_replay.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re

from ..agent.loop import AgentLoop, Budget
from ..agent.mcp_client import McpSession
from ..agent.planner import Decision
from ..fixtures.site_server import FixtureSite
from ..server import build_server

PORT_RE = re.compile(r"http://127\.0\.0\.1:\d+")


class Replayer:
    kind = "deterministic"
    name = "replay"

    def __init__(self, steps, base, query):
        self.steps = list(steps)
        self.base = base
        self.query = query
        self.log = []  # (decision args, observation) pairs in order

    async def decide(self, task, history, tools):
        if history:
            self.log.append(history[-1].observation)
        if not self.steps:
            return Decision("finish", tool="finish", answer="replay end", success=False)
        st = self.steps.pop(0)
        args = json.loads(PORT_RE.sub(self.base, json.dumps(st["args"])))
        if isinstance(args.get("text"), str) and re.fullmatch(r"<\d+ chars>", args["text"]):
            args["text"] = self.query  # the only typed text in W2 is the query
        return Decision("call", tool=st["tool"], args=args)


def page_summary(d: dict | None) -> dict | None:
    if not d:
        return None
    return {"url": d.get("url"), "title": d.get("title"),
            "elements": [(e["ref"], e["tag"], e.get("name", "")[:60], e.get("href")) for e in d.get("elements", [])]}


def resolve_target(ref: str, pages: list[dict]) -> dict:
    """Which element (and from which snapshot) a ref pointed to."""
    for age, p in enumerate(reversed(pages)):
        for r, tag, name, href in p["elements"]:
            if r == ref:
                return {"ref": ref, "name": name, "href": href, "from_snapshot_age": age, "snapshot_url": p["url"]}
    return {"ref": ref, "never_seen": True}


async def replay_run(run: dict, site, query: str) -> dict:
    steps = [t for t in run["trace"] if t.get("tool") and "invalid" not in t and not t.get("blocked_repeat")]
    srv, _ = build_server()
    async with McpSession.in_process(srv) as sess:
        rp = Replayer(steps, site.base, query)
        loop = AgentLoop(sess, rp, Budget(max_steps=len(steps) + 2))
        rep = await loop.run(run["task"])
        await sess.call("browser_close", {})
    obs_list = rp.log
    pages: list[dict] = []
    out_steps = []
    for st, rec, obs in zip(steps, [t for t in rep.trace if t.get("tool")], obs_list):
        item = {"step": st["step"], "tool": st["tool"], "args": st["args"], "orig_ok": st["ok"], "orig_kind": st["kind"],
                "replay_ok": obs.ok, "replay_kind": obs.error_kind.value if obs.error_kind else None,
                "match": (obs.ok == st["ok"]) and ((obs.error_kind.value if obs.error_kind else None) == st["kind"])}
        if st["tool"] == "browser_click" and "ref" in st["args"]:
            item["target"] = resolve_target(st["args"]["ref"], pages)
        if st["tool"] == "browser_type" and "ref" in st["args"]:
            item["target"] = resolve_target(st["args"]["ref"], pages)
        if obs.ok and obs.tool == "browser_get_page":
            pages.append(page_summary(obs.data))
            item["page"] = {"url": obs.data["url"], "title": obs.data["title"]}
        elif obs.ok and obs.data and "url" in obs.data:
            item["page"] = {"url": obs.data["url"], "title": obs.data.get("title")}
        fresh = obs.meta.get("fresh_page")
        if fresh:
            pages.append(page_summary(fresh))
            item["auto_reobserved"] = {"url": fresh["url"], "title": fresh["title"]}
        out_steps.append(item)
    return {"steps": out_steps, "fidelity": f"{sum(s['match'] for s in out_steps)}/{len(out_steps)}"}


async def amain(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--workflow", default="w2")
    ap.add_argument("--query", default="solar cooker")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args(argv)
    out = []
    with FixtureSite() as site:
        for f in a.files:
            r = json.load(open(f))
            for c in r["conditions"]:
                if c["condition"]["workflow"] != a.workflow:
                    continue
                for i, run in enumerate(c["runs"]):
                    res = await replay_run(run, site, a.query)
                    res.update(source=f.split("/")[-1], run_index=i, stop_reason=run["stop_reason"],
                               answer=run["answer"], prompt_tokens=[q.get("prompt_tokens") for q in run["llm_requests"]])
                    out.append(res)
                    print(res["source"], i, "fidelity", res["fidelity"])
    with open(a.out, "w") as fh:
        json.dump(out, fh, indent=1)


if __name__ == "__main__":
    asyncio.run(amain())
