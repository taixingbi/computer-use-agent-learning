"""D52: what happened in each quarter of a long run? Counted from the logs and screenshots. No model, no judge.
usage: progress.py RUNS_DIR [MILESTONES.json] [--out OUT.json]
MILESTONES.json, written by hand with evidence: {task: [{"name", "rubric": true|false, "step": first step at which it holds or null, "evidence"}]}"""
import io, json, sys
from pathlib import Path
from audit import faults, norm
from clean_history import removable
from context_replay import good
from feedback import changed_box
from format_replay import classify

SPAN = ((1, 25), (26, 50), (51, 75), (76, 100))


def read(f): return [json.loads(x) for x in Path(f).read_text().splitlines()] if Path(f).exists() else []


def small(png):
    from PIL import Image
    return Image.open(io.BytesIO(png)).convert("L").crop((0, 32, 1280, 800)).resize((160, 96))


def seen(a, others, share=.01):
    """Nearly the same picture as an earlier one: less than 1% of the shrunk picture differs clearly. The pointer alone is far below that."""
    from PIL import ImageChops
    return any(sum(ImageChops.difference(a, b).point(lambda v: v > 24 and 1).getdata()) < share * 160 * 96 for b in others)


def quarters(C, E, U, pictures):
    V = [c["reply"] for c in C]; calls = [norm(v) for v in V]; eff = {e["step"]: e for e in E}; new = {}; old = []
    for k, png in sorted(pictures.items()):
        p = small(png); new[k] = not seen(p, old); old.append(p)
    out = []
    for a, b in SPAN:
        K = [k for k in range(a, b + 1) if k <= len(V)]
        if not K: break
        e = [eff[k] for k in K if k in eff]; s = [classify(V[k - 1], C[k - 1]["parsed"]) for k in K]
        out.append({"steps": [K[0], K[-1]], "n": len(K), "announced_not_sent": sum(any(x.endswith("_not_sent") for x in faults(V[k - 1])) for k in K), "pointer_only": sum(bool(removable({1: V[k - 1]})) for k in K),
                    "no_usable_action": sum(not C[k - 1]["parsed"] and "<function=bash>" not in V[k - 1] for k in K), "ineffective": sum(x["no_effect"] for x in e), "checked": len(e),
                    "call_sent_before": sum(calls[k - 1] in calls[:k - 1] for k in K), "same_call_as_last": sum(k > 1 and calls[k - 1] == calls[k - 2] for k in K), "new_screens": sum(new.get(k, False) for k in K),
                    "scrolls_sent": sum(x["label"] == "scroll" for x in s), "wrong_direction": sum(x["direction_ok"] is False for x in s), "claimed_success": any("ended_with_success" in faults(V[k - 1]) for k in K),
                    "cut_off": sum(u["finish"] == "length" for u in U[K[0] - 1:K[-1]]), "prompt_tokens": sum(u["prompt_tokens"] or 0 for u in U[K[0] - 1:K[-1]]), "output_tokens": sum(u["completion_tokens"] or 0 for u in U[K[0] - 1:K[-1]]),
                    "model_s": round(sum(u["s"] for u in U[K[0] - 1:K[-1]]))})
    return out


def task_verdict(steps, milestones):
    """Rule fixed in docs/D52_PROTOCOL.md before any run. Only for runs that got past step 25 or ended by themselves."""
    late = [m for m in milestones if m["step"] and m["step"] > 25]
    return {"reached_by": {str(p): sum(bool(m["step"]) and m["step"] <= p for m in milestones) for p in (25, 50, 75, 100)}, "rubric_by": {str(p): sum(bool(m["step"]) and m["rubric"] and m["step"] <= p for m in milestones) for p in (25, 50, 75, 100)},
            "late": [m["name"] for m in late], "signal": "budget" if late else "capability"}


def decide(runs):
    """runs: {task: {"steps": n, "ended_by_itself": bool, "valid": bool, "milestones": [...]}}"""
    T = {t: task_verdict(r["steps"], r["milestones"]) for t, r in runs.items() if r["valid"] and (r["steps"] >= 50 or r["ended_by_itself"])}
    s = {v["signal"] for v in T.values()}
    return {"tasks": T, "verdict": "BLOCKED" if not T and not any(r["valid"] for r in runs.values()) else "INCONCLUSIVE" if len(T) < 2 else "MIXED" if len(s) == 2 else "STEP BUDGET SIGNAL" if s == {"budget"} else "CAPABILITY BOTTLENECK"}


if __name__ == "__main__":
    A = sys.argv[1:]; dest = A.pop(A.index("--out") + 1) if "--out" in A else None; A = [a for a in A if a != "--out"]; M = json.loads(Path(A[1]).read_text()) if len(A) > 1 else {}; res, runs = {}, {}
    for d in sorted(p for p in Path(A[0]).iterdir() if p.is_dir() and (p / "traj.jsonl").exists()):
        C = read(d.with_suffix(".context")); pics = {}
        for r in read(d / "traj.jsonl"):
            f = d / (r.get("screenshot_file") or "-")
            if f.is_file(): pics[r["step_num"]] = f.read_bytes()
        res[d.name] = quarters(C, read(d.with_suffix(".effect")), read(d.with_suffix(".usage")), pics); end = "ended_with_success" in faults(C[-1]["reply"]) or "terminate" in C[-1]["reply"]
        runs[d.name] = {"steps": len(C), "ended_by_itself": end or Path(f"{d}.points", "stuck").exists(), "stuck": Path(f"{d}.points", "stuck").exists(), "valid": True, "milestones": M.get(d.name, [])}
        print("##", d.name, len(C), "steps"); [print("  ", f"{k:20}", *(str(q[k]).rjust(10) for q in res[d.name])) for k in res[d.name][0]]
    out = {"quarters": res, "runs": runs, "decision": decide(runs) if M else None}; print(json.dumps(out["decision"], indent=1))
    if dest: Path(dest).write_text(json.dumps(out, indent=1) + "\n")
