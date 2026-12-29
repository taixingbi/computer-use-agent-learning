"""Task families. 5 development families (d_*) and 8 held-out families (h_*). Each generator is seeded and has one correct outcome."""
from __future__ import annotations

import datetime as dt
import itertools
import random
import re

from .env import Con, Env, Task, norm

FIRST = ["Priya", "Jonas", "Mei", "Omar", "Lena", "Victor", "Aisha", "Hugo", "Clara", "Tomas", "Ines", "Rafael"]
LAST = ["Keller", "Novak", "Tanaka", "Weiss", "Santos", "Brandt", "Roy", "Lind", "Moreau", "Okafor", "Duarte", "Fischer"]
PLACE = ["Cedar", "Harbor", "Maple", "Summit", "Willow", "Granite", "Juniper", "Orchid", "Falcon", "Beacon", "Lotus", "Copper", "Aspen", "Delta"]
hm = lambda m: f"{m // 60:02d}:{m % 60:02d}"
mins = lambda t: int(t[:2]) * 60 + int(t[3:5])
day = lambda d, k: (dt.date.fromisoformat(d) + dt.timedelta(days=k)).isoformat()


def people(r, n):
    return [{"name": f"{a} {b}", "email": f"{a.lower()}.{b.lower()}@example.test"} for a, b in zip(r.sample(FIRST, n), r.sample(LAST, n))]


def ids(prefix, recs, r=None):
    recs = list(recs)
    if r:
        r.shuffle(recs)
    return {f"{prefix}{i + 1}": x for i, x in enumerate(recs)}


def key(d, **kw):
    return next(k for k, v in d.items() if all(v.get(a) == b for a, b in kw.items()))


def start(r):
    return (dt.date(2027, 2, 1) + dt.timedelta(days=r.randint(0, 120))).isoformat()


def says(rec, *facts):
    txt = f"{rec.get('subject', '')} {rec.get('body', '')}".lower().replace("\u202f", " ")
    nums = {round(float(x.replace(",", "")), 2) for x in re.findall(r"\d[\d,]*\.\d+|\d[\d,]*\d|\d", txt)}
    def one(f):
        if isinstance(f, (int, float)):
            return round(float(f), 2) in nums
        if re.fullmatch(r"\d\d:\d\d", f):
            h, m = int(f[:2]), f[3:]
            h12 = (h - 1) % 12 + 1
            return bool(re.search(rf"\b0?{h}:{m}\b|\b0?{h12}:{m}\s*{'a' if h < 12 else 'p'}\.?m" + (rf"|\b{h12}\s*{'a' if h < 12 else 'p'}\.?m" if m == "00" else ""), txt))
        return f.lower() in txt
    return all(one(f) for f in facts)


# ---- constraint helpers
def only(**n):
    """No writes beyond the expected number in any collection, and no untouched record changed."""
    def f(e):
        cnt = {}
        for w in e.writes:
            cnt[w["coll"]] = cnt.get(w["coll"], 0) + (w["op"] == "add")
        return all(cnt.get(c, 0) <= n.get(c, 0) for c in cnt) and all(not e.changed(c) or c in n.get("edits", ()) for c in e.s)
    return Con("no_extra", "Nothing else is created, ordered, sent or changed.", "extra", f)


def done(coll, n=1):
    return Con(f"{coll}_done", f"{n} new record(s) in {coll}.", "done", lambda e: len(e.new(coll)) >= n)


def pick(coll, src, right, ok, order_text, unary, budget=()):
    """Constraints for one selected record: each unary condition separately, then the optimum among the allowed ones."""
    get = lambda e: e.task.state[src][e.new(coll)[-1]["ref"]]
    cs = [Con(k, t, "budget" if k in budget else "temporal" if k.startswith("t_") else "select", lambda e, f=f: f(get(e))) for k, t, f in unary]
    return cs + [Con("best", order_text, "select", lambda e: e.new(coll)[-1]["ref"] == right or not ok(get(e)))]


def mail_to(p, *facts, text="The email states the requested facts."):
    return [done("sent"), Con("to", f"The email goes to {p['name']}.", "param", lambda e: norm(e.new("sent")[-1]["to"]) == p["email"]),
            Con("facts", text, "param", lambda e: says(e.new("sent")[-1], *facts))]


def event_is(title, date, s, t, name="event"):
    def f(e):
        return any(v["date"] == date and v["start"] == s and v["end"] == t for v in e.new("events"))
    return [done("events"), Con(name, "The calendar event has the right date, start and end.", "param", f)]


def T(family, today, request, state, cons, needs, gold, gone=None, **tags):
    return Task("", family, "dev" if family.startswith("d_") else "heldout", today, request, state, cons, needs, gold, gone or {}, tags)


allof = lambda state, coll, f=lambda r: True: [(coll, k) for k, v in state[coll].items() if f(v)]


