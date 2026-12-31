"""Local judge against the reference verdicts, and pass against pass. usage: judge_check.py REFERENCE.json PASS1_DIR [PASS2_DIR]
Pass directories hold TASK.json (osworld_full_traj_result.json of each run). The reference is Claude's, not human."""
import json, sys
from pathlib import Path


def load(d):
    out = {}
    for f in Path(d).glob("*.json"):
        R = json.loads(f.read_text())["rubric_results"]
        assert not any("Error judging" in r["reasoning"] or "Empty judge" in r["reasoning"] for r in R), f"judge error in {f}"
        out.update({(f.stem, r["rubric_id"]): bool(r["success"]) for r in R})
    return out


def against(ref, judged):
    """Counts over the judged items; `state_only` keeps those decided from databases and files alone."""
    res = {}
    for name, keep in (("all", lambda r: True), ("state_only", lambda r: r[1] == "state"), ("without_unsure", lambda r: "unsure" not in r)):
        P = [(bool(ref[t][i][0]), v) for (t, i), v in judged.items() if keep(ref[t][i])]
        res[name] = {"items": len(P), "agree": sum(a == b for a, b in P), "wrongly_passed": sum(b and not a for a, b in P),
                     "wrongly_failed": sum(a and not b for a, b in P), "passed_by_judge": sum(b for _, b in P)}
    return res


if __name__ == "__main__":
    ref = json.loads(Path(sys.argv[1]).read_text()); P = [load(d) for d in sys.argv[2:]]
    for d, p in zip(sys.argv[2:], P): print(d, json.dumps(against(ref, p), indent=1))
    if len(P) == 2:
        both = P[0].keys() & P[1].keys(); print("in both passes:", len(both), "changed:", sorted(k for k in both if P[0][k] != P[1][k]))
