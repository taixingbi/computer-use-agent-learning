"""MCP client wrapper used by the agent loop.

* ``McpSession.stdio()`` spawns the server as a subprocess over stdio (the
  production path: separate process, no network port).
* ``McpSession.in_process(srv)`` talks to an in-memory server (fast tests).

Every call returns an ``Observation``; transport failures become
``ErrorKind.MCP_CONNECTION`` observations instead of exceptions, and the session can
``reconnect()`` (respawn the server) when the transport is gone.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any

from mcp import Client, StdioServerParameters

from ..errors import ErrorKind, parse_error_text


@dataclass
class Observation:
    tool: str
    args: dict
    ok: bool
    data: dict | None = None
    error_kind: ErrorKind | None = None
    error: str | None = None
    elapsed_ms: float = 0.0
    images: int = 0
    meta: dict = field(default_factory=dict)


def stdio_params(env_overrides: dict | None = None) -> StdioServerParameters:
    src = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    env = {k: v for k, v in os.environ.items() if k.startswith(("CU_", "PATH", "HOME", "LANG", "TMPDIR", "PLAYWRIGHT"))}
    env["PYTHONPATH"] = src + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else "")
    env.update(env_overrides or {})
    return StdioServerParameters(command=sys.executable, args=["-m", "computer_use.server"], env=env)


class McpSession:
    def __init__(self, target_factory, default_timeout_s: float = 45.0):
        self._factory = target_factory
        self._stack: AsyncExitStack | None = None
        self.client: Client | None = None
        self.tools: list = []
        self.default_timeout_s = default_timeout_s
        self.connects = 0
        self.connect_ms: list[float] = []

    @classmethod
    def stdio(cls, env_overrides: dict | None = None, **kw) -> "McpSession":
        return cls(lambda: stdio_params(env_overrides), **kw)

    @classmethod
    def in_process(cls, srv, **kw) -> "McpSession":
        return cls(lambda: srv, **kw)

    async def connect(self) -> None:
        t0 = time.perf_counter()
        self._stack = AsyncExitStack()
        try:
            self.client = await self._stack.enter_async_context(Client(self._factory()))
            self.tools = (await self.client.list_tools()).tools
        except BaseException:
            await self._safe_close()
            raise
        self.connects += 1
        self.connect_ms.append(round((time.perf_counter() - t0) * 1000, 1))

    async def _safe_close(self) -> None:
        if self._stack is not None:
            try:
                await asyncio.wait_for(self._stack.aclose(), 15)
            except BaseException:
                pass
        self._stack = None
        self.client = None

    async def close(self) -> None:
        await self._safe_close()

    async def reconnect(self) -> bool:
        await self._safe_close()
        try:
            await self.connect()
            return True
        except Exception:
            return False

    async def __aenter__(self):
        await self.connect()
        return self

    async def __aexit__(self, *a):
        await self.close()

    def tool_specs(self) -> list[dict]:
        return [{"name": t.name, "description": t.description or "", "input_schema": t.input_schema} for t in self.tools]

    async def call(self, name: str, args: dict | None = None, timeout_s: float | None = None) -> Observation:
        args = dict(args or {})
        t0 = time.perf_counter()
        if self.client is None:
            return Observation(name, args, False, error_kind=ErrorKind.MCP_CONNECTION, error="Not connected to the MCP server.")
        try:
            r = await asyncio.wait_for(
                self.client.call_tool(name, args, read_timeout_seconds=timeout_s or self.default_timeout_s),
                (timeout_s or self.default_timeout_s) + 5,
            )
        except asyncio.TimeoutError:
            return Observation(name, args, False, error_kind=ErrorKind.ACTION_TIMEOUT,
                               error=f"No reply from the MCP server within {timeout_s or self.default_timeout_s:.0f}s.",
                               elapsed_ms=(time.perf_counter() - t0) * 1000)
        except Exception as e:  # transport closed, server died, protocol error
            return Observation(name, args, False, error_kind=ErrorKind.MCP_CONNECTION,
                               error=f"MCP transport error: {e.__class__.__name__}: {str(e)[:200]}",
                               elapsed_ms=(time.perf_counter() - t0) * 1000)
        dt = (time.perf_counter() - t0) * 1000
        images = sum(1 for c in r.content if getattr(c, "type", "") == "image")
        if r.is_error:
            text = " ".join(getattr(c, "text", "") for c in r.content)
            return Observation(name, args, False, error_kind=parse_error_text(text), error=_strip(text), elapsed_ms=dt, images=images)
        return Observation(name, args, True, data=r.structured_content or {}, elapsed_ms=dt, images=images)


def _strip(text: str) -> str:
    return text.replace("Error executing tool ", "", 1).strip()[:600]


def tool_names(specs: list[dict]) -> set[str]:
    return {s["name"] for s in specs}


def find_spec(specs: list[dict], name: str) -> dict[str, Any] | None:
    return next((s for s in specs if s["name"] == name), None)
