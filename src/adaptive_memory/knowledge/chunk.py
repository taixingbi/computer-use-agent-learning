"""Paragraph-aware chunking with character offsets, page numbers and Markdown section paths.

A chunk never crosses a page (PDF) or a Markdown heading. Paragraphs are packed up to `max_chars`; a paragraph longer
than that is split at sentence boundaries (hard-split only if one sentence is longer still). `overlap_units`
carries the last unit(s) (a short paragraph, or a sentence of a long one; at most max_chars/4) into the next chunk
within the same section. Offsets (`char_start`,
`char_end`) index the page text returned by `extract`, so every chunk can be cited back to its exact source span.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .extract import Extracted

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
SENT_RE = re.compile(r"[^.!?]+(?:[.!?]+|$)\s*")


@dataclass
class ChunkSpec:
    ordinal: int
    page: int | None
    section: str
    char_start: int
    char_end: int
    text: str


@dataclass(frozen=True)
class ChunkParams:
    max_chars: int = 1200
    min_chars: int = 200          # a trailing fragment shorter than this is merged into the previous chunk
    overlap_units: int = 1

    def as_dict(self):
        return {"max_chars": self.max_chars, "min_chars": self.min_chars, "overlap_units": self.overlap_units}


def _spans(text: str, pattern: re.Pattern, base: int = 0):
    for m in pattern.finditer(text):
        if m.group(0).strip():
            yield base + m.start(), base + m.end()


def _paragraphs(text: str):
    """(start, end) spans of blank-line-separated paragraphs."""
    pos = 0
    for block in re.split(r"(\n\s*\n)", text):
        if block and not re.fullmatch(r"\n\s*\n", block) and block.strip():
            lead = len(block) - len(block.lstrip())
            yield pos + lead, pos + len(block.rstrip())
        pos += len(block)


def _units(text: str, start: int, end: int, max_chars: int):
    """Split one paragraph span into units no longer than max_chars (sentences, then hard splits)."""
    if end - start <= max_chars:
        return [(start, end)]
    out = []
    for s, e in _spans(text[start:end], SENT_RE, start):
        e = s + len(text[s:e].rstrip())
        while e - s > max_chars:
            out.append((s, s + max_chars))
            s += max_chars
        if e > s:
            out.append((s, e))
    return out


def chunk(doc: Extracted, params: ChunkParams = ChunkParams()) -> list[ChunkSpec]:
    out: list[ChunkSpec] = []
    for pg in doc.pages:
        text = pg.text
        # sections: Markdown headings split the page into regions with a heading path
        regions, path, cur_start = [], [], 0
        lines_pos = 0
        if doc.kind == "md":
            for line in text.split("\n"):
                m = HEADING_RE.match(line)
                if m:
                    regions.append((cur_start, lines_pos, " > ".join(path)))
                    level = len(m.group(1))
                    path = path[:level - 1] + [m.group(2)]
                    cur_start = lines_pos + len(line) + 1
                lines_pos += len(line) + 1
        regions.append((cur_start, len(text), " > ".join(path)))
        for r0, r1, section in regions:
            units = []
            for ps, pe in _paragraphs(text[r0:r1]):
                units += _units(text, r0 + ps, r0 + pe, params.max_chars)
            if not units:
                continue
            groups, cur = [], []
            for u in units:
                if cur and u[1] - cur[0][0] > params.max_chars:
                    groups.append(cur)
                    cur = cur[-params.overlap_units:] if params.overlap_units else []
                    # keep the overlap only if it is short (<= max_chars/4) and still leaves room for the new unit
                    while cur and (u[1] - cur[0][0] > params.max_chars or
                                   cur[-1][1] - cur[0][0] > params.max_chars // 4):
                        cur = cur[1:]
                cur.append(u)
            if cur:
                if groups and (cur[-1][1] - cur[0][0]) < params.min_chars and \
                        cur[-1][1] - groups[-1][0][0] <= params.max_chars * 1.25:
                    groups[-1] = sorted(set(groups[-1] + cur))
                else:
                    groups.append(cur)
            for g in groups:
                s, e = g[0][0], g[-1][1]
                out.append(ChunkSpec(len(out), pg.page, section, s, e, text[s:e]))
    return out
