"""P3-A runner: memory ordering vs answer quality and session latency (Gemma 4 E4B, LongMemEval reduced haystacks).

python experiments/p3a_ordering/run.py index   --split heldout        # build held-out memory/raw indices (P2-B pipeline)
python experiments/p3a_ordering/run.py run     --split dev --smoke    # 2 users x 10 conditions
python experiments/p3a_ordering/run.py run     --split dev|heldout

Evidence regimes (identical evidence SET across orderings within a regime and query):
  retrieved : all active structured memories of the user (query-independent, <= 60, chronological cap)
              + top-10 raw rounds retrieved for the query (each <= 400 tokens)
  full      : all active structured memories + ALL raw rounds of the user's reduced haystack (each <= 400 tokens)
Orderings (within the memory block and within the raw block; block order and all text identical otherwise):
  rel     relevance (cosine to the query) descending         dynamic
  chron   chronological (date, then position)                fixed per user
  stable  fixed hash order (query- and time-independent)      fixed per user
  spds    memory block stable + raw block by relevance        stable prefix, dynamic suffix
  rev     relevance ascending (most relevant next to the question; position diagnostic)
Prompt = one user message: fixed instructions | memories | excerpts | current date | question.
(A single user message renders locally exactly as on the server, so the P2-G cache estimator applies.)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "experiments" / "p2f_cross_device"))
from common import load_script  # noqa: E402
from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.datasets import longmemeval as L  # noqa: E402
from adaptive_memory.eval.facts import ABSTAIN_RE  # noqa: E402
from adaptive_memory.llm.client import LLMError, LMStudioClient  # noqa: E402
from adaptive_memory.memory.store import SQLiteStore  # noqa: E402
from adaptive_memory.memory.vector import LanceIndex  # noqa: E402
from adaptive_memory.runtime import lms_cache_log as LCL  # noqa: E402
from adaptive_memory.runtime import monitor as mon  # noqa: E402
from adaptive_memory.runtime.cache_state import key_hex  # noqa: E402
from adaptive_memory.runtime.prompts import PromptBuilder  # noqa: E402

OUT = ROOT / "results" / "p3a"
MODEL = "google/gemma-4-e4b"
INSTR = ("You are a personal assistant with memory of past conversations with the user. Answer the question using "
         "only the context provided. Be concise. If the context does not contain the information needed, reply "
         "exactly: I don't know.\n\n")


def h(s: str) -> str:
    return hashlib.sha1(s.encode()).hexdigest()


def load_protocol(split):
    d = ROOT / "datasets" / "p3a"
    man = json.loads((d / "MANIFEST.json").read_text())[split]
    blob = (d / man["file"]).read_bytes()
    if hashlib.sha256(blob).hexdigest() != man["sha256"]:
        raise SystemExit(f"{split} protocol does not match its frozen manifest")
    return json.loads(blob), man["sha256"]


def index_dir(split):
    return (ROOT / "results/p2b/pilot/index") if split == "dev" else (OUT / "heldout_build" / "index")


class Ctx:
    """Builds the prompt for (user store, query, regime, ordering)."""

    def __init__(self, split, S, client, emb_model, tok, budgets):
        db = index_dir(split)
        self.ix = {k: LanceIndex(db / "lance", 768, table=k) for k in ("raw_reduced", "struct")}
        self.store = SQLiteStore(db / "struct.sqlite")
        self.S, self.client, self.emb, self.tok, self.B = S, client, emb_model, tok, budgets
        self._rounds, self._mems = {}, {}

    def rounds(self, u):
        if u not in self._rounds:
            q = self.S[u]
            self._rounds[u] = {r["round"]: r for r in L.rounds(q, L.reduced_haystack(q))}
        return self._rounds[u]

    def mems(self, u):
        if u not in self._mems:
            ms = sorted(self.store.list(u), key=lambda m: (m.created_at, m.id))
            self._mems[u] = ms[:self.B["max_memories"]]
        return self._mems[u]

    def trunc(self, text):
        ids = self.tok.tok.encode(text, add_special_tokens=False).ids
        n = self.B["round_tokens"]
        return text if len(ids) <= n else self.tok.tok.decode(ids[:n]) + " …"

    def embed_query(self, question):
        t0 = time.perf_counter()
        v = self.client.embed(self.emb, [f"search_query: {question}"])[0]
        return v, time.perf_counter() - t0

    def build(self, u, qv, regime, ordering):
        rr = self.rounds(u)
        mems = self.mems(u)
        msim = dict(self.ix["struct"].search(u, qv, max(1, len(mems))))
        k = self.B["rag_k"] if regime == "retrieved" else len(rr)
        hits = self.ix["raw_reduced"].search(u, qv, k)
        raw = [(rr[int(i.split("|")[1])], s) for i, s in hits]
        mem = [(m, msim.get(m.id, -1.0)) for m in mems]
        if ordering in ("rel", "rev"):
            mem.sort(key=lambda x: (-x[1], x[0].id))
            raw.sort(key=lambda x: (-x[1], x[0]["round"]))
            if ordering == "rev":
                mem.reverse(); raw.reverse()
        elif ordering == "chron":
            mem.sort(key=lambda x: (x[0].created_at, x[0].id))
            raw.sort(key=lambda x: (x[0]["date"], x[0]["round"]))
        elif ordering in ("stable", "spds"):
            mem.sort(key=lambda x: h(x[0].text))
            if ordering == "stable":
                raw.sort(key=lambda x: h(x[0]["text"]))
            else:
                raw.sort(key=lambda x: (-x[1], x[0]["round"]))
        mem_txt = "\n".join(f"[{m.created_at[:10]}] {m.text}" for m, _ in mem) or "(no memories)"
        raw_txt = "\n\n".join(f"[{r['date']}] {self.trunc(r['text'])}" for r, _ in raw) or "(none)"
        return mem, raw, mem_txt, raw_txt


def preflight(client):
    det = client.model_details()
    loaded = [m for m in det if m.get("state") == "loaded"]
    llms = [m["id"] for m in loaded if m.get("type") in ("llm", "vlm")]
    embs = [m["id"] for m in loaded if m.get("type") == "embeddings"]
    pf = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "loaded_llms": llms, "loaded_embeddings": embs,
          "ctx": {m["id"]: m.get("loaded_context_length") for m in loaded}, "pressure_level": mon.pressure_level(),
          "swap_mb": mon.swap_used_mb(), "power": mon.power_record(), "battery_policy": mon.battery_policy(True)}
    pf["ok"] = (llms == [MODEL] and len(embs) == 1 and pf["pressure_level"] <= 1 and pf["battery_policy"] is None
                and (pf["ctx"].get(MODEL) or 0) >= 32768)
    return pf


def checkpoint(raw_path, out, tag):
    """Completed sessions in raw_path. Rows of an incomplete session (interrupted) are moved to
    partial_<tag>.jsonl (preserved) and removed from the main file, so the session is re-run whole."""
    if not raw_path.exists():
        return set()
    rows = [json.loads(l) for l in open(raw_path)]
    groups = {}
    for r in rows:
        groups.setdefault((r["block"], r["cond"], r["user"]), []).append(r)
    done = {k for k, v in groups.items() if len(v) == 3}
    partial = [r for r in rows if (r["block"], r["cond"], r["user"]) not in done]
    if partial:
        with open(out / f"partial_{tag}.jsonl", "a") as f:
            for r in partial:
                f.write(json.dumps(r) + "\n")
        with open(raw_path, "w") as f:
            for r in rows:
                if (r["block"], r["cond"], r["user"]) in done:
                    f.write(json.dumps(r) + "\n")
    return done


def run(split, smoke):
    proto, sha = load_protocol(split)
    rcfg, mcfg = load_config("runtime.yaml"), load_config("memory.yaml")
    client = LMStudioClient(rcfg["server"]["base_url"], rcfg["server"]["rest_base_url"], rcfg["server"]["timeout_s"])
    tag = "smoke" if smoke else split
    out = OUT / tag
    out.mkdir(parents=True, exist_ok=True)
    raw_path = out / f"raw_{tag}.jsonl"
    status_path = out / "status.json"
    status = json.loads(status_path.read_text()) if status_path.exists() else {"state": "new", "events": []}
    if status["state"] == "complete":
        raise SystemExit(f"{tag} run refused: it has already completed (run once)")
    done = checkpoint(raw_path, out, tag)
    pf = preflight(client)
    (out / f"preflight_{time.strftime('%Y%m%dT%H%M%S')}.json").write_text(json.dumps(pf, indent=1))
    if not pf["ok"]:
        raise SystemExit(f"preflight failed: {json.dumps(pf)[:600]}")
    S = L.load(ROOT / "data/longmemeval/longmemeval_s_cleaned.json")
    tok = PromptBuilder(rcfg["models"]["primary_tokenizer_dir"], 0)
    C = Ctx(split, S, client, mcfg["embedding_model"], tok, proto["budgets"])
    sess = {s["user"]: s for s in proto["sessions"]}
    guard = mon.SafetyGuard(rcfg["safety"])
    m = mon.Monitor(0.5).start()
    status["events"].append({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": "start" if not done else "resume",
                             "completed_sessions": len(done), "power": pf["power"]})
    status["state"] = "running"
    status_path.write_text(json.dumps(status, indent=1))
    log = open(raw_path, "a")
    blocks = proto["blocks"][:1] if smoke else proto["blocks"]
    try:
        for bi, blk in enumerate(blocks):
            users = blk["users"][:2] if smoke else blk["users"]
            for cond in blk["condition_order"]:
                regime, ordering = cond.split(":")
                for u in users:
                    if (bi, cond, u) in done:
                        continue
                    if (r := mon.battery_policy(False)):        # checkpoint + pause between sessions
                        status["state"] = "paused"
                        status["events"].append({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": "pause", "reason": r})
                        status_path.write_text(json.dumps(status, indent=1))
                        raise SystemExit(f"PAUSED (checkpointed): {r}")
                    s = sess[u]
                    session_date = S[u]["question_date"]
                    for pos, qid in enumerate(s["queries"]):
                        if (r := guard.check()):
                            raise SystemExit(f"SAFETY ABORT: {r}")
                        if (r := mon.battery_policy(False)):     # mid-session: stop; the partial session is redone
                            status["state"] = "paused"
                            status["events"].append({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": "pause_mid_session", "reason": r})
                            status_path.write_text(json.dumps(status, indent=1))
                            raise SystemExit(f"PAUSED mid-session (session will be redone): {r}")
                        pw = mon.power_record()
                        q = S[qid]
                        qv, emb_s = C.embed_query(q["question"])
                        t_b = time.perf_counter()
                        mem, raw, mem_txt, raw_txt = C.build(u, qv, regime, ordering)
                        content = (INSTR + f"Memories about the user:\n{mem_txt}\n\nExcerpts from past conversations:\n"
                                   f"{raw_txt}\n\nCurrent date: {session_date}\nQuestion: {q['question']}")
                        build_s = time.perf_counter() - t_b
                        rend = tok.tok.encode("<bos><|turn>user\n" + content + "<turn|>\n<|turn>model\n",
                                              add_special_tokens=False).ids
                        graded = qid == u
                        t0 = time.time()
                        try:
                            res = client.chat_stream(MODEL, [{"role": "user", "content": content}], **proto["params"])
                            rd, err = res.to_dict(), None
                        except LLMError as e:
                            rd, err = {"content": "", "prompt_tokens": None}, str(e)[:300]
                        t1 = time.time()
                        row = {"split": split, "block": bi, "cond": cond, "regime": regime, "ordering": ordering,
                               "user": u, "qid": qid, "graded": graded, "pos": pos, "protocol_sha": sha,
                               "answer": rd.get("content"), "ttft_s": rd.get("ttft_s"), "e2e_s": rd.get("e2e_s"),
                               "prompt_tokens": rd.get("prompt_tokens"), "completion_tokens": rd.get("completion_tokens"),
                               "finish_reason": rd.get("finish_reason"), "error": err, "wall_start": t0,
                               "embed_s": emb_s, "build_s": build_s, "local_prompt_tokens": len(rend),
                               "prompt_token_match": rd.get("prompt_tokens") == len(rend), "ck": key_hex(rend),
                               "mem_ids": [x[0].id for x in mem], "raw_rounds": [x[0]["round"] for x in raw],
                               "raw_has_answer": [bool(x[0]["has_answer"]) for x in raw] if graded else None,
                               "mem_tokens": tok.n_tokens(mem_txt), "raw_tokens": tok.n_tokens(raw_txt),
                               "resources": m.window(t0, t1), **pw}
                        if graded:
                            row.update({"qtype": q["question_type"], "abs": L.is_abs(q), "gold": str(q["answer"]),
                                        **L.score_lme(row["answer"] or "", q, ABSTAIN_RE),
                                        "normalized": L.score_normalized(row["answer"] or "", q, ABSTAIN_RE),
                                        "n_answer_rounds_total": sum(r["has_answer"] for r in C.rounds(u).values())})
                        log.write(json.dumps(row) + "\n"); log.flush()
                    print(f"[block {bi}] {cond:16s} {u} done", flush=True)
    except SystemExit as e:
        if status["state"] != "paused":
            status["state"] = "aborted"
            status["events"].append({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": "abort", "reason": str(e)})
            status_path.write_text(json.dumps(status, indent=1))
        raise
    finally:
        m.stop()
        log.close()
    status["state"] = "complete"
    status["events"].append({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": "complete"})
    status_path.write_text(json.dumps(status, indent=1))
    time.sleep(3)
    rows = [json.loads(l) for l in open(raw_path)]
    ann, st = LCL.annotate(rows)
    with open(out / f"annotated_{tag}.jsonl", "w") as f:
        for r in ann:
            f.write(json.dumps(r) + "\n")
    (out / f"alignment_{tag}.json").write_text(json.dumps(st, indent=1))
    print("aligned", st["aligned"], "/", st["n"])


def index(split):
    if split != "heldout":
        raise SystemExit("only the held-out split needs indexing (dev reuses results/p2b/pilot/index)")
    proto, _ = load_protocol(split)
    p2b = load_script("p2b_longmemeval")
    rcfg, mcfg = load_config("runtime.yaml"), load_config("memory.yaml")
    client = LMStudioClient(rcfg["server"]["base_url"], rcfg["server"]["rest_base_url"], rcfg["server"]["timeout_s"])
    pf = preflight(client)
    out = OUT / "heldout_build"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"preflight_{time.strftime('%Y%m%dT%H%M%S')}.json").write_text(json.dumps(pf, indent=1))
    if not pf["ok"]:
        raise SystemExit(f"preflight failed: {json.dumps(pf)[:600]}")
    S = L.load(ROOT / "data/longmemeval/longmemeval_s_cleaned.json")
    tok = PromptBuilder(rcfg["models"]["primary_tokenizer_dir"], 0)
    qids = [s["user"] for s in proto["sessions"]]
    for q in qids:                       # one user at a time: battery checkpoint between users (index_stage skips done)
        if (r := mon.battery_policy(False)):
            raise SystemExit(f"PAUSED indexing (resume later; completed users are kept): {r}")
        p2b.index_stage([q], S, client, rcfg, mcfg, out, tok)
    with open(out / "power_log.jsonl", "a") as f:
        f.write(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": "index_done", **mon.power_record()}) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["index", "run"])
    ap.add_argument("--split", required=True, choices=["dev", "heldout"])
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args()
    index(a.split) if a.stage == "index" else run(a.split, a.smoke)


if __name__ == "__main__":
    main()
