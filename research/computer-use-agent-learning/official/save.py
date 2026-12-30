"""Copy finished runs into the repository without screenshots, and count loops. usage: save.py OUT LABEL=RESULTDIR..."""
import json, shutil, sys
from pathlib import Path


def summary(task_dir):
    rows = [json.loads(x) for x in (task_dir / "traj.jsonl").read_text().splitlines()]
    sent = [r["action"] for r in rows]
    run = best = 1
    for a, b in zip(sent, sent[1:]):
        run = run + 1 if a == b else 1; best = max(best, run)
    return {"task": task_dir.name, "steps": len(rows), "dropped": sent.count("TOOL_CALL"),
            "longest_same_action_run": best, "ended_by_model": bool(rows) and bool(rows[-1]["done"])}


if __name__ == "__main__":
    out, table = Path(sys.argv[1]), []
    for pair in sys.argv[2:]:
        label, src = pair.split("=", 1)
        for d in sorted(p for p in Path(src).iterdir() if (p / "result.txt").exists()):
            to = out / label / d.name; to.mkdir(parents=True, exist_ok=True)
            for f in ("traj.jsonl", "osworld_full_traj_result.json"):
                if (d / f).exists(): shutil.copy(d / f, to / f)
            table.append({"batch": label, **summary(d)})
    (out / "summary.json").write_text(json.dumps(table, indent=1) + "\n")
    for r in table: print(r)
