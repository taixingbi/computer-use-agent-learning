"""LM Studio chat client (loopback, native tool calls) with an on-disk response cache.

The cache makes every arm resumable and gives common random numbers: a request with the same messages, tools and
sampling key returns the same reply in every recovery arm. Cost accounting always uses the usage and latency measured
when the reply was first generated, so a cached reply is charged as if it had been executed.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
import urllib.request

URL = os.environ.get("MAFR_URL", "http://127.0.0.1:1234/v1/chat/completions")
MODEL = os.environ.get("MAFR_MODEL", "qwen/qwen3-vl-8b")
NO_THINKING = ("google/gemma-4-e4b",)      # thinks before every reply by default and would spend the whole token budget on it


class LLM:
    def __init__(self, cache_path, model=MODEL, url=URL, transport=None):
        self.model, self.url, self.transport = model, url, transport
        self.lock, self.new_calls = threading.Lock(), 0
        self.db = sqlite3.connect(cache_path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS c(k TEXT PRIMARY KEY, v TEXT)")

    def chat(self, messages, tools=None, temperature=0.0, seed=0, max_tokens=700, tool_choice=None):
        body = {"model": self.model, "messages": messages, "temperature": temperature, "seed": seed, "max_tokens": max_tokens}
        if self.model in NO_THINKING:
            body["reasoning_effort"] = "none"
        if tools:
            body["tools"] = tools
            if tool_choice:
                body["tool_choice"] = tool_choice
        k = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        with self.lock:
            row = self.db.execute("SELECT v FROM c WHERE k=?", (k,)).fetchone()
        if row:
            return json.loads(row[0])
        t = time.time()
        d = self.transport(body) if self.transport else self._post(body)
        m, u = d["choices"][0]["message"], d.get("usage", {})
        out = {"text": m.get("content") or "", "calls": [{"name": c["function"]["name"], "args": c["function"]["arguments"]} for c in m.get("tool_calls") or []],
               "finish": d["choices"][0].get("finish_reason"), "pt": u.get("prompt_tokens", 0), "ct": u.get("completion_tokens", 0), "s": round(time.time() - t, 3)}
        with self.lock:
            self.new_calls += 1
            self.db.execute("INSERT OR IGNORE INTO c VALUES(?,?)", (k, json.dumps(out)))
            self.db.commit()
            # a concurrent worker may have stored another reply first: everyone uses the stored one
            return json.loads(self.db.execute("SELECT v FROM c WHERE k=?", (k,)).fetchone()[0])

    def _post(self, body):
        for i in range(4):
            try:
                r = urllib.request.Request(self.url, json.dumps(body).encode(), {"Content-Type": "application/json"})
                with urllib.request.urlopen(r, timeout=180) as f:
                    d = json.load(f)
                if "choices" in d:
                    return d
                raise OSError(str(d)[:200])
            except OSError:
                if i == 3:
                    raise
                time.sleep(2 * (i + 1))
