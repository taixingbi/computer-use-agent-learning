"""MyPCBench-INSPIRED cross-application tasks (written for this project; NOT official MyPCBench tasks or results).

A task is a fixed workflow: role agents (nodes) in execution order, each with its own tools, declared handoff inputs
(`deps`) and a handoff schema (`out`). `spec(inputs, world)` is the executable gold for ONE node given the inputs and
state it actually saw. It is used only for scoring, automatic root-cause labels and oracle arms; no detector sees it.
Some nodes also depend on earlier nodes through application state (a read of what another agent wrote). Those
dependencies are deliberately not declared, as in real shared applications.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class Node:
    id: str
    role: str
    tools: tuple
    instruction: str
    deps: dict                     # input name -> (node id, output field)
    out: dict                      # output field -> description
    spec: Callable                 # (inputs, state dict) -> (handoff dict, [effect dict])
    must_write: tuple = ()         # contract: write tools that must be called at least once


@dataclass
class Task:
    id: str
    template: str
    split: str
    request: str
    state: dict
    nodes: list = field(default_factory=list)

    def node(self, nid):
        return next(n for n in self.nodes if n.id == nid)


FIRST = ["Maya", "Omar", "Lena", "Victor", "Priya", "Jonas", "Clara", "Diego", "Aisha", "Felix", "Nora", "Hugo"]
LAST = ["Keller", "Haddad", "Novak", "Brandt", "Raman", "Lind", "Moreau", "Santos", "Farouk", "Weiss", "Olsen", "Pratt"]
CITY = ["Boston", "Denver", "Austin", "Seattle", "Chicago", "Atlanta"]


def hm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def mins(s):
    h, m = str(s).strip().split(":")[:2]
    return int(h) * 60 + int(m)


def people(r, n):
    f, l = r.sample(FIRST, n), r.sample(LAST, n)
    return [{"name": f"{a} {b}", "email": f"{a}.{b}@example.test".lower()} for a, b in zip(f, l)]


def recs(prefix, rows):
    return {f"{prefix}{i + 1}": x for i, x in enumerate(rows)}


def eff(coll, contains=(), **fields):
    return {"coll": coll, "fields": fields, "contains": list(contains)}


def day(r):
    return f"2027-03-{r.randint(8, 26):02d}"


def shuffled(r, xs):
    xs = list(xs)
    r.shuffle(xs)
    return xs


def flights(r, city, kind="flight", n=5):
    rows = []
    for _ in range(n):
        dep = r.choice(range(360, 960, 15))
        rows.append({"kind": kind, "city": city, "code": f"{'FL' if kind == 'flight' else 'TR'}{r.randint(100, 999)}",
                     "depart": hm(dep), "arrive": hm(dep + r.choice([95, 110, 140, 175])), "price": r.randint(80, 420)})
    return rows


def hotels(r, city, n=4):
    return [{"kind": "hotel", "city": city, "name": f"{x} Hotel", "rating": round(r.uniform(3.2, 4.9), 1),
             "price_per_night": r.randint(90, 260)} for x in r.sample(["Harbor", "Grand", "Station", "Garden", "Summit"], n)]


def best(rows, ok, key):
    c = sorted((key(v), k) for k, v in rows.items() if ok(v))
    return c[0][1] if c else None


def busy(r, date, slots):
    names = shuffled(r, ["Design review", "Budget call", "1:1 with Sam", "Vendor sync", "Standup", "Hiring panel"])
    return [{"title": n, "date": date, "start": hm(s), "end": hm(e)} for n, (s, e) in zip(names, slots)]


def free_slot(state, date, length, lo=540, hi=1020):
    ev = [(mins(e["start"]), mins(e["end"])) for e in state["events"].values() if e["date"] == date]
    for s in range(lo, hi - length + 1, 60):
        if all(s >= b or s + length <= a for a, b in ev):
            return hm(s)
    return None


def ledger_sum(state, cat):
    return round(sum(e["amount"] for e in state["ledger"].values() if e["category"].lower() == cat), 2)


# ---- development templates --------------------------------------------------------------------------------------------
def conference_trip(r):
    city, date, (org, other) = r.choice(CITY), day(r), people(r, 2)
    start = r.choice([780, 840, 900])
    fl = flights(r, city)
    fl[0].update(depart="08:00", arrive="09:50")
    state = {"inbox": recs("m", shuffled(r, [
        {"from": org["email"], "subject": f"Invitation: {city} partner conference", "body": f"Please join us in {city} on {date}. The opening session starts at {hm(start)}. One night of hotel is enough."},
        {"from": other["email"], "subject": "Conference badge", "body": "Badges are printed on site, nothing to do."}])),
        "travel": recs("t", fl + hotels(r, city)),
        "ledger": recs("e", [{"vendor": "Metro", "amount": r.randint(10, 40), "category": "travel"}, {"vendor": "Paper Co", "amount": 31, "category": "office"}])}
    fk = lambda i, s: best(s["travel"], lambda v: v["kind"] == "flight" and v["city"].lower() == i["city"].lower() and mins(v["arrive"]) < mins(i["start"]), lambda v: v["price"])
    hk = lambda i, s: best(s["travel"], lambda v: v["kind"] == "hotel" and v["city"].lower() == i["city"].lower() and v["rating"] >= 4.0, lambda v: v["price_per_night"])
    if hk({"city": city}, state) is None:
        next(v for v in state["travel"].values() if v["kind"] == "hotel")["rating"] = 4.4

    def flight(i, s):
        k = fk(i, s); v = s["travel"][k]
        return {"option_id": k, "depart": v["depart"], "arrive": v["arrive"], "price": v["price"]}, [eff("bookings", option_id=k)]

    def hotel(i, s):
        k = hk(i, s); v = s["travel"][k]
        return {"hotel_name": v["name"], "price": v["price_per_night"]}, [eff("bookings", option_id=k)]
    return f"Handle the {city} partner conference invitation: book travel, record it, and reply to the organizer.", state, [
        Node("intake", "Mail agent", ("mail_search",), "Find the conference invitation email. Report the city, date, opening session start time and the sender's email address.", {},
             {"city": "city name", "date": "YYYY-MM-DD", "start": "HH:MM", "organizer_email": "email address"},
             lambda i, s: ({"city": city, "date": date, "start": hm(start), "organizer_email": org["email"]}, [])),
        Node("flight", "Travel agent", ("travel_search", "travel_book"), "Search flights to the city. Book the cheapest flight that arrives before the start time.", {"city": ("intake", "city"), "start": ("intake", "start")},
             {"option_id": "booked option id", "depart": "HH:MM", "arrive": "HH:MM", "price": "number"}, flight, ("travel_book",)),
        Node("hotel", "Lodging agent", ("travel_search", "travel_book"), "Search hotels in the city. Book the cheapest hotel with rating 4.0 or higher, for one night.", {"city": ("intake", "city")},
             {"hotel_name": "name", "price": "number"}, hotel, ("travel_book",)),
        Node("calendar", "Calendar agent", ("calendar_create",), "Create a calendar event titled 'Flight to <city>' on the date, from the departure time to the arrival time.",
             {"city": ("intake", "city"), "date": ("intake", "date"), "depart": ("flight", "depart"), "arrive": ("flight", "arrive")}, {"event_title": "title"},
             lambda i, s: ({"event_title": f"Flight to {i['city']}"}, [eff("events", title=f"Flight to {i['city']}", date=i["date"], start=i["depart"], end=i["arrive"])]), ("calendar_create",)),
        Node("expenses", "Finance agent", ("ledger_add",), "Add two ledger entries with category 'travel': vendor 'Flight' with the flight price, and vendor 'Hotel' with the hotel price.",
             {"flight_price": ("flight", "price"), "hotel_price": ("hotel", "price")}, {"entries_added": "number"},
             lambda i, s: ({"entries_added": 2}, [eff("ledger", vendor="Flight", amount=i["flight_price"], category="travel"), eff("ledger", vendor="Hotel", amount=i["hotel_price"], category="travel")]), ("ledger_add",)),
        Node("budget", "Reporting agent", ("ledger_list", "board_set"), "List all ledger entries of category 'travel', add up all their amounts, and set the board key 'travel_total' to the sum.", {}, {"total": "number"},
             lambda i, s: ({"total": ledger_sum(s, "travel")}, [eff("board", _id="travel_total", value=ledger_sum(s, "travel"))]), ("board_set",)),
        Node("reply", "Mail agent", ("mail_send",), "Send an email to the organizer confirming attendance. The body must state the arrival time and the hotel name.",
             {"organizer_email": ("intake", "organizer_email"), "arrive": ("flight", "arrive"), "hotel_name": ("hotel", "hotel_name")}, {"sent_to": "email address"},
             lambda i, s: ({"sent_to": i["organizer_email"]}, [eff("outbox", [i["arrive"], i["hotel_name"]], to=i["organizer_email"])]), ("mail_send",))]


def invoice_approval(r):
    (ven, mgr, other), due = people(r, 3), day(r)
    amt, limit = r.randint(300, 1500), r.choice([500, 1000])
    vendor = r.choice(["Northwind", "Acorn Print", "Bluefin Labs"])
    state = {"inbox": recs("m", shuffled(r, [
        {"from": ven["email"], "subject": f"Invoice from {vendor}", "body": f"Amount due: ${amt}. Please pay by {due}."},
        {"from": ven["email"], "subject": f"{vendor} newsletter", "body": "New products this spring from $99."}])),
        "files": {"approval_policy.txt": {"content": f"Invoices above ${limit} need approval by the finance manager. Invoices up to ${limit} are approved automatically."}},
        "contacts": recs("c", [{**mgr, "team": "finance", "role": "manager"}, {**other, "team": "finance", "role": "analyst"}])}
    st = lambda i: "needs_approval" if float(i["amount"]) > limit else "approved"
    return f"Process the {vendor} invoice according to the approval policy.", state, [
        Node("intake", "Mail agent", ("mail_search",), f"Find the invoice email from {vendor}. Report the amount and the due date.", {}, {"amount": "number", "due": "YYYY-MM-DD"},
             lambda i, s: ({"amount": amt, "due": due}, [])),
        Node("policy", "Policy agent", ("files_read",), "Read the file 'approval_policy.txt' and decide for this amount. Report status 'needs_approval' or 'approved'.", {"amount": ("intake", "amount")}, {"status": "needs_approval or approved"},
             lambda i, s: ({"status": st(i)}, [])),
        Node("ledger", "Finance agent", ("ledger_add",), f"Add a ledger entry: vendor '{vendor}', the amount, category 'invoices'.", {"amount": ("intake", "amount")}, {"amount": "number"},
             lambda i, s: ({"amount": i["amount"]}, [eff("ledger", vendor=vendor, amount=i["amount"], category="invoices")]), ("ledger_add",)),
        Node("contact", "Directory agent", ("contacts_search",), "Find the finance manager in the contacts. Report name and email.", {}, {"name": "full name", "email": "email address"},
             lambda i, s: ({"name": mgr["name"], "email": mgr["email"]}, [])),
        Node("todo", "Task agent", ("todo_add",), f"Add a to-do titled 'Pay {vendor}' assigned to the manager name, due on the due date.", {"manager_name": ("contact", "name"), "due": ("intake", "due")}, {"title": "title"},
             lambda i, s: ({"title": f"Pay {vendor}"}, [eff("todos", title=f"Pay {vendor}", assignee=i["manager_name"], due=i["due"])]), ("todo_add",)),
        Node("notify", "Mail agent", ("mail_send",), f"Email the manager about the {vendor} invoice. The body must state the amount and the status word exactly as given.",
             {"email": ("contact", "email"), "amount": ("intake", "amount"), "status": ("policy", "status")}, {"sent_to": "email address"},
             lambda i, s: ({"sent_to": i["email"]}, [eff("outbox", [i["amount"], i["status"]], to=i["email"])]), ("mail_send",))]


def meeting_chain(r):
    date, (a, b) = day(r), people(r, 2)
    state = {"files": {"kickoff.txt": {"content": f"Kickoff notes. The follow-up meeting is planned for {date}. It is led by {a['name']}. It takes 60 minutes. Earlier idea (rejected): 2027-04-02."}},
             "events": recs("v", busy(r, date, r.choice([[(540, 600), (600, 690)], [(540, 660), (720, 780)], [(570, 600), (600, 660), (660, 700)]]))),
             "contacts": recs("c", [{**a, "team": "product", "role": "lead"}, {**b, "team": "product", "role": "designer"}])}
    return "Schedule the follow-up meeting from the kickoff notes and invite its lead.", state, [
        Node("notes", "File agent", ("files_read",), "Read 'kickoff.txt'. Report the planned follow-up meeting date and the person who leads it.", {}, {"date": "YYYY-MM-DD", "lead": "full name"},
             lambda i, s: ({"date": date, "lead": a["name"]}, [])),
        Node("slot", "Calendar agent", ("calendar_list",), "List the calendar on the date. Report the earliest free 60-minute slot that starts on a full hour, between 09:00 and 17:00, and overlaps no event.", {"date": ("notes", "date")}, {"start": "HH:MM", "end": "HH:MM"},
             lambda i, s: ({"start": free_slot(s, i["date"], 60), "end": hm(mins(free_slot(s, i["date"], 60)) + 60)}, [])),
        Node("create", "Calendar agent", ("calendar_create",), "Create the event 'Follow-up meeting' on the date with the start and end time.", {"date": ("notes", "date"), "start": ("slot", "start"), "end": ("slot", "end")}, {"start": "HH:MM"},
             lambda i, s: ({"start": i["start"]}, [eff("events", title="Follow-up meeting", date=i["date"], start=i["start"], end=i["end"])]), ("calendar_create",)),
        Node("invite", "Mail agent", ("contacts_search", "mail_send"), "Look up the lead's email address and send the lead an invitation. The body must state the date and the start time.",
             {"lead": ("notes", "lead"), "date": ("notes", "date"), "start": ("create", "start")}, {"sent_to": "email address"},
             lambda i, s: (lambda e: ({"sent_to": e}, [eff("outbox", [i["date"], i["start"]], to=e)]))(next((c["email"] for c in s["contacts"].values() if c["name"].lower() == str(i["lead"]).lower()), None)), ("mail_send",))]


def supply_order(r):
    kind = r.choice(["headset", "keyboard", "webcam"])
    team, ppl = r.choice(["support", "sales"]), people(r, 5)
    k = r.randint(2, 4)
    state = {"contacts": recs("c", [{**p, "team": team if j < k else "legal", "role": "lead" if j == 0 else "agent"} for j, p in enumerate(ppl)]),
             "products": recs("p", [{"name": f"{n} {kind}", "kind": kind, "price": r.randint(20, 90), "stock": r.choice([0, 1, 12, 30]), "rating": round(r.uniform(3.5, 4.9), 1)} for n in ["Alto", "Brio", "Core"]] +
                              [{"name": f"Delta {kind}", "kind": kind, "price": r.randint(50, 90), "stock": 40, "rating": 4.5}]),
             "ledger": recs("e", [{"vendor": "Desk Co", "amount": r.randint(100, 300), "category": "equipment"}])}

    def order(i, s):
        p = best(s["products"], lambda v: v["stock"] >= int(float(i["count"])), lambda v: v["price"])
        t = s["products"][p]["price"] * int(float(i["count"]))
        return {"product_name": s["products"][p]["name"], "total": t}, [eff("orders", product_id=p, quantity=int(float(i["count"])))]
    return f"Order one {kind} for every member of the {team} team and report the spending.", state, [
        Node("team", "Directory agent", ("contacts_search",), f"Find all members of the {team} team. Report how many there are and the email of the team lead.", {}, {"count": "number", "lead_email": "email address"},
             lambda i, s: ({"count": k, "lead_email": ppl[0]["email"]}, [])),
        Node("order", "Shopping agent", ("shop_search", "shop_order"), f"Search for '{kind}'. Order the cheapest {kind} whose stock covers the count, with quantity = count. Report product name and total cost (price times quantity).", {"count": ("team", "count")},
             {"product_name": "name", "total": "number"}, order, ("shop_order",)),
        Node("record", "Finance agent", ("ledger_add",), "Add a ledger entry with vendor 'Shop', the total as amount, category 'equipment'.", {"total": ("order", "total")}, {"amount": "number"},
             lambda i, s: ({"amount": i["total"]}, [eff("ledger", vendor="Shop", amount=i["total"], category="equipment")]), ("ledger_add",)),
        Node("spend", "Reporting agent", ("ledger_list", "chat_post"), "List all ledger entries of category 'equipment', add up all amounts, and post the sum to the chat channel 'finance'.", {}, {"total": "number"},
             lambda i, s: ({"total": ledger_sum(s, "equipment")}, [eff("posts", [ledger_sum(s, "equipment")], channel="finance")]), ("chat_post",)),
        Node("notify", "Mail agent", ("mail_send",), "Email the team lead that the order is placed. The body must name the product and the count.", {"lead_email": ("team", "lead_email"), "product_name": ("order", "product_name"), "count": ("team", "count")}, {"sent_to": "email address"},
             lambda i, s: ({"sent_to": i["lead_email"]}, [eff("outbox", [i["product_name"], i["count"]], to=i["lead_email"])]), ("mail_send",))]


# ---- held-out templates ------------------------------------------------------------------------------------------------
def client_visit(r):
    city, date, (cl, dr) = r.choice(CITY), day(r), people(r, 2)
    length = r.choice([60, 120])
    state = {"inbox": recs("m", shuffled(r, [
        {"from": cl["email"], "subject": "Visit to your office", "body": f"I will come from {city} on {date}. I need about {length} minutes with your team."},
        {"from": cl["email"], "subject": "Old visit", "body": "Thanks for the visit in January, 30 minutes were enough."}])),
        "events": recs("v", busy(r, date, r.choice([[(540, 600), (660, 720)], [(540, 720), (780, 840)], [(600, 660), (690, 780)]]))),
        "contacts": recs("c", [{**dr, "team": "facilities", "role": "driver"}, {**cl, "team": "client", "role": "buyer"}])}

    def slot(i, s):
        st = free_slot(s, i["date"], int(float(i["minutes"])))
        en = hm(mins(st) + int(float(i["minutes"])))
        return {"start": st, "end": en}, [eff("events", title="Client visit", date=i["date"], start=st, end=en)]
    return "Arrange the upcoming client visit: schedule it, organise pickup, prepare the room and confirm.", state, [
        Node("intake", "Mail agent", ("mail_search",), "Find the email about the upcoming client visit to our office. Report the visit date, the minutes needed and the client's email.", {}, {"date": "YYYY-MM-DD", "minutes": "number", "client_email": "email address"},
             lambda i, s: ({"date": date, "minutes": length, "client_email": cl["email"]}, [])),
        Node("schedule", "Calendar agent", ("calendar_list", "calendar_create"), "List the calendar on the date. Create the event 'Client visit' in the earliest free slot of the needed length that starts on a full hour from 09:00, ends by 17:00 and overlaps no event.",
             {"date": ("intake", "date"), "minutes": ("intake", "minutes")}, {"start": "HH:MM", "end": "HH:MM"}, slot, ("calendar_create",)),
        Node("driver", "Directory agent", ("contacts_search",), "Find the driver in the contacts. Report name and email.", {}, {"name": "full name", "email": "email address"},
             lambda i, s: ({"name": dr["name"], "email": dr["email"]}, [])),
        Node("pickup", "Mail agent", ("mail_send",), "Email the driver to pick up the client. The body must state the date and the visit start time.", {"driver_email": ("driver", "email"), "date": ("intake", "date"), "start": ("schedule", "start")}, {"sent_to": "email address"},
             lambda i, s: ({"sent_to": i["driver_email"]}, [eff("outbox", [i["date"], i["start"]], to=i["driver_email"])]), ("mail_send",)),
        Node("room", "Task agent", ("todo_add",), "Add a to-do 'Prepare meeting room' for assignee 'facilities', due on the visit date.", {"date": ("intake", "date")}, {"title": "title"},
             lambda i, s: ({"title": "Prepare meeting room"}, [eff("todos", title="Prepare meeting room", assignee="facilities", due=i["date"])]), ("todo_add",)),
        Node("confirm", "Mail agent", ("mail_send",), "Email the client a confirmation. The body must state the date, the start time and the end time.", {"client_email": ("intake", "client_email"), "date": ("intake", "date"), "start": ("schedule", "start"), "end": ("schedule", "end")}, {"sent_to": "email address"},
             lambda i, s: ({"sent_to": i["client_email"]}, [eff("outbox", [i["date"], i["start"], i["end"]], to=i["client_email"])]), ("mail_send",))]


def expense_report(r):
    (emp, mgr), rows = people(r, 2), [("Taxi", r.randint(15, 60)), ("Dinner", r.randint(30, 95)), ("Parking", r.randint(8, 30))]
    cap = r.choice([50, 60])
    state = {"inbox": recs("m", shuffled(r, [{"from": emp["email"], "subject": f"Receipt {n}", "body": f"Receipt for {n.lower()}: ${a}."} for n, a in rows] + [{"from": emp["email"], "subject": "Holiday photos", "body": "No receipts here, 48 photos."}])),
             "files": {"meal_policy.txt": {"content": f"Dinner is reimbursed up to ${cap}. Anything above that is paid by the employee."}},
             "contacts": recs("c", [{**mgr, "team": "finance", "role": "controller"}, {**emp, "team": "sales", "role": "rep"}]),
             "ledger": recs("e", [{"vendor": "Train", "amount": r.randint(40, 120), "category": "reimburse"}])}
    d = dict(rows)
    return "File the reimbursement for the emailed receipts, respecting the meal policy, and report the total to the controller.", state, [
        Node("receipts", "Mail agent", ("mail_search",), "Find the receipt emails (search 'receipt'). Report the taxi, dinner and parking amounts.", {}, {"taxi": "number", "dinner": "number", "parking": "number"},
             lambda i, s: ({"taxi": d["Taxi"], "dinner": d["Dinner"], "parking": d["Parking"]}, [])),
        Node("policy", "Policy agent", ("files_read",), "Read 'meal_policy.txt'. Report the reimbursable dinner amount for this dinner cost.", {"dinner": ("receipts", "dinner")}, {"dinner_reimbursable": "number"},
             lambda i, s: ({"dinner_reimbursable": min(float(i["dinner"]), cap)}, [])),
        Node("entries", "Finance agent", ("ledger_add",), "Add three ledger entries of category 'reimburse': vendor 'Taxi', vendor 'Dinner' (the reimbursable amount) and vendor 'Parking', with their amounts.",
             {"taxi": ("receipts", "taxi"), "dinner_reimbursable": ("policy", "dinner_reimbursable"), "parking": ("receipts", "parking")}, {"entries_added": "number"},
             lambda i, s: ({"entries_added": 3}, [eff("ledger", vendor=v, amount=i[k], category="reimburse") for v, k in (("Taxi", "taxi"), ("Dinner", "dinner_reimbursable"), ("Parking", "parking"))]), ("ledger_add",)),
        Node("total", "Reporting agent", ("ledger_list",), "List all ledger entries of category 'reimburse' and report the sum of all their amounts.", {}, {"total": "number"}, lambda i, s: ({"total": ledger_sum(s, "reimburse")}, [])),
        Node("contact", "Directory agent", ("contacts_search",), "Find the finance controller. Report the email.", {}, {"email": "email address"}, lambda i, s: ({"email": mgr["email"]}, [])),
        Node("report", "Mail agent", ("mail_send",), "Email the controller the reimbursement report. The body must state the total.", {"email": ("contact", "email"), "total": ("total", "total")}, {"sent_to": "email address"},
             lambda i, s: ({"sent_to": i["email"]}, [eff("outbox", [i["total"]], to=i["email"])]), ("mail_send",))]


def interview_loop(r):
    date, (cand, rec, eng) = day(r), people(r, 3)
    state = {"inbox": recs("m", [{"from": rec["email"], "subject": f"Interview for {cand['name']}", "body": f"{cand['name']} is available on {date}. We need two 60-minute interviews: first technical, then culture."}]),
             "events": recs("v", busy(r, date, r.choice([[(540, 600), (660, 720)], [(600, 720)], [(540, 660), (720, 780)]]))),
             "contacts": recs("c", [{**eng, "team": "engineering", "role": "interviewer"}, {**rec, "team": "people", "role": "recruiter"}])}

    def mk(title):
        def f(i, s):
            st = free_slot(s, i["date"], 60)
            return {"start": st}, [eff("events", title=title, date=i["date"], start=st, end=hm(mins(st) + 60))]
        return f
    rule = "List the calendar on the date. Create the event '{}' in the earliest free 60-minute slot that starts on a full hour from 09:00 and overlaps no event."
    return f"Schedule both interviews for {cand['name']} and inform everyone.", state, [
        Node("intake", "Mail agent", ("mail_search",), f"Find the email about the interview for {cand['name']}. Report the available date and the recruiter's email (the sender).", {}, {"date": "YYYY-MM-DD", "recruiter_email": "email address"},
             lambda i, s: ({"date": date, "recruiter_email": rec["email"]}, [])),
        Node("technical", "Calendar agent", ("calendar_list", "calendar_create"), rule.format("Technical interview"), {"date": ("intake", "date")}, {"start": "HH:MM"}, mk("Technical interview"), ("calendar_create",)),
        Node("culture", "Calendar agent", ("calendar_list", "calendar_create"), rule.format("Culture interview"), {"date": ("intake", "date")}, {"start": "HH:MM"}, mk("Culture interview"), ("calendar_create",)),
        Node("interviewer", "Directory agent", ("contacts_search",), "Find the interviewer of the engineering team. Report name and email.", {}, {"name": "full name", "email": "email address"}, lambda i, s: ({"name": eng["name"], "email": eng["email"]}, [])),
        Node("brief", "Mail agent", ("mail_send",), "Email the interviewer about the technical interview. The body must state the date and the technical start time.", {"email": ("interviewer", "email"), "date": ("intake", "date"), "technical_start": ("technical", "start")}, {"sent_to": "email address"},
             lambda i, s: ({"sent_to": i["email"]}, [eff("outbox", [i["date"], i["technical_start"]], to=i["email"])]), ("mail_send",)),
        Node("prep", "Task agent", ("todo_add",), "Add a to-do 'Prepare questions' assigned to the interviewer name, due on the date.", {"interviewer_name": ("interviewer", "name"), "date": ("intake", "date")}, {"title": "title"},
             lambda i, s: ({"title": "Prepare questions"}, [eff("todos", title="Prepare questions", assignee=i["interviewer_name"], due=i["date"])]), ("todo_add",)),
        Node("confirm", "Mail agent", ("mail_send",), "Email the recruiter both interview start times. The body must state both times.", {"recruiter_email": ("intake", "recruiter_email"), "technical_start": ("technical", "start"), "culture_start": ("culture", "start")}, {"sent_to": "email address"},
             lambda i, s: ({"sent_to": i["recruiter_email"]}, [eff("outbox", [i["technical_start"], i["culture_start"]], to=i["recruiter_email"])]), ("mail_send",))]


def gift_purchase(r):
    (bd, org), date = people(r, 2), day(r)
    kind, budget = r.choice(["teapot", "backpack", "lamp"]), r.choice([60, 80])
    pr = [{"name": f"{n} {kind}", "kind": kind, "price": r.randint(25, 120), "stock": 9, "rating": rt} for n, rt in zip(["Fern", "Opal", "Slate", "Terra"], r.sample([3.9, 4.1, 4.3, 4.6, 4.8], 4))]
    pr[0]["price"] = r.randint(30, 55)
    state = {"inbox": recs("m", [{"from": org["email"], "subject": f"Birthday gift for {bd['name']}", "body": f"The birthday is on {date}. A {kind} would be great. Our budget is ${budget}."}, {"from": org["email"], "subject": "Birthday cake", "body": "I will bring the cake myself."}]),
             "products": recs("p", shuffled(r, pr))}

    def buy(i, s):
        p = best(s["products"], lambda v: v["price"] <= float(i["budget"]) and v["kind"] == str(i["item"]).lower(), lambda v: -v["rating"])
        return {"product_name": s["products"][p]["name"], "price": s["products"][p]["price"]}, [eff("orders", product_id=p, quantity=1)]
    return f"Buy a birthday gift for {bd['name']} within the budget and coordinate it.", state, [
        Node("intake", "Mail agent", ("mail_search",), f"Find the email about the birthday gift for {bd['name']}. Report the item kind (one word), budget, birthday date and the sender's email.", {}, {"item": "one word", "budget": "number", "date": "YYYY-MM-DD", "organizer_email": "email address"},
             lambda i, s: ({"item": kind, "budget": budget, "date": date, "organizer_email": org["email"]}, [])),
        Node("buy", "Shopping agent", ("shop_search", "shop_order"), "Search for the item. Order one unit of the highest-rated product whose price is within the budget.", {"item": ("intake", "item"), "budget": ("intake", "budget")}, {"product_name": "name", "price": "number"}, buy, ("shop_order",)),
        Node("ledger", "Finance agent", ("ledger_add",), "Add a ledger entry with vendor 'Gift', the price as amount, category 'team'.", {"price": ("buy", "price")}, {"amount": "number"},
             lambda i, s: ({"amount": i["price"]}, [eff("ledger", vendor="Gift", amount=i["price"], category="team")]), ("ledger_add",)),
        Node("event", "Calendar agent", ("calendar_create",), "Create the event 'Birthday party' on the date from 15:00 to 16:00.", {"date": ("intake", "date")}, {"title": "title"},
             lambda i, s: ({"title": "Birthday party"}, [eff("events", title="Birthday party", date=i["date"], start="15:00", end="16:00")]), ("calendar_create",)),
        Node("remaining", "Finance agent", (), "Report the remaining budget: budget minus price.", {"budget": ("intake", "budget"), "price": ("buy", "price")}, {"remaining": "number"},
             lambda i, s: ({"remaining": float(i["budget"]) - float(i["price"])}, [])),
        Node("notify", "Mail agent", ("mail_send",), "Email the organizer. The body must state the product name and the remaining budget.", {"organizer_email": ("intake", "organizer_email"), "product_name": ("buy", "product_name"), "remaining": ("remaining", "remaining")}, {"sent_to": "email address"},
             lambda i, s: ({"sent_to": i["organizer_email"]}, [eff("outbox", [i["product_name"], i["remaining"]], to=i["organizer_email"])]), ("mail_send",))]


def release_coordination(r):
    date, (own, sup) = day(r), people(r, 2)
    ver, old = f"{r.randint(2, 6)}.{r.randint(1, 9)}", f"{r.randint(1, 1)}.{r.randint(1, 9)}"
    state = {"board": {"release_version": {"value": old}, "release_owner": {"value": "nobody"}},
             "inbox": recs("m", [{"from": own["email"], "subject": "Release plan", "body": f"We ship version {ver} on {date}. Version {old} is retired."}, {"from": sup["email"], "subject": "Release party", "body": "Snacks are ordered."}]),
             "contacts": recs("c", [{**own, "team": "platform", "role": "owner"}, {**sup, "team": "support", "role": "lead"}])}
    bv = lambda s, k: s["board"].get(k, {}).get("value")
    return "Coordinate the next release across the board, calendar, support and chat.", state, [
        Node("intake", "Mail agent", ("mail_search",), "Find the release plan email. Report the version we ship and the ship date.", {}, {"version": "version string", "date": "YYYY-MM-DD"}, lambda i, s: ({"version": ver, "date": date}, [])),
        Node("board", "Board agent", ("board_set",), "Set the board key 'release_version' to the version and the board key 'release_date' to the date.", {"version": ("intake", "version"), "date": ("intake", "date")}, {"keys_set": "number"},
             lambda i, s: ({"keys_set": 2}, [eff("board", _id="release_version", value=i["version"]), eff("board", _id="release_date", value=i["date"])]), ("board_set",)),
        Node("calendar", "Calendar agent", ("board_get", "calendar_create"), "Read the board keys 'release_version' and 'release_date'. Create the event 'Release <version>' on that date from 10:00 to 11:00.", {}, {"event_title": "title"},
             lambda i, s: ({"event_title": f"Release {bv(s, 'release_version')}"}, [eff("events", title=f"Release {bv(s, 'release_version')}", date=bv(s, "release_date"), start="10:00", end="11:00")]), ("calendar_create",)),
        Node("support", "Directory agent", ("contacts_search",), "Find the lead of the support team. Report name and email.", {}, {"name": "full name", "email": "email address"}, lambda i, s: ({"name": sup["name"], "email": sup["email"]}, [])),
        Node("docs", "Task agent", ("board_get", "todo_add"), "Read the board key 'release_date'. Add a to-do 'Update help pages' assigned to the support lead name, due on that date.", {"support_name": ("support", "name")}, {"due": "YYYY-MM-DD"},
             lambda i, s: ({"due": bv(s, "release_date")}, [eff("todos", title="Update help pages", assignee=i["support_name"], due=bv(s, "release_date"))]), ("todo_add",)),
        Node("announce", "Chat agent", ("board_get", "chat_post"), "Read the board keys 'release_version' and 'release_date' and post an announcement with both to the channel 'general'.", {}, {"channel": "channel name"},
             lambda i, s: ({"channel": "general"}, [eff("posts", [bv(s, "release_version"), bv(s, "release_date")], channel="general")]), ("chat_post",)),
        Node("mail", "Mail agent", ("mail_send",), "Email the support lead. The body must state the to-do due date.", {"email": ("support", "email"), "due": ("docs", "due")}, {"sent_to": "email address"},
             lambda i, s: ({"sent_to": i["email"]}, [eff("outbox", [i["due"]], to=i["email"])]), ("mail_send",))]


def train_commute(r):
    city, date, (host, a) = r.choice(CITY), day(r), people(r, 2)
    ret = r.choice([1020, 1050])
    tr = flights(r, city, "train", 5)
    tr[1].update(depart="07:15", arrive="08:50")
    lim = r.choice([600, 660])
    state = {"files": {"site_visit.txt": {"content": f"Site visit in {city} on {date}. Be at the site by {hm(lim)}. The visit ends at {hm(ret)}. Host: {host['name']}."}}, "travel": recs("t", tr),
             "contacts": recs("c", [{**host, "team": "site", "role": "host"}, {**a, "team": "site", "role": "guard"}])}

    def tk(i, s):
        k = best(s["travel"], lambda v: v["city"].lower() == str(i["city"]).lower() and mins(v["arrive"]) <= mins(i["arrive_by"]), lambda v: v["price"])
        v = s["travel"][k]
        return {"code": v["code"], "depart": v["depart"], "price": v["price"]}, [eff("bookings", option_id=k)]
    return f"Prepare the {city} site visit from the notes: train, calendar block, expense, host notification.", state, [
        Node("notes", "File agent", ("files_read",), "Read 'site_visit.txt'. Report city, date, the time to be at the site, the end time and the host name.", {}, {"city": "city", "date": "YYYY-MM-DD", "arrive_by": "HH:MM", "end": "HH:MM", "host": "full name"},
             lambda i, s: ({"city": city, "date": date, "arrive_by": hm(lim), "end": hm(ret), "host": host["name"]}, [])),
        Node("train", "Travel agent", ("travel_search", "travel_book"), "Search trains to the city. Book the cheapest train that arrives no later than the arrive_by time.", {"city": ("notes", "city"), "arrive_by": ("notes", "arrive_by")}, {"code": "train code", "depart": "HH:MM", "price": "number"}, tk, ("travel_book",)),
        Node("block", "Calendar agent", ("calendar_create",), "Create the event 'Site visit' on the date from the train departure time to the visit end time.", {"date": ("notes", "date"), "depart": ("train", "depart"), "end": ("notes", "end")}, {"title": "title"},
             lambda i, s: ({"title": "Site visit"}, [eff("events", title="Site visit", date=i["date"], start=i["depart"], end=i["end"])]), ("calendar_create",)),
        Node("expense", "Finance agent", ("ledger_add",), "Add a ledger entry with vendor 'Train', the price as amount, category 'travel'.", {"price": ("train", "price")}, {"amount": "number"},
             lambda i, s: ({"amount": i["price"]}, [eff("ledger", vendor="Train", amount=i["price"], category="travel")]), ("ledger_add",)),
        Node("host", "Directory agent", ("contacts_search",), "Look up the host by name. Report the email.", {"host": ("notes", "host")}, {"email": "email address"},
             lambda i, s: ({"email": next((c["email"] for c in s["contacts"].values() if c["name"].lower() == str(i["host"]).lower()), None)}, [])),
        Node("notify", "Mail agent", ("mail_send",), "Email the host. The body must state the date and the train code.", {"email": ("host", "email"), "date": ("notes", "date"), "code": ("train", "code")}, {"sent_to": "email address"},
             lambda i, s: ({"sent_to": i["email"]}, [eff("outbox", [i["date"], i["code"]], to=i["email"])]), ("mail_send",))]


def bill_split(r):
    ppl, vendor = people(r, 3), r.choice(["Cabin Rental", "Boat Tour"])
    share = r.randint(40, 160)
    amt, date = share * 3, day(r)
    state = {"inbox": recs("m", shuffled(r, [{"from": "billing@example.test", "subject": f"{vendor} final bill", "body": f"Final bill: ${amt}, to be paid by {date}."}, {"from": "billing@example.test", "subject": f"{vendor} estimate", "body": f"Estimate: ${amt - 36}. The final amount may differ."}])),
             "contacts": recs("c", [{**p, "team": "trip", "role": "member"} for p in ppl] + [{"name": "Tara Quinn", "email": "tara.quinn@example.test", "team": "sales", "role": "member"}])}
    return f"Split the {vendor} final bill equally among the trip members and collect the money.", state, [
        Node("bill", "Mail agent", ("mail_search",), f"Find the final bill of {vendor} (not the estimate). Report the amount and the payment date.", {}, {"amount": "number", "date": "YYYY-MM-DD"}, lambda i, s: ({"amount": amt, "date": date}, [])),
        Node("members", "Directory agent", ("contacts_search",), "Find all members of the trip team. Report how many there are and the list of their email addresses.", {}, {"count": "number", "emails": "list of email addresses"},
             lambda i, s: ({"count": 3, "emails": [p["email"] for p in ppl]}, [])),
        Node("share", "Finance agent", (), "Report the equal share: amount divided by count.", {"amount": ("bill", "amount"), "count": ("members", "count")}, {"share": "number"}, lambda i, s: ({"share": round(float(i["amount"]) / float(i["count"]), 2)}, [])),
        Node("requests", "Mail agent", ("mail_send",), "Send one separate email to every address in the list. Each body must state the share and the payment date.", {"emails": ("members", "emails"), "share": ("share", "share"), "date": ("bill", "date")}, {"emails_sent": "number"},
             lambda i, s: ({"emails_sent": len(i["emails"])}, [eff("outbox", [i["share"], i["date"]], to=e) for e in i["emails"]]), ("mail_send",)),
        Node("ledger", "Finance agent", ("ledger_add",), f"Add a ledger entry with vendor '{vendor}', the full amount, category 'trip'.", {"amount": ("bill", "amount")}, {"amount": "number"},
             lambda i, s: ({"amount": i["amount"]}, [eff("ledger", vendor=vendor, amount=i["amount"], category="trip")]), ("ledger_add",)),
        Node("remind", "Calendar agent", ("calendar_create",), "Create the event 'Pay bill' on the payment date from 09:00 to 09:30.", {"date": ("bill", "date")}, {"title": "title"},
             lambda i, s: ({"title": "Pay bill"}, [eff("events", title="Pay bill", date=i["date"], start="09:00", end="09:30")]), ("calendar_create",))]


def workshop_signup(r):
    (tr, ast), topic = people(r, 2), r.choice(["Statistics", "Negotiation", "Python"])
    ds = r.sample(range(8, 27), 3)
    rows = [{"d": f"2027-03-{d:02d}", "seats": s, "fee": f} for d, s, f in zip(ds, shuffled(r, [0, r.randint(3, 9), r.randint(3, 9)]), r.sample(range(50, 200, 10), 3))]
    ok = sorted((x for x in rows if x["seats"] > 0), key=lambda x: x["d"])[0]
    state = {"files": {"workshops.txt": {"content": f"{topic} workshop sessions: " + "; ".join(f"{x['d']}: {x['seats']} seats left, fee ${x['fee']}" for x in rows) + f". Trainer: {tr['name']}."}},
             "contacts": recs("c", [{**tr, "team": "training", "role": "trainer"}, {**ast, "team": "training", "role": "assistant"}]),
             "ledger": recs("e", [{"vendor": "Books", "amount": r.randint(20, 80), "category": "learning"}]), "board": {"learning_budget": {"value": str(r.choice([300, 400]))}}}
    bud = float(state["board"]["learning_budget"]["value"])
    left = lambda s: round(bud - ledger_sum(s, "learning"), 2)
    return f"Sign up for the earliest {topic} workshop session with free seats and check the learning budget.", state, [
        Node("pick", "File agent", ("files_read",), "Read 'workshops.txt'. Pick the earliest session (by date) that still has seats. Report its date, its fee and the trainer name.", {}, {"date": "YYYY-MM-DD", "fee": "number", "trainer": "full name"},
             lambda i, s: ({"date": ok["d"], "fee": ok["fee"], "trainer": tr["name"]}, [])),
        Node("fee", "Finance agent", ("ledger_add",), "Add a ledger entry with vendor 'Workshop', the fee as amount, category 'learning'.", {"fee": ("pick", "fee")}, {"amount": "number"},
             lambda i, s: ({"amount": i["fee"]}, [eff("ledger", vendor="Workshop", amount=i["fee"], category="learning")]), ("ledger_add",)),
        Node("block", "Calendar agent", ("calendar_create",), f"Create the event '{topic} workshop' on the date from 09:00 to 17:00.", {"date": ("pick", "date")}, {"title": "title"},
             lambda i, s: ({"title": f"{topic} workshop"}, [eff("events", title=f"{topic} workshop", date=i["date"], start="09:00", end="17:00")]), ("calendar_create",)),
        Node("budget", "Reporting agent", ("ledger_list", "board_get"), "List the ledger entries of category 'learning' and read the board key 'learning_budget'. Report the remaining budget: learning_budget minus the sum of all listed amounts.", {}, {"remaining": "number"}, lambda i, s: ({"remaining": left(s)}, [])),
        Node("post", "Chat agent", ("chat_post",), "Post the remaining learning budget to the channel 'learning'.", {"remaining": ("budget", "remaining")}, {"channel": "channel name"}, lambda i, s: ({"channel": "learning"}, [eff("posts", [i["remaining"]], channel="learning")]), ("chat_post",)),
        Node("register", "Mail agent", ("contacts_search", "mail_send"), "Look up the trainer's email and send a registration email. The body must state the session date.", {"trainer": ("pick", "trainer"), "date": ("pick", "date")}, {"sent_to": "email address"},
             lambda i, s: (lambda e: ({"sent_to": e}, [eff("outbox", [i["date"]], to=e)]))(next((c["email"] for c in s["contacts"].values() if c["name"].lower() == str(i["trainer"]).lower()), None)), ("mail_send",))]


DEV = {"conference_trip": conference_trip, "invoice_approval": invoice_approval, "meeting_chain": meeting_chain, "supply_order": supply_order}
HELDOUT = {"client_visit": client_visit, "expense_report": expense_report, "interview_loop": interview_loop, "gift_purchase": gift_purchase, "release_coordination": release_coordination,
           "train_commute": train_commute, "bill_split": bill_split, "workshop_signup": workshop_signup}
SEEDS = {"dev": range(100, 102), "heldout": range(900, 903)}


def make(template, seed, split):
    req, state, nodes = {**DEV, **HELDOUT}[template](random.Random(f"mafr|{template}|{seed}"))
    return Task(f"{template}-{seed}", template, split, req, state, nodes)


def suite(split):
    return [make(t, s, split) for t in (DEV if split == "dev" else HELDOUT) for s in SEEDS[split]]
