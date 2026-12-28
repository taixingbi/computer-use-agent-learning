"""LLM request client: one attempt at a time, symptom classification, and the retry policy primitives
(bounded exponential backoff with full jitter, Retry-After / retry-after-ms, a gRPC-style retry budget).

The retry *loop* lives in lfr.runtime, because what is safe to retry depends on the baseline and the task state.

Symptoms (what the client can observe; not ground truth):
  refused   connection refused (service down)            reset     connection reset / closed, no content received
  timeout   connect / first-byte / idle timeout           partial   stream or body ended after content, no terminal event
  http429   429 (retry_after_s if given)                  loading   503 whose body says the model is loading
  http5xx   other 5xx (status kept)                       http4xx   other 4xx (not retried)
"""
from __future__ import annotations

import http.client
import json
import random
import socket
from dataclasses import dataclass, field
from urllib.parse import urlparse

SYMPTOMS = ("refused", "reset", "timeout", "partial", "http429", "loading", "http5xx", "http4xx")


class LLMError(Exception):
    def __init__(self, symptom: str, detail: str = "", status: int | None = None, retry_after_s: float | None = None,
                 partial_text: str = ""):
        super().__init__(f"{symptom}: {detail}")
        self.symptom, self.detail, self.status = symptom, detail, status
        self.retry_after_s, self.partial_text = retry_after_s, partial_text


@dataclass
class Completion:
    text: str
    finish_reason: str | None
    usage: dict = field(default_factory=dict)


@dataclass
class RetryPolicy:
    base_s: float = 0.02
    cap_s: float = 0.5
    max_attempts: int = 4               # attempts per logical request (first try included)
    honour_retry_after: bool = True
    max_retry_after_s: float = 5.0
    seed: int = 0

    def __post_init__(self):
        self._rng = random.Random(f"lfr-backoff|{self.seed}")

    def delay(self, retry_index: int, retry_after_s: float | None = None) -> float:
        """Full jitter (AWS Builders' Library): U(0, min(cap, base * 2**i)); never below a server Retry-After."""
        d = self._rng.uniform(0, min(self.cap_s, self.base_s * (2 ** retry_index)))
        if self.honour_retry_after and retry_after_s is not None:
            d = max(d, min(retry_after_s, self.max_retry_after_s))
        return round(d, 6)


class RetryBudget:
    """gRPC A6-style throttling: tokens start at max; failure -1, success +ratio; retries allowed while
    tokens > max/2. Shared by all requests of an agent (or a fleet) to bound retry amplification."""

    def __init__(self, max_tokens: float = 10.0, ratio: float = 0.1):
        self.max, self.ratio, self.tokens = max_tokens, ratio, max_tokens

    def on_failure(self):
        self.tokens = max(0.0, self.tokens - 1)

    def on_success(self):
        self.tokens = min(self.max, self.tokens + self.ratio)

    def allow(self) -> bool:
        return self.tokens > self.max / 2


class LLMClient:
    def __init__(self, url: str, model: str = "mock-primary", connect_timeout_s: float = 0.5,
                 read_timeout_s: float = 0.4, stream: bool = True):
        u = urlparse(url)
        self.host, self.port = u.hostname, u.port
        self.model, self.connect_timeout_s, self.read_timeout_s, self.stream = model, connect_timeout_s, read_timeout_s, stream

    def complete(self, messages, request_id: str | None = None, attempt: int = 1, extra: dict | None = None) -> Completion:
        body = {"model": self.model, "messages": messages, "stream": self.stream, **(extra or {})}
        headers = {"Content-Type": "application/json", "X-Attempt": str(attempt)}
        if request_id:
            headers["Idempotency-Key"] = request_id
        conn = http.client.HTTPConnection(self.host, self.port, timeout=self.connect_timeout_s)
        got, body_started = [], False
        try:
            try:
                conn.connect()
            except ConnectionRefusedError as e:
                raise LLMError("refused", str(e))
            except (socket.timeout, TimeoutError) as e:
                raise LLMError("timeout", f"connect: {e}")
            conn.sock.settimeout(self.read_timeout_s)
            conn.request("POST", "/v1/chat/completions", body=json.dumps(body), headers=headers)
            r = conn.getresponse()
            if r.status != 200:
                raw = r.read()
                try:
                    err = json.loads(raw).get("error", {})
                except ValueError:
                    err = {}
                msg = err.get("message", "") if isinstance(err, dict) else str(err)
                ra = r.getheader("retry-after-ms")
                ra_s = float(ra) / 1000 if ra else (float(r.getheader("Retry-After")) if r.getheader("Retry-After") else None)
                if r.status == 429:
                    raise LLMError("http429", msg, 429, ra_s)
                if r.status == 503 and "loading" in msg.lower():
                    raise LLMError("loading", msg, 503, ra_s)
                if r.status >= 500:
                    raise LLMError("http5xx", msg, r.status, ra_s)
                raise LLMError("http4xx", msg, r.status)
            if not self.stream:
                body_started = True                    # 200 headers received: output has started
                raw = r.read()
                try:
                    d = json.loads(raw)
                except ValueError:
                    raise LLMError("partial", "truncated body", partial_text="")
                ch = d["choices"][0]
                return Completion(ch["message"].get("content") or "", ch.get("finish_reason"), d.get("usage", {}))
            finish, usage, done = None, {}, False
            while True:
                line = r.fp.readline()
                if not line:
                    break
                line = line.strip()
                if not line.startswith(b"data: "):
                    continue
                payload = line[6:]
                if payload == b"[DONE]":
                    done = True
                    break
                ev = json.loads(payload)
                ch = ev["choices"][0]
                if ch.get("delta", {}).get("content"):
                    got.append(ch["delta"]["content"])
                if ch.get("finish_reason"):
                    finish = ch["finish_reason"]
                if ev.get("usage"):
                    usage = ev["usage"]
            if not done:
                raise LLMError("partial" if got else "reset", "stream ended without terminal event", partial_text="".join(got))
            return Completion("".join(got), finish, usage)
        except LLMError:
            raise
        except (socket.timeout, TimeoutError) as e:
            raise LLMError("partial" if (got or body_started) else "timeout", f"read: {e}", partial_text="".join(got))
        except (ConnectionResetError, BrokenPipeError, http.client.RemoteDisconnected, http.client.IncompleteRead,
                ConnectionAbortedError, OSError) as e:
            raise LLMError("partial" if (got or body_started) else "reset", f"{type(e).__name__}: {e}", partial_text="".join(got))
        finally:
            conn.close()
