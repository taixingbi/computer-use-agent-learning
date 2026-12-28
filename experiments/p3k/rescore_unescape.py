"""Supplementary rescoring (NOT the primary scorer): remove markdown backslash escapes
(e.g. `q8\\_0` -> `q8_0`) from answers before value matching. Applies to value questions only;
yes/no and removed-document questions are unchanged. The primary `correct` field is never modified."""
import json, sys
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "p3l"))
import dev as DEV  # noqa: E402

R = Path("results/p3k")
out = {}
for d, tag in [("k4_dev", "k4_dev"), ("k5_dev", "k5_dev"), ("k6gen_dev", "k6gen_dev"), ("k6gen_scrub_dev", "k6gen_scrub_dev")]:
    f = R / d / f"annotated_{tag}.jsonl"
    if not f.exists():
        continue
    rows = [json.loads(l) for l in open(f)]
    arm = defaultdict(lambda: [0, 0, 0])
    changed = 0
    for r in rows:
        if r.get("turn_kind", "q") != "q" and "correct" not in r:
            continue
        if "correct" not in r:
            continue
        key = "|".join(str(r.get(k)) for k in ("strategy", "budget", "mem_frac", "doc_query", "routing", "rebuild_rule"))
        c = bool(r["correct"])
        exp = r.get("expect") or []
        c2 = c
        if exp and exp not in (["yes"], ["no"]) and not c:
            a = (r.get("answer") or "").replace("\\", "")
            c2 = any(DEV.has(a, v) for v in exp)
        changed += c2 != c
        arm[key][0] += 1; arm[key][1] += c; arm[key][2] += c2
    out[d] = {"rows": len(rows), "flipped_to_correct": changed,
              "arms": {k: {"n": n, "acc": a / n, "acc_unescaped": b / n, "delta": (b - a) / n} for k, (n, a, b) in sorted(arm.items())}}
(R / "rescore_unescape.json").write_text(json.dumps(out, indent=1))
for d, v in out.items():
    print(d, v["rows"], "flipped", v["flipped_to_correct"], "max delta", max(x["delta"] for x in v["arms"].values()))
