"""P2-A memory method variants M0-M5 and evidence-preserving storage.

M0  P1 pipeline unchanged (P1 extraction prompt, LLM decision, LLM-written text).
M1  Atomic extraction prompt (same schema/pipeline as M0; prompt-only change).
M2  Structured extraction with source evidence: fields + verbatim evidence quote; relative dates
    resolved in CODE (memory.dates) from the extracted time expression; canonical write (memory text =
    extracted statement, never the decision LLM's paraphrase); evidence linked to the raw turn.
M3  M2 + verification: deterministic coverage check of salient message items (numbers, proper nouns,
    temporal expressions, negation) and ONE targeted LLM repair call only when something is uncovered.
M4  Raw conversation retrieval: no LLM at ingest; raw turns embedded and retrieved at answer time.
M5  M3 structured memory + raw evidence: context shows each memory with its evidence quote; if the
    structured answer abstains, answer again from raw-turn retrieval (fallback).

Deletion (M2/M3/M5): a forget request that deletes a memory also deletes (a) the raw turns linked as its
evidence across the whole version lineage and (b) any other raw turn containing the deleted value, so the
fact cannot be reconstructed from retained evidence. M4 has no semantic deletion step (documented).
"""
from __future__ import annotations

import json
import re
import time
import uuid
from datetime import date, timedelta
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

from .dates import resolve
from .llm_ops import ANSWER_SYSTEM, Answer, call_structured
from .pipeline import MemoryManager
from .schemas import Fact, FactExtraction
from .store import SQLiteStore
from .vector import LanceIndex

