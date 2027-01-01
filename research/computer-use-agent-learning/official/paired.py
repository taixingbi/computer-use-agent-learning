"""D50: both conditions side by side, counted from the logs. No model, no judge.
usage: paired.py RUNS_DIR [VERDICTS.json] [--out OUT.json] [--b example]     RUNS_DIR/{original,clean}/TASK with traj.jsonl, .context, .effect, .usage
VERDICTS.json: {condition: {task: {"items": [[met, evidence]...], "false_claim": bool, "unintended": [..]}}} written by hand"""
import json, re, sys
from itertools import product
from pathlib import Path
from audit import faults, norm
from clean_history import removable
from context_replay import good
from format_replay import classify

BROKEN = {"type_without_text", "key_without_keys", "other_argument_missing", "unknown_action", "no_valid_call"}


def read(f): return [json.loads(x) for x in Path(f).read_text().splitlines()] if Path(f).exists() else []


def measure(d):
    d = Path(d); C = read(d.with_suffix(".context")); E = read(d.with_suffix(".effect")); U = read(d.with_suffix(".usage")); V = [c["reply"] for c in C]
    fail = [bool(removable({1: v})) for v in V]; mis = [any(x.endswith("_not_sent") for x in faults(v)) for v in V]; S = [classify(v, c["parsed"]) for v, c in zip(V, C)]
    valid = [not m and ("<function=bash>" in v or bool(c["parsed"]) and not BROKEN & set(faults(v))) for v, c, m in zip(V, C, mis)]
    run = best = 1 if V else 0
    for a, b in zip(V, V[1:]): run = run + 1 if norm(a) == norm(b) else 1; best = max(best, run)
    R = {}
    for r in read(d / "traj.jsonl"): R.setdefault(r["step_num"], r["response"])
    assert list(R.values()) == V, "the runner's log and the context log differ"
    same = [re.sub(r"\s+", " ", json.dumps(c["request"])) for c in C]
    return {"steps": len(V), "valid_actions": sum(valid), "announced_not_sent": sum(mis), "pointer_only_failures": sum(fail), "checked_steps": len(E), "ineffective": sum(e["no_effect"] for e in E), "same_screen": sum(e["same_screen"] for e in E),
            "failure_after_failure": [sum(a and b for a, b in zip(mis, mis[1:])), sum(mis[:-1])], "scrolls_announced": sum(s["announced_scroll"] for s in S), "scrolls_sent": sum(s["label"] == "scroll" for s in S),
            "wrong_direction": sum(s["direction_ok"] is False for s in S), "longest_same_call": best, "same_request_twice": len(same) - len(set(same)), "requests_changed": sum(bool(c["left_out"]) for c in C),
            "steps_left_out_at_end": len(C[-1]["left_out"]) if C else 0, "claimed_success": any("ended_with_success" in faults(v) for v in V[-1:]), "cut_off": sum(u["finish"] == "length" for u in U),
            "prompt_tokens": sum(u["prompt_tokens"] or 0 for u in U), "output_tokens": sum(u["completion_tokens"] or 0 for u in U), "model_s": round(sum(u["s"] for u in U))}


def sign_flip(d):
    """Exact two-sided permutation test over pairs; the unit is the task."""
    d = [x for x in d if x]; t = abs(sum(d))
    return sum(abs(sum(s * x for s, x in zip(z, d))) >= t - 1e-12 for z in product((1, -1), repeat=len(d))) / 2 ** len(d) if d else 1.0


def decide(M, V, B="clean"):
    """Table fixed in docs/D50_PROTOCOL.md, parts 2 and 3. M: {condition: {task: measures}}, only complete pairs. B: the changed condition."""
    T = sorted(set(M["original"]) & set(M[B])); s = lambda c, k: sum(M[c][t][k] for t in T)
    a, b = s("original", "announced_not_sent"), s(B, "announced_not_sent"); rate = {c: s(c, "ineffective") / max(1, s(c, "checked_steps")) for c in M}
    out = {"pairs": len(T), "announced_not_sent": [a, b], "ineffective_rate": [round(rate["original"], 3), round(rate[B], 3)], "action_level": b <= a / 2 and rate[B] <= rate["original"]}
    if len(T) < 3 or a < 10: return {**out, "verdict": "BLOCKED"}
    if not out["action_level"]: return {**out, "verdict": "NO-GO"}
    if not V: return {**out, "verdict": "verdicts missing"}
    solved = {c: {t for t in T if all(i[0] for i in V[c][t]["items"])} for c in M}; met = {c: sum(bool(i[0]) for t in T for i in V[c][t]["items"]) for c in M}
    false = {c: sum(V[c][t]["false_claim"] for t in T) for c in M}; un = {c: {t for t in T if V[c][t]["unintended"]} for c in M}
    out.update(solved=[len(solved["original"]), len(solved[B])], items=[met["original"], met[B]], false_claims=[false["original"], false[B]], unintended=[sorted(un["original"]), sorted(un[B])])
    out["harm"] = bool(solved["original"] - solved[B]) or false[B] > false["original"] or bool(un[B] - un["original"]); gain = len(solved[B]) - len(solved["original"])
    some = gain >= 1 or met[B] - met["original"] >= 3
    out["verdict"] = "NO-GO" if out["harm"] and not some else "GO" if gain >= 2 and not out["harm"] else "CONDITIONAL GO" if some and not out["harm"] else "ENGINEERING FIX ONLY" if not some else "harm and gain: weigh by hand"
    return out


if __name__ == "__main__":
    A = sys.argv[1:]; B = A.pop(A.index("--b") + 1) if "--b" in A else "clean"; A = [a for a in A if a != "--b"]; dest = A.pop(A.index("--out") + 1) if "--out" in A else None; A = [a for a in A if a != "--out"]
    M = {c: {d.name: measure(d) for d in sorted(Path(A[0], c).iterdir()) if (d / "result.txt").exists()} for c in ("original", B)}
    for t in sorted(set(M["original"]) | set(M[B])):
        print("##", t); [print("  ", f"{k:24}", *(str(M[c].get(t, {}).get(k, "-")).rjust(10) for c in M)) for k in next(iter(next(c for c in M.values() if c).values()))]
    T = set(M["original"]) & set(M[B]); D = {k: [M[B][t][k] - M["original"][t][k] for t in sorted(T)] for k in ("announced_not_sent", "ineffective", "valid_actions")}
    res = {"measures": M, "paired_differences": {"tasks": sorted(T), **D}, "p_sign_flip": {k: sign_flip(v) for k, v in D.items()}, "decision": decide(M, json.loads(Path(A[1]).read_text()) if len(A) > 1 else None, B)}
    print(json.dumps({k: v for k, v in res.items() if k != "measures"}, indent=1))
    if dest: Path(dest).write_text(json.dumps(res, indent=1) + "\n")
