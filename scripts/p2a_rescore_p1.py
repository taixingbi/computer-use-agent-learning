"""Strict gold-atomic-fact re-scoring of the ORIGINAL P1 run (read-only). Original P1 scores are reported alongside."""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.eval.facts import score_answer, score_store  # noqa: E402

gold = json.loads((ROOT / "datasets/p1_gold_facts.json").read_text())["facts"]
sc_rows = {r["scenario"]: r for r in map(json.loads, open(ROOT / "results/p1/run1/raw_p1.jsonl")) if r["type"] == "scenario"}
qa_rows = [r for r in map(json.loads, open(ROOT / "results/p1/run1/raw_p1.jsonl")) if r["type"] == "qa"]
scen = {s["id"]: s for s in json.loads((ROOT / "tests/integration/scenarios.json").read_text())["scenarios"]}
out, tot = [], {"rec": 0, "n": 0, "sup": 0, "act": 0, "stale": 0, "leak": 0}
for sid, r in sorted(sc_rows.items()):
    s = score_store(r["state"]["active"], gold[sid])
    cur = sum(1 for f in gold[sid] if f["status"] == "current" and not f["forgotten"])
    tot["rec"] += sum(s["recalled"].values()); tot["n"] += cur
    tot["sup"] += s["supported"]; tot["act"] += s["n_active"]; tot["stale"] += s["stale"]; tot["leak"] += s["forgotten_leak_memories"]
    out.append({"scenario": sid, "category": r["category"], "p1_state_ok": r["state_ok"], "p1_op_accuracy": r["op_accuracy"],
                "p1_answer_accuracy": r["answer_accuracy"], "strict_recall": s["recall"], "strict_precision": s["precision"],
                "missed": ";".join(k for k, v in s["recalled"].items() if not v), "stale": s["stale"],
                "forgotten_leak": s["forgotten_leak_memories"], "unsupported": s["unsupported"],
                "preservation": json.dumps(s["preservation"])})
q_strict = []
for q in qa_rows:
    qa = next(x for x in scen[q["scenario"]]["qa"] if x["q"] == q["question"])
    ok, why = score_answer(q["answer"], qa)
    q_strict.append({"scenario": q["scenario"], "question": q["question"], "answer": q["answer"],
                     "p1_correct": q["answer_correct"], "strict_correct": ok, "why": why})
OUT = ROOT / "results/p2a"; OUT.mkdir(parents=True, exist_ok=True)
with open(OUT / "p1_rescore_scenarios.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
with open(OUT / "p1_rescore_qa.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(q_strict[0])); w.writeheader(); w.writerows(q_strict)
summ = {"p1_original": json.loads((ROOT / "results/p1/run1/summary_p1.json").read_text()),
        "strict": {"fact_recall": tot["rec"] / tot["n"], "fact_precision": tot["sup"] / tot["act"], "n_gold_current": tot["n"],
                   "n_active": tot["act"], "stale_memories": tot["stale"], "forgotten_leaks": tot["leak"],
                   "answer_accuracy_strict_rule": sum(q["strict_correct"] for q in q_strict) / len(q_strict)}}
summ["p1_original"] = {k: summ["p1_original"][k] for k in ("operation_accuracy_turn", "state_accuracy_scenario", "answer_accuracy")}
(OUT / "p1_rescore_summary.json").write_text(json.dumps(summ, indent=1))
print(json.dumps(summ, indent=1))
print([ (o["scenario"], o["missed"]) for o in out if o["missed"]])
