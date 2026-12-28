"""P3-K4/K5: one context interface over short-term memory, structured long-term memory, raw conversation evidence and
local document evidence, with simple, fixed construction policies (no adaptive controller).

Sources (online inputs only; no gold labels):
  ltm   LifecycleStore versions (current + former, validity intervals), ranked by query similarity
  raw   raw user turns (conversation evidence), ranked by query similarity
  docs  KnowledgeStore chunks (live only), ranked by the store's retrieval mode
  stm   the last turns of the session (question + answer)
Every item has a stable citation label: m:xxxx (memory version), r:xxxx (raw turn), d:xxxx (document chunk). Personal
and document provenance are kept in separate lists; nothing from the documents is ever written to LTM.

Prompt layout (stable parts first): instructions | personal memory | documents | recent conversation | date | question.
Evidence budget B (tokens) = personal allocation round(B * mem_frac) + document allocation (rest). Instructions, STM
and the question are outside B but counted, and the full prompt + output reservation must fit the cap.

Policies
  retrieve            per request: top memory lines (+ top raw turns) within the personal allocation, top chunks
                      within the document allocation; nothing kept between turns
  retrieve_reassign   as retrieve, then unused allocation of one source is given to the other source's remaining
                      candidates (documents first, then memory)  [documented reassignment baseline]
  stable_m+dyn_d      stable personal block (all memory versions chronologically; if over the allocation, the most
                      recently recorded that fit), built once per session; ordinary updates are APPENDED (P3-L
                      `append`), with compaction (block rebuild) when the appended block exceeds the allocation;
                      document evidence retrieved per request after the stable prefix
  stable_m+reuse_d    stable personal block as above + a document block kept across turns: each turn's selected
                      chunks not yet resident are appended; if that exceeds the allocation the block is reset to the
                      turn's selection. A document change that makes a resident chunk non-live rebuilds the block
                      (rebuild_on_doc_change=True; False is the naive-reuse ablation for P3-K6)
  hybrid              P3-L `hybrid`: stable block of the most recent memory lines (60% of the personal allocation),
                      + per-request suffix of non-resident memory lines and raw turns (rest of the personal
                      allocation), + per-request document chunks
Document query (two-stage, memory-conditioned retrieval for questions that refer to a system only through the user's
memory, e.g. "the tool my team runs in production"; online only, no gold labels):
  plain   the question
  expand  the question + the k_expand memory lines most similar to it, embedded as one query
  multi   the question and, for each of the k_expand most similar memory lines, (question + line) as a separate
          query; chunk rankings fused by reciprocal rank (k=60)
Routing: `both` (always), `gate` (a source is used only if its best dense similarity clears a threshold calibrated on
separate calibration users), `oracle` (gold category; diagnostic only).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

import numpy as np

from ..memory.lifecycle import Fact, LifecycleStore

POLICIES = ["retrieve", "retrieve_reassign", "stable_m+dyn_d", "stable_m+reuse_d", "hybrid"]
INSTRUCTIONS = (
    "You are the user's personal assistant. Answer the question briefly. Use the personal memory for facts about "
    "the user and the documents for facts about software systems; some questions need both. Memory lines show when "
    "a fact held: lines marked (former) are no longer true, and a later UPDATE line replaces earlier lines about the "
    "same thing. Cite the lines you used by their labels, for example [m:1a2b] or [d:3c4d]. Answer general-knowledge "
    "questions directly. If the information needed is not in the memory or the documents, say you don't know.")
CITE_RE = re.compile(r"\b([mrd]):([0-9a-f]{4})\b")


def label(kind: str, key: str) -> str:
    return f"{kind}:{hashlib.sha1(key.encode()).hexdigest()[:4]}"


@dataclass
class Item:
    kind: str                 # mem | raw | doc
    key: str
    label: str
    text: str                 # rendered line
    tokens: int
    meta: dict = field(default_factory=dict)


def _span(f: Fact) -> str:
    a = f.valid_from[:10]
    return f"{a} to {f.valid_to[:10]}" if f.valid_to else f"from {a}"


class Sources:
    """Online retrieval over the user's LTM, raw turns and the document store."""

    def __init__(self, ltm: LifecycleStore, uid: str, ks, emb_docs, emb_query, ntok, ks_mode: str = "dense",
                 k_docs: int = 20):
        self.ltm, self.uid, self.ks, self.emb_docs, self.emb_query, self.ntok = ltm, uid, ks, emb_docs, emb_query, ntok
        self.ks_mode, self.k_docs = ks_mode, k_docs
        self._tok: dict[str, int] = {}

    def _t(self, s: str) -> int:
        if s not in self._tok:
            self._tok[s] = self.ntok(s)
        return self._tok[s]

    def mem_item(self, f: Fact, update: bool = False) -> Item:
        tag = "UPDATE (current)" if update else ("current" if f.status == "active" else "former")
        lab = label("m", f.id)
        txt = f"[{lab}] [{_span(f)}] ({tag}) {f.text}"
        return Item("mem", f.id, lab, txt, self._t(txt), {"fact_text": f.text, "lineage": f.lineage_id, "version": f.version,
                                                            "status": f.status, "recorded_at": f.recorded_at,
                                                            "valid_from": f.valid_from})

    def memory(self) -> list[Item]:
        fs = self.ltm._facts(self.uid, "AND status!='deleted'")
        return [self.mem_item(f) for f in sorted(fs, key=lambda f: (f.valid_from, f.version))]

    def raw(self) -> list[Item]:
        out = []
        for r in self.ltm.raw(self.uid):
            lab = label("r", r["id"])
            txt = f"[{lab}] [{(r.get('date') or '')[:10]}] User said: {r['text']}"
            out.append(Item("raw", r["id"], lab, txt, self._t(txt), {"date": r.get("date")}))
        return out

    def rank(self, items: list[Item], qv) -> list[tuple[Item, float]]:
        if not items:
            return []
        V = np.asarray(self.emb_docs([i.text.split("] ", 2)[-1] for i in items]), dtype=np.float32)
        q = np.asarray(qv, dtype=np.float32)
        s = V @ q / (np.linalg.norm(V, axis=1) * np.linalg.norm(q) + 1e-9)
        order = np.argsort(-s, kind="stable")
        return [(items[i], float(s[i])) for i in order]

    def docs(self, query: str, qv) -> list[tuple[Item, float]]:
        if self.ks is None:
            return []
        out = []
        for h in self.ks.search(query, self.k_docs, self.ks_mode, qvec=qv):
            lab = label("d", h.chunk_id)
            loc = h.source + (f", p. {h.page}" if h.page is not None else "") + (f", § {h.section}" if h.section else "")
            txt = f"[{lab}] ({loc}, v{h.doc_version}) {' '.join(h.text.split())}"
            out.append((Item("doc", h.chunk_id, lab, txt, self._t(txt),
                             {"doc_id": h.doc_id, "doc_version": h.doc_version, "source": h.source,
                              "content_hash": h.content_hash}), h.score))
        return out

    def docs_multi(self, queries: list[tuple[str, object]], rrf_k: int = 60) -> list[tuple[Item, float]]:
        fused, items = {}, {}
        for qt, qv in queries:
            for r, (it, _) in enumerate(self.docs(qt, qv)):
                fused[it.key] = fused.get(it.key, 0.0) + 1.0 / (rrf_k + r + 1)
                items[it.key] = it
        order = sorted(fused, key=lambda c: (-fused[c], c))
        return [(items[c], fused[c]) for c in order[:self.k_docs]]

    def best_dense_doc(self, qv) -> float:
        if self.ks is None:
            return 0.0
        r = self.ks.dense(qv, 1)
        return r[0][1] if r else 0.0


