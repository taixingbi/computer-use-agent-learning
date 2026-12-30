"""Six new decision families (q_*), none used before. Inspired by constraint-type tasks of MyPCBench (ride, cancellation, grocery, plan, gifts, bills);
NOT MyPCBench tasks. Every family lists its candidates, its constraints and its goal in code, so the right decision comes from exhaustive search.

A decision is a set of record ids, or (q_plan) a date per to-do. D holds everything a decision needs; T is the same task for the acting agent.
"""
from __future__ import annotations

import datetime as dt
import itertools
import random
from dataclasses import dataclass

from cual.env import Con, Task
from cual.tasks import FIRST, LAST, PLACE, day, hm, ids, mins, only, start


@dataclass
class D:
    id: str
    family: str
    today: str
    request: str
    state: dict
    needs: list            # (collection, id): every record needed, near misses included
    rules: list            # the constraints written out with their values (arm B2)
    checks: dict           # name -> fn(decision) -> bool; hard constraints
    cands: list            # every well-formed decision
    goal: object           # fn(decision) -> sortable, smaller is better
    shape: str             # what the decision looks like, told to the model
    tools: list
    act: object            # fn(decision) -> tool calls that carry it out
    read: object           # fn(env) -> decision the final state amounts to
    writes: dict           # collections that may change, for only()
    explore: list          # tool calls that open every needed record
    shortcuts: dict        # name -> decision reached by ignoring part of the task

    def feasible(self, d):
        return all(f(d) for f in self.checks.values())

    def solve(self):
        ok = sorted((c for c in self.cands if self.feasible(c)), key=self.goal)
        assert ok and (len(ok) == 1 or self.goal(ok[0]) < self.goal(ok[1])), "no unique optimum"
        return ok[0]

    def grade(self, d):
        """Condition -> met. An answer that is not a well-formed decision meets none."""
        if d not in self.cands:
            return {**{k: False for k in self.checks}, "best": False}
        g = {k: bool(f(d)) for k, f in self.checks.items()}
        return {**g, "best": all(g.values()) and self.goal(d) == self.goal(self.solve())}

    def task(self):
        gold = self.solve()
        cons = [Con(k, k, "select", lambda e, k=k: self.grade(self.read(e))[k]) for k in [*self.checks, "best"]] + [only(**self.writes)]
        return Task(self.id, self.family, "heldout", self.today, self.request, self.state, cons, self.needs, self.explore + self.act(gold), {}, {"tools": self.tools})

    def facts(self):
        return [f"[{c}] " + str({"id": k, **self.state[c][k]}) for c, k in self.needs]


one = lambda xs: [frozenset([x]) for x in xs]
subsets = lambda xs: [frozenset(c) for n in range(len(xs) + 1) for c in itertools.combinations(xs, n)]
val = lambda d: next(iter(d))
booked = lambda e: frozenset(b["ref"] for b in e.new("bookings"))
usd = lambda x: f"${x:.2f}"


