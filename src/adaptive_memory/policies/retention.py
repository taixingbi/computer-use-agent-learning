"""P3-L3: working-context RETENTION policies under a fixed block budget (application level).

Application-level retention (this module) decides which current memory facts stay in the persistent memory block at
the front of the prompt. Runtime KV-cache retention is a separate thing that the application does not control: the
runtime reuses the longest cached token prefix it still holds. A policy can only make reuse POSSIBLE by keeping the
block's text stable; measured reuse comes from the server log.

Prompt layout for every policy:  instructions | resident block | retrieved suffix (top-K not resident) | date | question

Policies
  retrieve   diagnostic: no block, suffix = top-K every turn.
  stable     P3-C `stable`: append the turn's top-K that are not resident to the block; when the block exceeds the
             budget, reset it to the turn's top-K. No separate suffix.
  hybrid     P3-C `hybrid`: block = most recently recorded facts that fit the budget, fixed for the session; suffix.
  recency    starts like hybrid; every `period` turns promotes facts retrieved in the last `period` turns and evicts
             the least recently used (last retrieval, else recording time) until the budget holds.
  frequency  starts like hybrid; every `period` turns promotes facts retrieved >= `min_hits` times and evicts the
             least frequently retrieved (ties: least recent).
  cost_aware starts like hybrid; every turn compares "no change" with candidate maintenance plans by predicted cost
             now + horizon x predicted steady-state cost per turn, using the calibrated TTFT model (P3-C) with the
             divergence point as cached prefix. Inputs: retrieval hits so far (exponentially weighted usage), the
             current query's top-K (relevance), token lengths, the budget, the block's positions (reconstruction
             cost), and the session length so far (horizon). Retrieval runs every turn under every policy, so its cost
             is identical across plans and is reported, not optimised.

Lifecycle (all policies): resident lines of updated facts are replaced in place (patch); deleted facts are removed
(forced, overriding any retention objective); only current, non-deleted facts are ever resident or retrieved.
No policy sees future requests or gold answers.
"""
from __future__ import annotations

from dataclasses import dataclass, field

POLICIES = ["retrieve", "stable", "hybrid", "recency", "frequency", "cost_aware"]
DEFAULTS = {"budget": 4000, "k": 10, "period": 4, "min_hits": 2, "ema": 0.7, "h_min": 4, "h_max": 16,
            "max_promote": 10, "overhead_tokens": 200}


@dataclass
class RState:
    policy: str
    block: list[str]                      # lineage ids, in order
    t: int = 0
    hits: dict = field(default_factory=dict)       # lineage -> count of turns in top-K
    last: dict = field(default_factory=dict)       # lineage -> last turn in top-K (or -recording rank)
    use: dict = field(default_factory=dict)        # lineage -> exp. weighted usage
    log: dict = field(default_factory=lambda: {"maintenance": 0, "promoted": 0, "evicted": 0, "resets": 0,
                                               "patched": 0, "forced_removals": 0})


