"""Minimal text-based PDF writer (Helvetica, one text stream per page) for synthetic test documents only.

Produces real text-layer PDFs that pypdf extracts, without adding a PDF-writing dependency.
"""
from __future__ import annotations

import textwrap
from pathlib import Path


def _esc(s: str) -> str:
    s = s.encode("latin-1", errors="replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_pdf(path: str | Path, pages: list[str], title: str | None = None, width: int = 88,
              lines_per_page: int = 52) -> int:
    """Write `pages` (one string each; long pages are NOT split) as a PDF. Returns the number of pages."""
    objs: list[bytes] = []
    n = len(pages)
    page_ids = [3 + 2 * i for i in range(n)]
    font_id = 3 + 2 * n
    info_id = font_id + 1
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{' '.join(f'{p} 0 R' for p in page_ids)}] /Count {n} >>".encode())
    for i, text in enumerate(pages):
        lines = []
        for para in text.split("\n"):
            lines += textwrap.wrap(para, width) or [""]
        lines = lines[:lines_per_page * 2]
        body = "BT /F1 10 Tf 13 TL 56 760 Td " + " ".join(f"({_esc(ln)}) Tj T*" for ln in lines) + " ET"
        stream = body.encode("latin-1", errors="replace")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {page_ids[i] + 1} 0 R "
                    f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode())
        objs.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    objs.append(f"<< /Title ({_esc(title or '')}) /Producer (adaptive-memory pdfgen) >>".encode())
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{off:010d} 00000 n \n".encode() for off in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info {info_id} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    Path(path).write_bytes(bytes(out))
    return n
