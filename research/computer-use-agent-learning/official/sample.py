"""Frozen, stratified sample of 30 official tasks for D44. usage: sample.py CLONE OUT_DIR MANIFEST.json
Quotas follow the category sizes, with long_horizon cut because 25 steps cannot finish those. The four tasks on which the
adapters were developed in D43 are excluded. Tasks are drawn with a fixed seed and ordered so that every prefix is mixed:
when time runs out, the finished tasks are the first N, never a selection."""
import json, random, sys
from pathlib import Path

SEED = 44
USED = {"cua_only-f001", "situated_action-f012", "retrieval-f009", "situated_action-f007"}
QUOTA = {"situated_action": 8, "long_horizon": 6, "aggregation": 4, "retrieval": 4, "contradiction": 3,
         "preference_inference": 2, "counterfactual": 2, "cua_only": 1}


def draw(tasks):
    rng = random.Random(SEED); picks = []
    for cat, n in QUOTA.items():
        ids = sorted(t["id"] for t in tasks if t["category"] == cat and t["id"] not in USED); rng.shuffle(ids)
        picks += [((i + 0.5) / n, rng.random(), x) for i, x in enumerate(ids[:n])]
    return [x for _, _, x in sorted(picks)]


if __name__ == "__main__":
    src = Path(sys.argv[1]) / "tasks/final/all_tasks_with_grading.json"
    tasks = json.loads(src.read_text()); by = {t["id"]: t for t in tasks}
    assert len(by) == len(tasks)
    out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True); rows = []
    for i, x in enumerate(draw(tasks), 1):
        (out / f"{x}.json").write_text(json.dumps([by[x]], indent=1)); t = by[x]
        rows.append({"n": i, "id": x, "category": t["category"], "difficulty": t["difficulty"], "apps": len(t["apps_involved"]), "rubric_items": len(t["grading"]["rubrics"])})
    Path(sys.argv[3]).write_text(json.dumps({"seed": SEED, "quota": QUOTA, "excluded": sorted(USED), "tasks": rows}, indent=1) + "\n")
    for r in rows: print(*r.values())
