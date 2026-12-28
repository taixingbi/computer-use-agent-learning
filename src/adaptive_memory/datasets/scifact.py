"""BEIR SciFact (public) for P3-K3 retrieval evaluation.

Files (not committed; `data/` is git-ignored) are pinned to exact Hugging Face revisions and verified by sha256
(datasets/p3k/scifact_manifest.json). Licences and attribution are recorded there:
  claims / relevance annotations  CC BY 4.0        (allenai/scifact LICENSE.md)
  abstracts (corpus)              ODC-By 1.0       (part of S2ORC; allenai/scifact LICENSE.md)
  BEIR redistribution             CC BY-SA 4.0     (BeIR/scifact dataset card tag)
Cite Wadden et al. 2020 (SciFact, EMNLP) and Thakur et al. 2021 (BEIR, NeurIPS Datasets and Benchmarks).

Splits: `train` (809 queries with qrels) is the DEVELOPMENT split for configuration selection. The official `test`
split (300 queries) is the held-out split: `load(split="test")` refuses unless `allow_test=True`, which only the
frozen held-out runner may pass.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data" / "scifact"
MANIFEST = ROOT / "datasets" / "p3k" / "scifact_manifest.json"
FILES = {"corpus.parquet": ("BeIR/scifact", "corpus/corpus-00000-of-00001.parquet"),
         "queries.parquet": ("BeIR/scifact", "queries/queries-00000-of-00001.parquet"),
         "qrels_train.tsv": ("BeIR/scifact-qrels", "train.tsv"),
         "qrels_test.tsv": ("BeIR/scifact-qrels", "test.tsv")}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def verify() -> dict:
    m = json.loads(MANIFEST.read_text())
    bad = {f: m["files"][f]["sha256"] for f in m["files"] if sha256(DATA / f) != m["files"][f]["sha256"]}
    if bad:
        raise SystemExit(f"SciFact checksum mismatch: {sorted(bad)}")
    return m


def corpus() -> dict[str, dict]:
    import pandas as pd
    verify()
    df = pd.read_parquet(DATA / "corpus.parquet")
    return {str(r["_id"]): {"title": r["title"] or "", "text": r["text"] or ""} for _, r in df.iterrows()}


def load(split: str = "train", allow_test: bool = False) -> tuple[dict[str, str], dict[str, dict[str, int]]]:
    """(queries {qid: text}, qrels {qid: {doc_id: grade}}) for one split."""
    if split == "test" and not allow_test:
        raise PermissionError("SciFact test split is held out until the P3-K protocol is frozen")
    if split not in ("train", "test"):
        raise ValueError(split)
    import pandas as pd
    verify()
    qrels: dict[str, dict[str, int]] = {}
    with open(DATA / f"qrels_{split}.tsv") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            qrels.setdefault(str(r["query-id"]), {})[str(r["corpus-id"])] = int(r["score"])
    qdf = pd.read_parquet(DATA / "queries.parquet")
    q = {str(r["_id"]): r["text"] for _, r in qdf.iterrows() if str(r["_id"]) in qrels}
    return q, qrels


def write_docs(out: Path, ids=None) -> list[str]:
    """Write documents as Markdown files (`# title` + abstract) for the knowledge store; returns doc ids."""
    out.mkdir(parents=True, exist_ok=True)
    C = corpus()
    ids = list(C) if ids is None else list(ids)
    for i in ids:
        d = C[i]
        title = " ".join(d["title"].split()) or f"Document {i}"
        (out / f"{i}.md").write_text(f"# {title}\n\n{d['text'].strip()}\n")
    return ids
