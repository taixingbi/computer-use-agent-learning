"""Cache-aware memory organization: baseline prompt-layout policies for P3 (B0-B4). No controller, no learning.

Motivation (P2-C): on LM Studio/MLX, TTFT is roughly a + b * (prompt tokens after the first token that differs
from the previous request). A memory block re-ranked per turn breaks the prefix at its first changed item; a
stable block keeps it. Prefix reuse is INFERRED from timing; there is no cache-hit telemetry.

Hard rule shared by all policies (enforced by check_invariants, never traded for latency):
  only ACTIVE memories may enter a prompt - never superseded, deleted or forgotten versions - and raw evidence
  from deleted / forgotten source turns may not enter either. A stable layout must therefore rebuild the memory
  block whenever the store changes; it may not keep an outdated item to protect the prefix.

Prompt order for every policy:  [system + memory block] [conversation history] [evidence suffix] [question]
Policies differ only in which memories / evidence they include and in what order.

  B0 relevance   : top-k active memories by retrieval score for the current query, re-ranked every turn.
  B1 stable      : all active memories in fixed order (lineage first-seen time); an UPDATE replaces the item in
                   place, a DELETE removes it. Over budget -> oldest lineages dropped (prefix break at item 0).
  B2 append-only : active memories in order of their current version's write time; an UPDATE removes the old
                   version and appends the new one at the end; a DELETE removes the item. Same budget rule.
  B3 stable+evid : B1 memory block (stable prefix) + per-query top-k RAW evidence in the suffix after the
                   conversation, so the dynamic part never precedes the conversation.
  B4 hybrid      : B0 structured top-k; if the reader abstains, a second request with top-k raw evidence
                   (the P2-A M5 / P2-B struct_fb design). Two prompts per turn at most.
  Proposed       : adaptive cache-aware selection - NOT implemented in P2 (see AdaptiveCacheAware).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class MemItem:
    id: str
    lineage_id: str
    text: str
    created_at: str          # write time of this version
    status: str = "active"   # active | superseded | deleted
    lineage_first_seen: str | None = None


@dataclass(frozen=True)
class Evidence:
    raw_turn_id: str
    text: str
    score: float = 0.0


@dataclass
class TurnInput:
    turn: int
    question: str
    memories: list[MemItem]                       # current store snapshot (any status)
    scores: dict[str, float] = field(default_factory=dict)   # memory id -> relevance for the question
    evidence: list[Evidence] = field(default_factory=list)   # ranked raw-evidence hits for the question
    history: list[dict] = field(default_factory=list)         # prior conversation messages
    forbidden_raw_turns: frozenset[str] = frozenset()         # deleted / forgotten source turns


@dataclass
class PromptPlan:
    policy: str
    memory_ids: list[str]
    memory_block: str
    evidence_ids: list[str]
    evidence_block: str
    messages: list[dict]
    fallback: "PromptPlan | None" = None


SYSTEM = "You are a personal assistant. Long-term memories about the user:\n"


def _active(mems):
    return [m for m in mems if m.status == "active"]


def _ntok(s, count):
    return count(s) if count else max(1, len(s) // 4)


def _fit(items, budget, count, from_front=True):
    """Keep items within a token budget. Stable policies drop from the FRONT (oldest) so the remainder keeps its
    order; relevance policies drop from the back (lowest score)."""
    out, used = [], 0
    seq = list(reversed(items)) if from_front else list(items)
    for m in seq:
        t = _ntok(m.text, count) + 2
        if used + t > budget:
            break
        out.append(m); used += t
    return list(reversed(out)) if from_front else out


def _messages(memory_block, history, evidence_block, question):
    user = (f"Relevant past evidence:\n{evidence_block}\n\n" if evidence_block else "") + f"Question: {question}"
    return [{"role": "system", "content": SYSTEM + (memory_block or "(none)")}, *history,
            {"role": "user", "content": user}]


def _plan(name, mems, ev, inp):
    mb = "\n".join(f"- {m.text}" for m in mems)
    eb = "\n".join(f"- {e.text}" for e in ev)
    return PromptPlan(name, [m.id for m in mems], mb, [e.raw_turn_id for e in ev], eb,
                      _messages(mb, inp.history, eb, inp.question))


class Policy:
    name = "base"

    def __init__(self, k: int = 8, memory_budget: int = 1024, evidence_k: int = 4, token_counter=None):
        self.k, self.budget, self.evidence_k, self.count = k, memory_budget, evidence_k, token_counter

    def build(self, inp: TurnInput) -> PromptPlan:
        raise NotImplementedError

    def _evidence(self, inp):
        return [e for e in inp.evidence if e.raw_turn_id not in inp.forbidden_raw_turns][: self.evidence_k]


class B0Relevance(Policy):
    name = "B0_relevance"

    def build(self, inp):
        act = sorted(_active(inp.memories), key=lambda m: (-inp.scores.get(m.id, 0.0), m.id))[: self.k]
        return _plan(self.name, _fit(act, self.budget, self.count, from_front=False), [], inp)


class B1Stable(Policy):
    name = "B1_stable"

    def build(self, inp):
        act = sorted(_active(inp.memories), key=lambda m: (m.lineage_first_seen or m.created_at, m.lineage_id))
        return _plan(self.name, _fit(act, self.budget, self.count), [], inp)


class B2AppendOnly(Policy):
    name = "B2_append_only"

    def build(self, inp):
        act = sorted(_active(inp.memories), key=lambda m: (m.created_at, m.id))
        return _plan(self.name, _fit(act, self.budget, self.count), [], inp)


class B3StableEvidence(B1Stable):
    name = "B3_stable_prefix_evidence_suffix"

    def build(self, inp):
        base = super().build(inp)
        mems = [m for m in inp.memories if m.id in set(base.memory_ids)]
        mems.sort(key=lambda m: base.memory_ids.index(m.id))
        return _plan(self.name, mems, self._evidence(inp), inp)


class B4Hybrid(Policy):
    name = "B4_hybrid_fallback"

    def build(self, inp):
        primary = B0Relevance(self.k, self.budget, self.evidence_k, self.count).build(inp)
        primary.policy = self.name
        primary.fallback = _plan(self.name + "_fallback", [], self._evidence(inp), inp)
        return primary


class AdaptiveCacheAware(Policy):
    """Proposed P3 policy (placeholder). Intended inputs: candidate layouts from B0-B4, the device-calibrated
    cost model (runtime.cost_model: predicted TTFT from uncached tokens, drift, pressure) and relevance scores;
    choose per turn the layout maximizing expected answer quality subject to a latency budget, under the same
    invariants. Deliberately not implemented before the P2-D/E/F gates."""
    name = "adaptive_cache_aware"

    def build(self, inp):
        raise NotImplementedError("P3: implement only after the P2-F gate")


POLICIES = {p.name: p for p in (B0Relevance, B1Stable, B2AppendOnly, B3StableEvidence, B4Hybrid)}


# ---------------- invariants and metrics ----------------
class InvariantViolation(AssertionError):
    pass


def check_invariants(plan: PromptPlan, inp: TurnInput) -> None:
    """Raise if a prompt contains a non-active memory, forbidden raw evidence, or text of a deleted memory."""
    status = {m.id: m.status for m in inp.memories}
    for p in (plan, plan.fallback):
        if p is None:
            continue
        bad = [i for i in p.memory_ids if status.get(i) != "active"]
        if bad:
            raise InvariantViolation(f"{p.policy}: non-active memories in prompt: {bad}")
        badev = [i for i in p.evidence_ids if i in inp.forbidden_raw_turns]
        if badev:
            raise InvariantViolation(f"{p.policy}: forbidden raw evidence in prompt: {badev}")
        blob = "\n".join(m["content"] for m in p.messages if m["role"] == "system") + p.evidence_block
        active_texts = {m.text for m in inp.memories if m.status == "active"}
        for m in inp.memories:
            if m.status == "deleted" and m.text not in active_texts and m.text in blob:
                raise InvariantViolation(f"{p.policy}: deleted memory text present: {m.id}")


def lcp(a, b) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def session_metrics(plans: list[PromptPlan], render_ids) -> dict:
    """render_ids(messages) -> token ids of the rendered chat template (exact for the served model).
    Returns per-turn and session aggregates: context tokens, common-prefix tokens/ratio with the previous
    request (timing-inferred reuse needs a runtime; this is the *opportunity*), memory-block changes."""
    prev, prev_block, turns = None, None, []
    for p in plans:
        ids = render_ids(p.messages)
        c = lcp(ids, prev) if prev is not None else 0
        turns.append({"policy": p.policy, "prompt_tokens": len(ids), "common_prefix": c,
                      "common_prefix_ratio": c / len(ids) if ids else 0.0,
                      "uncached_tokens": len(ids) - c, "memory_block_changed": prev_block is not None
                      and p.memory_block != prev_block, "n_memories": len(p.memory_ids),
                      "n_evidence": len(p.evidence_ids), "has_fallback": p.fallback is not None})
        prev, prev_block = ids, p.memory_block
    n = len(turns)
    later = turns[1:]
    return {"turns": turns, "n_turns": n,
            "context_tokens_total": sum(t["prompt_tokens"] for t in turns),
            "uncached_tokens_total": sum(t["uncached_tokens"] for t in turns),
            "common_prefix_ratio_mean_turns1plus": (sum(t["common_prefix_ratio"] for t in later) / len(later))
            if later else None,
            "memory_update_frequency": (sum(t["memory_block_changed"] for t in later) / len(later)) if later else None}
