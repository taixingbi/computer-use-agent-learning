"""P3-C: cache-aware adaptive context selection (deterministic; no learning, no RL).

A *persona* is one person's long-term memory: structured memories plus raw conversation rounds (each an `Item`).
For every turn a strategy builds the prompt from four sections, always in this order:

    instructions | memories | stable excerpts | conversation so far | query excerpts | current date | question

The order keeps everything that can be reused across turns (instructions, memories, a stable excerpt block, the
growing conversation) in front of the parts that change with the query, so the engine's prefix cache can reuse it.

Fixed strategies
  topk     query excerpts = top-k raw rounds for the query (chronological within the block); no memories
  full     memories + stable = all raw rounds, chronological; if over the prompt cap, the most recent rounds that fit
           (chosen once per session, so the prefix is fixed)
  compact  memories only
  hybrid   memories + query excerpts = top-r raw rounds
  stable   memories + stable = an append-only session working set: each turn appends the query's top-r rounds that
           are not in it yet; if the prompt would exceed the cap, the working set restarts from the query's top-r
Adaptive (`AdaptiveController`)
  candidates {topk, hybrid, extend (= stable's append), reset (working set restarted from the top-r), full}; keep
  those that satisfy the evidence requirement (the query's top-r raw rounds are in the prompt) and the fixed
  resource limits; choose the lowest predicted cost = predicted TTFT (cache-state estimator + corrected cost model)
  + predicted retrieval overhead; ties (within `tie_eps` relative) go to the candidate with more evidence tokens.

Online inputs only: the query text and its retrieval scores, the persona's memory, the session's own previous
questions and answers, and the controller's own request history (for the cache-state estimate). Items carry no
gold labels; ground-truth answers and future requests are never visible to any strategy.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

INSTR = ("You are a personal assistant with memory of past conversations with the user. Answer the question using "
         "only the context provided. Be concise. If the context does not contain the information needed, reply "
         "exactly: I don't know.\n\n")
STRATEGIES = ("topk", "full", "compact", "hybrid", "stable", "adaptive")


@dataclass(frozen=True)
class Item:
    id: str            # "r:<user>|<round>" or "m:<memory id>"
    kind: str          # "raw" | "mem"
    owner: str         # LongMemEval user id the item came from (persona member)
    date: str          # "YYYY/MM/DD"
    text: str          # rendered line, already truncated
    order: tuple       # chronological sort key


@dataclass
class Limits:
    max_prompt_tokens: int
    transient_intercept_mb: float
    transient_slope_mb_per_1k: float
    floor_available_mb: float
    safety_factor: float

    def transient_mb(self, prompt_tokens: int) -> float:
        return self.transient_intercept_mb + self.transient_slope_mb_per_1k * prompt_tokens / 1000

    def fits(self, prompt_tokens: int, available_mb: float | None) -> bool:
        if prompt_tokens > self.max_prompt_tokens:
            return False
        if available_mb is None:
            return True
        return available_mb - self.safety_factor * self.transient_mb(prompt_tokens) >= self.floor_available_mb


@dataclass
class Context:
    strategy: str
    mem: list
    stable: list
    query: list
    variant: str = ""

    def raw_ids(self) -> set:
        return {i.id for i in self.stable + self.query if i.kind == "raw"}


def render_parts(ctx: Context, history: list[tuple[str, str]], date: str, question: str) -> tuple[str, str, str]:
    """(through the stable block, + conversation, + query excerpts/date/question); concatenated = the prompt."""
    chron = lambda xs: sorted(xs, key=lambda i: i.order)
    mem = "\n".join(i.text for i in chron(ctx.mem)) or "(none)"
    stable = "\n\n".join(i.text for i in ctx.stable) or "(none)"          # stable keeps its own (append) order
    hist = "\n".join(f"User: {q}\nAssistant: {a}" for q, a in history) or "(none)"
    query = "\n\n".join(i.text for i in chron(ctx.query)) or "(none)"
    a = INSTR + f"Memories about the user:\n{mem}\n\nExcerpts from past conversations:\n{stable}\n\n"
    b = f"Conversation so far:\n{hist}\n\n"
    c = f"Additional excerpts for this question:\n{query}\n\nCurrent date: {date}\nQuestion: {question}"
    return a, b, c


def render(ctx: Context, history: list[tuple[str, str]], date: str, question: str) -> str:
    return "".join(render_parts(ctx, history, date, question))


@dataclass
class Turn:
    """Online view of a turn: the question, its date and the persona's retrieval ranking for it."""
    question: str
    date: str
    ranked_raw: list          # [Item] by retrieval score, descending (at least max(k, r) items)