class Retention:
    def __init__(self, policy, store, uid, ntok, ttft=None, cfg=None):
        assert policy in POLICIES, policy
        self.p, self.store, self.uid, self.ntok, self.ttft = policy, store, uid, ntok, ttft
        self.cfg = {**DEFAULTS, **(cfg or {})}
        self._tok = {}
        cur = self.current()
        if policy in ("retrieve", "stable"):
            block = []
        else:                                   # most recently recorded facts that fit, in chronological order
            order = sorted(cur.values(), key=lambda f: (f.recorded_at, f.valid_from, f.id), reverse=True)
            block, n = [], 0
            for f in order:
                if n + self.tok(f) > self.cfg["budget"]:
                    break
                block.append(f.lineage_id)
                n += self.tok(f)
            block.reverse()
        self.s = RState(policy, block)
        for rank, f in enumerate(sorted(cur.values(), key=lambda f: (f.recorded_at, f.id))):
            self.s.last[f.lineage_id] = -len(cur) + rank      # recording order as initial recency

    # ------------------------------------------------------------------ helpers
    def current(self):
        return {f.lineage_id: f for f in self.store.current(self.uid)}

    def tok(self, f):
        if f.id not in self._tok:
            self._tok[f.id] = self.ntok(line(f))
        return self._tok[f.id]

    def btok(self, block, cur):
        return sum(self.tok(cur[l]) for l in block if l in cur)

    def sync(self, cur):
        """Lifecycle: drop deleted lineages (forced); updated lineages keep their position (line text changes)."""
        keep = [l for l in self.s.block if l in cur]
        self.s.log["forced_removals"] += len(self.s.block) - len(keep)
        self.s.block = keep

    # ------------------------------------------------------------------ main step
    def step(self, ranked: list[str], prev_lines: list[str] | None = None) -> dict:
        """ranked: lineage ids of the current query's top-K (current, non-deleted facts), best first.
        prev_lines: rendered block lines of the previous request (for the divergence point)."""
        c, s = self.cfg, self.s
        s.t += 1
        cur = self.current()
        self.sync(cur)
        topk = [l for l in ranked if l in cur][:c["k"]]
        for l in list(s.use):
            s.use[l] *= c["ema"]
        for l in topk:
            s.hits[l] = s.hits.get(l, 0) + 1
            s.last[l] = s.t
            s.use[l] = s.use.get(l, 0.0) + (1 - c["ema"])
        info = {"maintenance": False, "promoted": 0, "evicted": 0, "reset": False}
        p = self.p
        if p == "stable":
            add = [l for l in topk if l not in s.block]
            s.block = s.block + add
            if self.btok(s.block, cur) > c["budget"]:
                s.block, info["reset"] = list(topk), True
                s.log["resets"] += 1
        elif p in ("recency", "frequency") and s.t % c["period"] == 0:
            if p == "recency":
                cand = [l for l, tl in s.last.items() if tl > s.t - c["period"] and l in cur and l not in s.block]
                cand.sort(key=lambda l: -s.last[l])
                victim_key = lambda l: s.last.get(l, -10**9)               # noqa: E731
            else:
                cand = [l for l, h in s.hits.items() if h >= c["min_hits"] and l in cur and l not in s.block]
                cand.sort(key=lambda l: (-s.hits[l], -s.last[l]))
                victim_key = lambda l: (s.hits.get(l, 0), s.last.get(l, -10**9))  # noqa: E731
            self._maintain(cand, victim_key, cur, info)
        elif p == "cost_aware":
            self._cost_aware(topk, cur, info)
        if info["maintenance"]:
            s.log["maintenance"] += 1
        suffix = [] if p == "stable" else [l for l in topk if l not in s.block]
        return {"block": [cur[l] for l in s.block], "suffix": [cur[l] for l in suffix], **info}

    def _maintain(self, cand, victim_key, cur, info):
        s, c = self.s, self.cfg
        cand = cand[:c["max_promote"]]
        if not cand:
            return
        block = s.block + cand
        protect = set(cand)
        while self.btok(block, cur) > c["budget"]:
            victims = sorted([l for l in block if l not in protect], key=victim_key)
            if not victims:
                break
            block.remove(victims[0])
            info["evicted"] += 1
        info.update(maintenance=True, promoted=len(cand))
        s.log["promoted"] += len(cand)
        s.log["evicted"] += info["evicted"]
        s.block = block

    # ------------------------------------------------------------------ cost-aware
    def _cost(self, block, cur, prefix_keep):
        """(now, steady): predicted TTFT this turn with cached prefix = overhead + tokens of the first `prefix_keep`
        block entries, and steady-state TTFT per future turn (block cached, expected suffix uncached)."""
        c, s = self.cfg, self.s
        I = c["overhead_tokens"]
        R = self.btok(block, cur)
        bset = set(block)
        exp_suffix = sum(min(1.0, s.use.get(l, 0.0)) * self.tok(f)     # use = EMA of hit indicator ~ P(in top-K)
                         for l, f in cur.items() if l not in bset and s.use.get(l, 0.0) > 0)
        now_suffix = sum(self.tok(cur[l]) for l in self._topk if l not in bset)
        keep = I + self.btok(block[:prefix_keep], cur)
        now = self.ttft(I + R + now_suffix + 30, keep)
        steady = self.ttft(I + R + exp_suffix + 30, I + R)
        return now, steady

    def _cost_aware(self, topk, cur, info):
        s, c = self.s, self.cfg
        self._topk = topk
        H = max(c["h_min"], min(c["h_max"], s.t))
        base_now, base_steady = self._cost(s.block, cur, len(s.block))
        best = (base_now + H * base_steady, None)
        cand = sorted([l for l in cur if l not in s.block and s.use.get(l, 0) > 0], key=lambda l: -s.use[l])[:c["max_promote"]]
        value = lambda l: s.use.get(l, 0.0) / max(1, self.tok(cur[l]))       # noqa: E731
        for m in range(1, len(cand) + 1):
            prom = cand[:m]
            for order in ("value", "tail"):
                block = list(s.block)
                evicted = []
                while self.btok(block + prom, cur) > c["budget"]:
                    pool = sorted(block, key=value)
                    if order == "tail":   # among the lowest-value half, evict the one nearest the end (cheaper rebuild)
                        half = pool[:max(1, len(pool) // 2)]
                        pool = sorted(half, key=lambda l: -block.index(l))
                    if not pool:
                        break
                    evicted.append(pool[0])
                    block.remove(pool[0])
                if self.btok(block + prom, cur) > c["budget"]:
                    continue
                first_change = min([s.block.index(l) for l in evicted], default=len(s.block))
                now, steady = self._cost(block + prom, cur, first_change)
                tot = now + H * steady
                if tot < best[0] - 1e-9:
                    best = (tot, (block + prom, len(prom), len(evicted)))
        if best[1] is not None:
            s.block, np_, ne = best[1]
            info.update(maintenance=True, promoted=np_, evicted=ne)
            s.log["promoted"] += np_
            s.log["evicted"] += ne
        info["pred_total_s"] = best[0]


def line(f) -> str:
    return f"- [from {f.valid_from[:10]}] {f.text}"