def fill(cands, budget: int, exclude: set | None = None) -> list[Item]:
    out, used, ex = [], 0, exclude or set()
    for it in cands:
        it = it[0] if isinstance(it, tuple) else it
        if it.key in ex or used + it.tokens > budget:
            continue
        out.append(it)
        used += it.tokens
    return out


def toks(items) -> int:
    return sum(i.tokens for i in items)


@dataclass
class Context:
    prompt: str
    personal: list[Item]
    docs: list[Item]
    sections: dict
    routing: dict
    stats: dict

    def labels(self) -> set[str]:
        return {i.label for i in self.personal} | {i.label for i in self.docs}


class ContextBuilder:
    def __init__(self, policy: str, src: Sources, budget: int, mem_frac: float, routing: str = "both",
                 gate: dict | None = None, k_raw: int = 2, rebuild_on_doc_change: bool = True,
                 doc_query: str = "plain", k_expand: int = 3):
        assert doc_query in ("plain", "expand", "multi"), doc_query
        self.doc_query, self.k_expand = doc_query, k_expand
        assert policy in POLICIES, policy
        self.p, self.src, self.B, self.fm = policy, src, budget, mem_frac
        self.Bm = int(round(budget * mem_frac))
        self.Bd = budget - self.Bm
        self.routing, self.gate, self.k_raw, self.rebuild_rule = routing, gate or {}, k_raw, rebuild_on_doc_change
        self.mem_block: list[Item] | None = None
        self.doc_block: list[Item] = []
        self.st = {"mem_block_builds": 0, "mem_appends": 0, "mem_compactions": 0, "doc_block_resets": 0,
                   "doc_block_appends": 0, "doc_rebuilds_on_change": 0, "stale_doc_items_kept": 0}

    # ------------------------------------------------------------------ stable personal block
    def _build_mem_block(self, share: float = 1.0):
        allow = int(self.Bm * share)
        items = self.src.memory()
        keep, used = [], 0
        for it in sorted(items, key=lambda i: i.meta["recorded_at"], reverse=True):   # most recent first
            if used + it.tokens <= allow:
                keep.append(it)
                used += it.tokens
        keys = {i.key for i in keep}
        self.mem_block = [i for i in items if i.key in keys]                          # chronological order
        self.st["mem_block_builds"] += 1

    def on_memory_update(self, f: Fact):
        """Ordinary update: append (P3-L `append`); compaction (rebuild) only when the block would exceed budget."""
        if self.mem_block is None or self.p not in ("stable_m+dyn_d", "stable_m+reuse_d", "hybrid"):
            return
        share = 0.6 if self.p == "hybrid" else 1.0
        it = self.src.mem_item(f, update=True)
        if toks(self.mem_block) + it.tokens <= int(self.Bm * share):
            self.mem_block.append(it)
            self.st["mem_appends"] += 1
        else:
            self._build_mem_block(share)
            self.st["mem_compactions"] += 1

    def on_memory_delete(self):
        """Explicit deletion never relies on append: the personal block is rebuilt from the store (D3)."""
        if self.mem_block is not None:
            self._build_mem_block(0.6 if self.p == "hybrid" else 1.0)

    def on_doc_change(self):
        live = self.src.ks._live if self.src.ks is not None else set()
        bad = [i for i in self.doc_block if i.key not in live]
        if not bad:
            return
        if self.rebuild_rule:
            self.doc_block = []
            self.st["doc_rebuilds_on_change"] += 1
        else:
            self.st["stale_doc_items_kept"] += len(bad)

    # ------------------------------------------------------------------ per request
    def _route(self, q: dict | None, qv, mem_ranked, doc_ranked) -> dict:
        if self.routing == "both":
            return {"mem": True, "docs": True}
        if self.routing == "oracle":
            c = (q or {}).get("cat")
            return {"mem": c in ("M", "MD"), "docs": c in ("D", "MD")}
        best_m = mem_ranked[0][1] if mem_ranked else 0.0
        best_d = self.src.best_dense_doc(qv)
        return {"mem": best_m >= self.gate["mem"], "docs": best_d >= self.gate["docs"], "best_mem": best_m,
                "best_doc": best_d}

    def build(self, query: str, qv, stm: list[tuple[str, str]], today: str, q: dict | None = None) -> Context:
        mem_items = self.src.memory()
        mem_ranked = self.src.rank(mem_items, qv)
        raw_ranked = self.src.rank(self.src.raw(), qv)[:self.k_raw]
        dq, dqv = query, qv
        if self.doc_query == "expand" and mem_ranked:
            dq = query + " " + " ".join(i.meta["fact_text"] for i, _ in mem_ranked[:self.k_expand])
            dqv = self.src.emb_query(dq)
        if self.doc_query == "multi" and mem_ranked:
            subs = [query + " " + i.meta["fact_text"] for i, _ in mem_ranked[:self.k_expand]]
            doc_ranked = self.src.docs_multi([(query, qv)] + [(t, self.src.emb_query(t)) for t in subs])
            dq = " || ".join([query] + subs)
        else:
            doc_ranked = self.src.docs(dq, dqv)
        route = self._route(q, qv, mem_ranked, doc_ranked)
        personal, docs = [], []
        if self.p in ("retrieve", "retrieve_reassign"):
            if route["mem"]:
                personal = fill(list(mem_ranked) + list(raw_ranked), self.Bm)
            if route["docs"]:
                docs = fill(doc_ranked, self.Bd)
            if self.p == "retrieve_reassign":
                spare = (self.Bm - toks(personal)) + (self.Bd - toks(docs))
                if route["docs"]:
                    more = fill(doc_ranked, spare, {i.key for i in docs})
                    docs += more
                    spare -= toks(more)
                if route["mem"]:
                    personal += fill(list(mem_ranked) + list(raw_ranked), spare, {i.key for i in personal})
        else:
            share = 0.6 if self.p == "hybrid" else 1.0
            if self.mem_block is None:
                self._build_mem_block(share)
            if route["mem"]:
                personal = list(self.mem_block)
                if self.p == "hybrid":
                    personal += fill(list(mem_ranked) + list(raw_ranked), self.Bm - toks(personal),
                                     {i.key for i in personal})
            if route["docs"]:
                sel = fill(doc_ranked, self.Bd)
                if self.p == "stable_m+reuse_d":
                    have = {i.key for i in self.doc_block}
                    new = [i for i in sel if i.key not in have]
                    if toks(self.doc_block) + toks(new) <= self.Bd:
                        self.doc_block += new
                        self.st["doc_block_appends"] += bool(new)
                    else:
                        self.doc_block = sel
                        self.st["doc_block_resets"] += 1
                    docs = list(self.doc_block)
                else:
                    docs = sel
        stm_txt = "\n".join(f"User: {u}\nAssistant: {a}" for u, a in stm)
        parts = [INSTRUCTIONS]
        if personal:
            parts.append("Personal memory (facts about the user):\n" + "\n".join(i.text for i in personal))
        if docs:
            parts.append("Documents:\n" + "\n".join(i.text for i in docs))
        if stm_txt:
            parts.append("Recent conversation:\n" + stm_txt)
        parts.append(f"Today's date: {today}\nQuestion: {query}")
        prompt = "\n\n".join(parts)
        n = self.src.ntok
        sections = {"instructions": n(INSTRUCTIONS), "memory": toks([i for i in personal if i.kind == "mem"]),
                    "raw": toks([i for i in personal if i.kind == "raw"]), "docs": toks(docs),
                    "stm": n(stm_txt) if stm_txt else 0, "question": n(f"Today's date: {today}\nQuestion: {query}")}
        return Context(prompt, personal, docs, sections, route, {**self.st, "doc_query_text": dq})


def citations(answer: str) -> set[str]:
    return {f"{k}:{h}" for k, h in CITE_RE.findall(answer or "")}
