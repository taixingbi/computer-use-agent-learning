"""Mem0-inspired memory pipeline (NOT a faithful Mem0 reproduction):

  conversation turn -> fact extraction (LLM, JSON schema) -> candidate retrieval (LanceDB, active only)
  -> deterministic exact-duplicate check -> operation decision (LLM, JSON schema, per fact)
  -> semantic validation -> transactional apply (SQLite source of truth + LanceDB index) -> history log

Differences from Mem0 as published (arXiv:2504.19413): no asynchronous conversation summary S;
one decision call per fact (Mem0 uses a tool call per fact as well, prompts unpublished);
UPDATE creates a new version and marks the old one superseded instead of overwriting in place;
exact normalized duplicates are resolved deterministically without an LLM call;
explicit forget requests are a separate extracted fact kind.
"""
from __future__ import annotations

import json

from dataclasses import asdict, dataclass, field
from typing import Callable

from ..llm.client import LLMError
from .embedder import Embedder
from .llm_ops import (ANSWER_SYSTEM, DECIDE_SYSTEM, EXTRACT_SYSTEM, Answer, Decision, FactExtraction,
                      JSONLLM, call_structured)
from .schemas import Fact, OpType
from .store import MemoryRecord, SQLiteStore, norm_hash
from .vector import LanceIndex


@dataclass
class OpRecord:
    event: str                      # ADD / UPDATE / DELETE / NOOP
    decided_by: str                 # llm | dedupe_exact | dedupe_semantic | fallback | extract_failed
    fact: str | None = None
    fact_kind: str | None = None
    memory_id: str | None = None    # resulting / affected memory
    old_text: str | None = None
    new_text: str | None = None
    conflict: bool = False
    reason: str = ""
    errors: list[str] = field(default_factory=list)


@dataclass
class Candidate:
    rec: MemoryRecord
    score: float


