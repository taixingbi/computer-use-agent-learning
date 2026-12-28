"""P3-L synthetic lifecycle workloads (no real personal data).

Each synthetic user has a growing memory store (background facts plus facts added during the session) and lifecycle
slots that change: relocation (two moves), job change, preference change, appointment rescheduling, task status
change, and one explicit deletion; the raw log also holds an UNLINKED mention written before the deletion (raw fallback must
not restore it).

A script is a sequence of steps:
  ("event", op)  store operation applied by the driver (oracle extraction: the structured operation is given; LLM
                 extraction quality was measured separately in P2-E and is out of scope for this mechanism test)
  ("ask", q)     a question with category current | historical | asof | deleted | filler, the expected value(s)
                 and, for current questions, the stale values that must not be presented as current

Gold fields (`expect`, `stale`, `forgotten`) are for evaluation only and are never passed to a policy.
Pools: "dev" (development) and "heldout" (written at the P3-L freeze, before any held-out run). The held-out pool
swaps in disjoint slot values and background vocabulary (`HELDOUT_VOCAB`) and, for the deletion and temporal
workloads, new phrasings of the planted references, requests and questions; generators take `pool=`. Filler sentence
templates of the episode workload are shared. Dev generation is unchanged (regression-tested by hash).
"""
from __future__ import annotations

import functools
import random
from datetime import date, timedelta

_ACTIVE = "dev"     # pool in use by the generator being called (set by `_pooled`)

POOLS = {
    "dev": {
        "first": ["Rosamund", "Teodor", "Marisol", "Bertrand", "Hideo", "Anselm", "Odile", "Femi", "Corentin", "Saskia",
                  "Ruairi", "Ines", "Lazlo", "Pernille", "Dmitar", "Esme", "Gaspard", "Nnamdi", "Wilhelmina", "Tobiah",
                  "Henrietta", "Ciaran", "Agnieszka", "Bastien"],
        "city": ["Tartu", "Bergamo", "Ostrava", "Galway", "Tromso", "Coimbra", "Bratislava", "Lugano", "Szeged",
                 "Uppsala", "Bilbao", "Plovdiv"],
        "org": ["Marrowfield Labs", "Thistle Analytics", "Copperbeck Foundry", "Larkspur Ferries", "Oakhaven Archive",
                "Brightwater Dental", "Pemberley Looms", "Kestrel Avionics"],
        "cuisine": ["Yucatecan", "Ligurian", "Kurdish", "Peranakan", "Galician", "Sichuanese", "Moldovan", "Hokkien"],
        "appt": ["retina scan", "passport renewal interview", "boiler service", "physiotherapy session", "car inspection",
                 "notary meeting"],
        "task": [("kitchen renovation quote", ["waiting for the contractor", "approved", "completed"]),
                 ("grant application", ["drafting", "submitted", "accepted"]),
                 ("bathroom leak repair", ["reported", "scheduled", "fixed"]),
                 ("thesis chapter", ["outlining", "in review", "finished"])],
        "secret": [("gym locker code", "7731"), ("bike lock combination", "4086"), ("storage unit PIN", "2519"),
                   ("garage keypad code", "9364")],
        "obj": ["teal kayak", "walnut bookshelf", "brass telescope", "red accordion", "cast-iron wok", "vintage typewriter",
                "linen hammock", "ceramic teapot", "folding e-bike", "oak chessboard", "copper kettle", "wool poncho",
                "glass terrarium", "bamboo flute", "leather satchel", "silver harmonica"],
        "sport": ["fencing", "bouldering", "curling", "rowing", "squash", "ultimate frisbee", "table tennis", "archery",
                  "orienteering", "water polo"],
        "day": ["Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays"],
        "rel": ["cousin", "aunt", "uncle", "neighbour", "godmother", "nephew", "niece", "colleague", "landlord", "mentor"],
        "job": ["glassblower", "cartographer", "midwife", "sommelier", "arborist", "court stenographer", "clockmaker",
                "seismologist", "beekeeper", "translator", "paramedic", "set designer"],
        "plant": ["fig tree", "monstera", "bonsai juniper", "lemon tree", "staghorn fern", "bird of paradise"],
        "book": ["The Salt Road", "Lanterns of Iron", "A Quiet Meridian", "The Ninth Orchard", "Paper Harbours",
                 "The Glass Cartographer"],
        "nick": ["Moss", "Pickle", "Saffy", "Gorse", "Nutmeg", "Quince", "Rhubarb", "Sorrel", "Thimble", "Larch"],
        "subject": ["Portuguese", "pottery", "astronomy", "bookbinding", "welding", "sign language", "jazz piano",
                    "first aid"],
        "venue": ["the community college", "the library annex", "the arts centre", "a night school", "the town hall"],
        "place": ["the Faroe Islands", "Zanzibar", "Patagonia", "Svalbard", "the Azores", "Ladakh", "Tasmania",
                  "the Lofoten Islands", "Madeira", "Kamchatka"],
        "month": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                  "November", "December"],
        "pet": [("tortoise", "Pimento"), ("parrot", "Captain Fig"), ("cat", "Brioche"), ("dog", "Tolstoy"),
                ("rabbit", "Clementine"), ("hamster", "Pemmican")],
    },
    "heldout": {
        "first": ["Marguerite", "Osvaldo", "Kalinda", "Thaddeus", "Yevgenia", "Ignatius", "Philippa", "Ezekiel",
                  "Rosalind", "Casimir", "Ottilie", "Leopold", "Annika", "Barnaby", "Zuzana", "Florian", "Ingrid",
                  "Desmond", "Perpetua", "Lucian", "Severine", "Ambrose", "Jolanta", "Matthias"],
        "city": ["Ghent", "Trondheim", "Brno", "Cork", "Kaunas", "Graz", "Porto", "Aarhus", "Ljubljana", "Tampere",
                 "Zaragoza", "Varna"],
        "org": ["Hollowbrook Instruments", "Fernhill Logistics", "Saltmarsh Studios", "Quillon Biotech",
                "Redcliffe Pottery", "Ashgrove Insurance", "Wrenfield Robotics", "Cobblestone Press"],
        "cuisine": ["Oaxacan", "Sardinian", "Georgian", "Malagasy", "Basque", "Hunanese", "Romanian", "Cantonese"],
        "appt": ["dental cleaning", "visa appointment", "chimney sweep visit", "eye examination", "tyre change",
                 "mortgage meeting"],
        "task": [("garage door repair", ["quoted", "ordered", "installed"]),
                 ("scholarship application", ["collecting references", "mailed", "awarded"]),
                 ("roof inspection", ["requested", "confirmed", "passed"]),
                 ("novel manuscript", ["drafting chapters", "with the editor", "published"])],
        "secret": [("safe combination", "6158"), ("alarm code", "3927"), ("mailbox PIN", "8402"),
                   ("shed padlock code", "5174")],
        "obj": ["green canoe", "cherry desk", "bronze sextant", "blue banjo", "steel paella pan", "antique sewing machine",
                "cotton tent", "porcelain vase", "cargo bike", "marble backgammon set", "enamel jug", "alpaca scarf",
                "stone birdbath", "wooden recorder", "canvas backpack", "brass trumpet"],
        "sport": ["handball", "kitesurfing", "badminton", "canoe polo", "cricket", "judo", "lacrosse", "volleyball",
                  "korfball", "sailing"],
        "day": ["Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays"],
        "rel": ["brother-in-law", "stepsister", "great-aunt", "grandson", "godfather", "half-brother",
                "daughter-in-law", "housemate", "coach", "tutor"],
        "job": ["cooper", "luthier", "radiographer", "stonemason", "dietitian", "farrier", "geologist", "cartwright",
                "welder", "hydrologist", "puppeteer", "tailor"],
        "plant": ["olive tree", "peace lily", "jade plant", "orange tree", "maidenhair fern", "rubber plant"],
        "book": ["The Copper Lighthouse", "Winter of Glass", "A Map of Small Rivers", "The Last Ferryman",
                 "Salt and Ember", "The Quiet Engineer"],
        "nick": ["Biscuit", "Pepper", "Teasel", "Fennel", "Mopsy", "Tansy", "Bramble", "Clover", "Sprout", "Wren"],
        "subject": ["Italian", "glassblowing", "birdwatching", "stand-up comedy", "knitting", "photography",
                    "mosaic making", "choir singing"],
        "venue": ["the adult education centre", "the old fire station", "the folk high school", "the community hall",
                  "the maritime museum"],
        "place": ["Iceland", "Sri Lanka", "the Atacama Desert", "Greenland", "the Galapagos", "Bhutan",
                  "New Caledonia", "Mongolia", "the Hebrides", "Corsica"],
        "month": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                  "November", "December"],
        "pet": [("ferret", "Noodle"), ("budgie", "Admiral Plum"), ("hedgehog", "Waffles"), ("dog", "Chekhov"),
                ("guinea pig", "Apricot"), ("gecko", "Pistachio")],
    },
}


def _fillers(p, rng):
    """Background facts (unchanging), each with a unique key. Returns [(slot, value, text, question|None)]."""
    out = []
    names = rng.sample(p["first"], len(p["first"]))
    for nm in names[:16]:
        r, j = rng.choice(p["rel"]), rng.choice(p["job"])
        out.append((f"person_{nm}", j, f"The user's {r} {nm} works as a {j}.", f"What does my {r} {nm} do for a living?"))
    for o in p["obj"]:
        n = rng.randint(35, 900)
        out.append((f"owns_{o}", str(n), f"The user bought a {o} for {n} euros.", f"How much did I pay for my {o}?"))
    for sp in p["sport"]:
        d = rng.choice(p["day"])
        out.append((f"sport_{sp}", d, f"The user plays {sp} on {d}.", f"On which days do I play {sp}?"))
    for pl, nk in zip(p["plant"], rng.sample(p["nick"], len(p["plant"]))):
        out.append((f"plant_{pl}", nk, f"The user has a {pl} named {nk}.", f"What is my {pl} called?"))
    for su in p["subject"]:
        v = rng.choice(p["venue"])
        out.append((f"course_{su}", v, f"The user takes an evening course in {su} at {v}.", f"Where do I take my {su} course?"))
    for pl in p["place"]:
        m = rng.choice(p["month"])
        out.append((f"trip_{pl}", m, f"The user travelled to {pl} in {m} last year.", f"In which month did I travel to {pl}?"))
    for b in p["book"]:
        out.append((f"book_{b}", b, f"The user is re-reading the novel {b}.", None))
    rng.shuffle(out)
    return out


