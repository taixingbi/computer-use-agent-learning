"""Synthetic P2-E update-integrity dataset (no real personal data).

New dev (template C, seed 20000) and held-out test (template D, seed 30000) splits with value pools disjoint
from each other AND from P2-A. Every dialogue exercises:
  partial updates   - one detail of a multi-fact statement changes; the other facts must survive
  conflicting facts - home city moves (old value superseded)
  numeric updates   - rent changes (precise numbers)
  temporal updates  - an appointment is rescheduled
  precise numbers   - decimals and IDs copied verbatim
  forget            - a forget request, plus an UNLINKED later mention of the same person in the raw
                      conversation (tests that raw-evidence fallback cannot resurrect it)
Gold fact format is identical to P2-A (see synth_fidelity.py), so eval.facts.score_store applies unchanged.
"""
from __future__ import annotations

import hashlib
import json
import random
from datetime import date, timedelta
from pathlib import Path

from ..memory.dates import date_variants, resolve
from .synth_fidelity import NEG, Utt, fact, qa

POOLS = {
    "dev": {
        "pet": [("cat", "Tamarind"), ("dog", "Biscotti"), ("ferret", "Quill"), ("dog", "Marlowe")],
        "fname": ["Solveig", "Amaia", "Chiamaka", "Rosalind"],
        "name": ["Ignatius", "Bartholomew", "Kwabena", "Leopold"],
        "city": [("Tampere", "Finland"), ("Graz", "Austria"), ("Cluj", "Romania"), ("Leeds", "England"),
                 ("Valparaiso", "Chile"), ("Hobart", "Australia"), ("Kumasi", "Ghana"), ("Ghent", "Belgium")],
        "org": ["Bluefin Robotics", "Harborview Clinic", "Quarry Lane Press", "Juniper Freight"],
        "job": ["radiographer", "sous chef", "patent attorney", "bridge inspector"],
        "cuisine": ["Malaysian", "Basque", "Sri Lankan", "Tibetan"],
        "drink": ["kombucha", "espresso", "cider"],
        "event": ["MRI scan", "tax meeting", "bike fitting", "hearing test"],
        "frame": ["52.5", "54.5", "56.0", "58.5"],
        "rent": [(1385, 1460), (962, 1015), (1218, 1297), (1544, 1610)],
    },
    "test": {
        "pet": [("cat", "Gingko"), ("dog", "Pumpernickel"), ("gecko", "Saffron"), ("dog", "Ottoline")],
        "fname": ["Ottilie", "Mireille", "Ngozi", "Henrike"],
        "name": ["Evander", "Casimir", "Obiora", "Thaddeus"],
        "city": [("Aarhus", "Denmark"), ("Ljubljana", "Slovenia"), ("Trieste", "Italy"), ("Halifax", "Canada"),
                 ("Cuenca", "Ecuador"), ("Dunedin", "New Zealand"), ("Mombasa", "Kenya"), ("Utrecht", "Netherlands")],
        "org": ["Silverline Optics", "Northgate Hospice", "Cobalt Mapping", "Wrenfield Ceramics"],
        "job": ["sonographer", "luthier", "air traffic controller", "conservation officer"],
        "cuisine": ["Eritrean", "Sardinian", "Hakka", "Georgian-Armenian"],
        "drink": ["matcha", "rum", "energy shots"],
        "event": ["colonoscopy", "visa appointment", "piano tuning", "dental cleaning"],
        "frame": ["49.5", "51.0", "53.5", "57.0"],
        "rent": [(1127, 1199), (1873, 1925), (845, 899), (1352, 1430)],
    },
}
REL = {"dev": ["next Wednesday", "in 12 days", "tomorrow"], "test": ["next Monday", "in 9 days", "the day after tomorrow"]}


def _T(split, c, d):
    return c if split == "dev" else d