EVIDENCE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS raw_turns (
  id TEXT PRIMARY KEY, user_id TEXT NOT NULL, session_id TEXT, turn_idx INTEGER, date TEXT, role TEXT,
  text TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active', deleted_at TEXT, delete_reason TEXT);
CREATE TABLE IF NOT EXISTS memory_evidence (
  memory_id TEXT NOT NULL, raw_turn_id TEXT, evidence_quote TEXT, evidence_verified INTEGER, attrs TEXT);
"""

# P2-B variant (developed on the LongMemEval PILOT split only): LongMemEval facts are usually mentioned in passing
# inside a request for help ("By the way, I've sold 40 dozen eggs this month"). The P2-A prompt's "durable facts"
# framing returned zero records for 4/5 smoke questions.
# (STRUCT_SYSTEM_EVENTS is defined right after STRUCT_SYSTEM below.)


ANSWER_SYSTEM_P2 = ANSWER_SYSTEM + "\nIf two memories conflict, trust the one recorded most recently."

ATOMIC_SYSTEM = """You extract durable personal facts about the USER for a long-term memory.
Output ATOMIC facts: exactly one attribute per fact. Split every compound sentence into separate facts
(e.g. job, employer, a relative's name, and where that relative lives are four facts).
Copy names, numbers, amounts and places EXACTLY as written; never round, translate or generalise them.
Keep negations explicit ("User does not drink coffee").
Dates: convert any relative date (tomorrow, next Friday, in 3 weeks) to an absolute ISO date YYYY-MM-DD using the
conversation date, write it inside the fact text, and also put it in event_time.
If the user changes a previous fact, extract the new fact as stated.
If the user asks to forget/delete something, output kind="forget_request" describing what to forget.
Ignore general knowledge, questions and assistant statements. Third person, e.g. "User's cat is named Miso".
If nothing is worth remembering, return {"facts": []}."""

STRUCT_SYSTEM = """You extract durable personal facts about the USER as structured records.
Return one record per ATOMIC fact (one attribute each; split compound sentences).
Fields:
- statement: short standalone third-person sentence, copying names/numbers/places EXACTLY.
- attribute: snake_case attribute name (e.g. pet_name, employer, sister_city, monthly_rent).
- value: the exact value as written in the message.
- value_type: entity | number | date | location | preference | negation | relation | other
- polarity: positive | negative  (negative for "does not / no longer / never / quit").
- time_expression: the exact words in the message that refer to a date or time (e.g. "next Friday",
  "March 1, 2027"), or null. Do NOT convert it yourself.
- evidence: an exact quote copied from the user's message that supports the fact.
- kind: "fact", or "forget_request" if the user asks to forget/delete something (statement = what to forget).
Ignore general knowledge, questions and assistant statements. If nothing, return {"records": []}."""

# P2-E (developed on the p2e DEV split only): stable slot names + one record per change.
STRUCT_SYSTEM_UPDATE = STRUCT_SYSTEM.replace(
    "Ignore general knowledge,",
    "attribute names must be STABLE and specific to whose fact it is: always home_city for where the user lives, "
    "sister_city for where the user's sister lives, employer, job_title, monthly_rent, <event>_date, and so on.\n"
    "When the user reports a CHANGE (moving, new job, new price, rescheduled date), output ONE record for the NEW "
    "current value with the same attribute as before (e.g. 'The user lives in Porto'); do NOT output a separate "
    "record about the old value or about leaving it. If the user changes only one detail, output only that detail.\n"
    "Ignore general knowledge,", 1)

STRUCT_SYSTEM_EVENTS = STRUCT_SYSTEM.replace(
    "Ignore general knowledge, questions and assistant statements.",
    "ALSO extract personal events, activities, purchases, quantities, prices, durations, experiences, possessions, "
    "relationships and plans that the user mentions in passing, even inside a request for help (e.g. 'By the way, "
    "I sold 40 dozen eggs this month' -> a record). Each record must be understandable on its own. "
    "Ignore general knowledge, the user's questions/instructions themselves, and assistant statements.")


STRUCT_JSON_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["records"], "properties": {
    "records": {"type": "array", "maxItems": 20, "items": {
        "type": "object", "additionalProperties": False,
        "required": ["statement", "attribute", "value", "value_type", "polarity", "time_expression", "evidence", "kind"],
        "properties": {
            "statement": {"type": "string"}, "attribute": {"type": "string"}, "value": {"type": "string"},
            "value_type": {"type": "string", "enum": ["entity", "number", "date", "location", "preference",
                                                      "negation", "relation", "other"]},
            "polarity": {"type": "string", "enum": ["positive", "negative"]},
            "time_expression": {"type": ["string", "null"]}, "evidence": {"type": "string"},
            "kind": {"type": "string", "enum": ["fact", "forget_request"]}}}}}}


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")
    statement: str = Field(min_length=3, max_length=400)
    attribute: str = Field(max_length=80)
    value: str = Field(max_length=200)
    value_type: Literal["entity", "number", "date", "location", "preference", "negation", "relation", "other"]
    polarity: Literal["positive", "negative"]
    time_expression: str | None = Field(default=None, max_length=80)
    evidence: str = Field(max_length=500)
    kind: Literal["fact", "forget_request"] = "fact"


class StructExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    SERVER_SCHEMA: ClassVar[dict] = STRUCT_JSON_SCHEMA
    records: list[Record] = Field(default_factory=list, max_length=20)


NEG_CUES = re.compile(r"\b(not|never|no longer|don't|doesn't|didn't|won't|quit|stopped|anymore)\b|n't\b", re.I)


def _ws(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower()).strip()


STOP_CAPS = {"I", "I'm", "I've", "I'd", "I'll", "My", "The", "We", "Our", "Oh", "These", "Heads", "Reminder",
             "Update", "Home", "If", "Please", "Delete", "Dr", "Mr", "Mrs", "Ms", "Weekly", "Just", "Also", "Actually",
             "Big", "Honestly", "And", "But", "So", "Today", "It", "It's", "Can", "What", "How"}
MONTH_DAY_WORDS = {m for m in ("January February March April May June July August September October November December "
                              "Monday Tuesday Wednesday Thursday Friday Saturday Sunday").split()}


# Dev-derived fixes for M2/M3 (declared in reports/P2A_memory_fidelity.md; derived only from the dev split).
DEV_FIXES = True
_WD = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
RELATIVE_RE = re.compile(
    rf"\b(?:the day after tomorrow|tomorrow|today|tonight|yesterday|"
    rf"(?:in|within) (?:\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten) (?:days?|weeks?|months?)|"
    rf"(?:\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten) (?:days?|weeks?|months?) ago|"
    rf"(?:next|last|this|on) (?:{_WD}|week|month))\b", re.I)


def salient_items(msg: str, ref: date | None) -> dict:
    """Deterministic list of message items that MUST be covered by extracted facts.
    proper nouns = capitalised words not in a small stop list of sentence starters / titles / month & day names."""
    nums = re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", msg)
    props = [w for w in re.findall(r"\b[A-Z][\w\u00C0-\u017F'-]*", msg)
             if w not in STOP_CAPS and w not in MONTH_DAY_WORDS and len(w) > 1]
    temporal = None
    if ref is not None:
        r = resolve(msg, ref)
        if r and r.get("date"):
            temporal = r
    return {"numbers": nums, "proper_nouns": props, "temporal": temporal, "negation": bool(NEG_CUES.search(msg))}


def uncovered(items: dict, recs: list[Record], resolved_dates: list[str]) -> list[str]:
    blob = _ws(" ".join(f"{r.statement} {r.value} {r.evidence}" for r in recs))
    miss = [f"number {n}" for n in items["numbers"] if n.replace(",", "") not in blob.replace(",", "")]
    miss += [f"name/place '{p}'" for p in items["proper_nouns"] if p.lower() not in blob]
    if items["temporal"] and items["temporal"]["date"] not in resolved_dates and \
            not any(r.time_expression for r in recs):
        miss.append("a date/time expression")
    if items["negation"] and not any(r.polarity == "negative" for r in recs):
        miss.append("a negation (something the user does NOT do / no longer does)")
    return miss


# ---------------------------------------------------------------- P2-E update integrity
_GENERIC_SLOT = {"current", "new", "old", "latest", "previous", "user", "users", "primary", "home", "residence",
                 "main", "present", "of", "the", "my", "status",
                 "date", "time", "day", "when", "scheduled"}   # dev2b: bike_fitting == bike_fitting_date
DEPARTURE_RE = re.compile(r"\b(left|leaving|moved (?:away )?from|relocated from|no longer (?:lives?|works?) (?:in|at)|"
                          r"used to (?:live|work))\b", re.I)


def slot_key(attr: str | None) -> frozenset:
    toks = re.split(r"[^a-z0-9]+", (attr or "").lower())
    return frozenset(t for t in toks if t and t not in _GENERIC_SLOT)


def same_slot(old_attr, new_attr, old_text: str, new_text: str, new_value=None) -> bool:
    """True if an UPDATE of a memory with attribute old_attr by a fact with new_attr replaces the same slot.
    Unknown attributes (e.g. memories written by M0): fall back to an information-preservation check - the
    update is allowed only if every capitalised name / number of the old text, except the replaced value,
    also appears in the new text."""
    if old_attr and new_attr:
        a, b = slot_key(old_attr), slot_key(new_attr)
        return bool(a) and a == b
    lost = [w for w in re.findall(r"\b[A-Z][\w'-]+|\d+(?:[.,]\d+)*", old_text)
            if w not in {"User", "The", "User's"} and w.lower() not in new_text.lower()]
    return len(lost) <= 1


# ---- P2-E dev2: merge-on-update (dev-derived from p2e dev1: sister relation lost on same-slot UPDATE; job title
# left next to a dangling "switched employers" record on a partial update) ----
MERGE_SYSTEM = (
    "You maintain a user's long-term memory. Rewrite the OLD memory so that it reflects the NEW information. "
    "Change only the detail that the NEW information explicitly replaces. Keep every other detail of the OLD "
    "memory unchanged: names, relationships, roles, job titles, numbers and dates. Write one third-person "
    "sentence about the user (\"The user ...\"). Return JSON {\"merged\": \"<sentence>\"}.")


class MergeOut(BaseModel):
    merged: str = Field(min_length=3, max_length=400)
    SERVER_SCHEMA: ClassVar[dict] = {"type": "object", "additionalProperties": False, "required": ["merged"],
                                     "properties": {"merged": {"type": "string"}}}


_MERGE_STOP = {"user", "user's", "users", "lives", "live", "living", "moved", "moves", "works", "working", "work",
               "still", "just", "now", "currently", "with", "from", "that", "this", "have", "has", "been", "will",
               "were", "their", "there", "about", "into", "they", "switched", "changed", "started", "anymore"}


_ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_MONTHS = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december"}


def _strip_dates(text: str) -> tuple[str, set[str]]:
    """ISO dates are one unit each (dev2b: '2026-03-04' must not count as three lost numbers)."""
    return _ISO.sub(" ", text), set(_ISO.findall(text))


def key_units(text: str) -> set[str]:
    """Capitalised phrases (multi-word names count once), numbers, ISO dates, and lowercase content words."""
    text, isos = _strip_dates(text)
    units = {m.lower() for m in re.findall(r"\b[A-Z][\w'-]*(?:\s+[A-Z][\w'-]*)*", text)} | isos
    units -= {"the user", "the user's", "the", "user", "user's", "i", "my"}
    units |= set(re.findall(r"\d+(?:[.,]\d+)*", text))
    for w in re.findall(r"\b[a-z][a-z'-]{3,}\b", text):
        if w not in _MERGE_STOP:
            units.add(w)
    return {u for u in units if u}


def merge_ok(old: str, new_fact: str, merged: str, max_lost: int = 1) -> tuple[bool, dict]:
    """Deterministic check of an LLM merge: at most `max_lost` key units of OLD may disappear (the superseded
    value), and every capitalised name / number of the NEW fact must appear in the merge."""
    lo = merged.lower()
    lost = sorted(u for u in key_units(old) if u not in lo)
    nf, new_isos = _strip_dates(new_fact)
    new_caps = {m.lower() for m in re.findall(r"\b[A-Z][\w'-]*(?:\s+[A-Z][\w'-]*)*", nf)} | \
        set(re.findall(r"\d+(?:[.,]\d+)*", nf)) | new_isos
    new_caps -= {"the user", "the user's", "the", "user", "i", "my"}
    if new_isos and any(d in merged for d in new_isos):
        # the resolved date is present: month names / day numbers of the same date need not be repeated
        new_caps = {u for u in new_caps if u in new_isos or not (u in _MONTHS or u.split()[0] in _MONTHS
                                                                  or re.fullmatch(r"\d{1,2}", u))}
    missing_new = sorted(u for u in new_caps if u not in lo)
    ok = len(lost) <= max_lost and not missing_new and len(merged) <= 2 * (len(old) + len(new_fact))
    return ok, {"lost": lost, "missing_new": missing_new}


def merge_update(llm, old: str, new_fact: str, retries: int = 1):
    """Returns (merged_text | None, info)."""
    out = call_structured(llm, [{"role": "system", "content": MERGE_SYSTEM},
                                {"role": "user", "content": f"OLD memory: {old}\nNEW information: {new_fact}"}],
                          MergeOut, retries=retries)
    if not out.ok:
        return None, {"errors": out.errors}
    merged = out.value.merged.strip()
    ok, info = merge_ok(old, new_fact, merged)
    return (merged if ok else None), {**info, "candidate": merged}


def drop_departures(recs: list) -> tuple[list, int]:
    """Drop 'User left X' records when the same extraction also states the new value of that kind (F2)."""
    keep, dropped = [], 0
    for r in recs:
        others = [o for o in recs if o is not r and o.value_type == r.value_type and o.value != r.value]
        if DEPARTURE_RE.search(r.statement) and others:
            dropped += 1
            continue
        keep.append(r)
    return keep, dropped


class EvidenceLayer:
    """Raw-turn retention + memory->evidence links + deletion cascade, in the memory DB."""

    def __init__(self, store: SQLiteStore, raw_index: LanceIndex | None, embedder):
        self.store, self.raw_index, self.embedder = store, raw_index, embedder
        self.store.db.executescript(EVIDENCE_SCHEMA_SQL)
        self.store.db.commit()
        self.current_turn: dict | None = None

    def add_raw_turn(self, user_id, session_id, turn_idx, day, role, text, index=True) -> str:
        rid = uuid.uuid4().hex
        self.store.db.execute("INSERT INTO raw_turns (id,user_id,session_id,turn_idx,date,role,text) VALUES (?,?,?,?,?,?,?)",
                              (rid, user_id, session_id, turn_idx, day, role, text))
        self.store.commit()
        if index and self.raw_index is not None:
            self.raw_index.upsert(rid, user_id, self.embedder.embed_documents([f"[{day}] {role}: {text}"])[0])
        return rid

    def on_write(self, user_id, rec, fact, meta):
        rid = (self.current_turn or {}).get("raw_turn_id")
        src = (self.current_turn or {}).get("text", "")
        q = meta.get("evidence") or ""
        verified = int(bool(q) and _ws(q) in _ws(src))
        self.store.db.execute("INSERT INTO memory_evidence (memory_id,raw_turn_id,evidence_quote,evidence_verified,attrs)"
                              " VALUES (?,?,?,?,?)", (rec.id, rid, q, verified, json.dumps(meta)))

    def slot_of(self, memory_id) -> str | None:
        r = self.store.db.execute("SELECT attrs FROM memory_evidence WHERE memory_id=?", (memory_id,)).fetchone()
        return json.loads(r["attrs"] or "{}").get("attribute") if r else None

    def evidence_for(self, memory_id) -> dict | None:
        r = self.store.db.execute("SELECT * FROM memory_evidence WHERE memory_id=?", (memory_id,)).fetchone()
        return dict(r) if r else None

    def on_delete(self, user_id, rec, fact, meta):
        """Cascade: delete raw evidence of the whole lineage + raw turns containing the deleted value."""
        ids = [r["id"] for r in self.store.db.execute("SELECT id FROM memories WHERE lineage_id=?", (rec.lineage_id,))]
        q = ",".join("?" * len(ids))
        ev = self.store.db.execute(f"SELECT raw_turn_id, attrs FROM memory_evidence WHERE memory_id IN ({q})", ids).fetchall()
        raw_ids = {e["raw_turn_id"] for e in ev if e["raw_turn_id"]}
        values = {json.loads(e["attrs"] or "{}").get("value") for e in ev} - {None, ""}
        values |= set(re.findall(r"\b[A-Z][a-z]{2,}\b", rec.text)) - {"User", "The"}
        for v in values:
            for r in self.store.db.execute("SELECT id FROM raw_turns WHERE user_id=? AND status='active' AND text LIKE ?",
                                           (user_id, f"%{v}%")):
                raw_ids.add(r["id"])
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        for rid in raw_ids:
            self.store.db.execute("UPDATE raw_turns SET status='deleted', deleted_at=?, delete_reason=? WHERE id=?",
                                  (now, f"cascade from memory {rec.id}", rid))
            if self.raw_index is not None:
                self.raw_index.remove(rid)
        self.store.db.execute(f"UPDATE memory_evidence SET evidence_quote='[deleted]' WHERE memory_id IN ({q})", ids)
        self.cascaded = sorted(raw_ids)

    def raw_search(self, user_id, query, k) -> list[dict]:
        if self.raw_index is None:
            return []
        out = []
        for rid, score in self.raw_index.search(user_id, self.embedder.embed_query(query), k * 2):
            r = self.store.db.execute("SELECT * FROM raw_turns WHERE id=? AND status='active'", (rid,)).fetchone()
            if r:
                out.append({**dict(r), "score": score})
        return out[:k]


def make_extractor(method: str, llm, retries: int, counters: dict):
    """Return extractor(new_messages, recent, session_date) for M1/M2/M3/M2u (M0 uses the built-in P1 path)."""
    fmt = lambda ms: "\n".join(f"{m['role']}: {m['content']}" for m in ms)  # noqa: E731

    def prompt(new, recent, sd):
        return (f"Conversation date: {sd or 'unknown'}\n\nEarlier messages (context only):\n{fmt(recent) or '(none)'}\n\n"
                f"New messages (extract from these):\n{fmt(new)}")

    if method == "M1":
        def ex1(new, recent, sd):
            out = call_structured(llm, [{"role": "system", "content": ATOMIC_SYSTEM},
                                        {"role": "user", "content": prompt(new, recent, sd)}], FactExtraction, retries)
            if not out.ok:
                return False, [], out.errors
            return True, [(f, {}) for f in out.value.facts], out.errors
        return ex1

    wrapped = llm

    def to_pairs(recs: list[Record], sd):
        ref = date.fromisoformat(sd) if sd else None
        pairs = []
        for r in recs:
            iso, rule, src = None, None, None
            if r.time_expression and ref:
                res = resolve(r.time_expression, ref)
                if res:
                    iso, rule, src = res.get("date") or f"{res['start']}..{res['end']}", res["rule"], "time_expression"
            if iso is None and ref and DEV_FIXES:
                # dev fix 1 (P2-A dev run dev1): the extractor sometimes leaves time_expression null even though
                # the statement/evidence still contains "in 3 weeks" etc. Resolve from those texts in code.
                for cand in (r.evidence or "", r.statement):
                    res = resolve(cand, ref)
                    if res:
                        iso, rule, src = res.get("date") or f"{res['start']}..{res['end']}", res["rule"], "scan"
                        break
            text = r.statement.strip()
            if iso and DEV_FIXES and ".." not in iso and RELATIVE_RE.search(text):
                # dev fix 2: replace the relative phrase instead of appending, so answers cannot echo
                # "next Tuesday" without the date.
                text = RELATIVE_RE.sub(f"on {iso}", text, count=1)
            if iso and iso not in text:
                text = f"{text} (date: {iso})"
            if DEV_FIXES:
                # dev fix 4: the statement spelled out a number the user typed in digits ("twelve" vs "12").
                # Keep the user's digits: append numbers from the verbatim evidence that the statement lost.
                lost = [n for n in re.findall(r"\d+(?:[.,]\d+)*", r.evidence or "")
                        if n not in text and n not in (iso or "")]
                if lost:
                    text = f"{text} (value: {', '.join(dict.fromkeys(lost))})"
            if r.polarity == "negative" and not NEG_CUES.search(text):
                text = f"{text} (negated: user does not / no longer)"
            f = Fact(text=text[:400], kind=r.kind, event_time=iso if iso and ".." not in iso else None)
            pairs.append((f, {**r.model_dump(), "resolved_date": iso, "date_rule": rule, "date_source": src}))
        return pairs

    sys_prompt = STRUCT_SYSTEM_UPDATE if method == "M2u" else STRUCT_SYSTEM

    def ex23(new, recent, sd):
        out = call_structured(wrapped, [{"role": "system", "content": sys_prompt},
                                        {"role": "user", "content": prompt(new, recent, sd)}], StructExtraction, retries)
        if not out.ok:
            return False, [], out.errors
        recs = list(out.value.records)
        errs = list(out.errors)
        if method == "M3":
            user_txt = " ".join(m["content"] for m in new if m["role"] == "user")
            items = salient_items(user_txt, date.fromisoformat(sd) if sd else None)
            pairs0 = to_pairs(recs, sd)
            miss = uncovered(items, recs, [m.get("resolved_date") for _, m in pairs0 if m.get("resolved_date")])
            counters["verify_checked"] = counters.get("verify_checked", 0) + 1
            if miss and not (len(recs) == 0 and not items["proper_nouns"] and not items["numbers"]):
                counters["verify_repairs"] = counters.get("verify_repairs", 0) + 1
                counters.setdefault("verify_missing", []).append(miss)
                rep = call_structured(wrapped, [
                    {"role": "system", "content": STRUCT_SYSTEM},
                    {"role": "user", "content": prompt(new, recent, sd) + "\n\nAlready extracted:\n" +
                     "\n".join(f"- {r.statement}" for r in recs) +
                     "\n\nThese items from the user's message are NOT covered yet: " + "; ".join(miss) +
                     ".\nReturn ONLY additional records that cover them (they may correct a record above). "
                     "If an item is not personal information about the user, ignore it."}], StructExtraction, retries)
                if rep.ok:
                    seen = {_ws(r.statement) for r in recs}
                    recs += [r for r in rep.value.records if _ws(r.statement) not in seen]
                else:
                    errs += rep.errors
        if method == "M2u":
            recs, n_drop = drop_departures(recs)
            counters["departures_dropped"] = counters.get("departures_dropped", 0) + n_drop
        return True, to_pairs(recs, sd), errs
    return ex23


def answer_structured(mm: MemoryManager, llm_ans, user_id, question, today, with_evidence=None, stream=False):
    ctx, kept = mm.build_context(user_id, question)
    if with_evidence is not None and kept:
        lines = []
        for i, c in enumerate(kept):
            ev = with_evidence.evidence_for(c.rec.id)
            q = f' | evidence: "{ev["evidence_quote"]}"' if ev and ev.get("evidence_quote") else ""
            lines.append(f"[{i}] {c.rec.text} (recorded {c.rec.created_at[:10]}){q}")
        ctx = "\n".join(lines)
    return _answer(llm_ans, ctx, question, today, [c.rec.id for c in kept], mm.count_tokens, stream)


def answer_raw(ev: EvidenceLayer, llm_ans, user_id, question, today, k, count_tokens, budget, stream=False):
    hits = ev.raw_search(user_id, question, k)
    lines, used = [], 0
    for h in sorted(hits, key=lambda h: (h["date"] or "", h["turn_idx"] or 0)):
        line = f"[{h['date']}] {h['role']}: {h['text']}"
        n = count_tokens(line)
        if used + n > budget:
            break
        lines.append(line); used += n
    ctx = "\n".join(lines) or "(no relevant conversation found)"
    return _answer(llm_ans, ctx, question, today, [h["id"] for h in hits], count_tokens, stream,
                   header="Relevant past conversation excerpts (the user's own words, with dates)")


def _answer(llm_ans, ctx, question, today, ids, count_tokens, stream, header="Memories"):
    msgs = [{"role": "system", "content": ANSWER_SYSTEM_P2},
            {"role": "user", "content": f"Today's date: {today or 'unknown'}\n\n{header}:\n{ctx}\n\nQuestion: {question}"}]
    n0 = len(llm_ans.calls)
    out = call_structured(llm_ans, msgs, Answer, 1)
    calls = llm_ans.calls[n0:]
    return {"answer": out.value.answer if out.ok else "I don't know.", "ok": out.ok, "context": ctx,
            "context_tokens": count_tokens(ctx), "retrieved_ids": ids, "calls": calls}


__all__ = ["ATOMIC_SYSTEM", "STRUCT_SYSTEM", "EvidenceLayer", "make_extractor", "answer_structured", "answer_raw",
           "salient_items", "uncovered", "Record", "StructExtraction", "ANSWER_SYSTEM_P2", "timedelta"]