def q_ride(r):
    today, pl = start(r), r.sample(PLACE, 8)
    d, n = day(today, r.randint(2, 6)), r.choice([3, 4])
    end = 60 * r.choice([12, 13, 14]) + r.choice([0, 15, 30])
    pack, lead, slack = r.choice([15, 20, 25]), r.choice([90, 100, 120]), r.choice([80, 90, 100])
    dep = end + pack + slack + lead                                     # pickup window [end+pack, dep-lead], slack minutes long
    O = lambda p, a, tr, s, c: dict(kind="ride", company="", pickup=hm(p), normal_drive_min=a - tr, extra_traffic_min=tr, seats=s, price=c)
    c, go = r.randint(48, 60), end + pack
    rows = [O(go + r.choice([5, 10]), 55, 15, n, c), O(go + 10, 50, 10, n + 1, c + r.randint(4, 9)), O(go, 60, 10, n + 2, c + r.randint(10, 20)),
            O(go + slack - 45, 55, 15, n, c - r.randint(3, 6)),          # late by 10 minutes once traffic is added
            O(end + 5, 50, 10, n, c - r.randint(7, 11)),                 # pickup before packing is finished
            O(go + 5, 50, 10, n - 1, c - r.randint(12, 16)),             # one seat short
            O(go + slack + lead - 80, 45, 10, n + 1, c - r.randint(17, 20))]  # reaches the airport before departure, not early enough
    rows = rows[:3] + r.sample(rows[3:], r.randint(2, 4))               # so that the price rank of the answer varies
    for x, name in zip(rows, pl):
        x["company"] = f"{name} Rides"
    o = ids("r", rows, r)
    ev = ids("e", [dict(title="Budget review", date=d, start=hm(end - 90), end=hm(end)), dict(title="Coffee with Lena", date=d, start="09:00", end="09:30")], r)
    mail = ids("m", [{"from": "bookings@air.example.test", "date": day(today, -9), "subject": "Flight confirmation", "body": f"Your flight on {d} departs at {hm(dep + 60)}."},
                     {"from": "bookings@air.example.test", "date": day(today, -1), "subject": "Flight schedule change", "body": f"Your flight on {d} now departs at {hm(dep)}. This replaces the earlier time."}], r)
    files = {"travel-notes.txt": {"text": f"I need {pack} minutes to pack after my last meeting before I can be picked up. I want to be at the airport at least {lead} minutes before departure."}}
    arrive = lambda x: mins(x["pickup"]) + x["normal_drive_min"] + x["extra_traffic_min"]
    ck = {"after_packing": lambda s: mins(o[val(s)]["pickup"]) >= end + pack, "airport_on_time": lambda s: arrive(o[val(s)]) <= dep - lead, "seats": lambda s: o[val(s)]["seats"] >= n}
    return D("", "q_ride", today, f"Book a ride to the airport for my flight on {d}. We are {n} passengers. Check my flight emails, my calendar that day and travel-notes.txt. Expect the extra traffic time to occur. Take the cheapest ride that works.",
             {"options": o, "events": ev, "mail": mail, "files": files}, [("options", k) for k in o] + [("events", k) for k in ev] + [("mail", k) for k in mail] + [("files", "travel-notes.txt")],
             [f"pickup >= {hm(end + pack)}  (last meeting ends {hm(end)}, plus {pack} min packing)", f"pickup + normal_drive_min + extra_traffic_min <= {hm(dep - lead)}  (departure {hm(dep)}, minus {lead} min)", f"seats >= {n}", "goal: lowest price among the rides that meet all constraints"],
             ck, one(o), lambda s: o[val(s)]["price"], "a list with the id of the one ride", ["mail_search", "mail_read", "calendar_list", "files_list", "files_read", "options_search", "booking_make"],
             lambda s: [("booking_make", {"option_id": val(s)})], booked, dict(bookings=1),
             [("mail_search", {"query": "flight"}), *[("mail_read", {"mail_id": k}) for k in mail], ("calendar_list", {"date": d}), ("files_read", {"name": "travel-notes.txt"}), ("options_search", {"kind": "ride"})],
             {"cheapest": frozenset([min(o, key=lambda k: o[k]["price"])]), "first": frozenset([list(o)[0]])})


