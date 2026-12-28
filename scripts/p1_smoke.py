"""P1 memory smoke test: 20 synthetic scenarios against the real local stack (Gemma 4 E4B + Nomic + SQLite + LanceDB).

Scoring (kept separate on purpose):
  * operation accuracy  : per annotated turn, the SET of non-NOOP operation types must equal one of the allowed
                          gold alternatives (e.g. UPDATE  or  {ADD, DELETE}); NOOP/[] means "store unchanged".
  * state accuracy      : final SQLite store satisfies required_active / required_inactive / forbidden_active /
                          max_active_matching / max_active_total checks (case-insensitive substring).
  * answer accuracy     : QA answer contains every expect_any group (any alternative) and expect_all strings and
                          no forbidden string; abstention questions must abstain. Deterministic string matching,
                          no LLM judge.
"""
from __future__ import annotations

import csv
import json
import re
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.llm.client import LMStudioClient  # noqa: E402
from adaptive_memory.memory.embedder import NomicEmbedder  # noqa: E402
from adaptive_memory.memory.llm_ops import LMStudioJSONLLM  # noqa: E402
from adaptive_memory.memory.pipeline import MemoryManager, op_to_dict  # noqa: E402
from adaptive_memory.memory.store import SQLiteStore  # noqa: E402
from adaptive_memory.memory.vector import LanceIndex  # noqa: E402
from adaptive_memory.runtime.prompts import PromptBuilder  # noqa: E402

OUT = ROOT / "results" / "p1"
ABSTAIN_RE = re.compile(r"(don't|do not|doesn't|does not) (know|have)|no (information|record|memor)|not (sure|available|"
                        r"mentioned|provided)|unknown|cannot (find|determine)", re.I)


def make_manager(store_dir: Path, client, mcfg, llm, tok):
    return MemoryManager(SQLiteStore(store_dir / "meta.sqlite"), LanceIndex(store_dir / "lance", mcfg["embedding_dim"]),
                         NomicEmbedder(client, mcfg["embedding_model"], mcfg["embedding_dim"]), llm, mcfg,
                         token_counter=tok)


def score_ops(ops, allowed):
    got = sorted({o["event"] for o in ops if o["event"] != "NOOP"})
    return any(sorted(set(a)) == got for a in allowed), got


def check_state(mm, user, st):
    rows = mm.store.list(user, None)
    act = [r.text.lower() for r in rows if r.status == "active"]
    inact = [r.text.lower() for r in rows if r.status != "active"]
    fails = []
    for k in st.get("required_active", []):
        if not any(k.lower() in t for t in act): fails.append(f"missing active '{k}'")
    for k in st.get("required_inactive", []):
        if not any(k.lower() in t for t in inact): fails.append(f"no superseded/deleted memory with '{k}'")
    for k in st.get("forbidden_active", []):
        if any(k.lower() in t for t in act): fails.append(f"forbidden active '{k}'")
    for k, n in st.get("max_active_matching", {}).items():
        c = sum(k.lower() in t for t in act)
        if c > n: fails.append(f"{c} active memories match '{k}' (max {n})")
    if "max_active_total" in st and len(act) > st["max_active_total"]:
        fails.append(f"{len(act)} active memories (max {st['max_active_total']})")
    return not fails, fails, {"active": act, "inactive": inact}


def score_answer(ans, qa):
    a = ans.lower()
    if any(f.lower() in a for f in qa.get("forbid", [])):
        return False, "forbidden content in answer"
    if qa.get("abstain"):
        return (bool(ABSTAIN_RE.search(ans)), "abstained" if ABSTAIN_RE.search(ans) else "did not abstain")
    for grp in qa.get("expect_any", []):
        if not any(x.lower() in a for x in grp):
            return False, f"missing any of {grp}"
    for x in qa.get("expect_all", []):
        if x.lower() not in a:
            return False, f"missing '{x}'"
    return True, "ok"


