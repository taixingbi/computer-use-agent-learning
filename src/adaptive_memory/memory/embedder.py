from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol


class Embedder(Protocol):
    dim: int
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class NomicEmbedder:
    """nomic-embed-text-v1.5 requires task prefixes ('search_document: ' / 'search_query: ')."""
    def __init__(self, client, model: str, dim: int = 768):
        self.client, self.model, self.dim = client, model, dim

    def embed_documents(self, texts):
        return self.client.embed(self.model, [f"search_document: {t}" for t in texts])

    def embed_query(self, text):
        return self.client.embed(self.model, [f"search_query: {text}"])[0]


class HashEmbedder:
    """Deterministic bag-of-words hashing embedder for unit tests (no model needed)."""
    def __init__(self, dim: int = 64):
        self.dim = dim

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for w in re.findall(r"\w+", text.lower()):
            h = int(hashlib.md5(w.encode()).hexdigest(), 16)
            v[h % self.dim] += 1.0 if (h >> 8) & 1 else -1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        return self._vec(text)
