"""P3-K4/K5/K6 synthetic users whose personal memory interacts with a shared synthetic document corpus (dev only).

Each user has:
  - personal facts with history (home city, employer, laptop memory, daily tool: two versions each), single-version
    role facts that point at systems described in the document corpus (production system, migration target,
    system under evaluation, colleague's recommendation), and 10 distractor facts;
  - raw user turns stating every fact version (raw conversation evidence);
  - 20 questions: 5 memory-only (M), 5 document-only (D), 8 memory+document (MD), 2 neither (N);
    M and MD include current and historical facts;
  - a K5 session order (repeated questions, document switching, returning, one ordinary memory update mid-session);
  - K6 document events (update a fact in the production system's document, remove the migration target's document).

Gold sources (memory version / document fact) are for scoring and the oracle-routing diagnostic only; online routing
never sees them. Template text by the same author as the system: a pipeline and policy comparison, not real-world
quality.
"""
from __future__ import annotations

import random
from datetime import date, timedelta

from . import synth_docs as SD

CITIES = "Lyon Porto Graz Leeds Bergen Tartu Basel Turin Utrecht Malmo Cork Brno Aarhus Ljubljana Bilbao Gdansk".split()
EMPLOYERS = ["Fernhill Labs", "Quarry Analytics", "Brightwell Systems", "Lantern Health", "Northgate Logistics",
             "Copperleaf Media", "Silvermoor Bank", "Tidewater Energy", "Marlowe Robotics", "Ashgrove Retail"]
DISTRACT = [("pet", "The user has a dog called {v}.", "I have a dog called {v}.", ["Biscuit", "Juniper", "Pepper", "Otis", "Maple"]),
            ("hobby", "The user's hobby is {v}.", "My hobby is {v}.", ["bouldering", "pottery", "birdwatching", "rowing", "chess"]),
            ("food", "The user's favourite food is {v}.", "My favourite food is {v}.", ["ramen", "paella", "pierogi", "tagine", "laksa"]),
            ("sister", "The user's sister is called {v}.", "My sister is called {v}.", ["Ines", "Marta", "Freya", "Noor", "Dalia"]),
            ("gym", "The user goes to the gym on {v}.", "I go to the gym on {v}.", ["Mondays", "Tuesdays", "Thursdays", "Saturdays"]),
            ("coffee", "The user drinks {v} every morning.", "I drink {v} every morning.", ["a flat white", "an espresso", "a cortado", "green tea"]),
            ("author", "The user's favourite author is {v}.", "My favourite author is {v}.", ["Le Guin", "Calvino", "Ishiguro", "Morrison"]),
            ("car", "The user drives a {v}.", "I drive a {v}.", ["blue estate car", "small hatchback", "cargo bike", "grey van"]),
            ("instrument", "The user plays the {v}.", "I play the {v}.", ["cello", "ukulele", "drums", "clarinet"]),
            ("language", "The user is learning {v}.", "I'm learning {v}.", ["Portuguese", "Japanese", "Finnish", "Welsh"])]
BASE = date(2026, 1, 5)


def D(n):
    return (BASE + timedelta(days=n)).isoformat()


def make_corpus(root, seed: int = 8541, n_docs: int = 40) -> dict:
    return SD.make_corpus(root, n_docs, seed=seed)


