"""P3-L1/L2: working context over a LifecycleStore, and LOGICAL invalidation strategies.

Logical vs physical invalidation
  The application cannot evict individual KV-cache entries in LM Studio. It can only change the prompt text. A
  working context is logically invalid when it contains a memory version that is no longer current (superseded)
  or no longer allowed (deleted). Physical cache eviction is decided by the runtime: tokens after the first
  changed position must be recomputed, tokens before it may be reused if the runtime still holds them. This module
  predicts only the divergence point (`common_prefix`); actual reuse is measured from the server log.

Strategies (how the working block reacts to store changes)
  rebuild   re-render the whole block from the store (chronological by valid_from; historical versions kept as
            marked "[from A to B] (former)" lines). Divergence at the first position where the layout changes.
  patch     update only affected lines in place: the superseded line becomes a marked historical line, the new
            current line is inserted right after it; deleted lines are removed. New facts are appended.
  append    never edit existing lines: append "[from D] UPDATE: ..." lines. Deleted content is the exception: it
            must be removed (forced removal, counted), because explicit deletion overrides prefix stability.
  append_cp append + PERIODIC compaction: after every `period` store changes, re-render the block as `rebuild` does
            (former lines get explicit intervals, UPDATE lines disappear).
  append_cb append + BUDGET-TRIGGERED compaction: compact when the tokens of superseded content still rendered without
            an end date (old current lines and superseded UPDATE lines) exceed `stale_budget` tokens.
  retrieve  no persistent block: each request retrieves top-k lines (current + marked historical) by similarity.
  none      NEGATIVE CONTROL ONLY: block frozen at session start (no updates, no deletions). Used to show that
            the stale and leakage metrics detect violations; never a candidate policy.

No ground-truth answers or future requests are inputs here: the block depends only on the store state.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..memory.lifecycle import Fact, LifecycleStore

STRATEGIES = ["rebuild", "patch", "append", "append_cp", "append_cb", "retrieve"]
COMPACTION = {"period": 5, "stale_budget": 200}   # dev settings (P3-L2); frozen only at the protocol freeze
CONTROLS = ["none"]

INSTRUCTIONS = (
    "You are a personal assistant with a memory of facts about the user. Answer the user's question from the memory "
    "lines below. Lines marked (former) describe the past; a line marked UPDATE replaces earlier lines about the same "
    "thing. If the memory does not contain the answer, say you don't know. Answer briefly.")


@dataclass
class Line:
    key: str            # memory version id
    lineage: str
    version: int
    form: str           # current | former | update
    text: str

    def render(self) -> str:
        return f"- {self.text}"


def cur_line(f: Fact) -> Line:
    return Line(f.id, f.lineage_id, f.version, "current", f"[from {f.valid_from[:10]}] {f.text}")


def former_line(f: Fact) -> Line:
    end = f.valid_to[:10] if f.valid_to else "?"
    return Line(f.id, f.lineage_id, f.version, "former", f"[from {f.valid_from[:10]} to {end}] (former) {f.text}")


def update_line(f: Fact) -> Line:
    return Line(f.id, f.lineage_id, f.version, "update", f"[from {f.valid_from[:10]}] UPDATE: {f.text}")


@dataclass
class WorkingContext:
    user_id: str
    lines: list[Line] = field(default_factory=list)
    stats: dict = field(default_factory=lambda: {"rebuilds": 0, "patched": 0, "appended": 0, "forced_removals": 0,
                                                 "added": 0, "compactions": 0, "changes_since_compact": 0,
                                                 "last_compacted": False})

    def keys(self) -> set[str]:
        return {l.key for l in self.lines}

    def block(self) -> str:
        return "\n".join(l.render() for l in self.lines)


def render_prompt(block: str, date: str, question: str, session_prefix: str = "") -> str:
    """Stable parts first (instructions, memory block), request-specific parts last."""
    return f"{session_prefix}{INSTRUCTIONS}\n\nMemory:\n{block}\n\nToday's date: {date}\nQuestion: {question}"


def full_lines(store: LifecycleStore, user_id: str) -> list[Line]:
    """Canonical rendering of the store: every non-deleted version, chronological by valid_from, former lines marked."""
    facts = [f for f in store._facts(user_id, "AND status!='deleted'")]
    facts.sort(key=lambda f: (f.valid_from, f.recorded_at, f.version))
    return [cur_line(f) if f.status == "active" else former_line(f) for f in facts]


def stale_lines(wc: WorkingContext, store: LifecycleStore) -> dict:
    """Logical validity check of a working block against the store."""
    out = {"superseded_unmarked": [], "deleted": [], "missing_current": []}
    by_lineage_update = {l.lineage for l in wc.lines if l.form == "update"}
    for l in wc.lines:
        r = store.get(l.key)
        if r is None or r.status == "deleted":
            out["deleted"].append(l.key)
        elif r.status == "superseded" and l.form == "current":
            later = [x for x in wc.lines if x.lineage == l.lineage and x.version > l.version]
            if not later and l.lineage not in by_lineage_update:
                out["superseded_unmarked"].append(l.key)
    have = wc.keys()
    out["missing_current"] = [f.id for f in store.current(wc.user_id) if f.id not in have]
    return out


def init_context(store: LifecycleStore, user_id: str) -> WorkingContext:
    return WorkingContext(user_id, full_lines(store, user_id))


def stale_tokens(wc: WorkingContext, store: LifecycleStore, ntok) -> int:
    """Tokens of superseded content rendered without an end date (append-only residue)."""
    n = 0
    for l in wc.lines:
        r = store.get(l.key)
        if r is not None and r.status == "superseded" and l.form in ("current", "update"):
            n += ntok(l.render())
    return n


def apply(strategy: str, wc: WorkingContext, store: LifecycleStore, ntok=None, cfg=None) -> WorkingContext:
    """Bring the block in line with the store according to the strategy. Returns a new WorkingContext."""
    if strategy in ("append_cp", "append_cb"):
        cfg = {**COMPACTION, **(cfg or {})}
        new = apply("append", wc, store)
        st = new.stats
        n_change = (st["appended"] + st["added"] + st["forced_removals"]) - (
            wc.stats["appended"] + wc.stats["added"] + wc.stats["forced_removals"])
        st["changes_since_compact"] = wc.stats["changes_since_compact"] + n_change
        due = (st["changes_since_compact"] >= cfg["period"] if strategy == "append_cp"
               else stale_tokens(new, store, ntok or (lambda x: len(x) // 4)) > cfg["stale_budget"])
        st["last_compacted"] = False
        if due:
            lines = full_lines(store, wc.user_id)
            st.update(compactions=st["compactions"] + 1, changes_since_compact=0, last_compacted=True)
            return WorkingContext(wc.user_id, lines, st)
        return new
    if strategy == "none":
        return wc
    if strategy == "retrieve":
        return WorkingContext(wc.user_id, [], dict(wc.stats))
    st = dict(wc.stats)
    st["last_compacted"] = False
    if strategy == "rebuild":
        new = full_lines(store, wc.user_id)
        if [l.text for l in new] != [l.text for l in wc.lines]:
            st["rebuilds"] += 1
        return WorkingContext(wc.user_id, new, st)

    lines = []
    have = set()
    for l in wc.lines:
        r = store.get(l.key)
        if r is None or r.status == "deleted":
            st["forced_removals" if strategy == "append" else "patched"] += 1
            continue
        lines.append(l)
        have.add(l.key)
    if strategy == "patch":
        out = []
        for l in lines:
            f = store.fact(l.key)
            if f.status == "superseded" and l.form == "current":
                out.append(former_line(f))
                st["patched"] += 1
                # walk to the current version, inserting intermediate versions as former lines
                nxt = store.fact(f.rec.superseded_by)
                while nxt is not None and nxt.status == "superseded":
                    if nxt.id not in have:
                        out.append(former_line(nxt)); have.add(nxt.id)
                    nxt = store.fact(nxt.rec.superseded_by)
                if nxt is not None and nxt.status == "active" and nxt.id not in have:
                    out.append(cur_line(nxt)); have.add(nxt.id)
            else:
                out.append(l)
        lines = out
        for f in store.current(wc.user_id):              # genuinely new lineages: append
            if f.id not in have:
                lines.append(cur_line(f)); have.add(f.id)
                st["added"] += 1
    elif strategy == "append":
        lineages = {l.lineage for l in lines}
        for f in store.current(wc.user_id):
            if f.id in have:
                continue
            chain = [f]                      # every version not yet rendered, incl. intermediate ones
            while chain[-1].rec.supersedes and chain[-1].rec.supersedes not in have:
                prev = store.fact(chain[-1].rec.supersedes)
                if prev is None or prev.status == "deleted":
                    break
                chain.append(prev)
            for v in reversed(chain):
                lines.append(update_line(v) if v.lineage_id in lineages else cur_line(v))
                st["appended" if v.lineage_id in lineages else "added"] += 1
                lineages.add(v.lineage_id)
                have.add(v.id)
    else:
        raise ValueError(strategy)
    return WorkingContext(wc.user_id, lines, st)


def retrieve_lines(store: LifecycleStore, user_id: str, scores: dict[str, float], k: int) -> list[Line]:
    """Top-k non-deleted versions by a similarity score keyed by memory id (computed by the caller from the
    question only). Former versions are included, marked, so historical questions can be answered."""
    cand = [f for f in store._facts(user_id, "AND status!='deleted'") if f.id in scores]
    cand.sort(key=lambda f: -scores[f.id])
    top = sorted(cand[:k], key=lambda f: (f.valid_from, f.recorded_at, f.version))
    return [cur_line(f) if f.status == "active" else former_line(f) for f in top]


def common_prefix(a: list[int], b: list[int]) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n