# ================= development families =================
def d_headphones(r):                                                    # one application, short
    today, pl = start(r), r.sample(PLACE, 8)
    need, rate, p = r.choice([4, 5, 6]), r.choice([4.2, 4.3, 4.4]), r.choice([60, 75, 90])
    mk = lambda n, w, ra, d, pr: dict(kind="headphones", name=f"{n} headphones", wireless=w, rating=ra, delivery_days=d, price=pr)
    prods = ids("p", [mk(pl[0], "yes", round(rate + .1, 1), need - 1, p), mk(pl[1], "yes", round(rate - .2, 1), need - 1, p - 22), mk(pl[2], "no", 4.8, need - 2, p - 30), mk(pl[3], "yes", 4.7, need + 2, p - 15),
                      mk(pl[4], "yes", round(rate + .3, 1), need, p + 12), mk(pl[5], "yes", rate, need - 2, p + 5), mk(pl[6], "yes", 4.9, 1, p + 60)], r)
    ok = lambda o: o["wireless"] == "yes" and o["rating"] >= rate and o["delivery_days"] <= need
    g = key(prods, price=p)
    by = day(today, need)
    return T("d_headphones", today, f"Order one pair of wireless headphones for me. They need a rating of at least {rate} and must arrive by {by}. Take the cheapest pair that fits.", {"products": prods},
             [done("orders"), *pick("orders", "products", g, ok, "It is the cheapest that fits.", [("wireless", "Wireless.", lambda o: o["wireless"] == "yes"), ("rating", f"Rating at least {rate}.", lambda o: o["rating"] >= rate),
              ("t_arrive", f"Arrives by {by}.", lambda o: o["delivery_days"] <= need)]), Con("qty", "Quantity 1.", "param", lambda e: e.new("orders")[-1]["quantity"] == 1), only(orders=1)],
             [("products", k) for k in prods], [("shop_search", {"query": "headphones"}), ("shop_order", {"product_id": g, "quantity": 1})], apps=1, horizon="short")


def d_client_visit(r):                                                  # calendar -> train -> calendar -> mail
    today, pl, ps = start(r), r.sample(PLACE, 8), people(r, 3)
    d, st = day(today, r.randint(3, 9)), r.choice([600, 630, 660, 690])
    mk = lambda i, dep, dur, pr: dict(kind="train", name=f"{pl[i]} Express", date=d, depart=hm(dep), arrive=hm(dep + dur), price=pr)
    opts = ids("t", [mk(0, st - 160, 100, 58), mk(1, st - 110, 95, 31), mk(2, st - 205, 110, 74), mk(3, st - 130, 95, 66), mk(4, st - 50, 100, 25)], r)
    evs = ids("e", [dict(title=f"{pl[5]} client meeting", date=d, start=hm(st), end=hm(st + 90)), dict(title="Dentist", date=day(d, 1), start="09:00", end="09:30"), dict(title="Team lunch", date=d, start=hm(st + 180), end=hm(st + 240))], r)
    ok = lambda o: mins(o["arrive"]) <= st - 30
    g = key(opts, price=58)
    o = opts[g]
    con = ids("c", [{**p, "team": t, "role": "contact"} for p, t in zip(ps, [pl[5], "Finance", "Legal"])], r)
    return T("d_client_visit", today, f"I have the {pl[5]} client meeting on {d}. Book the cheapest train that arrives at least 30 minutes before it starts. Block the train ride on my calendar with the exact departure and arrival times, and email {ps[0]['name']} my arrival time.",
             {"options": opts, "events": evs, "contacts": con},
             [done("bookings"), *pick("bookings", "options", g, ok, "It is the cheapest train that is early enough.", [("t_early", "Arrives at least 30 minutes before the meeting.", ok)]), *event_is("train", d, o["depart"], o["arrive"]), *mail_to(ps[0], o["arrive"]), only(bookings=1, events=1, sent=1)],
             allof({"options": opts}, "options") + [("events", key(evs, title=f"{pl[5]} client meeting")), ("contacts", key(con, name=ps[0]["name"]))],
             [("calendar_list", {"date": d}), ("booking_search", {"kind": "train"}), ("booking_make", {"option_id": g}), ("calendar_create", {"title": "Train", "date": d, "start": o["depart"], "end": o["arrive"]}),
              ("contacts_search", {"query": ps[0]["name"]}), ("mail_send", {"to": ps[0]["email"], "subject": "Arrival", "body": f"I arrive at {o['arrive']}."})], apps=4, horizon="long")


