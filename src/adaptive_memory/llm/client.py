"""OpenAI-compatible LM Studio client with request-level timing.

Timing semantics (all wall-clock, client side, time.perf_counter):
  * e2e_s   : request sent -> final SSE event ([DONE]) received.
  * ttft_s  : request sent -> first SSE delta carrying *any* generated text
              (content OR reasoning_content). Includes HTTP + prefill.
  * ttfc_s  : request sent -> first delta carrying visible `content`.
  * tpot_s  : (t_last_token - t_first_token) / (completion_tokens - 1), using the
              server-reported completion token count (not chunk count), because
              the server may pack several tokens into one SSE chunk.
Token counts come from the server's `usage` block (actual tokenizer counts).
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable

import httpx


class LLMError(RuntimeError):
    pass


@dataclass
class ChatResult:
    content: str
    reasoning_content: str
    finish_reason: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    reasoning_tokens: int | None
    e2e_s: float
    ttft_s: float | None = None
    ttfc_s: float | None = None
    tpot_s: float | None = None
    n_chunks: int | None = None
    streamed: bool = False
    raw_usage: dict | None = None
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class LMStudioClient:
    def __init__(self, base_url: str = "http://127.0.0.1:1234/v1",
                 rest_base_url: str | None = "http://127.0.0.1:1234/api/v0",
                 timeout_s: float = 600.0, transport: httpx.BaseTransport | None = None):
        self.base_url = base_url.rstrip("/")
        self.rest_base_url = rest_base_url.rstrip("/") if rest_base_url else None
        self._http = httpx.Client(timeout=timeout_s, transport=transport)

    def close(self) -> None:
        self._http.close()

    # ---------------- discovery ----------------
    def list_models(self) -> list[dict]:
        r = self._http.get(f"{self.base_url}/models")
        r.raise_for_status()
        return r.json()["data"]

    def model_details(self) -> list[dict]:
        """LM Studio native REST metadata (quantization, arch, loaded context). May be unavailable."""
        if not self.rest_base_url:
            return []
        try:
            r = self._http.get(f"{self.rest_base_url}/models")
            r.raise_for_status()
            return r.json()["data"]
        except (httpx.HTTPError, KeyError):
            return []

    # ---------------- generation ----------------
    @staticmethod
    def _body(model: str, messages: list[dict], **params: Any) -> dict:
        body = {"model": model, "messages": messages}
        body.update({k: v for k, v in params.items() if v is not None})
        return body

    def chat(self, model: str, messages: list[dict], **params: Any) -> ChatResult:
        body = self._body(model, messages, **params)
        t0 = time.perf_counter()
        try:
            r = self._http.post(f"{self.base_url}/chat/completions", json=body)
        except httpx.HTTPError as e:
            raise LLMError(f"transport error: {e!r}") from e
        e2e = time.perf_counter() - t0
        if r.status_code != 200:
            raise LLMError(f"HTTP {r.status_code}: {r.text[:500]}")
        j = r.json()
        try:
            ch = j["choices"][0]
            msg = ch["message"]
        except (KeyError, IndexError) as e:
            raise LLMError(f"malformed response: {str(j)[:300]}") from e
        u = j.get("usage") or {}
        return ChatResult(
            content=msg.get("content") or "",
            reasoning_content=msg.get("reasoning_content") or "",
            finish_reason=ch.get("finish_reason"),
            prompt_tokens=u.get("prompt_tokens"),
            completion_tokens=u.get("completion_tokens"),
            reasoning_tokens=(u.get("completion_tokens_details") or {}).get("reasoning_tokens"),
            e2e_s=e2e, streamed=False, raw_usage=u or None,
        )

    def chat_stream(self, model: str, messages: list[dict], record_chunks: bool = False, **params: Any) -> ChatResult:
        """record_chunks=True stores each content/reasoning chunk's arrival offset (s since send) in
        extra["chunk_t"]. Needed because the server may hold tokens back and flush them in a burst (P2-C §5),
        which biases (last-first)/(n-1) TPOT and first-chunk TTFT."""
        body = self._body(model, messages, **params)
        chunk_t: list[float] = []
        body["stream"] = True
        body["stream_options"] = {"include_usage": True}
        content, reasoning = [], []
        t_first = t_first_content = t_last = None
        finish = None
        usage: dict = {}
        n_chunks = 0
        t0 = time.perf_counter()
        try:
            with self._http.stream("POST", f"{self.base_url}/chat/completions", json=body) as r:
                if r.status_code != 200:
                    r.read()
                    raise LLMError(f"HTTP {r.status_code}: {r.text[:500]}")
                for line in r.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        break
                    now = time.perf_counter()
                    j = json.loads(payload)
                    if j.get("usage"):
                        usage = j["usage"]
                    for ch in j.get("choices", []):
                        d = ch.get("delta") or {}
                        c, rc = d.get("content") or "", d.get("reasoning_content") or ""
                        if c or rc:
                            n_chunks += 1
                            if record_chunks:
                                chunk_t.append(round(now - t0, 5))
                            t_first = t_first or now
                            t_last = now
                        if c:
                            t_first_content = t_first_content or now
                            content.append(c)
                        if rc:
                            reasoning.append(rc)
                        if ch.get("finish_reason"):
                            finish = ch["finish_reason"]
        except httpx.HTTPError as e:
            raise LLMError(f"transport error: {e!r}") from e
        e2e = time.perf_counter() - t0
        ct = usage.get("completion_tokens")
        tpot = None
        if t_first is not None and t_last is not None and ct and ct > 1:
            tpot = (t_last - t_first) / (ct - 1)
        return ChatResult(
            content="".join(content), reasoning_content="".join(reasoning), finish_reason=finish,
            prompt_tokens=usage.get("prompt_tokens"), completion_tokens=ct,
            reasoning_tokens=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
            e2e_s=e2e,
            ttft_s=(t_first - t0) if t_first else None,
            ttfc_s=(t_first_content - t0) if t_first_content else None,
            tpot_s=tpot, n_chunks=n_chunks, streamed=True, raw_usage=usage or None,
            extra={"chunk_t": chunk_t} if record_chunks else {},
        )

    # ---------------- embeddings ----------------
    def embed(self, model: str, texts: Iterable[str]) -> list[list[float]]:
        texts = list(texts)
        try:
            r = self._http.post(f"{self.base_url}/embeddings", json={"model": model, "input": texts})
        except httpx.HTTPError as e:
            raise LLMError(f"transport error: {e!r}") from e
        if r.status_code != 200:
            raise LLMError(f"HTTP {r.status_code}: {r.text[:500]}")
        data = sorted(r.json()["data"], key=lambda d: d["index"])
        if len(data) != len(texts):
            raise LLMError(f"embedding count mismatch {len(data)} != {len(texts)}")
        return [d["embedding"] for d in data]
