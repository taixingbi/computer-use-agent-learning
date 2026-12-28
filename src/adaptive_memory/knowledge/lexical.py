"""In-memory BM25 (Okapi; k1=1.2, b=0.75) with incremental add/remove.

Not persisted: rebuilt from the live chunks when the store opens (the rebuild cost is measured, P3-K1). Incremental
add/remove gives the same scores as a full rebuild (unit-tested).
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

TOKEN_RE = re.compile(r"[a-z0-9_]+(?:[.'][a-z0-9_]+)*")   # keeps q4_k_m, 2.5, vy.toml
STOP = frozenset("a an and are as at be by for from has have in is it its of on or that the this to was were will "
                 "with what which who how when where does do did i my you your".split())


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if t not in STOP]


class BM25:
    def __init__(self, k1: float = 1.2, b: float = 0.75):
        self.k1, self.b = k1, b
        self.post: dict[str, dict[str, int]] = defaultdict(dict)   # term -> {chunk_id: tf}
        self.dl: dict[str, int] = {}
        self.total = 0

    def __len__(self):
        return len(self.dl)

    def add(self, cid: str, text: str):
        if cid in self.dl:
            self.remove(cid)
        tf = Counter(tokenize(text))
        for t, n in tf.items():
            self.post[t][cid] = n
        self.dl[cid] = sum(tf.values())
        self.total += self.dl[cid]

    def remove(self, cid: str, text: str | None = None):
        if cid not in self.dl:
            return
        terms = set(tokenize(text)) if text is not None else [t for t, p in self.post.items() if cid in p]
        for t in terms:
            p = self.post.get(t)
            if p is not None:
                p.pop(cid, None)
                if not p:
                    del self.post[t]
        self.total -= self.dl.pop(cid)

    def ids(self) -> set[str]:
        return set(self.dl)

    def search(self, query: str, k: int, allowed: set[str] | None = None) -> list[tuple[str, float]]:
        n = len(self.dl)
        if not n:
            return []
        avg = self.total / n
        sc: dict[str, float] = defaultdict(float)
        for t in set(tokenize(query)):
            p = self.post.get(t)
            if not p:
                continue
            idf = math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5))
            for cid, tf in p.items():
                if allowed is not None and cid not in allowed:
                    continue
                sc[cid] += idf * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * self.dl[cid] / avg))
        return sorted(sc.items(), key=lambda x: (-x[1], x[0]))[:k]
