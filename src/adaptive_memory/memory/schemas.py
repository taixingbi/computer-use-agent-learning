"""Structured LLM output schemas (JSON Schema sent to the server + Pydantic validation)."""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class OpType(str, Enum):
    ADD = "ADD"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    NOOP = "NOOP"


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=3, max_length=400)
    kind: Literal["fact", "forget_request"] = "fact"
    event_time: str | None = Field(default=None, max_length=64,
                                   description="ISO date/time the fact refers to, if stated or resolvable")


class FactExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    facts: list[Fact] = Field(default_factory=list, max_length=20)


class Decision(BaseModel):
    """One memory operation for one candidate fact. target is an index into the candidate list."""
    model_config = ConfigDict(extra="forbid")
    event: OpType
    target: int | None = None
    text: str | None = Field(default=None, max_length=400)
    reason: str = Field(default="", max_length=400)

    @model_validator(mode="after")
    def _check(self):
        if self.event in (OpType.ADD, OpType.UPDATE) and not (self.text and self.text.strip()):
            raise ValueError(f"{self.event.value} requires non-empty text")
        if self.event in (OpType.UPDATE, OpType.DELETE) and self.target is None:
            raise ValueError(f"{self.event.value} requires a target index")
        return self


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str = Field(max_length=1000)
    used_memory_indices: list[int] = Field(default_factory=list)


def json_schema_for(model: type[BaseModel]) -> dict:
    """Server-side schema (LM Studio response_format=json_schema). Pydantic re-validates client-side."""
    if model is FactExtraction:
        return {"type": "object", "additionalProperties": False, "required": ["facts"], "properties": {
            "facts": {"type": "array", "maxItems": 20, "items": {
                "type": "object", "additionalProperties": False, "required": ["text", "kind", "event_time"],
                "properties": {"text": {"type": "string"},
                               "kind": {"type": "string", "enum": ["fact", "forget_request"]},
                               "event_time": {"type": ["string", "null"]}}}}}}
    if model is Decision:
        return {"type": "object", "additionalProperties": False, "required": ["event", "target", "text", "reason"],
                "properties": {"event": {"type": "string", "enum": [o.value for o in OpType]},
                               "target": {"type": ["integer", "null"]},
                               "text": {"type": ["string", "null"]},
                               "reason": {"type": "string"}}}
    if model is Answer:
        return {"type": "object", "additionalProperties": False, "required": ["answer", "used_memory_indices"],
                "properties": {"answer": {"type": "string"},
                               "used_memory_indices": {"type": "array", "items": {"type": "integer"}}}}
    server = getattr(model, "SERVER_SCHEMA", None)  # P2 models declare their server-side schema
    if server is not None:
        return server
    raise KeyError(model)