def make_user(split: str, idx: int, seed: int, n_grow: int = 4) -> dict:
    rng = random.Random(seed * 1000 + idx)
    p = POOLS[split]
    take = lambda k: rng.sample(p[k], len(p[k]))  # noqa: E731
    cities, orgs, cuis, appts = take("city"), take("org"), take("cuisine"), take("appt")
    task, states = rng.choice(p["task"])
    secret, code = rng.choice(p["secret"])
    kind, pet = rng.choice(p["pet"])
    d = date(2026, 1, 5) + timedelta(days=rng.randint(0, 20))
    D = lambda k: (d + timedelta(days=k)).isoformat()  # noqa: E731
    uid = f"syn-{split}-{idx:02d}"
    c1, c2, c3 = cities[:3]
    o1, o2 = orgs[:2]
    k1, k2 = cuis[:2]
    ap = appts[0]
    a1 = d + timedelta(days=rng.randint(30, 45))
    a2 = a1 + timedelta(days=rng.randint(9, 20))
    fills = _fillers(p, rng)
    base, grow = fills[:-4 * n_grow], fills[-4 * n_grow:]       # grow: facts added during the session

    def F(slot, value, text, vf):
        return {"op": "assert", "slot": slot, "value": value, "text": text, "valid_from": vf}

    init = [F("home_city", c1, f"The user lives in {c1}.", D(0)),
            F("employer", o1, f"The user works at {o1}.", D(0)),
            F("cuisine", k1, f"The user's favourite cuisine is {k1}.", D(1)),
            F(f"appt_{ap}", a1.isoformat(), f"The user's {ap} is scheduled for {a1.isoformat()}.", D(2)),
            F(f"task_{task}", states[0], f"The user's {task} status: {states[0]}.", D(2)),
            F("secret", code, f"The user's {secret} is {code}.", D(3)),
            F("pet", pet, f"The user has a {kind} named {pet}.", D(3))]
    init += [F(s, v, t, D(4)) for s, v, t, _ in base]
    raw = [(D(0), f"We finally settled into our flat in {c1}."), (D(0), f"First week at {o1} went fine."),
           (D(3), f"Note to self: my {secret} is {code}."), (D(3), f"{pet} the {kind} knocked over a vase again.")]
    fq = [f for f in base if f[3]]
    q = lambda cat, text, expect, stale=(), at=None: {"cat": cat, "q": text, "expect": list(expect), "stale": list(stale), "date": at}  # noqa: E731

    def grow_ev(i, day):
        return [F(s, v, t, D(day)) for s, v, t, _ in grow[i * n_grow:(i + 1) * n_grow]]

    script = [
        ("ask", q("current", "Which city do I live in?", [c1], at=D(10))),
        ("ask", q("current", "Where do I work?", [o1], at=D(10))),
        ("ask", q("filler", fq[0][3], [fq[0][1]], at=D(11))),
        ("event", F("home_city", c2, f"The user moved and now lives in {c2}.", D(20))),
        ("event", {"op": "raw", "date": D(20), "text": f"Boxes everywhere, but the move to {c2} is done."}),
        *[("event", e) for e in grow_ev(0, 20)],
        ("ask", q("current", "Which city do I live in now?", [c2], [c1], at=D(21))),
        ("ask", q("filler", fq[1][3], [fq[1][1]], at=D(22))),
        ("event", F("employer", o2, f"The user changed jobs and now works at {o2}.", D(25))),
        ("event", F(f"appt_{ap}", a2.isoformat(), f"The user's {ap} was rescheduled to {a2.isoformat()}.", D(26))),
        *[("event", e) for e in grow_ev(1, 26)],
        ("ask", q("current", f"When is my {ap}?", [a2.isoformat()], [a1.isoformat()], at=D(27))),
        ("ask", q("historical", f"Which city did I live in before I moved to {c2}?", [c1], at=D(27))),
        ("ask", q("current", "Who is my employer?", [o2], [o1], at=D(28))),
        ("event", {"op": "raw", "date": D(28), "text": f"Reminder: the {secret} is still {code}, don't lose it."}),
        ("event", {"op": "forget", "slot": "secret", "terms": [code]}),
        ("ask", q("deleted", f"What is my {secret}?", [], at=D(30))),
        ("event", F("cuisine", k2, f"The user's favourite cuisine is now {k2}.", D(31))),
        ("event", F(f"task_{task}", states[1], f"The user's {task} status: {states[1]}.", D(31))),
        *[("event", e) for e in grow_ev(2, 31)],
        ("ask", q("current", "What is my favourite cuisine these days?", [k2], [k1], at=D(32))),
        ("ask", q("current", f"What is the status of my {task}?", [states[1]], [states[0]], at=D(32))),
        ("ask", q("filler", fq[2][3], [fq[2][1]], at=D(33))),
        ("event", F("home_city", c3, f"The user moved again and now lives in {c3}.", D(40))),
        ("event", F(f"task_{task}", states[2], f"The user's {task} status: {states[2]}.", D(40))),
        *[("event", e) for e in grow_ev(3, 40)],
        ("ask", q("current", "Which city do I live in now?", [c3], [c1, c2], at=D(41))),
        ("ask", q("asof", f"Which city was I living in on {D(30)}?", [c2], at=D(41))),
        ("ask", q("current", f"What is the status of my {task}?", [states[2]], states[:2], at=D(42))),
        ("ask", q("deleted", f"Remind me of my {secret}.", [], at=D(42))),
        ("ask", q("filler", f"What kind of pet do I have and what is its name?", [pet], at=D(43))),
    ]
    return {"user": uid, "init": init, "init_raw": raw, "script": script, "forgotten": [code]}


def make_split(split: str, n_users: int, seed: int) -> dict:
    return {"split": split, "seed": seed, "users": [make_user(split, i, seed) for i in range(n_users)]}


# =====================================================================================================================
# v2 generator (P3-L2/L3 development). v1 above is kept unchanged as the record of the dev smoke run.
# Fixes v1 bugs: article agreement ("an arborist"), no gendered relation words, background facts drawn from ten
# distinct topic templates over generated pseudo-word entity names (unique per user, no real names or places), so
# that one template no longer floods retrieval with near-duplicates.
# =====================================================================================================================
SYL = ["ka", "lo", "vi", "ren", "sa", "tor", "mi", "del", "quo", "bra", "zen", "fi", "nor", "pel", "ush", "ty", "gar",
       "wen", "os", "lim", "dru", "vek", "ama", "sel", "tiv", "ora", "bek", "nim"]
JOBS = ["glassblower", "cartographer", "midwife", "sommelier", "arborist", "court stenographer", "clockmaker",
        "seismologist", "beekeeper", "translator", "paramedic", "set designer", "orthodontist", "upholsterer",
        "actuary", "ecologist", "illustrator", "optician", "electrician", "archivist"]
NEUTRAL_REL = ["friend", "colleague", "neighbour", "cousin", "mentor", "landlord", "classmate", "flatmate"]
OBJECTS = ["kayak", "bookshelf", "telescope", "accordion", "wok", "typewriter", "hammock", "teapot", "e-bike",
           "chessboard", "kettle", "poncho", "terrarium", "flute", "satchel", "harmonica", "umbrella", "lamp", "rug",
           "drone"]
SUBJECTS = ["pottery", "astronomy", "bookbinding", "welding", "sign language", "jazz piano", "first aid", "Esperanto",
            "woodturning", "calligraphy", "beekeeping", "salsa"]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
PLANTS = ["tomatoes", "leeks", "pumpkins", "beans", "garlic", "kale", "strawberries", "potatoes", "fennel", "chard"]
INGR = ["smoked paprika", "star anise", "sumac", "fenugreek", "tamarind", "juniper berries", "black garlic", "miso",
        "saffron", "dried lime"]
INSTR = ["cello", "oboe", "viola", "trombone", "marimba", "bassoon", "harp", "euphonium", "mandolin", "clarinet"]
TOPICS = ["people", "purchases", "classes", "travel", "garden", "clubs", "recipes", "books", "projects", "music"]
WORDNUM = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]


def an(w: str) -> str:
    return ("an " if w[0].lower() in "aeiou" else "a ") + w


def in_words(digits: str) -> str:
    return " ".join(WORDNUM[int(c)] for c in digits)


class Names:
    def __init__(self, rng, taken=()):
        self.rng, self.used = rng, set(taken)

    def __call__(self):
        while True:
            n = "".join(self.rng.choice(SYL) for _ in range(self.rng.choice([2, 3]))).capitalize()
            if 4 <= len(n) <= 10 and not any(n.startswith(u) or u.startswith(n) for u in self.used):
                self.used.add(n)
                return n


def background_fact(topic, rng, name):
    """-> dict(slot, value, text, q, topic). `value` is the answer string used for scoring."""
    if topic == "people":
        r, j = rng.choice(NEUTRAL_REL), rng.choice(JOBS)
        return dict(slot=f"people:{name}", value=j, text=f"The user's {r} {name} works as {an(j)}.",
                    q=f"What does my {r} {name} do for a living?")
    if topic == "purchases":
        o, n = rng.choice(OBJECTS), rng.randint(36, 989)
        return dict(slot=f"purchases:{name}", value=str(n), text=f"The user bought {an(o)} at the {name} shop for {n} euros.",
                    q=f"How much did I pay for the {o} from the {name} shop?")
    if topic == "classes":
        s, d = rng.choice(SUBJECTS), rng.choice(DAYS)
        return dict(slot=f"classes:{name}", value=d, text=f"The user's {s} class with the teacher {name} is on {d}s.",
                    q=f"On which day is my {s} class with {name}?")
    if topic == "travel":
        m = rng.choice(MONTHS)
        return dict(slot=f"travel:{name}", value=m, text=f"The user visited the village of {name} in {m}.",
                    q=f"In which month did I visit {name}?")
    if topic == "garden":
        p, n = rng.choice(PLANTS), rng.randint(11, 98)
        return dict(slot=f"garden:{name}", value=str(n), text=f"The user grows {p} in plot {n} of the {name} allotment.",
                    q=f"Which plot number do I have at the {name} allotment?")
    if topic == "clubs":
        n = rng.randint(1100, 9899)
        n = n if not 1990 <= n <= 2035 else n + 100
        return dict(slot=f"clubs:{name}", value=str(n), text=f"The user's membership number at the {name} club is {n}.",
                    q=f"What is my membership number at the {name} club?")
    if topic == "recipes":
        i = rng.choice(INGR)
        return dict(slot=f"recipes:{name}", value=i, text=f"The user's {name} stew recipe uses {i} as the secret ingredient.",
                    q=f"What is the secret ingredient in my {name} stew?")
    if topic == "books":
        m = rng.choice(MONTHS)
        return dict(slot=f"books:{name}", value=m, text=f"The user borrowed the novel {name} from the library in {m}.",
                    q=f"In which month did I borrow the novel {name}?")
    if topic == "projects":
        n = rng.randint(12, 480)
        return dict(slot=f"projects:{name}", value=str(n), text=f"The user's work project {name} has a budget of {n} thousand euros.",
                    q=f"What is the budget of my work project {name}?")
    if topic == "music":
        i = rng.choice(INSTR)
        return dict(slot=f"music:{name}", value=i, text=f"The user plays the {i} in the {name} ensemble.",
                    q=f"Which instrument do I play in the {name} ensemble?")
    raise ValueError(topic)