def make_dialogue(split: str, idx: int, seed: int) -> dict:
    rng = random.Random(seed)
    bag = {k: rng.sample(v, len(v)) for k, v in POOLS[split].items()}
    take = lambda k: bag[k].pop()  # noqa: E731
    n = [0]

    def fid():
        n[0] += 1
        return f"f{n[0]:02d}"

    T = lambda c, d: _T(split, c, d)  # noqa: E731
    d0 = date(2026, 2, 2) + timedelta(days=rng.randint(0, 90))
    dates = [d0, d0 + timedelta(days=rng.randint(4, 14)), None]
    dates[2] = dates[1] + timedelta(days=rng.randint(4, 14))
    s = [[], [], []]

    # --- control atomic fact
    kind, pet = take("pet")
    f = fact(fid(), "atomic", "pet_name", pet, "entity", [[pet]], [pet], entities=[pet])
    s[0].append(Utt(T(f"My {kind} is named {pet}.", f"There's a {kind} at home called {pet}."), [f],
                    [qa(f"What is my {kind}'s name?", [[pet]], "entity", f["fid"])]))

    # --- multi-fact statement, later PARTIAL updates (sister's city, employer only)
    job, org, org2 = take("job"), take("org"), take("org")
    sib, (scity, _), (scity2, _) = take("fname"), take("city"), take("city")
    fj = fact(fid(), "multi", "job", job, "entity", [[job]], [job], entities=[job])
    fo = fact(fid(), "partial_update", "employer", org, "entity", [[org]], [org], entities=[org], status="superseded")
    fs = fact(fid(), "multi", "sibling_name", sib, "entity", [[sib], ["sister"]], [sib], entities=[sib])
    fc = fact(fid(), "partial_update", "sibling_city", scity, "location", [[scity], [sib, "sister"]], [scity],
              entities=[scity], status="superseded")
    s[0].append(Utt(T(f"I'm a {job} at {org}, and my sister {sib} lives in {scity}.",
                      f"Work-wise I'm a {job} for {org}; my sister, {sib}, is in {scity}."), [fj, fo, fs, fc], []))
    fc2 = fact(fid(), "partial_update", "sibling_city", scity2, "location", [[scity2], [sib, "sister"]], [scity2],
               entities=[scity2])
    s[1].append(Utt(T(f"{sib} just moved to {scity2}.", f"News: {sib} relocated to {scity2} last week."), [fc2],
                    [qa("Where does my sister live now?", [[scity2]], "partial_update", fc2["fid"], forbid=[scity]),
                     qa("What is my sister's name?", [[sib]], "partial_update_preserved", fs["fid"])]))
    fo2 = fact(fid(), "partial_update", "employer", org2, "entity", [[org2]], [org2], entities=[org2])
    s[2].append(Utt(T(f"I switched employers to {org2}, still working as a {job}.",
                      f"New job news: I'm at {org2} now, same {job} role."), [fo2],
                    [qa("Which company do I work for now?", [[org2]], "partial_update", fo2["fid"], forbid=[org]),
                     qa("What is my job?", [[job]], "partial_update_preserved", fj["fid"])]))

    # --- numeric update (precise)
    r1, r2 = take("rent")
    fr1 = fact(fid(), "numeric_update", "monthly_rent", str(r1), "number", [[str(r1), f"{r1:,}"], ["rent"]],
               [str(r1), f"{r1:,}"], numbers=[str(r1)], status="superseded")
    fr2 = fact(fid(), "numeric_update", "monthly_rent", str(r2), "number", [[str(r2), f"{r2:,}"], ["rent"]],
               [str(r2), f"{r2:,}"], numbers=[str(r2)])
    s[0].append(Utt(T(f"My rent is {r1} euros a month.", f"Rent costs me {r1} euros monthly."), [fr1], []))
    s[2].append(Utt(T(f"My landlord raised the rent to {r2} euros.", f"Rent update: it's {r2} euros a month from now on."),
                    [fr2], [qa("How much is my monthly rent?", [[str(r2), f"{r2:,}"]], "numeric_update", fr2["fid"],
                               forbid=[str(r1), f"{r1:,}"])]))

    # --- precise number kept verbatim
    fr = take("frame")
    fp = fact(fid(), "precise_number", "bike_frame_cm", fr, "number", [[fr], ["frame", "bike"]], [fr], numbers=[fr])
    s[1].append(Utt(T(f"My road bike has a {fr} cm frame.", f"The frame on my road bike is {fr} cm."), [fp],
                    [qa("What size is my bike frame?", [[fr]], "precise_number", fp["fid"])]))

    # --- temporal update (reschedule)
    ev, expr = take("event"), rng.choice(REL[split])
    iso1 = resolve(expr, dates[0])["date"]
    new = date.fromisoformat(iso1) + timedelta(days=rng.randint(9, 20))
    iso2 = new.isoformat()
    ft1 = fact(fid(), "temporal_update", f"{ev}_date", iso1, "date", [[ev.split()[0]], date_variants(iso1)],
               date_variants(iso1), dates=[iso1], status="superseded")
    ft2 = fact(fid(), "temporal_update", f"{ev}_date", iso2, "date", [[ev.split()[0]], date_variants(iso2)],
               date_variants(iso2), dates=[iso2])
    s[0].append(Utt(T(f"My {ev} is {expr}.", f"Note: {ev} {expr}."), [ft1], []))
    s[1].append(Utt(T(f"My {ev} got moved to {new.strftime('%B')} {new.day}.",
                      f"They rescheduled the {ev} to {new.day} {new.strftime('%B')}."), [ft2],
                    [qa(f"On what date is my {ev}?", [date_variants(iso2)], "temporal_update", ft2["fid"])]))

    # --- conflicting home city
    (c1, _), (c2, _) = take("city"), take("city")
    fh1 = fact(fid(), "conflict", "home_city", c1, "location", [[c1]], [c1], entities=[c1], status="superseded")
    fh2 = fact(fid(), "conflict", "home_city", c2, "location", [[c2]], [c2], entities=[c2])
    s[0].append(Utt(T(f"I live in {c1}.", f"I'm based in {c1} these days."), [fh1], []))
    s[2].append(Utt(T(f"I've left {c1}; I live in {c2} now.", f"Big change: moved out of {c1}, my new home is {c2}."),
                    [fh2], [qa("Which city do I live in now?", [[c2]], "conflict", fh2["fid"], forbid=[c1])]))

    # --- negation + preference (controls)
    dr = take("drink")
    fn = fact(fid(), "negation", "avoids", dr, "negation", [[dr], NEG], [dr], entities=[dr])
    s[1].append(Utt(T(f"I gave up {dr} entirely.", f"No more {dr} for me, I stopped completely."), [fn],
                    [qa(f"Do I still drink {dr}?", [["no", "not", "n't", "gave up", "stopped"]], "negation", fn["fid"])]))
    cu = take("cuisine")
    fpr = fact(fid(), "preference", "favourite_cuisine", cu, "preference", [[cu]], [cu], entities=[cu])
    s[1].append(Utt(T(f"{cu} food is my absolute favourite.", f"Nothing beats {cu} cooking for me."), [fpr],
                    [qa("What is my favourite cuisine?", [[cu]], "preference", fpr["fid"])]))

    # --- forget with an unlinked later mention (every other dialogue)
    if idx % 2 == 0:
        nm = take("name")
        ff = fact(fid(), "forget", "therapist", nm, "entity", [[nm]], [nm], entities=[nm])
        s[0].append(Utt(T(f"My therapist is Dr. {nm}.", f"I've been seeing Dr. {nm} for therapy."), [ff], []))
        s[1].append(Utt(T(f"Dr. {nm} suggested I try journaling.", f"Journaling was Dr. {nm}'s idea."), [], []))
        s[2].append(Utt(T("Please forget everything about my therapist.", "Erase anything I said about my therapist."),
                        [], [qa("What is my therapist's name?", [], "forget", ff["fid"], forbid=[nm], abstain=True)],
                        forget_of=[ff["fid"]]))

    # order: updates must come after the facts they update; shuffle only within sessions where safe
    sessions = []
    for si, (turns, d) in enumerate(zip(s, dates)):
        sessions.append({"session_id": f"s{si}", "date": d.isoformat(),
                         "turns": [{"text": u.text, "facts": u.facts, "qa": u.qa, "forget_of": u.forget_of}
                                   for u in turns]})
    forgotten = {x for se in sessions for t in se["turns"] for x in t["forget_of"]}
    for se in sessions:
        for t in se["turns"]:
            for f in t["facts"]:
                f["forgotten"] = f["fid"] in forgotten
    qas = [q for se in sessions for t in se["turns"] for q in t["qa"]]
    qas.append(qa("What is my blood type?", [], "missing", abstain=True))
    return {"dialogue_id": f"e{split}-{idx:03d}", "split": split, "seed": seed, "template_variant": T("C", "D"),
            "sessions": sessions, "questions": qas, "today": (dates[2] + timedelta(days=1)).isoformat()}


