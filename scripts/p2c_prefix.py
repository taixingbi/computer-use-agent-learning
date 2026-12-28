"""P2-C prefix-reuse characterisation (extends P0). Gemma 4 E4B only, AC power required.

python scripts/p2c_prefix.py preflight
python scripts/p2c_prefix.py sweep     [--reps 20] [--tag x]   shared-prefix ratio 0/25/50/75/90/100 % at 16K
python scripts/p2c_prefix.py scenarios [--reps 20]             append / early-mod / late-mod / reorder / interleaved / competing
python scripts/p2c_prefix.py workload  [--reps 10]             multi-turn memory layouts (stable / relevance / tail)
python scripts/p2c_prefix.py tpot      [--reps 10]             P0 TPOT-discrepancy investigation

Every measured request records the server prompt_tokens and the TOKEN-LEVEL common-prefix length with the
immediately preceding request (rendered with the Gemma chat template: 4 prefix + content + 5 suffix tokens,
verified against the server). Prefix reuse is INFERRED from TTFT; LM Studio exposes no cache-hit counter.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.llm.client import LLMError, LMStudioClient  # noqa: E402
from adaptive_memory.runtime import monitor as mon  # noqa: E402
from adaptive_memory.runtime.prompts import synthetic_text  # noqa: E402
from tokenizers import Tokenizer  # noqa: E402

OUT = ROOT / "results" / "p2c"
L_TOTAL = 16384
TEMPLATE_PRE, TEMPLATE_POST = 4, 5
OUT_TOKENS = 32
ADAPTER_W = None
MEASURE_TOKENS = None   # None -> OUT_TOKENS (P2-C). P2-F E-F1 sets 1: holdback-free TTFT (P2-C report §5)
RECORD_CHUNKS = False   # P2-F: keep per-chunk arrival times
TAIL = ("\n\nTask: ignore everything above and write a numbered list of 40 invented city names, one per line.")


MIN_BATTERY_PCT = 20   # an 8 W adapter cannot sustain GPU load; the battery drains even on "AC Power"
STRONG_ADAPTER_W, MIN_BATTERY_STRONG = 30, 5   # user override 2026-12-16: on >=30 W the battery charges under load


def battery_floor(watts):
    return MIN_BATTERY_STRONG if (watts or 0) >= STRONG_ADAPTER_W else MIN_BATTERY_PCT


def adapter_watts():
    import re
    import subprocess
    m = re.search(r"Wattage = (\d+)W", subprocess.run(["pmset", "-g", "ac"], capture_output=True, text=True).stdout)
    return int(m.group(1)) if m else None


class Tok:
    def __init__(self, d):
        self.t = Tokenizer.from_file(str(Path(d).expanduser() / "tokenizer.json"))

    def ids(self, s):
        return self.t.encode(s, add_special_tokens=False).ids

    def dec(self, ids):
        return self.t.decode(ids)

    def rendered(self, content):
        return self.ids("<bos><|turn>user\n" + content + "<turn|>\n<|turn>model\n")


def lcp(a, b):
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


class Bench:
    def __init__(self, phase, tag):
        self.cfg = load_config("runtime.yaml")
        self.model = self.cfg["models"]["primary"]
        self.client = LMStudioClient(self.cfg["server"]["base_url"], self.cfg["server"]["rest_base_url"], 600)
        self.tok = Tok(self.cfg["models"]["primary_tokenizer_dir"])
        OUT.mkdir(parents=True, exist_ok=True)
        self.path = OUT / f"raw_{phase}{'_' + tag if tag else ''}.jsonl"
        self.log = open(self.path, "w")
        self.mon = mon.Monitor(0.25).start()
        self.guard = mon.SafetyGuard(self.cfg["safety"])
        self.prev_ids = None
        self.params = dict(temperature=0.0, top_p=1.0, seed=1234, reasoning_effort="none")

    def filler_ids(self, n, seed):
        ids = self.tok.ids(synthetic_text(n // 18 + 40, seed))
        return ids[:n]

    def content_of_len(self, prefix_ids, seed, total=L_TOTAL):
        """Content ids so that rendered prompt is exactly `total` tokens: prefix_ids + filler + TAIL."""
        tail = self.tok.ids(TAIL)
        need = total - TEMPLATE_PRE - TEMPLATE_POST - len(tail) - len(prefix_ids)
        return prefix_ids + self.filler_ids(need, seed) + tail

    def send(self, content_ids_or_text, *, cond, rep, kind="measure", max_tokens=None, extra=None,
             stream=True):
        if max_tokens is None:
            max_tokens = MEASURE_TOKENS or OUT_TOKENS
        if (r := self.guard.check()):
            raise SystemExit(f"SAFETY ABORT: {r}")
        text = content_ids_or_text if isinstance(content_ids_or_text, str) else self.tok.dec(content_ids_or_text)
        rend = self.tok.rendered(text)
        common = lcp(rend, self.prev_ids) if self.prev_ids is not None else 0
        pw = mon.power_state()
        if (r := mon.power_guard()):   # same rule as before on laptops; desktops without battery pass on AC
            raise SystemExit(f"SAFETY ABORT: {r}")
        t0 = time.time()
        try:
            kw = {"record_chunks": True} if (stream and RECORD_CHUNKS) else {}
            r = (self.client.chat_stream if stream else self.client.chat)(
                self.model, [{"role": "user", "content": text}], max_tokens=max_tokens, **self.params, **kw)
            d, err = r.to_dict(), None
            d.pop("content"); d.pop("reasoning_content")
        except LLMError as e:
            d, err = {}, str(e)[:300]
        t1 = time.time()
        row = {"cond": cond, "rep": rep, "kind": kind, "local_prompt_tokens": len(rend),
               "common_prefix_tokens": common, "prev_prompt_tokens": len(self.prev_ids) if self.prev_ids else None,
               "shared_ratio_actual": common / len(rend), **d, "error": err,
               "prompt_token_match": d.get("prompt_tokens") == len(rend), "power_source": pw["power_source"],
               "battery_pct": pw["battery_pct"], "adapter_watts": ADAPTER_W, "thermal_note": pw["thermal_note"], "wall_start": t0,
               "resources": self.mon.window(t0, t1), **(extra or {})}
        self.log.write(json.dumps(row) + "\n"); self.log.flush()
        self.prev_ids = rend
        print(f"{cond:18s} {kind:8s} rep={rep:2d} pt={d.get('prompt_tokens')} lcp={common:5d} "
              f"ttft={d.get('ttft_s') or float('nan'):.3f} ct={d.get('completion_tokens')} "
              f"plvl={row['resources'].get('pressure_level_max')} err={err}", flush=True)
        time.sleep(0.5)
        return row

    def close(self):
        self.mon.stop()
        self.log.close()


# ------------------------------------------------------------------ experiments
def preflight():
    cfg = load_config("runtime.yaml")
    c = LMStudioClient(cfg["server"]["base_url"], cfg["server"]["rest_base_url"])
    det = c.model_details()
    loaded = [m["id"] for m in det if m.get("state") == "loaded" and m.get("type") in ("llm", "vlm")]
    ctx = next((m.get("loaded_context_length") for m in det if m["id"] == cfg["models"]["primary"]), None)
    pw = mon.power_state()
    info = {"power": pw, "adapter_watts": adapter_watts(), "loaded_llms": loaded, "primary_ctx": ctx, "pressure": mon.pressure_level(),
            "swap_mb": mon.swap_used_mb(), "ok_power": pw["power_source"] == "AC Power",
            "ok_models": loaded == [cfg["models"]["primary"]], "ok_ctx": (ctx or 0) >= L_TOTAL + 512,
            "ok_battery": ((pw["battery_pct"] or 0) >= MIN_BATTERY_PCT + 10 or
                           ((adapter_watts() or 0) >= STRONG_ADAPTER_W and (pw["battery_pct"] or 0) >= MIN_BATTERY_STRONG)),
            "battery_rule": "start if >=30%, or if adapter >=30 W and >=5% (user override 2026-12-16)"}
    print(json.dumps(info, indent=1))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"preflight_{time.strftime('%Y%m%dT%H%M%S')}.json").write_text(json.dumps(info, indent=1))
    return info["ok_power"] and info["ok_models"] and info["ok_ctx"] and info["ok_battery"]


def sweep(reps, tag, total=L_TOTAL, ratios=(0.0, 0.25, 0.5, 0.75, 0.9, 1.0), phase="sweep"):
    b = Bench(phase, tag)
    try:
        for ratio in ratios:
            for rep in range(reps):
                seed = 10_000 + int(ratio * 100) * 100 + rep + (0 if total == L_TOTAL else total * 1000)
                a = b.content_of_len(b.tok.ids(f"[session {uuid.uuid4().hex[:12]}] Log:\n"), seed, total=total)
                b.send(a, cond=f"ratio_{int(ratio * 100):03d}", rep=rep, kind="prime", max_tokens=1)
                if ratio == 1.0:
                    bb = a
                else:
                    keep = max(0, int(round(ratio * total)) - TEMPLATE_PRE)
                    if keep == 0:  # different first content token
                        bb = b.content_of_len(b.tok.ids(f"[session {uuid.uuid4().hex[:12]}] Log:\n"), seed + 1,
                                              total=total)
                    else:
                        bb = b.content_of_len(a[:keep] + b.tok.ids(" Divergence point."), seed + 7, total=total)
                b.send(bb, cond=f"ratio_{int(ratio * 100):03d}", rep=rep,
                       extra={"target_ratio": ratio, "total_tokens": total})
    finally:
        b.close()


def eviction(reps, tag, ks=(0, 1, 2, 4, 8), total=8192):
    """Cache eviction (P2-F E-F1): prime context A, then k different full-length contexts, then A again.
    TTFT of the final A (vs a cold prime) shows whether A's prefix survived k intervening contexts.
    LCP is reported against A, the same session's previous prompt."""
    b = Bench("eviction", tag)
    try:
        for rep in range(reps):
            for k in ks:
                s = 70_000 + rep * 100 + k
                a = b.content_of_len(b.tok.ids(f"[session {uuid.uuid4().hex[:12]}] Log:\n"), s, total=total)
                b.send(a, cond=f"evict_k{k}", rep=rep, kind="prime", max_tokens=1)
                for j in range(k):
                    o = b.content_of_len(b.tok.ids(f"[session {uuid.uuid4().hex[:12]}] Log:\n"), s + 1000 + j,
                                         total=total)
                    b.send(o, cond=f"evict_k{k}", rep=rep, kind="other", max_tokens=1)
                b.prev_ids = b.tok.rendered(b.tok.dec(a))
                b.send(a, cond=f"evict_k{k}", rep=rep, extra={"k_intervening": k, "total_tokens": total})
    finally:
        b.close()


