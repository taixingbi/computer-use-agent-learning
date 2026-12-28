"""Phase 2 controlled experiment: B0-B3 x tasks with the local model.

  python -m computer_use.phase2.experiment --split dev --variants B0,B1,B2,B3 -o results/phase2/dev.jsonl
  python -m computer_use.phase2.experiment --split heldout -o results/phase2/heldout.jsonl
  python -m computer_use.phase2.summarize results/phase2/heldout.jsonl

Held constant across variants: model, sampling (temperature 0, max_tokens 400),
MCP server, browser, safety policy, task text, step budget (20), checkers.
Per task, variants run back-to-back in a rotated order so slow thermal drift
is spread across variants. One fresh stdio MCP server per run. Results are
appended per run (JSONL) so a partial run is still usable.

Seeds: at temperature 0 the model is deterministic for identical input, but the
fixture port appears in URLs and changes the tokens, and some decisions flip with
it. Each repeat therefore uses a fixed, recorded port (PORTS[r]): identical port
-> reproducible run; different ports -> independent perturbations ("seeds").
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time

import psutil

from ..agent.loop import AgentLoop, Budget
from ..agent.mcp_client import McpSession
from ..agent.orchestrator import VARIANTS
from ..agent.planner import LMStudioPlanner
from ..bench import Sampler, env_info
from ..fixtures.site_server import FixtureSite
from .tasks import TASKS
from ..phase3.tasks import TASKS as P3_TASKS

PORTS = [41731, 52469, 38113, 47207, 33581]


async def run_one(task, variant: str, site, sampler, model: str, max_steps: int, verbose: bool) -> dict:
    # "+P" suffix: same variant with the lenient finish-text parser (adapter ablation, not a mechanism)
    base, lenient = (variant[:-2], True) if variant.endswith("+P") else (variant, False)
    planner = LMStudioPlanner(model=model, lenient_finish=lenient or VARIANTS[base].lenient_finish)
    text = task.text(site.base)
    async with McpSession.stdio({"CU_HEADLESS": "1"}) as sess:
        loop = AgentLoop(sess, planner, Budget(max_steps=max_steps, max_seconds=420), orch=VARIANTS[base], verbose=verbose)
        t0 = time.time()
        rep = await loop.run(text)
        t1 = time.time()
        await sess.call("browser_close", {})
    await planner.aclose()
    d = rep.to_dict()
    d["check"] = task.check(rep.answer, d)
    d.update(task_id=task.id, split=task.split, category=task.category, answerable=task.answerable, variant=variant,
             llm_requests=planner.requests, resources=sampler.window(t0, t1),
             prompt_tokens_total=sum(q.get("prompt_tokens") or 0 for q in planner.requests),
             completion_tokens_total=sum(q.get("completion_tokens") or 0 for q in planner.requests),
             t_start=round(t0, 1))
    d["task"] = d["task"].replace(site.base, "{BASE}")
    return d


async def amain(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "heldout", "all", "p3dev", "p3heldout"], default="dev")
    ap.add_argument("--tasks", default=None, help="comma list of task ids (overrides split)")
    ap.add_argument("--variants", default="B0,B1,B2,B3")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--repeat-start", type=int, default=0, help="index into PORTS for the first repeat")
    ap.add_argument("--max-steps", type=int, default=20)
    ap.add_argument("--model", default="qwen/qwen3-vl-8b")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--ports", default=None, help="comma list of fixture ports, one per repeat (overrides PORTS)")
    ap.add_argument("--skip-done", action="store_true", help="skip (task, variant, port) runs already in the output file")
    a = ap.parse_args(argv)
    suite = P3_TASKS if a.split.startswith("p3") else TASKS
    tasks = [t for t in suite if (a.tasks and t.id in a.tasks.split(",")) or (not a.tasks and a.split in (t.split, "all"))]
    ports = [int(x) for x in a.ports.split(",")] if a.ports else PORTS
    done = set()
    if a.skip_done and os.path.exists(a.out):
        with open(a.out) as f:
            done = {(d["task_id"], d["variant"], d["port"]) for d in map(json.loads, filter(str.strip, f))}
    variants = a.variants.split(",")
    p = LMStudioPlanner(model=a.model)
    ok, why = await p.available()
    await p.aclose()
    if not ok:
        raise SystemExit(why)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out + ".meta.json", "a" if done else "w") as f:
        json.dump({"env": env_info(), "model": a.model, "variants": variants, "tasks": [t.id for t in tasks],
                   "repeats": a.repeats, "ports": ports[a.repeat_start:a.repeat_start + a.repeats], "split": a.split, "max_steps": a.max_steps, "temperature": 0.0, "max_tokens": 400}, f, indent=1)
    with Sampler() as sampler:
        for r in range(a.repeat_start, a.repeat_start + a.repeats):
          with FixtureSite(ports[r]) as site:
            for ti, task in enumerate(tasks):
                k = (ti + r) % len(variants)
                for v in variants[k:] + variants[:k]:
                    if (task.id, v, ports[r]) in done:
                        continue
                    if psutil.virtual_memory().available < 3 * 2**30:
                        raise SystemExit("memory headroom below 3 GiB; stopping")
                    d = await run_one(task, v, site, sampler, a.model, a.max_steps, a.verbose)
                    d["repeat"] = r
                    d["port"] = ports[r]
                    with open(a.out, "a") as f:
                        f.write(json.dumps(d, default=str) + "\n")
                    print(f"{time.strftime('%H:%M:%S')} {task.id:<24} {v:<3} success={d['check']['success']!s:<5} "
                          f"stop={d['stop_reason']:<16} steps={d['steps']:>2} wall={d['wall_ms'] / 1000:5.1f}s "
                          f"aux={d['aux_calls']} rej={d['finish_rejections']}", flush=True)


if __name__ == "__main__":
    asyncio.run(amain())
