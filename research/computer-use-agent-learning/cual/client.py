"""LM Studio client for this study: the archived client plus the reasoning text.

gemma-4-e4b puts its reasoning in `reasoning_content` even with reasoning_effort "none", next to an empty `content`. It is what Gemma writes
where Qwen writes ordinary text, so it is kept as the reply's text: the model sees it in later turns and traces show it.
"""

import os

from mafr.llm import LLM as Base, MODEL  # noqa: F401


THINK = os.environ.get("CUAL_THINK") == "1"       # arm THINK: Gemma's own reasoning mode on, longer replies


class LLM(Base):
    def _post(self, body):
        if THINK:
            body = {**body, "max_tokens": 2500}
            body.pop("reasoning_effort", None)
        d = super()._post(body)
        m = d["choices"][0]["message"]
        r = (m.get("reasoning_content") or "").strip()
        if r:
            m["content"] = (r + "\n\n" + (m.get("content") or "")).strip()
        return d
