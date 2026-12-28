"""Synthetic technical documents for P3-K (dev only; no private or third-party documents).

Each document describes one fictional software system across several sections (Markdown, plain text or a text-based
PDF with one page per section). Ten facts per system are planted as single sentences; every fact has a lexical
question (shares the fact's words) and a paraphrased one (different wording, same system name). Filler prose reuses
the fact vocabulary generically ("monitor memory usage and the batch size"), so other systems' documents are hard
negatives. Gold = every chunk whose text contains the fact sentence (overlap can put it in two).

Limitation (recorded in the P3-K reports): template text written by the same author as the retrieval code; it tests
the pipeline and relative costs, not real-world retrieval quality.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from ..knowledge.pdfgen import write_pdf

SYL = ("var nok tel bri sa mon dra ven kor lis tha pex ul gor fen ria mab dun sil qua ro bel zan ket "
       "hol vy nar ost pim cel jor wex lun dar fo gil ira").split()
KINDS = ["runtime", "gateway", "scheduler", "indexer", "inference server", "sync daemon", "cache proxy", "agent host"]
QUANT = ["int4", "int8", "fp16", "q4_k_m", "q5_k_s", "nf4", "q8_0", "bf16"]
MONTHS = ("January February March April May June July August September October November December").split()

FACTS = {
    "port": ("By default, the {S} service listens on port {v}.",
             "What port does {S} listen on by default?",
             "Which network port is {S} reachable on out of the box?"),
    "batch": ("The maximum batch size supported by {S} is {v} requests.",
              "What is the maximum batch size supported by {S}?",
              "How many requests can {S} group together at most?"),
    "ram": ("{S} requires at least {v} GB of memory to start.",
            "How much memory does {S} require to start?",
            "What is the minimum RAM needed before {S} will boot?"),
    "config": ("The main configuration file for {S} is named {v}.",
               "What is the main configuration file of {S} named?",
               "Which file holds the primary settings for {S}?"),
    "timeout": ("Requests to {S} time out after {v} seconds unless overridden.",
                "After how many seconds do requests to {S} time out?",
                "How long does {S} wait before abandoning a call?"),
    "team": ("{S} is maintained by the {v} team.",
             "Which team maintains {S}?",
             "Who looks after {S}?"),
    "quant": ("{S} ships with {v} quantization enabled for its default model.",
              "Which quantization does {S} enable by default?",
              "What numeric precision format does {S} use for its bundled model out of the box?"),
    "logdir": ("Log files for {S} are written to the {v} directory.",
               "Where does {S} write its log files?",
               "In which folder can I find the logs of {S}?"),
    "latency": ("In the edge deployment option, {S} reaches a median latency of {v} milliseconds.",
                "What median latency does {S} reach in the edge deployment option?",
                "How quickly does {S} respond when it is deployed at the edge?"),
    "release": ("Version 2 of {S} was released in {v}.",
                "When was version 2 of {S} released?",
                "In which month did the second major version of {S} come out?"),
}
SECTIONS = ["Overview", "Installation", "Configuration", "Deployment options", "Performance", "Operations",
            "Troubleshooting", "Changelog"]
FACT_SECTION = {"port": 2, "batch": 4, "ram": 1, "config": 2, "timeout": 2, "team": 0, "quant": 3, "logdir": 5,
                "latency": 3, "release": 7}
FILLER = [
    "{S} is designed to run on a single machine with a modest footprint.",
    "Operators should monitor memory usage and adjust the batch size when traffic grows.",
    "Each release is tested against the previous configuration format before it ships.",
    "The service exposes health checks that report readiness and liveness separately.",
    "Network ports, timeouts and log locations can all be overridden from the command line.",
    "When the cache is cold, the first request after a restart is noticeably slower.",
    "Most installations keep the default settings and only tune them after measuring.",
    "Upgrades are applied in place and the previous version is kept for rollback.",
    "Latency depends on the model size, the quantization level and the deployment option.",
    "Teams that maintain several services usually share one logging directory layout.",
    "Large requests are split into smaller pieces so that the queue stays responsive.",
    "{S} records a short audit entry whenever its configuration changes.",
    "A misconfigured port is the most common reason a client cannot connect.",
    "Memory requirements grow with the number of concurrent sessions.",
    "Quantized models trade a little accuracy for a much smaller memory footprint.",
    "Edge deployments favour low latency, while server deployments favour throughput.",
    "The changelog lists every behavioural change together with its migration notes.",
    "If the service stops responding, check the log files before restarting it.",
    "Timeouts protect the service from clients that never finish sending a request.",
    "Batching improves throughput but can increase the latency of individual requests.",
]


def _name(rng, used):
    while True:
        n = "".join(rng.choice(SYL) for _ in range(rng.choice((2, 2, 3)))).capitalize()
        if n not in used and len(n) >= 5:
            used.add(n)
            return n


def make_system(rng: random.Random, used: set) -> dict:
    name = _name(rng, used)
    S = f"{name} {rng.choice(KINDS)}"
    sub = _name(rng, used).lower()
    vals = {"port": str(rng.randint(2000, 9999)), "batch": str(rng.choice(range(8, 257, 8))),
            "ram": str(rng.randint(2, 64)), "config": f"{sub}.toml", "timeout": str(rng.randint(5, 300)),
            "team": f"{_name(rng, used)} Platform", "quant": rng.choice(QUANT), "logdir": f"/var/log/{sub}",
            "latency": str(rng.randint(3, 250)), "release": f"{rng.choice(MONTHS)} {rng.randint(2019, 2026)}"}
    return {"name": name, "system": S, "values": vals}


def _paragraph(rng, S, n):
    return " ".join(rng.choice(FILLER).format(S=S) for _ in range(n))


def document(rng: random.Random, sysd: dict, paras_per_section: int = 3) -> list[tuple[str, list[str]]]:
    """[(section, [paragraph, ...])] with facts planted at a random position inside their section."""
    S = sysd["system"]
    secs = []
    for i, title in enumerate(SECTIONS):
        paras = [_paragraph(rng, S, rng.randint(3, 6)) for _ in range(paras_per_section)]
        for attr, si in FACT_SECTION.items():
            if si == i:
                j = rng.randrange(len(paras))
                sents = paras[j].split(". ")
                pos = rng.randint(0, len(sents))
                fact = FACTS[attr][0].format(S=S, v=sysd["values"][attr])
                sents.insert(pos, fact.rstrip("."))
                paras[j] = ". ".join(s.rstrip(".") for s in sents) + "."
        secs.append((title, paras))
    return secs


def write_doc(root: Path, rel: str, kind: str, sysd: dict, secs) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    title = f"{sysd['system']} guide"
    if kind == "md":
        body = [f"# {title}"] + [f"## {s}\n\n" + "\n\n".join(ps) for s, ps in secs]
        p.write_text("\n\n".join(body) + "\n")
    elif kind == "txt":
        body = [title.upper()] + [f"{s}\n\n" + "\n\n".join(ps) for s, ps in secs]
        p.write_text("\n\n".join(body) + "\n")
    else:
        write_pdf(p, [f"{s}\n" + "\n".join(ps) for s, ps in secs], title=title)


def make_corpus(root: str | Path, n_docs: int, seed: int, formats=(("md", .6), ("txt", .25), ("pdf", .15)),
                paras_per_section: int = 3, start: int = 0) -> dict:
    """Write `n_docs` documents under root; returns {"docs": [...], "questions": [...]} (also saved as JSON)."""
    rng = random.Random(seed)
    root = Path(root)
    used: set = set()
    kinds = [k for k, _ in formats]
    weights = [w for _, w in formats]
    docs, qs = [], []
    for i in range(start, start + n_docs):
        sysd = make_system(rng, used)
        kind = rng.choices(kinds, weights)[0]
        rel = f"{['guides', 'notes', 'manuals'][i % 3]}/{sysd['name'].lower()}.{kind}"
        secs = document(rng, sysd, paras_per_section)
        write_doc(root, rel, kind, sysd, secs)
        docs.append({"source": rel, "kind": kind, "system": sysd["system"], "values": sysd["values"]})
        for attr, (sent, ql, qp) in FACTS.items():
            fact = sent.format(S=sysd["system"], v=sysd["values"][attr]).rstrip(".")
            for form, q in (("lexical", ql), ("paraphrase", qp)):
                qs.append({"qid": f"{sysd['name'].lower()}-{attr}-{form}", "source": rel, "attr": attr, "form": form,
                           "question": q.format(S=sysd["system"]), "answer": sysd["values"][attr], "fact": fact})
    return {"seed": seed, "n_docs": n_docs, "docs": docs, "questions": qs}


def gold_chunks(store, q: dict) -> list[str]:
    """Live chunks of the question's source document that contain the fact sentence (whitespace-normalised)."""
    norm = lambda s: " ".join(s.split())  # noqa: E731
    f = norm(q["fact"])
    did = store.doc_id(q["source"])
    return [c for c, r in store.chunks.items() if r["doc_id"] == did and c in store._live and f in norm(r["text"])]


def save(meta: dict, path: str | Path):
    Path(path).write_text(json.dumps(meta, indent=1))
