import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from adaptive_memory.llm.client import LLMError  # noqa: E402
from adaptive_memory.memory.embedder import HashEmbedder  # noqa: E402
from adaptive_memory.memory.pipeline import MemoryManager  # noqa: E402
from adaptive_memory.memory.store import SQLiteStore  # noqa: E402
from adaptive_memory.memory.vector import LanceIndex  # noqa: E402

CFG = {"recent_messages_m": 10, "candidate_top_s": 5, "duplicate_cosine_threshold": None,
       "conflict_cosine_threshold": 0.75, "llm_retries": 1, "context_top_k": 8, "context_token_budget": 1024,
       "delete_mode": "tombstone"}


class ScriptedLLM:
    """Returns queued responses in order. A queued Exception instance is raised instead."""
    def __init__(self, responses=None):
        self.queue = list(responses or [])
        self.calls = []

    def push(self, *rs):
        self.queue.extend(rs)

    def complete_json(self, messages, name, schema):
        self.calls.append({"name": name, "messages": messages})
        if not self.queue:
            raise AssertionError(f"unexpected LLM call ({name})")
        r = self.queue.pop(0)
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, str) else json.dumps(r)


def facts(*items):
    return {"facts": [dict(text=t, kind=k, event_time=e) for t, k, e in
                      [(i if isinstance(i, tuple) else (i, "fact", None)) for i in items]]}


def decision(event, target=None, text=None, reason="test"):
    return {"event": event, "target": target, "text": text, "reason": reason}


@pytest.fixture
def make_mm(tmp_path):
    def _make(cfg_over=None, path=None):
        p = Path(path or tmp_path)
        llm = ScriptedLLM()
        mm = MemoryManager(SQLiteStore(p / "meta.sqlite"), LanceIndex(p / "lance", 64), HashEmbedder(64), llm,
                           {**CFG, **(cfg_over or {})})
        return mm, llm
    return _make


__all__ = ["ScriptedLLM", "facts", "decision", "LLMError"]