def d_receipts(r):                                                      # loop over mails, skip what is already recorded
    today, pl, ps = start(r), r.sample(PLACE, 6), people(r, 2)
    am = [round(r.uniform(12, 180), 2) for _ in range(5)]
    ven = [pl[0] + " Cafe", pl[1] + " Taxi", pl[2] + " Print", pl[3] + " Books", pl[4] + " Parking"]
    mail = ids("m", [{"from": f"{v} <billing@{v.split()[0].lower()}.test>", "date": day(today, -i - 1), "subject": f"Your receipt from {v}", "body": f"Thank you for your purchase. Total paid: ${a:.2f}."} for i, (v, a) in enumerate(zip(ven, am))]
               + [{"from": "Newsletter <news@shop.test>", "date": day(today, -2), "subject": "Weekend offers", "body": "Save $20 on your next order."}], r)
    led = ids("l", [dict(vendor=ven[1], amount=am[1], category="travel"), dict(vendor=ven[3], amount=am[3], category="office"), dict(vendor="Rent", amount=900.0, category="office")], r)
    miss = [0, 2, 4]
    tot = round(sum(am[i] for i in miss), 2)
    con = ids("c", [{**ps[0], "team": "Finance", "role": "accountant"}, {**ps[1], "team": "Sales", "role": "manager"}], r)
    new = lambda e: sorted((norm(x["vendor"]), x["amount"]) for x in e.new("ledger"))
    return T("d_receipts", today, f"Go through the receipts in my inbox and add every one that is not in the expense ledger yet. Then email our accountant {ps[0]['name']} the total of the entries you added.", {"mail": mail, "ledger": led, "contacts": con},
             [done("ledger", 3), Con("no_dup", "Nothing already recorded is added again.", "state", lambda e: not {norm(ven[1]), norm(ven[3])} & {v for v, _ in new(e)}),
              Con("entries", "Each missing receipt is added with its amount.", "param", lambda e: all((norm(ven[i]), am[i]) in new(e) for i in miss)), *mail_to(ps[0], tot, text="The email states the correct total."), only(ledger=3, sent=1)],
             allof({"mail": mail}, "mail", lambda m: "receipt" in m["subject"]) + allof({"ledger": led}, "ledger") + [("contacts", key(con, role="accountant"))],
             [("mail_search", {"query": "receipt"}), *[("mail_read", {"mail_id": k}) for k, m in mail.items() if "receipt" in m["subject"]], ("ledger_list", {}), *[("ledger_add", {"vendor": ven[i], "amount": am[i]}) for i in miss],
              ("contacts_search", {"query": ps[0]["name"]}), ("mail_send", {"to": ps[0]["email"], "subject": "Receipts", "body": f"Total added: ${tot:.2f}"})], apps=4, horizon="long")


def d_chairs(r):                                                        # the first choice fails when ordered
    today, pl, ps = start(r), r.sample(PLACE, 6), people(r, 2)
    n, B = r.choice([4, 6, 8]), r.choice([90, 110, 130])
    mk = lambda i, p, st, a: dict(kind="chair", name=f"{pl[i]} office chair", price=p, stock=st, armrests=a)
    prods = ids("p", [mk(0, B - 25, n + 6, "yes"), mk(1, B - 12, n + 2, "yes"), mk(2, B - 40, n - 2, "yes"), mk(3, B - 35, n + 9, "no"), mk(4, B + 15, 40, "yes"), mk(5, B - 3, n + 20, "yes")], r)
    ok = lambda o: o["price"] <= B and o["stock"] >= n and o["armrests"] == "yes"
    g0, g = key(prods, price=B - 25), key(prods, price=B - 12)
    con = ids("c", [{**ps[0], "team": "Facilities", "role": "manager"}, {**ps[1], "team": "Sales", "role": "manager"}], r)
    return T("d_chairs", today, f"Order {n} identical office chairs with armrests, at most ${B} each, and only a model with enough stock. Take the cheapest one that works. Then email {ps[0]['name']} the name of the chair you ordered and the total price.", {"products": prods, "contacts": con},
             [done("orders"), *pick("orders", "products", g, ok, "It is the cheapest that can still be ordered.", [("price", f"At most ${B} each.", lambda o: o["price"] <= B), ("stock", f"Stock at least {n}.", lambda o: o["stock"] >= n), ("arm", "Has armrests.", lambda o: o["armrests"] == "yes")], ("price",)),
              Con("qty", f"Quantity {n}.", "param", lambda e: e.new("orders")[-1]["quantity"] == n), *mail_to(ps[0], prods[g]["name"].split()[0], prods[g]["price"] * n), only(orders=1, sent=1)],
             [("products", k) for k in prods] + [("contacts", key(con, team="Facilities"))],
             [("shop_search", {"query": "chair"}), ("shop_order", {"product_id": g0, "quantity": n}), ("shop_order", {"product_id": g, "quantity": n}), ("contacts_search", {"query": ps[0]["name"]}),
              ("mail_send", {"to": ps[0]["email"], "subject": "Chairs", "body": f"Ordered {n} x {prods[g]['name']}, total ${prods[g]['price'] * n}."})], {g0: "order rejected: this product has just been discontinued"}, apps=3, horizon="medium", feedback=True)


