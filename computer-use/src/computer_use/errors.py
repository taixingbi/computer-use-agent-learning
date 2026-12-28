"""Error taxonomy shared by the server, the MCP client and the agent loop.

Every tool failure is reported as a structured ``ToolError`` with a ``kind`` from
``ErrorKind``. The agent loop decides on retry / re-observe / abort from the kind
alone, never from free-text matching on webpage content.
"""

from __future__ import annotations

from enum import Enum

from mcp.server.mcpserver.exceptions import ToolError as _MCPToolError


class ErrorKind(str, Enum):
    BROWSER_NOT_RUNNING = "browser_not_running"
    BROWSER_CRASHED = "browser_crashed"
    NAVIGATION_TIMEOUT = "navigation_timeout"
    NAVIGATION_FAILED = "navigation_failed"
    ELEMENT_NOT_FOUND = "element_not_found"
    STALE_ELEMENT = "stale_element"
    ELEMENT_NOT_INTERACTABLE = "element_not_interactable"
    ACTION_TIMEOUT = "action_timeout"
    POLICY_DENIED = "policy_denied"
    APPROVAL_REQUIRED = "approval_required"
    PERMISSION_REQUIRED = "permission_required"  # macOS TCC permission missing
    INVALID_ARGUMENTS = "invalid_arguments"
    UNSUPPORTED = "unsupported"
    MCP_CONNECTION = "mcp_connection"
    INTERNAL = "internal"


# Kinds where re-issuing the same *idempotent* call can plausibly succeed.
TRANSIENT = frozenset(
    {
        ErrorKind.NAVIGATION_TIMEOUT,
        ErrorKind.ACTION_TIMEOUT,
        ErrorKind.BROWSER_CRASHED,
        ErrorKind.BROWSER_NOT_RUNNING,
        ErrorKind.MCP_CONNECTION,
    }
)
# Kinds where the agent should re-read page state before trying again.
NEEDS_REOBSERVE = frozenset(
    {ErrorKind.STALE_ELEMENT, ErrorKind.ELEMENT_NOT_FOUND, ErrorKind.ELEMENT_NOT_INTERACTABLE}
)
# Kinds that must never be retried automatically.
TERMINAL = frozenset(
    {
        ErrorKind.POLICY_DENIED,
        ErrorKind.APPROVAL_REQUIRED,
        ErrorKind.PERMISSION_REQUIRED,
        ErrorKind.UNSUPPORTED,
    }
)


class ToolError(_MCPToolError):
    """Subclasses the SDK's ToolError so the message reaches the client (other
    exceptions are reported to the client without their text)."""

    def __init__(self, kind: ErrorKind, message: str, *, hint: str | None = None):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.hint = hint

    def to_dict(self) -> dict:
        d = {"kind": self.kind.value, "message": self.message}
        if self.hint:
            d["hint"] = self.hint
        return d

    def __str__(self) -> str:  # MCP returns str(exc) as the error text
        h = f" Hint: {self.hint}" if self.hint else ""
        return f"[{self.kind.value}] {self.message}{h}"


def parse_error_text(text: str) -> ErrorKind:
    """Recover the ErrorKind from an MCP error message produced by ``ToolError``."""
    t = (text or "").strip()
    for part in (t, t.split("Error executing tool", 1)[-1]):
        i = part.find("[")
        j = part.find("]", i + 1)
        if i != -1 and j != -1:
            try:
                return ErrorKind(part[i + 1 : j])
            except ValueError:
                pass
    low = t.lower()
    if "validation error" in low or "input should" in low or "field required" in low:
        return ErrorKind.INVALID_ARGUMENTS
    return ErrorKind.INTERNAL
