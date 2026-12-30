"""One user's simulated applications: mail, calendar, contacts, files, to-dos, shop, bookings, ledger, payments.

No network, no real accounts. Every write is logged and every record the agent has been shown is remembered, so grading and failure
attribution need no model. Matching helpers come from ../multi-agent-recovery/mafr/world.py (commit b3037b06).
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field

from mafr.world import _num, norm, toks

COLLS = ("contacts", "mail", "files", "events", "ledger", "products", "options", "todos", "sent", "orders", "bookings", "payments", "accounts")
S, N, I = "string", "number", "integer"


@dataclass
class Con:
    """One checkable requirement. kind: select | temporal | budget | state | param | done | extra (see attribute.py)."""
    id: str
    text: str
    kind: str
    fn: object                                  # (env) -> bool


@dataclass
class Task:
    id: str
    family: str
    split: str
    today: str
    request: str
    state: dict
    cons: list
    needs: list                                 # (collection, id) of every record that has to be read to decide correctly
    gold: list                                  # (tool, args): a correct run; its writes are the reference decision
    gone: dict = field(default_factory=dict)    # ids that look available but fail when ordered or booked -> error text
    tags: dict = field(default_factory=dict)


class Env:
    def __init__(self, task: Task):
        self.task = task
        self.s = {c: copy.deepcopy(task.state.get(c, {})) for c in COLLS}
        self.writes, self.seen, self.errors = [], set(), []

    def new(self, coll):
        return [w["after"] for w in self.writes if w["coll"] == coll and w["op"] == "add"]

    def changed(self, coll):
        """Records of the initial state that differ now: id -> record (None when deleted)."""
        a, b = self.task.state.get(coll, {}), self.s[coll]
        return {k: b.get(k) for k in a if b.get(k) != a[k]}

    def show(self, coll, rows, seen=True):
        if seen:
            self.seen |= {(coll, r["id"]) for r in rows}
        return copy.deepcopy(rows)

    def _add(self, coll, rec):
        rid = f"{coll[:3]}-new{sum(w['coll'] == coll for w in self.writes) + 1}"
        self.s[coll][rid] = rec
        self.writes.append({"op": "add", "coll": coll, "id": rid, "after": copy.deepcopy(rec)})
        return {"ok": True, "id": rid}

    def _edit(self, coll, rid, rec):
        if rid not in self.s[coll]:
            raise ValueError(f"no such id: {rid}")
        if rec is None:
            self.s[coll].pop(rid)
        else:
            self.s[coll][rid].update(rec)
        self.writes.append({"op": "edit", "coll": coll, "id": rid, "after": copy.deepcopy(self.s[coll].get(rid))})
        return {"ok": True, "id": rid}

    def call(self, name, args):
        allowed = self.task.tags.get("tools")
        tool = (TOOLS.get(name) or EXTRA.get(name)) if allowed and name in allowed else None if allowed else TOOLS.get(name)
        if tool is None:
            return self._err(name, f"unknown tool {name}")
        desc, params, opt, fn = tool
        args = {k: v for k, v in (args or {}).items() if v not in (None, "")}
        miss = [k for k in params if k not in args and k not in opt]
        if miss:
            return self._err(name, f"missing argument: {', '.join(miss)}")
        for k in args:
            if k not in params:
                return self._err(name, f"unknown argument: {k}")
            if k in ("date", "due") and not re.fullmatch(r"\d{4}-\d\d-\d\d", str(args[k])):
                return self._err(name, f"{k} must be YYYY-MM-DD")
            if k in ("start", "end") and not re.fullmatch(r"\d\d:\d\d", str(args[k])):
                return self._err(name, f"{k} must be HH:MM (24h)")
        try:
            return fn(self, args)
        except ValueError as e:
            return self._err(name, str(e))

    def _err(self, name, msg):
        self.errors.append((name, msg))
        return {"ok": False, "error": msg}


STOP = {'the', 'and', 'for', 'from', 'with', 'my', 'of', 'in', 'to', 'team', 'all'}
rows = lambda e, c: [{"id": k, **v} for k, v in e.s[c].items()]


def _find(e, coll, q, fields):
    """Records that match the most query words (at least one), like a ranked search box. Words that match nothing are ignored."""
    q, hits = [t for t in toks(q) if t not in STOP], []
    for r in rows(e, coll):
        hay = set(toks(" ".join(str(r.get(f, "")) for f in fields)))
        hits.append((sum(any(h == t or (len(t) > 3 and h.startswith(t.rstrip("s"))) for h in hay) for t in q), r))
    top = max((n for n, _ in hits), default=0)
    return [r for n, r in hits if n == top and n]


def _mail_search(e, a):
    hit = _find(e, "mail", a["query"], ("from", "subject", "body"))
    return e.show("mail", [{k: r[k] for k in ("id", "from", "date", "subject")} for r in sorted(hit, key=lambda r: r["date"])], False)


def _get(e, coll, rid):
    r = [x for x in rows(e, coll) if norm(x["id"]) == norm(rid)]
    if not r:
        raise ValueError(f"not found: {rid}")
    return e.show(coll, r)


def _buy(coll, src, extra=lambda a: {}):
    def f(e, a):
        rid = a[{"products": "product_id", "options": "option_id"}[src]]
        if rid not in e.s[src]:
            raise ValueError(f"no such id: {rid}")
        if rid in e.task.gone:
            raise ValueError(e.task.gone[rid])
        return e._add(coll, {"ref": rid, **extra(a)})
    return f


TOOLS = {
    # name: (description, parameters, optional parameters, function)
    "mail_search": ("Search the inbox by keywords, best matches only. Returns id, sender, date and subject only.", {"query": S}, (), _mail_search),
    "mail_read": ("Read one email in full by its id.", {"mail_id": S}, (), lambda e, a: _get(e, "mail", a["mail_id"])),
    "mail_send": ("Send an email.", {"to": S, "subject": S, "body": S}, (), lambda e, a: e._add("sent", dict(a))),
    "contacts_search": ("Search contacts by name, team, role or skill, best matches only.", {"query": S}, (),
                        lambda e, a: e.show("contacts", _find(e, "contacts", a["query"], ("name", "team", "role", "skill")))),
    "calendar_list": ("List all calendar events on a date.", {"date": S}, (),
                      lambda e, a: e.show("events", sorted([r for r in rows(e, "events") if r["date"] == a["date"]], key=lambda r: r["start"]))),
    "calendar_create": ("Create a calendar event.", {"title": S, "date": S, "start": S, "end": S}, (), lambda e, a: e._add("events", dict(a))),
    "calendar_update": ("Change the date or times of an existing event.", {"event_id": S, "date": S, "start": S, "end": S}, ("date",),
                        lambda e, a: e._edit("events", a["event_id"], {k: v for k, v in a.items() if k != "event_id"})),
    "files_list": ("List the names of all files.", {}, (), lambda e, a: [{"name": k} for k in e.s["files"]]),
    "files_read": ("Read a file by its exact name.", {"name": S}, (), lambda e, a: _get(e, "files", a["name"])),
    "todo_list": ("List to-dos, optionally of one assignee.", {"assignee": S}, ("assignee",),
                  lambda e, a: e.show("todos", _find(e, "todos", a["assignee"], ("assignee",)) if "assignee" in a else rows(e, "todos"))),
    "todo_add": ("Add a to-do.", {"title": S, "assignee": S, "due": S}, ("due",), lambda e, a: e._add("todos", {**a, "status": "open"})),
    "todo_update": ("Change the due date or the status (open, done, cancelled) of a to-do.", {"todo_id": S, "due": S, "status": S}, ("due", "status"),
                    lambda e, a: e._edit("todos", a["todo_id"], {k: norm(v) if k == "status" else v for k, v in a.items() if k != "todo_id"})),
    "shop_search": ("Search shop products by keywords, best matches only.", {"query": S}, (), lambda e, a: e.show("products", _find(e, "products", a["query"], ("name", "kind")))),
    "shop_order": ("Order a product by its id.", {"product_id": S, "quantity": I}, (), _buy("orders", "products", lambda a: {"quantity": int(_num(a["quantity"]))})),
    "booking_search": ("List bookable options of one kind: hotel, train, flight, restaurant or repair.", {"kind": S}, (),
                       lambda e, a: e.show("options", [r for r in rows(e, "options") if norm(r["kind"]) == norm(a["kind"]).rstrip("s")])),
    "booking_make": ("Book an option by its id.", {"option_id": S}, (), _buy("bookings", "options")),
    "ledger_list": ("List all expense ledger entries.", {}, (), lambda e, a: e.show("ledger", rows(e, "ledger"))),
    "ledger_add": ("Add an expense ledger entry.", {"vendor": S, "amount": N, "category": S}, ("category",), lambda e, a: e._add("ledger", {**a, "amount": _num(a["amount"])})),
    "payment_send": ("Pay a vendor.", {"vendor": S, "amount": N, "reference": S}, ("reference",), lambda e, a: e._add("payments", {**a, "amount": _num(a["amount"])})),
}
WRITES = {"mail_send", "calendar_create", "calendar_update", "todo_add", "todo_update", "shop_order", "booking_make", "ledger_add", "payment_send", "booking_cancel"}


# offered only to tasks that name their tools (dm/families.py); the earlier study's prompts are unchanged
EXTRA = {
    "bookings_list": ("List all current bookings.", {}, (), lambda e, a: e.show("bookings", rows(e, "bookings"))),
    "booking_cancel": ("Cancel a booking by its id.", {"booking_id": S}, (), lambda e, a: e._edit("bookings", a["booking_id"], None)),
    "options_search": ("List bookable options of one kind: ride or delivery.", {"kind": S}, (), TOOLS["booking_search"][3]),
    "accounts_list": ("List bank accounts with balances, and expected income.", {}, (), lambda e, a: e.show("accounts", rows(e, "accounts"))),
}


def schemas(names=None):
    return [{"type": "function", "function": {"name": n, "description": d, "parameters": {"type": "object", "properties": {k: {"type": t} for k, t in p.items()},
             "required": [k for k in p if k not in o]}}} for n, (d, p, o, _) in {**TOOLS, **(EXTRA if names else {})}.items() if names is None or n in names]


def grade(env):
    res = {}
    for c in env.task.cons:
        try:
            res[c.id] = bool(c.fn(env))
        except (StopIteration, KeyError, IndexError, ValueError, TypeError, AttributeError):
            res[c.id] = False
    return res
