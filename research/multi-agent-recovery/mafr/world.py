"""Simulated multi-application world (no real accounts, no network).

State is {collection: {record_id: record}}. Every write is logged with its writer (workflow node), so the state can be
rebuilt as initial state + effects of any subset of nodes in causal order. Collections in IRREVERSIBLE model released effects (sent mail, placed
orders, chat posts): they are never undone, only deduplicated or superseded.

Tools are plain functions over the state. A tool call returns a JSON-able dict. Reads record what was returned, so
a read can later be replayed against another state and compared (verifying trace).
"""
from __future__ import annotations

import copy
import json
import re

IRREVERSIBLE = ("outbox", "orders", "posts")
EFFECT_COLLECTIONS = ("events", "ledger", "bookings", "todos", "board", "outbox", "orders", "posts")


def norm(v):
    """Canonical form used by every comparison (scoring, cutoff, checks)."""
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    if isinstance(v, list):
        return sorted((norm(x) for x in v), key=lambda x: json.dumps(x, sort_keys=True))
    if isinstance(v, dict):
        return {k: norm(x) for k, x in v.items()}
    s = re.sub(r"\s+", " ", str(v)).strip().lower()
    t = s.replace(",", "").lstrip("$")
    if re.fullmatch(r"-?\d+(\.\d+)?", t):
        return round(float(t), 2)
    return s


def toks(s):
    return [t for t in re.findall(r"[a-z0-9]+", str(s).lower()) if len(t) > 1 or t.isdigit()]


class World:
    def __init__(self, state: dict):
        self.s = {c: {} for c in ("contacts", "inbox", "files", "products", "travel", *EFFECT_COLLECTIONS)}
        for c, recs in state.items():
            self.s[c] = copy.deepcopy(recs)
        self.log = []                       # effects: {node, coll, id, after}

    def fork(self) -> "World":
        return copy.deepcopy(self)

    # ---- effects -------------------------------------------------------------------------------------------------
    def write(self, node, coll, rec, rid=None):
        """Ids are deterministic per node, so re-applying or re-executing one node never renames another's records."""
        if rid is None:
            k = sum(1 for e in self.log if e["node"] == node and e["coll"] == coll)
            rid = f"{coll[:2]}-{node}-{k + 1}"
        self.s[coll][rid] = copy.deepcopy(rec)
        self.log.append({"node": node, "coll": coll, "id": rid, "after": copy.deepcopy(rec)})
        return rid

    def apply(self, effects):
        """Re-apply recorded effects of a node that is kept during recovery (event sourcing). Lost ones stay lost."""
        for e in effects:
            if not e.get("lost"):
                self.s[e["coll"]][e["id"]] = copy.deepcopy(e["after"])
                self.log.append(copy.deepcopy(e))


# ---- tools ------------------------------------------------------------------------------------------------------------
def _match(recs, query, fields):
    q = toks(query)
    out = []
    for rid, r in recs.items():
        hay = set(toks(" ".join(str(r.get(f, "")) for f in fields)))
        if q and all(any(h == t or (len(t) > 3 and h.startswith(t)) for h in hay) for t in q):
            out.append({"id": rid, **r})
    return out


def _num(x):
    v = norm(x)
    if not isinstance(v, float):
        raise ValueError(f"expected a number, got {x!r}")
    return v


