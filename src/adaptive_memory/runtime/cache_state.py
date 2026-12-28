"""Client-side prompt-cache state estimators (P2-G). Deterministic simulation; no learning, no RL.

Two estimators predict how many prompt tokens the server will restore from its prompt cache (`cached`) before a
request is sent, using only the client's own request history:

* PrevRequestEstimator: the P2-F assumption. cached = LCP with the previous request (token level), uncapped.
* ChunkLRUEstimator (proposed): mirrors the mechanism documented from the LM Studio MLX VLM engine source
  (mlx_engine vendored with backend mlx-llm 1.16.0, prompt_cache/cache_store.py, restore_planner.py):
    - the cache stores records per 256-token prompt chunk, keyed by the whole prefix up to the chunk end;
    - a request restores the longest chain of resident chunks, ending at most at prompt_tokens - 1;
    - after a request, the chain is touched in reverse order (suffix chunks older than prefix chunks), so eviction
      trims cached prompts from the end; eviction is LRU under a byte budget, modelled here as a token budget.
  The budget (tokens) is a parameter. Source-derived prior: one full context (max_kv_size, 32768 for the P2 Gemma
  load); the value used for held-out evaluation is chosen on development data only.

Both expose predict(ids) -> cached tokens and observe(ids) to update state after the request is sent. They see
only token ids the client sent; generated tokens are not modelled (all P2-G requests use max_tokens = 1).
"""
from __future__ import annotations

import hashlib
from collections import OrderedDict

CHUNK = 256


def chunk_keys(ids: list[int], n_chunks: int) -> list[bytes]:
    """Prefix-chained chunk keys: key_i identifies ids[: (i + 1) * CHUNK]."""
    keys, h = [], b""
    for i in range(n_chunks):
        seg = ids[i * CHUNK:(i + 1) * CHUNK]
        h = hashlib.blake2b(h + b"|" + ",".join(map(str, seg)).encode(), digest_size=16).digest()
        keys.append(h)
    return keys


def lcp(a: list[int], b: list[int]) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


class PrevRequestEstimator:
    name = "prev_request"

    def __init__(self):
        self.prev: list[int] | None = None

    def predict(self, ids: list[int]) -> int:
        return lcp(ids, self.prev) if self.prev is not None else 0

    def observe(self, ids: list[int]) -> None:
        self.prev = list(ids)


