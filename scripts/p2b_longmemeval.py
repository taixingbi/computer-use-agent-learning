"""P2-B LongMemEval pilot (100 questions). Frozen Gemma 4 E4B, Nomic + LanceDB, deterministic scoring.

python scripts/p2b_longmemeval.py index  --limit 5 --tag smoke
python scripts/p2b_longmemeval.py answer --limit 5 --tag smoke
Conditions:
  nomem          question only
  recent         most recent rounds of the reduced haystack, up to RECENT_BUDGET tokens
  rag            raw-round RAG over the reduced haystack (top RAG_K rounds)
  struct         structured memory (M2-style records, one extraction call per USER turn, code date resolution), top STRUCT_K
  struct_fb      struct; if it abstains -> rag answer (composed from the two measured calls)
  oracle         all oracle evidence sessions (reference upper bound; truncated at ORACLE_BUDGET tokens)
  rag_full       raw-round RAG over the FULL LongMemEval_S haystack (difficulty reference)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.datasets import longmemeval as L  # noqa: E402
from adaptive_memory.eval.facts import ABSTAIN_RE  # noqa: E402
from adaptive_memory.llm.client import LLMError, LMStudioClient  # noqa: E402
from adaptive_memory.memory.dates import resolve  # noqa: E402
from adaptive_memory.memory.llm_ops import EXTRACT_SYSTEM, FactExtraction, LMStudioJSONLLM, call_structured  # noqa: E402
from adaptive_memory.memory.p2_methods import STRUCT_SYSTEM, STRUCT_SYSTEM_EVENTS, StructExtraction  # noqa: E402
from adaptive_memory.memory.store import SQLiteStore, norm_hash  # noqa: E402
from adaptive_memory.memory.vector import LanceIndex  # noqa: E402
from adaptive_memory.runtime import monitor as mon  # noqa: E402
from adaptive_memory.runtime.prompts import PromptBuilder  # noqa: E402

RAG_K, ROUND_TOK, RECENT_BUDGET, STRUCT_K, ORACLE_BUDGET, EMB_CHARS = 10, 400, 4096, 15, 14000, 6000
STRUCT_PROMPT = STRUCT_SYSTEM_EVENTS
EXTRACTOR = "p1"
CONDS = ["nomem", "recent", "rag", "struct", "oracle", "rag_full"]   # struct_fb is composed at analysis time
SYSTEM = ("You are a personal assistant with memory of past conversations with the user. Answer the question using "
          "only the context provided. The current date is {qd}. Be concise. If the context does not contain the "
          "information needed, reply exactly: I don't know.")


def qdate(s: str) -> date:
    return datetime.strptime(s.split(" ")[0], "%Y/%m/%d").date()


def embed_batched(client, model, texts, bs=32):
    out = []
    for i in range(0, len(texts), bs):
        out += client.embed(model, [f"search_document: {t[:EMB_CHARS]}" for t in texts[i:i + bs]])
    return out


def index_stage(qids, S, client, rcfg, mcfg, out, tok):
    db = out / "index"
    db.mkdir(parents=True, exist_ok=True)
    ix_red = LanceIndex(db / "lance", 768, table="raw_reduced")
    ix_full = LanceIndex(db / "lance", 768, table="raw_full")
    ix_struct = LanceIndex(db / "lance", 768, table="struct")
    store = SQLiteStore(db / "struct.sqlite")
    llm = LMStudioJSONLLM(client, mcfg["llm_model"], mcfg["temperature"], mcfg["seed"], mcfg["reasoning_effort"], 1536)
    log = open(out / "index.jsonl", "a")
    done = {json.loads(l)["qid"] for l in open(out / "index.jsonl")} if (out / "index.jsonl").exists() else set()
    guard = mon.SafetyGuard(rcfg["safety"])
    emb_model = mcfg["embedding_model"]
    for n, qid in enumerate(qids):
        if qid in done:
            continue
        if (r := guard.check()):
            raise SystemExit(f"SAFETY ABORT: {r}")
        q = S[qid]
        red = L.reduced_haystack(q)
        rr = L.rounds(q, red)
        t0 = time.perf_counter()
        vecs = embed_batched(client, emb_model, [r["text"] for r in rr])
        ix_red.tbl.add([{"id": f"{qid}|{r['round']}", "user_id": qid, "vector": v} for r, v in zip(rr, vecs)])
        t_red = time.perf_counter() - t0
        rf = L.rounds(q, list(range(len(q["haystack_sessions"]))))
        t0 = time.perf_counter()
        vecs = embed_batched(client, emb_model, [r["text"] for r in rf])
        ix_full.tbl.add([{"id": f"{qid}|{r['round']}", "user_id": qid, "vector": v} for r, v in zip(rf, vecs)])
        t_full = time.perf_counter() - t0
        # memory extraction over the reduced haystack, USER turns only (see EXTRACTOR)
        n0 = len(llm.calls)
        t0 = time.perf_counter()
        n_mem, n_fail, n_ev_ok = 0, 0, 0
        for si in red:
            s, sd = q["haystack_sessions"][si], q["haystack_dates"][si]
            iso_sd = qdate(sd).isoformat()
            users = [t["content"] for t in s if t["role"] == "user"]
            # one call per USER turn (a whole-session call returned {"records": []} on multi-turn sessions in smoke)
            items = []   # (text, time_expression|None, evidence, user_turn)
            for u in users:
                body = f"Conversation date: {iso_sd}\n\nNew messages (extract from these):\nuser: {u[:EMB_CHARS]}"
                if EXTRACTOR == "p1":
                    o = call_structured(llm, [{"role": "system", "content": EXTRACT_SYSTEM},
                                              {"role": "user", "content": body}], FactExtraction, 1)
                    if o.ok:
                        items += [(f.text, f.event_time, u, u) for f in o.value.facts if f.kind == "fact"]
                else:
                    o = call_structured(llm, [{"role": "system", "content": STRUCT_PROMPT},
                                              {"role": "user", "content": body}], StructExtraction, 1)
                    if o.ok:
                        items += [(r.statement, r.time_expression, r.evidence, u) for r in o.value.records
                                  if r.kind == "fact"]
                if not o.ok:
                    n_fail += 1
            for text, te, evid, u in items:
                text = text.strip()
                if te:
                    res = resolve(te, qdate(sd))
                    if res and res.get("date") and res["date"] not in text:
                        text += f" (date: {res['date']})"
                if store.find_active_by_hash(qid, norm_hash(text)):
                    continue
                n_ev_ok += bool(evid) and evid.lower()[:60] in u.lower()
                m = store.add(qid, text, session_id=q["haystack_session_ids"][si], excerpt=(evid or "")[:1000],
                              created_at=f"{iso_sd}T00:00:00+00:00")
                store.commit()
                ix_struct.upsert(m.id, qid, client.embed(emb_model, [f"search_document: {text}"])[0])
                n_mem += 1
        t_struct = time.perf_counter() - t0
        calls = llm.calls[n0:]
        row = {"qid": qid, "n_sessions_reduced": len(red), "n_rounds_reduced": len(rr), "n_rounds_full": len(rf),
               "embed_reduced_s": t_red, "embed_full_s": t_full, "struct_s": t_struct, "struct_calls": len(calls),
               "struct_prompt_tokens": sum(c["prompt_tokens"] or 0 for c in calls),
               "struct_completion_tokens": sum(c["completion_tokens"] or 0 for c in calls),
               "struct_memories": n_mem, "extractor": EXTRACTOR, "struct_failed_turns": n_fail, "evidence_verified": n_ev_ok,
               "pressure": mon.pressure_level(), "power": mon.power_state()["power_source"]}
        log.write(json.dumps(row) + "\n"); log.flush()
        print(f"[{n + 1}/{len(qids)}] {qid} rounds red={len(rr)} full={len(rf)} mem={n_mem} fail={n_fail} "
              f"struct={t_struct:.1f}s full_emb={t_full:.1f}s", flush=True)
    store.close()


def ctx_rounds(rows, tok, per_round=ROUND_TOK):
    lines = []
    for r in sorted(rows, key=lambda r: (r["date"], r["round"])):
        ids = tok.tok.encode(r["text"], add_special_tokens=False).ids
        txt = r["text"] if len(ids) <= per_round else tok.tok.decode(ids[:per_round]) + " …"
        lines.append(f"[{r['date']}] {txt}")
    return "\n\n".join(lines)


def build_msgs(q, cond, rr, rf, qv, ix, store, O, tok):
    """Exact reader prompt for one question and condition (shared by answer_stage and the P2-F E-F2 freezer)."""
    qid = q["question_id"]
    retrieved_sessions, n_items = [], 0
    if cond == "nomem":
        ctx = "(no context)"
    elif cond == "recent":
        rows, used = [], 0
        for r in sorted(rr.values(), key=lambda r: (r["date"], r["round"]), reverse=True):
            t = min(tok.n_tokens(r["text"]), ROUND_TOK) + 12
            if used + t > RECENT_BUDGET:
                break
            rows.append(r); used += t
        ctx, retrieved_sessions, n_items = ctx_rounds(rows, tok), [r["session_id"] for r in rows], len(rows)
    elif cond in ("rag", "rag_full"):
        src, table = (rr, "raw_reduced") if cond == "rag" else (rf, "raw_full")
        hits = ix[table].search(qid, qv, RAG_K)
        rows = [src[int(h[0].split("|")[1])] for h in hits]
        ctx, retrieved_sessions, n_items = ctx_rounds(rows, tok), [r["session_id"] for r in rows], len(rows)
    elif cond == "struct":
        hits = ix["struct"].search(qid, qv, STRUCT_K)
        recs = [store.get(h[0]) for h in hits]
        recs = sorted([r for r in recs if r], key=lambda r: r.created_at)
        ctx = "\n".join(f"[{r.created_at[:10]}] {r.text}" for r in recs) or "(no memories)"
        retrieved_sessions, n_items = [r.source_session for r in recs], len(recs)
    else:  # oracle
        o = O[qid]
        parts = []
        for sess, d in sorted(zip(o["haystack_sessions"], o["haystack_dates"]), key=lambda x: x[1]):
            parts.append(f"--- session {d} ---\n" + "\n".join(f"{t['role']}: {t['content']}" for t in sess))
        ctx = "\n\n".join(parts)
        ids = tok.tok.encode(ctx, add_special_tokens=False).ids
        if len(ids) > ORACLE_BUDGET:
            ctx = tok.tok.decode(ids[:ORACLE_BUDGET]) + "\n[truncated]"
        retrieved_sessions, n_items = list(o["answer_session_ids"]), len(o["haystack_sessions"])
    msgs = [{"role": "system", "content": SYSTEM.format(qd=q["question_date"])},
            {"role": "user", "content": f"Context from past conversations:\n{ctx}\n\nQuestion: {q['question']}"}]
    return msgs, ctx, retrieved_sessions, n_items


def answer_stage(qids, S, O, client, rcfg, mcfg, out, tok, conds, model=None, index_dir=None):
    db = index_dir or out / "index"
    model = model or mcfg["llm_model"]
    ix = {k: LanceIndex(db / "lance", 768, table=k) for k in ("raw_reduced", "raw_full", "struct")}
    store = SQLiteStore(db / "struct.sqlite")
    emb_model = mcfg["embedding_model"]
    m = mon.Monitor(0.5).start()
    guard = mon.SafetyGuard(rcfg["safety"])
    log = open(out / "answers.jsonl", "a")
    done = {(j["qid"], j["cond"]) for j in map(json.loads, open(out / "answers.jsonl"))} \
        if (out / "answers.jsonl").exists() else set()
    params = dict(temperature=0.0, seed=1234, max_tokens=128, reasoning_effort="none")
    try:
        for n, qid in enumerate(qids):
            q = S[qid]
            red = L.reduced_haystack(q)
            rr = {r["round"]: r for r in L.rounds(q, red)}
            rf = {r["round"]: r for r in L.rounds(q, list(range(len(q["haystack_sessions"]))))}
            qv = client.embed(emb_model, [f"search_query: {q['question']}"])[0]
            ev_sessions = set(q["answer_session_ids"])
            for cond in conds:
                if (qid, cond) in done:
                    continue
                if (r := guard.check()):
                    raise SystemExit(f"SAFETY ABORT: {r}")
                msgs, ctx, retrieved_sessions, n_items = build_msgs(q, cond, rr, rf, qv, ix, store, O, tok)
                t0 = time.time()
                try:
                    res = client.chat_stream(model, msgs, **params)
                    rd, err = res.to_dict(), None
                except LLMError as e:
                    rd, err = {"content": "", "prompt_tokens": None}, str(e)[:300]
                t1 = time.time()
                sc = {**L.score_lme(rd["content"], q, ABSTAIN_RE), "normalized": L.score_normalized(rd["content"], q, ABSTAIN_RE)}
                hit = set(retrieved_sessions) & ev_sessions
                row = {"qid": qid, "cond": cond, "model": model, "qtype": q["question_type"], "abs": L.is_abs(q),
                       "answer": rd["content"], "gold": str(q["answer"]), **sc,
                       "ctx_tokens": tok.n_tokens(ctx), "n_items": n_items,
                       "recall_any": bool(hit) if cond not in ("nomem",) else None,
                       "recall_all": ev_sessions <= set(retrieved_sessions) if cond != "nomem" else None,
                       "ttft_s": rd.get("ttft_s"), "tpot_s": rd.get("tpot_s"), "e2e_s": rd.get("e2e_s"),
                       "prompt_tokens": rd.get("prompt_tokens"), "completion_tokens": rd.get("completion_tokens"),
                       "finish_reason": rd.get("finish_reason"), "error": err, "resources": m.window(t0, t1),
                       "power": mon.power_state()["power_source"]}
                log.write(json.dumps(row) + "\n"); log.flush()
            print(f"[{n + 1}/{len(qids)}] {qid} answered", flush=True)
    finally:
        m.stop()
        store.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["index", "answer"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--tag", default="pilot")
    ap.add_argument("--conds", default=",".join(CONDS))
    ap.add_argument("--struct-prompt", choices=["events", "p2a"], default="events",
                    help="events = P2-B variant (default); p2a = the P2-A STRUCT_SYSTEM prompt (smoke v1)")
    ap.add_argument("--model", default=None, help="answer stage: reader model (default memory.yaml llm_model)")
    ap.add_argument("--index-from", default=None, help="answer stage: reuse results/p2b/<tag>/index (P2-D)")
    ap.add_argument("--extractor", choices=["p1", "struct"], default="p1",
                    help="p1 = P1 fact extractor (text + event_time; default after smoke); struct = 8-field records")
    a = ap.parse_args()
    global STRUCT_PROMPT, EXTRACTOR
    EXTRACTOR = a.extractor
    STRUCT_PROMPT = STRUCT_SYSTEM_EVENTS if a.struct_prompt == "events" else STRUCT_SYSTEM
    rcfg, mcfg = load_config("runtime.yaml"), load_config("memory.yaml")
    S = L.load(ROOT / "data/longmemeval/longmemeval_s_cleaned.json")
    qids = json.loads((ROOT / "datasets/longmemeval/pilot_ids.json").read_text())["pilot"]
    if a.limit:  # smoke: spread over types
        import random
        qids = sorted(random.Random(7).sample(qids, a.limit))
    out = ROOT / "results" / "p2b" / a.tag
    out.mkdir(parents=True, exist_ok=True)
    client = LMStudioClient(rcfg["server"]["base_url"], rcfg["server"]["rest_base_url"], rcfg["server"]["timeout_s"])
    tok = PromptBuilder(rcfg["models"]["primary_tokenizer_dir"], 0)
    if a.stage == "index":
        index_stage(qids, S, client, rcfg, mcfg, out, tok)
    else:
        O = L.load(ROOT / "data/longmemeval/longmemeval_oracle.json")
        idx = ROOT / "results" / "p2b" / a.index_from / "index" if a.index_from else None
        answer_stage(qids, S, O, client, rcfg, mcfg, out, tok, a.conds.split(","), a.model, idx)


if __name__ == "__main__":
    main()
