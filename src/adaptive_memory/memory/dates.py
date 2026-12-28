"""Deterministic relative-date resolution (no LLM).

Resolves common English temporal expressions against a reference (conversation) date.
Returns ISO dates for single days and (start, end) for weeks/months. Anything not matched
returns None: the caller must keep the raw expression rather than guess.

Conventions (documented, because "next Friday" is ambiguous in English):
  * "next <weekday>"  = the first <weekday> strictly after the reference date ("nearest" reading).
                        English also has a "the week after" reading, so the result is flagged
                        ambiguous=True and evaluators accept either reading where it matters.
  * "this <weekday>"  = the <weekday> in the current Mon-Sun week (may be in the past).
  * "<weekday>" alone / "on <weekday>" = the next occurrence strictly after the reference.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

WEEKDAYS = {d.lower(): i for i, d in enumerate(calendar.day_name)}
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
       "ten": 10, "a": 1, "an": 1, "couple of": 2, "a couple of": 2}

# "next <weekday>": 'nearest' -> first occurrence strictly after ref (common US usage when said early in week);
# The P1 scenario s11 gold (Mon 2026-03-02 -> Fri 2026-03-06) follows 'nearest'. We keep 'nearest' and record
# ambiguity: resolve() returns ambiguous=True for "next <weekday>" so evaluators can accept either reading.
NEXT_WEEKDAY_MODE = "nearest"


def _next_weekday(ref: date, wd: int, strictly_after=True) -> date:
    delta = (wd - ref.weekday()) % 7
    if delta == 0 and strictly_after:
        delta = 7
    return ref + timedelta(days=delta)


def resolve(expr: str, ref: date) -> dict | None:
    """Return {"date": iso | None, "start": iso, "end": iso, "ambiguous": bool, "rule": str} or None."""
    e = expr.lower().strip()
    e = re.sub(r"[^\w\s/-]", " ", e)
    e = re.sub(r"\s+", " ", e).strip()

    def day(d, rule, amb=False):
        return {"date": d.isoformat(), "start": d.isoformat(), "end": d.isoformat(), "ambiguous": amb, "rule": rule}

    def span(a, b, rule):
        return {"date": None, "start": a.isoformat(), "end": b.isoformat(), "ambiguous": False, "rule": rule}

    if re.search(r"\b(today|tonight|this morning|this evening|this afternoon)\b", e):
        return day(ref, "today")
    if re.search(r"\byesterday\b", e):
        return day(ref - timedelta(days=1), "yesterday")
    if re.search(r"\bday after tomorrow\b", e):
        return day(ref + timedelta(days=2), "day_after_tomorrow")
    if re.search(r"\btomorrow\b", e):
        return day(ref + timedelta(days=1), "tomorrow")
    # ISO or numeric dates
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", e)
    if m:
        return day(date(int(m[1]), int(m[2]), int(m[3])), "iso")
    # "<Month> <day>" / "<day> <Month>" (optional year)
    mn = "|".join(sorted(MONTHS, key=len, reverse=True))
    m = re.search(rf"\b({mn})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:\s+(\d{{4}}))?\b", e) or \
        re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({mn})(?:\s+(\d{{4}}))?\b", e)
    if m:
        a, b, y = m.groups()
        mon, dd = (MONTHS[a], int(b)) if a in MONTHS else (MONTHS[b], int(a))
        yr = int(y) if y else ref.year
        try:
            d = date(yr, mon, dd)
        except ValueError:
            return None
        if not y and d < ref - timedelta(days=180):  # "March 3" said in December -> next year
            d = date(yr + 1, mon, dd)
        return day(d, "month_day", amb=not y)
    nums = r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten|a couple of|couple of|an|a)"
    m = re.search(rf"\bin {nums} (day|week|month)s?\b", e)
    if m:
        n = int(m[1]) if m[1].isdigit() else NUM[m[1]]
        if m[2] == "day":
            return day(ref + timedelta(days=n), "in_n_days")
        if m[2] == "week":
            return day(ref + timedelta(weeks=n), "in_n_weeks")
        mo = ref.month - 1 + n
        y, mo = ref.year + mo // 12, mo % 12 + 1
        return day(date(y, mo, min(ref.day, calendar.monthrange(y, mo)[1])), "in_n_months")
    m = re.search(rf"\b{nums} (day|week|month)s? ago\b", e)
    if m:
        n = int(m[1]) if m[1].isdigit() else NUM[m[1]]
        if m[2] == "day":
            return day(ref - timedelta(days=n), "n_days_ago")
        if m[2] == "week":
            return day(ref - timedelta(weeks=n), "n_weeks_ago")
        mo = ref.month - 1 - n
        y, mo = ref.year + mo // 12, mo % 12 + 1
        return day(date(y, mo, min(ref.day, calendar.monthrange(y, mo)[1])), "n_months_ago")
    wd = "|".join(WEEKDAYS)
    m = re.search(rf"\b(next|this|last|coming|on)?\s*({wd})\b", e)
    if m:
        mod, w = m[1], WEEKDAYS[m[2]]
        monday = ref - timedelta(days=ref.weekday())
        if mod == "last":
            d = _next_weekday(ref, w) - timedelta(days=7)
            return day(d, "last_weekday")
        if mod == "this":
            return day(monday + timedelta(days=w), "this_weekday")
        if mod == "next":
            return day(_next_weekday(ref, w), "next_weekday_nearest", amb=True)
        return day(_next_weekday(ref, w), "weekday")
    if re.search(r"\bnext week\b", e):
        a = ref - timedelta(days=ref.weekday()) + timedelta(weeks=1)
        return span(a, a + timedelta(days=6), "next_week")
    if re.search(r"\blast week\b", e):
        a = ref - timedelta(days=ref.weekday()) - timedelta(weeks=1)
        return span(a, a + timedelta(days=6), "last_week")
    if re.search(r"\bthis week\b", e):
        a = ref - timedelta(days=ref.weekday())
        return span(a, a + timedelta(days=6), "this_week")
    if re.search(r"\bnext month\b", e):
        y, mo = (ref.year + 1, 1) if ref.month == 12 else (ref.year, ref.month + 1)
        return span(date(y, mo, 1), date(y, mo, calendar.monthrange(y, mo)[1]), "next_month")
    if re.search(r"\blast month\b", e):
        y, mo = (ref.year - 1, 12) if ref.month == 1 else (ref.year, ref.month - 1)
        return span(date(y, mo, 1), date(y, mo, calendar.monthrange(y, mo)[1]), "last_month")
    return None


def date_variants(iso: str) -> list[str]:
    """Surface forms accepted as preserving a given date (used by deterministic scoring)."""
    d = date.fromisoformat(iso)
    mon, ab = calendar.month_name[d.month], calendar.month_abbr[d.month]
    sfx = "th" if 11 <= d.day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(d.day % 10, "th")
    return [iso, f"{mon} {d.day}", f"{ab} {d.day}", f"{d.day} {mon}", f"{d.day} {ab}", f"{mon} {d.day}{sfx}",
            f"{d.day}{sfx} of {mon}", f"{d.day}{sfx} {mon}", f"{d.month}/{d.day}/{d.year}"]