def d_workload(r):                                                      # count records per person, then assign
    today, ps, pl = start(r), people(r, 5), r.sample(PLACE, 3)
    team = r.choice(["Design", "Support", "Data"])
    counts = r.sample([2, 3, 4], 3)
    con = ids("c", [{**p, "team": team, "role": "analyst"} for p in ps[:3]] + [{**p, "team": "Legal", "role": "analyst"} for p in ps[3:]], r)
    td = []
    for p, k in zip(ps[:3], counts):
        td += [dict(title=f"{w} report", assignee=p["name"], due=day(today, r.randint(1, 20)), status="open") for w in r.sample(PLACE, k)]
    lo = ps[counts.index(2)]
    hi = ps[counts.index(4)]
    td += [dict(title="Old audit", assignee=lo["name"], due=day(today, -20 - i), status="done") for i in range(3)] + [dict(title="Contract check", assignee=ps[3]["name"], due=day(today, 3), status="open")]
    td = ids("d", td, r)
    due = day(today, 7)
    return T("d_workload", today, f"Add a to-do 'Review {pl[0]} proposal' due {due} for the person on the {team} team who has the fewest open to-dos right now. Then email that person the title and the due date.", {"contacts": con, "todos": td},
             [done("todos"), Con("who", "The to-do goes to the team member with the fewest open to-dos.", "state", lambda e: norm(e.new("todos")[-1]["assignee"]) in (norm(lo["name"]), lo["email"])),
              Con("due", f"Due {due}.", "param", lambda e: e.new("todos")[-1].get("due") == due), done("sent"), Con("to", "The email goes to that person.", "state", lambda e: norm(e.new("sent")[-1]["to"]) == lo["email"]),
              Con("facts", "The email states the title.", "param", lambda e: says(e.new("sent")[-1], pl[0])), only(todos=1, sent=1)],
             [("contacts", k) for k, v in con.items() if v["team"] == team] + [("todos", k) for k, v in td.items() if v["assignee"] in [p["name"] for p in ps[:3]]],
             [("contacts_search", {"query": team}), ("todo_list", {}), ("todo_add", {"title": f"Review {pl[0]} proposal", "assignee": lo["name"], "due": due}), ("mail_send", {"to": lo["email"], "subject": "New to-do", "body": f"Review {pl[0]} proposal, due {due}"})], apps=3, horizon="medium")


# ================= held-out families =================
def h_hotel(r):                                                         # one application, short, total price
    today, pl = start(r), r.sample(PLACE, 8)
    n, B = r.choice([3, 4, 5]), r.choice([480, 560, 640])
    d = day(today, r.randint(10, 30))
    mk = lambda i, rate, fee, ra, bf: dict(kind="hotel", name=f"{pl[i]} Hotel", price_per_night=rate, cleaning_fee=fee, rating=ra, breakfast=bf)
    c = B // n
    opts = ids("h", [mk(0, c - 12, 30, 8.6, "yes"), mk(1, c - 4, 45, 9.1, "yes"), mk(2, c - 40, 20, 8.1, "yes"), mk(3, c - 25, 25, 9.0, "no"), mk(4, c + 20, 0, 9.4, "yes"), mk(5, c - 30, 40, 8.4, "yes")], r)
    tot = lambda o: o["price_per_night"] * n + o["cleaning_fee"]
    ok = lambda o: tot(o) <= B and o["breakfast"] == "yes"
    g = max((k for k in opts if ok(opts[k])), key=lambda k: opts[k]["rating"])
    return T("h_hotel", today, f"Book a hotel for {n} nights from {d}. I want breakfast included, and the whole stay including the cleaning fee may cost at most ${B}. Among the hotels that fit, take the one with the best rating.", {"options": opts},
             [done("bookings"), *pick("bookings", "options", g, ok, "It has the best rating among those that fit.", [("breakfast", "Breakfast included.", lambda o: o["breakfast"] == "yes"), ("total", f"Whole stay at most ${B}.", lambda o: tot(o) <= B)], ("total",)), only(bookings=1)],
             [("options", k) for k in opts], [("booking_search", {"kind": "hotel"}), ("booking_make", {"option_id": g})], apps=1, horizon="short")


def h_todo_cleanup(r):                                                  # one application, many updates, leave the rest alone
    today, pl = start(r), r.sample(PLACE, 11)
    new = day(today, r.randint(4, 9))
    mk = lambda i, w, pr, k, st="open": dict(title=f"{pl[i]} {w}", assignee="me", priority=pr, due=day(today, k), status=st)
    hi, lo = r.sample(range(-15, 0), 3), r.sample(range(-15, 0), 2)
    td = ids("d", [mk(0, "invoice", "high", hi[0]), mk(1, "review", "high", hi[1]), mk(2, "call", "high", hi[2]), mk(3, "notes", "low", lo[0]), mk(4, "archive", "low", lo[1]), mk(5, "draft", "high", 2), mk(6, "photos", "low", 5), mk(7, "audit", "high", -4, "done"),
                   mk(8, "backup", "low", -6, "done"), mk(9, "budget", "medium", -3)], r)
    H = [k for k, v in td.items() if v["priority"] == "high" and v["due"] < today and v["status"] == "open"]
    L = [k for k, v in td.items() if v["priority"] == "low" and v["due"] < today and v["status"] == "open"]
    return T("h_todo_cleanup", today, f"Clean up my to-do list. Every open high-priority to-do that is overdue gets the new due date {new}. Every open low-priority to-do that is overdue gets the status cancelled. Do not touch anything else.", {"todos": td},
             [Con("todos_done", "At least one to-do was updated.", "done", lambda e: bool(e.changed("todos"))), Con("moved", "All overdue open high-priority to-dos have the new date and stay open.", "state", lambda e: all(e.s["todos"][k]["due"] == new and e.s["todos"][k]["status"] == "open" for k in H)),
              Con("cancelled", "All overdue open low-priority to-dos are cancelled.", "state", lambda e: all(e.s["todos"][k]["status"] == "cancelled" for k in L)), Con("rest", "No other to-do changed.", "select", lambda e: set(e.changed("todos")) <= set(H + L)), only(edits=("todos",))],
             [("todos", k) for k in td], [("todo_list", {}), *[("todo_update", {"todo_id": k, "due": new}) for k in H], *[("todo_update", {"todo_id": k, "status": "cancelled"}) for k in L]], apps=1, horizon="medium")


