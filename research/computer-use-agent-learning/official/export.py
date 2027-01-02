"""Copy D50 and D52 runs into the repository: what was sent, answered, parsed and measured. No screenshots, no benchmark prompt text, no databases.
usage: export.py RUNS_DIR OUT_DIR BASE.tgz       RUNS_DIR/CONDITION/TASK, or RUNS_DIR/TASK"""
import hashlib, json, shutil, sys
from pathlib import Path
from statediff import diff, lines, rows, unpack


def slim(row):
    """The system prompt and the task text are the benchmark's: kept as a hash. Pictures already are."""
    M = row["request"]; h = lambda x: hashlib.sha256(json.dumps(x).encode()).hexdigest()[:12]
    return {**row, "request": [{"role": m["role"], "hash": h(m["content"])} if i < 2 else m for i, m in enumerate(M)]}


if __name__ == "__main__":
    src, out = map(Path, sys.argv[1:3]); base = rows(unpack(sys.argv[3]))
    for d in sorted(p for p in [*src.glob("*"), *src.glob("*/*")] if p.is_dir() and (p / "result.txt").exists() and (p / "changed.tgz").exists()):
        to = out if d.parent == src else out / d.parent.name; to.mkdir(parents=True, exist_ok=True)
        (to / f"{d.name}.steps.jsonl").write_text("".join(json.dumps(slim(json.loads(x)), ensure_ascii=False) + "\n" for x in d.with_suffix(".context").read_text().splitlines()))
        for s in (".effect", ".usage"): shutil.copy(d.with_suffix(s), to / (d.name + s))
        (to / f"{d.name}.state.txt").write_text("\n".join(lines(diff(base, rows(unpack(sys.argv[3], d / "changed.tgz"))), 8, 300)) + "\n"); print(to.name, d.name)