class MemoryManager:
    def __init__(self, store: SQLiteStore, index: LanceIndex, embedder: Embedder, llm: JSONLLM, cfg: dict,
                 token_counter: Callable[[str], int] | None = None, *, extractor=None, on_write=None,
                 on_delete=None, slot_lookup=None):
        """P2 hooks (all optional; None => exact P1 behaviour):
        extractor(new_messages, recent, session_date) -> (ok, [(Fact, meta)], errors)
        on_write(user_id, rec, fact, meta)   after ADD/UPDATE (inside the same SQLite transaction)
        on_delete(user_id, rec, fact, meta)  after DELETE (inside the same SQLite transaction)
        cfg["canonical_write"]: write the extracted fact text verbatim on ADD/UPDATE instead of the
        decision LLM's (possibly paraphrased) text.
        cfg["update_integrity"] (P2-E): an LLM UPDATE may only supersede a memory of the SAME slot
        (slot_lookup(memory_id) -> attribute). A different-slot UPDATE becomes an ADD, so existing atomic facts
        survive (fixes the P2-A merge-overwrite flaw F1)."""
        self.store, self.index, self.embedder, self.llm, self.cfg = store, index, embedder, llm, cfg
        self.extractor, self.on_write, self.on_delete = extractor, on_write, on_delete
        self.slot_lookup = slot_lookup
        self._meta: dict[int, dict] = {}
        self.count_tokens = token_counter or (lambda s: max(1, len(s) // 4))  # approx unless a tokenizer is given

    # ------------------------------------------------------------------ retrieval
    def search(self, user_id: str, query: str, k: int, *, query_vec=None) -> list[Candidate]:
        vec = query_vec if query_vec is not None else self.embedder.embed_query(query)
        out = []
        for mid, score in self.index.search(user_id, vec, k * 2):
            rec = self.store.get(mid)
            if rec is not None and rec.status == "active":   # defense in depth: SQLite status is authoritative
                out.append(Candidate(rec, score))
        return out[:k]

    # ------------------------------------------------------------------ ingestion
    def add_turn(self, user_id: str, session_id: str, turn_idx: int, new_messages: list[dict],
                 recent: list[dict] | None = None, session_date: str | None = None) -> list[OpRecord]:
        recent = (recent or [])[-self.cfg["recent_messages_m"]:]
        if self.extractor is not None:
            ok, pairs, errs = self.extractor(new_messages, recent, session_date)
            if not ok:
                self.store.log(user_id, "EXTRACT_FAILED", reason="; ".join(errs), session_id=session_id,
                               turn_idx=turn_idx, decided_by="fallback")
                return [OpRecord("NOOP", "extract_failed", errors=errs)]
            excerpt = " | ".join(m["content"] for m in new_messages if m["role"] == "user")
            ops = []
            for f, meta in pairs:
                self._meta[id(f)] = meta
                ops.append(self._process_fact(user_id, session_id, turn_idx, f, excerpt, session_date))
            return ops
        fmt = lambda ms: "\n".join(f"{m['role']}: {m['content']}" for m in ms)  # noqa: E731
        user_prompt = (f"Conversation date: {session_date or 'unknown'}\n\n"
                       f"Earlier messages (context only):\n{fmt(recent) or '(none)'}\n\n"
                       f"New messages (extract from these):\n{fmt(new_messages)}")
        ex = call_structured(self.llm, [{"role": "system", "content": EXTRACT_SYSTEM},
                                        {"role": "user", "content": user_prompt}],
                             FactExtraction, retries=self.cfg["llm_retries"])
        if not ex.ok:
            self.store.log(user_id, "EXTRACT_FAILED", reason="; ".join(ex.errors), session_id=session_id,
                           turn_idx=turn_idx, decided_by="fallback")
            return [OpRecord("NOOP", "extract_failed", errors=ex.errors)]
        excerpt = " | ".join(m["content"] for m in new_messages if m["role"] == "user")
        ops = []
        for fact in ex.value.facts:
            ops.append(self._process_fact(user_id, session_id, turn_idx, fact, excerpt, session_date))
        return ops

    def _process_fact(self, user_id, session_id, turn_idx, fact: Fact, excerpt, session_date) -> OpRecord:
        prov = dict(session_id=session_id, turn_idx=turn_idx)
        if fact.kind == "fact":
            dup = self.store.find_active_by_hash(user_id, norm_hash(fact.text))
            if dup:
                self.store.log(user_id, "NOOP", dup.id, fact_text=fact.text, reason="exact duplicate",
                               decided_by="dedupe_exact", **prov)
                return OpRecord("NOOP", "dedupe_exact", fact.text, fact.kind, dup.id, reason="exact duplicate")
        qvec = self.embedder.embed_query(fact.text)
        cands = self.search(user_id, fact.text, self.cfg["candidate_top_s"], query_vec=qvec)
        thr = self.cfg.get("duplicate_cosine_threshold")
        if fact.kind == "fact" and thr is not None and cands and cands[0].score >= thr:
            c = cands[0]
            self.store.log(user_id, "NOOP", c.rec.id, fact_text=fact.text, reason=f"semantic duplicate {c.score:.3f}",
                           decided_by="dedupe_semantic", **prov)
            return OpRecord("NOOP", "dedupe_semantic", fact.text, fact.kind, c.rec.id,
                            reason=f"cosine {c.score:.3f} >= {thr}")
        conflict_thr = self.cfg["conflict_cosine_threshold"]
        listing = "\n".join(
            f"[{i}] {c.rec.text} (recorded {c.rec.created_at[:10]}"
            f"{', event ' + c.rec.event_time if c.rec.event_time else ''}"
            f"{', HIGH SIMILARITY - check for duplicate or conflict' if c.score >= conflict_thr else ''})"
            for i, c in enumerate(cands)) or "(no existing memories)"
        kind_note = ("This is an explicit FORGET REQUEST from the user: choose DELETE for the memory it refers to, "
                     "or NOOP if none matches." if fact.kind == "forget_request" else "")
        msgs = [{"role": "system", "content": DECIDE_SYSTEM},
                {"role": "user", "content": f"Existing memories:\n{listing}\n\nNew fact: {fact.text}\n"
                                            f"Fact event time: {fact.event_time or 'none'}\n{kind_note}"}]

        def semantic_check(d: Decision):
            if d.target is not None and d.event != OpType.NOOP and not (0 <= d.target < len(cands)):
                raise ValueError(f"target {d.target} not in candidate range 0..{len(cands) - 1}")
            if fact.kind == "forget_request" and d.event in (OpType.ADD, OpType.UPDATE):
                raise ValueError("forget_request must not ADD or UPDATE")

        out = call_structured(self.llm, msgs, Decision, retries=self.cfg["llm_retries"], extra_validate=semantic_check)
        if not out.ok:
            self.store.log(user_id, "NOOP", fact_text=fact.text, reason="decision failed; safe fallback",
                           decided_by="fallback", detail={"errors": out.errors}, **prov)
            return OpRecord("NOOP", "fallback", fact.text, fact.kind, errors=out.errors,
                            reason="decision failed; safe fallback")
        d: Decision = out.value
        if self.cfg.get("noop_guard") and d.event == OpType.NOOP and fact.kind != "forget_request":
            # dev fix 3 (P2-A dev): the decision LLM NOOPed a new negated fact ("does not drink soda") although no
            # candidate mentions its value. If no candidate contains the extracted value, ADD instead.
            val = (self._meta.get(id(fact), {}).get("value") or "").strip().lower()
            if val and not any(val in c.rec.text.lower() for c in cands):
                d = Decision(event=OpType.ADD, target=None, text=fact.text,
                             reason=f"noop_guard: no candidate contains value '{val}' (llm said NOOP: {d.reason})"[:400])
        return self._apply(user_id, fact, d, cands, excerpt, session_date, prov, out.errors)

    def _apply(self, user_id, fact, d: Decision, cands, excerpt, session_date, prov, errors) -> OpRecord:
        target = cands[d.target] if d.target is not None and 0 <= d.target < len(cands) else None
        conflict = d.event in (OpType.UPDATE, OpType.DELETE) and fact.kind == "fact"
        ts = f"{session_date}T00:00:00+00:00" if session_date else None
        meta = self._meta.get(id(fact), {})
        merged = None
        if (self.cfg.get("merge_update") and d.event == OpType.UPDATE and target is not None
                and fact.kind == "fact"):
            # P2-E dev2: rewrite the old memory changing only what the new fact supersedes; accept only if the
            # deterministic preservation check passes (p2_methods.merge_ok), else fall through to the slot rule.
            from .p2_methods import merge_update
            merged, minfo = merge_update(self.llm, target.rec.text, fact.text, self.cfg.get("llm_retries", 1))
            if merged:
                d = d.model_copy(update={"text": merged, "reason": f"merge_update (llm: {d.reason})"[:400]})
            else:
                errors = list(errors) + [f"merge_rejected: {json.dumps(minfo)[:300]}"]
        if (self.cfg.get("update_integrity") and d.event == OpType.UPDATE and target is not None
                and fact.kind == "fact" and merged is None):
            from .p2_methods import same_slot   # local import: p2_methods imports this module
            old_slot = self.slot_lookup(target.rec.id) if self.slot_lookup else None
            if not same_slot(old_slot, meta.get("attribute"), target.rec.text, fact.text, meta.get("value")):
                d = Decision(event=OpType.ADD, target=None, text=fact.text,
                             reason=(f"update_integrity: UPDATE would overwrite slot '{old_slot}' with "
                                     f"'{meta.get('attribute')}'; kept both (llm: {d.reason})")[:400])
                target, conflict = None, False
        if self.cfg.get("canonical_write") and d.event in (OpType.ADD, OpType.UPDATE) and merged is None:
            d = d.model_copy(update={"text": fact.text})
        try:
            if d.event == OpType.ADD:
                rec = self.store.add(user_id, d.text.strip(), event_time=fact.event_time, excerpt=excerpt,
                                     created_at=ts, **{"session_id": prov["session_id"], "turn_idx": prov["turn_idx"]})
                self.index.upsert(rec.id, user_id, self.embedder.embed_documents([rec.text])[0])
                if self.on_write:
                    self.on_write(user_id, rec, fact, meta)
                self.store.log(user_id, "ADD", rec.id, new_text=rec.text, fact_text=fact.text, reason=d.reason,
                               decided_by="llm", commit=False, **prov)
                res = OpRecord("ADD", "llm", fact.text, fact.kind, rec.id, None, rec.text, False, d.reason, errors)
            elif d.event == OpType.UPDATE:
                new = self.store.supersede(target.rec, d.text.strip(), event_time=fact.event_time, excerpt=excerpt,
                                           created_at=ts, **{"session_id": prov["session_id"],
                                                             "turn_idx": prov["turn_idx"]})
                self.index.upsert(new.id, user_id, self.embedder.embed_documents([new.text])[0])
                self.index.remove(target.rec.id)
                if self.on_write:
                    self.on_write(user_id, new, fact, meta)
                self.store.log(user_id, "UPDATE", new.id, old_text=target.rec.text, new_text=new.text,
                               fact_text=fact.text, reason=d.reason, conflict=conflict, decided_by="llm",
                               detail={"superseded_id": target.rec.id}, commit=False, **prov)
                res = OpRecord("UPDATE", "llm", fact.text, fact.kind, new.id, target.rec.text, new.text, conflict,
                               d.reason, errors)
            elif d.event == OpType.DELETE:
                purge = self.cfg.get("delete_mode") == "purge"
                self.store.delete(target.rec, reason=f"{fact.kind}: {d.reason}"[:400], purge=purge, ts=ts)
                self.index.remove(target.rec.id)
                if self.on_delete:
                    self.on_delete(user_id, target.rec, fact, meta)
                if self.cfg.get("update_integrity") and fact.kind == "forget_request":
                    # P2-E: other active memories naming the forgotten entity are deleted too (same transaction)
                    import re as _re
                    names = set(_re.findall(r"\b[A-Z][a-z]{2,}\b", target.rec.text)) - {"User", "The", "Dr"}
                    for other in self.store.list(user_id, "active"):
                        if other.id != target.rec.id and any(n in other.text for n in names):
                            self.store.delete(other, reason=f"forget cascade from {target.rec.id}", purge=purge, ts=ts)
                            self.index.remove(other.id)
                            if self.on_delete:
                                self.on_delete(user_id, other, fact, meta)
                            self.store.log(user_id, "DELETE", other.id, old_text=other.text, fact_text=fact.text,
                                           reason=f"forget cascade from {target.rec.id}", decided_by="cascade",
                                           commit=False, **prov)
                self.store.log(user_id, "DELETE", target.rec.id, old_text="[purged]" if purge else target.rec.text,
                               fact_text=fact.text, reason=d.reason, conflict=conflict, decided_by="llm",
                               detail={"explicit": fact.kind == "forget_request", "purge": purge}, commit=False, **prov)
                res = OpRecord("DELETE", "llm", fact.text, fact.kind, target.rec.id, target.rec.text, None, conflict,
                               d.reason, errors)
            else:
                self.store.log(user_id, "NOOP", target.rec.id if target else None, fact_text=fact.text,
                               reason=d.reason, decided_by="llm", commit=False, **prov)
                res = OpRecord("NOOP", "llm", fact.text, fact.kind, target.rec.id if target else None,
                               reason=d.reason, errors=errors)
            self.store.commit()
            return res
        except Exception as e:  # keep SQLite and LanceDB consistent: roll back and re-sync index
            self.store.rollback()
            self.reconcile(user_id)
            self.store.log(user_id, "NOOP", fact_text=fact.text, reason=f"apply failed: {e!r}"[:400],
                           decided_by="fallback", **prov)
            return OpRecord("NOOP", "fallback", fact.text, fact.kind, errors=errors + [f"apply_error: {e!r}"])

    def reconcile(self, user_id: str):
        """Make the vector index contain exactly the active SQLite memories of the user."""
        active = {r.id: r for r in self.store.list(user_id, "active")}
        indexed = self.index.ids(user_id)
        for mid in indexed - active.keys():
            self.index.remove(mid)
        missing = [active[m] for m in active.keys() - indexed]
        if missing:
            for rec, v in zip(missing, self.embedder.embed_documents([r.text for r in missing])):
                self.index.upsert(rec.id, user_id, v)

    # ------------------------------------------------------------------ explicit API deletion
    def forget(self, user_id: str, memory_id: str, reason: str = "explicit API delete") -> bool:
        rec = self.store.get(memory_id)
        if rec is None or rec.user_id != user_id or rec.status != "active":
            return False
        purge = self.cfg.get("delete_mode") == "purge"
        self.store.delete(rec, reason, purge=purge)
        self.index.remove(rec.id)
        self.store.log(user_id, "DELETE", rec.id, old_text="[purged]" if purge else rec.text, reason=reason,
                       decided_by="api", detail={"explicit": True, "purge": purge}, commit=False)
        self.store.commit()
        return True

    # ------------------------------------------------------------------ context + answering
    def build_context(self, user_id: str, query: str, k: int | None = None,
                      budget: int | None = None) -> tuple[str, list[Candidate]]:
        k = k or self.cfg["context_top_k"]
        budget = budget or self.cfg["context_token_budget"]
        used, lines, kept = 0, [], []
        for c in self.search(user_id, query, k):
            line = (f"[{len(lines)}] {c.rec.text} (recorded {c.rec.created_at[:10]}"
                    f"{'; event date ' + c.rec.event_time if c.rec.event_time else ''})")
            n = self.count_tokens(line)
            if used + n > budget:
                break
            used += n
            lines.append(line)
            kept.append(c)
        return ("\n".join(lines) if lines else "(no relevant memories)"), kept

    def answer(self, user_id: str, question: str, today: str | None = None) -> dict:
        ctx, kept = self.build_context(user_id, question)
        msgs = [{"role": "system", "content": ANSWER_SYSTEM},
                {"role": "user", "content": f"Today's date: {today or 'unknown'}\n\nMemories:\n{ctx}\n\n"
                                            f"Question: {question}"}]
        out = call_structured(self.llm, msgs, Answer, retries=self.cfg["llm_retries"])
        ans = out.value.answer if out.ok else "I don't know."
        return {"answer": ans, "ok": out.ok, "errors": out.errors, "context": ctx,
                "context_tokens": self.count_tokens(ctx), "retrieved": [(c.rec.id, c.rec.text, round(c.score, 4))
                                                                         for c in kept]}


def op_to_dict(op: OpRecord) -> dict:
    return asdict(op)


__all__ = ["MemoryManager", "OpRecord", "op_to_dict", "LLMError"]