@dataclass
class SessionState:
    history: list = field(default_factory=list)          # [(question, answer)] of this persona's session
    working: list = field(default_factory=list)          # stable working set (append order)
    full_block: list | None = None                       # fixed full-chronological block, chosen at session start
    seen: set = field(default_factory=set)               # raw ids in the top-r of any earlier turn (online)
    n_turns: int = 0
    n_reuse: int = 0                                     # earlier turns whose top-r was entirely already seen

    def reuse_rate(self, prior: float = 0.5) -> float:
        return (self.n_reuse + prior) / (self.n_turns + 1)


class Builder:
    """Builds the candidate contexts of every strategy. `n_tokens(content) -> int` renders and counts."""

    def __init__(self, mems: list, raws: list, n_tokens: Callable[[str], int], limits: Limits, k: int = 10, r: int = 5,
                 history_reserve: int = 1600):
        self.mems, self.raws = mems, sorted(raws, key=lambda i: i.order)
        self.n_tokens, self.L, self.k, self.r, self.reserve = n_tokens, limits, k, r, history_reserve

    def size(self, ctx: Context, st: SessionState, turn: Turn) -> int:
        return self.n_tokens(render(ctx, st.history, turn.date, turn.question))

    def full_block(self, st: SessionState) -> list:
        """Most recent raw rounds (chronological) that fit with memories, a history reserve and a long question."""
        if st.full_block is None:
            probe = Turn("x" * 400, "2000/01/01 (Sat) 00:00", [])
            base = self.size(Context("full", self.mems, [], []), SessionState(), probe) + self.reserve
            room, chosen = self.L.max_prompt_tokens - base, []
            for it in reversed(self.raws):
                t = self.n_tokens(it.text) + 2
                if t > room:
                    break
                chosen.append(it)
                room -= t
            st.full_block = list(reversed(chosen))
        return st.full_block

    def candidates(self, st: SessionState, turn: Turn) -> dict[str, Context]:
        top_k, top_r = turn.ranked_raw[: self.k], turn.ranked_raw[: self.r]
        have = {i.id for i in st.working}
        new = [i for i in top_r if i.id not in have]
        return {
            "topk": Context("topk", [], [], top_k),
            "compact": Context("compact", self.mems, [], []),
            "hybrid": Context("hybrid", self.mems, [], top_r),
            "extend": Context("stable", self.mems, st.working + new, [], "extend"),
            "reset": Context("stable", self.mems, list(top_r), [], "reset"),
            "full": Context("full", self.mems, self.full_block(st), []),
        }

    def fixed(self, strategy: str, st: SessionState, turn: Turn, available_mb: float | None):
        """Context of a fixed strategy. Returns (context, prompt_tokens, note)."""
        c = self.candidates(st, turn)
        if strategy == "stable":
            ctx = c["extend"]
            n = self.size(ctx, st, turn)
            if not self.L.fits(n, None):
                ctx = c["reset"]
                n = self.size(ctx, st, turn)
            return ctx, n, ctx.variant
        ctx = c[strategy]
        return ctx, self.size(ctx, st, turn), ""


def requirement_met(ctx: Context, turn: Turn, r: int) -> bool:
    return {i.id for i in turn.ranked_raw[:r]} <= ctx.raw_ids()