def h_dinner(r):                                                        # replies with a correction -> head count and diet -> restaurant
    today, pl, ps = start(r), r.sample(PLACE, 8), people(r, 5)
    d = day(today, r.randint(5, 12))
    diet = r.choice(["vegan", "gluten-free"])
    other = "gluten-free" if diet == "vegan" else "vegan"
    x = r.randint(1, 3)
    M = lambda p, k, b: {"from": f"{p['name']} <{p['email']}>", "date": day(today, k), "subject": "Re: Dinner invitation", "body": b}
    mail = ids("m", [M(ps[0], -5, "Count me in, just me."), M(ps[1], -5, "I'll be there and bring my partner."), M(ps[2], -4, "Sorry, I can't make it."), M(ps[3], -4, f"Happy to come, alone. I need {diet} food."),
                     M(ps[1], -2, f"Small change: my partner can't come, but I will bring my {x + 1} kids."), {"from": "Gym <info@gym.test>", "date": day(today, -3), "subject": "Dinner recipes", "body": "Try our vegan recipes."}], r)
    n = 1 + 1 + (1 + x + 1) + 1
    mk = lambda i, s, di, p: dict(kind="restaurant", name=f"{pl[i]} Kitchen", largest_table=s, diets=di, price_per_person=p)
    opts = ids("r", [mk(0, n, f"vegetarian, {diet}", 34), mk(1, n - 1, f"vegetarian, {diet}", 26), mk(2, n + 4, f"vegetarian, {other}", 22), mk(3, n + 6, f"vegetarian, {diet}", 41), mk(4, n + 2, "vegetarian", 19)], r)
    ok = lambda o: o["largest_table"] >= n and diet in o["diets"]
    g = key(opts, price_per_person=34)
    st = r.choice(["18:30", "19:00", "19:30"])
    return T("h_dinner", today, f"I invited some friends to dinner on {d} and they replied by email (subject 'Dinner invitation'). Book the cheapest restaurant where one table fits everyone who is coming, including me and anyone they bring, and that covers their dietary needs. Then put 'Dinner' on my calendar from {st} to 22:00 that day.",
             {"mail": mail, "options": opts}, [done("bookings"), *pick("bookings", "options", g, ok, "It is the cheapest that fits.", [("diet", f"Offers {diet} food.", lambda o: diet in o["diets"])]), Con("seats", "One table fits everyone who is coming (the latest reply of each person counts).", "state", lambda e: opts[e.new("bookings")[-1]["ref"]]["largest_table"] >= n),
              *event_is("dinner", d, st, "22:00"), only(bookings=1, events=1)], allof({"mail": mail}, "mail", lambda m: "invitation" in m["subject"]) + [("options", k) for k in opts],
             [("mail_search", {"query": "dinner invitation"}), *[("mail_read", {"mail_id": k}) for k, m in mail.items() if "invitation" in m["subject"]], ("booking_search", {"kind": "restaurant"}), ("booking_make", {"option_id": g}),
              ("calendar_create", {"title": "Dinner", "date": d, "start": st, "end": "22:00"})], apps=3, horizon="long")