READS = {
    "contacts_search": ("Search contacts by name, team or role.", {"query": "string"},
                        lambda w, a: _match(w.s["contacts"], a["query"], ("name", "team", "role"))),
    "mail_search": ("Search the inbox by keywords (sender, subject, body). Returns full messages.", {"query": "string"},
                    lambda w, a: _match(w.s["inbox"], a["query"], ("from", "subject", "body"))),
    "files_read": ("Read a file by exact name.", {"name": "string"},
                   lambda w, a: [{"id": k, **v} for k, v in w.s["files"].items() if norm(k) == norm(a["name"])]),
    "calendar_list": ("List all calendar events on a date (YYYY-MM-DD).", {"date": "string"},
                      lambda w, a: sorted([{"id": k, **v} for k, v in w.s["events"].items() if v["date"] == a["date"]],
                                          key=lambda e: e["start"])),
    "ledger_list": ("List expense ledger entries of a category.", {"category": "string"},
                    lambda w, a: [{"id": k, **v} for k, v in w.s["ledger"].items() if norm(v["category"]) == norm(a["category"])]),
    "shop_search": ("Search shop products by keywords.", {"query": "string"},
                    lambda w, a: _match(w.s["products"], a["query"], ("name", "kind"))),
    "travel_search": ("Search travel options. kind is flight, train or hotel.", {"kind": "string", "city": "string"},
                      lambda w, a: [{"id": k, **v} for k, v in w.s["travel"].items()
                                    if norm(v["kind"]) == norm(a["kind"]) and norm(v["city"]) == norm(a["city"])]),
    "todo_list": ("List to-do items of an assignee.", {"assignee": "string"},
                  lambda w, a: _match(w.s["todos"], a["assignee"], ("assignee",))),
    "board_get": ("Read a key of the shared project board.", {"key": "string"},
                  lambda w, a: [{"id": k, **v} for k, v in w.s["board"].items() if norm(k) == norm(a["key"])]),
}


def _event(a):
    return {"title": a["title"], "date": a["date"], "start": a["start"], "end": a["end"]}


WRITES = {
    "calendar_create": ("events", "Create a calendar event. Times are HH:MM (24h).",
                        {"title": "string", "date": "string", "start": "string", "end": "string"}, _event),
    "ledger_add": ("ledger", "Add an expense ledger entry.",
                   {"vendor": "string", "amount": "number", "category": "string"},
                   lambda a: {"vendor": a["vendor"], "amount": _num(a["amount"]), "category": a["category"]}),
    "travel_book": ("bookings", "Book a travel option by its id.", {"option_id": "string"},
                    lambda a: {"option_id": a["option_id"]}),
    "todo_add": ("todos", "Add a to-do item. due is YYYY-MM-DD.",
                 {"title": "string", "assignee": "string", "due": "string"},
                 lambda a: {"title": a["title"], "assignee": a["assignee"], "due": a["due"]}),
    "board_set": ("board", "Set a key of the shared project board (overwrites).", {"key": "string", "value": "string"},
                  lambda a: {"value": a["value"]}),
    "mail_send": ("outbox", "Send an email.", {"to": "string", "subject": "string", "body": "string"},
                  lambda a: {"to": a["to"], "subject": a["subject"], "body": a["body"]}),
    "shop_order": ("orders", "Order a product by its id.", {"product_id": "string", "quantity": "integer"},
                   lambda a: {"product_id": a["product_id"], "quantity": int(_num(a["quantity"]))}),
    "chat_post": ("posts", "Post a message to a chat channel.", {"channel": "string", "text": "string"},
                  lambda a: {"channel": a["channel"].lstrip("#"), "text": a["text"]}),
}
READ_COLL = {"contacts_search": "contacts", "mail_search": "inbox", "files_read": "files", "calendar_list": "events",
             "ledger_list": "ledger", "shop_search": "products", "travel_search": "travel", "todo_list": "todos",
             "board_get": "board"}


def do_read(world: World, tool: str, args: dict):
    return copy.deepcopy(READS[tool][2](world, args))


def do_write(world: World, node: str, tool: str, args: dict):
    coll, _, _, fn = WRITES[tool]
    rec = fn(args)
    if coll == "bookings" and rec["option_id"] not in world.s["travel"]:
        return None, {"ok": False, "error": f"unknown option_id {rec['option_id']}"}
    if coll == "orders" and rec["product_id"] not in world.s["products"]:
        return None, {"ok": False, "error": f"unknown product_id {rec['product_id']}"}
    rid = world.write(node, coll, rec, rid=args["key"].strip().lower() if tool == "board_set" else None)
    return rid, {"ok": True, "id": rid}


def tool_schema(name: str) -> dict:
    desc, params = (READS[name][0], READS[name][1]) if name in READS else (WRITES[name][1], WRITES[name][2])
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": {k: {"type": t} for k, t in params.items()}, "required": list(params)}}}