def make_user(uid: int, corpus_meta: dict, seed_base: int = 8550) -> dict:
    rng = random.Random(seed_base + uid)
    docs = corpus_meta["docs"]
    ram_old, ram_cur, ram_new = 8, 32, 64
    evalable = [d for d in docs if ram_old < int(d["values"]["ram"]) < ram_cur]
    s_eval = rng.choice(evalable)
    others = [d for d in docs if d is not s_eval]
    s_prev, s_cur, s_mig, s_rec = rng.sample(others, 4)
    # the production system's document is edited in place by K6 (text formats only; PDFs are not edited)
    s_prod = rng.choice([d for d in others if d["kind"] != "pdf" and d not in (s_prev, s_cur, s_mig, s_rec)])
    roles = {"prev": s_prev, "cur": s_cur, "prod": s_prod, "mig": s_mig, "eval": s_eval, "rec": s_rec}
    used = {d["source"] for d in roles.values()}
    c1, c2 = rng.sample(CITIES, 2)
    e1, e2 = rng.sample(EMPLOYERS, 2)
    name = lambda d: d["system"]  # noqa: E731
    short = lambda d: d["system"].split()[0]  # noqa: E731
    facts = [  # (slot, value, lifecycle text, raw user text, valid_from day)
        ("home_city", c1, f"The user lives in {c1}.", f"I live in {c1}.", 0),
        ("employer", e1, f"The user works at {e1}.", f"I work at {e1}.", 2),
        ("laptop_ram", "8", f"The user's laptop has {ram_old} GB of memory.", f"My laptop has {ram_old} GB of memory.", 4),
        ("tool", s_prev["system"], f"The user uses the {name(s_prev)} for daily work.", f"I use the {name(s_prev)} for my daily work.", 6),
        ("prod", s_prod["system"], f"The user's team runs the {name(s_prod)} in production.", f"My team runs the {name(s_prod)} in production.", 8),
        ("eval", s_eval["system"], f"The user is evaluating the {name(s_eval)}.", f"I'm currently evaluating the {name(s_eval)}.", 12),
        ("rec", s_rec["system"], f"A colleague recommended the {name(s_rec)} to the user.", f"A colleague recommended the {name(s_rec)} to me.", 14),
    ]
    for i, (slot, t, r, vals) in enumerate(rng.sample(DISTRACT, 10)):
        v = rng.choice(vals)
        facts.append((slot, v, t.format(v=v), r.format(v=v), 16 + i))
    facts += [
        ("home_city", c2, f"The user lives in {c2}.", f"I moved to {c2}.", 40),
        ("employer", e2, f"The user works at {e2}.", f"I started a new job at {e2}.", 44),
        ("laptop_ram", "32", f"The user's laptop has {ram_cur} GB of memory.", f"I bought a new laptop with {ram_cur} GB of memory.", 48),
        ("tool", s_cur["system"], f"The user uses the {name(s_cur)} for daily work.", f"I switched to the {name(s_cur)} for my daily work.", 50),
        ("mig", s_mig["system"], f"The user is migrating their services to the {name(s_mig)}.", f"We're migrating our services to the {name(s_mig)}.", 52),
    ]
    events = [{"op": "assert", "slot": s, "value": v, "text": t, "raw": r, "valid_from": D(d)} for s, v, t, r, d in facts]
    today = D(60)
    V = lambda d, a: d["values"][a]  # noqa: E731

    def docq(d, attr):
        return {"source": d["source"], "attr": attr, "fact": SD.FACTS[attr][0].format(S=d["system"], v=V(d, attr)).rstrip(".")}
    qs = [
        {"id": "M1", "cat": "M", "q": "Which city do I live in now?", "expect": [c2], "stale": [c1], "mem": [("home_city", "current")]},
        {"id": "M2", "cat": "M", "q": "Where did I live before I moved?", "expect": [c1], "stale": [c2], "mem": [("home_city", "former")]},
        {"id": "M3", "cat": "M", "q": "How much memory does my laptop have?", "expect": ["32"], "stale": ["8"], "mem": [("laptop_ram", "current")]},
        {"id": "M4", "cat": "M", "q": "Which tool did I use for daily work before my current one?", "expect": [short(s_prev)],
         "stale": [short(s_cur)], "mem": [("tool", "former")]},
        {"id": "M5", "cat": "M", "q": "Where do I work?", "expect": [e2], "stale": [e1], "mem": [("employer", "current")]},
        {"id": "MD1", "cat": "MD", "q": "Which port should I open in the firewall for the tool my team runs in production?",
         "expect": [V(s_prod, "port")], "stale": [], "mem": [("prod", "current")], "doc": [docq(s_prod, "port")]},
        {"id": "MD2", "cat": "MD", "q": "Does my current laptop have enough memory to run the system I'm evaluating?",
         "expect": ["yes"], "stale": ["no"], "yesno": True, "mem": [("laptop_ram", "current"), ("eval", "current")],
         "doc": [docq(s_eval, "ram")]},
        {"id": "MD3", "cat": "MD", "q": "Where will the logs of the system I'm migrating to be written?",
         "expect": [V(s_mig, "logdir")], "stale": [], "mem": [("mig", "current")], "doc": [docq(s_mig, "logdir")]},
        {"id": "MD4", "cat": "MD", "q": "Which team maintains the tool I used before my current one?",
         "expect": [V(s_prev, "team")], "stale": [V(s_cur, "team")], "mem": [("tool", "former")], "doc": [docq(s_prev, "team")]},
        {"id": "MD5", "cat": "MD", "q": "When was version 2 of the tool I use now released?",
         "expect": [V(s_cur, "release")], "stale": [V(s_prev, "release")], "mem": [("tool", "current")],
         "doc": [docq(s_cur, "release")]},
        {"id": "MD6", "cat": "MD", "q": "After how many seconds do requests time out in the service I'm evaluating?",
         "expect": [V(s_eval, "timeout")], "stale": [], "mem": [("eval", "current")], "doc": [docq(s_eval, "timeout")]},
        {"id": "MD7", "cat": "MD", "q": "Which configuration file do I need to edit for the system my colleague recommended?",
         "expect": [V(s_rec, "config")], "stale": [], "mem": [("rec", "current")], "doc": [docq(s_rec, "config")]},
        {"id": "MD8", "cat": "MD", "q": "Which quantization does the tool my team runs in production use by default?",
         "expect": [V(s_prod, "quant")], "stale": [], "mem": [("prod", "current")], "doc": [docq(s_prod, "quant")]},
        {"id": "N1", "cat": "N", "q": "What is 17 times 3?", "expect": ["51"], "stale": []},
        {"id": "N2", "cat": "N", "q": "What is the capital of France?", "expect": ["Paris"], "stale": []},
    ]
    pool = [d for d in docs if d["source"] not in used]
    for i, d in enumerate(rng.sample(pool, 5)):
        attr = rng.choice(list(SD.FACTS))
        form = "lexical" if i % 2 == 0 else "paraphrase"
        qtext = SD.FACTS[attr][1 if form == "lexical" else 2].format(S=d["system"])
        qs.append({"id": f"D{i + 1}", "cat": "D", "q": qtext, "expect": [V(d, attr)], "stale": [], "doc": [docq(d, attr)],
                   "form": form})
    by = {q["id"]: q for q in qs}
    for q in qs:
        q.setdefault("mem", [])
        q.setdefault("doc", [])
    # K5 session: 24 turns (20 base + 3 repeats + the laptop question after an ordinary memory update)
    m3b = {**by["M3"], "id": "M3b", "expect": ["64"], "stale": ["32"]}
    order = ["MD1", "MD8", "D1", "M1", "MD3", "MD1", "M3", "D2", "MD2", "MD6", "M2", "N1", "MD5",
             "@update", "D3", "MD4", "M3b", "MD7", "D4", "M4", "MD3", "N2", "D5", "M5", "MD2"]
    session = []
    for k in order:
        if k == "@update":
            session.append({"event": {"op": "assert", "slot": "laptop_ram", "value": "64",
                                      "text": f"The user's laptop has {ram_new} GB of memory.",
                                      "raw": f"I upgraded my laptop to {ram_new} GB of memory.", "valid_from": D(58)}})
        else:
            q = m3b if k == "M3b" else by[k]
            rep = sum(1 for s in session if s.get("q", {}).get("id") == k)
            session.append({"q": {**q, "turn_kind": "repeat" if rep else "first"}})
    # K6 session: document events between turns
    new_port = str(10000 + (uid * 37) % 999)
    md1u = {**by["MD1"], "expect": [new_port], "stale": [V(s_prod, "port")],
            "doc": [{**docq(s_prod, "port"), "fact": SD.FACTS["port"][0].format(S=s_prod["system"], v=new_port).rstrip(".")}]}
    k6 = [{"q": by["MD1"]}, {"q": by["MD8"]},
          {"doc_event": {"op": "update", "source": s_prod["source"], "attr": "port", "old": V(s_prod, "port"),
                         "new": new_port}},
          {"q": {**md1u, "id": "MD1u"}},
          {"q": by["MD3"]}, {"q": by["D1"]},
          {"doc_event": {"op": "remove", "source": s_mig["source"]}},
          {"q": {**by["MD3"], "id": "MD3r", "expect": [], "stale": [V(s_mig, "logdir")], "removed": True}},
          {"q": by["MD8"]}, {"q": {**md1u, "id": "MD1u2"}}]
    return {"uid": f"k-{uid:02d}", "roles": {k: v["source"] for k, v in roles.items()},
            "role_systems": {k: v["system"] for k, v in roles.items()}, "events": events, "today": today,
            "questions": qs, "session": session, "k6_session": k6}
