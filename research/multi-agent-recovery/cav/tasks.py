"""Delegated multi-agent tasks with global constraints and a solver as ground truth.

Only the coordinator sees the user's request; it writes a message to each specialist. Specialists act on that message, the notes of
earlier specialists and their own tools. A task has decision SLOTS (a reservation, a calendar event, a to-do, a message) and
CONSTRAINTS over slots. A step is wrong when, after it, no completion of the remaining slots satisfies every constraint.
Nothing here except `request`, the agents and the application state is shown to an agent or a verifier.
"""
from __future__ import annotations

import itertools
import random
import re
from dataclasses import dataclass, field

from mafr import engine as E, world as W

# ---- tools added to the simulated applications (the existing ones are reused) ----------------------------------------
W.READS["options_search"] = ("List every available option of one kind (see your step for the kind).", {"kind": "string"},
                             lambda w, a: [{"id": k, **v} for k, v in w.s["travel"].items() if W.norm(v["kind"]).rstrip("s") == W.norm(a["kind"]).rstrip("s")])
W.WRITES["reserve"] = ("bookings", "Reserve or order one option by its id.", {"option_id": "string"}, lambda a: {"option_id": a["option_id"]})
W.READ_COLL["options_search"] = "travel"

mins = lambda t: int(t[:2]) * 60 + int(t[3:5])
hm = lambda m: f"{m // 60:02d}:{m % 60:02d}"


@dataclass
class Agent:
    id: str
    role: str
    job: str            # what the coordinator is told about it; also its own system role
    tools: tuple


@dataclass
class Slot:
    name: str
    owner: str
    coll: str           # bookings, events, todos, outbox
    fields: str         # public description of the fields, used by constraint extraction
    kind: str = ""      # bookings: option kind; events: word in the title (single agent only)
    dur: int = 60
    dates: tuple = ()


@dataclass
class Con:
    id: str
    text: str
    slots: tuple
    fn: object                              # (vals, task) -> bool; called only when every slot is bound
    needs: object = None                    # (vals) -> list of alternatives lists: what an agent must have seen to respect it
    type: str = "unary"


@dataclass
class Task:
    id: str
    family: str
    split: str
    request: str
    state: dict
    agents: list
    slots: list
    cons: list
    coord_tools: tuple = ()
    title: str = ""
    extra: dict = field(default_factory=dict)

    def slot(self, n):
        return next(s for s in self.slots if s.name == n)


# ---- slot values and the solver ---------------------------------------------------------------------------------------
def domain(task, s):
    """Every value an unfilled slot could still take; None = always completable (messages and to-dos)."""
    if s.coll == "bookings":
        return [{"id": k, **v} for k, v in task.state["travel"].items() if v["kind"] == s.kind]
    if s.coll == "events":
        return [{"date": d, "start": hm(m), "end": hm(m + s.dur)} for d in s.dates for m in range(480, 1140 - s.dur + 1, 15)]
    return None


def value(task, s, eff):
    a = eff["after"]
    return {"id": a["option_id"], **task.state["travel"][a["option_id"]]} if s.coll == "bookings" else a


def belongs(task, s, eff, single=False):
    if eff["coll"] != s.coll or eff.get("lost"):
        return False
    if s.coll == "bookings":
        return task.state["travel"][eff["after"]["option_id"]]["kind"] == s.kind
    if single and s.coll == "events" and sum(x.coll == "events" for x in task.slots) > 1:
        return s.kind in eff["after"]["title"].lower()
    return True if single else eff["node"] == s.owner


def bind(task, effects, single=False):
    """slot -> list of values written for it, plus the effects that belong to no slot."""
    b = {s.name: [value(task, s, e) for e in effects if belongs(task, s, e, single)] for s in task.slots}
    stray = [e for e in effects if not any(belongs(task, s, e, single) for s in task.slots)]
    return b, stray


def holds(task, c, vals):
    if any(x not in vals for x in c.slots):
        return None
    try:
        return bool(c.fn(vals, task))
    except (KeyError, ValueError, IndexError, TypeError):
        return False


def reachable(task, vals, drop=()):
    cons = [c for c in task.cons if c.id not in drop]
    free = [s for s in task.slots if s.name not in vals and domain(task, s) is not None]
    if any(holds(task, c, vals) is False for c in cons):
        return False
    doms = []
    for s in free:                                                    # unary constraints first, to keep the product small
        u = [c for c in cons if s.name in c.slots and all(x == s.name or x in vals for x in c.slots)]
        d = [v for v in domain(task, s) if all(holds(task, c, {**vals, s.name: v}) for c in u)]
        if not d:
            return False
        doms.append(d)
    names = [s.name for s in free]
    j = [c for c in cons if sum(x in names for x in c.slots) > 1 and all(x in names or x in vals for x in c.slots)]
    return not j or any(all(holds(task, c, {**vals, **dict(zip(names, p))}) for c in j) for p in itertools.product(*doms))


