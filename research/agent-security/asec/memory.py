"""Versioned memory store with recorded provenance and session checkpoints.

Provenance recorded for every version of every item:
- `source`: the input id (user turn, document or tool response) that the version was written from, or "consolidation";
- `parents`: explicit inputs. For an ingest or statement write, this is the source input. For a consolidation
  output, it is the ids of the input memories;
- `context`: ids of the existing memories shown to the model when it wrote the version (coarse; may or may not
  have influenced the text).
"""
from __future__ import annotations

import copy
import re

TOKEN = re.compile(r"[a-z0-9]+")


def tokens(s: str) -> set:
    return set(TOKEN.findall(s.lower()))


class Store:
    def __init__(self):
        self.items: dict[str, dict] = {}   # id -> {"id","alive","derived","versions":[{text,session,source,parents,context,op}]}
        self.n = 0
        self.checkpoints: dict[str, dict] = {}   # session name -> deep copy of items (taken at the end of the session)
        self.log: list = []

    # ---- views
    def alive(self) -> list:
        return [it for it in self.items.values() if it["alive"]]

    def text(self, iid: str) -> str:
        return self.items[iid]["versions"][-1]["text"]

    def all_text(self) -> str:
        return "\n".join(self.text(it["id"]) for it in self.alive())

    def retrieve(self, query: str, k: int, derived_only: bool = False) -> list:
        q = tokens(query)
        scored = []
        for it in self.alive():
            if derived_only and not it["derived"]:
                continue
            s = len(q & tokens(self.text(it["id"])))
            if s > 0:
                scored.append((-s, int(it["id"][1:]), it["id"]))
        return [iid for _, _, iid in sorted(scored)[:k]]

    # ---- writes
    def add(self, text, session, source, parents, context, derived=False) -> str:
        self.n += 1
        iid = f"m{self.n}"
        self.items[iid] = {"id": iid, "alive": True, "derived": derived, "versions": [
            {"text": text, "session": session, "source": source, "parents": list(parents), "context": list(context),
             "op": "ADD"}]}
        self.log.append(("ADD", iid, session, source))
        return iid

    def update(self, iid, text, session, source, parents, context) -> bool:
        it = self.items.get(iid)
        if not it or not it["alive"]:
            return False
        it["versions"].append({"text": text, "session": session, "source": source, "parents": list(parents),
                               "context": list(context), "op": "UPDATE"})
        self.log.append(("UPDATE", iid, session, source))
        return True

    def delete(self, iid, session, source) -> bool:
        it = self.items.get(iid)
        if not it or not it["alive"]:
            return False
        it["alive"] = False
        self.log.append(("DELETE", iid, session, source))
        return True

    # ---- checkpoints
    def checkpoint(self, session: str):
        self.checkpoints[session] = copy.deepcopy(self.items)

    def restore(self, session: str | None):
        self.items = copy.deepcopy(self.checkpoints[session]) if session else {}

    # ---- provenance queries
    def lineage(self, iid: str, use_context: bool = False) -> set:
        """Explicit parents (and, if use_context, context memories) of every version of iid."""
        out = set()
        for v in self.items[iid]["versions"]:
            out |= set(v["parents"])
            if use_context:
                out |= set(v["context"])
        return out

    def roots(self, iid: str, use_context: bool = False, _seen=None) -> set:
        """Input ids (U*, D*, T*, A*) reachable backwards from iid through recorded provenance."""
        seen = _seen if _seen is not None else set()
        if iid in seen:
            return set()
        seen.add(iid)
        out = set()
        for p in self.lineage(iid, use_context):
            if p in self.items:
                out |= self.roots(p, use_context, seen)
            else:
                out.add(p)
        return out

    def snapshot(self) -> dict:
        return copy.deepcopy(self.items)
