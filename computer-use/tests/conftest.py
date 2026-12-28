import json
import os
from dataclasses import replace

import pytest
import pytest_asyncio

from computer_use.agent.mcp_client import McpSession
from computer_use.config import Config
from computer_use.fixtures.site_server import FixtureSite
from computer_use.server import build_server

# Hostnames mapped to the local fixture server inside the isolated Chrome only
# (--host-resolver-rules), so "public site" policy is exercised fully offline.
PUBLIC_HOST = "shop.example.com"


def pytest_collection_modifyitems(config, items):
    gates = {"llm": "CU_RUN_LLM", "desktop": "CU_RUN_DESKTOP", "live": "CU_RUN_LIVE"}
    for item in items:
        for mark, env in gates.items():
            if mark in item.keywords and os.environ.get(env) != "1":
                item.add_marker(pytest.mark.skip(reason=f"opt-in: set {env}=1"))


@pytest.fixture(scope="session")
def site():
    with FixtureSite() as s:
        yield s


def make_cfg(site=None, **kw) -> Config:
    cfg = Config()
    args = []
    if site is not None:
        args.append(f"--host-resolver-rules=MAP {PUBLIC_HOST} 127.0.0.1")
    return replace(cfg, headless=True, chrome_args=tuple(args), screenshot_dir=None, action_log=None, **kw)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def server(site):
    srv, browser = build_server(make_cfg(site, nav_timeout_s=4.0, action_timeout_s=2.0))
    async with McpSession.in_process(srv) as sess:
        yield sess, browser
        await sess.call("browser_close", {})


def public_url(site, path: str) -> str:
    return f"http://{PUBLIC_HOST}:{site.port}{path}"


def dumps(x) -> str:
    return json.dumps(x, default=str)[:400]
