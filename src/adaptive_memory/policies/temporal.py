"""P3-L: deterministic temporal resolution of memory questions (no LLM).

Inputs at query time only: the question text, today's date, the store and a similarity scorer for linking the
question to a fact lineage. No labels, no gold answers.

Supported question kinds (anything else is reported as `unsupported`, never guessed):
  current       "Which city do I live in now?"                      -> the active version
  as_of         "Where was I working on 2026-03-02?" / "on March 2, 2026" / "six weeks ago"
                                                                    -> the version VALID at t (valid time)
  known_at      "What did you have on record as my employer on 2026-03-02?"
                                                                    -> what the store BELIEVED at t (transaction time)
  previous      "...before I last changed it?" / "previous" / "used to"  -> the version before the current one
  before_value  "Which city did I live in before I moved to Uppsala?"  -> predecessor of the version naming X
  after_value   "Which city did I move to after leaving Tartu?"       -> successor of the version naming X
  original      "originally" / "first" / "initially"                  -> the earliest version
  as_of_period  "Which city was I living in in March 2026?" (a month, no day)
                                                                    -> every version valid during the month; if more
                                                                       than one, status `ambiguous` and all are given
Explicitly unsupported (counted separately): counting ("how many"), frequency ("how often"), duration
("how long"), ordering comparisons ("which ... first, X or Y").

Valid time vs system knowledge time: `valid_from`/`valid_to` say when a fact held for the user; `recorded_at` says
when the system learned it. A change reported late is valid before it is known; as_of and known_at differ there.
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from ..memory.lifecycle import Fact, LifecycleStore, tokens

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
NUMW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
        "eleven": 11, "twelve": 12, "a": 1, "an": 1}
KINDS = ["current", "as_of", "known_at", "previous", "before_value", "after_value", "original", "as_of_period",
         "unsupported"]

_UNSUP = re.compile(r"\bhow (many|often|long)\b|\bwhich\b.*\bfirst\b.*\bor\b|\b(earlier|later) than\b", re.I)
_KNOWN = re.compile(r"\b(on record|in your records|did you (have|know|think)|according to you|what did you)\b", re.I)
_BEFORE_X = re.compile(r"\bbefore (?:I )?(?:moved|moving|switched|switching|started|starting|changed|changing)\b"
                       r"(?:(?!\bit\b)[^?])*?\b(?:to|at)\s+(?P<x>[^?,.]+)", re.I)
_AFTER_X = re.compile(r"\bafter (?:I )?(?:moved|moving|left|leaving)\s+(?:away\s+)?(?:from\s+)?(?P<x>[^?,.]+)", re.I)
_PREV = re.compile(r"\bbefore (?:I )?(?:last )?(?:changed|updated|changing|updating) it\b|\bprevious(?:ly)?\b|"
                   r"\bused to\b|\bbefore the (?:last |latest )?(?:change|update)\b", re.I)
_ORIG = re.compile(r"\b(originally|original|initially|initial|first)\b", re.I)
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_MDY = re.compile(r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b", re.I)
_DMY = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(MONTHS) + r")(?:\s+(\d{4}))?\b", re.I)
_PERIOD = re.compile(r"\b(?:in|during|throughout)\s+(?:the month of\s+)?(" + "|".join(MONTHS) + r")(?:\s+(\d{4}))?\b", re.I)
_AGO = re.compile(r"\b(\d+|" + "|".join(NUMW) + r")\s+(day|week|month)s?\s+ago\b", re.I)


@dataclass
class TQ:
    kind: str
    anchor: str | None = None          # ISO date for as_of / known_at
    ref: str | None = None             # value named in before_value / after_value
    end: str | None = None             # last day of the period for as_of_period
    reason: str = ""


@dataclass
class Resolution:
    tq: TQ
    lineage: str | None = None
    versions: list[Fact] = field(default_factory=list)
    statement: str | None = None
    status: str = "ok"                 # ok | ambiguous | unsupported | no_link | no_record


def _mk(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return None


def find_date(q: str, today: date) -> date | None:
    if (m := _ISO.search(q)):
        return _mk(int(m[1]), int(m[2]), int(m[3]))
    if (m := _MDY.search(q)):
        y = int(m[3]) if m[3] else today.year
        d = _mk(y, MONTHS[m[1].lower()], int(m[2]))
        return d if m[3] or (d and d <= today) else _mk(y - 1, MONTHS[m[1].lower()], int(m[2]))
    if (m := _DMY.search(q)):
        y = int(m[3]) if m[3] else today.year
        d = _mk(y, MONTHS[m[2].lower()], int(m[1]))
        return d if m[3] or (d and d <= today) else _mk(y - 1, MONTHS[m[2].lower()], int(m[1]))
    if (m := _AGO.search(q)):
        n = int(m[1]) if m[1].isdigit() else NUMW[m[1].lower()]
        unit = m[2].lower()
        if unit == "day":
            return today - timedelta(days=n)
        if unit == "week":
            return today - timedelta(weeks=n)
        y, mo = today.year, today.month - n
        while mo <= 0:
            mo, y = mo + 12, y - 1
        return _mk(y, mo, min(today.day, calendar.monthrange(y, mo)[1]))
    return None


def parse(question: str, today: str) -> TQ:
    td = date.fromisoformat(today[:10])
    q = question.strip()
    if _UNSUP.search(q):
        return TQ("unsupported", reason="counting/duration/comparison")
    d = find_date(q, td)
    if _KNOWN.search(q):
        return TQ("known_at", d.isoformat()) if d else TQ("unsupported", reason="transaction time without a date")
    if (m := _BEFORE_X.search(q)):
        return TQ("before_value", ref=m["x"].strip())
    if (m := _AFTER_X.search(q)):
        return TQ("after_value", ref=m["x"].strip())
    if _PREV.search(q):
        return TQ("previous")
    if _ORIG.search(q):
        return TQ("original")
    if d is not None:
        return TQ("as_of", d.isoformat())
    if (m := _PERIOD.search(q)):
        mo = MONTHS[m[1].lower()]
        y = int(m[2]) if m[2] else (td.year if mo <= td.month else td.year - 1)
        return TQ("as_of_period", date(y, mo, 1).isoformat(),
                  end=date(y, mo, calendar.monthrange(y, mo)[1]).isoformat())
    return TQ("current")


def _contains(text: str, ref: str) -> bool:
    a, b = tokens(text), tokens(ref)
    return bool(b) and any(a[i:i + len(b)] == b for i in range(len(a) - len(b) + 1))


def _history(store: LifecycleStore, uid: str, lineage: str) -> list[Fact]:
    rows = store.db.execute("SELECT id FROM memories WHERE user_id=? AND lineage_id=? AND status!='deleted' "
                            "ORDER BY version", (uid, lineage))
    return [store.fact(r[0]) for r in rows]


def _known_at(hist: list[Fact], t: str) -> Fact | None:
    known = [f for f in hist if f.recorded_at[:10] <= t]
    return known[-1] if known else None


def _span(f: Fact) -> str:
    return f"valid from {f.valid_from[:10]} " + (f"to {f.valid_to[:10]}" if f.valid_to else "until now")


def resolve(question: str, today: str, store: LifecycleStore, uid: str, scorer) -> Resolution:
    """scorer(question, texts) -> similarity scores (query-time only). Links the question to one lineage, then
    resolves the requested version deterministically."""
    tq = parse(question, today)
    res = Resolution(tq)
    if tq.kind == "unsupported":
        res.status = "unsupported"
        return res
    facts = store._facts(uid, "AND status!='deleted'")
    if not facts:
        res.status = "no_link"
        return res
    sc = scorer(question, [f.text for f in facts])
    best: dict[str, float] = {}
    for f, s in zip(facts, sc):
        best[f.lineage_id] = max(best.get(f.lineage_id, -1e9), s)
    pool = list(best)
    if tq.ref:          # prefer lineages with a version that names the referenced value
        named = {f.lineage_id for f in facts if _contains(f.text, tq.ref)}
        if named:
            pool = [l for l in pool if l in named]
    if tq.kind in ("previous", "before_value", "after_value", "original"):
        multi = [l for l in pool if len(_history(store, uid, l)) > 1]   # these kinds need a changed fact
        pool = multi or pool
    lineage = max(pool, key=lambda l: best[l])
    res.lineage = lineage
    hist = _history(store, uid, lineage)
    pick: list[Fact] = []
    if tq.kind == "current":
        pick = [f for f in hist if f.status == "active"]
        stmt = "The current record ({span}): {text}"
    elif tq.kind == "as_of":
        pick = [f for f in hist if f.holds_at(tq.anchor)]
        stmt = f"The record valid on {tq.anchor} ({{span}}): {{text}}"
    elif tq.kind == "as_of_period":
        pick = [f for f in hist if f.valid_from[:10] <= tq.end and (not f.valid_to or f.valid_to[:10] > tq.anchor)]
        period = f"{calendar.month_name[int(tq.anchor[5:7])]} {tq.anchor[:4]}"
        if len(pick) > 1:
            res.status = "ambiguous"
            res.versions = pick
            res.statement = (f"This changed during {period}; the records valid in that month: "
                             + "; then ".join(f"{f.text} ({_span(f)})" for f in pick))
            return res
        stmt = f"The record valid during {period} ({{span}}): {{text}}"
    elif tq.kind == "known_at":
        f = _known_at(hist, tq.anchor)
        pick = [f] if f else []
        stmt = f"What the assistant had on record on {tq.anchor} (recorded {{rec}}; {{span}}): {{text}}"
    elif tq.kind == "previous":
        cur = [i for i, f in enumerate(hist) if f.status == "active"]
        i = cur[0] if cur else len(hist)
        pick = [hist[i - 1]] if i >= 1 else []
        stmt = "The value before the latest change ({span}): {text}"
    elif tq.kind == "original":
        pick = hist[:1]
        stmt = "The earliest record ({span}): {text}"
    else:
        idx = [i for i, f in enumerate(hist) if _contains(f.text, tq.ref)]
        if idx:
            j = idx[0] - 1 if tq.kind == "before_value" else idx[-1] + 1
            pick = [hist[j]] if 0 <= j < len(hist) else []
        stmt = ("The record before the change to " + tq.ref if tq.kind == "before_value"
                else "The record after " + tq.ref) + " ({span}): {text}"
    if not pick:
        res.status = "no_record"
        res.statement = "No matching record was found for the time asked about."
        return res
    res.versions = pick
    f = pick[0]
    res.statement = stmt.format(span=_span(f), text=f.text, rec=f.recorded_at[:10])
    return res


# ------------------------------------------------------------------ renderings used by the comparison arms
def gen_only_lines(store: LifecycleStore, uid: str) -> list[str]:
    """Every version with its recording date only, chronological; no validity markers (the reader must reason)."""
    fs = sorted(store._facts(uid, "AND status!='deleted'"), key=lambda f: (f.recorded_at, f.version))
    return [f"- [{f.recorded_at[:10]}] {f.text}" for f in fs]


def meta_line(f: Fact) -> str:
    rec = f"; recorded {f.recorded_at[:10]}" if f.recorded_at[:10] != f.valid_from[:10] else ""
    tag = "current" if f.status == "active" else "former"
    return f"- [{_span(f)}{rec}] ({tag}) {f.text}"


def meta_lines(store: LifecycleStore, uid: str) -> list[str]:
    """Explicit validity intervals (and recording date when it differs), versions of a fact grouped together."""
    fs = store._facts(uid, "AND status!='deleted'")
    groups: dict[str, list[Fact]] = {}
    for f in fs:
        groups.setdefault(f.lineage_id, []).append(f)
    order = sorted(groups, key=lambda l: min(f.valid_from for f in groups[l]))
    return [meta_line(f) for l in order for f in sorted(groups[l], key=lambda f: f.version)]


def constrained(store: LifecycleStore, uid: str, tq: TQ) -> list[Fact]:
    """Temporal constraint for retrieval: candidate versions allowed by the parsed question (all lineages)."""
    fs = store._facts(uid, "AND status!='deleted'")
    if tq.kind == "current":
        return [f for f in fs if f.status == "active"]
    if tq.kind == "as_of":
        return [f for f in fs if f.holds_at(tq.anchor)]
    if tq.kind == "known_at":
        by: dict[str, list[Fact]] = {}
        for f in fs:
            by.setdefault(f.lineage_id, []).append(f)
        return [k for h in by.values() if (k := _known_at(sorted(h, key=lambda f: f.version), tq.anchor))]
    if tq.kind == "original":
        return [f for f in fs if f.version == 1]
    if tq.kind == "previous":
        return [f for f in fs if f.status == "superseded"]
    return fs