class AdaptiveController:
    """Chooses the lowest predicted-cost feasible candidate. The estimator is the controller's own replay of the
    requests it has sent (calibrated RecordLRU); `ttft(P, C)` maps (prompt, predicted cached) tokens to TTFT.

    With `lookahead` (added after the dev run: a per-turn minimiser never builds a reusable working set, because
    building it costs slightly more on the turn it is built), the objective is this turn's predicted TTFT plus the
    expected TTFT of the next turn, under two cases weighted by the session's observed reuse rate rho (share of
    earlier turns whose top-r evidence had all been retrieved before; prior 0.5):
      reuse : the next question needs evidence already seen. Stable-block candidates (extend/reset/full) then send
              only the new conversation turn and the question uncached; topk/hybrid re-send their query excerpts.
      new   : the next question needs new evidence. extend/reset append it before the conversation (the
              conversation is recomputed); full keeps its fixed block; topk/hybrid send new query excerpts.
    Next-turn sizes use this turn's sizes: a question+answer pair of `qa_tokens` (session mean so far, default 150)
    and new evidence equal to this turn's top-r tokens. Horizon 1, no discount.
    """

    def __init__(self, builder: Builder, estimator, ttft: Callable[[int, int], float], keys: Callable[[str], tuple],
                 overhead_s: dict | None = None, tie_eps: float = 0.0, lookahead: bool = False):
        self.b, self.est, self.ttft, self.keys = builder, estimator, ttft, keys
        self.overhead = overhead_s or {}
        self.eps = tie_eps
        self.lookahead = lookahead

    def _next_cost(self, name, ctx, P, st, turn, rho):
        a, b_, _ = render_parts(ctx, st.history, turn.date, turn.question)
        n = self.b.n_tokens
        c_stab, c_hist = n(a), n(a + b_)
        qa = (sum(n(f"User: {q}\nAssistant: {x}") for q, x in st.history) / len(st.history)) if st.history else 150
        ev = sum(n(i.text) for i in turn.ranked_raw[: self.b.r])
        if name in ("extend", "reset"):
            reuse, new = self.ttft(P + qa, c_hist), self.ttft(P + qa + ev, c_stab)
        elif name == "full":
            reuse = new = self.ttft(P + qa, c_hist)
        else:                                   # topk / hybrid: query excerpts after the conversation
            reuse = new = self.ttft(P + qa, c_hist)
        return rho * reuse + (1 - rho) * new

    def choose(self, st: SessionState, turn: Turn, available_mb: float | None):
        cands = self.b.candidates(st, turn)
        rho = st.reuse_rate()
        scored = []
        for name in ("topk", "hybrid", "extend", "reset", "full"):
            ctx = cands[name]
            if not requirement_met(ctx, turn, self.b.r):
                scored.append({"cand": name, "feasible": False, "why": "evidence"})
                continue
            content = render(ctx, st.history, turn.date, turn.question)
            P, ks = self.keys(content)          # rendered prompt tokens and its prefix-chained chunk keys
            if not self.b.L.fits(P, available_mb):
                scored.append({"cand": name, "feasible": False, "why": "resource", "P": P})
                continue
            C = self.est.predict_keys(ks)
            now = self.ttft(P, C) + self.overhead.get(ctx.strategy, 0.0)
            nxt = self._next_cost(name, ctx, P, st, turn, rho) if self.lookahead else 0.0
            ev = sum(self.b.n_tokens(i.text) for i in ctx.stable + ctx.query)
            scored.append({"cand": name, "feasible": True, "P": P, "C_pred": C, "cost": now, "next_cost": nxt,
                           "objective": now + nxt, "ev_tokens": ev, "rho": rho})
        feas = [s for s in scored if s["feasible"]]
        if not feas:
            return None, None, scored
        best = min(s["objective"] for s in feas)
        near = [s for s in feas if s["objective"] <= best * (1 + self.eps)]
        pick = max(near, key=lambda s: (s["ev_tokens"], -s["objective"]))
        return cands[pick["cand"]], pick, scored


def commit(st: SessionState, ctx: Context, question: str, answer: str, turn: Turn | None = None, r: int = 5) -> None:
    """Update the session after the request: the working set becomes the sent stable block; history appends;
    reuse statistics (online: from the turn's own retrieval ranking) update."""
    if ctx.strategy == "stable":
        st.working = list(ctx.stable)
    st.history.append((question, answer))
    if turn is not None:
        top = {i.id for i in turn.ranked_raw[:r]}
        if top:
            st.n_reuse += int(top <= st.seen)
            st.n_turns += 1
            st.seen |= top


def integrity_violations(ctx: Context, members: set, turn_date: str) -> list[str]:
    """Items from outside the persona, or dated after the current turn (memory from the future)."""
    out = []
    for i in ctx.mem + ctx.stable + ctx.query:
        if i.owner not in members:
            out.append(f"foreign:{i.id}")
        if i.date > turn_date[:10]:
            out.append(f"future:{i.id}")
    return out
