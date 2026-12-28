"""Mock OpenAI-style chat-completions endpoint with deterministic fault injection (loopback only, CPU only).

POST /v1/chat/completions  {model, messages, stream}  headers: Idempotency-Key (optional), X-Attempt (optional)
GET  /health               200 {"status":"ok"} | 503 {"error":{"message":"Loading model"}}   (llama.cpp-style)

The *backend* produces the full output text for a request; the *fault layer* decides how (or whether) it is
delivered. Two backends exist:
  ScriptedBackend : deterministic policy that emits the task's reference tool calls as JSON text
                    ('{"tool": ..., "args": {...}}', then '{"done": true}'); continuation-aware (assistant prefix)
  UpstreamBackend : forwards non-streaming to another OpenAI-compatible server (used by lfr.proxy for tier L)

Fault matching is by server request ordinal n (1-based, every completions request counts, retries included). State
(ordinal, fired faults) and the request log are kept in files written with os.write on O_APPEND descriptors, so they
survive a crash fault (os._exit) and a restart continues the ordinal and does not re-fire one-shot faults.

Provider profile (config "profile"):
  honour_request_id : a repeated Idempotency-Key returns the cached output without generating again
  stateful          : each generation appends a turn to a server-side conversation log (duplicate turns countable)
  hosted_tools      : the server itself executes the emitted tool call against the tool server during generation
                      (an effectful model call); keyed by the request id only if honour_request_id
"""
from __future__ import annotations

import argparse
import http.server
import json
import math
import os
import socket
import struct
import sys
import threading
import time
import urllib.request

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lfr.faults import Fault  # noqa: E402


def n_tokens(text: str) -> int:
    return max(1, math.ceil(len(text) / 4)) if text else 0


def prompt_tokens(messages) -> int:
    return sum(n_tokens(m.get("content") or "") + 4 for m in messages)


def step_index(messages) -> int:
    return sum(1 for m in messages if m.get("role") == "tool")


def reference_output(plan, i: int) -> str:
    if i >= len(plan):
        return json.dumps({"done": True})
    return json.dumps({"tool": plan[i]["tool"], "args": plan[i]["args"]}, sort_keys=True)


class ScriptedBackend:
    def __init__(self, plan, model="mock-primary"):
        self.plan, self.model = plan, model

    def generate(self, body):
        msgs = body["messages"]
        prefix = ""
        if msgs and msgs[-1].get("role") == "assistant" and msgs[-1].get("prefix"):
            prefix = msgs[-1]["content"]
            msgs = msgs[:-1]
        i = step_index(msgs)
        full = reference_output(self.plan, i)
        text = full[len(prefix):] if prefix and full.startswith(prefix) else full
        return {"text": text, "step": i, "prefix_ok": (not prefix) or full.startswith(prefix),
                "prompt_tokens": prompt_tokens(body["messages"]), "completion_tokens": n_tokens(text)}


