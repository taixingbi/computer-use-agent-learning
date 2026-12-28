"""Durable agent journal (SQLite WAL, synchronous=FULL). The table layout matches the frozen R1 journal
(j: seq, t, attempt, kind, step, data) so the frozen oracle's lost-work and orphan accounting apply unchanged.

Kinds: intent (tool step about to be dispatched: tool, args, key), outcome (tool result is durable),
       llm (an accepted, parsed LLM output for a step), claim (agent says it finished).
"""
from __future__ import annotations

import json
import sqlite3
import time


class Journal:
    def __init__(self, path: str):
        self.path = path
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS j(seq INTEGER PRIMARY KEY AUTOINCREMENT, t REAL, attempt INTEGER,"
                        " kind TEXT, step INTEGER, data TEXT)")

    def write(self, attempt: int, kind: str, step: int, data: dict):
        self.db.execute("INSERT INTO j(t,attempt,kind,step,data) VALUES(?,?,?,?,?)",
                        (time.time(), attempt, kind, step, json.dumps(data, sort_keys=True)))

    def rows(self):
        return [dict(kind=k, step=s, data=json.loads(d)) for k, s, d in
                self.db.execute("SELECT kind, step, data FROM j ORDER BY seq")]

    def recovered_state(self):
        """Last durable view: accepted LLM outputs, durable tool outcomes, and intents without an outcome."""
        llm, outcome, intent = {}, {}, {}
        for r in self.rows():
            if r["kind"] == "llm":
                llm[r["step"]] = r["data"]
            elif r["kind"] == "outcome":
                outcome[r["step"]] = r["data"]
            elif r["kind"] == "intent":
                intent[r["step"]] = r["data"]
        open_intents = {s: d for s, d in intent.items() if s not in outcome}
        return llm, outcome, open_intents

    def close(self):
        self.db.close()
