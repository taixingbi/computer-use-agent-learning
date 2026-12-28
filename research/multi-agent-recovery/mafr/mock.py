"""Perfect scripted agent: stands in for the model in unit tests and in the CPU-only structural study.

It reads what the instruction names, then acts by the executable gold on what it SAW. All remaining errors after a
recovery are therefore structural (wrong scope or wrong diagnosis), never model noise.
"""
from __future__ import annotations

import copy
import json
import re

from . import engine as E
from .world import READS, WRITES, do_read


def install(setattr_=setattr):
    import threading
    cur, real = threading.local(), E.run_node

    def run_node(llm, task, node, *a, **k):
        cur.node = node
        return real(llm, task, node, *a, **k)

    def loop(llm, world, node_id, system, user, tools, out, inj, temperature=0, seed=0, ghosts=None, max_turns=8):
        node = cur.node
        inputs = json.loads(m) if (m := re.search(r"other agents: (.*)\nSubmit", user).group(1)) != "none" else {}
        rec = {"node": node_id, "reads": [], "writes": [], "handoff": None, "calls": 1, "pt": 0, "ct": 0, "s": 0.0, "status": "ok", "deduped": 0}
        n0, seen_state = len(world.log), copy.deepcopy(world.s)
        for t in tools:
            if t not in READS:
                continue
            quoted = re.findall(r"'([^']+)'", node.instruction)
            args = {"calendar_list": [{"date": inputs.get("date", "")}], "ledger_list": [{"category": q} for q in quoted],
                    "board_get": [{"key": q} for q in quoted], "files_read": [{"name": q} for q in quoted],
                    "travel_search": [{"kind": k, "city": inputs.get("city", "")} for k in ("flight", "train", "hotel") if k in node.instruction]}.get(t)
            coll = {"contacts_search": "contacts", "mail_search": "inbox", "shop_search": "products"}.get(t)
            if coll:
                args = [{"query": str(r.get("email") or r.get("subject") or r.get("name"))} for r in world.s[coll].values()]
                if coll == "contacts":
                    args = [{"query": r["name"]} for r in world.s[coll].values()]
            for a in args:
                true = do_read(world, t, a)
                res = inj.on_read(copy.deepcopy(true), node_id)
                for r in res:
                    c = E.READ_COLL[t]
                    seen_state[c][r["id"]] = {k: v for k, v in r.items() if k != "id"}
                rec["reads"].append({"tool": t, "args": a, "seen": res, "recheck": true, "own_writes": 0})
        try:
            h, effs = node.spec(inputs, seen_state)
        except Exception:
            h, effs = dict.fromkeys(node.out), []
        for e in effs:
            tool = next(t for t in tools if t in WRITES and WRITES[t][0] == e["coll"])
            a = {k: "x" for k in WRITES[tool][2]} | e["fields"]
            if e["contains"]:
                a["body" if e["coll"] == "outbox" else "text"] = " ; ".join(map(str, e["contains"]))
            if "_id" in a:
                a["key"] = a.pop("_id")
            try:
                E._do_write(world, node_id, tool, a, inj, rec, ghosts)
            except (AttributeError, ValueError, KeyError):
                pass
        rec["handoff"], rec["effects"] = copy.deepcopy(h), copy.deepcopy(world.log[n0:])
        return rec
    setattr_(E, "run_node", run_node)
    setattr_(E, "agent_loop", loop)