def main():
    rcfg, mcfg = load_config("runtime.yaml"), load_config("memory.yaml")
    data = json.loads((ROOT / "tests" / "integration" / "scenarios.json").read_text())
    client = LMStudioClient(rcfg["server"]["base_url"], rcfg["server"]["rest_base_url"], rcfg["server"]["timeout_s"])
    pb = PromptBuilder(rcfg["models"]["primary_tokenizer_dir"], 0)
    stores = OUT / "stores"
    shutil.rmtree(stores, ignore_errors=True)
    raw = open(OUT / "raw_p1.jsonl", "w")
    turn_rows, qa_rows, sc_rows = [], [], []
    llm_calls = []
    t_all = time.perf_counter()
    for sc in data["scenarios"]:
        sid, user = sc["id"], f"user-{sc['id']}"
        sdir = stores / sid
        llm = LMStudioJSONLLM(client, mcfg["llm_model"], mcfg["temperature"], mcfg["seed"], mcfg["reasoning_effort"],
                              mcfg["max_tokens_decide"])
        for sess in sc["sessions"]:
            mm = make_manager(sdir, client, mcfg, llm, pb.n_tokens)   # new process-like instance per session
            recent = []
            for ti, turn in enumerate(sess["turns"]):
                t0 = time.perf_counter()
                ops = [op_to_dict(o) for o in mm.add_turn(user, sess["session_id"], ti, turn["messages"], recent,
                                                          session_date=sess["date"])]
                dt = time.perf_counter() - t0
                recent += turn["messages"]
                ok, got = score_ops(ops, turn["expect_ops"]) if turn["expect_ops"] is not None else (None, None)
                row = {"scenario": sid, "category": sc["category"], "session": sess["session_id"], "turn": ti,
                       "user_msg": turn["messages"][0]["content"], "expected": turn["expect_ops"], "got": got,
                       "op_correct": ok, "ops": ops, "ingest_s": dt,
                       "fallbacks": sum(o["decided_by"] in ("fallback", "extract_failed") for o in ops),
                       "retries": sum(bool(o["errors"]) for o in ops)}
                turn_rows.append(row)
                raw.write(json.dumps({"type": "turn", **row}) + "\n"); raw.flush()
                print(f"{sid} {sess['session_id']}.{ti} op={'OK ' if ok else 'BAD'} got={got} exp={turn['expect_ops']} "
                      f"({dt:.1f}s)", flush=True)
            mm.store.close()
        mm = make_manager(sdir, client, mcfg, llm, pb.n_tokens)  # fresh instance for recall (cross-session)
        st_ok, st_fail, st_dump = check_state(mm, user, sc["state"])
        sc_qa = []
        for qa in sc["qa"]:
            t0 = time.perf_counter()
            out = mm.answer(user, qa["q"], today=qa.get("today", "2026-06-01"))
            dt = time.perf_counter() - t0
            ok, why = score_answer(out["answer"], qa)
            qrow = {"scenario": sid, "category": sc["category"], "question": qa["q"], "answer": out["answer"],
                    "answer_correct": ok, "why": why, "abstain_expected": bool(qa.get("abstain")),
                    "context_tokens": out["context_tokens"], "n_retrieved": len(out["retrieved"]),
                    "retrieved": out["retrieved"], "answer_s": dt, "llm_ok": out["ok"]}
            qa_rows.append(qrow); sc_qa.append(ok)
            raw.write(json.dumps({"type": "qa", **qrow}) + "\n"); raw.flush()
            print(f"{sid} QA {'OK ' if ok else 'BAD'} q={qa['q']!r} a={out['answer']!r} ({why})", flush=True)
        hist = mm.store.history(user)
        mm.store.close()
        sc_turns = [r for r in turn_rows if r["scenario"] == sid and r["op_correct"] is not None]
        srow = {"scenario": sid, "category": sc["category"],
                "op_accuracy": sum(r["op_correct"] for r in sc_turns) / len(sc_turns),
                "state_ok": st_ok, "state_failures": "; ".join(st_fail), "answer_accuracy": sum(sc_qa) / len(sc_qa),
                "e2e_pass": st_ok and all(sc_qa) and all(r["op_correct"] for r in sc_turns),
                "n_active": len(st_dump["active"]), "n_inactive": len(st_dump["inactive"]),
                "n_llm_calls": len(llm.calls), "llm_prompt_tokens": sum(c["prompt_tokens"] or 0 for c in llm.calls),
                "llm_completion_tokens": sum(c["completion_tokens"] or 0 for c in llm.calls),
                "llm_time_s": sum(c["e2e_s"] for c in llm.calls)}
        sc_rows.append(srow)
        llm_calls += [{"scenario": sid, **c} for c in llm.calls]
        raw.write(json.dumps({"type": "scenario", **srow, "state": st_dump, "history": hist}) + "\n"); raw.flush()
    raw.close()
    wall = time.perf_counter() - t_all

    with open(OUT / "summary_scenarios.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(sc_rows[0])); w.writeheader(); w.writerows(sc_rows)
    with open(OUT / "summary_turns.csv", "w", newline="") as f:
        keys = ["scenario", "category", "session", "turn", "user_msg", "expected", "got", "op_correct", "fallbacks",
                "retries", "ingest_s"]
        w = csv.DictWriter(f, fieldnames=keys); w.writeheader()
        w.writerows({k: (json.dumps(r[k]) if k in ("expected", "got") else r[k]) for k in keys} for r in turn_rows)
    with open(OUT / "summary_qa.csv", "w", newline="") as f:
        keys = ["scenario", "category", "question", "answer", "answer_correct", "why", "abstain_expected",
                "context_tokens", "n_retrieved", "answer_s"]
        w = csv.DictWriter(f, fieldnames=keys); w.writeheader(); w.writerows({k: r[k] for k in keys} for r in qa_rows)
    with open(OUT / "llm_calls.jsonl", "w") as f:
        f.writelines(json.dumps(c) + "\n" for c in llm_calls)

    ann = [r for r in turn_rows if r["op_correct"] is not None]
    bycat = defaultdict(lambda: {"op": [], "qa": [], "state": []})
    for r in ann: bycat[r["category"]]["op"].append(r["op_correct"])
    for r in qa_rows: bycat[r["category"]]["qa"].append(r["answer_correct"])
    for r in sc_rows: bycat[r["category"]]["state"].append(r["state_ok"])
    summary = {
        "n_scenarios": len(sc_rows), "n_annotated_turns": len(ann), "n_questions": len(qa_rows), "wall_s": wall,
        "operation_accuracy_turn": sum(r["op_correct"] for r in ann) / len(ann),
        "state_accuracy_scenario": sum(r["state_ok"] for r in sc_rows) / len(sc_rows),
        "answer_accuracy": sum(r["answer_correct"] for r in qa_rows) / len(qa_rows),
        "abstention_accuracy": (lambda xs: sum(xs) / len(xs) if xs else None)(
            [r["answer_correct"] for r in qa_rows if r["abstain_expected"]]),
        "non_abstention_answer_accuracy": (lambda xs: sum(xs) / len(xs) if xs else None)(
            [r["answer_correct"] for r in qa_rows if not r["abstain_expected"]]),
        "e2e_scenario_pass_rate": sum(r["e2e_pass"] for r in sc_rows) / len(sc_rows),
        "fallback_ops": sum(r["fallbacks"] for r in ann), "ops_with_retry": sum(r["retries"] for r in turn_rows),
        "llm_calls": len(llm_calls),
        "llm_call_latency_s_median": sorted(c["e2e_s"] for c in llm_calls)[len(llm_calls) // 2],
        "mean_context_tokens": sum(r["context_tokens"] for r in qa_rows) / len(qa_rows),
        "by_category": {k: {"op_acc": sum(v["op"]) / len(v["op"]) if v["op"] else None,
                            "answer_acc": sum(v["qa"]) / len(v["qa"]) if v["qa"] else None,
                            "state_acc": sum(v["state"]) / len(v["state"])} for k, v in sorted(bycat.items())},
    }
    (OUT / "summary_p1.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
