"""P3-R prompt bank (built once, with the embedder loaded; the experiments themselves run with Gemma only).

For every user of the P3-A dev (20) and held-out (100) protocols: the 3 session queries, rendered exactly as in
P3-A's `full` regime with orderings `chron` (stable prefix) and `rel` (dynamic). Stored without the per-trial
nonce that the runner prepends. Also a context-length bank for P3-R3 (dev text only).

python experiments/p3r/prepare.py
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
spec = importlib.util.spec_from_file_location("p3a_run", ROOT / "experiments/p3a_ordering/run.py")
P = importlib.util.module_from_spec(spec); spec.loader.exec_module(P)
from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.datasets import longmemeval as L  # noqa: E402
from adaptive_memory.llm.client import LMStudioClient  # noqa: E402
from adaptive_memory.runtime.prompts import PromptBuilder  # noqa: E402

OUT = ROOT / "datasets" / "p3r"


def bank(split, S, client, tok, emb):
    proto, sha = P.load_protocol(split)
    C = P.Ctx(split, S, client, emb, tok, proto["budgets"])
    rows = []
    for s in proto["sessions"]:
        u = s["user"]
        for pos, qid in enumerate(s["queries"]):
            q = S[qid]
            qv, _ = C.embed_query(q["question"])
            for ordering in ("chron", "rel"):
                mem, raw, mem_txt, raw_txt = C.build(u, qv, "full", ordering)
                content = (P.INSTR + f"Memories about the user:\n{mem_txt}\n\nExcerpts from past conversations:\n"
                           f"{raw_txt}\n\nCurrent date: {S[u]['question_date']}\nQuestion: {q['question']}")
                rows.append({"split": split, "user": u, "qid": qid, "pos": pos, "ordering": ordering,
                             "graded": qid == u, "content": content, "n_tokens": tok.n_tokens(content)})
        print(split, u, rows[-1]["n_tokens"], flush=True)
    return rows, sha


def ctx_bank(S, tok, dev_users):
    """Context-length prompts (P3-R3): one long text from dev users' raw rounds, cut to L tokens."""
    text = ""
    for u in dev_users:
        q = S[u]
        text += "\n\n".join(r["text"] for r in L.rounds(q, L.reduced_haystack(q))) + "\n\n"
    ids = tok.tok.encode(text, add_special_tokens=False).ids
    out = {}
    for n in (1024, 2048, 4096, 8192, 16384):
        body = n - 60                                    # room for the instruction and question
        out[str(n)] = tok.tok.decode(ids[:body])
    return out


def main():
    rcfg, mcfg = load_config("runtime.yaml"), load_config("memory.yaml")
    client = LMStudioClient(rcfg["server"]["base_url"], rcfg["server"]["rest_base_url"], rcfg["server"]["timeout_s"])
    S = L.load(ROOT / "data/longmemeval/longmemeval_s_cleaned.json")
    tok = PromptBuilder(rcfg["models"]["primary_tokenizer_dir"], 0)
    OUT.mkdir(parents=True, exist_ok=True)
    man = {}
    for split in ("dev", "heldout"):
        rows, sha = bank(split, S, client, tok, mcfg["embedding_model"])
        p = OUT / f"bank_{split}.jsonl"
        p.write_text("".join(json.dumps(r) + "\n" for r in rows))
        man[f"bank_{split}"] = {"file": p.name, "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                                "source_protocol_sha256": sha, "n_rows": len(rows)}
    dev_proto, _ = P.load_protocol("dev")
    cb = ctx_bank(S, tok, [s["user"] for s in dev_proto["sessions"]])
    p = OUT / "ctx_bank.json"
    p.write_text(json.dumps(cb))
    man["ctx_bank"] = {"file": p.name, "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                       "tokens": {k: tok.n_tokens(v) for k, v in cb.items()}}
    (OUT / "MANIFEST.json").write_text(json.dumps(man, indent=1))
    print(json.dumps(man, indent=1))


if __name__ == "__main__":
    main()
