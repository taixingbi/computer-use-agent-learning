"""Runtime-reported prompt-cache restores from the LM Studio server log (read-only).

LM Studio's MLX VLM engine (mlx_engine, vendored with backend mlx-llm 1.16.0) logs one line per request:
    [YYYY-MM-DD HH:MM:SS][DEBUG][coordinator][INFO]: Prompt cache restore: cached_tokens=C uncached_tokens=U ...
This module parses those lines and aligns them with client request records. The log clock is not the client's
local clock (observed offset: +2 h on this machine), so the offset is estimated from the data.

The log has 1-second resolution and contains no request id, so alignment is by order and timing: requests are
sequential (parallel 1), each emits exactly one restore line, and cached + uncached must equal the request's
prompt token count minus 0 or 1. Alignment failures are reported, never guessed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

LOG_DIR = Path("~/.lmstudio/server-logs").expanduser()
_RE = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\]\[DEBUG\]\[coordinator\]\[INFO\]: Prompt cache restore: "
                 r"cached_tokens=(\d+) uncached_tokens=(\d+)")
_BUDGET = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\].*VLM prompt cache disk budget: stage=(\w+)(.*)$")


@dataclass
class Restore:
    log_ts: float      # log clock, naive timestamp interpreted as local time
    cached: int
    uncached: int


def _ts(s: str) -> float:
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").timestamp()


def log_files(t0: float, t1: float, offset_s: float, log_dir: Path = LOG_DIR) -> list[Path]:
    """Server log files that may cover the client interval [t0, t1] (client clock)."""
    days = {datetime.fromtimestamp(t + offset_s).strftime("%Y-%m-%d") for t in (t0 - 3600, t0, t1, t1 + 3600)}
    out = []
    for d in sorted(days):
        out += sorted((log_dir / d[:7]).glob(f"{d}.*.log"), key=lambda p: int(p.stem.split(".")[-1]))
    return out


def read_restores(files: list[Path]) -> list[Restore]:
    out = []
    for f in files:
        with open(f, errors="replace") as fh:
            for line in fh:
                if "Prompt cache restore" in line and (m := _RE.match(line)):
                    out.append(Restore(_ts(m.group(1)), int(m.group(2)), int(m.group(3))))
    return out


def read_budgets(files: list[Path]) -> list[dict]:
    out = []
    for f in files:
        with open(f, errors="replace") as fh:
            for line in fh:
                if "prompt cache disk budget" in line and (m := _BUDGET.match(line)):
                    out.append({"log_ts": _ts(m.group(1)), "stage": m.group(2), "detail": m.group(3).strip()})
    return out


def _consistent(row: dict, r: Restore) -> bool:
    p = row.get("prompt_tokens")
    return p is not None and (r.cached + r.uncached) in (p, p - 1)


def estimate_offset(rows: list[dict], restores: list[Restore], candidates=range(-14, 15)) -> float:
    """Whole-hour log-minus-client offset maximising the number of rows that have a consistent restore within 2 s."""
    best, best_n = 0.0, -1
    for h in candidates:
        off = h * 3600.0
        n = 0
        for row in rows[:200]:
            t = row["wall_start"] + off
            if any(abs(r.log_ts - t) <= 2.5 and _consistent(row, r) for r in restores):
                n += 1
        if n > best_n:
            best, best_n = off, n
    return best


def align(rows: list[dict], restores: list[Restore], offset_s: float, slack_s: float = 2.0) -> list[Restore | None]:
    """For each client row (sorted by wall_start, sequential), the first unused consistent restore whose log time is
    within [start - slack, start + ttft + slack] after applying the offset. None when no unique match exists."""
    rs = sorted(restores, key=lambda r: r.log_ts)
    used = [False] * len(rs)
    out: list[Restore | None] = []
    j0 = 0
    for row in rows:
        if row.get("error") or row.get("prompt_tokens") is None:
            out.append(None)
            continue
        lo = row["wall_start"] + offset_s - slack_s
        hi = row["wall_start"] + offset_s + (row.get("ttft_s") or 0) + slack_s
        while j0 < len(rs) and rs[j0].log_ts < lo - 5:
            j0 += 1
        hit = None
        for j in range(j0, len(rs)):
            r = rs[j]
            if r.log_ts > hi:
                break
            if not used[j] and r.log_ts >= lo and _consistent(row, r):
                hit = j
                break
        if hit is None:
            out.append(None)
        else:
            used[hit] = True
            out.append(rs[hit])
    return out


def annotate(rows: list[dict], log_dir: Path = LOG_DIR, offset_s: float | None = None) -> tuple[list[dict], dict]:
    """Return rows with `rt_cached`/`rt_uncached` (None when unaligned) and alignment stats."""
    rows = sorted(rows, key=lambda r: r["wall_start"])
    if not rows:
        return [], {"n": 0}
    span = (rows[0]["wall_start"], rows[-1]["wall_start"])
    files = log_files(*span, offset_s if offset_s is not None else 0.0, log_dir)
    if offset_s is None:   # the files for any plausible offset
        files = sorted(set(sum((log_files(*span, h * 3600.0, log_dir) for h in range(-14, 15)), [])))
    restores = read_restores(files)
    off = estimate_offset(rows, restores) if offset_s is None else offset_s
    al = align(rows, restores, off)
    out = [{**r, "rt_cached": (a.cached if a else None), "rt_uncached": (a.uncached if a else None)}
           for r, a in zip(rows, al)]
    n_ok = sum(a is not None for a in al)
    return out, {"n": len(rows), "aligned": n_ok, "offset_h": off / 3600.0, "files": [p.name for p in files]}