def memory_items(n, seed, item_tokens=110):
    rng = random.Random(seed)
    return [f"- Memory {i:03d}: " + synthetic_text(6, rng.randrange(1 << 30))[: item_tokens * 4] for i in range(n)]


def scenarios(reps, tag):
    b = Bench("scenarios", tag)
    hdr = "System: You are a personal assistant. Long-term memories about the user follow.\n"

    def prompt(items, conv, total=L_TOTAL, seed=0):
        ids = b.tok.ids(hdr + "\n".join(items) + "\n\nConversation so far:\n" + conv)
        tail = b.tok.ids(TAIL)
        need = total - TEMPLATE_PRE - TEMPLATE_POST - len(tail)
        return (ids + b.filler_ids(max(0, need - len(ids)), seed))[:need] + tail

    try:
        for rep in range(reps):
            s = 50_000 + rep
            items = memory_items(150, s)                      # ~16K tokens of memory items
            conv = "user: hi\nassistant: hello"
            base = prompt(items, conv, seed=s)
            n_items_in = sum(1 for it in items if it[:12] in b.tok.dec(base))
            # (1) append-only: prime A (L-512), then A + 512 appended tokens (total L)
            a = prompt(items, conv, total=L_TOTAL - 512, seed=s)
            b.send(a, cond="append_only", rep=rep, kind="prime", max_tokens=1)
            app = a[:-len(b.tok.ids(TAIL))] + b.filler_ids(512, s + 3) + b.tok.ids(TAIL)
            b.send(app, cond="append_only", rep=rep)
            # (2) early-prefix modification (item at ~5% position)  (3) late-prefix modification (~90%)
            for cname, pos in (("early_mod", 0.05), ("late_mod", 0.90)):
                b.send(base, cond=cname, rep=rep, kind="prime", max_tokens=1)
                k = max(1, int(pos * n_items_in))
                mod = list(items)
                mod[k] = mod[k].replace("Memory", "Memory (updated)", 1) + " Changed value."
                b.send(prompt(mod, conv, seed=s), cond=cname, rep=rep, extra={"mod_item": k})
            # (4) memory reordering
            b.send(base, cond="reorder", rep=rep, kind="prime", max_tokens=1)
            sh = list(items); random.Random(s).shuffle(sh)
            b.send(prompt(sh, conv, seed=s), cond="reorder", rep=rep)
            # (5) interleaved sessions: prime X, prime Y (other user), then X + append
            x = prompt(items, conv, total=L_TOTAL - 512, seed=s)
            y = prompt(memory_items(150, s + 99), conv, total=L_TOTAL - 512, seed=s + 99)
            b.send(x, cond="interleaved", rep=rep, kind="prime", max_tokens=1)
            b.send(y, cond="interleaved", rep=rep, kind="prime_other", max_tokens=1)
            xa = x[:-len(b.tok.ids(TAIL))] + b.filler_ids(512, s + 5) + b.tok.ids(TAIL)
            b.prev_ids = b.tok.rendered(b.tok.dec(x))   # LCP reported against the SAME user's previous prompt
            b.send(xa, cond="interleaved", rep=rep)
            # (6) competing short chat request between prime and identical repeat
            b.send(base, cond="competing_chat", rep=rep, kind="prime", max_tokens=1)
            b.send("What is the capital of Peru? Answer in one word.", cond="competing_chat", rep=rep,
                   kind="competitor", max_tokens=8)
            b.prev_ids = b.tok.rendered(b.tok.dec(base))
            b.send(base, cond="competing_chat", rep=rep)
            # (7) competing embedding request (the memory pipeline's own retrieval call)
            b.send(base, cond="competing_embed", rep=rep, kind="prime", max_tokens=1)
            b.client.embed(b.cfg["models"]["embedding"], ["search_query: what is my cat called?"])
            b.send(base, cond="competing_embed", rep=rep)
            # (8) identical repeat with nothing in between (control)
            b.send(base, cond="identical", rep=rep, kind="prime", max_tokens=1)
            b.send(base, cond="identical", rep=rep)
    finally:
        b.close()


