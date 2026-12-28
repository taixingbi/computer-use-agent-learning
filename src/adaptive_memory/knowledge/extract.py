"""Document discovery and text extraction: TXT, Markdown and text-based PDF.

PDFs without a text layer (scans) are reported as `no_text`, never OCR'd or guessed.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

SUPPORTED = {".txt": "txt", ".md": "md", ".markdown": "md", ".pdf": "pdf"}


class ExtractionError(Exception):
    pass


@dataclass
class Page:
    page: int | None          # 1-based page number for PDFs; None for TXT/Markdown
    text: str


@dataclass
class Extracted:
    kind: str
    pages: list[Page]
    title: str
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.pages)


def file_sha256(path: Path, bufsize: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(bufsize):
            h.update(b)
    return h.hexdigest()


def discover(root: str | Path, exts: dict = SUPPORTED, include_hidden: bool = False) -> list[Path]:
    """Supported files under root, sorted by relative path (deterministic). Symlinks are not followed."""
    root = Path(root)
    out = []
    for p in root.rglob("*"):
        rel = p.relative_to(root)
        if not include_hidden and any(part.startswith(".") for part in rel.parts):
            continue
        if p.is_symlink() or not p.is_file():
            continue
        if p.suffix.lower() in exts:
            out.append(p)
    return sorted(out, key=lambda p: p.relative_to(root).as_posix())


def _norm(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


def _md_title(text: str, fallback: str) -> str:
    for line in text.split("\n"):
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def extract(path: str | Path) -> Extracted:
    path = Path(path)
    kind = SUPPORTED.get(path.suffix.lower())
    if kind is None:
        raise ExtractionError(f"unsupported type: {path.suffix}")
    if kind in ("txt", "md"):
        raw = path.read_bytes()
        warn = []
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text, warn = raw.decode("utf-8", errors="replace"), ["non_utf8_replaced"]
        text = _norm(text)
        title = _md_title(text, path.stem) if kind == "md" else path.stem
        return Extracted(kind, [Page(None, text)], title, warn)
    from pypdf import PdfReader          # imported lazily: only PDF ingestion needs it
    try:
        reader = PdfReader(str(path))
        pages = [Page(i + 1, _norm(pg.extract_text() or "")) for i, pg in enumerate(reader.pages)]
    except Exception as e:  # noqa: BLE001  (pypdf raises many types on malformed files)
        raise ExtractionError(f"pdf read failed: {type(e).__name__}: {e}") from e
    warn = []
    if not any(p.text for p in pages):
        warn.append("no_text")
    meta_title = None
    try:
        meta_title = (reader.metadata or {}).get("/Title")
    except Exception:  # noqa: BLE001
        pass
    return Extracted("pdf", pages, str(meta_title or path.stem), warn)