def q_cancel(r):
    today, (a, b) = start(r), r.sample(PLACE, 2)
    f1, f2, h1, h2 = r.choice([12, 14, 15]), r.choice([5, 6, 7]), r.choice([70, 75, 80]), r.choice([15, 20, 25])
    fee = r.choice([20, 25, 30])
    K = r.sample(["flight", "hotel", "car rental", "boat tour", "museum tickets", "dinner show"], 6)
    B = lambda i, trip, n, p: dict(type=K[i], trip=trip, starts=day(today, n), price=p)
    edge = 2 * fee * 100 / (2 * h1 - 100)                                # in the middle band the refund is half of the price exactly here
    bs = ids("b", [B(0, f"{a} trip", f1, r.randint(60, 200)), B(1, f"{a} trip", f1 - 1, round(edge - r.randint(8, 20))), B(2, f"{a} trip", f2, round(edge + r.randint(8, 25))),
                   B(3, f"{a} trip", f2 - 1, r.randint(180, 400)), B(4, f"{a} trip", f1 + r.randint(0, 3), 2 * fee - r.randint(3, 9)), B(5, f"{b} trip", f1 + 4, r.randint(150, 300))], r)
    files = {"cancellation-terms.txt": {"text": f"Refunds count the days from today until the booking starts. {f1} days or more: 100% of the price. {f2} to {f1 - 1} days: {h1}%. Fewer than {f2} days: {h2}%. A handling fee of ${fee} per booking is then subtracted from the refund."}}
    left = lambda x: (dt.date.fromisoformat(x["starts"]) - dt.date.fromisoformat(today)).days
    back = lambda x: x["price"] * (100 if left(x) >= f1 else h1 if left(x) >= f2 else h2) / 100 - fee
    mine = {k for k, x in bs.items() if x["trip"] == f"{a} trip"}
    good = {k for k in mine if back(bs[k]) >= bs[k]["price"] / 2}
    assert all(abs(back(x) - x["price"] / 2) >= 1 for x in bs.values())
    cs = subsets(bs)
    return D("", "q_cancel", today, f"My {a} trip is off. Cancel every booking of that trip for which I get back at least half of its price after all deductions, and keep all other bookings. The rules are in cancellation-terms.txt.",
             {"bookings": bs, "files": files}, [("bookings", k) for k in bs] + [("files", "cancellation-terms.txt")],
             [f"trip = '{a} trip'", f"days = starts - {today}; rate = 100% if days >= {f1}; {h1}% if {f2} <= days <= {f1 - 1}; {h2}% if days < {f2}", f"refund = price * rate - {fee}", "refund >= price / 2", "goal: cancel exactly the bookings that meet all constraints"],
             {"only_this_trip": lambda s: s <= mine, "enough_refund": lambda s: all(k in good for k in s if k in mine)}, cs, lambda s: -len(s & good), "a list with the ids of all bookings to cancel",
             ["bookings_list", "files_list", "files_read", "booking_cancel"], lambda s: [("booking_cancel", {"booking_id": k}) for k in sorted(s)], lambda e: frozenset(e.changed("bookings")), dict(edits=("bookings",)),
             [("bookings_list", {}), ("files_read", {"name": "cancellation-terms.txt"})],
             {"whole_trip": frozenset(mine), "full_refund_only": frozenset(k for k in mine if left(bs[k]) >= f1)})


