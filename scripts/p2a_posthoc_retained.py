"""Post-hoc raw_forgotten_retained for runs whose raw.jsonl predates that field (read-only on stores).
python scripts/p2a_posthoc_retained.py results/p2a/dev_dev1 dev"""
import json, sqlite3, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from adaptive_memory.eval.facts import gold_facts
run, split = Path(sys.argv[1]), sys.argv[2]
data = json.load(open(Path(__file__).resolve().parents[1] / "datasets" / "p2a" / f"p2a_{split}.json"))
dl = data["dialogues"]
out = {}
for d in dl:
    did = d["dialogue_id"]
    vals = [f["value"] for f in gold_facts(d) if f["forgotten"]]
    if not vals:
        continue
    for m in ("M3", "M4"):
        dbs = list((run / "stores" / m / did).glob("*.sqlite"))
        if not dbs:
            continue
        db = sqlite3.connect(f"file:{dbs[0]}?mode=ro", uri=True)
        n = sum(db.execute("SELECT COUNT(*) FROM raw_turns WHERE status='active' AND text LIKE ?", (f"%{v}%",)).fetchone()[0] for v in vals)
        tot = sum(db.execute("SELECT COUNT(*) FROM raw_turns WHERE text LIKE ?", (f"%{v}%",)).fetchone()[0] for v in vals)
        out.setdefault(m, {})[did] = {"forgotten_values": vals, "active_raw_turns_mentioning": n, "all_raw_turns_mentioning": tot}
summ = {m: {"dialogues": len(v), "dialogues_with_retained": sum(x["active_raw_turns_mentioning"] > 0 for x in v.values()),
            "retained_turns": sum(x["active_raw_turns_mentioning"] for x in v.values()),
            "mentioning_turns": sum(x["all_raw_turns_mentioning"] for x in v.values())} for m, v in out.items()}
(run / "raw_forgotten_retained_posthoc.json").write_text(json.dumps({"summary": summ, "per_dialogue": out}, indent=1))
print(json.dumps(summ, indent=1))
