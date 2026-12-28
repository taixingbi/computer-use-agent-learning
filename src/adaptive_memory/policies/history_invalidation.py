"""Conversation-history invalidation after document changes (P3-K; frozen before the held-out run).

A recent-conversation (STM) entry is the question, the model's (truncated) answer and the document labels it cited.
These entries are the only *derived* artefacts that carry document content forward in this system: the document block is
rebuilt on change (ContextBuilder rebuild rule), LTM never stores document text, and no conversation summaries exist.

On a document change (update or removal) every entry is checked for two kinds of dependency:

  citation  the entry cites a chunk whose content is no longer live. A cited chunk of an older version whose text is
            unchanged in the current version resolves to the current version and is NOT a dependency
            ("citations resolve to the appropriate document version"). A cited label that was never shown in the
            session cannot be resolved and is treated as a dependency (conservative; reported separately).
  content   the answer restates content that is no longer supported by any live source: lower-cased word tokens of the
            changed chunks minus tokens of every live chunk and of every LTM text.

Two modes, deliberately different:

  remove    ordinary document removal or update: information still supported elsewhere (another live document or the
            user's memory) stays; only unsupported content invalidates.
  forget    an explicit request to forget the document's information: additionally, value-like tokens of the forgotten
            chunks (containing a digit, '/', '_' or '.') invalidate even when another live source also states them,
            and an entry whose QUESTION mentions such content is dropped too.

Neither mode deletes anything from runtime caches or disk, and neither is complete semantic deletion: an uncited
paraphrase that shares no token with the changed content survives.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_./:-]*")
MIN_LEN = 3


def tokens(text: str) -> set[str]:
    out = set()
    for t in TOKEN_RE.findall((text or "").lower().replace("\\", "")):
        t = t.rstrip("./:-")
        if len(t) >= MIN_LEN:
            out.add(t)
    return out


def value_like(t: str) -> bool:
    return any(ch.isdigit() for ch in t) or any(ch in t for ch in "/_.")


@dataclass
class Entry:
    question: str
    answer: str
    cited: list[str]                     # document labels (d:xxxx) cited by the answer
    meta: dict = field(default_factory=dict)


@dataclass
class Change:
    gone: set[str]                       # chunk ids live before the event and not after
    changed: set[str]                    # of those: content not present in any live chunk
    unsupported: set[str]                # tokens of changed content not supported by any live source
    forget_values: set[str]              # value-like tokens of the changed content (forget mode)
    mode: str
    compute_s: float = 0.0


def record(ks, chunk_id: str) -> dict:
    r = ks.chunks[chunk_id]
    return {"chunk_id": chunk_id, "doc_id": r["doc_id"], "embed_hash": r["embed_hash"], "text": r["text"],
            "doc_version": r["doc_version"]}


def snapshot(ks) -> dict[str, dict]:
    """Live chunk records; take it right BEFORE a document event (the store drops superseded/removed records)."""
    return {c: record(ks, c) for c in ks._live if c in ks.chunks}


def describe_change(ks, before: dict[str, dict], support_texts: list[str], mode: str = "remove") -> Change:
    """Call right after the store committed the event. before: snapshot(ks) taken before it. support_texts: the
    user's LTM texts (facts + raw turns)."""
    assert mode in ("remove", "forget"), mode
    t0 = time.perf_counter()
    live = ks._live
    gone = set(before) - set(live)
    live_hash = {ks.chunks[c]["embed_hash"] for c in live if c in ks.chunks}
    changed = {c for c in gone if before[c]["embed_hash"] not in live_hash}
    ch_tok = set().union(*(tokens(before[c]["text"]) for c in changed)) if changed else set()
    sup = set()
    for c in live:
        if c in ks.chunks:
            sup |= tokens(ks.chunks[c]["text"])
    for s in support_texts:
        sup |= tokens(s)
    unsupported = ch_tok - sup
    fv = {t for t in ch_tok if value_like(t)} if mode == "forget" else set()
    return Change(gone, changed, unsupported, fv, mode, time.perf_counter() - t0)


def resolve(label: str, shown: dict[str, dict], ks) -> tuple[str, str | None]:
    """shown: citation label -> record() of every document chunk shown in this session.
    -> (status, chunk id): live | same_content (older version whose text is unchanged in the live version, resolved
    to that live chunk) | changed | unresolved (label never shown)."""
    rec = shown.get(label)
    if rec is None:
        return "unresolved", None
    if rec["chunk_id"] in ks._live:
        return "live", rec["chunk_id"]
    for c in ks._live:
        r = ks.chunks.get(c)
        if r and r["doc_id"] == rec["doc_id"] and r["embed_hash"] == rec["embed_hash"]:
            return "same_content", c
    return "changed", rec["chunk_id"]


def dependencies(e: Entry, ch: Change, shown: dict, ks) -> list[str]:
    why = []
    for lab in e.cited:
        st, _ = resolve(lab, shown, ks)
        if st == "changed":
            why.append("cites_changed")
        elif st == "unresolved":
            why.append("cites_unresolved")
    at = tokens(e.answer)
    if at & ch.unsupported:
        why.append("restates_unsupported")
    if ch.mode == "forget":
        if at & ch.forget_values:
            why.append("restates_forgotten_value")
        if tokens(e.question) & (ch.unsupported | ch.forget_values):
            why.append("question_mentions_forgotten")
    return sorted(set(why))


def invalidate(entries: list[Entry], ch: Change, shown: dict, ks) -> tuple[list[Entry], list[tuple[Entry, list[str]]], float]:
    """-> (kept, dropped with reasons, seconds)."""
    t0 = time.perf_counter()
    kept, dropped = [], []
    for e in entries:
        why = dependencies(e, ch, shown, ks)
        (dropped.append((e, why)) if why else kept.append(e))
    return kept, dropped, time.perf_counter() - t0 + ch.compute_s


def disclosed(text: str, ch: Change) -> set[str]:
    """Changed-and-unsupported (and, for forget, forgotten value) tokens present in a text, e.g. a new prompt."""
    t = tokens(text)
    return (t & ch.unsupported) | (t & ch.forget_values)
