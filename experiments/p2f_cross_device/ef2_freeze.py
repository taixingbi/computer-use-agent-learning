"""E-F2 step 1 (MacBook only, once): freeze a stratified 30-question subset of the P2-B LongMemEval pilot and the
exact reader prompts for struct / rag / oracle, built by scripts/p2b_longmemeval.build_msgs from the P2-B pilot
index (struct_fb is composed from struct + rag at analysis time, as in P2-B).

Outputs
  datasets/p2f/ef2_subset.json           question ids, strata, seed (committed)
  datasets/p2f/ef2_MANIFEST.json         sha256 of every frozen prompt + of the frozen file (committed)
  data/p2f/ef2_frozen.jsonl              the prompts (contain LongMemEval text; data/ is git-ignored like the
                                         dataset itself; transfer with the dataset and verify against the manifest)
Every frozen context is checked against the P2-B pilot row (ctx_tokens must match), so E-F2 replays the pilot's
inputs exactly. Running it again refuses to overwrite.
"""
import hashlib
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, client, load_config, load_script  # noqa: E402

SEED, N = 2026, 30
CONDS = ["struct", "rag", "oracle"]


def stratified(rows, n, seed):
    strata = defaultdict(list)
    for r in rows:
        strata[(r["qtype"], bool(r["abs"]))].append(r["qid"])
    tot = sum(len(v) for v in strata.values())
    quota = {k: n * len(v) / tot for k, v in strata.items()}
    alloc = {k: int(q) for k, q in quota.items()}
    for k in sorted(quota, key=lambda k: (-(quota[k] - alloc[k]), k))[: n - sum(alloc.values())]:
        alloc[k] += 1
    rng = random.Random(seed)
    pick = {k: sorted(rng.sample(sorted(strata[k]), alloc[k])) for k in sorted(strata)}
    return pick, alloc


def main():
    sub_p, man_p, frz_p = (ROOT / "datasets/p2f/ef2_subset.json", ROOT / "datasets/p2f/ef2_MANIFEST.json",
                           ROOT / "data/p2f/ef2_frozen.jsonl")
    if frz_p.exists() or sub_p.exists():
        sys.exit("already frozen; refusing to overwrite")
    p2b = load_script("p2b_longmemeval")
    L, LanceIndex, SQLiteStore = p2b.L, p2b.LanceIndex, p2b.SQLiteStore
    pilot = [json.loads(l) for l in open(ROOT / "results/p2b/pilot/answers.jsonl")]
    oracle_rows = [r for r in pilot if r["cond"] == "oracle"]
    pick, alloc = stratified(oracle_rows, N, SEED)
    qids = [q for k in sorted(pick) for q in pick[k]]
    ref = {(r["qid"], r["cond"]): r for r in pilot}
    rcfg, mcfg = load_config("runtime.yaml"), load_config("memory.yaml")
    S = L.load(ROOT / "data/longmemeval/longmemeval_s_cleaned.json")
    O = L.load(ROOT / "data/longmemeval/longmemeval_oracle.json")
    db = ROOT / "results/p2b/pilot/index"
    ix = {k: LanceIndex(db / "lance", 768, table=k) for k in ("raw_reduced", "raw_full", "struct")}
    store = SQLiteStore(db / "struct.sqlite")
    tok = p2b.PromptBuilder(rcfg["models"]["primary_tokenizer_dir"], 0)
    c = client(rcfg)
    items, mismatches = [], []
    for qid in qids:
        q = S[qid]
        rr = {r["round"]: r for r in L.rounds(q, L.reduced_haystack(q))}
        rf = {r["round"]: r for r in L.rounds(q, list(range(len(q["haystack_sessions"]))))}
        qv = c.embed(mcfg["embedding_model"], [f"search_query: {q['question']}"])[0]
        for cond in CONDS:
            msgs, ctx, sessions, n_items = p2b.build_msgs(q, cond, rr, rf, qv, ix, store, O, tok)
            ct = tok.n_tokens(ctx)
            pr = ref[(qid, cond)]
            if ct != int(pr["ctx_tokens"]):
                mismatches.append({"qid": qid, "cond": cond, "frozen": ct, "pilot": pr["ctx_tokens"]})
            items.append({"qid": qid, "cond": cond, "qtype": q["question_type"], "abs": L.is_abs(q),
                          "question": q["question"], "answer": q["answer"], "question_date": q["question_date"],
                          "answer_session_ids": q["answer_session_ids"], "retrieved_sessions": sessions,
                          "n_items": n_items, "ctx_tokens": ct, "messages": msgs,
                          "params": {"temperature": 0.0, "seed": 1234, "max_tokens": 128,
                                     "reasoning_effort": "none"},
                          "pilot_ref": {k: pr[k] for k in ("answer", "strict", "prompt_tokens")}})
    store.close()
    if mismatches:
        print("MISMATCH vs pilot:", mismatches)
        sys.exit("frozen prompts differ from the P2-B pilot; not writing")
    frz_p.parent.mkdir(parents=True, exist_ok=True); sub_p.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(it, sort_keys=True) for it in items]
    frz_p.write_text("\n".join(lines) + "\n")
    sub_p.write_text(json.dumps({"seed": SEED, "n": N, "source": "results/p2b/pilot (100-question pilot)",
                                 "allocation": {f"{k[0]}|abs={k[1]}": v for k, v in sorted(alloc.items())},
                                 "qids": qids, "conds": CONDS + ["struct_fb (composed)"]}, indent=1))
    man_p.write_text(json.dumps({"frozen_file": "data/p2f/ef2_frozen.jsonl",
                                 "sha256": hashlib.sha256(frz_p.read_bytes()).hexdigest(),
                                 "items": {f"{it['qid']}|{it['cond']}": hashlib.sha256(l.encode()).hexdigest()
                                           for it, l in zip(items, lines)}}, indent=1))
    print("frozen", len(items), "prompts;", {f"{k[0]}|{k[1]}": v for k, v in alloc.items()})


if __name__ == "__main__":
    main()