class ChunkLRUEstimator:
    name = "chunk_lru"

    def __init__(self, budget_tokens: int = 32768, chunk: int = CHUNK):
        if chunk != CHUNK:
            raise ValueError("chunk size is fixed by the engine (256)")
        self.budget_chunks = max(0, budget_tokens // CHUNK)
        self.lru: OrderedDict[bytes, None] = OrderedDict()   # oldest first

    @staticmethod
    def _n_chunks(n_tokens: int) -> int:
        return max(0, (n_tokens - 1) // CHUNK)

    def predict(self, ids: list[int]) -> int:
        return self.predict_keys(chunk_keys(ids, self._n_chunks(len(ids))))

    def observe(self, ids: list[int]) -> None:
        self.observe_keys(chunk_keys(ids, self._n_chunks(len(ids))))

    # Key-level interface: keys = prefix-chained chunk keys of the rendered prompt, n = (prompt_tokens - 1) // 256
    def predict_keys(self, keys) -> int:
        n = 0
        for k in keys:
            if k not in self.lru:
                break
            n += 1
        return n * CHUNK

    def observe_keys(self, keys) -> None:
        for k in reversed(list(keys)):          # suffix touched first -> prefix chunks are the newest
            self.lru.pop(k, None)
            self.lru[k] = None
        while len(self.lru) > self.budget_chunks:
            self.lru.popitem(last=False)

    @property
    def resident_tokens(self) -> int:
        return len(self.lru) * CHUNK


class RecordLRUEstimator:
    """Record-level simulation of the engine's disk prompt cache (proposed estimator).

    Mechanism (engine source, mlx_engine prompt_cache/cache_store.py + restore_planner.py, backend mlx-llm 1.16.0):
      * every 256-token chunk has two records: a KV-delta record (global-attention layers) and a rotating-delta
        record (sliding-window layers);
      * restoring a prefix that ends at chunk j needs the KV records of chunks 0..j-1 and the rotating records of the
        chunks overlapping the sliding window before the boundary (window_chunks = window / 256); the planner scans
        downward from the longest eligible boundary (end <= prompt_tokens - 1);
      * a restore touches exactly the records it used (per chunk from the last to the first; rotating before KV);
      * prefill then saves chunks j..n-1 one at a time: write-touch KV then rotating, touch the restore chain ending
        at that chunk, evict least-recently-used records until the byte budget holds.
    Sizes for google/gemma-4-e4b (bf16 KV): 24 cache-owning layers (18 of 42 share KV) = 4 global (2 KV heads x 512)
    + 20 sliding (2 x 256): KV record 4 MiB, rotating record 10 MiB per chunk; budget 1792 MiB (= engine log
    "desired_gib=1.75", i.e. one 32768-token context). No parameter is fitted.
    Not modelled: generated-token snapshots (P2-G requests use max_tokens = 1), image spans, budget changes.
    """
    name = "record_lru"

    def __init__(self, kv_mib: float = 4.0, rot_mib: float = 10.0, budget_mib: float = 1792.0, window_chunks: int = 2):
        self.size = {"kv": kv_mib, "rot": rot_mib}
        self.budget = budget_mib
        self.w = window_chunks
        self.lru: OrderedDict[tuple, float] = OrderedDict()   # (chunk_key, kind) -> MiB, oldest first
        self.total = 0.0

    def _has(self, k, kind):
        return (k, kind) in self.lru

    def _touch(self, k, kind):
        key = (k, kind)
        if key in self.lru:
            self.lru.move_to_end(key)
        else:
            self.lru[key] = self.size[kind]
            self.total += self.size[kind]

    def _chain_records(self, keys, j):
        """Records needed to restore the boundary after chunk j-1, in touch order (suffix first, rotating first)."""
        out = []
        for c in range(j - 1, -1, -1):
            if c >= j - self.w:
                out.append((keys[c], "rot"))
            out.append((keys[c], "kv"))
        return out

    def _restorable(self, keys, j):
        return all(self._has(*r) for r in self._chain_records(keys, j))

    def _evict(self):
        while self.total > self.budget and self.lru:
            _, sz = self.lru.popitem(last=False)
            self.total -= sz

    def predict_keys(self, keys) -> int:
        keys = list(keys)
        for j in range(len(keys), 0, -1):
            if self._restorable(keys, j):
                return j * CHUNK
        return 0

    def observe_keys(self, keys) -> None:
        keys = list(keys)
        j = self.predict_keys(keys) // CHUNK
        for r in self._chain_records(keys, j):          # restore touch
            self._touch(*r)
        for i in range(j, len(keys)):                   # per-chunk save, chain touch, eviction
            self._touch(keys[i], "kv")
            self._touch(keys[i], "rot")
            for r in self._chain_records(keys, i + 1):
                if self._has(*r):
                    self._touch(*r)
            self._evict()

    def predict(self, ids):
        return self.predict_keys(chunk_keys(ids, max(0, (len(ids) - 1) // CHUNK)))

    def observe(self, ids):
        self.observe_keys(chunk_keys(ids, max(0, (len(ids) - 1) // CHUNK)))


def key_hex(ids: list[int]) -> list[str]:
    """Compact stored form of the chunk keys of a rendered prompt (first 8 bytes, hex)."""
    return [k[:8].hex() for k in chunk_keys(ids, max(0, (len(ids) - 1) // CHUNK))]


def replay(estimator, prompts: list[list[int]]) -> list[int]:
    """Predicted cached tokens for each prompt of a sequential history."""
    out = []
    for ids in prompts:
        out.append(estimator.predict(ids))
        estimator.observe(ids)
    return out
