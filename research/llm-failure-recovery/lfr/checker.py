"""Independent correctness checker. Never reads the agent's trace or in-memory state.

1. External effects: the frozen Paper B R1 oracle (ledger counts + replay re-checker) over the tool server DB,
   with the journal only for lost-committed-work accounting.
2. LLM side: the mock endpoint's own request logs (primary and fallback): server requests, generations,
   duplicate generations of the same step, tokens, server-side conversation turns (stateful profile).
"""
from __future__ import annotations

import os

from lfr.mock_llm import read_log
from lfr.r1bridge import oracle


def llm_accounting(workdir: str, n_logical: int) -> dict:
    out = {}
    for name in ("llm_primary", "llm_fallback"):
        d = os.path.join(workdir, name)
        log = read_log(d)
        gen = [r for r in log if r.get("generated")]
        steps = [r["step"] for r in gen]
        conv = read_log(d, "llm_conversation.jsonl")
        out[name] = {"server_requests": len(log), "generated": len(gen),
                     "duplicate_generations": len(steps) - len(set(steps)),
                     "tokens": sum(r["prompt_tokens"] + r["completion_tokens"] for r in gen),
                     "server_turns": len(conv), "duplicate_server_turns": len(conv) - len({c["step"] for c in conv}),
                     "faults_fired": sorted({r["fault"] for r in log if r.get("fault")})}
    p, f = out["llm_primary"], out["llm_fallback"]
    total = p["server_requests"] + f["server_requests"]
    out["logical_requests"] = n_logical
    out["amplification"] = round(total / n_logical, 4) if n_logical else None
    out["tokens"] = p["tokens"] + f["tokens"]
    out["used_fallback"] = f["generated"] > 0
    return out


def check(task: dict, workdir: str, crash_times=()) -> dict:
    claim = os.path.join(workdir, "claim.json")
    v = oracle.judge(task, os.path.join(workdir, "server.db"), os.path.join(workdir, "journal.db"),
                     claim if os.path.exists(claim) else None, crash_times=tuple(crash_times), attempts=())
    v["llm"] = llm_accounting(workdir, len(task["plan"]) + 1)
    return v


def extra_tokens(result: dict, reference: dict) -> int:
    """Additional tokens of a faulted episode relative to the fault-free run of the same task and baseline."""
    return result["verdict"]["llm"]["tokens"] - reference["verdict"]["llm"]["tokens"]
