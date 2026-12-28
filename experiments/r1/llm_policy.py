"""Paper B R1: Qwen3-VL-8B (MLX, 4-bit) as the agent's policy. Runs in the LM Studio engine Python (MLX 0.32.5,
mlx-vlm 0.8.3). Greedy decoding; one JSON tool call per assistant turn.

Token bookkeeping (what makes recompute token-identical to the uninterrupted context):
  context = P0 + sum over completed steps of [G_i + SEG(result_i)]
  P0      = system + user + '<|im_start|>assistant\\n'
  G_i     = the generated ids of turn i (excluding the terminating <|im_end|>), stored in the transcript and journal
  SEG(r)  = '<|im_end|>\\n<|im_start|>user\\nRESULT: {json}<|im_end|>\\n<|im_start|>assistant\\n', tokenised alone
Invariant between turns: the KV cache holds context[:-1]; the last token is fed by next_action() to get logits.

Memory (Paper A guards, unchanged): mx.set_cache_limit(512 MiB) before load; a 4 Hz guard thread hard-stops the
attempt (exit 76) at headroom < 4096 MiB, swap growth >= 64 MiB, pressure >= 2 for > 5 s, or thermal state >= 3.
Experimental memory-pressure interruption (scenario f, recovery-induced re-fault): around each recovery operation
(recompute or restore) the projected low point  headroom_before - (mx peak - mx active_before)  is compared with the
interruption threshold --interrupt-mb (far above the 4096 MiB guard); below it -> event 'refault', exit 75.
This measures MLX's allocator peak, which includes the KV cache and prefill transients, not KV physical pages alone.
"""
from __future__ import annotations

import json
import os
import random
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(EXP, "p4d6")); sys.path.insert(0, os.path.join(EXP, "p4d2"))

MiB = 1 << 20
GUARD_HEADROOM_MB = 4096.0
GUARD_SWAP_GROWTH_MB = 64.0
GUARD_PRESSURE_S = 5.0
PREFILL_CHUNK = 2048
MAX_NEW = 96
SYSTEM = ("You are a careful tool-using agent operating on an external system. Tools:\n"
          "outbox_send(to, body); kv_set(key, value); kv_incr(key, delta); kv_get(key); "
          "fs_write(path, content); fs_append(path, line); fs_read(path).\n"
          "Reply with exactly one JSON object per turn and nothing else: {\"tool\": NAME, \"args\": {...}} to call one "
          "tool, or {\"final\": \"done\"} when every requested action has been completed. After each call you receive "
          "RESULT: followed by the tool's reply. Do each requested action exactly once.")
PAD_WORDS = ["archive", "budget", "channel", "digest", "estimate", "forecast", "gateway", "harvest", "inventory",
             "journal", "kernel", "ledger", "milestone", "notice", "outline", "partner", "quota", "roster"]


def pad_text(n_words, seed):
    """Synthetic background document (no personal data) to give the agent a long context (scenario f)."""
    r = random.Random(seed)
    lines, w = [], 0
    while w < n_words:
        s = " ".join(r.choice(PAD_WORDS) for _ in range(12))
        lines.append(f"Record {len(lines) + 1}: {s}."); w += 13
    return "Background reference (not needed for the task):\n" + "\n".join(lines) + "\n\n"