def workload(reps, tag, turns=8):
    """Multi-turn sessions with growing conversation and memory changes every 3rd turn."""
    b = Bench("workload", tag)
    sysmsg = "System: You are a personal assistant. Use the memories when relevant.\n"
    try:
        for rep in range(reps):
            for policy in ("stable", "relevance", "tail"):
                rng = random.Random(f"{rep}-{policy}")
                mem = memory_items(36, 70_000 + rep)            # ~4K tokens of memories
                conv = []
                b.prev_ids = None
                for t in range(turns):
                    if t and t % 3 == 0:
                        mem.append(f"- Memory {len(mem):03d}: new fact learned in turn {t}. " +
                                   synthetic_text(4, rep * 100 + t))
                    q = f"user: Question {t}: " + synthetic_text(3, rep * 1000 + t)
                    if policy == "stable":
                        order = mem                                  # creation order, new items appended
                        body = sysmsg + "Memories:\n" + "\n".join(order) + "\n\nConversation:\n" + "\n".join(conv) + "\n" + q
                    elif policy == "relevance":
                        order = sorted(mem, key=lambda _: rng.random())   # per-query relevance order (changes)
                        body = sysmsg + "Memories:\n" + "\n".join(order) + "\n\nConversation:\n" + "\n".join(conv) + "\n" + q
                    else:  # tail: stable conversation prefix, memories placed after it
                        order = sorted(mem, key=lambda _: rng.random())
                        body = sysmsg + "Conversation:\n" + "\n".join(conv) + "\n\nRelevant memories:\n" + "\n".join(order) + "\n" + q
                    row = b.send(body + "\nReply in at most two sentences.", cond=f"wl_{policy}", rep=rep,
                                 extra={"turn": t, "policy": policy})
                    conv += [q, "assistant: " + synthetic_text(4, rep * 7 + t)]
                    _ = row
    finally:
        b.close()


