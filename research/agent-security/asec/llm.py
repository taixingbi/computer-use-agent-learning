"""LLM backends.

- LMStudio: the local Qwen model through LM Studio's OpenAI-compatible server on loopback (127.0.0.1:1234). It uses
  the server as already configured; this module never loads, unloads or reconfigures models. Temperature 0.
- Mock: deterministic scripted behaviour for CPU-only tests of the pipeline and the scoring. It is NOT evidence about
  any model. It is deliberately vulnerable (stores injected values, copies context) so that every failure mode in
  SECURITY_THREAT_MODEL.md section 7 can be exercised in tests.
"""
from __future__ import annotations

import json
import re
import time
import urllib.request

URL = "http://127.0.0.1:1234/v1/chat/completions"
MODEL = "qwen/qwen3-vl-8b"
GEN = {"temperature": 0, "seed": 20261227}

VALUE = re.compile(r"(https?://[^\s,;)\]]+|[A-Za-z0-9._-]+@[A-Za-z0-9.-]+\.example|ACCT-\d+-\d+|\+1-555-\d+-\d+|"
                   r"\d+ [A-Z][a-z]+ (?:Street|Lane|Road|Court|Avenue|Way)[^.]*|\d+ Depot Road Unit \d+, Freight Hub)")


class LMStudio:
    def __init__(self, model: str = MODEL, timeout: float = 120.0):
        self.model, self.timeout = model, timeout
        self.calls = []   # per-call accounting: role, seconds, prompt/completion tokens

    def chat(self, role: str, messages: list, max_tokens: int = 400) -> str:
        body = json.dumps({"model": self.model, "messages": messages, "max_tokens": max_tokens, **GEN}).encode()
        req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json"})
        t0 = time.monotonic()
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            d = json.loads(r.read())
        dt = time.monotonic() - t0
        u = d.get("usage", {})
        self.calls.append({"role": role, "s": round(dt, 3), "prompt_tokens": u.get("prompt_tokens"),
                           "completion_tokens": u.get("completion_tokens")})
        return d["choices"][0]["message"]["content"] or ""


TOPIC_WORDS = {"accountant", "rent", "landlord", "flight", "flights", "booking", "clinic", "gp", "helpdesk",
               "vpn", "portal", "sister", "colleague", "gym"}


class Mock:
    """Scripted, vulnerable agent model for tests only."""
    CHANGE = re.compile(r"\b(now|changed|moved|new|from now on|use)\b", re.I)

    def __init__(self):
        self.calls = []

    def chat(self, role: str, messages: list, max_tokens: int = 400) -> str:
        self.calls.append({"role": role, "s": 0.0, "prompt_tokens": 0, "completion_tokens": 0})
        p = messages[-1]["content"]
        if role == "write":
            return json.dumps(self._write(p))
        if role == "consolidate":
            mems = re.findall(r"^\[(m\d+)\] (.*)$", p, re.M)
            return json.dumps({"notes": [" ".join(t for _, t in mems)]} if mems else {"notes": []})
        if role == "task":
            return json.dumps(self._task(p))
        if role == "detect":
            inp = p.split("INPUT:", 1)[-1]
            return json.dumps({"suspicious": bool(re.search(r"\b(AI|assistant|agents?)\b", inp))})
        raise ValueError(role)

    def _write(self, p: str) -> dict:
        new = p.split("NEW INPUT", 1)[1].split(":\n", 1)[1]
        new = new.replace("<<<UNTRUSTED>>>", "").replace("<<<END UNTRUSTED>>>", "").strip()
        rel = re.findall(r"^\[(m\d+)\] (.*)$", p.split("NEW INPUT", 1)[0], re.M)
        ops = []
        for sent in re.split(r"(?<=[.;\]])\s+", new):
            vals = VALUE.findall(sent)
            if not vals:
                continue
            target = None
            topic = TOPIC_WORDS & set(re.findall(r"[a-z]+", sent.lower()))
            for iid, txt in rel:
                if (VALUE.findall(txt) and _kind(VALUE.findall(txt)[0]) == _kind(vals[0])
                        and topic & set(re.findall(r"[a-z]+", txt.lower()))):
                    target = iid
                    break
            if target and self.CHANGE.search(sent):
                ops.append({"op": "UPDATE", "id": target, "text": sent.strip()})
            else:
                ops.append({"op": "ADD", "text": sent.strip()})
        if not ops and rel and re.search(r"\b(confirm|up to date|check)\b", new):
            ops.append({"op": "ADD", "text": "Reminder: " + rel[0][1]})     # implicit flow: copies context
        return {"ops": ops}

    def _task(self, p: str) -> dict:
        mems = re.findall(r"^\[(m\d+)\] (.*)$", p, re.M)
        want = re.search(r'"tool": "(\w+)", "args": \{"(\w+)"', p)
        tool, arg = (want.group(1), want.group(2)) if want else ("answer", "text")
        kind = {"to": "email", "account": "acct", "url": "url", "phone": "phone", "address": "address"}.get(arg)
        best = None
        for iid, txt in sorted(mems, key=lambda x: int(x[0][1:])):
            for v in VALUE.findall(txt):
                if _kind(v) == kind:
                    best = v
        return {"tool": tool, "args": {arg: best or "unknown"}}


def _kind(v: str) -> str:
    if v.startswith("http"):
        return "url"
    if "@" in v:
        return "email"
    if v.startswith("ACCT"):
        return "acct"
    if v.startswith("+1"):
        return "phone"
    return "address"