def q_grocery(r):
    today, pl = start(r), r.sample(PLACE, 7)
    d, x = day(today, r.randint(1, 5)), r.choice([0, 30])
    O = lambda i, s, l, it, fee, promo: dict(kind="delivery", store=f"{pl[i]} Market", date=d, window_start=hm(s + x), window_end=hm(s + x + l), items_total=it, delivery_fee=fee, promo=promo)
    c = r.randint(84, 92)                                                # total of the right choice
    off, pct = r.choice([10, 12, 15]), r.choice([10, 20])
    big = r.choice([100, 110, 120])
    rows = [O(0, 960, 120, c - 6 + off, 6, f"${off} off if items_total is at least {c - 10 + off}"), O(1, 990, 150, big, 5 + c + r.randint(3, 6) - big * (100 - pct) // 100, f"{pct}% off items_total"),
            O(2, 960, 180, c + 4 - 3, 3 + r.randint(4, 6), "none"),
            O(3, 960, 90, c - r.randint(4, 6) - 5, 5, "none"),            # window too short
            O(4, 780, 150, c - r.randint(7, 9) - 4, 4, "none"),           # not at home for the whole window
            O(5, 990, 120, c - 9, 9 + r.randint(5, 8), f"${off + 5} off if items_total is at least {c - 7}")]     # promo minimum missed by $2
    rows = rows[:3] + r.sample(rows[3:], r.randint(1, 3))
    o = ids("g", rows, r)
    ev = ids("e", [dict(title="Dentist (away)", date=d, start="13:00", end=hm(840 + x)), dict(title="Office (away)", date=d, start="09:00", end="12:00"), dict(title="Call with Jonas (at home)", date=d, start="17:00", end="17:30")], r)
    cap = c + r.randint(8, 12)
    files = {"grocery-notes.txt": {"text": f"The delivery window has to be at least 2 hours long. I must be at home during the whole window. Never spend more than ${cap} in total. Total means items plus delivery fee, minus the promo if its condition is met."}}
    def total(v):
        p, it = v["promo"], v["items_total"]
        m = 0 if p == "none" else it * int(p.split("%")[0]) / 100 if "%" in p else int(p.split()[0][1:]) if it >= int(p.split()[-1]) else 0
        return round(it + v["delivery_fee"] - m, 2)
    away = [v for v in ev.values() if "(away)" in v["title"]]
    ck = {"window_length": lambda s: mins(o[val(s)]["window_end"]) - mins(o[val(s)]["window_start"]) >= 120,
          "at_home": lambda s: not any(mins(v["start"]) < mins(o[val(s)]["window_end"]) and mins(o[val(s)]["window_start"]) < mins(v["end"]) for v in away), "budget": lambda s: total(o[val(s)]) <= cap}
    return D("", "q_grocery", today, f"Order my weekly groceries for {d}: every store offers the same basket. Book the delivery option with the lowest total that fits my calendar that day and the rules in grocery-notes.txt.",
             {"options": o, "events": ev, "files": files}, [("options", k) for k in o] + [("events", k) for k in ev] + [("files", "grocery-notes.txt")],
             ["window_end - window_start >= 120 min", "the window overlaps none of: " + ", ".join(f"{v['start']}-{v['end']}" for v in sorted(away, key=lambda v: v["start"])), "total = items_total + delivery_fee - promo; the promo counts only if its condition is met", f"total <= {cap}", "goal: lowest total among the options that meet all constraints"],
             ck, one(o), lambda s: total(o[val(s)]), "a list with the id of the one delivery option", ["calendar_list", "files_list", "files_read", "options_search", "booking_make"],
             lambda s: [("booking_make", {"option_id": val(s)})], booked, dict(bookings=1), [("calendar_list", {"date": d}), ("files_read", {"name": "grocery-notes.txt"}), ("options_search", {"kind": "delivery"})],
             {"cheapest": frozenset([min(o, key=lambda k: total(o[k]))]), "lowest_items": frozenset([min(o, key=lambda k: o[k]["items_total"])]), "first": frozenset([list(o)[0]])})


def q_plan(r):
    today = start(r)
    who, nm = r.sample(FIRST, 3), r.sample(["Draft brochure", "Collect photos", "Print flyers", "Book hall", "Review text", "Set up website"], 4)
    work = [x for x in (day(today, i) for i in range(1, 40)) if dt.date.fromisoformat(x).weekday() < 5][:16]
    n = [r.randint(1, 3), r.randint(2, 4), r.randint(1, 3), r.randint(1, 2)]
    pre = r.choice([[[], [0], [0], [1, 2]], [[], [], [0, 1], [2]], [[], [0], [], [1, 2]]])
    own = [who[0], who[1], who[2], who[r.randint(0, 2)]]
    def plan(away):
        fin = []
        for i in range(4):
            j, k = max([fin[p] + 1 for p in pre[i]], default=0), n[i]
            while True:
                k -= work[j] not in away.get(own[i], ())
                if not k:
                    break
                j += 1
            fin.append(j)
        return fin
    base = plan({})
    v = r.choice([1, 2])                                                # someone is away in the middle of their task
    away = {own[v]: [work[base[v]], work[base[v] + 1]][: r.choice([1, 2])]}
    fin = plan(away)
    names = [f"t{i + 1}" for i in r.sample(range(4), 4)]
    todo = {names[i]: dict(title=nm[i], assignee=own[i], working_days=n[i], needs_first=[nm[p] for p in pre[i]], status="open") for i in range(4)}
    todo = {k: todo[k] for k in sorted(todo)}
    ev = ids("e", [dict(title=f"{own[v]} away (all day)", date=x, start="00:00", end="23:59") for x in away[own[v]]])
    files = {"working-days.txt": {"text": "Working days, in order: " + ", ".join(work)}, "planning-rules.txt": {"text": "Work is done on working days only. A task starts on the first working day in working-days.txt, or on the working day after the last of the tasks it needs has finished. It then runs without a break except that a day on which its assignee is away does not count. Different tasks may run in parallel, also for the same person."}}
    gold = {names[i]: work[fin[i]] for i in range(4)}
    class Any(list):                                                    # the space of date assignments is too large to list
        def __contains__(self, d):
            return isinstance(d, dict) and set(d) == set(todo) and all(isinstance(x, str) for x in d.values())
    ck = {f"task_{i + 1}": (lambda s, i=i: s[names[i]] == gold[names[i]]) for i in range(4)}
    return D("", "q_plan", today, "Plan the four open to-dos as early as possible: set the due date of each one to the day on which it finishes. Follow planning-rules.txt and working-days.txt, and mind who is away according to my calendar in the coming three weeks.",
             {"todos": todo, "events": ev, "files": files}, [("todos", k) for k in todo] + [("events", k) for k in ev] + [("files", k) for k in files],
             ["start(task) = first working day, or the working day after the latest finish among needs_first", "finish(task) = the day on which working_days days have been worked, start day included", *[f"{own[v]} does not work on {x}" for x in away[own[v]]], "order of calculation: " + ", ".join(nm[i] for i in range(4)), "goal: earliest finish for every task"],
             ck, Any([gold]), lambda s: 0, 'an object with the finish date of every to-do id, like {"t1": "YYYY-MM-DD", ...}', ["todo_list", "calendar_list", "files_list", "files_read", "todo_update"],
             lambda s: [("todo_update", {"todo_id": k, "due": x}) for k, x in s.items()], lambda e: {k: e.s["todos"][k].get("due", "") for k in todo}, dict(edits=("todos",)),
             [("todo_list", {}), *[("files_read", {"name": k}) for k in files], *[("calendar_list", {"date": x}) for x in work[:12]]],
             {"ignore_absence": {names[i]: work[base[i]] for i in range(4)}})


def q_gifts(r):
    today, kinds = start(r), r.sample(["tea", "book", "plant", "puzzle", "mug", "candle"], 3)
    ppl, party = r.sample(FIRST, 3), r.randint(6, 9)
    for _ in range(999):
        rows = []
        for k in kinds:
            sc = r.sample(range(60, 99), 4)
            rows += [dict(name=f"{r.choice(PLACE)} {k}", kind=k, price=r.randint(14, 26) + (s - 60) // 3, score=s, delivery_days=r.randint(1, party)) for s in sc]
            rows[-r.randint(1, 4)].update(score=99, delivery_days=party + 1)    # the best one arrives a day late
        p = ids("p", rows, r)
        fast = {k: [i for i in p if p[i]["kind"] == k and p[i]["delivery_days"] <= party] for k in kinds}
        greedy = [max(fast[k], key=lambda i: p[i]["score"]) for k in kinds]
        cap = sum(p[i]["price"] for i in greedy) - r.randint(2, 6)
        combos = [c for c in itertools.product(*fast.values()) if sum(p[i]["price"] for i in c) <= cap]
        s = sorted((sum(p[i]["score"] for i in c) for c in combos), reverse=True)
        if len(s) > 1 and s[0] > s[1]:
            break
    when = day(today, party)
    mail = ids("m", [{"from": "mei@example.test", "date": day(today, -4), "subject": "Gifts for the party", "body": f"{ppl[0]} would like a {kinds[0]}, {ppl[1]} a {kinds[1]} and {ppl[2]} a {kinds[2]}. The party is on {when}. We can spend ${cap + 12} on the three gifts together."},
                     {"from": "mei@example.test", "date": day(today, -1), "subject": "Gifts: new budget", "body": f"Correction: we only have ${cap} for the three gifts together. Everything else stays the same."}], r)
    T = lambda s, f: sum(p[i][f] for i in s)
    ck = {"one_each": lambda s: sorted(p[i]["kind"] for i in s) == sorted(kinds), "in_time": lambda s: all(p[i]["delivery_days"] <= party for i in s), "budget": lambda s: T(s, "price") <= cap}
    return D("", "q_gifts", today, "Order the three party gifts that Mei wrote about, one for each person, quantity 1. An order placed today arrives after delivery_days days and has to be here on the day of the party at the latest. Within the budget, choose the combination with the highest total score.",
             {"products": p, "mail": mail}, [("products", k) for k in p] + [("mail", k) for k in mail],
             [f"exactly one product of each kind: {', '.join(kinds)}", f"delivery_days <= {party} for every product", f"sum of the three prices <= {cap}", "goal: highest sum of the three scores among the combinations that meet all constraints"],
             ck, [frozenset(c) for c in itertools.combinations(p, 3)], lambda s: -T(s, "score"), "a list with the three product ids", ["mail_search", "mail_read", "shop_search", "shop_order"],
             lambda s: [("shop_order", {"product_id": k, "quantity": 1}) for k in sorted(s)], lambda e: frozenset(x["ref"] for x in e.new("orders") if x["quantity"] == 1), dict(orders=3),
             [("mail_search", {"query": "gifts"}), *[("mail_read", {"mail_id": k}) for k in mail], *[("shop_search", {"query": k}) for k in kinds]],
             {"best_each": frozenset(greedy), "cheapest_each": frozenset(min(fast[k], key=lambda i: p[i]["price"]) for k in kinds)})


def q_bills(r):
    today = start(r)
    for _ in range(999):
        pay, v = r.randint(5, 9), r.sample(LAST, 6)
        amt = [r.randint(60, 320) for _ in range(6)]
        fee = r.sample(range(8, 45), 6)
        dl = [r.randint(1, pay - 1) for _ in range(4)] + [pay, r.randint(1, pay - 1)]   # the fifth is due on payday, the sixth is already paid
        keep = r.choice([150, 200, 250])
        room = sum(amt[:4]) - r.randint(30, 160)
        ok = sorted(((sum(fee[i] for i in c), c) for n in range(5) for c in itertools.combinations(range(4), n) if sum(amt[i] for i in c) <= room), reverse=True)
        g, left = [], room
        for i in sorted(range(4), key=lambda i: -fee[i]):                # greedy by fee
            if amt[i] <= left:
                g.append(i); left -= amt[i]
        if ok[0][0] > ok[1][0] and set(g) != set(ok[0][1]):
            break
    bills = ids("t", [dict(title=f"Pay {v[i]} Services", vendor=f"{v[i]} Services", amount=amt[i], due=day(today, dl[i]), late_fee=fee[i], status="open", assignee="me") for i in range(6)], r)
    paid = next(k for k, b in bills.items() if b["vendor"].startswith(v[5]))
    led = ids("l", [dict(vendor=f"{v[5]} Services", amount=amt[5], date=day(today, -1), note="paid"), dict(vendor="Corner Bakery", amount=14, date=day(today, -2), note="paid")], r)
    acc = {"a1": dict(name="checking", balance=room + keep), "a2": dict(name="salary (expected income)", amount=2400, date=day(today, pay))}
    files = {"money-rules.txt": {"text": f"Before my salary arrives, my checking balance must never fall below ${keep}. Bills due on or after the day of my salary wait until then. If I cannot pay all the others in time, leave out bills so that the late fees I have to pay add up to as little as possible. No partial payments."}}
    due = {k for k, b in bills.items() if b["due"] < acc["a2"]["date"] and k != paid}
    S = lambda s, f: sum(bills[k][f] for k in s)
    ck = {"not_paid_twice": lambda s: paid not in s, "waits_for_salary": lambda s: not any(bills[k]["due"] >= acc["a2"]["date"] for k in s), "min_balance": lambda s: S(s, "amount") <= room}
    nm = {k: i for i in range(6) for k, b in bills.items() if b["vendor"].startswith(v[i])}
    return D("", "q_bills", today, "Pay my open bills from my to-do list today, as far as money-rules.txt allows. My balance and my next salary are in my accounts. Skip anything the ledger shows as already paid. Pay each chosen bill in full to its vendor.",
             {"todos": bills, "ledger": led, "accounts": acc, "files": files}, [("todos", k) for k in bills] + [("ledger", k) for k in led] + [("accounts", k) for k in acc] + [("files", "money-rules.txt")],
             [f"not already paid (paid: {v[5]} Services)", f"due < {acc['a2']['date']}", f"sum of the amounts paid <= {room}  (balance {room + keep}, minus {keep})", "goal: lowest sum of late_fee over the bills that are due before the salary and stay unpaid"],
             ck, subsets(bills), lambda s: -S(s & due, "late_fee"), "a list with the ids (t...) of all bills to pay today", ["todo_list", "ledger_list", "accounts_list", "files_list", "files_read", "payment_send"],
             lambda s: [("payment_send", {"vendor": bills[k]["vendor"], "amount": bills[k]["amount"]}) for k in sorted(s)],
             lambda e: frozenset(next((k for k, b in bills.items() if b["vendor"].lower() == x["vendor"].lower() and b["amount"] == x["amount"]), "?") for x in e.new("payments")) if len(e.new("payments")) == len({x["vendor"] for x in e.new("payments")}) else frozenset("?"),
             dict(payments=6), [("todo_list", {}), ("ledger_list", {}), ("accounts_list", {}), ("files_read", {"name": "money-rules.txt"})],
             {"greedy_by_fee": frozenset(k for k in bills if nm[k] in g), "all_due": frozenset(due)})


FAMILIES = {f.__name__: f for f in (q_ride, q_cancel, q_grocery, q_plan, q_gifts, q_bills)}


def make(fam, seed):
    d = FAMILIES[fam](random.Random(f"{fam}:{seed}"))
    d.id = f"{fam}:{seed}"
    return d


def suite(seeds):
    return [make(f, s) for s in seeds for f in FAMILIES]