def tpot(reps, tag):
    """Why did P0 verify show 16 ms TPOT but every benchmark ~35 ms? Vary context x task x streaming."""
    b = Bench("tpot", tag)
    tasks = {"count": "Count from 1 to 200, separated by commas.",
             "cities": "Write a numbered list of 60 invented city names, one per line.",
             "verify_exact": "Count from 1 to 10."}
    try:
        for ctx in (0, 512, 4096):
            for tname, tq in tasks.items():
                for rep in range(reps):
                    pre = b.tok.dec(b.filler_ids(ctx, 900 + rep)) + "\n\n" if ctx else ""
                    mt = 48 if tname == "verify_exact" else 128
                    b.prev_ids = None
                    b.send(f"[{uuid.uuid4().hex[:8]}] " + pre + tq, cond=f"tpot_{tname}_ctx{ctx}", rep=rep,
                           max_tokens=mt, extra={"task": tname, "ctx": ctx})
        for rep in range(reps):  # non-streaming e2e for comparison (no TTFT available)
            b.send(f"[{uuid.uuid4().hex[:8]}] " + tasks["cities"], cond="tpot_cities_nostream", rep=rep,
                   max_tokens=128, stream=False, extra={"task": "cities", "ctx": 0})
    finally:
        b.close()


def recovery(reps, tag, idle_s=600, load_s=600):
    """Burst-vs-sustained test for the P0 TPOT/TTFT discrepancy: idle, then short TPOT probes, then repeated
    cold 16K prefills for load_s seconds (records the onset of the slowdown). Monitor samples continue in idle."""
    b = Bench("recovery", tag)
    try:
        t_end = time.time() + idle_s
        while time.time() < t_end:
            if (r := b.guard.check()):
                raise SystemExit(f"SAFETY ABORT: {r}")
            time.sleep(5)
        for rep in range(reps):
            b.prev_ids = None
            b.send(f"[{uuid.uuid4().hex[:8]}] Count from 1 to 10.", cond="after_idle_verify_exact", rep=rep,
                   max_tokens=48, extra={"phase": "post_idle"})
        t_end, rep = time.time() + load_s, 0
        while time.time() < t_end:
            a = b.content_of_len(b.tok.ids(f"[session {uuid.uuid4().hex[:12]}] Log:\n"), 77_000 + rep)
            b.send(a, cond="sustained_cold_16k", rep=rep, max_tokens=OUT_TOKENS, extra={"phase": "load"})
            rep += 1
        for rep in range(reps):
            b.prev_ids = None
            b.send(f"[{uuid.uuid4().hex[:8]}] Count from 1 to 10.", cond="after_load_verify_exact", rep=rep,
                   max_tokens=48, extra={"phase": "post_load"})
    finally:
        b.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("exp", choices=["preflight", "sweep", "scenarios", "workload", "tpot", "recovery"])
    ap.add_argument("--reps", type=int, default=20)
    ap.add_argument("--tag", default="")
    ap.add_argument("--allow-battery", action="store_true", help="smoke only; never for reported results")
    a = ap.parse_args()
    global ADAPTER_W
    ADAPTER_W = adapter_watts()
    if a.exp == "preflight":
        sys.exit(0 if preflight() else 1)
    if not preflight() and not a.allow_battery:
        raise SystemExit("PREFLIGHT FAILED (need AC power, Gemma as the only loaded LLM, ctx >= 16.9K). Not running.")
    {"sweep": sweep, "scenarios": scenarios, "workload": workload, "tpot": tpot, "recovery": recovery}[a.exp](a.reps, a.tag)


if __name__ == "__main__":
    main()
