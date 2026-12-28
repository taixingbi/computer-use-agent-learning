"""P2-A: memory extraction fidelity, M0-M5 on the synthetic dev or test split.

python scripts/p2a_fidelity.py --split dev --limit 2 --tag smoke
python scripts/p2a_fidelity.py --split test --tag final
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.eval.facts import ABSTAIN_RE, gold_facts, score_answer, score_answer_p1, score_store  # noqa: E402
from adaptive_memory.llm.client import LMStudioClient  # noqa: E402
from adaptive_memory.memory.embedder import NomicEmbedder  # noqa: E402
from adaptive_memory.memory.llm_ops import LMStudioJSONLLM  # noqa: E402
from adaptive_memory.memory import p2_methods  # noqa: E402
from adaptive_memory.memory.p2_methods import EvidenceLayer, answer_raw, answer_structured, make_extractor  # noqa: E402
from adaptive_memory.memory.pipeline import MemoryManager, op_to_dict  # noqa: E402
from adaptive_memory.memory.store import SQLiteStore  # noqa: E402
from adaptive_memory.memory.vector import LanceIndex  # noqa: E402
from adaptive_memory.runtime import monitor as mon  # noqa: E402
from adaptive_memory.runtime.prompts import PromptBuilder  # noqa: E402

INGEST = ["M0", "M1", "M2", "M3", "M4", "M2u"]   # M5 reuses the M3 store + raw index, M5u the M2u store
ANSWER = ["M0", "M1", "M2", "M3", "M4", "M5", "M2u", "M5u"]
FALLBACK_OF = {"M5": "M3", "M5u": "M2u"}
RAW_K, RAW_BUDGET = 8, 1024
MERGE_UPDATE = True   # P2-E dev2 (dev-derived); --no-merge reproduces p2e dev1


def build(method, sdir, client, mcfg, tok):
    emb = NomicEmbedder(client, mcfg["embedding_model"], mcfg["embedding_dim"])
    llm = LMStudioJSONLLM(client, mcfg["llm_model"], mcfg["temperature"], mcfg["seed"], mcfg["reasoning_effort"], 1024)
    store = SQLiteStore(sdir / "meta.sqlite")
    counters: dict = {}
    ev = None
    if method in ("M2", "M3", "M4", "M2u"):
        ev = EvidenceLayer(store, LanceIndex(sdir / "lance", mcfg["embedding_dim"], table="raw"), emb)
    if method == "M4":
        return {"mm": None, "llm": llm, "ev": ev, "counters": counters, "store": store}
    cfg = {**mcfg, "canonical_write": method in ("M2", "M3", "M2u"),
           "noop_guard": method in ("M2", "M3", "M2u") and p2_methods.DEV_FIXES,
           "update_integrity": method == "M2u", "merge_update": method == "M2u" and MERGE_UPDATE}
    kw = {}
    if method != "M0":
        kw["extractor"] = make_extractor(method, llm, mcfg["llm_retries"], counters)
    if ev is not None:
        kw.update(on_write=ev.on_write, on_delete=ev.on_delete)
    if method == "M2u":
        kw["slot_lookup"] = ev.slot_of
    mm = MemoryManager(store, LanceIndex(sdir / "lance", mcfg["embedding_dim"]), emb, llm, cfg, token_counter=tok, **kw)
    return {"mm": mm, "llm": llm, "ev": ev, "counters": counters, "store": store}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--dataset", choices=["p2a", "p2e"], default="p2a")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--tag", default="run")
    ap.add_argument("--methods", default="M0,M1,M2,M3,M4,M5", help="M5 requires M3")
    ap.add_argument("--no-dev-fixes", action="store_true", help="M2/M3 as in run dev1 (before dev-derived fixes)")
    ap.add_argument("--no-merge", action="store_true", help="M2u without merge_update (as in p2e dev1)")
    a = ap.parse_args()
    global INGEST, ANSWER
    sel = a.methods.split(",")
    ANSWER = [m for m in ANSWER if m in sel]
    INGEST = [m for m in INGEST if m in sel or any(FALLBACK_OF.get(x) == m for x in sel)]
    p2_methods.DEV_FIXES = not a.no_dev_fixes
    global MERGE_UPDATE
    MERGE_UPDATE = not a.no_merge
    rcfg, mcfg = load_config("runtime.yaml"), load_config("memory.yaml")
    data = json.loads((ROOT / "datasets" / a.dataset / f"{a.dataset}_{a.split}.json").read_text())
    dialogues = data["dialogues"][: a.limit] if a.limit else data["dialogues"]
    out = ROOT / "results" / a.dataset / f"{a.split}_{a.tag}"
    shutil.rmtree(out, ignore_errors=True)
    (out / "stores").mkdir(parents=True)
    client = LMStudioClient(rcfg["server"]["base_url"], rcfg["server"]["rest_base_url"], rcfg["server"]["timeout_s"])
    tok = PromptBuilder(rcfg["models"]["primary_tokenizer_dir"], 0).n_tokens
    guard = mon.SafetyGuard(rcfg["safety"])
    raw = open(out / "raw.jsonl", "w")
    meta = {"dataset": a.dataset, "split": a.split, "tag": a.tag, "n_dialogues": len(dialogues), "power_start": mon.power_state(),
            "dataset_sha_manifest": json.loads((ROOT / "datasets" / a.dataset / "MANIFEST.json").read_text())[a.split]["sha256"],
            "memory_cfg": mcfg, "raw_k": RAW_K, "methods": ANSWER, "dev_fixes": p2_methods.DEV_FIXES, "merge_update": MERGE_UPDATE, "raw_budget": RAW_BUDGET, "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    t_all = time.perf_counter()
    for dl in dialogues:
        did, user = dl["dialogue_id"], "u"
        facts = gold_facts(dl)
        systems = {}
        for method in INGEST:
            if (r := guard.check()):
                raise SystemExit(f"SAFETY ABORT: {r}")
            sdir = out / "stores" / method / did
            sysm = build(method, sdir, client, mcfg, tok)
            systems[method] = sysm
            for s in dl["sessions"]:
                recent = []
                for ti, t in enumerate(s["turns"]):
                    msgs = [{"role": "user", "content": t["text"]}]
                    t0 = time.perf_counter()
                    n0 = len(sysm["llm"].calls)
                    ops = []
                    if sysm["ev"] is not None:
                        rid = sysm["ev"].add_raw_turn(user, s["session_id"], ti, s["date"], "user", t["text"])
                        sysm["ev"].current_turn = {"raw_turn_id": rid, "text": t["text"]}
                    if sysm["mm"] is not None:
                        ops = [op_to_dict(o) for o in sysm["mm"].add_turn(user, s["session_id"], ti, msgs, recent,
                                                                          session_date=s["date"])]
                    dt = time.perf_counter() - t0
                    calls = sysm["llm"].calls[n0:]
                    raw.write(json.dumps({"type": "turn", "dialogue": did, "method": method, "session": s["session_id"],
                                          "turn": ti, "text": t["text"], "ops": ops, "ingest_s": dt,
                                          "llm_calls": len(calls), "prompt_tokens": sum(c["prompt_tokens"] or 0 for c in calls),
                                          "completion_tokens": sum(c["completion_tokens"] or 0 for c in calls),
                                          "llm_s": sum(c["e2e_s"] for c in calls),
                                          "fallbacks": sum(o["decided_by"] in ("fallback", "extract_failed") for o in ops)})
                              + "\n")
                    recent += msgs
            st = sysm["store"]
            active = [r.text for r in st.list(user, "active")]
            sc = score_store(active, facts) if method != "M4" else None
            ev_stats = None
            if sysm["ev"] is not None and method != "M4":
                rows = st.db.execute("SELECT evidence_verified FROM memory_evidence").fetchall()
                ev_stats = {"links": len(rows), "verified": sum(r[0] for r in rows)}
            forgotten_vals = [f["value"] for f in facts if f["forgotten"]]
            retained = None
            if sysm["ev"] is not None:
                retained = sum(st.db.execute("SELECT COUNT(*) FROM raw_turns WHERE status='active' AND text LIKE ?",
                                             (f"%{v}%",)).fetchone()[0] for v in forgotten_vals)
            raw.write(json.dumps({"type": "store", "dialogue": did, "method": method, "active": active, "score": sc,
                                  "raw_forgotten_retained": retained,
                                  "evidence": ev_stats, "counters": {k: v for k, v in sysm["counters"].items()
                                                                     if not isinstance(v, list)},
                                  "verify_missing": sysm["counters"].get("verify_missing", [])}) + "\n")
            raw.flush()
            print(f"{did} {method} ingest done: active={len(active)} "
                  f"recall={sc['recall'] if sc else 'n/a'} precision={sc['precision'] if sc else 'n/a'}", flush=True)
        # ---------------- QA
        ans_llm = LMStudioJSONLLM(client, mcfg["llm_model"], mcfg["temperature"], mcfg["seed"], mcfg["reasoning_effort"],
                                  mcfg["max_tokens_answer"])
        for qi, q in enumerate(dl["questions"]):
            for method in ANSWER:
                t0 = time.perf_counter()
                fb = False
                if method == "M4":
                    r = answer_raw(systems["M4"]["ev"], ans_llm, user, q["q"], dl["today"], RAW_K, tok, RAW_BUDGET)
                elif method in FALLBACK_OF:
                    s3 = systems[FALLBACK_OF[method]]
                    r = answer_structured(s3["mm"], ans_llm, user, q["q"], dl["today"], with_evidence=s3["ev"])
                    if ABSTAIN_RE.search(r["answer"]):
                        fb = True
                        r2 = answer_raw(s3["ev"], ans_llm, user, q["q"], dl["today"], RAW_K, tok, RAW_BUDGET)
                        r2["calls"] = r["calls"] + r2["calls"]
                        r2["context_tokens"] += r["context_tokens"]
                        r = r2
                else:
                    r = answer_structured(systems[method]["mm"], ans_llm, user, q["q"], dl["today"])
                dt = time.perf_counter() - t0
                ok, why = score_answer(r["answer"], q)
                ok1, _ = score_answer_p1(r["answer"], q)
                raw.write(json.dumps({"type": "qa", "dialogue": did, "method": method, "qi": qi, "q": q["q"],
                                      "qtype": q["type"], "abstain_expected": q["abstain"], "answer": r["answer"],
                                      "correct": ok, "correct_p1_rule": ok1, "why": why, "fallback": fb,
                                      "context_tokens": r["context_tokens"], "answer_s": dt,
                                      "llm_calls": len(r["calls"]),
                                      "prompt_tokens": sum(c["prompt_tokens"] or 0 for c in r["calls"])}) + "\n")
            raw.flush()
        print(f"{did} QA done ({len(dl['questions'])} q x {len(ANSWER)} methods)", flush=True)
        for sysm in systems.values():
            sysm["store"].close()
    meta["wall_s"] = time.perf_counter() - t_all
    meta["power_end"] = mon.power_state()
    (out / "meta.json").write_text(json.dumps(meta, indent=2))
    raw.close()
    print("DONE", out)


if __name__ == "__main__":
    main()
