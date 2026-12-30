"""Write one official task per file. The five tasks were fixed on 2026-12-30 before any run:
first use of each kind of cross-application request with a short rubric. usage: pick.py CLONE OUT"""
import json, sys
from pathlib import Path

IDS = ["situated_action-f012", "retrieval-f009", "situated_action-f007", "contradiction-f011", "aggregation-f004"]
if __name__ == "__main__":
    tasks = {t["id"]: t for t in json.loads((Path(sys.argv[1]) / "tasks/final/all_tasks_with_grading.json").read_text())}
    Path(sys.argv[2]).mkdir(parents=True, exist_ok=True)
    for i in IDS: (Path(sys.argv[2]) / f"{i}.json").write_text(json.dumps([tasks[i]], indent=1))