class UpstreamBackend:
    def __init__(self, url: str, timeout_s: float = 300.0):
        self.url, self.timeout_s = url.rstrip("/"), timeout_s

    def generate(self, body):
        b = dict(body, stream=False)
        req = urllib.request.Request(self.url + "/v1/chat/completions", data=json.dumps(b).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
            d = json.loads(r.read())
        text = d["choices"][0]["message"].get("content") or ""
        u = d.get("usage") or {}
        return {"text": text, "step": step_index(body["messages"]), "prefix_ok": True,
                "prompt_tokens": u.get("prompt_tokens", prompt_tokens(body["messages"])),
                "completion_tokens": u.get("completion_tokens", n_tokens(text))}


class _Files:
    """Crash-surviving state: ordinal counter and fired faults (state.json, atomic replace) + request log (JSONL)."""

    def __init__(self, logdir: str):
        os.makedirs(logdir, exist_ok=True)
        self.state_path = os.path.join(logdir, "llm_state.json")
        self.log_fd = os.open(os.path.join(logdir, "llm_requests.jsonl"), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        self.conv_fd = os.open(os.path.join(logdir, "llm_conversation.jsonl"), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        self.state = json.load(open(self.state_path)) if os.path.exists(self.state_path) else {"n": 0, "fired": []}

    def save(self):
        tmp = self.state_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.state, f); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, self.state_path)

    def log(self, rec: dict):
        os.write(self.log_fd, (json.dumps(rec, sort_keys=True) + "\n").encode())

    def conv(self, rec: dict):
        os.write(self.conv_fd, (json.dumps(rec, sort_keys=True) + "\n").encode())


class MockLLMServer:
    def __init__(self, config: dict, backend=None, process_mode: bool = False):
        self.cfg = config
        self.backend = backend or ScriptedBackend(config["plan"], config.get("model", "mock-primary"))
        self.faults = [Fault.from_dict(f) for f in config.get("faults", [])]
        self.profile = config.get("profile", {})
        self.chunk_chars = int(config.get("chunk_chars", 8))
        self.process_mode = process_mode
        self.files = _Files(config["logdir"])
        self.lock = threading.Lock()
        self.loading_until = time.monotonic() + float(config.get("loading_s_on_start", 0))
        self.cache = {}                                     # request id -> generation (honour_request_id)
        self.tool_client = None
        if self.profile.get("hosted_tools"):
            from lfr.r1bridge import toolserver
            self.tool_client = toolserver.Client(int(config["tool_port"]), timeout_s=5.0)
        self.httpd = None

    # ---- fault selection -------------------------------------------------------------------------------------
    def _next(self):
        with self.lock:
            self.files.state["n"] += 1
            n = self.files.state["n"]
            hit = None
            for idx, f in enumerate(self.faults):
                if f.cls in ("F10", "F9t"):
                    continue
                if f.at <= n < f.at + f.repeat and [idx, n] not in self.files.state["fired"]:
                    hit = (idx, f)
                    self.files.state["fired"].append([idx, n])
                    break
            self.files.save()
            return n, hit

    def loading(self) -> bool:
        return time.monotonic() < self.loading_until

    # ---- generation --------------------------------------------------------------------------------------------
    def generate(self, body, rid):
        if rid and self.profile.get("honour_request_id") and rid in self.cache:
            return dict(self.cache[rid], replayed=True)
        g = dict(self.backend.generate(body), replayed=False)
        if self.tool_client is not None and g["step"] < len(self.cfg["plan"]):
            call = json.loads(reference_output(self.cfg["plan"], g["step"]))
            key = f"hosted:{rid}" if (rid and self.profile.get("honour_request_id")) else None
            g["hosted_result"] = self.tool_client.call(call["tool"], call["args"], key=key)
            g["text"] = json.dumps({**call, "hosted_result": g["hosted_result"]}, sort_keys=True)
            g["completion_tokens"] = n_tokens(g["text"])
        if self.profile.get("stateful"):
            self.files.conv({"conversation": body.get("conversation_id", "c0"), "step": g["step"], "rid": rid})
        if rid and self.profile.get("honour_request_id"):
            self.cache[rid] = g
        return g

    # ---- HTTP --------------------------------------------------------------------------------------------------
    def handler(self):
        srv = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *a):
                pass

            def _json(self, code, obj, headers=None):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def _rst(self):
                try:
                    self.wfile.flush()
                except OSError:
                    pass
                self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                self.connection.close()

            def do_GET(self):
                if self.path == "/health":
                    if srv.loading():
                        self._json(503, {"error": {"code": 503, "message": "Loading model", "type": "unavailable_error"}})
                    else:
                        self._json(200, {"status": "ok"})
                else:
                    self._json(404, {"error": "not found"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                rid = self.headers.get("Idempotency-Key")
                n, hit = srv._next()
                f = hit[1] if hit else None
                rec = {"n": n, "rid": rid, "attempt": self.headers.get("X-Attempt"), "fault": f.cls if f else None,
                       "step": step_index([m for m in body.get("messages", []) if not m.get("prefix")]),
                       "generated": False, "delivered": False, "prompt_tokens": 0, "completion_tokens": 0}

                def finish(**kw):
                    rec.update(kw); srv.files.log(rec)

                if srv.loading():
                    finish(outcome="loading_503")
                    return self._json(503, {"error": {"code": 503, "message": "Loading model", "type": "unavailable_error"}})
                kind = f.kind if f else None
                if kind == "crash":
                    finish(outcome="crash")
                    if srv.process_mode:
                        os._exit(70)
                    return self._rst()
                if kind == "loading":
                    srv.loading_until = time.monotonic() + float(f.params.get("loading_s", 0.3))
                    finish(outcome="loading_503")
                    return self._json(503, {"error": {"code": 503, "message": "Loading model", "type": "unavailable_error"}})
                if kind == "reset":
                    finish(outcome="reset")
                    return self._rst()
                if kind == "timeout":
                    finish(outcome="timeout_stall")
                    time.sleep(float(f.params.get("hang_s", 1.0)))
                    return self._rst()
                if kind == "http429":
                    ms = int(f.params.get("retry_after_ms", 50))
                    finish(outcome="429")
                    return self._json(429, {"error": {"type": "rate_limit_error", "message": "rate limited"}},
                                      {"Retry-After": str(max(1, math.ceil(ms / 1000))), "retry-after-ms": str(ms)})
                if kind == "http5xx":
                    status = int(f.params.get("status", 503))
                    if f.params.get("upstream_done"):        # gateway 502/504 after the upstream finished
                        g = srv.generate(body, rid)
                        rec.update(generated=not g["replayed"], prompt_tokens=g["prompt_tokens"],
                                   completion_tokens=g["completion_tokens"])
                    finish(outcome=str(status))
                    return self._json(status, {"error": {"type": "api_error", "message": f"status {status}"}})

                g = srv.generate(body, rid)
                rec.update(generated=not g["replayed"], replayed=g["replayed"], prompt_tokens=g["prompt_tokens"],
                           completion_tokens=g["completion_tokens"], prefix_ok=g["prefix_ok"])
                text, finish_reason = g["text"], "stop"
                if kind == "truncated_json":
                    text, finish_reason = text[: max(1, len(text) // 2)], "length"
                if kind == "ambiguous":
                    finish(outcome="ambiguous_reset")
                    return self._rst()
                usage = {"prompt_tokens": g["prompt_tokens"], "completion_tokens": g["completion_tokens"]}
                if not body.get("stream"):
                    if kind == "partial_stream":          # non-streaming: body cut short
                        data = json.dumps({"choices": [{"message": {"role": "assistant", "content": text}}]}).encode()
                        self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers()
                        self.wfile.write(data[: len(data) // 2])
                        finish(outcome="partial_body")
                        return self._rst()
                    finish(outcome="ok", delivered=True)
                    return self._json(200, {"model": body.get("model"), "choices": [{"index": 0, "finish_reason": finish_reason,
                                            "message": {"role": "assistant", "content": text}}], "usage": usage})
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                chunks = [text[i:i + srv.chunk_chars] for i in range(0, len(text), srv.chunk_chars)] or [""]
                cut = int(f.params.get("chunks", 2)) if kind == "partial_stream" else None
                for j, c in enumerate(chunks):
                    if cut is not None and j >= cut:
                        finish(outcome="partial_stream", chunks_sent=j)
                        return self._rst()
                    self.wfile.write(b"data: " + json.dumps({"choices": [{"index": 0, "delta": {"content": c}}]}).encode() + b"\n\n")
                    self.wfile.flush()
                self.wfile.write(b"data: " + json.dumps({"choices": [{"index": 0, "delta": {}, "finish_reason": finish_reason}],
                                                          "usage": usage}).encode() + b"\n\n")
                self.wfile.write(b"data: [DONE]\n\n")
                finish(outcome="ok", delivered=True)

        return H

    def start(self, port: int = 0):
        class S(http.server.ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True

            def handle_error(self, request, client_address):   # RST faults raise in finish(); expected
                pass

        self.httpd = S(("127.0.0.1", port), self.handler())
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        return self

    @property
    def url(self):
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def stop(self):
        if self.httpd:
            self.httpd.shutdown(); self.httpd.server_close()


def read_log(logdir: str, name: str = "llm_requests.jsonl"):
    p = os.path.join(logdir, name)
    return [json.loads(x) for x in open(p)] if os.path.exists(p) else []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--port-file", required=True)
    ap.add_argument("--port", type=int, default=0)
    a = ap.parse_args()
    cfg = json.load(open(a.config))
    srv = MockLLMServer(cfg, process_mode=True).start(a.port)
    tmp = a.port_file + ".tmp"
    open(tmp, "w").write(str(srv.httpd.server_address[1])); os.replace(tmp, a.port_file)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