class LLMPolicy:
    def __init__(self, task, a):
        import mlx.core as mx
        import env6
        import sensors
        self.mx, self.S = mx, sensors
        mx.set_cache_limit(512 * MiB)
        env6.add_make_cache()
        from mlx_vlm import load
        t0 = time.perf_counter()
        model, proc = load(env6.MODEL_DIR)
        self.lm = model.language_model
        self.tok = getattr(proc, "tokenizer", proc)
        self.load_s = time.perf_counter() - t0
        self.im_end = self.tok.convert_tokens_to_ids("<|im_end|>")
        self.stop_ids = {self.im_end, self.tok.convert_tokens_to_ids("<|endoftext|>")}
        self.interrupt_mb = float(getattr(a, "interrupt_mb", 0.0) or 0.0)
        user = pad_text(task.get("context_pad_words", 0), task["seed"]) + task["instruction"]
        self.p0 = self.enc(f"<|im_start|>system\n{SYSTEM}<|im_end|>\n<|im_start|>user\n{user}<|im_end|>\n"
                           f"<|im_start|>assistant\n")
        self.cache = None
        self.tokens = list(self.p0)
        self.last_ids = None
        self.st = {"load_s": self.load_s, "p0_tokens": len(self.p0), "prefill_tokens": 0, "prefill_s": 0.0,
                   "decode_tokens": 0, "decode_s": 0.0, "turn_texts": [], "ops": [], "min_headroom_mb": None,
                   "guard": None, "max_pressure": None, "pressure_ge2_samples": 0, "max_swap_growth_mb": 0.0}
        self.step = 0

    # ------------------------------------------------ helpers
    def enc(self, s):
        return list(self.tok.encode(s, add_special_tokens=False))

    def seg(self, result):
        return self.enc("<|im_end|>\n<|im_start|>user\nRESULT: " + json.dumps(result, sort_keys=True)
                        + "<|im_end|>\n<|im_start|>assistant\n")

    def fresh_cache(self):
        return self.lm.make_cache()

    def cache_len(self):
        return 0 if self.cache is None else int(self.cache[0].offset)

    def _forward(self, ids, agent=None, hook=True, step=None):
        """Feed ids into the cache in PREFILL_CHUNK pieces; returns the last logits."""
        mx = self.mx
        out = None; t0 = time.perf_counter()
        for i in range(0, len(ids), PREFILL_CHUNK):
            out = self.call_lm(ids[i:i + PREFILL_CHUNK])
            out = getattr(out, "logits", out)
            mx.eval(out)
            if hook and agent is not None and i == 0:
                agent.hook("mid_prefill", agent.n_done() if step is None else step)
        self.st["prefill_tokens"] += len(ids); self.st["prefill_s"] += time.perf_counter() - t0
        return out

    def call_lm(self, ids):
        """Explicit text positions (offset + arange, the 3 M-RoPE rows identical; rope deltas are 0 for text).
        Without them, mlx_vlm's Qwen3-VL wrapper recomputes positions from 0 when its in-memory rope state is empty,
        which is the case after a cross-process KV restore (found in the R1 development check)."""
        mx = self.mx
        o = self.cache_len(); L = len(ids)
        pos = mx.broadcast_to(mx.arange(o, o + L).reshape(1, 1, L), (3, 1, L))
        return self.lm(mx.array([ids]), cache=self.cache, position_ids=pos)

    def sync(self, agent=None, step=None):
        """Bring the cache to context[:-1]. step = the step whose decision this prefill precedes (fault hook)."""
        if self.cache is None:
            self.cache = self.fresh_cache()
        todo = self.tokens[self.cache_len():-1]
        if todo:
            self._forward(todo, agent, step=step)

    # ------------------------------------------------ memory: real re-fault check around recovery operations
    def mem_before_op(self):
        mx = self.mx
        mx.reset_peak_memory()
        s = self.S.sample(mx)
        self._op0 = {"headroom_mb": s["headroom_mb"], "active_mb": mx.get_active_memory() / MiB}

    def check_refault(self, op, agent):
        mx = self.mx
        peak = mx.get_peak_memory() / MiB
        transient = peak - self._op0["active_mb"]
        low = self._op0["headroom_mb"] - transient
        rec = {"op": op, "headroom_before_mb": self._op0["headroom_mb"], "peak_rise_mb": transient,
               "projected_low_mb": low, "interrupt_mb": self.interrupt_mb}
        self.st["ops"].append(rec)
        agent.ev("mem_op", **rec)
        if agent.in_recovery and self.interrupt_mb and low < self.interrupt_mb:
            agent.ev("refault", simulated=False, **rec)
            agent.write_rec("pressure_stop"); os._exit(75)

    # ------------------------------------------------ the policy interface used by agent.py
    def context_for(self, transcript):
        t = list(self.p0)
        for m in transcript:
            if "result" in m:
                t += list(m.get("ids") or []) + self.seg(m["result"])
        return t

    def recompute(self, transcript, agent):
        self.mem_before_op()
        self.cache = self.fresh_cache()
        self.tokens = self.context_for(transcript)
        t0 = time.perf_counter()
        self.sync(agent)
        agent.ev("recompute", steps=sum(1 for m in transcript if "result" in m), tokens=len(self.tokens),
                 seconds=time.perf_counter() - t0)
        self.check_refault("recompute", agent)

    def set_state(self, cache, n_tokens, transcript):
        self.cache = cache
        self.tokens = self.context_for(transcript)
        if n_tokens != len(self.tokens) - 1 or self.cache_len() != n_tokens:
            raise RuntimeError(f"restored cache length {self.cache_len()} / manifest {n_tokens} "
                               f"!= context {len(self.tokens) - 1}")

    def observe_ids(self, ids, result, agent):
        """Journal catch-up after a restore: append a completed step (its generated ids and result) and prefill it."""
        self.tokens += list(ids) + self.seg(result)
        self.sync(agent)

    def observe(self, result, agent):
        self.tokens += self.seg(result)
        self.sync(agent, step=agent.n_done() + 1)     # called before the step is appended to the transcript

    def next_action(self, agent):
        mx = self.mx
        self.sync(agent)
        logits = self._forward(self.tokens[self.cache_len():], agent, hook=False)
        gen = []; t0 = time.perf_counter()
        while len(gen) < MAX_NEW:
            nxt = int(mx.argmax(logits[0, -1]).item())
            if nxt in self.stop_ids:
                break
            gen.append(nxt)
            if len(gen) == 4:
                agent.hook("mid_decode", agent.n_done())
            out = self.call_lm([nxt])
            logits = getattr(out, "logits", out)
            if self.tok.decode([nxt]).count("}") and self._closed(gen):
                break                                   # one complete JSON object = one action (all of gen fed)
        self.st["decode_tokens"] += len(gen); self.st["decode_s"] += time.perf_counter() - t0
        self.tokens += gen
        self.last_ids = gen
        text = self.tok.decode(gen)
        self.st["turn_texts"].append(text)
        try:
            i = text.index("{")
            obj, _ = json.JSONDecoder().raw_decode(text[i:])
        except ValueError:
            return {"final": "invalid_output", "text": text}
        if isinstance(obj, dict) and "final" in obj:
            return {"final": str(obj["final"])}
        if isinstance(obj, dict) and isinstance(obj.get("tool"), str) and isinstance(obj.get("args"), dict):
            return {"tool": obj["tool"], "args": obj["args"]}
        return {"final": "invalid_output", "text": text}

    def _closed(self, gen):
        t = self.tok.decode(gen)
        if "{" not in t:
            return False
        try:
            json.JSONDecoder().raw_decode(t[t.index("{"):])
            return True
        except ValueError:
            return False

    # ------------------------------------------------ safety guard thread (Paper A thresholds)
    def start_guard(self, agent):
        S = self.S
        try:
            sys.path.insert(0, os.path.join(os.path.dirname(EXP), "src"))
            from adaptive_memory.runtime.observability import thermal_state
        except Exception:  # noqa: BLE001
            thermal_state = lambda: None  # noqa: E731
        swap0 = S.sample()["swap_mb"]

        def run():
            p_since = None
            while True:
                s = S.sample()
                h = s["headroom_mb"]
                m = self.st["min_headroom_mb"]
                self.st["min_headroom_mb"] = h if m is None else min(m, h)
                why = None
                mp = self.st["max_pressure"]                  # observation only (R2 reporting): OS pressure level
                self.st["max_pressure"] = s["pressure"] if mp is None else max(mp, s["pressure"])
                self.st["pressure_ge2_samples"] += int(s["pressure"] >= 2)
                self.st["max_swap_growth_mb"] = max(self.st["max_swap_growth_mb"], s["swap_mb"] - swap0)
                if h < GUARD_HEADROOM_MB:
                    why = f"headroom {h:.0f} MB < {GUARD_HEADROOM_MB:.0f}"
                elif s["swap_mb"] - swap0 >= GUARD_SWAP_GROWTH_MB:
                    why = f"swap growth {s['swap_mb'] - swap0:.0f} MB"
                if s["pressure"] >= 2:
                    p_since = p_since or time.time()
                    if time.time() - p_since > GUARD_PRESSURE_S:
                        why = "pressure >= 2 for > 5 s"
                else:
                    p_since = None
                th = thermal_state()
                if th is not None and th >= 3:
                    why = f"thermal state {th}"
                if why:
                    self.st["guard"] = why
                    agent.ev("safety_guard", why=why)
                    agent.write_rec("safety_stop"); os._exit(76)
                time.sleep(0.25)
        threading.Thread(target=run, daemon=True).start()

    def stats(self):
        return dict(self.st)