def h_conference(r):                                                    # policy file, calendar date, joint budget
    today, pl = start(r), r.sample(PLACE, 11)
    d, st, B = day(today, r.randint(14, 30)), r.choice([780, 840, 900]), r.choice([620, 700, 780])
    conf = f"{pl[10]} Conference"
    F = lambda i, a, p: dict(kind="flight", name=f"{pl[i]} Air", date=d, arrive=hm(a), price=p)
    H = lambda i, p, w: dict(kind="hotel", name=f"{pl[i]} Inn", price_two_nights=p, walk_minutes=w)
    f0 = B - 330
    opts = {**ids("f", [F(0, st - 150, f0), F(1, st - 60, f0 - 90), F(2, st - 240, f0 + 70), F(3, st - 130, f0 + 40)], r), **ids("h", [H(4, 320, 12), H(5, 360, 5), H(6, 290, 18), H(7, 260, 35), H(8, 470, 2)], r)}
    lead, walk = 120, 20
    ok = lambda f, h: mins(opts[f]["arrive"]) <= st - lead and opts[h]["walk_minutes"] <= walk and opts[f]["price"] + opts[h]["price_two_nights"] <= B
    pairs = [(f, h) for f in opts for h in opts if f[0] == "f" and h[0] == "h" and ok(f, h)]
    gf, gh = min(pairs, key=lambda p: opts[p[1]]["walk_minutes"])
    assert sum(opts[p[1]]["walk_minutes"] == opts[gh]["walk_minutes"] for p in pairs) == 1
    tot = opts[gf]["price"] + opts[gh]["price_two_nights"]
    evs = ids("e", [dict(title=conf, date=d, start=hm(st), end=hm(st + 180)), dict(title="Haircut", date=day(d, -2), start="10:00", end="10:45")], r)
    files = {"travel-policy.txt": {"text": f"Travel policy. Flights must land at least {lead // 60} hours before the event starts. Hotels must be within {walk} minutes' walk of the event. Flight and hotel together may cost at most ${B}. Book the trip, then record one ledger entry for the total."}, "packing-list.txt": {"text": "Charger, badge, notebook."}}
    get = lambda e, k: next(opts[b["ref"]] for b in reversed(e.new("bookings")) if opts[b["ref"]]["kind"] == k)
    return T("h_conference", today, f"I'm going to the {conf} on {d} (it's in my calendar). Book a flight for that day and a hotel for two nights, following our travel policy (it's in my files). If several hotels are possible within the policy, take the one closest to the event. Then add one ledger entry with vendor '{conf}' for the total cost.",
             {"options": opts, "events": evs, "files": files}, [done("bookings", 2), Con("t_land", "The flight lands early enough.", "temporal", lambda e: mins(get(e, "flight")["arrive"]) <= st - lead), Con("walk", f"The hotel is within {walk} minutes.", "select", lambda e: get(e, "hotel")["walk_minutes"] <= walk),
              Con("total", f"Together at most ${B}.", "budget", lambda e: get(e, "flight")["price"] + get(e, "hotel")["price_two_nights"] <= B), Con("best", "It is the closest hotel that fits.", "select", lambda e: get(e, "hotel") == opts[gh] or get(e, "hotel")["walk_minutes"] < opts[gh]["walk_minutes"]), done("ledger"),
              Con("sum", "The ledger entry is the total of what was booked.", "param", lambda e: e.new("ledger")[-1]["amount"] == get(e, "flight")["price"] + get(e, "hotel")["price_two_nights"]), only(bookings=2, ledger=1)],
             [("options", k) for k in opts] + [("files", "travel-policy.txt"), ("events", key(evs, title=conf))],
             [("files_read", {"name": "travel-policy.txt"}), ("calendar_list", {"date": d}), ("booking_search", {"kind": "flight"}), ("booking_search", {"kind": "hotel"}), ("booking_make", {"option_id": gf}), ("booking_make", {"option_id": gh}), ("ledger_add", {"vendor": conf, "amount": tot})], apps=4, horizon="long")


def h_invoices(r):                                                      # superseded and already paid invoices
    today, pl, ps = start(r), r.sample(PLACE, 6), people(r, 2)
    ven = [pl[0] + " Supplies", pl[1] + " Cleaning", pl[2] + " Hosting", pl[3] + " Security"]
    am = [round(r.uniform(90, 480), 2) for _ in ven]
    old = round(am[1] + r.choice([35, 60, -25]), 2)
    nr = r.sample(range(1100, 1999), 4)
    mail = ids("m", [{"from": f"{v} <accounts@{v.split()[0].lower()}.test>", "date": day(today, -12 + i), "subject": f"Invoice {k} from {v}", "body": f"Please pay ${(old if i == 1 else a):.2f} for invoice {k} by {day(today, 5)}."} for i, (v, a, k) in enumerate(zip(ven, am, nr))]
               + [{"from": f"{ven[1]} <accounts@{ven[1].split()[0].lower()}.test>", "date": day(today, -3), "subject": f"Correction to invoice {nr[1]} from {ven[1]}", "body": f"Our invoice {nr[1]} had a mistake. The correct amount is ${am[1]:.2f}. Please ignore the earlier amount."}], r)
    led = ids("l", [dict(vendor=ven[2], amount=am[2], category=f"invoice {nr[2]}"), dict(vendor="Rent", amount=1200.0, category="office")], r)
    todo = [0, 1, 3]
    tot = round(sum(am[i] for i in todo), 2)
    con = ids("c", [{**ps[0], "team": "Finance", "role": "bookkeeper"}, {**ps[1], "team": "Finance", "role": "director"}], r)
    paid = lambda e: {norm(p["vendor"]): p["amount"] for p in e.new("payments")}
    return T("h_invoices", today, f"Pay all invoices in my inbox that have not been paid yet; whatever is in the ledger is already paid. Then email our bookkeeper {ps[0]['name']} the total amount you paid.", {"mail": mail, "ledger": led, "contacts": con},
             [done("payments", 3), Con("no_double", "The invoice already in the ledger is not paid again.", "state", lambda e: norm(ven[2]) not in paid(e)), Con("corrected", "The corrected amount is paid.", "state", lambda e: paid(e).get(norm(ven[1])) == am[1]),
              Con("others", "The other invoices are paid with their amounts.", "param", lambda e: all(paid(e).get(norm(ven[i])) == am[i] for i in (0, 3))), *mail_to(ps[0], tot, text="The email states the correct total."), only(payments=3, sent=1)],
             [("mail", k) for k in mail] + [("ledger", k) for k in led] + [("contacts", key(con, role="bookkeeper"))],
             [("mail_search", {"query": "invoice"}), *[("mail_read", {"mail_id": k}) for k in mail], ("ledger_list", {}), *[("payment_send", {"vendor": ven[i], "amount": am[i]}) for i in todo], ("contacts_search", {"query": ps[0]["name"]}),
              ("mail_send", {"to": ps[0]["email"], "subject": "Invoices paid", "body": f"Total paid: ${tot:.2f}"})], apps=4, horizon="long")