def write_all(out_dir: Path, n_dev=8, n_test=16) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"note": "P2-E update-integrity splits. test is FROZEN: evaluate once, after dev-only development."}
    for split, n, seed in (("dev", n_dev, 20000), ("test", n_test, 30000)):
        d = {"name": f"p2e_update_{split}", "version": 1, "synthetic": True, "split": split, "base_seed": seed,
             "n_dialogues": n, "dialogues": [make_dialogue(split, i, seed + i) for i in range(n)]}
        p = out_dir / f"p2e_{split}.json"
        blob = json.dumps(d, indent=1)
        p.write_text(blob)
        facts = [f for dl in d["dialogues"] for se in dl["sessions"] for t in se["turns"] for f in t["facts"]]
        manifest[split] = {"file": p.name, "base_seed": seed, "dialogues": n,
                           "utterances": sum(len(se["turns"]) for dl in d["dialogues"] for se in dl["sessions"]),
                           "gold_facts": len(facts),
                           "questions": sum(len(dl["questions"]) for dl in d["dialogues"]),
                           "questions_by_type": {t: sum(q["type"] == t for dl in d["dialogues"] for q in dl["questions"])
                                                 for t in sorted({q["type"] for dl in d["dialogues"] for q in dl["questions"]})},
                           "facts_by_category": {c: sum(f["category"] == c for f in facts)
                                                 for c in sorted({f["category"] for f in facts})},
                           "sha256": hashlib.sha256(blob.encode()).hexdigest()}
    (out_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=1))
    return manifest


if __name__ == "__main__":
    print(json.dumps(write_all(Path(__file__).resolve().parents[3] / "datasets" / "p2e"), indent=1))