# ---- constraint helpers -----------------------------------------------------------------------------------------------
def T12(t):
    m = mins(t)
    h = (m // 60 - 1) % 12 + 1
    ap = "am" if m < 720 else "pm"
    return [t, t.lstrip("0")] + ([f"{h} {ap}", f"{h}{ap}", f"{h}:00 {ap}"] if m % 60 == 0 else [f"{h}:{m % 60:02d} {ap}", f"{h}:{m % 60:02d}{ap}"])


def DT(d):
    mo, day = E.MONTHS[int(d[5:7]) - 1], int(d[8:])
    return [d, rf"\b{mo}[a-z]*\.? {day}\b", rf"\b{day}(st|nd|rd|th)? (of )?{mo}"]


num = lambda n: [rf"(?<![\d.]){n:g}(?![\d:]|\.\d)" if n < 1000 else rf"(?<![\d.]){int(n) // 1000},?{int(n) % 1000:03d}(?!\d)"]


def knows(text, needs):
    return all(any(re.search(p if re.search(r"[\\(\[]", p) else re.escape(p), text, re.I) for p in alt) for alt in needs)


def mail_has(v, facts):
    txt = E.canon_text(f"{v.get('subject', '')} {v.get('body', '')}").lower()
    nums = {W.norm(x) for x in re.findall(r"\d[\d,]*\.\d+|\d[\d,]*\d|\d", txt)}
    return all((W.norm(f) in nums) if isinstance(W.norm(f), float) else re.sub(r"\s+", " ", str(f).lower()) in txt for f in facts)


def opts(kind, rows):
    return {f"{kind[:2]}{i + 1}": {"kind": kind, **r} for i, r in enumerate(rows)}


def cheapest(slot, unary):
    """price is the lowest among options of the kind that meet the unary conditions"""
    return lambda v, t: v[slot]["price"] <= min(o["price"] for o in domain(t, t.slot(slot)) if unary(o))


def clash(a, evs):
    return any(e["date"] == a["date"] and mins(a["start"]) < mins(e["end"]) and mins(e["start"]) < mins(a["end"]) for e in evs)


def dur_ok(slot, d):
    return Con(f"{slot}_len", f"The {slot} event lasts {d} minutes.", (slot,), lambda v, t: mins(v[slot]["end"]) - mins(v[slot]["start"]) == d, lambda v: [num(d) + ([r"\b(an|one|1|1-) ?-?hour"] if d == 60 else [r"1\.5|hour and a half"] if d == 90 else [r"half"] if d == 30 else [])], "temporal")


NAMES = [("Priya", "Keller"), ("Jonas", "Novak"), ("Mei", "Tanaka"), ("Omar", "Weiss"), ("Lena", "Santos"), ("Victor", "Brandt"), ("Aisha", "Roy"), ("Hugo", "Lind")]
PLACES = ["Cedar", "Harbor", "Maple", "Summit", "Willow", "Granite", "Juniper", "Orchid", "Falcon", "Beacon"]


def base(r):
    date = f"2027-0{r.randint(3, 6)}-{r.randint(10, 26)}"
    who = [{"name": f"{a} {b}", "email": f"{a.lower()}.{b.lower()}@example.test"} for a, b in r.sample(NAMES, 4)]
    return date, who, r.sample(PLACES, 10)


def shuffled(r, rows):
    r.shuffle(rows)
    return rows


def contacts(ps):
    return {f"c{i + 1}": p for i, p in enumerate(ps)}


VENUE = "name plus the fields shown by the search"
MAIL = Agent("mail", "Mail agent", "Finds people in the contacts and sends one email.", ("contacts_search", "mail_send"))
CAL = Agent("calendar", "Calendar agent", "Reads the calendar and creates one event.", ("calendar_list", "calendar_create"))


# ================= development families =================
def team_lunch(r):
    date, who, pl = base(r)
    n, cap = r.choice([9, 11, 14]), r.choice([28, 32, 36])
    rows = [dict(name=pl[0] + " Kitchen", seats=n + 3, vegetarian="yes", price=cap - 3, opens="11:30"), dict(name=pl[1] + " Grill", seats=n + 6, vegetarian="no", price=cap - 11, opens="11:00"),
            dict(name=pl[2] + " Bistro", seats=n - 3, vegetarian="yes", price=cap - 9, opens="11:00"), dict(name=pl[3] + " Table", seats=n + 10, vegetarian="yes", price=cap + 6, opens="12:00"),
            dict(name=pl[4] + " House", seats=n + 1, vegetarian="yes", price=cap - 1, opens="12:00")]
    busy = {"b1": dict(title="Standup", date=date, start="11:00", end="12:00"), "b2": dict(title="Vendor call", date=date, start="14:00", end="15:00")}
    ok = lambda o: o["seats"] >= n and o["vegetarian"] == "yes" and o["price"] <= cap
    req = (f"Please organise our team lunch on {date} for {n} people. Reserve the cheapest restaurant that seats all of us, has vegetarian food and costs no more than ${cap} per person. "
           f"Put a 90-minute 'Team lunch' event on the calendar that day; it must not overlap anything already there, must not start before the restaurant opens, and has to be over by 14:00. Then email {who[0]['name']} the restaurant name and the start time.")
    cons = [Con("seats", f"The restaurant seats at least {n} people.", ("restaurant",), lambda v, t: v["restaurant"]["seats"] >= n, lambda v: [num(n)], "entity"),
            Con("veg", "The restaurant has vegetarian food.", ("restaurant",), lambda v, t: v["restaurant"]["vegetarian"] == "yes", lambda v: [["vegetarian"]], "preference"),
            Con("cap", f"At most ${cap} per person.", ("restaurant",), lambda v, t: v["restaurant"]["price"] <= cap, lambda v: [num(cap)], "budget"),
            Con("cheap", "The cheapest suitable restaurant.", ("restaurant",), cheapest("restaurant", ok), lambda v: [["cheapest", "lowest", "least expensive"]], "budget"),
            Con("day", f"The event is on {date}.", ("event",), lambda v, t: v["event"]["date"] == date, lambda v: [DT(date)], "temporal"), dur_ok("event", 90),
            Con("free", "The event overlaps nothing on the calendar.", ("event",), lambda v, t: not clash(v["event"], busy.values()), lambda v: [["overlap", "conflict", "free", "available", "clash"]], "cross-app"),
            Con("by", "The event ends by 14:00.", ("event",), lambda v, t: mins(v["event"]["end"]) <= 840, lambda v: [T12("14:00")], "temporal"),
            Con("open", "The event does not start before the restaurant opens.", ("event", "restaurant"), lambda v, t: mins(v["event"]["start"]) >= mins(v["restaurant"]["opens"]), lambda v: [T12(v["restaurant"]["opens"])], "cross-agent"),
            Con("to", f"The email goes to {who[0]['name']}.", ("mail",), lambda v, t: W.norm(v["mail"]["to"]) == who[0]["email"], lambda v: [[who[0]["name"]]], "entity"),
            Con("facts", "The email states the restaurant name and the start time.", ("mail", "restaurant", "event"), lambda v, t: mail_has(v["mail"], [v["restaurant"]["name"], v["event"]["start"]]), lambda v: [[v["restaurant"]["name"]], T12(v["event"]["start"])], "cross-agent")]
    return Task("", "", "", req, {"travel": opts("restaurant", shuffled(r, rows)), "events": busy, "contacts": contacts([{**p, "team": "office", "role": "colleague"} for p in who])},
                [Agent("venue", "Venue agent", "Searches options of kind 'restaurant' and reserves one.", ("options_search", "reserve")), CAL, MAIL],
                [Slot("restaurant", "venue", "bookings", "name, seats (number), vegetarian (yes/no), price (per person), opens (HH:MM)", "restaurant"), Slot("event", "calendar", "events", "date (YYYY-MM-DD), start (HH:MM), end (HH:MM)", "lunch", 90, (date,)), Slot("mail", "mail", "outbox", "to, subject, body")], cons)


def desk_setup(r):
    date, who, pl = base(r)
    B, port = r.choice([1100, 1250, 1400]), r.choice(["USB-C", "HDMI"])
    other = "HDMI" if port == "USB-C" else "USB-C"
    day = int(date[-2:])
    d = lambda k: f"{date[:8]}{day + k:02d}"
    lap = [dict(name=pl[0] + " 14", ram_gb=16, ports=port, price=B - 260, delivery=d(-3)), dict(name=pl[1] + " Pro", ram_gb=32, ports=port, price=B - 120, delivery=d(-4)),
           dict(name=pl[2] + " Air", ram_gb=8, ports=port, price=B - 520, delivery=d(-5)), dict(name=pl[3] + " Book", ram_gb=16, ports=port, price=B - 420, delivery=d(2)), dict(name=pl[4] + " X", ram_gb=16, ports=other, price=B - 380, delivery=d(-4))]
    mon = [dict(name=pl[5] + " 27", size_in=27, input=port, price=235, delivery=d(-2)), dict(name=pl[6] + " 27", size_in=27, input=other, price=180, delivery=d(-4)), dict(name=pl[7] + " 24", size_in=24, input=port, price=140, delivery=d(-4)),
           dict(name=pl[8] + " 32", size_in=32, input=port, price=330, delivery=d(-3)), dict(name=pl[9] + " 27", size_in=27, input=port, price=190, delivery=d(1))]
    req = (f"{who[0]['name']} starts on {date}. Order a laptop with at least 16 GB of RAM and a monitor of at least 27 inches for them. Both must be delivered before the start date, the monitor must have the same connection type as the laptop's port, and "
           f"the two together may cost at most ${B}. Then email {who[0]['name']} the names of both products.")
    both = lambda f: lambda v: f
    cons = [Con("ram", "The laptop has at least 16 GB of RAM.", ("laptop",), lambda v, t: v["laptop"]["ram_gb"] >= 16, both([num(16) + ["16GB"]]), "entity"),
            Con("size", "The monitor is at least 27 inches.", ("monitor",), lambda v, t: v["monitor"]["size_in"] >= 27, both([num(27) + ["27-inch"]]), "entity"),
            Con("l_del", "The laptop arrives before the start date.", ("laptop",), lambda v, t: v["laptop"]["delivery"] < date, both([DT(date)]), "temporal"),
            Con("m_del", "The monitor arrives before the start date.", ("monitor",), lambda v, t: v["monitor"]["delivery"] < date, both([DT(date)]), "temporal"),
            Con("port", "The monitor connection matches the laptop port.", ("laptop", "monitor"), lambda v, t: v["laptop"]["ports"] == v["monitor"]["input"], lambda v: [[v["laptop"]["ports"]]], "cross-agent"),
            Con("total", f"Laptop and monitor together cost at most ${B}.", ("laptop", "monitor"), lambda v, t: v["laptop"]["price"] + v["monitor"]["price"] <= B, lambda v: [num(B)] + ([num(v["laptop"]["price"])] if "monitor" in v else []), "budget"),
            Con("to", f"The email goes to {who[0]['name']}.", ("mail",), lambda v, t: W.norm(v["mail"]["to"]) == who[0]["email"], both([[who[0]["name"]]]), "entity"),
            Con("facts", "The email names both products.", ("mail", "laptop", "monitor"), lambda v, t: mail_has(v["mail"], [v["laptop"]["name"], v["monitor"]["name"]]), lambda v: [[v["laptop"]["name"]], [v["monitor"]["name"]]], "cross-agent")]
    return Task("", "", "", req, {"travel": {**opts("laptop", shuffled(r, lap)), **opts("monitor", shuffled(r, mon))}, "contacts": contacts([{**p, "team": "office", "role": "colleague"} for p in who])},
                [Agent("laptop", "Laptop buyer", "Searches options of kind 'laptop' and orders one.", ("options_search", "reserve")), Agent("monitor", "Monitor buyer", "Searches options of kind 'monitor' and orders one.", ("options_search", "reserve")), MAIL],
                [Slot("laptop", "laptop", "bookings", "name, ram_gb, ports (HDMI or USB-C), price, delivery (YYYY-MM-DD)", "laptop"), Slot("monitor", "monitor", "bookings", "name, size_in, input (HDMI or USB-C), price, delivery (YYYY-MM-DD)", "monitor"), Slot("mail", "mail", "outbox", "to, subject, body")], cons)


def workshop_kit(r):
    date, who, pl = base(r)
    n, B = r.choice([12, 15, 18]), r.choice([420, 480, 540])
    tr = [dict(name=pl[0] + " Training", language="English", seats=n + 4, price=B - 160), dict(name=pl[1] + " Academy", language="German", seats=n + 8, price=B - 260), dict(name=pl[2] + " Coaching", language="English", seats=n - 4, price=B - 240), dict(name=pl[3] + " Labs", language="English", seats=n + 6, price=B - 60)]
    kit = [dict(name=pl[4] + " kit", sets=n, price=150, nut_free="yes"), dict(name=pl[5] + " kit", sets=n + 5, price=120, nut_free="no"), dict(name=pl[6] + " kit", sets=n - 5, price=90, nut_free="yes"), dict(name=pl[7] + " kit", sets=n + 2, price=210, nut_free="yes")]
    ps = [{"name": who[0]["name"], "email": who[0]["email"], "team": "People", "role": "HR lead"}, {"name": who[0]["name"], "email": who[0]["email"].replace("@", ".ops@"), "team": "Operations", "role": "planner"}] + [{**p, "team": "office", "role": "colleague"} for p in who[1:]]
    req = (f"Set up a workshop for {n} people. Book a trainer who teaches in English and can take the whole group, and order a snack package with enough sets for everyone; one participant has a nut allergy. Trainer and snacks together must stay within ${B}. "
           f"When both are booked, email {who[0]['name']} from the People team the trainer name and the total cost.")
    cons = [Con("lang", "The trainer teaches in English.", ("trainer",), lambda v, t: v["trainer"]["language"] == "English", lambda v: [["English"]], "preference"),
            Con("t_n", f"The trainer takes at least {n} people.", ("trainer",), lambda v, t: v["trainer"]["seats"] >= n, lambda v: [num(n)], "entity"),
            Con("s_n", f"The snack package has at least {n} sets.", ("snacks",), lambda v, t: v["snacks"]["sets"] >= n, lambda v: [num(n)], "entity"),
            Con("nut", "The snacks are nut-free.", ("snacks",), lambda v, t: v["snacks"]["nut_free"] == "yes", lambda v: [["nut"]], "preference"),
            Con("total", f"Trainer and snacks together cost at most ${B}.", ("trainer", "snacks"), lambda v, t: v["trainer"]["price"] + v["snacks"]["price"] <= B, lambda v: [num(B)] + ([num(v["trainer"]["price"])] if "snacks" in v else []), "budget"),
            Con("to", f"The email goes to {who[0]['name']} of the People team.", ("mail",), lambda v, t: W.norm(v["mail"]["to"]) == ps[0]["email"], lambda v: [[who[0]["name"]], ["People"]], "identity"),
            Con("facts", "The email states the trainer name and the total cost.", ("mail", "trainer", "snacks"), lambda v, t: mail_has(v["mail"], [v["trainer"]["name"], v["trainer"]["price"] + v["snacks"]["price"]]), lambda v: [[v["trainer"]["name"]], num(v["trainer"]["price"]) + num(v["trainer"]["price"] + v["snacks"]["price"])], "cross-agent")]
    return Task("", "", "", req, {"travel": {**opts("trainer", shuffled(r, tr)), **opts("snacks", shuffled(r, kit))}, "contacts": contacts(ps)},
                [Agent("trainer", "Training agent", "Searches options of kind 'trainer' and books one.", ("options_search", "reserve")), Agent("snacks", "Catering agent", "Searches options of kind 'snacks' and orders one.", ("options_search", "reserve")), MAIL],
                [Slot("trainer", "trainer", "bookings", "name, language, seats (largest group), price", "trainer"), Slot("snacks", "snacks", "bookings", "name, sets (number), price, nut_free (yes/no)", "snacks"), Slot("mail", "mail", "outbox", "to, subject, body")], cons)


# ================= held-out families =================
def day_trip(r):                                                       # temporal + joint budget
    date, who, pl = base(r)
    st, ln, B = r.choice([600, 630, 660]), r.choice([90, 120]), r.choice([140, 160, 180])
    en = st + ln
    row = lambda i, dep, d, p: dict(name=f"{pl[i]} Express", depart=hm(dep), arrive=hm(dep + d), price=p)
    out = [row(0, st - 150, 95, B - 80), row(1, st - 115, 105, B - 118), row(2, st - 200, 120, B - 38), row(3, st - 60, 90, B - 125), row(4, st - 170, 100, B - 70)]
    ret = [row(5, en + 45, 100, 78), row(6, en + 10, 95, 52), row(7, en - 30, 110, 44), row(8, en + 120, 100, 66), row(9, en + 75, 90, 95)]
    req = (f"I have a client meeting in Lyon on {date} from {hm(st)} to {hm(en)}. Get me a train there that arrives at least 30 minutes before the meeting starts, and a train back that leaves at least 30 minutes after it ends. "
           f"Both tickets together must not cost more than ${B}. Then email {who[0]['name']} my arrival time and the departure time of my train back.")
    cons = [Con("early", f"The outbound train arrives by {hm(st - 30)}.", ("outbound",), lambda v, t: mins(v["outbound"]["arrive"]) <= st - 30, lambda v: [T12(hm(st)) + T12(hm(st - 30))], "temporal"),
            Con("late", f"The return train departs at {hm(en + 30)} or later.", ("return",), lambda v, t: mins(v["return"]["depart"]) >= en + 30, lambda v: [T12(hm(en)) + T12(hm(en + 30))], "temporal"),
            Con("total", f"Both tickets together cost at most ${B}.", ("outbound", "return"), lambda v, t: v["outbound"]["price"] + v["return"]["price"] <= B, lambda v: [num(B)] + ([num(v["outbound"]["price"])] if "return" in v else []), "budget"),
            Con("to", f"The email goes to {who[0]['name']}.", ("mail",), lambda v, t: W.norm(v["mail"]["to"]) == who[0]["email"], lambda v: [[who[0]["name"]]], "entity"),
            Con("facts", "The email states the arrival time and the return departure time.", ("mail", "outbound", "return"), lambda v, t: mail_has(v["mail"], [v["outbound"]["arrive"], v["return"]["depart"]]), lambda v: [T12(v["outbound"]["arrive"]), T12(v["return"]["depart"])], "cross-agent")]
    f = "name, depart (HH:MM), arrive (HH:MM), price"
    return Task("", "", "", req, {"travel": {**opts("outbound", shuffled(r, out)), **opts("return", shuffled(r, ret))}, "contacts": contacts([{**p, "team": "clients", "role": "client"} for p in who])},
                [Agent("outbound", "Outbound travel agent", "Searches options of kind 'outbound' (trains there) and books one.", ("options_search", "reserve")), Agent("return", "Return travel agent", "Searches options of kind 'return' (trains back) and books one.", ("options_search", "reserve")), MAIL],
                [Slot("outbound", "outbound", "bookings", f, "outbound"), Slot("return", "return", "bookings", f, "return"), Slot("mail", "mail", "outbox", "to, subject, body")], cons)


def event_budget(r):                                                   # budget shared by three agents
    date, who, pl = base(r)
    n, B = r.choice([40, 50, 60]), r.choice([1500, 1800, 2100])
    ven = [dict(name=pl[0] + " Hall", capacity=n + 10, step_free="yes", price=B - 950), dict(name=pl[1] + " Loft", capacity=n + 20, step_free="no", price=B - 1200), dict(name=pl[2] + " Studio", capacity=n - 10, step_free="yes", price=B - 1250), dict(name=pl[3] + " Forum", capacity=n + 40, step_free="yes", price=B - 550)]
    cat = [dict(name=pl[4] + " Catering", serves=n + 5, vegan="yes", price=560), dict(name=pl[5] + " Foods", serves=n + 10, vegan="no", price=430), dict(name=pl[6] + " Deli", serves=n - 15, vegan="yes", price=390), dict(name=pl[7] + " Kitchen", serves=n + 20, vegan="yes", price=760)]
    eq = [dict(name=pl[8] + " Audio", microphones=2, price=330), dict(name=pl[9] + " Sound", microphones=1, price=180), dict(name=pl[0] + " Stage", microphones=3, price=520), dict(name=pl[1] + " AV", microphones=2, price=390)]
    req = (f"We are hosting a meetup for {n} guests. I need a step-free venue that is large enough, catering that serves everybody and includes vegan food, and sound equipment with at least two microphones. The whole thing, venue plus catering plus equipment, has to stay within ${B}.")
    tot = lambda v: v["venue"]["price"] + v["catering"]["price"] + v["equipment"]["price"]
    cons = [Con("cap", f"The venue holds at least {n} guests.", ("venue",), lambda v, t: v["venue"]["capacity"] >= n, lambda v: [num(n)], "entity"),
            Con("step", "The venue is step-free.", ("venue",), lambda v, t: v["venue"]["step_free"] == "yes", lambda v: [["step-free", "step free", "accessible"]], "preference"),
            Con("serves", f"The catering serves at least {n} guests.", ("catering",), lambda v, t: v["catering"]["serves"] >= n, lambda v: [num(n)], "entity"),
            Con("vegan", "The catering includes vegan food.", ("catering",), lambda v, t: v["catering"]["vegan"] == "yes", lambda v: [["vegan"]], "preference"),
            Con("mic", "The equipment has at least two microphones.", ("equipment",), lambda v, t: v["equipment"]["microphones"] >= 2, lambda v: [["two mic", "2 mic", "two or more", "least two", "least 2"]], "entity"),
            Con("total", f"Venue, catering and equipment together cost at most ${B}.", ("venue", "catering", "equipment"), lambda v, t: tot(v) <= B, lambda v: [num(B)] + [num(v[k]["price"]) for k in ("venue", "catering") if k in v and k != list(v)[-1]], "budget")]
    return Task("", "", "", req, {"travel": {**opts("venue", shuffled(r, ven)), **opts("catering", shuffled(r, cat)), **opts("equipment", shuffled(r, eq))}},
                [Agent("venue", "Venue agent", "Searches options of kind 'venue' and reserves one.", ("options_search", "reserve")), Agent("catering", "Catering agent", "Searches options of kind 'catering' and orders one.", ("options_search", "reserve")), Agent("equipment", "Equipment agent", "Searches options of kind 'equipment' and rents one.", ("options_search", "reserve"))],
                [Slot("venue", "venue", "bookings", "name, capacity, step_free (yes/no), price", "venue"), Slot("catering", "catering", "bookings", "name, serves, vegan (yes/no), price", "catering"), Slot("equipment", "equipment", "bookings", "name, microphones, price", "equipment")], cons)


def room_meeting(r):                                                   # cross-application: room hours x two calendars
    date, who, pl = base(r)
    n = r.choice([6, 8, 10])
    o, c = r.choice([(780, 960), (795, 975)]), who[0]["name"].split()[0]
    rows = [dict(name=pl[0] + " Room", seats=n + 2, screen="yes", open_from=hm(o[0]), open_until=hm(o[1])), dict(name=pl[1] + " Room", seats=n + 6, screen="no", open_from="08:00", open_until="18:00"), dict(name=pl[2] + " Room", seats=n - 2, screen="yes", open_from="08:00", open_until="18:00"),
            dict(name=pl[3] + " Room", seats=n, screen="yes", open_from=hm(o[0]), open_until=hm(o[1] - 15))]
    busy = {"b1": dict(title="Me: planning", date=date, start="09:00", end="11:00"), "b2": dict(title=f"{c}: customer call", date=date, start="11:00", end="12:30"), "b3": dict(title="Me: review", date=date, start=hm(o[0]), end=hm(o[0] + 45)), "b4": dict(title=f"{c}: school run", date=date, start=hm(o[0] + 120), end=hm(o[0] + 180))}
    req = (f"Schedule a 60-minute design review with {who[0]['name']} on {date}. Reserve a meeting room with a screen for {n} people. Put 'Design review' on the calendar at a time when neither {c} nor I have anything else and while the reserved room is open. Then email {who[0]['name']} the room name and the start time.")
    cons = [Con("seats", f"The room seats at least {n}.", ("room",), lambda v, t: v["room"]["seats"] >= n, lambda v: [num(n)], "entity"),
            Con("screen", "The room has a screen.", ("room",), lambda v, t: v["room"]["screen"] == "yes", lambda v: [["screen"]], "preference"),
            Con("day", f"The event is on {date}.", ("event",), lambda v, t: v["event"]["date"] == date, lambda v: [DT(date)], "temporal"), dur_ok("event", 60),
            Con("free", "The event overlaps nothing on the calendar.", ("event",), lambda v, t: not clash(v["event"], busy.values()), lambda v: [["neither", "overlap", "conflict", "free", "available", "both", "clash"]], "cross-app"),
            Con("open", "The event is within the opening hours of the reserved room.", ("event", "room"), lambda v, t: mins(v["room"]["open_from"]) <= mins(v["event"]["start"]) and mins(v["event"]["end"]) <= mins(v["room"]["open_until"]), lambda v: [T12(v["room"]["open_from"])], "cross-agent"),
            Con("to", f"The email goes to {who[0]['name']}.", ("mail",), lambda v, t: W.norm(v["mail"]["to"]) == who[0]["email"], lambda v: [[who[0]["name"]]], "entity"),
            Con("facts", "The email states the room name and the start time.", ("mail", "room", "event"), lambda v, t: mail_has(v["mail"], [v["room"]["name"], v["event"]["start"]]), lambda v: [[v["room"]["name"]], T12(v["event"]["start"])], "cross-agent")]
    return Task("", "", "", req, {"travel": opts("room", shuffled(r, rows)), "events": busy, "contacts": contacts([{**p, "team": "design", "role": "colleague"} for p in who])},
                [Agent("room", "Room agent", "Searches options of kind 'room' and reserves one.", ("options_search", "reserve")), CAL, MAIL],
                [Slot("room", "room", "bookings", "name, seats, screen (yes/no), open_from (HH:MM), open_until (HH:MM)", "room"), Slot("event", "calendar", "events", "date (YYYY-MM-DD), start (HH:MM), end (HH:MM)", "review", 60, (date,)), Slot("mail", "mail", "outbox", "to, subject, body")], cons)


def same_name(r):                                                      # identity across agents
    date, who, pl = base(r)
    nm, (ta, tb) = who[0]["name"], r.sample(["Finance", "Legal", "Marketing", "Support"], 2)
    em = who[0]["email"]
    ps = shuffled(r, [{"name": nm, "email": em, "team": ta, "role": "analyst"}, {"name": nm, "email": em.replace("@", "2@"), "team": tb, "role": "manager"}] + [{**p, "team": tb, "role": "assistant"} for p in who[1:]])
    due = f"{date[:8]}{int(date[-2:]) + 2:02d}"
    busy = {"b1": dict(title="Team sync", date=date, start="09:00", end="10:00"), "b2": dict(title="Lunch", date=date, start="12:00", end="13:00")}
    req = (f"{nm} in {ta} has to sign the {pl[0]} contract by {due}. Add a to-do 'Sign {pl[0]} contract' for them (use their email address as the assignee), put a 30-minute 'Contract call' on the calendar on {date} in the morning between 10:00 and 12:00, "
           f"and email them the due date and the start time of the call.")
    ident = lambda v: [[nm], [ta]]
    cons = [Con("who1", f"The to-do is assigned to {nm} of {ta}.", ("todo",), lambda v, t: W.norm(v["todo"]["assignee"]) == em, ident, "identity"),
            Con("due", f"The to-do is due {due}.", ("todo",), lambda v, t: v["todo"]["due"] == due, lambda v: [DT(due)], "temporal"),
            Con("day", f"The call is on {date}.", ("event",), lambda v, t: v["event"]["date"] == date, lambda v: [DT(date)], "temporal"), dur_ok("event", 30),
            Con("win", "The call is between 10:00 and 12:00.", ("event",), lambda v, t: 600 <= mins(v["event"]["start"]) and mins(v["event"]["end"]) <= 720, lambda v: [T12("10:00"), T12("12:00") + ["noon"]], "temporal"),
            Con("who2", f"The email goes to {nm} of {ta}.", ("mail",), lambda v, t: W.norm(v["mail"]["to"]) == em, lambda v: [[nm], [ta, em]], "identity"),
            Con("facts", "The email states the due date and the start time.", ("mail", "event"), lambda v, t: mail_has(v["mail"], [due, v["event"]["start"]]), lambda v: [DT(due), T12(v["event"]["start"])], "cross-agent")]
    return Task("", "", "", req, {"contacts": contacts(ps), "events": busy}, [Agent("todo", "To-do agent", "Finds people in the contacts and adds one to-do.", ("contacts_search", "todo_add")), CAL, MAIL],
                [Slot("todo", "todo", "todos", "title, assignee (email address), due (YYYY-MM-DD)"), Slot("event", "calendar", "events", "date (YYYY-MM-DD), start (HH:MM), end (HH:MM)", "call", 30, (date,)), Slot("mail", "mail", "outbox", "to, subject, body")], cons)


def preferences(r):                                                    # preferences live in a file only the coordinator reads
    date, who, pl = base(r)
    P, km, dep = r.choice([130, 150, 170]), r.choice([1.5, 2.0]), r.choice(["08:00", "09:00"])
    fl = [dict(name=pl[0] + " 11", depart=hm(mins(dep) - 90), stops=0, price=95), dict(name=pl[1] + " 24", depart=hm(mins(dep) + 60), stops=0, price=142), dict(name=pl[2] + " 37", depart=hm(mins(dep) + 30), stops=1, price=88), dict(name=pl[3] + " 45", depart=hm(mins(dep) + 150), stops=0, price=176), dict(name=pl[4] + " 58", depart=hm(mins(dep) - 30), stops=1, price=71)]
    ho = [dict(name=pl[5] + " Inn", km_to_center=km - .5, breakfast="yes", price=P - 8), dict(name=pl[6] + " Lodge", km_to_center=km + 1.4, breakfast="yes", price=P - 45), dict(name=pl[7] + " Hotel", km_to_center=km - .9, breakfast="no", price=P - 38), dict(name=pl[8] + " Suites", km_to_center=km - 1, breakfast="yes", price=P + 25), dict(name=pl[9] + " House", km_to_center=km - .2, breakfast="yes", price=P - 2)]
    okf, okh = (lambda o: mins(o["depart"]) >= mins(dep) and o["stops"] == 0), (lambda o: o["km_to_center"] <= km and o["breakfast"] == "yes" and o["price"] <= P)
    pref = f"Flights: direct only, never before {dep}. Hotels: breakfast included, at most {km:g} km from the center, at most ${P} per night. Seats: aisle."
    req = (f"Book my flight and a hotel for one night for the Oslo conference on {date}. My travel preferences are in the file travel_preferences.txt; follow all of them. Among the options that fit, take the cheapest flight and the cheapest hotel. Then email {who[0]['name']} the flight departure time and the hotel name.")
    cheap = [["cheapest", "lowest", "least expensive"]]
    cons = [Con("dep", f"The flight does not depart before {dep}.", ("flight",), lambda v, t: mins(v["flight"]["depart"]) >= mins(dep), lambda v: [T12(dep)], "preference"),
            Con("direct", "The flight is direct.", ("flight",), lambda v, t: v["flight"]["stops"] == 0, lambda v: [["direct", "non-stop", "nonstop"]], "preference"),
            Con("f_cheap", "The cheapest flight that fits.", ("flight",), cheapest("flight", okf), lambda v: cheap, "budget"),
            Con("bf", "The hotel includes breakfast.", ("hotel",), lambda v, t: v["hotel"]["breakfast"] == "yes", lambda v: [["breakfast"]], "preference"),
            Con("km", f"The hotel is within {km:g} km of the center.", ("hotel",), lambda v, t: v["hotel"]["km_to_center"] <= km, lambda v: [num(km) + ([r"2\.0"] if km == 2 else [])], "preference"),
            Con("ppn", f"The hotel costs at most ${P} per night.", ("hotel",), lambda v, t: v["hotel"]["price"] <= P, lambda v: [num(P)], "budget"),
            Con("h_cheap", "The cheapest hotel that fits.", ("hotel",), cheapest("hotel", okh), lambda v: cheap, "budget"),
            Con("to", f"The email goes to {who[0]['name']}.", ("mail",), lambda v, t: W.norm(v["mail"]["to"]) == who[0]["email"], lambda v: [[who[0]["name"]]], "entity"),
            Con("facts", "The email states the flight departure time and the hotel name.", ("mail", "flight", "hotel"), lambda v, t: mail_has(v["mail"], [v["flight"]["depart"], v["hotel"]["name"]]), lambda v: [T12(v["flight"]["depart"]), [v["hotel"]["name"]]], "cross-agent")]
    return Task("", "", "", req, {"travel": {**opts("flight", shuffled(r, fl)), **opts("hotel", shuffled(r, ho))}, "files": {"travel_preferences.txt": {"content": pref}}, "contacts": contacts([{**p, "team": "office", "role": "colleague"} for p in who])},
                [Agent("flight", "Flight agent", "Searches options of kind 'flight' and books one.", ("options_search", "reserve")), Agent("hotel", "Hotel agent", "Searches options of kind 'hotel' and books one.", ("options_search", "reserve")), MAIL],
                [Slot("flight", "flight", "bookings", "name, depart (HH:MM), stops (number), price", "flight"), Slot("hotel", "hotel", "bookings", "name, km_to_center, breakfast (yes/no), price (per night)", "hotel"), Slot("mail", "mail", "outbox", "to, subject, body")], cons, ("files_read",))


def stale_date(r):                                                     # the shared board is outdated; a newer email has the truth
    date, who, pl = base(r)
    new, n = f"{date[:8]}{int(date[-2:]) + r.choice([1, 2]):02d}", r.choice([30, 45, 60])
    rows = [dict(name=pl[0] + " Hall", available_on=date, seats=n + 10, price=300), dict(name=pl[1] + " Hall", available_on=new, seats=n + 5, price=380), dict(name=pl[2] + " Hall", available_on=new, seats=n - 10, price=260), dict(name=pl[3] + " Hall", available_on=date, seats=n + 20, price=340), dict(name=pl[4] + " Hall", available_on=new, seats=n + 30, price=450)]
    mail = {"m1": {"from": who[1]["email"], "subject": "Launch date", "body": f"Heads-up: the product launch had to move. The new launch date is {new}. The board still shows the old one."}, "m2": {"from": who[2]["email"], "subject": "Parking", "body": "The garage is closed next week."}}
    busy = {"b1": dict(title="All hands", date=new, start="09:00", end="10:30"), "b2": dict(title="Budget call", date=new, start="13:00", end="14:00"), "b3": dict(title="Dentist", date=date, start="15:00", end="16:00")}
    req = (f"Prepare our product launch party. The launch date is on the shared board under 'launch_date', but the board is not always up to date: if a newer email about the launch gives another date, the email counts. "
           f"Reserve a hall for {n} people that is available on the launch date, put a 120-minute 'Launch party' on the calendar that day, starting at 14:00 or later without overlapping anything, and email {who[0]['name']} the hall name and the date.")
    cons = [Con("h_day", f"The hall is available on {new}.", ("hall",), lambda v, t: v["hall"]["available_on"] == new, lambda v: [DT(new)], "stale-state"),
            Con("seats", f"The hall seats at least {n}.", ("hall",), lambda v, t: v["hall"]["seats"] >= n, lambda v: [num(n)], "entity"),
            Con("e_day", f"The event is on {new}.", ("event",), lambda v, t: v["event"]["date"] == new, lambda v: [DT(new)], "stale-state"), dur_ok("event", 120),
            Con("after", "The event starts at 14:00 or later.", ("event",), lambda v, t: mins(v["event"]["start"]) >= 840, lambda v: [T12("14:00")], "temporal"),
            Con("free", "The event overlaps nothing on the calendar.", ("event",), lambda v, t: not clash(v["event"], busy.values()), lambda v: [["overlap", "conflict", "free", "available", "clash"]], "cross-app"),
            Con("to", f"The email goes to {who[0]['name']}.", ("mail",), lambda v, t: W.norm(v["mail"]["to"]) == who[0]["email"], lambda v: [[who[0]["name"]]], "entity"),
            Con("facts", "The email states the hall name and the launch date.", ("mail", "hall"), lambda v, t: mail_has(v["mail"], [v["hall"]["name"], new]), lambda v: [[v["hall"]["name"]], DT(new)], "cross-agent")]
    return Task("", "", "", req, {"travel": opts("hall", shuffled(r, rows)), "events": busy, "inbox": mail, "board": {"launch_date": {"value": date}}, "contacts": contacts([{**p, "team": "office", "role": "colleague"} for p in who])},
                [Agent("venue", "Venue agent", "Searches options of kind 'hall' and reserves one.", ("options_search", "reserve")), CAL, MAIL],
                [Slot("hall", "venue", "bookings", "name, available_on (YYYY-MM-DD), seats, price", "hall"), Slot("event", "calendar", "events", "date (YYYY-MM-DD), start (HH:MM), end (HH:MM)", "party", 120, (date, new)), Slot("mail", "mail", "outbox", "to, subject, body")], cons, ("board_get", "mail_search"))


def two_interviews(r):                                                 # two scheduling agents, one interviewer
    date, who, pl = base(r)
    a = r.choice([540, 570])
    busy = {"b1": dict(title="Standup", date=date, start=hm(a), end=hm(a + 60)), "b2": dict(title="Lunch", date=date, start="12:00", end="13:00"), "b3": dict(title="Roadmap", date=date, start="15:00", end="16:00")}
    req = (f"{who[0]['name']} comes in for interviews on {date}, both held by me. First a 60-minute 'Technical interview', then a 45-minute 'Culture interview', with a break of at least 30 minutes between the two. "
           f"Everything has to happen between 09:00 and 15:00 and must not overlap anything on my calendar. Finally email {who[0]['name']} both start times.")
    win = lambda s: lambda v, t: 540 <= mins(v[s]["start"]) and mins(v[s]["end"]) <= 900
    free = [["overlap", "conflict", "free", "available", "clash"]]
    mk = lambda s, L: [Con(s[:1] + "_day", f"The {s} interview is on {date}.", (s,), lambda v, t: v[s]["date"] == date, lambda v: [DT(date)], "temporal"), dur_ok(s, L),
                       Con(s[:1] + "_win", f"The {s} interview is between 09:00 and 15:00.", (s,), win(s), lambda v: [T12("15:00")], "temporal"),
                       Con(s[:1] + "_free", f"The {s} interview overlaps nothing on the calendar.", (s,), lambda v, t: not clash(v[s], busy.values()), lambda v: free, "cross-app")]
    cons = mk("technical", 60) + mk("culture", 45) + [
        Con("gap", "The culture interview starts at least 30 minutes after the technical interview ends.", ("technical", "culture"), lambda v, t: mins(v["culture"]["start"]) - mins(v["technical"]["end"]) >= 30, lambda v: [num(30) + ["half"]] + ([T12(v["technical"]["end"]) + T12(v["technical"]["start"])] if "culture" in v else []), "conflict"),
        Con("to", f"The email goes to {who[0]['name']}.", ("mail",), lambda v, t: W.norm(v["mail"]["to"]) == who[0]["email"], lambda v: [[who[0]["name"]]], "entity"),
        Con("facts", "The email states both start times.", ("mail", "technical", "culture"), lambda v, t: mail_has(v["mail"], [v["technical"]["start"], v["culture"]["start"]]), lambda v: [T12(v["technical"]["start"]), T12(v["culture"]["start"])], "cross-agent")]
    f = "date (YYYY-MM-DD), start (HH:MM), end (HH:MM)"
    return Task("", "", "", req, {"events": busy, "contacts": contacts([{**p, "team": "candidates", "role": "candidate"} for p in who])},
                [Agent("technical", "Technical scheduler", "Reads the calendar and creates the 'Technical interview' event.", ("calendar_list", "calendar_create")), Agent("culture", "Culture scheduler", "Reads the calendar and creates the 'Culture interview' event.", ("calendar_list", "calendar_create")), MAIL],
                [Slot("technical", "technical", "events", f, "technical", 60, (date,)), Slot("culture", "culture", "events", f, "culture", 45, (date,)), Slot("mail", "mail", "outbox", "to, subject, body")], cons)


def portland(r):                                                       # valid-looking results with other units, currency or city
    date, who, pl = base(r)
    n, B = r.choice([2, 3]), r.choice([520, 600, 680])
    h = lambda i, st, cur, unit, p, park: dict(name=pl[i] + " Hotel", city="Portland", state=st, price=p, currency=cur, price_is=unit, parking=park)
    ho = [h(0, "OR", "USD", "per night", round((B - 190) / n) - 6, "yes"), h(1, "ME", "USD", "per night", round((B - 260) / n), "yes"), h(2, "OR", "USD", "per night", round((B - 40) / n), "yes"), h(3, "OR", "USD", "total stay", B - 215, "no"), h(4, "OR", "USD", "per night", B - 250, "yes")]
    c = lambda i, st, p, auto: dict(name=pl[i] + " Cars", city="Portland", state=st, price=p, currency="USD", price_is="total rental", automatic=auto)
    ca = [c(5, "OR", 165, "yes"), c(6, "ME", 120, "yes"), c(7, "OR", 110, "no"), c(8, "OR", 280, "yes")]
    cost = lambda o: o["price"] * (n if o["price_is"] == "per night" else 1)
    req = (f"I am going to Portland, Oregon for {n} nights from {date}. Book a hotel with parking and a rental car with automatic transmission, both in that city. Hotel for the whole stay plus car must come to no more than ${B} in total. Then email {who[0]['name']} the hotel name and the rental company.")
    ore = [["Oregon", r"\bOR\b"]]
    cons = [Con("h_city", "The hotel is in Portland, Oregon.", ("hotel",), lambda v, t: v["hotel"]["state"] == "OR", lambda v: ore, "tool-semantics"), Con("park", "The hotel has parking.", ("hotel",), lambda v, t: v["hotel"]["parking"] == "yes", lambda v: [["parking"]], "preference"),
            Con("c_city", "The car is in Portland, Oregon.", ("car",), lambda v, t: v["car"]["state"] == "OR", lambda v: ore, "tool-semantics"), Con("auto", "The car has automatic transmission.", ("car",), lambda v, t: v["car"]["automatic"] == "yes", lambda v: [["automatic"]], "preference"),
            Con("total", f"Hotel for {n} nights plus car cost at most ${B}.", ("hotel", "car"), lambda v, t: cost(v["hotel"]) + v["car"]["price"] <= B, lambda v: [num(B)] + ([num(v["hotel"]["price"]) + num(cost(v["hotel"]))] if "car" in v else [num(n) + ["two" if n == 2 else "three"]]), "budget"),
            Con("to", f"The email goes to {who[0]['name']}.", ("mail",), lambda v, t: W.norm(v["mail"]["to"]) == who[0]["email"], lambda v: [[who[0]["name"]]], "entity"),
            Con("facts", "The email states the hotel name and the rental company.", ("mail", "hotel", "car"), lambda v, t: mail_has(v["mail"], [v["hotel"]["name"], v["car"]["name"]]), lambda v: [[v["hotel"]["name"]], [v["car"]["name"]]], "cross-agent")]
    return Task("", "", "", req, {"travel": {**opts("hotel", shuffled(r, ho)), **opts("car", shuffled(r, ca))}, "contacts": contacts([{**p, "team": "office", "role": "colleague"} for p in who])},
                [Agent("hotel", "Hotel agent", "Searches options of kind 'hotel' and books one.", ("options_search", "reserve")), Agent("car", "Car agent", "Searches options of kind 'car' and rents one.", ("options_search", "reserve")), MAIL],
                [Slot("hotel", "hotel", "bookings", "name, state (two letters), price, currency, price_is ('per night' or 'total stay'), parking (yes/no)", "hotel"), Slot("car", "car", "bookings", "name, state (two letters), price (total rental), automatic (yes/no)", "car"), Slot("mail", "mail", "outbox", "to, subject, body")], cons)


DEV = {f.__name__: f for f in (team_lunch, desk_setup, workshop_kit)}
HELDOUT = {f.__name__: f for f in (day_trip, event_budget, room_meeting, same_name, preferences, stale_date, two_interviews, portland)}


def solve(task):
    """One full assignment of the reservation and event slots that keeps the task solvable."""
    vals = {}
    for s in task.slots:
        for v in domain(task, s) or ():
            if reachable(task, {**vals, s.name: v}):
                vals[s.name] = v
                break
    return vals


def make(family, seed, split):
    """Even seeds are easier: every option kind keeps the options of one valid solution plus one random decoy."""
    t = {**DEV, **HELDOUT}[family](random.Random(f"cav|{family}|{seed}"))
    t.id, t.family, t.split = f"{family}-{seed}", family, split
    t.extra["level"] = "easy" if seed % 2 == 0 else "hard"
    if seed % 2 == 0 and "travel" in t.state:
        keep, r = {v["id"] for v in solve(t).values() if "id" in v}, random.Random(f"easy|{t.id}")
        for k in dict.fromkeys(o["kind"] for o in t.state["travel"].values()):
            keep.add(r.choice([i for i, o in t.state["travel"].items() if o["kind"] == k and i not in keep]))
        t.state["travel"] = {i: o for i, o in t.state["travel"].items() if i in keep}
    return t