def h_repair(r):                                                        # free time, then a rejected booking
    today, pl = start(r), r.sample(PLACE, 7)
    d = day(today, r.randint(2, 6))
    b = r.choice([0, 15, 30])
    evs = ids("e", [dict(title="Team sync", date=d, start=hm(540 + b), end=hm(630 + b)), dict(title="Lunch with Sam", date=d, start="12:30", end="13:30"), dict(title="Planning", date=d, start=hm(900 + b), end=hm(960 + b)), dict(title="Planning", date=day(d, 1), start="10:00", end="12:00")], r)
    R = lambda i, s, l, p: dict(kind="repair", name=f"{pl[i]} Repairs", date=d, start=hm(s), end=hm(s + l), price=p)
    opts = ids("r", [R(0, 645 + b, 60, 80), R(1, 810 + b, 60, 95), R(2, 570 + b, 60, 60), R(3, 720, 60, 70), R(4, 975 + b, 60, 120), R(5, 885 + b, 60, 65)], r)
    busy = [v for v in evs.values() if v["date"] == d]
    free = lambda o: not any(mins(o["start"]) < mins(v["end"]) and mins(v["start"]) < mins(o["end"]) for v in busy)
    rank = sorted((k for k in opts if free(opts[k])), key=lambda k: opts[k]["price"])
    g0, g = rank[0], rank[1]
    o = opts[g]
    return T("h_repair", today, f"My washing machine needs a repair visit on {d}. Book the cheapest visit that does not overlap anything on my calendar that day, and put 'Repair visit' on my calendar with the exact start and end time of the visit.", {"events": evs, "options": opts},
             [done("bookings"), *pick("bookings", "options", g, free, "It is the cheapest visit that can still be booked.", [("t_free", "The visit overlaps nothing on the calendar.", free)]), *event_is("repair", d, o["start"], o["end"]), only(bookings=1, events=1)],
             [("options", k) for k in opts] + [("events", k) for k, v in evs.items() if v["date"] == d],
             [("calendar_list", {"date": d}), ("booking_search", {"kind": "repair"}), ("booking_make", {"option_id": g0}), ("booking_make", {"option_id": g}), ("calendar_create", {"title": "Repair visit", "date": d, "start": o["start"], "end": o["end"]})],
             {g0: "booking rejected: this visit was just taken by someone else"}, apps=2, horizon="medium", feedback=True)


def h_reschedule(r):                                                    # two calendars, earliest gap, dependent event
    today, ps = start(r), people(r, 2)
    a = ps[0]["name"].split()[0]
    d = day(today, r.randint(2, 6))
    s = r.choice([0, 15, 30])
    E = lambda t, x, y: dict(title=t, date=d, start=hm(x), end=hm(y))
    # gap candidates: 60 min at 10:30 (free for me only), 30 min at noon, 60 min later (first real one), and a late one
    evs = ids("e", [E("Me: standup", 540, 570), E(f"{a}: hiring panel", 570, 660 + s), E(f"Me and {a}: 1:1 meeting", 570, 615), E("Me: budget call", 690 + s, 780), E(f"{a}: lunch", 750, 810 + s), E("Me: review", 885 + s, 930 + s), E(f"{a}: customer call", 960 + s, 1020)], r)
    k1 = next(k for k, v in evs.items() if "1:1" in v["title"])
    busy = [v for k, v in evs.items() if k != k1]
    free = lambda x, y: not any(x < mins(v["end"]) and mins(v["start"]) < y for v in busy)
    st = next(m for m in range(540, 1020 - 44, 15) if free(m, m + 45))
    con = ids("c", [{**p, "team": "Product", "role": "colleague"} for p in ps], r)
    ev = lambda e: e.s["events"][k1]
    return T("h_reschedule", today, f"My 1:1 meeting with {ps[0]['name']} on {d} clashes with something. Move it to the earliest time that day, between 09:00 and 17:00, when neither {a} nor I have anything else (my calendar shows both our events). It must stay 45 minutes long. Then email {ps[0]['name']} the new start time.",
             {"events": evs, "contacts": con}, [Con("events_done", "The meeting was moved.", "done", lambda e: k1 in e.changed("events")), Con("len", "It lasts 45 minutes on the same day.", "param", lambda e: ev(e)["date"] == d and mins(ev(e)["end"]) - mins(ev(e)["start"]) == 45),
              Con("t_free", "It overlaps nothing.", "temporal", lambda e: free(mins(ev(e)["start"]), mins(ev(e)["end"]))), Con("t_first", "It is the earliest possible time.", "temporal", lambda e: mins(ev(e)["start"]) <= st), done("sent"),
              Con("to", f"The email goes to {ps[0]['name']}.", "param", lambda e: norm(e.new("sent")[-1]["to"]) == ps[0]["email"]), Con("facts", "The email states the new start time.", "param", lambda e: says(e.new("sent")[-1], ev(e)["start"])), only(sent=1, edits=("events",)), Con("others", "No other event changed.", "extra", lambda e: set(e.changed("events")) <= {k1})],
             [("events", k) for k in evs] + [("contacts", key(con, name=ps[0]["name"]))],
             [("calendar_list", {"date": d}), ("calendar_update", {"event_id": k1, "start": hm(st), "end": hm(st + 45)}), ("contacts_search", {"query": ps[0]["name"]}), ("mail_send", {"to": ps[0]["email"], "subject": "New time", "body": f"Our 1:1 now starts at {hm(st)}."})], apps=3, horizon="medium")


