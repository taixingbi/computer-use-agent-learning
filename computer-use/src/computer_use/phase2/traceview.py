"""Compact trace view for Phase 2 runs: one line per step."""
import json
import re
import sys


def seq(run: dict) -> str:
    out = []
    for t in run["trace"]:
        if t.get("finish"):
            out.append(f"FINISH({'ok' if t['success'] else 'fail'})")
        elif t.get("finish_rejected"):
            out.append("FINISH-REJECTED")
        elif t.get("invalid"):
            out.append("INVALID")
        elif t.get("blocked_duplicate") or t.get("blocked_repeat"):
            out.append("BLOCKED")
        else:
            tl = t["tool"].replace("browser_", "")
            a = t.get("args") or {}
            arg = a.get("ref") or re.sub(r"https?://127\.0\.0\.1:\d+", "", a.get("url", "") or "") or a.get("selector") or ""
            u = re.sub(r"https?://127\.0\.0\.1:\d+", "", t.get("url") or "")
            s = f"{tl}({arg})" + (f"->{u}" if u and tl != "get_page" else "") + (f"!{t['kind'][:5]}" if t.get("kind") else "")
            out.append(s)
    return " ".join(out)


if __name__ == "__main__":
    for path in sys.argv[1:]:
        for line in open(path):
            r = json.loads(line)
            if len(sys.argv) > 2 or True:
                print(f"{r['task_id']:<20} {r['variant']} {str(r['check']['success']):<5} {r['stop_reason']:<12} {seq(r)}")
