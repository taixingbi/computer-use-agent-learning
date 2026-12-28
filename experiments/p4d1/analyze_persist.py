"""P4-D1 Phase C analysis over part 1 + part 2 (protocol section 6.4, Amendment 1). Runs with .venv/bin/python.

  python experiments/p4d1/analyze_persist.py results/p4d1/persist/persist.json results/p4d1/persist/part2.json out.json

Uses the unchanged analyze() from persist_tests.py (its source is executed without the MLX imports).
"""
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "persist_tests.py")).read()
ns = {"statistics": statistics}
exec(src[src.index("MODES = ("):src.index("def ids(")], ns)
exec(src[src.index("def med("):src.index("def main():")], ns)

p1 = json.load(open(sys.argv[1]))
p2 = json.load(open(sys.argv[2])) if len(sys.argv) > 2 and os.path.exists(sys.argv[2]) else {"cases": [], "damage": []}
merged = {"cases": p1["cases"] + p2["cases"], "damage": p1.get("damage", []) + p2["damage"]}
A, g = ns["analyze"](merged)
if A["C4_damage_cases"] == 0:                     # a vacuous pass is not a pass: no verified damage case ran
    g["C4"] = None
    g["phase_c"] = "C4 NOT RUN" if g["C1"] else g["phase_c"]
present = {(c["mode"], c["L"], c["seed"]) for c in merged["cases"]}
A["missing_cases"] = [[m, L, s] for L in ns["LENGTHS"] for s in ns["SEEDS"] for m in ns["MODES"] if (m, L, s) not in present]
A["skipped_part2"] = p2.get("skipped", [])
A["memory_release"] = p2.get("memory_release")
A["written_gb"] = {"part1": p1["written_total"] / 1e9, "part2": p2.get("written_total", 0) / 1e9}
A["per_case_restore_last"] = {f"{c['mode']}_{c['L']}_{c['seed']}": c["rows"][-1]["restore_s"] for c in merged["cases"]}
out = {"analysis": A, "gates": g}
json.dump(out, open(sys.argv[3], "w"), indent=1)
print(json.dumps(g))
for L, d in A["per_length"].items():
    print(L, {k: round(v, 3) for k, v in d.items() if isinstance(v, float)})
print({k: v for k, v in A.items() if k not in ("per_length", "per_case_restore_last", "memory_release")})