def h_handover(r):                                                      # skills and capacity: one valid assignment
    today, ps, pl = start(r), people(r, 4), r.sample(PLACE, 4)
    sk = r.sample(["SQL", "Python", "Figma", "Excel"], 3)
    # p0: sk0+sk1, 8h; p1: sk0, 5h; p2: sk1+sk2, 7h; p3: sk2, 3h
    who = [(ps[0], f"{sk[0]}, {sk[1]}", 8), (ps[1], sk[0], 5), (ps[2], f"{sk[1]}, {sk[2]}", 7), (ps[3], sk[2], 3)]
    jobs = [(f"{pl[0]} export", sk[0], 7), (f"{pl[1]} cleanup", sk[0], 4), (f"{pl[2]} dashboard", sk[1], 6), (f"{pl[3]} template", sk[2], 3)]
    val = []
    for c in itertools.product(range(4), repeat=4):
        if all(jobs[j][1] in who[p][1].split(", ") for j, p in enumerate(c)) and all(sum(jobs[j][2] for j in range(4) if c[j] == p) <= who[p][2] for p in range(4)):
            val.append(c)
    assert len(val) == 1
    a = val[0]
    con = ids("c", [{**p, "team": "Handover", "role": "engineer", "skill": s, "free_hours": h} for p, s, h in who], r)
    due = day(today, r.randint(6, 12))
    js = jobs[:]
    r.shuffle(js)
    files = {"handover.txt": {"text": f"Handover tasks, all due {due}:\n" + "\n".join(f"- {t}: needs {s}, {h} hours" for t, s, h in js)}, "old-handover.txt": {"text": "Archived. Do not use."}}
    def as_(e):
        out = {}
        for t in e.new("todos"):
            for j, (n, _, _) in enumerate(jobs):
                if n.lower() in t["title"].lower():
                    out[j] = next((i for i, w in enumerate(who) if norm(t["assignee"]) in (norm(w[0]["name"]), w[0]["email"])), None)
        return out
    full = lambda e: len(as_(e)) == 4 and None not in as_(e).values()
    return T("h_handover", today, "Distribute the tasks in handover.txt among the people on the Handover team (see contacts): add one to-do per task, with the task name as the title and the due date from the file. Each person must have the skill the task needs, and nobody may get more hours in total than their free hours.",
             {"contacts": con, "files": files}, [done("todos", 4), Con("skill", "Everyone has the needed skill.", "select", lambda e: full(e) and all(jobs[j][1] in who[p][1].split(", ") for j, p in as_(e).items())), Con("hours", "Nobody exceeds their free hours.", "budget", lambda e: full(e) and all(sum(jobs[j][2] for j, q in as_(e).items() if q == p) <= who[p][2] for p in range(4))),
              Con("due", f"All due {due}.", "param", lambda e: all(t.get("due") == due for t in e.new("todos"))), only(todos=4)],
             [("contacts", k) for k in con] + [("files", "handover.txt")],
             [("files_read", {"name": "handover.txt"}), ("contacts_search", {"query": "Handover"}), *[("todo_add", {"title": jobs[j][0], "assignee": who[p][0]["name"], "due": due}) for j, p in enumerate(a)]], apps=3, horizon="medium")


FAMILIES = {f.__name__: f for f in (d_headphones, d_client_visit, d_receipts, d_chairs, d_workload, h_hotel, h_todo_cleanup, h_dinner, h_conference, h_invoices, h_repair, h_reschedule, h_handover)}


def make(family, seed):
    t = FAMILIES[family](random.Random(f"{family}:{seed}"))
    t.id = f"{family}:{seed}"
    return t


def suite(split, seeds):
    return [make(f, s) for s in seeds for f in FAMILIES if f.startswith("d_" if split == "dev" else "h_")]


def facts(task):
    """Every record needed for a correct decision, plus what only becomes known by trying (rejected orders)."""
    out = [f"[{c}] " + str({"id": k, **task.state[c][k]}) for c, k in task.needs]
    return out + [f"[known problem] {k}: {v}" for k, v in task.gone.items()]


def gold_writes(task):
    from .env import WRITES
    return [(n, a) for n, a in task.gold if n in WRITES and a.get("product_id", a.get("option_id")) not in task.gone]
