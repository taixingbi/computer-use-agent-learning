"""LLM calls with structured output, validation, retry and safe fallback."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Protocol

from pydantic import BaseModel, ValidationError

from ..llm.client import LLMError
from .schemas import Answer, Decision, FactExtraction, json_schema_for

EXTRACT_SYSTEM = """You extract durable personal facts about the USER from a conversation, for a long-term memory.
Rules:
- Only facts about the user or their life (preferences, relationships, plans, possessions, work, health, schedule).
- Do NOT extract general world knowledge, questions, or anything the assistant says unless the user confirms it.
- Write each fact as a short standalone sentence in third person, e.g. "User's cat is named Miso".
- Keep names, numbers and places exactly as stated. One fact per item; split compound statements.
- If the user changes a previous fact, extract the NEW fact as stated (e.g. "User now works at X").
- If the user explicitly asks to forget / delete / stop remembering something, output an item with
  kind="forget_request" whose text describes what must be forgotten (e.g. "User's home address").
- event_time: if the fact refers to a specific date or time, resolve it to ISO format (YYYY-MM-DD) using the
  conversation date; otherwise null.
- If there is nothing worth remembering, return {"facts": []}."""

DECIDE_SYSTEM = """You maintain a user's long-term memory. Given ONE new fact and a numbered list of existing
memories, choose exactly one operation:
- ADD: the fact is new information not covered by any existing memory. Set text to the fact; target null.
- UPDATE: the fact changes, corrects or refines an existing memory about the SAME attribute (e.g. new job,
  new city, changed preference). Set target to that memory's number and text to the full updated memory
  (the current truth only, do not keep the outdated value).
- DELETE: the fact is a forget request for an existing memory, or states that an existing memory is no
  longer true without giving a replacement. Set target to that memory's number; text null.
- NOOP: the fact is already captured by an existing memory (same meaning), or is not worth storing.
Only use target numbers that appear in the list. Respond with JSON only."""

ANSWER_SYSTEM = """You are a personal assistant answering the user's question using ONLY the memories provided.
Memories are current facts about the user, with the date they were recorded.
If the memories do not contain the information needed, answer exactly: "I don't know."
Do not guess. Keep the answer short."""


class JSONLLM(Protocol):
    def complete_json(self, messages: list[dict], name: str, schema: dict) -> str: ...


class LMStudioJSONLLM:
    def __init__(self, client, model: str, temperature=0.0, seed=1234, reasoning_effort="none", max_tokens=512):
        self.client, self.model = client, model
        self.params = dict(temperature=temperature, seed=seed, reasoning_effort=reasoning_effort, max_tokens=max_tokens)
        self.calls: list[dict] = []

    def complete_json(self, messages, name, schema):
        rf = {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}}
        r = self.client.chat(self.model, messages, response_format=rf, **self.params)
        self.calls.append({"name": name, "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens,
                           "e2e_s": r.e2e_s, "finish_reason": r.finish_reason})
        if r.finish_reason == "length":
            raise LLMError("output truncated (finish_reason=length)")
        return r.content


@dataclass
class CallOutcome:
    ok: bool
    value: BaseModel | None
    attempts: int
    errors: list[str] = field(default_factory=list)
    latency_s: float = 0.0


def call_structured(llm: JSONLLM, messages: list[dict], model: type[BaseModel], retries: int = 1,
                    extra_validate=None) -> CallOutcome:
    """Ask for JSON, validate with Pydantic (+ optional semantic check). Retry with error feedback."""
    errors: list[str] = []
    msgs = list(messages)
    t0 = time.perf_counter()
    for attempt in range(1, retries + 2):
        try:
            raw = llm.complete_json(msgs, model.__name__, json_schema_for(model))
        except LLMError as e:
            errors.append(f"llm_error: {e}")
            continue
        try:
            val = model.model_validate(json.loads(raw))
            if extra_validate:
                extra_validate(val)
            return CallOutcome(True, val, attempt, errors, time.perf_counter() - t0)
        except (json.JSONDecodeError, ValidationError, ValueError) as e:
            err = f"invalid_output: {type(e).__name__}: {str(e)[:300]}"
            errors.append(err)
            msgs = list(messages) + [{"role": "assistant", "content": str(raw)[:2000]},
                                     {"role": "user", "content": f"Your output was invalid ({err}). "
                                                                 f"Return corrected JSON only."}]
    return CallOutcome(False, None, retries + 1, errors, time.perf_counter() - t0)


__all__ = ["EXTRACT_SYSTEM", "DECIDE_SYSTEM", "ANSWER_SYSTEM", "LMStudioJSONLLM", "call_structured",
           "CallOutcome", "FactExtraction", "Decision", "Answer"]
