"""LM Studio client for this study: the archived client plus the reasoning text.

gemma-4-e4b puts its reasoning in `reasoning_content` even with reasoning_effort "none", next to an empty `content`. It is what Gemma writes
where Qwen writes ordinary text, so it is kept as the reply's text: the model sees it in later turns and traces show it.
"""

from mafr.llm import LLM as Base, MODEL  # noqa: F401


class LLM(Base):
    def _post(self, body):
        d = super()._post(body)
        m = d["choices"][0]["message"]
        r = (m.get("reasoning_content") or "").strip()
        if r:
            m["content"] = (r + "\n\n" + (m.get("content") or "")).strip()
        return d
