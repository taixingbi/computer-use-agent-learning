"""P2-D reader capability on the LongMemEval pilot (100 questions, oracle evidence).

python scripts/p2d_reader.py --model google/gemma-4-e4b [--limit 5 --tag smoke]
python scripts/p2d_reader.py --model qwen/qwen3-vl-8b

The model must be the ONLY loaded LLM (checked). Load/unload with `lms` between runs.
Conditions (identical questions and evidence for every model):
  base        exactly the P2-B oracle prompt and evidence format (sessions, both roles, date headers, 14K cap)
  encourage   same evidence; the system prompt asks to derive/compute answers and to abstain only when the
              evidence is truly missing (tests PROMPT CONSTRUCTION)
  turns       only the turns LongMemEval marks has_answer=True, each with its session date (tests EVIDENCE
              FORMATTING / distraction). Abstention questions' near-miss turns are included the same way.
Scoring: strict and lenient (P2-B) plus 'normalized' (number words -> digits, primary gold only); declared
before any P2-D run. Deterministic only.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.datasets import longmemeval as L  # noqa: E402
from adaptive_memory.eval.facts import ABSTAIN_RE  # noqa: E402
from adaptive_memory.llm.client import LLMError, LMStudioClient  # noqa: E402
from adaptive_memory.runtime import monitor as mon  # noqa: E402
from adaptive_memory.runtime.prompts import PromptBuilder  # noqa: E402

ORACLE_BUDGET = 14000
SYSTEM_BASE = ("You are a personal assistant with memory of past conversations with the user. Answer the question "
               "using only the context provided. The current date is {qd}. Be concise. If the context does not "
               "contain the information needed, reply exactly: I don't know.")
SYSTEM_ENCOURAGE = ("You are a personal assistant with memory of past conversations with the user. The current date "
                    "is {qd}. Answer the question using only the context provided. The answer may need to be "
                    "derived: count or add up items mentioned across sessions, compare dates, or use the most "
                    "recent value when something changed. Do that work, then give a short final answer. Reply "
                    "exactly \"I don't know.\" ONLY if the context contains nothing about the thing asked.")
CONDS = {"base": (SYSTEM_BASE, "sessions", 128), "encourage": (SYSTEM_ENCOURAGE, "sessions", 256),
         "turns": (SYSTEM_BASE, "turns", 128)}


def context(o: dict, fmt: str, tok) -> str:
    pairs = sorted(zip(o["haystack_sessions"], o["haystack_dates"]), key=lambda x: x[1])
    if fmt == "sessions":   # byte-identical to p2b_longmemeval.py oracle condition
        ctx = "\n\n".join(f"--- session {d} ---\n" + "\n".join(f"{t['role']}: {t['content']}" for t in sess)
                          for sess, d in pairs)
    else:
        lines = [f"[{d}] {t['role']}: {t['content']}" for sess, d in pairs for t in sess if t.get("has_answer")]
        ctx = "\n\n".join(lines) or "(no evidence turns)"
    ids = tok.tok.encode(ctx, add_special_tokens=False).ids
    return ctx if len(ids) <= ORACLE_BUDGET else tok.tok.decode(ids[:ORACLE_BUDGET]) + "\n[truncated]"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--tag", default="pilot")
    ap.add_argument("--conds", default=",".join(CONDS))
    a = ap.parse_args()
    rcfg = load_config("runtime.yaml")
    client = LMStudioClient(rcfg["server"]["base_url"], rcfg["server"]["rest_base_url"], 600)
    loaded = [m["id"] for m in client.model_details() if m.get("state") == "loaded" and m.get("type") in ("llm", "vlm")]
    pw = mon.power_state()
    if loaded != [a.model]:
        raise SystemExit(f"PREFLIGHT: loaded LLMs {loaded} != [{a.model}] (load exactly one model)")
    if mon.pressure_level() > 1:
        raise SystemExit("PREFLIGHT: memory pressure not normal")
    O = L.load(ROOT / "data/longmemeval/longmemeval_oracle.json")
    qids = json.loads((ROOT / "datasets/longmemeval/pilot_ids.json").read_text())["pilot"]
    if a.limit:
        import random
        qids = sorted(random.Random(7).sample(qids, a.limit))
    tok = PromptBuilder(rcfg["models"]["primary_tokenizer_dir"], 0)   # Gemma tokenizer: same evidence cut for all
    out = ROOT / "results" / "p2d" / a.tag
    out.mkdir(parents=True, exist_ok=True)
    fn = out / f"answers_{a.model.replace('/', '_')}.jsonl"
    done = {(j["qid"], j["cond"]) for j in map(json.loads, open(fn))} if fn.exists() else set()
    log = open(fn, "a")
    m = mon.Monitor(0.5).start()
    guard = mon.SafetyGuard(rcfg["safety"])
    meta = {"model": a.model, "power_start": pw, "loaded": loaded, "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "conds": {k: {"system": v[0], "format": v[1], "max_tokens": v[2]} for k, v in CONDS.items()}}
    (out / f"meta_{a.model.replace('/', '_')}.json").write_text(json.dumps(meta, indent=1))
    try:
        for n, qid in enumerate(qids):
            o = O[qid]
            for cond in a.conds.split(","):
                if (qid, cond) in done:
                    continue
                if (r := guard.check()):
                    log.write(json.dumps({"qid": qid, "cond": cond, "safety_abort": r}) + "\n")
                    raise SystemExit(f"SAFETY ABORT: {r}")
                pw = mon.power_state()
                import re as _re
                import subprocess as _sp
                _w = _re.search(r"Wattage = (\d+)W", _sp.run(["pmset", "-g", "ac"], capture_output=True, text=True).stdout)
                floor = 5 if (_w and int(_w.group(1)) >= 30) else 20   # user override 2026-12-16 (100 W adapter)
                if pw["power_source"] != "AC Power" or (pw["battery_pct"] is not None and pw["battery_pct"] < floor):
                    log.write(json.dumps({"qid": qid, "cond": cond, "safety_abort": f"battery {pw['battery_pct']}%"}) + "\n")
                    raise SystemExit(f"SAFETY ABORT: battery {pw['battery_pct']}%")
                sysmsg, fmt, mt = CONDS[cond]
                ctx = context(o, fmt, tok)
                msgs = [{"role": "system", "content": sysmsg.format(qd=o["question_date"])},
                        {"role": "user", "content": f"Context from past conversations:\n{ctx}\n\nQuestion: {o['question']}"}]
                t0 = time.time()
                try:
                    res = client.chat_stream(a.model, msgs, temperature=0.0, seed=1234, max_tokens=mt,
                                             reasoning_effort="none")
                    rd, err = res.to_dict(), None
                except LLMError as e:
                    rd, err = {"content": "", "reasoning_content": ""}, str(e)[:300]
                t1 = time.time()
                pred = rd["content"]
                sc = L.score_lme(pred, o, ABSTAIN_RE)
                row = {"qid": qid, "cond": cond, "model": a.model, "qtype": o["question_type"], "abs": L.is_abs(o),
                       "question": o["question"], "gold": str(o["answer"]), "answer": pred,
                       "reasoning_chars": len(rd.get("reasoning_content") or ""), **sc,
                       "normalized": L.score_normalized(pred, o, ABSTAIN_RE),
                       "ctx_tokens_gemma_tok": tok.n_tokens(ctx), "prompt_tokens": rd.get("prompt_tokens"),
                       "completion_tokens": rd.get("completion_tokens"), "ttft_s": rd.get("ttft_s"),
                       "tpot_s": rd.get("tpot_s"), "e2e_s": rd.get("e2e_s"), "finish_reason": rd.get("finish_reason"),
                       "error": err, "resources": m.window(t0, t1), "power": pw["power_source"],
                       "battery_pct": pw["battery_pct"]}
                log.write(json.dumps(row) + "\n"); log.flush()
            print(f"[{n + 1}/{len(qids)}] {qid}", flush=True)
    finally:
        m.stop()


if __name__ == "__main__":
    main()