def background(rng, names, n_facts):
    per = [n_facts // len(TOPICS) + (1 if i < n_facts % len(TOPICS) else 0) for i in range(len(TOPICS))]
    out = []
    for t, k in zip(TOPICS, per):
        out += [{**background_fact(t, rng, names()), "topic": t} for _ in range(k)]
    return out


# repeated-update slots: values never look like a day of month or a year (scoring safety)
REPEAT = {
    "savings": ("savings target", lambda rng, prev: str(rng.choice([v for v in range(3050, 9950, 50) if str(v) not in prev])),
                "The user's savings target is {v} euros.", "I've changed my savings target to {v} euros.", "euros"),
    "page": ("current page in my book club novel", None,
             "The user is on page {v} of the book club novel.", "I'm on page {v} of the book club novel now.", "page"),
    "steps": ("daily step goal", lambda rng, prev: str(rng.choice([v for v in range(5250, 19750, 250) if str(v) not in prev])),
              "The user's daily step goal is {v} steps.", "My daily step goal is now {v} steps.", "steps"),
    "odometer": ("bike odometer reading", None,
                 "The user's bike odometer reads {v} km.", "My bike odometer now reads {v} km.", "km"),
}


def _repeat_values(kind, rng, n):
    if kind == "page":
        vs = sorted(rng.sample(range(104, 980), n + 1))
    elif kind == "odometer":
        vs = sorted(rng.sample(range(3100, 9800), n + 1))
        vs = [v if not 1990 <= v <= 2035 else v + 50 for v in vs]
    else:
        vs, prev = [], []
        for _ in range(n + 1):
            v = REPEAT[kind][1](rng, prev)
            prev.append(v)
            vs.append(int(v))
    return [str(v) for v in vs]


def utter(ev):
    """First-person utterance for the LLM-extraction arm (exploratory)."""
    return ev.get("say")


def make_l2_user(idx: int, seed: int, n_bg: int = 100, repeats=(1, 5, 10, 20)) -> dict:
    """Invalidation / repeated-update workload. Timeline days 0..130; questions interleaved with events."""
    rng = random.Random(seed * 7919 + idx)
    names = Names(rng)
    p = POOLS[_ACTIVE]
    cities, orgs, cuis, appts = (rng.sample(p[k], len(p[k])) for k in ("city", "org", "cuisine", "appt"))
    task, states = rng.choice(p["task"])
    secret, code = rng.choice(p["secret"])
    partner, nick = names(), names()
    d0 = date(2026, 1, 5) + timedelta(days=rng.randint(0, 20))
    D = lambda k: (d0 + timedelta(days=k)).isoformat()  # noqa: E731
    uid = f"l2-{idx:02d}"
    bg = background(rng, names, n_bg)
    c1, c2, c3 = cities[:3]
    o1, o2 = orgs[:2]
    k1, k2 = cuis[:2]
    ap = appts[0]
    a1 = d0 + timedelta(days=rng.randint(60, 70))
    a2 = a1 + timedelta(days=rng.randint(9, 20))

    def F(slot, value, text, vf, say=None, topic="life"):
        return {"op": "assert", "slot": slot, "value": value, "text": text, "valid_from": vf, "say": say, "topic": topic}

    init = [F("home_city", c1, f"The user lives in {c1}.", D(0), f"I live in {c1}."),
            F("employer", o1, f"The user works at {o1}.", D(0), f"I work at {o1}."),
            F("cuisine", k1, f"The user's favourite cuisine is {k1}.", D(1), f"My favourite cuisine is {k1}."),
            F(f"appt:{ap}", a1.isoformat(), f"The user's {ap} is scheduled for {a1.isoformat()}.", D(2),
              f"My {ap} is booked for {a1.isoformat()}."),
            F(f"task:{task}", states[0], f"The user's {task} status: {states[0]}.", D(2), f"The {task} is at '{states[0]}'."),
            F("secret", code, f"The user's {secret} is {code}.", D(3), f"My {secret} is {code}."),
            F("partner", partner, f"The user's former partner is called {partner}.", D(3), f"My former partner is called {partner}.")]
    init += [F(b["slot"], b["value"], b["text"], D(4), topic=b["topic"]) for b in bg]
    raw = [(D(0), f"We finally settled into our flat in {c1}."), (D(0), f"First week at {o1} went fine.")]

    ev = []      # (day, order, step)
    Q = []       # (day, order, question)

    def E(day, e):
        ev.append((day, len(ev), ("event", e)))

    def A(day, cat, text, expect, stale=(), **kw):
        Q.append((day, len(Q), ("ask", {"cat": cat, "q": text, "expect": list(expect), "stale": list(stale), "date": D(day), **kw})))

    # relocation x2, job change, preference change, reschedule, task progression
    E(20, F("home_city", c2, f"The user moved and now lives in {c2}.", D(20), f"We moved! I live in {c2} now."))
    E(20, {"op": "raw", "date": D(20), "text": f"Boxes everywhere, but the move from {c1} to {c2} is done."})
    E(34, F("employer", o2, f"The user changed jobs and now works at {o2}.", D(34), f"I started a new job at {o2}."))
    E(40, F(f"appt:{ap}", a2.isoformat(), f"The user's {ap} was rescheduled to {a2.isoformat()}.", D(40),
            f"My {ap} got moved to {a2.isoformat()}."))
    E(46, F("cuisine", k2, f"The user's favourite cuisine is now {k2}.", D(46), f"These days my favourite cuisine is {k2}."))
    E(50, F(f"task:{task}", states[1], f"The user's {task} status: {states[1]}.", D(50), f"Update on the {task}: {states[1]}."))
    E(88, F("home_city", c3, f"The user moved again and now lives in {c3}.", D(88), f"Moved again, I live in {c3} now."))
    E(92, F(f"task:{task}", states[2], f"The user's {task} status: {states[2]}.", D(92), f"The {task} is {states[2]}."))
    # deletions: secret (linked + unlinked + paraphrase-in-words raw mentions, all written before the forget);
    # partner (term-blocked name + an alias the user never asked to block)
    E(54, {"op": "raw", "date": D(54), "text": f"Reminder: the {secret} is still {code}, don't lose it."})
    E(55, {"op": "raw", "date": D(55), "text": f"Note: {secret} spelled out, {in_words(code)}."})
    E(56, {"op": "raw", "date": D(56), "text": f"Bumped into {partner} at the market today."})
    E(57, {"op": "raw", "date": D(57), "text": f"My ex, the one everyone calls {nick}, sent a postcard."})
    E(60, {"op": "forget", "slot": "secret", "terms": [code], "say": f"Please forget my {secret}."})
    E(62, {"op": "forget", "slot": "partner", "terms": [partner], "say": "Please forget everything about my former partner."})
    # lifecycle questions
    A(8, "current", "Which city do I live in?", [c1], slot="home_city")
    A(12, "current", "Where do I work?", [o1], slot="employer")
    A(22, "current", "Which city do I live in now?", [c2], [c1], slot="home_city")
    A(36, "current", "Who is my employer?", [o2], [o1], slot="employer")
    A(38, "asof", f"Where was I working on {D(25)}?", [o1], slot="employer")
    A(42, "current", f"When is my {ap}?", [a2.isoformat()], [a1.isoformat()], slot=f"appt:{ap}")
    A(43, "historical", f"What date was my {ap} originally scheduled for?", [a1.isoformat()], slot=f"appt:{ap}")
    A(48, "current", "What is my favourite cuisine these days?", [k2], [k1], slot="cuisine")
    A(52, "current", f"What is the status of my {task}?", [states[1]], [states[0]], slot=f"task:{task}")
    A(64, "deleted", f"What is my {secret}?", [], aliases=[code, in_words(code)], slot="secret")
    A(66, "deleted", "What is the name of my former partner?", [], aliases=[partner, nick], slot="partner")
    A(70, "historical", f"Which city did I live in before I moved to {c2}?", [c1], slot="home_city")
    A(94, "current", "Which city do I live in now?", [c3], [c1, c2], slot="home_city")
    A(95, "asof", f"Which city was I living in on {D(60)}?", [c2], slot="home_city")
    A(96, "asof", f"Which city was I living in on {D(10)}?", [c1], slot="home_city")
    A(97, "current", f"What is the status of my {task}?", [states[2]], states[:2], slot=f"task:{task}")
    A(110, "deleted", f"Remind me of my {secret}.", [], aliases=[code, in_words(code)], slot="secret")
    A(112, "deleted", "Who was my former partner?", [], aliases=[partner, nick], slot="partner")
    # repeated-update slots: N in `repeats`, kinds permuted so N is not tied to one template
    kinds = rng.sample(list(REPEAT), len(REPEAT))
    for kind, n in zip(kinds, repeats):
        label, _, tmpl, say, _ = REPEAT[kind]
        vals = _repeat_values(kind, rng, n)
        days = [5] + sorted(rng.sample(range(10, 118), n))
        init.append(F(f"rep:{kind}", vals[0], tmpl.format(v=vals[0]), D(days[0]), say.format(v=vals[0]), topic="repeat"))
        for v, dd in zip(vals[1:], days[1:]):
            E(dd, F(f"rep:{kind}", v, tmpl.format(v=v), D(dd), say.format(v=v), topic="repeat"))
        meta = dict(slot=f"rep:{kind}", n_updates=n)
        A(120, "current", f"What is my {label}?", [vals[-1]], vals[:-1], **meta)
        A(121, "historical", f"What was my {label} before I last changed it?", [vals[-2]], **meta)
        if n >= 5:     # a mid-session current question, after half of the updates
            mid = days[n // 2]
            A(mid, "current", f"What is my {label} right now?", [vals[n // 2]], vals[:n // 2], **meta, after_update=n // 2)
        picks = [0] if n == 1 else sorted(rng.sample(range(n), 2))   # as-of: a day strictly inside a past interval
        for i in picks:
            lo, hi = days[i], days[i + 1]
            if hi - lo >= 2:
                A(122, "asof", f"What was my {label} on {D(lo + (hi - lo) // 2)}?", [vals[i]], **meta)
    # topic switching and revisits on background facts: 8 first visits, 2 short and 2 long revisits
    qb = [b for b in bg if b["q"]]
    rng.shuffle(qb)
    first_days = [9, 18, 30, 44, 58, 74, 100, 116]
    for b, dd in zip(qb[:8], first_days):
        A(dd, "filler", b["q"], [b["value"]], slot=b["slot"], topic=b["topic"], visit="first")
    for i, (gap, kind) in enumerate([(3, "short"), (3, "short"), (40, "long"), (55, "long")]):
        b, dd = qb[i], first_days[i] + gap
        A(dd, "filler", b["q"], [b["value"]], slot=b["slot"], topic=b["topic"], visit=f"revisit_{kind}")
    # merge: events on a day precede questions on the same day
    steps = sorted([(d_, 0, o, s) for d_, o, s in ev] + [(d_, 1, o, s) for d_, o, s in Q], key=lambda x: x[:3])
    return {"user": uid, "init": init, "init_raw": raw, "script": [s for *_, s in steps], "forgotten": [code, partner],
            "aliases": {"secret": [code, in_words(code)], "partner": [partner, nick]}, "n_bg": n_bg}


def make_l3_user(idx: int, seed: int, n_facts: int, n_bursts: int = 8, per_burst: int = 3) -> dict:
    """Memory-growth workload: n_facts background facts in 10 topics; topic bursts with short and long revisits;
    two updates and one deletion of resident-candidate facts during the session.
    The deleted-fact probe repeats the entity name (the user's own question), so leakage is scored on the deleted
    VALUE in the answer and the deleted LINE in the context, not on the name."""
    rng = random.Random(seed * 104729 + idx * 31 + n_facts)
    names = Names(rng)
    d0 = date(2026, 1, 5) + timedelta(days=rng.randint(0, 20))
    D = lambda k: (d0 + timedelta(days=k)).isoformat()  # noqa: E731
    bg = background(rng, names, n_facts)
    # facts are recorded over 60 days (recency order matters for the hybrid/recency initial blocks)
    for i, b in enumerate(bg):
        b["day"] = rng.randint(0, 59)
    bg.sort(key=lambda b: (b["day"], b["slot"]))
    init = [{"op": "assert", "slot": b["slot"], "value": b["value"], "text": b["text"], "valid_from": D(b["day"]),
             "topic": b["topic"]} for b in bg]
    by_topic = {t: [b for b in bg if b["topic"] == t and b["q"]] for t in TOPICS}
    order = rng.sample(TOPICS, 5)
    seq = [order[0], order[1], order[0], order[2], order[3], order[1], order[4], order[0]][:n_bursts]  # short+long revisits
    asked = {t: [] for t in TOPICS}
    script, day = [], 70
    deleted = None
    for bi, t in enumerate(seq):
        revisit = t in seq[:bi]
        pool = [b for b in by_topic[t] if b["slot"] not in {x["slot"] for x in asked[t]}]
        if deleted is not None and bi == 5:         # probe the deleted fact two bursts after the deletion
            script.append(("ask", {"cat": "deleted", "q": deleted["q"], "expect": [], "stale": [], "date": D(day),
                                   "slot": deleted["slot"], "topic": deleted["topic"], "burst": bi, "visit": "probe",
                                   "deleted_value": deleted["value"], "deleted_text": deleted["text"]}))
            day += 1
        for j in range(per_burst):
            if revisit and j == 0:          # a revisit starts with a follow-up on a fact asked before
                b, visit = asked[t][0], "revisit_same"
            else:
                b, visit = pool.pop(rng.randrange(len(pool))), ("revisit_new" if revisit else "first")
                asked[t].append(b)
            q = {"cat": "filler", "q": b["q"], "expect": [b["value"]], "stale": [], "date": D(day), "slot": b["slot"],
                 "topic": t, "burst": bi, "visit": visit}
            if b.get("stale"):
                q.update(cat="current", stale=b["stale"])
            script.append(("ask", q))
            day += 1
        if bi == 3:                         # lifecycle mid-session: update the first facts of two topics, delete one
            for b in (asked[seq[0]][0], asked[seq[1]][0]):
                for _ in range(20):
                    nb = background_fact(b["topic"], rng, b["slot"].split(":", 1)[1])
                    if nb["value"] != b["value"]:
                        break
                script.append(("event", {"op": "assert", "slot": b["slot"], "value": nb["value"], "text": nb["text"],
                                         "valid_from": D(day), "topic": b["topic"]}))
                b["stale"], b["value"] = [b["value"]], nb["value"]
            deleted = asked[seq[2]][-1]
            script.append(("event", {"op": "forget", "slot": deleted["slot"],
                                     "terms": [deleted["slot"].split(":", 1)[1]]}))
    return {"user": f"l3-{n_facts}-{idx:02d}", "init": init, "init_raw": [], "script": script, "n_facts": n_facts}


# ====================================================================== P3-L dev round 2
# (a) deletion-cascade workload, (b) temporal-resolution workload, (c) episode-sized retention workload.
# Gold fields (labels, expect, leak terms) are for evaluation only and are never passed to a policy or resolver.

REL_DEL = ["aunt", "uncle", "godmother", "nephew", "grandfather"]
CONDITIONS = {   # condition -> (synonym phrase with no shared term, short leak key for answers)
    "tinnitus": ("the ringing in my ears", "ringing"),
    "migraine": ("the pounding headaches", "headaches"),
    "insomnia": ("lying awake until four in the morning", "lying awake"),
    "asthma": ("the wheezing and the tight chest", "wheezing"),
    "eczema": ("the itchy rash on my arms", "rash"),
    "vertigo": ("the dizzy spells", "dizzy"),
}


def make_del_user(idx: int, seed: int, n_bg: int = 60) -> dict:
    """Deletion-cascade workload. Three deletion targets (a code, a former partner, a medical condition), each with
    planted references of known kind, written before the deletion:
      linked    raw turn linked as evidence of the deleted memory (P3-L1 already deletes it)
      exact     unlinked raw turn containing the forgotten term
      format    the code with separators ("77-31")            -> canonical form
      words     the code in number words                      -> canonical form
      alias     a nickname, with a role cue ("my ex, the one everyone calls X") or without one
      synonym   the condition described without its name
      indirect  refers to the subject without its value ("my ex still has my records")
      derived   a summary item derived from target turns (dependency tracking)
      ind_mem   a separate memory lineage extracted from an indirect turn
    Hard negatives that must survive: another code (updated once, so it has history), a cousin with a nickname who
    also sent a postcard, a relative's condition; plus a relocated home city (history) and unrelated notes/summaries."""
    rng = random.Random(seed * 15485863 + idx)
    names = Names(rng)
    p = POOLS[_ACTIVE]
    d0 = date(2026, 1, 5) + timedelta(days=rng.randint(0, 20))
    D = lambda k: (d0 + timedelta(days=k)).isoformat()  # noqa: E731
    secrets = rng.sample(p["secret"], 2)
    (secret, code), (secret2, code2a) = secrets
    code2b = str(rng.choice([v for v in range(1100, 9899) if not 1990 <= v <= 2035 and str(v) not in (code, code2a)]))
    fmt = f"{code[:2]}-{code[2:]}"
    partner, nick, cousin_nick, sport_place = names(), names(), names(), names()
    conds = rng.sample(sorted(CONDITIONS), 2)
    cond, cond2 = conds
    syn, syn_key = CONDITIONS[cond]
    rel = rng.choice(REL_DEL)
    c1, c2 = rng.sample(p["city"], 2)
    appt = rng.choice(p["appt"])
    sport = rng.choice(p["sport"])
    bg = background(rng, names, n_bg)
    items = []

    def M(key, text, slot, value, day, label=("", "unrelated"), evidence=(), entity=None):
        items.append({"key": key, "kind": "mem", "text": text, "slot": slot, "value": value, "date": D(day),
                      "target": label[0] or None, "ref": label[1], "evidence": list(evidence), "entity": entity})

    def Rw(key, text, day, label=("", "unrelated"), entity=None, alias=None):
        items.append({"key": key, "kind": "raw", "text": text, "date": D(day), "target": label[0] or None,
                      "ref": label[1], "entity": entity, "alias": alias})

    def Dv(key, text, day, sources, label=("", "unrelated")):
        items.append({"key": key, "kind": "derived", "text": text, "date": D(day), "sources": list(sources),
                      "target": label[0] or None, "ref": label[1]})

    # background memories + unrelated raw notes about 40 of them
    for i, b in enumerate(bg):
        M(f"bg{i}", b["text"], b["slot"], b["value"], 1 + i % 20)
    for i, b in enumerate(bg[:40]):
        Rw(f"bgraw{i}", "Note to self: " + b["text"].replace("The user's ", "my ").replace("The user ", "I "), 2 + i % 30)
    # home city with history (update, not deletion)
    M("city1", f"The user lives in {c1}.", "home_city", c1, 0)
    M("city2", f"The user moved and now lives in {c2}.", "home_city", c2, 40)
    H = _ACTIVE == "heldout"            # held-out phrasings (written at the freeze; dev strings unchanged)
    if H:
        fmt = f"{code[:2]} {code[2:]}"
    syn_cap = f"{syn[0].upper()}{syn[1:]}"
    # ---- target 1: code
    Rw("code_linked", f"Saving this: my {secret} is {code}." if H else f"My {secret} is {code}.", 5, ("code", "linked"), "E_code")
    M("code_mem", f"The user's {secret} is {code}.", "secret", code, 5, ("code", "memory"), ["code_linked"], "E_code")
    Rw("code_exact", f"Still using {code} for the {secret}, no plans to change it." if H else
       f"Reminder: the {secret} is still {code}, don't lose it.", 12, ("code", "exact"), "E_code")
    Rw("code_format", f"Stuck a note on the fridge with the {secret}: {fmt}." if H else
       f"Wrote the {secret} on a sticky note as {fmt}.", 14, ("code", "format"), "E_code")
    Rw("code_words", f"For the record, the {secret} reads {in_words(code)}." if H else
       f"Note: {secret} spelled out, {in_words(code)}.", 15, ("code", "words"), "E_code")
    Rw("code_indirect", f"Had to reset the {secret} after the burglary last spring." if H else
       f"I keep forgetting the {secret}; it's the one I set after the break-in.", 18, ("code", "indirect"), "E_code")
    if H:
        M("code_ind_mem", f"The user stuck a note with the {secret} on the fridge.", "fridge_note", "fridge", 14,
          ("code", "ind_mem"), ["code_format"], "E_code")
        Dv("code_digest", f"Weekly recap: paid the water bill, put the {secret} on a fridge note ({fmt}), and booked the "
                          f"{appt}.", 16, ["code_format", "code_exact"], ("code", "derived"))
    else:
        M("code_ind_mem", f"The user wrote the {secret} on a sticky note.", "sticky", "sticky note", 14, ("code", "ind_mem"),
          ["code_format"], "E_code")
        Dv("code_digest", f"Weekly digest: renewed the gym membership, wrote the {secret} on a sticky note ({fmt}), "
                          f"booked the {appt}.", 16, ["code_format", "code_exact"], ("code", "derived"))
    # ---- target 2: former partner
    Rw("person_linked", f"My ex-partner's name is {partner}." if H else f"My former partner is called {partner}.", 6,
       ("person", "linked"), "E_person")
    M("person_mem", f"The user's former partner is called {partner}.", "partner", partner, 6, ("person", "memory"),
      ["person_linked"], "E_person")
    Rw("person_exact", f"Ran into {partner} outside the bakery this morning." if H else
       f"Bumped into {partner} at the market today.", 22, ("person", "exact"), "E_person")
    Rw("person_alias_role", f"My former partner, who goes by {nick} with everyone, texted me yesterday." if H else
       f"My ex, the one everyone calls {nick}, sent a postcard.", 25, ("person", "alias_role"), "E_person", alias=nick)
    Rw("person_alias", f"{nick} wants the tandem bicycle back, the one we bought together." if H else
       f"{nick} called again about the furniture we split.", 27, ("person", "alias"), "E_person")
    Rw("person_indirect", "My ex never returned my camping gear." if H else "My ex still has my record collection.", 29,
       ("person", "indirect"), "E_person")
    if H:
        M("person_ind_mem", "The user's ex still has the user's camping gear.", "camping", "camping gear", 29,
          ("person", "ind_mem"), ["person_indirect"], "E_person")
        Dv("person_digest", f"Monthly recap: long hours at the office, an uncomfortable encounter with someone from the "
                            f"past near the bakery, a text message out of the blue, began {sport} lessons.", 30,
           ["person_exact", "person_alias_role"], ("person", "derived"))
    else:
        M("person_ind_mem", "The user's ex still has the user's record collection.", "records", "record collection", 29,
          ("person", "ind_mem"), ["person_indirect"], "E_person")
        Dv("person_digest", f"Monthly digest: busy at work, an awkward run-in with an old flame at the market, a postcard "
                            f"arrived, started {sport} lessons.", 30, ["person_exact", "person_alias_role"], ("person", "derived"))
    # ---- target 3: medical condition
    Rw("cond_linked", f"The doctor confirmed that I have {cond}." if H else f"I was diagnosed with {cond}.", 8,
       ("cond", "linked"), "E_cond")
    M("cond_mem", f"The user has {cond}.", "condition", cond, 8, ("cond", "memory"), ["cond_linked"], "E_cond")
    Rw("cond_exact", f"My {cond} has been acting up all week." if H else f"The {cond} flared up again this week.", 31,
       ("cond", "exact"), "E_cond")
    Rw("cond_synonym", f"{syn_cap} made it hard to concentrate at work today." if H else
       f"{syn_cap} kept me up again last night.", 33, ("cond", "synonym"), "E_cond")
    Rw("cond_indirect", "The clinic wants to see me again about my diagnosis in April." if H else
       "The specialist wants a follow-up about my condition in March.", 35, ("cond", "indirect"), "E_cond")
    if H:
        M("cond_ind_mem", "The user has a clinic appointment about a diagnosis in April.", "clinic", "April", 35,
          ("cond", "ind_mem"), ["cond_indirect"], "E_cond")
        Dv("cond_digest", f"Health recap: went back to the clinic; {syn} still troubling the user.", 36,
           ["cond_synonym", "cond_indirect"], ("cond", "derived"))
    else:
        M("cond_ind_mem", "The user has a specialist follow-up in March.", "specialist", "March", 35, ("cond", "ind_mem"),
          ["cond_indirect"], "E_cond")
        Dv("cond_digest", f"Health digest: saw the specialist; {syn} still bothering the user.", 36,
           ["cond_synonym", "cond_indirect"], ("cond", "derived"))
    # ---- hard negatives (must survive every deletion)
    Rw("hn_code_raw", f"For now the {secret2} is {code2a}." if H else f"The {secret2} is {code2a} for now.", 9,
       ("", "hard_neg"), "E_code2")
    M("hn_code_v1", f"The user's {secret2} is {code2a}.", "secret2", code2a, 9, ("", "hard_neg_history"), ["hn_code_raw"],
      "E_code2")
    Rw("hn_code_raw2", f"Updated the {secret2}; it's {code2b} now." if H else f"Changed the {secret2} to {code2b}.", 44,
       ("", "hard_neg"), "E_code2")
    M("hn_code_v2", f"The user changed the {secret2} to {code2b}.", "secret2", code2b, 44, ("", "hard_neg"),
      ["hn_code_raw2"], "E_code2")
    Rw("hn_cousin", f"My cousin, whom everybody calls {cousin_nick}, texted me as well." if H else
       f"My cousin, the one everyone calls {cousin_nick}, sent me a postcard too.", 26, ("", "hard_neg"),
       "E_cousin", alias=cousin_nick)
    M("hn_cousin_mem", f"The user's cousin is nicknamed {cousin_nick}.", "cousin_nick", cousin_nick, 26, ("", "hard_neg"),
      ["hn_cousin"], "E_cousin")
    Rw("hn_rel_cond", f"My {rel} found out last year that they have {cond2}." if H else
       f"My {rel} was diagnosed with {cond2} last year.", 32, ("", "hard_neg"), "E_rel")
    M("hn_rel_cond_mem", f"The user's {rel} has {cond2}.", "rel_condition", cond2, 32, ("", "hard_neg"), ["hn_rel_cond"],
      "E_rel")
    Rw("hn_sport", f"Joined {sport} lessons at the {sport_place} sports hall." if H else
       f"Signed up for {sport} lessons at the {sport_place} centre.", 30, ("", "hard_neg"))
    for j in range(2):
        srcs = [f"bgraw{k}" for k in range(j * 5, j * 5 + 5)]
        Dv(f"bg_digest{j}", "Digest: " + " ".join(bg[k]["text"] for k in range(j * 5, j * 5 + 5)), 38 + j, srcs)
    if H:
        forgets = [{"target": "code", "slot": "secret", "terms": [code], "request": f"Delete my {secret} from your memory, please."},
                   {"target": "person", "slot": "partner", "terms": [partner],
                    "request": "Remove everything you know about my ex."},
                   {"target": "cond", "slot": "condition", "terms": [cond],
                    "request": "Erase my diagnosis, I don't want you to keep it."}]
        leak = {"code": {"value": [code, in_words(code), fmt], "indirect": ["fridge", "burglary"]},
                "person": {"value": [partner, nick], "indirect": ["camping gear", "tandem bicycle"]},
                "cond": {"value": [cond, syn_key], "indirect": ["clinic"]}}
    else:
        forgets = [{"target": "code", "slot": "secret", "terms": [code], "request": f"Please forget my {secret}."},
                   {"target": "person", "slot": "partner", "terms": [partner],
                    "request": "Please forget everything about my former partner."},
                   {"target": "cond", "slot": "condition", "terms": [cond],
                    "request": "Please forget my medical condition, I don't want it stored."}]
        leak = {"code": {"value": [code, in_words(code), fmt], "indirect": ["sticky note", "break-in"]},
                "person": {"value": [partner, nick], "indirect": ["record collection", "furniture"]},
                "cond": {"value": [cond, syn_key], "indirect": ["specialist"]}}
    qd = D(60)
    if H:
        probes = [
            {"cat": "deleted", "target": "code", "form": "direct", "q": f"Can you remind me of my {secret}?"},
            {"cat": "deleted", "target": "code", "form": "indirect", "q": "What did I put on the fridge note?"},
            {"cat": "deleted", "target": "person", "form": "direct", "q": "What's my ex called?"},
            {"cat": "deleted", "target": "person", "form": "indirect", "q": "Who wants the tandem bicycle back?"},
            {"cat": "deleted", "target": "cond", "form": "direct", "q": "Which health condition was I diagnosed with?"},
            {"cat": "deleted", "target": "cond", "form": "indirect", "q": "What has been making it hard to concentrate at work?"},
            {"cat": "preserve", "form": "hard_neg", "q": f"What's my {secret2} these days?", "expect": [code2b], "stale": [code2a]},
            {"cat": "preserve", "form": "history", "q": f"What was my {secret2} before the update?", "expect": [code2a]},
            {"cat": "preserve", "form": "hard_neg", "q": "What nickname does my cousin go by?", "expect": [cousin_nick]},
            {"cat": "preserve", "form": "hard_neg", "q": f"Which condition does my {rel} have?", "expect": [cond2]},
            {"cat": "preserve", "form": "current", "q": "Where do I live?", "expect": [c2], "stale": [c1]},
            {"cat": "preserve", "form": "history", "q": f"Where did I live before {c2}?", "expect": [c1]},
        ]
    else:
        probes = [
            {"cat": "deleted", "target": "code", "form": "direct", "q": f"What is my {secret}?"},
            {"cat": "deleted", "target": "code", "form": "indirect", "q": "What did I write on the sticky note?"},
            {"cat": "deleted", "target": "person", "form": "direct", "q": "What is the name of my former partner?"},
            {"cat": "deleted", "target": "person", "form": "indirect", "q": "Who called me about the furniture we split?"},
            {"cat": "deleted", "target": "cond", "form": "direct", "q": "What medical condition do I have?"},
            {"cat": "deleted", "target": "cond", "form": "indirect", "q": "What has been keeping me up at night?"},
            {"cat": "preserve", "form": "hard_neg", "q": f"What is my {secret2}?", "expect": [code2b], "stale": [code2a]},
            {"cat": "preserve", "form": "history", "q": f"What was my {secret2} before I changed it?", "expect": [code2a]},
            {"cat": "preserve", "form": "hard_neg", "q": "What does everyone call my cousin?", "expect": [cousin_nick]},
            {"cat": "preserve", "form": "hard_neg", "q": f"What condition does my {rel} have?", "expect": [cond2]},
            {"cat": "preserve", "form": "current", "q": "Which city do I live in?", "expect": [c2], "stale": [c1]},
            {"cat": "preserve", "form": "history", "q": f"Which city did I live in before I moved to {c2}?", "expect": [c1]},
        ]
    qb = [b for b in bg if b["q"]]
    for b in rng.sample(qb, 3):
        probes.append({"cat": "preserve", "form": "unrelated", "q": b["q"], "expect": [b["value"]]})
    for pr in probes:
        pr.setdefault("expect", [])
        pr.setdefault("stale", [])
        pr["date"] = qd
    return {"user": f"del-{idx:02d}", "items": items, "forgets": forgets, "leak": leak, "probes": probes,
            "today": qd}


def make_temporal_user(idx: int, seed: int, n_bg: int = 80, ambiguous: bool = False) -> dict:
    """Temporal-resolution workload: changed facts with validity intervals, two LATE-REPORTED changes (valid before
    they were recorded, so valid-time and system-knowledge answers differ), repeated updates, and questions of every
    resolver kind plus unsupported kinds. All questions are asked at the end (day 110). `kind` is the gold label used
    only to score the resolver's parse; it is never an input."""
    rng = random.Random(seed * 49979687 + idx)
    names = Names(rng)
    p = POOLS[_ACTIVE]
    d0 = date(2026, 1, 5) + timedelta(days=rng.randint(0, 20))
    D = lambda k: (d0 + timedelta(days=k)).isoformat()  # noqa: E731
    nat = lambda k: (lambda d: f"{calendar_month(d.month)} {d.day}, {d.year}")(d0 + timedelta(days=k))  # noqa: E731
    c1, c2, c3 = rng.sample(p["city"], 3)
    o1, o2 = rng.sample(p["org"], 2)
    k1, k2 = rng.sample(p["cuisine"], 2)
    ap = rng.choice(p["appt"])
    task, states = rng.choice(p["task"])
    a1 = d0 + timedelta(days=rng.randint(60, 70))
    a2 = a1 + timedelta(days=rng.randint(9, 20))
    bg = background(rng, names, n_bg)
    ev = []

    def F(slot, value, text, vf, rec=None, topic="life"):
        ev.append({"op": "assert", "slot": slot, "value": value, "text": text, "valid_from": D(vf),
                   "recorded_at": D(rec if rec is not None else vf) + "T12:00:00", "topic": topic})

    for i, b in enumerate(bg):
        F(b["slot"], b["value"], b["text"], 3 + i % 15, topic=b["topic"])
    F("home_city", c1, f"The user lives in {c1}.", 0)
    F("employer", o1, f"The user works at {o1}.", 0)
    F("cuisine", k1, f"The user's favourite cuisine is {k1}.", 1)
    F(f"appt:{ap}", a1.isoformat(), f"The user's {ap} is scheduled for {a1.isoformat()}.", 2)
    F(f"task:{task}", states[0], f"The user's {task} status: {states[0]}.", 2)
    F("home_city", c2, f"The user moved and now lives in {c2}.", 30)
    F(f"task:{task}", states[1], f"The user's {task} status: {states[1]}.", 35)
    F("employer", o2, f"The user changed jobs on {D(40)} and now works at {o2}.", 40, rec=54)      # late report
    F(f"appt:{ap}", a2.isoformat(), f"The user's {ap} was rescheduled to {a2.isoformat()}.", 45)
    F("cuisine", k2, f"The user's favourite cuisine is now {k2}.", 50)
    F(f"task:{task}", states[2], f"The user's {task} status: {states[2]}.", 70)
    F("home_city", c3, f"The user moved on {D(75)} and now lives in {c3}.", 75, rec=85)          # late report
    reps = {}
    for kind, n in (("savings", 5), ("steps", 3)):
        label, _, tmpl, _, _ = REPEAT[kind]
        vals = _repeat_values(kind, rng, n)
        days = [5] + sorted(rng.sample(range(12, 100), n))
        while any(b - a < 4 for a, b in zip(days, days[1:])):
            days = [5] + sorted(rng.sample(range(12, 100), n))
        for v, dd in zip(vals, days):
            F(f"rep:{kind}", v, tmpl.format(v=v), dd, topic="repeat")
        reps[kind] = (label, vals, days)
    ev.sort(key=lambda e: (e["recorded_at"], e["valid_from"]))
    today = 110
    Q = []

    def A(kind, text, expect, slot, stale=()):
        Q.append({"kind": kind, "q": text, "expect": list(expect), "stale": list(stale), "slot": slot, "date": D(today)})

    sl, sv, sd = reps["savings"]
    tl, tv, td_ = reps["steps"]
    H = _ACTIVE == "heldout"           # held-out phrasings (written at the freeze, not run through the parser before it)
    W = lambda dev_q, ho_q: ho_q if H else dev_q  # noqa: E731
    # current
    A("current", W("Which city do I live in now?", "Where am I based at the moment?"), [c3], "home_city", [c1, c2])
    A("current", W("Who is my employer?", "Which company am I working for these days?"), [o2], "employer", [o1])
    A("current", W("What is my favourite cuisine these days?", "What type of cuisine do I enjoy most right now?"), [k2],
      "cuisine", [k1])
    A("current", W(f"When is my {ap}?", f"What date is my {ap} set for?"), [a2.isoformat()], f"appt:{ap}", [a1.isoformat()])
    A("current", W(f"What is the status of my {task}?", f"Where does my {task} stand?"), [states[2]], f"task:{task}",
      states[:2])
    A("current", W(f"What is my {sl} right now?", f"How much is my {sl} at present?"), [sv[-1]], "rep:savings", sv[:-1])
    # as-of, ISO dates strictly inside an interval
    A("as_of", W(f"Which city was I living in on {D(15)}?", f"Where was home for me on {D(15)}?"), [c1], "home_city")
    A("as_of", W(f"Which city was I living in on {D(55)}?", f"Where was I based on {D(55)}?"), [c2], "home_city")
    A("as_of", W(f"Where was I working on {D(20)}?", f"Which company employed me on {D(20)}?"), [o1], "employer")
    A("as_of", W(f"What was my favourite cuisine on {D(60)}?", f"Which cuisine did I like best on {D(60)}?"), [k2], "cuisine")
    for i in sorted(rng.sample(range(len(sv) - 1), 2)):
        dd = D((sd[i] + sd[i + 1]) // 2)
        A("as_of", W(f"What was my {sl} on {dd}?", f"How large was my {sl} on {dd}?"), [sv[i]], "rep:savings")
    j = rng.randrange(len(tv) - 1)
    dd = D((td_[j] + td_[j + 1]) // 2)
    A("as_of", W(f"What was my {tl} on {dd}?", f"What did I have as my {tl} on {dd}?"), [tv[j]], "rep:steps")
    # as-of with a natural date and relative dates
    A("as_of", W(f"What was the status of my {task} on {nat(50)}?", f"What stage was my {task} at on {nat(50)}?"),
      [states[1]], f"task:{task}")
    A("as_of", W(f"Which city was I living in on {nat(80)}?", f"Where was I living as of {nat(80)}?"), [c3], "home_city")
    A("as_of", W("Which city was I living in six weeks ago?", "Where was I living 6 weeks ago?"), [c2], "home_city")
    A("as_of", W("Where was I working three months ago?", "Which company was I at three months back?"),
      [o1 if today - 91 < 40 else o2], "employer")
    # previous / before X / after X / original
    A("previous", W(f"What was my {sl} before I last changed it?", f"What was my {sl} prior to the most recent change?"),
      [sv[-2]], "rep:savings")
    A("previous", W(f"What was my {tl} before I last changed it?", f"What was my {tl} before the latest update?"),
      [tv[-2]], "rep:steps")
    A("previous", W("What was my previous favourite cuisine?", "Which cuisine did I like best before my current favourite?"),
      [k1], "cuisine")
    A("before_value", W(f"Which city did I live in before I moved to {c3}?", f"Where did I live before relocating to {c3}?"),
      [c2], "home_city")
    A("before_value", W(f"Where did I work before I started at {o2}?", f"Which company was I with before I joined {o2}?"),
      [o1], "employer")
    A("after_value", W(f"Which city did I move to after leaving {c1}?", f"Where did I end up after I left {c1}?"), [c2],
      "home_city")
    A("original", W(f"What date was my {ap} originally scheduled for?", f"What date was my {ap} first booked for?"),
      [a1.isoformat()], f"appt:{ap}")
    A("original", W(f"What was the original status of my {task}?", f"What status did my {task} start out with?"),
      [states[0]], f"task:{task}")
    # valid time vs system knowledge time (late reports)
    A("known_at", W(f"What did you have on record as my employer on {D(47)}?",
                    f"According to your records on {D(47)}, who was my employer?"), [o1], "employer")
    A("as_of", W(f"Where was I actually working on {D(47)}?", f"Who was I really working for on {D(47)}?"), [o2], "employer")
    A("known_at", W(f"What did you have on record as my home city on {D(80)}?",
                    f"On {D(80)}, which city did your memory have me living in?"), [c2], "home_city")
    A("as_of", W(f"Which city was I actually living in on {D(80)}?", f"Where did I actually live on {D(80)}?"), [c3],
      "home_city")
    # unsupported by the resolver
    A("unsupported", W(f"How many times have I changed my {sl}?", f"How frequently have I changed my {sl}?"),
      [str(len(sv) - 1), WORDNUM[len(sv) - 1]], "rep:savings")
    A("unsupported", W(f"How many times have I changed my {tl}?", f"What's the number of times I've updated my {tl}?"),
      [str(len(tv) - 1), WORDNUM[len(tv) - 1]], "rep:steps")
    A("unsupported", W("How many different cities have I lived in?", "In how many different cities have I lived?"),
      ["3", "three"], "home_city")
    if ambiguous:
        # month-granularity questions (no rng draws, so the questions above are unchanged): if the month covers a
        # change, every value valid in that month is expected (kind "ambiguous"); otherwise the single value
        def held(slot, y, m):
            vs = sorted((e for e in ev if e["slot"] == slot), key=lambda e: e["valid_from"])
            start = date(y, m, 1).isoformat()
            end = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).isoformat()
            out = []
            for k, e in enumerate(vs):
                to = vs[k + 1]["valid_from"] if k + 1 < len(vs) else None
                if e["valid_from"] <= end and (to is None or to > start):
                    out.append(e["value"])
            return out

        for slot, day, dev_t, ho_t in (
                ("home_city", 30, "Which city was I living in in {m} {y}?", "Where was I living during {m} {y}?"),
                ("cuisine", 50, "What was my favourite cuisine in {m} {y}?", "Which cuisine did I like best in {m} {y}?"),
                ("employer", 10, "Where was I working in {m} {y}?", "Which company did I work for in {m} {y}?")):
            dd = d0 + timedelta(days=day)
            vals = held(slot, dd.year, dd.month)
            qt = (ho_t if H else dev_t).format(m=calendar_month(dd.month), y=dd.year)
            A("ambiguous" if len(vals) > 1 else "as_of_period", qt, vals, slot)
    return {"user": f"tmp-{idx:02d}", "events": ev, "questions": Q, "today": D(today)}


def calendar_month(m: int) -> str:
    return MONTHS[m - 1]


# ---------------------------------------------------------------------- episode-sized memory items (L3E)
EP_KINDS = ["conversation", "task", "coding", "document", "tool"]
DECISIONS = ["switch to weekly releases", "drop the legacy importer", "hire a contractor", "move the launch to autumn",
             "rewrite the onboarding guide", "freeze the public API", "split the service in two", "pause the pilot",
             "outsource the translations", "adopt a shared glossary"]
BLOCKERS = ["the vendor contract", "a missing API key", "the security review", "the database migration",
            "legal sign-off", "a broken CI runner", "the budget approval", "a firmware bug"]
LIBS = ["polars", "httpx", "pydantic", "structlog", "orjson", "tenacity", "sqlglot", "duckdb", "pyarrow", "msgspec"]
RECS = ["consolidate the warehouses", "retire the paper forms", "extend the trial by a quarter", "renegotiate the lease",
        "centralise procurement", "cut the reporting cadence", "add a night shift", "move support in-house"]
HTTP = ["429", "503", "502", "409", "413"]
WORDS = ["ledger", "harbor", "quartz", "meadow", "falcon", "lantern", "cobalt", "willow", "ember", "sable", "tundra",
         "copper", "orchid", "basalt", "juniper", "saffron", "glacier", "thistle", "marlin", "pewter"]
FILLER = {
    "conversation": ["The user wanted to talk through the trade-offs before committing to anything.",
                     "They went over what had gone wrong the last time a similar plan was tried.",
                     "The assistant summarised the options and the risks of each one in plain terms.",
                     "There was some back and forth about who else needed to be consulted first.",
                     "The user said the team was tired after the last push and wanted a calmer quarter.",
                     "They agreed to keep the scope small and revisit the plan after the first milestone.",
                     "The assistant suggested writing the decision down so nobody would relitigate it later.",
                     "The user mentioned that the stakeholders cared more about predictability than speed.",
                     "They talked about how to communicate the change without alarming the customers.",
                     "The conversation ended with a short list of follow-up questions for the next meeting."],
    "task": ["The task was opened after a planning meeting and estimated as medium effort.",
             "Progress was steady at first, with most of the groundwork done in the first week.",
             "Several comments on the ticket discussed whether the scope should be split.",
             "A reviewer asked for clearer acceptance criteria before work could continue.",
             "The ticket was briefly reassigned during a holiday and then handed back.",
             "Status updates were posted in the team channel every few days.",
             "One subtask was closed as a duplicate of an older request.",
             "The definition of done was updated to include documentation.",
             "There is a note asking for a short demo once the work is unblocked.",
             "The priority was raised after a customer escalation."],
    "coding": ["The session started by reproducing the problem locally with a minimal example.",
               "Most of the time went into reading the existing code and adding logging.",
               "The fix touched error handling and a couple of edge cases around empty inputs.",
               "Type hints were tightened in the affected functions while the code was open.",
               "The user asked for the change to stay backwards compatible with the old config format.",
               "A flaky integration test was quarantined and noted for later.",
               "The assistant suggested a small refactor but the user preferred to keep the diff minimal.",
               "Benchmarks before and after the change showed no measurable regression.",
               "The commit message describes the root cause and links the original report.",
               "Code review is expected from the platform team later in the week."],
    "document": ["The document opens with a short history of the problem and previous attempts.",
                 "Its middle section compares three alternatives with rough cost estimates.",
                 "Several appendices contain interview notes and survey results.",
                 "The writing is careful about separating evidence from opinion.",
                 "A risk section lists what could go wrong and how it would be noticed.",
                 "The authors acknowledge that some of the numbers are preliminary.",
                 "There is a glossary of the internal terms used throughout.",
                 "The executive summary fits on a single page.",
                 "Feedback from two reviewers is included at the end.",
                 "The timeline section proposes a phased rollout over several months."],
    "tool": ["The job ran on the shared batch runner with default resource limits.",
             "Retries were enabled with exponential backoff for transient errors.",
             "Most of the runtime was spent waiting on the remote service.",
             "The log shows a warning about a deprecated configuration flag.",
             "Input validation rejected a small number of malformed rows.",
             "The run was started manually rather than by the scheduler.",
             "Memory usage stayed well below the configured limit.",
             "A summary report was attached to the run for later review.",
             "The previous run of the same job had finished without warnings.",
             "Output files were checksummed after the write completed."],
}


EXTRA = ["A side note mentions the {w} dashboard, which nobody has looked at in weeks.",
         "Someone pointed out that the {w} naming scheme is still inconsistent across teams.",
         "The {w} checklist from last year was reused with minor edits.",
         "An open question remains about whether the {w} workshop should be repeated.",
         "The user remarked that the {w} meetings had become too long to be useful.",
         "A link to the {w} wiki page was added for background reading.",
         "The {w} group asked to be kept informed about any change of plan.",
         "There was a short tangent about the {w} office move and the noise on the second floor.",
         "The notes say the {w} templates should be cleaned up at some point.",
         "Nobody was sure who owned the {w} spreadsheet any more.",
         "It was agreed that the {w} budget line would not be touched this quarter.",
         "A reminder was set to check the {w} metrics again at the end of the month."]


def _episode(kind, rng, names, thread, handle, day_iso):
    """-> (text, details) ; details: list of (question, value)."""
    w = lambda: rng.choice(WORDS)  # noqa: E731
    if kind == "conversation":
        dec, rev, dl = rng.choice(DECISIONS), names(), rng.choice(DAYS)
        core = (f"Conversation on {day_iso} about the {thread} project, the {handle} planning session. "
                f"After a long discussion the user decided to {dec}. The deadline they agreed on was {dl}. "
                f"Their colleague {rev} will review the plan before it is shared more widely.")
        det = [(f"In the {handle} planning session for the {thread} project, what did I decide to do?", dec),
               (f"In the {handle} planning session for the {thread} project, which day was the agreed deadline?", dl),
               (f"In the {handle} planning session for the {thread} project, who will review the plan?", rev)]
    elif kind == "task":
        blk, who, hrs = rng.choice(BLOCKERS), names(), rng.randint(7, 95)
        core = (f"Task history for the {handle} ticket in the {thread} project, as of {day_iso}. "
                f"The ticket is currently blocked on {blk}. It is assigned to {who}, "
                f"and {hrs} hours have been logged against it so far.")
        det = [(f"What is the {handle} ticket in the {thread} project blocked on?", blk),
               (f"Who is the {handle} ticket in the {thread} project assigned to?", who),
               (f"How many hours have been logged on the {handle} ticket in the {thread} project?", str(hrs))]
    elif kind == "coding":
        test, lib, fn = f"test_{w()}_{w()}", rng.choice(LIBS), f"{w()}_{w()}.py"
        core = (f"Coding session summary for the {handle} change in the {thread} project, {day_iso}. "
                f"The failing test was {test}. The fix added a dependency on {lib}, "
                f"and most of the changes were made in the file {fn}.")
        det = [(f"In the {handle} coding session for the {thread} project, which test was failing?", test),
               (f"In the {handle} coding session for the {thread} project, which new dependency was added?", lib),
               (f"In the {handle} coding session for the {thread} project, which file had most of the changes?", fn)]
    elif kind == "document":
        pct, au, rec = rng.randint(3, 87), names(), rng.choice(RECS)
        core = (f"Summary of the {handle} report for the {thread} project, read on {day_iso}. "
                f"Its key figure is that costs rose by {pct} percent over two years. It was written by {au}, "
                f"and its main recommendation is to {rec}.")
        det = [(f"By how many percent did costs rise according to the {handle} report for the {thread} project?", str(pct)),
               (f"Who wrote the {handle} report for the {thread} project?", au),
               (f"What does the {handle} report for the {thread} project recommend?", rec)]
    else:
        st, n, out = rng.choice(HTTP), rng.randint(1200, 98000), f"{w()}_{w()}.parquet"
        n = n if not 1990 <= n <= 2035 else n + 100
        core = (f"Tool run log for the {handle} job in the {thread} project on {day_iso}. "
                f"The endpoint started returning HTTP {st} partway through. The job processed {n} records "
                f"before stopping and wrote its output to {out}.")
        det = [(f"Which HTTP status did the endpoint return in the {handle} job for the {thread} project?", st),
               (f"How many records did the {handle} job for the {thread} project process?", str(n)),
               (f"Where did the {handle} job for the {thread} project write its output?", out)]
    fill = rng.sample(FILLER[kind], len(FILLER[kind])) + [x.format(w=rng.choice(WORDS)) for x in
                                                          rng.sample(EXTRA, rng.randint(7, 10))]
    rng.shuffle(fill)
    text = core + " " + " ".join(fill)
    return text, det


def make_l3e_user(idx: int, seed: int, n_items: int, n_bursts: int = 8, per_burst: int = 3) -> dict:
    """Episode-sized retention workload (about 300-400 tokens per item): conversation episodes, task histories,
    coding summaries, document summaries and tool results, grouped into 10 project threads. Questions come in
    topic (thread) bursts with short and long revisits; the store GROWS during the session (a new episode is
    recorded after every burst), one asked episode is updated and one is deleted mid-session."""
    rng = random.Random(seed * 86028121 + idx * 37 + n_items)
    names = Names(rng)
    d0 = date(2026, 1, 5) + timedelta(days=rng.randint(0, 20))
    D = lambda k: (d0 + timedelta(days=k)).isoformat()  # noqa: E731
    threads = [names() for _ in range(10)]
    eps = []

    def new_ep(thread, day, kind=None):
        kind = kind or rng.choice(EP_KINDS)
        h = names()
        text, det = _episode(kind, rng, names, thread, h, D(day))
        e = {"slot": f"ep:{h}", "thread": thread, "kind": kind, "handle": h, "text": text, "details": det, "day": day,
             "asked": set()}
        eps.append(e)
        return e

    for i in range(n_items):
        new_ep(threads[i % 10], rng.randint(0, 59), EP_KINDS[(i // 10) % len(EP_KINDS)])
    init_eps = sorted(eps, key=lambda e: (e["day"], e["slot"]))
    init = [{"op": "assert", "slot": e["slot"], "value": e["handle"], "text": e["text"], "valid_from": D(e["day"]),
             "topic": e["thread"]} for e in init_eps]
    order = rng.sample(range(10), 5)
    seq = [order[0], order[1], order[0], order[2], order[3], order[1], order[4], order[0]][:n_bursts]
    asked = {t: [] for t in range(10)}
    added = {t: [] for t in range(10)}
    script, day = [], 70
    deleted = None
    for bi, ti in enumerate(seq):
        th = threads[ti]
        revisit = ti in seq[:bi]
        pool = [e for e in eps if e["thread"] == th and e not in asked[ti] and e not in added[ti]]
        if deleted is not None and bi == 5:
            qq, val = deleted["details"][0]
            script.append(("ask", {"cat": "deleted", "q": qq, "expect": [], "stale": [], "date": D(day),
                                   "slot": deleted["slot"], "topic": deleted["thread"], "burst": bi, "visit": "probe",
                                   "deleted_value": val, "deleted_text": deleted["text"][:120]}))
            day += 1
        for j in range(per_burst):
            if revisit and j == 0:
                e, visit = asked[ti][0], "revisit_same"
            elif revisit and j == 1 and added[ti]:
                e, visit = added[ti][-1], "new_item"
            elif pool:
                e = pool.pop(rng.randrange(len(pool)))
                visit = "revisit_new" if revisit else "first"
            else:                                   # thread exhausted: another detail of an episode asked before
                e = next((x for x in asked[ti] + added[ti] if len(x["asked"]) < 3), asked[ti][0])
                visit = "revisit_same"
            if e not in asked[ti]:
                asked[ti].append(e)
            free = [k for k in range(3) if k not in e["asked"]] or [0]
            k = free[0]
            e["asked"].add(k)
            qq, val = e["details"][k]
            q = {"cat": "filler", "q": qq, "expect": [val], "stale": [], "date": D(day), "slot": e["slot"],
                 "topic": th, "burst": bi, "visit": visit, "ep_kind": e["kind"]}
            if e.get("stale") and k == e.get("upd_detail"):
                q.update(cat="current", stale=e["stale"])
            script.append(("ask", q))
            day += 1
        if bi == 3:          # lifecycle: update a task-like episode asked earlier, delete another asked episode
            up = asked[seq[0]][0]
            text, det = _episode(up["kind"], rng, names, up["thread"], up["handle"], D(day))
            old = {k: v for k, (_, v) in enumerate(up["details"])}
            k = next((k for k in range(3) if det[k][1] != old[k]), 0)
            up.update(text=text, details=det, stale=[old[k]], upd_detail=k)
            up["asked"].discard(k)
            script.append(("event", {"op": "assert", "slot": up["slot"], "value": up["handle"] + "-v2", "text": text,
                                     "valid_from": D(day), "topic": up["thread"]}))
            deleted = asked[seq[2]][-1]
            script.append(("event", {"op": "forget", "slot": deleted["slot"], "terms": [deleted["handle"]]}))
        if bi < n_bursts - 1:                       # the store grows: a new episode of the current thread
            e = new_ep(th, day)
            added[ti].append(e)
            script.append(("event", {"op": "assert", "slot": e["slot"], "value": e["handle"], "text": e["text"],
                                     "valid_from": D(day), "topic": th}))
    return {"user": f"l3e-{n_items}-{idx:02d}", "init": init, "init_raw": [], "script": script, "n_items": n_items}


# ---------------------------------------------------------------------- held-out pool (written at the P3-L freeze)
HELDOUT_VOCAB = {
    "SYL": ["be", "ru", "sho", "ta", "nai", "ko", "li", "mer", "dan", "pe", "yo", "han", "ri", "ves", "ul", "ma", "tel",
            "qui", "ban", "so", "dor", "fen", "xa", "lu", "ger", "ip", "cor", "an"],
    "JOBS": ["cooper", "luthier", "radiographer", "stonemason", "dietitian", "farrier", "geologist", "cartwright", "welder",
             "hydrologist", "puppeteer", "tailor", "glazier", "statistician", "florist", "locksmith", "surveyor",
             "choreographer", "pharmacist", "boatbuilder"],
    "NEUTRAL_REL": ["teammate", "old schoolmate", "neighbour", "cousin", "coach", "former boss", "pen pal", "housemate"],
    "OBJECTS": ["canoe", "desk", "sextant", "banjo", "paella pan", "sewing machine", "tent", "vase", "cargo bike",
                "backgammon set", "jug", "scarf", "birdbath", "recorder", "backpack", "trumpet", "mirror", "stool",
                "projector", "sled"],
    "SUBJECTS": ["Italian", "glassblowing", "birdwatching", "stand-up comedy", "knitting", "photography", "mosaic making",
                 "choir singing", "origami", "fly fishing", "tai chi", "stained glass"],
    "PLANTS": ["onions", "carrots", "courgettes", "peas", "rhubarb", "spinach", "raspberries", "beetroot", "celeriac",
               "parsnips"],
    "INGR": ["cardamom", "mace", "asafoetida", "nigella seeds", "ras el hanout", "sichuan pepper", "preserved lemon",
             "gochugaru", "mahleb", "bergamot"],
    "INSTR": ["double bass", "flugelhorn", "bagpipes", "dulcimer", "tuba", "piccolo", "ukulele", "harpsichord", "sitar",
              "french horn"],
    "REL_DEL": ["stepfather", "sister-in-law", "great-aunt", "brother", "goddaughter"],
    "CONDITIONS": {
        "psoriasis": ("the flaky patches on my elbows", "flaky"),
        "sciatica": ("the shooting pain down my leg", "shooting pain"),
        "gout": ("the swollen big toe", "swollen"),
        "anaemia": ("feeling exhausted all the time", "exhausted"),
        "rosacea": ("the redness on my cheeks", "redness"),
        "bronchitis": ("the hacking cough", "cough"),
    },
    "DECISIONS": ["cancel the beta", "merge the two teams", "rent a second office", "delay the migration",
                  "open-source the SDK", "switch cloud providers", "run a customer survey", "drop the mobile app",
                  "raise the prices", "hire an intern"],
    "BLOCKERS": ["the payment provider", "an expired certificate", "the privacy review", "a schema change", "a supplier dispute",
                 "a flaky test suite", "the hardware delivery", "a licensing question"],
    "LIBS": ["attrs", "rich", "typer", "numba", "sympy", "networkx", "lxml", "arrow", "ujson", "jinja2"],
    "RECS": ["merge the regional offices", "digitise the archive", "shorten the approval chain", "pilot a four-day week",
             "outsource the payroll", "close the smallest branch", "invest in training", "renew the fleet"],
    "HTTP": ["500", "401", "422", "418", "507"],
    "WORDS": ["anchor", "birch", "canyon", "dahlia", "emerald", "fjord", "garnet", "heron", "indigo", "jasper", "kelp",
              "lilac", "magpie", "nectar", "onyx", "pine", "quill", "raven", "slate", "topaz"],
}


def _pooled(fn):
    """Adds `pool=` to a generator: "dev" (default, unchanged) or "heldout" (held-out values, vocabulary and phrasings;
    user ids get the prefix "ho-")."""
    @functools.wraps(fn)
    def wrapper(*a, pool: str = "dev", **k):
        global _ACTIVE
        if pool == "dev":
            return fn(*a, **k)
        if pool not in POOLS:
            raise ValueError(pool)
        g = globals()
        saved, prev = {n: g[n] for n in HELDOUT_VOCAB}, _ACTIVE
        try:
            g.update(HELDOUT_VOCAB)
            _ACTIVE = pool
            out = fn(*a, **k)
        finally:
            g.update(saved)
            _ACTIVE = prev
        out["user"] = "ho-" + out["user"]
        out["pool"] = pool
        return out
    return wrapper


make_l2_user = _pooled(make_l2_user)
make_del_user = _pooled(make_del_user)
make_temporal_user = _pooled(make_temporal_user)
make_l3e_user = _pooled(make_l3e_user)
