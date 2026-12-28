"""Runtime configuration for the Computer-Use MCP server.

Everything is read from environment variables, each with a safe default, so the
server can be started by any MCP host over stdio without a config file.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field


def _env_list(name: str, default: str) -> tuple[str, ...]:
    raw = os.environ.get(name, default)
    return tuple(x.strip().lower() for x in raw.split(",") if x.strip())


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Config:
    # Public hosts the agent may open without approval (non-sensitive, read-only use).
    # Subdomains are included. Localhost / 127.0.0.1 is always allowed.
    allowed_domains: tuple[str, ...] = field(
        default_factory=lambda: _env_list(
            "CU_ALLOWED_DOMAINS",
            "example.com,example.org,example.net,wikipedia.org,iana.org,duckduckgo.com",
        )
    )
    # If true, any public http(s) host not on the denylist is allowed (still read-only).
    allow_any_public: bool = field(default_factory=lambda: _env_bool("CU_ALLOW_ANY_PUBLIC", False))
    headless: bool = field(default_factory=lambda: _env_bool("CU_HEADLESS", True))
    # Chrome channel; "chrome" uses the installed Google Chrome binary (never its profile).
    channel: str = field(default_factory=lambda: os.environ.get("CU_CHROME_CHANNEL", "chrome"))
    nav_timeout_s: float = field(default_factory=lambda: _env_float("CU_NAV_TIMEOUT_S", 15.0))
    action_timeout_s: float = field(default_factory=lambda: _env_float("CU_ACTION_TIMEOUT_S", 5.0))
    max_page_chars: int = field(default_factory=lambda: int(_env_float("CU_MAX_PAGE_CHARS", 8000)))
    max_elements: int = field(default_factory=lambda: int(_env_float("CU_MAX_ELEMENTS", 60)))
    # Apps computer_focus_window may activate. Anything else is refused.
    focus_allowlist: tuple[str, ...] = field(
        default_factory=lambda: _env_list(
            "CU_FOCUS_ALLOWLIST", "google chrome,google chrome for testing,chromium,finder,textedit"
        )
    )
    # Where screenshots are written (never committed). None -> only returned inline.
    screenshot_dir: str | None = field(default_factory=lambda: os.environ.get("CU_SCREENSHOT_DIR"))
    # Extra Chrome flags. Tests use --host-resolver-rules to serve "public" hostnames
    # from the local fixture server, so public-site policy is tested offline.
    chrome_args: tuple[str, ...] = field(
        default_factory=lambda: tuple(json.loads(os.environ.get("CU_CHROME_ARGS") or "[]"))  # JSON list
    )
    action_log: str | None = field(default_factory=lambda: os.environ.get("CU_ACTION_LOG"))


def load() -> Config:
    return Config()
