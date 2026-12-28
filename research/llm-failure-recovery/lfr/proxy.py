"""Fault-injecting loopback proxy for tier L (R1_PROTOCOL.md section 3): the same fault layer as the mock endpoint,
in front of any OpenAI-compatible server. Forwards non-streaming upstream and re-streams the result, so fault
*semantics* match the mock exactly; upstream token timing is not preserved (stated limitation).

Tier L is NOT authorized. This module is tested only against the mock endpoint as upstream. It must never be pointed
at the everyday LM Studio instance; a separately launched server on its own port is required (protocol section 3).

usage: python proxy.py --upstream http://127.0.0.1:PORT --faults faults.json --logdir DIR --port-file FILE
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lfr.mock_llm import MockLLMServer, UpstreamBackend  # noqa: E402


def make_proxy(upstream: str, faults: list, logdir: str, chunk_chars: int = 8) -> MockLLMServer:
    cfg = {"plan": [], "faults": faults, "logdir": logdir, "chunk_chars": chunk_chars, "profile": {}}
    return MockLLMServer(cfg, backend=UpstreamBackend(upstream))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--upstream", required=True)
    ap.add_argument("--faults", required=True)
    ap.add_argument("--logdir", required=True)
    ap.add_argument("--port-file", required=True)
    a = ap.parse_args()
    if not a.upstream.startswith(("http://127.0.0.1:", "http://localhost:")):
        sys.exit("refusing: upstream must be a loopback server")
    srv = make_proxy(a.upstream, json.load(open(a.faults)), a.logdir).start()
    open(a.port_file, "w").write(str(srv.httpd.server_address[1]))
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
