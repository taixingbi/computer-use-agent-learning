"""D50 condition B: failed action history removal plus a worked example. Every condition is logged the same way. CONTEXT=clean changes the request as below;
CONTEXT=example adds only the text, CONTEXT=original nothing.
A step is left out of the request, with the screen before it, if its reply announced a scroll, drag or multi-click that it did not send AND nothing but a
pointer movement was sent. A step that did run something else (a click, a key) stays. Nothing is added to the history and nothing is rewritten.
The agent's own record, the runner's traj.jsonl and the log of this module keep every step. The newest screen is always in the request.
No command line; alias_run.py installs it."""
import hashlib, json, re
from context_replay import ADD
from mismatch import check

SIGN = "\n\nFor the scroll action, positive pixels scroll up and negative pixels scroll down."     # the official description is only "Scroll amount."
TEXT = ADD["E"] + SIGN


def removable(replies):
    """Steps to leave out. replies: {step: reply}"""
    bad = lambda v: any(not ok for k, _, ok in check(v) if k != "type") and "<function=bash>" not in v and set(re.findall(r"<parameter=action>\s*(\w+)", v)) <= {"mouse_move"}
    return [k for k, v in replies.items() if bad(v)]


def short(messages):
    """The request without pictures: each image as a hash."""
    part = lambda p: {"image": hashlib.sha256(p["image_url"]["url"].encode()).hexdigest()[:12]} if p.get("type") == "image_url" else {"text": p.get("text", "")}
    return [{"role": m["role"], "content": [part(p) for p in m["content"]] if isinstance(m["content"], list) else m["content"]} for m in messages]


def install(inner_class, log, mode):
    """mode: original | example (text only) | clean (text and removal)"""
    clean = mode == "clean"; predict, call = inner_class.predict, inner_class.call_llm
    LISTS = ("responses", "reasonings", "actions", "screenshots")

    def new_predict(self, instruction, obs):
        full = {n: list(getattr(self, n)) for n in LISTS}; fold = self.folded_prefix_k; n = len(full["responses"])
        drop = removable({k + 1: v for k, v in enumerate(full["responses"])}); use = drop if clean else []
        if use:
            for name in LISTS: setattr(self, name, [v for k, v in enumerate(full[name]) if k + 1 not in use])
            self.folded_prefix_k = 0
            for k in range(1, len(self.screenshots) + 1): self._update_folding_state(k)
        out = predict(self, instruction, obs)
        if use:
            for name in LISTS: setattr(self, name, full[name] + getattr(self, name)[-1:])
            self.folded_prefix_k = fold; self._update_folding_state(len(self.screenshots))
        row = {"step": n + 1, "condition": mode, "failed_steps": drop, "left_out": use, "request": self._sent, "reply": out[0], "parsed": out[1], "reasoning": self.reasonings[-1]}
        with open(log, "a") as f: f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return out

    def new_call(self, payload, model):
        if mode != "original": payload["messages"][0]["content"][0]["text"] += TEXT
        self._sent = short(payload["messages"]); return call(self, payload, model)
    inner_class.predict, inner_class.call_llm = new_predict, new_call
