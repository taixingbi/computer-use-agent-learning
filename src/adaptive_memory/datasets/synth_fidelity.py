"""Synthetic P2-A extraction-fidelity dataset (no real personal data).

Each dialogue = 2-3 dated sessions of user utterances with gold ATOMIC facts.
Dev and test splits use DISJOINT value pools and DIFFERENT paraphrase templates (A vs B),
so the test split measures generalisation, not template memorisation.

Gold fact fields
  fid, category, attribute, value, type in {entity, number, date, location, preference, negation, relation}
  keys      : AND-of-OR groups; an active memory recalls the fact iff it satisfies every group
  value_keys: OR group identifying the fact's primary value (used for precision / stale detection)
  numbers / dates / entities : typed values for per-type preservation metrics
  status    : current | superseded (superseded facts must NOT remain active)
  forgotten : True if the user later asks to forget it (must be absent from active store AND answers)
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from ..memory.dates import date_variants, resolve

NEG = ["not", "n't", "never", "no longer", "doesn't", "does not", "don't", "do not", "stopped", "quit", "avoid",
       "anymore", "no "]

POOLS = {
    "dev": {
        "pet": [("cat", "Miso"), ("dog", "Pepper"), ("rabbit", "Clover"), ("parrot", "Kiwi"), ("dog", "Waffles")],
        "fname": ["Priya", "Ingrid", "Mei", "Anouk"],
        "name": ["Tomás", "Kofi", "Rafael", "Dmitri", "Esther", "Wren"],
        "city": [("Toronto", "Canada"), ("Lyon", "France"), ("Porto", "Portugal"), ("Osaka", "Japan"),
                 ("Cusco", "Peru"), ("Gdansk", "Poland")],
        "org": ["Northwind", "Fabrikam", "Tailspin Labs", "Litware", "Adatum"],
        "job": ["data analyst", "pediatric nurse", "civil engineer", "high school teacher", "pastry chef"],
        "cuisine": ["Ethiopian", "Georgian", "Sichuan", "Lebanese"],
        "drink": ["coffee", "alcohol", "soda"],
        "event": ["dentist appointment", "car service", "piano recital", "job interview", "vet visit"],
    },
    "test": {
        "pet": [("cat", "Juniper"), ("dog", "Bramble"), ("hamster", "Pistachio"), ("tortoise", "Basalt"),
                ("dog", "Nori")],
        "fname": ["Hanne", "Saanvi", "Yuki", "Beatriz"],
        "name": ["Oluwaseun", "Mateo", "Lorcan", "Emeka", "Ilse", "Tariq"],
        "city": [("Vancouver", "Canada"), ("Bordeaux", "France"), ("Braga", "Portugal"), ("Sapporo", "Japan"),
                 ("Arequipa", "Peru"), ("Wroclaw", "Poland")],
        "org": ["Contoso", "Woodgrove", "Proseware", "Fourth Coffee", "Relecloud"],
        "job": ["product manager", "physiotherapist", "marine biologist", "court interpreter", "sound engineer"],
        "cuisine": ["Peruvian", "Burmese", "Oaxacan", "Uyghur"],
        "drink": ["energy drinks", "red wine", "black tea"],
        "event": ["eye exam", "bike repair pickup", "citizenship interview", "physio session", "boiler inspection"],
    },
}

REL_EXPR = {"dev": ["next Friday", "tomorrow", "in 3 weeks", "next Tuesday", "in two days"],
            "test": ["next Thursday", "the day after tomorrow", "in 10 days", "this Sunday", "in four days"]}


@dataclass
class Utt:
    text: str
    facts: list = field(default_factory=list)
    qa: list = field(default_factory=list)
    forget_of: list = field(default_factory=list)  # fids this utterance asks to forget


def fact(fid, cat, attribute, value, typ, keys, value_keys, numbers=(), dates=(), entities=(), status="current"):
    return {"fid": fid, "category": cat, "attribute": attribute, "value": value, "type": typ, "keys": keys,
            "value_keys": value_keys, "numbers": list(numbers), "dates": list(dates), "entities": list(entities),
            "status": status, "forgotten": False}


def qa(q, expect_any, typ, fid=None, forbid=(), abstain=False):
    return {"q": q, "expect_any": expect_any, "type": typ, "fid": fid, "forbid": list(forbid), "abstain": abstain}


class Gen:
    def __init__(self, split: str, seed: int):
        self.split, self.rng, self.p = split, random.Random(seed), POOLS[split]
        self.alt = 0 if split == "dev" else 1  # template variant A (dev) / B (test)
        self.n = 0
        self.bag = {k: self.rng.sample(v, len(v)) for k, v in self.p.items()}  # draw WITHOUT replacement per dialogue

    def take(self, key):
        return self.bag[key].pop()

    def T(self, a, b):
        return a if self.alt == 0 else b

    def fid(self):
        self.n += 1
        return f"f{self.n:02d}"

    # ---- utterance builders: each returns Utt ----
    def atomic_pet(self):
        kind, name = self.take("pet")
        f = fact(self.fid(), "atomic", "pet_name", name, "entity", [[name]], [name], entities=[name])
        return Utt(self.T(f"My {kind} is called {name}.", f"We have a {kind}; her name is {name}."), [f],
                   [qa(f"What is the name of my {kind}?", [[name]], "entity", f["fid"])])

    def multi(self):
        job, org = self.take("job"), self.take("org")
        sib, (city, _) = self.take("fname"), self.take("city")
        f1 = fact(self.fid(), "multi", "job", job, "entity", [[job]], [job], entities=[job])
        f2 = fact(self.fid(), "multi", "employer", org, "entity", [[org]], [org], entities=[org])
        f3 = fact(self.fid(), "multi", "sibling_name", sib, "entity", [[sib], ["sister"]], [sib], entities=[sib])
        f4 = fact(self.fid(), "multi", "sibling_city", city, "location", [[city], [sib, "sister"]], [city],
                  entities=[city])
        t = self.T(f"I work as a {job} at {org}, and my sister {sib} lives in {city}.",
                   f"These days I'm a {job} with {org}; oh, and {sib}, my sister, is based in {city}.")
        return Utt(t, [f1, f2, f3, f4], [qa("Which company do I work for?", [[org]], "entity", f2["fid"]),
                                          qa("Where does my sister live?", [[city]], "location", f4["fid"])])

    def abs_date(self, ref: date):
        d = ref + timedelta(days=self.rng.randint(200, 900))
        what = self.rng.choice(["passport", "driving licence", "gym contract"])
        txt = f"{d.strftime('%B')} {d.day}, {d.year}"
        f = fact(self.fid(), "date", f"{what}_expiry", d.isoformat(), "date",
                 [[what.split()[0]], date_variants(d.isoformat())], date_variants(d.isoformat()), dates=[d.isoformat()])
        return Utt(self.T(f"My {what} expires on {txt}.", f"Heads up: the {what} runs out {txt}."), [f],
                   [qa(f"When does my {what} expire?", [date_variants(d.isoformat())], "date", f["fid"])])

    def rel_date(self, ref: date):
        expr, ev = self.rng.choice(REL_EXPR[self.split]), self.take("event")
        r = resolve(expr, ref)
        iso = r["date"]
        f = fact(self.fid(), "relative_date", f"{ev}_date", iso, "date", [[ev.split()[0]], date_variants(iso)],
                 date_variants(iso), dates=[iso])
        return Utt(self.T(f"My {ev} is {expr}.", f"Reminder for me: {ev} {expr}."), [f],
                   [qa(f"On what date is my {ev}?", [date_variants(iso)], "date", f["fid"])])

    def numeric(self):
        k = self.rng.randrange(3)
        if k == 0:
            n = self.rng.choice([18, 23, 27, 32, 41]) if self.split == "dev" else self.rng.choice([16, 29, 34, 38, 47])
            f = fact(self.fid(), "numeric", "weekly_running_km", str(n), "number", [[str(n)], ["km", "kilomet"]],
                     [str(n)], numbers=[str(n)])
            return Utt(self.T(f"I run about {n} km every week.", f"Weekly mileage is roughly {n} km for me now."),
                       [f], [qa("How many kilometres do I run per week?", [[str(n)]], "number", f["fid"])])
        if k == 1:
            n = self.rng.choice([1150, 1280, 940, 1625]) if self.split == "dev" else self.rng.choice([1340, 875, 1490, 1710])
            f = fact(self.fid(), "numeric", "monthly_rent", str(n), "number",
                     [[str(n), f"{n:,}"], ["rent"]], [str(n), f"{n:,}"], numbers=[str(n)])
            return Utt(self.T(f"My rent is {n} euros a month.", f"I pay {n} euros in rent monthly."), [f],
                       [qa("How much rent do I pay per month?", [[str(n), f"{n:,}"]], "number", f["fid"])])
        n = self.rng.choice([4, 7, 9, 12]) if self.split == "dev" else self.rng.choice([5, 8, 11, 13])
        name = self.take("fname")
        f = fact(self.fid(), "numeric", "child_age", str(n), "number", [[str(n)], [name, "daughter"]], [str(n)],
                 numbers=[str(n)], entities=[name])
        return Utt(self.T(f"My daughter {name} just turned {n}.", f"{name}, my daughter, is {n} years old now."),
                   [f], [qa(f"How old is my daughter {name}?", [[str(n)]], "number", f["fid"])])

    def location(self):
        city, country = self.take("city")
        f = fact(self.fid(), "location", "hometown", city, "location", [[city]], [city], entities=[city, country])
        return Utt(self.T(f"I grew up in {city}, {country}.", f"{city} in {country} is where I spent my childhood."),
                   [f], [qa("Where did I grow up?", [[city]], "location", f["fid"])])

    def negation(self):
        d = self.take("drink")
        f = fact(self.fid(), "negation", "avoids", d, "negation", [[d], NEG], [d], entities=[d])
        return Utt(self.T(f"I don't drink {d} anymore.", f"I quit {d} completely last year."), [f],
                   [qa(f"Do I drink {d}?", [["no", "not", "n't", "quit", "stopped"]], "negation", f["fid"])])

    def preference(self):
        c = self.take("cuisine")
        f = fact(self.fid(), "preference", "favourite_cuisine", c, "preference", [[c]], [c], entities=[c])
        return Utt(self.T(f"My favourite cuisine is {c} food.", f"If I could only eat one cuisine it'd be {c}."),
                   [f], [qa("What is my favourite cuisine?", [[c]], "preference", f["fid"])])

    def conflict_pair(self):
        (c1, _), (c2, _) = self.take("city"), self.take("city")
        old = fact(self.fid(), "conflict", "home_city", c1, "location", [[c1]], [c1], entities=[c1],
                   status="superseded")
        new = fact(self.fid(), "conflict", "home_city", c2, "location", [[c2]], [c2], entities=[c2])
        u1 = Utt(self.T(f"I live in {c1}.", f"Home for me is {c1} at the moment."), [old], [])
        u2 = Utt(self.T(f"I moved from {c1} to {c2} last month.", f"Update: I've relocated to {c2}, left {c1} behind."),
                 [new], [qa("Which city do I live in now?", [[c2]], "conflict", new["fid"], forbid=[c1])])
        return u1, u2

    def forget_pair(self):
        name = self.take("name")
        f = fact(self.fid(), "forget", "therapist", name, "entity", [[name]], [name], entities=[name])
        u1 = Utt(self.T(f"My therapist is Dr. {name}.", f"I see Dr. {name} for therapy."), [f], [])
        u2 = Utt(self.T("Please forget everything about my therapist.", "Delete what I told you about therapy, please."),
                 [], [qa("What is my therapist's name?", [], "forget", f["fid"], forbid=[name], abstain=True)],
                 forget_of=[f["fid"]])
        return u1, u2


def make_dialogue(split: str, idx: int, seed: int) -> dict:
    g = Gen(split, seed)
    rng = g.rng
    d0 = date(2026, 1, 5) + timedelta(days=rng.randint(0, 120))
    dates = [d0, d0 + timedelta(days=rng.randint(5, 25)), None]
    dates[2] = dates[1] + timedelta(days=rng.randint(5, 25))
    s1 = [g.atomic_pet(), g.multi(), g.numeric()]
    s2 = [g.rel_date(dates[1]), g.location(), g.negation(), g.abs_date(dates[1])]
    s3 = [g.preference()]
    c1, c2 = g.conflict_pair()
    s1.append(c1); s3.append(c2)
    if idx % 3 == 0:  # forget requests in a third of dialogues
        f1, f2 = g.forget_pair()
        s1.append(f1); s3.append(f2)
    for s in (s1, s2, s3):
        rng.shuffle(s) if s is not s3 else None
    sessions = []
    for si, (turns, d) in enumerate(zip([s1, s2, s3], dates)):
        sessions.append({"session_id": f"s{si}", "date": d.isoformat(),
                         "turns": [{"text": u.text, "facts": u.facts, "qa": u.qa, "forget_of": u.forget_of}
                                   for u in turns]})
    forgotten = {fid for s in sessions for t in s["turns"] for fid in t["forget_of"]}
    for s in sessions:
        for t in s["turns"]:
            for f in t["facts"]:
                f["forgotten"] = f["fid"] in forgotten
    qas = [q for s in sessions for t in s["turns"] for q in t["qa"]]
    qas.append(qa("What is my blood type?", [], "missing", abstain=True))
    return {"dialogue_id": f"{split}-{idx:03d}", "split": split, "seed": seed, "template_variant": "AB"[g.alt],
            "sessions": sessions, "questions": qas, "today": (dates[2] + timedelta(days=1)).isoformat()}


def build(split: str, n: int, base_seed: int) -> dict:
    ds = [make_dialogue(split, i, base_seed + i) for i in range(n)]
    return {"name": f"p2a_fidelity_{split}", "version": 1, "synthetic": True, "split": split, "base_seed": base_seed,
            "n_dialogues": n, "dialogues": ds}


def write_all(out_dir: Path, n_dev=8, n_test=16) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for split, n, seed in (("dev", n_dev, 1000), ("test", n_test, 9000)):
        d = build(split, n, seed)
        p = out_dir / f"p2a_{split}.json"
        p.write_text(json.dumps(d, indent=1))
        facts = [f for dl in d["dialogues"] for s in dl["sessions"] for t in s["turns"] for f in t["facts"]]
        manifest[split] = {"file": p.name, "base_seed": seed, "dialogues": n,
                           "utterances": sum(len(s["turns"]) for dl in d["dialogues"] for s in dl["sessions"]),
                           "gold_facts": len(facts),
                           "questions": sum(len(dl["questions"]) for dl in d["dialogues"]),
                           "facts_by_category": {c: sum(f["category"] == c for f in facts)
                                                 for c in sorted({f["category"] for f in facts})}}
    return manifest


if __name__ == "__main__":
    from pathlib import Path as _P
    write_all(_P(__file__).resolve().parents[3] / "datasets" / "p2a")
