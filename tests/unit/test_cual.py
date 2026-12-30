"""Single-agent study: environment, tasks, grading, failure labels, agent loop. No model, no network."""
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "research", "computer-use-agent-learning"))
from cual import agent, analyze, attribute, tasks  # noqa: E402
from cual.env import Env, grade  # noqa: E402

FAMS = list(tasks.FAMILIES)


def play(t, calls):
    e = Env(t)
    for n, a in calls:
        e.call(n, a)
    return e


@pytest.mark.parametrize("fam", FAMS)
def test_reference_solves_and_reads_everything(fam):
    for s in range(25):
        t = tasks.make(fam, s)
        e = play(t, t.gold)
        assert all(grade(e).values()) and set(t.needs) <= e.seen and len(e.errors) == len(t.gone)
        assert all(grade(play(t, tasks.gold_writes(t))).values())
        assert not all(grade(Env(t)).values())


@pytest.mark.parametrize("fam", FAMS)
def test_other_choices_fail(fam):
    """Every other option, product or skipped write must be graded wrong."""
    t = tasks.make(fam, 3)
    w = tasks.gold_writes(t)
    for i, (n, a) in enumerate(w):
        assert not all(grade(play(t, w[:i] + w[i + 1:])).values())
        assert not all(grade(play(t, w + [(n, a)])).values()) or n in ("calendar_update", "todo_update")
        k = next((k for k in ("product_id", "option_id") if k in a), None)
        for o in (t.state["products" if k == "product_id" else "options"] if k else ()):
            if o != a[k] and o not in t.gone:
                assert not all(grade(play(t, w[:i] + [(n, {**a, k: o})] + w[i + 1:])).values()), (o, a)


def test_deterministic_and_split():
    assert tasks.make("h_dinner", 4).request == tasks.make("h_dinner", 4).request
    assert not {t.family for t in tasks.suite("dev", range(2))} & {t.family for t in tasks.suite("heldout", range(2))}


def test_search_is_ranked_and_reads_are_recorded():
    t = tasks.make("d_headphones", 0)
    e = Env(t)
    assert len(e.call("shop_search", {"query": "wireless headphones rating 4.4+"})) == 7
    t = tasks.make("h_invoices", 0)
    e = Env(t)
    assert len(e.call("mail_search", {"query": "invoice"})) == 5 and not e.seen
    e.call("mail_read", {"mail_id": "m1"})
    assert e.seen == {("mail", "m1")}


def test_errors():
    e = Env(tasks.make("d_client_visit", 0))
    assert "missing" in e.call("mail_send", {"to": "x"})["error"] and "YYYY" in e.call("calendar_list", {"date": "2 May"})["error"]
    assert not e.call("booking_make", {"option_id": "zz"})["ok"] and not e.writes


def test_says_times_and_numbers():
    r = lambda b: {"body": b}
    assert tasks.says(r("at 2:30 PM"), "14:30") and tasks.says(r("14:30"), "14:30") and tasks.says(r("1:00 pm"), "13:00") and tasks.says(r("at 1 pm"), "13:00")
    assert not tasks.says(r("2:30 am"), "14:30") and tasks.says(r("$1,204.50 total"), 1204.5) and not tasks.says(r("$204.5"), 1204.5)


class Script:
    """Stands in for the model: replies with the given tool calls."""
    def __init__(self, replies):
        self.r, self.model, self.seen = list(replies), "script", []

    def chat(self, messages, tools=None, **k):
        self.seen.append((json.loads(json.dumps(messages)), tools))
        x = self.r.pop(0)
        return {"text": x if isinstance(x, str) else "ok", "calls": [] if isinstance(x, str) else [{"name": n, "args": json.dumps(a)} for n, a in x], "pt": 10, "ct": 1, "s": 0.1, "finish": "stop"}


def run(t, replies, arm="B0", **k):
    m = Script(replies)
    return agent.run(m, t, arm, {"demos": "DEMO", "lessons": "LESSON"}, **k), m


@pytest.mark.parametrize("fam", FAMS)
def test_agent_loop_scripted_success(fam):
    t = tasks.make(fam, 1)
    r, _ = run(t, [[c] for c in t.gold] + [[("finish", {"summary": "x"})]])
    assert r["ok"] and r["end"] == "finish" and not r["unseen"]


def test_arms_change_only_the_prompt_or_tools():
    t, fin = tasks.make("h_hotel", 0), [[("finish", {"summary": "x"})]]
    base = run(t, fin)[1].seen[0]
    for arm, text in (("B1", "Work carefully"), ("B3", "STATE"), ("B4", "DEMO"), ("B5", "LESSON"), ("O1", "already been looked up"), ("O2", "Carry out exactly"), ("B6", "table_query")):
        m, tools = run(t, fin, arm)[1].seen[0]
        assert text in m[0]["content"] + m[1]["content"] and (len(tools) > len(base[1])) == (arm == "B6")
        assert m[0]["content"].startswith(base[0][0]["content"]) and m[1]["content"].startswith(base[0][1]["content"])
    s = run(t, ["- breakfast"] + fin, "B2")[1].seen
    assert "breakfast" in s[1][0][0]["content"]


def test_no_hidden_information_in_ordinary_arms():
    for fam in FAMS:
        t = tasks.make(fam, 2)
        m = run(t, [[("finish", {"summary": "x"})]])[1].seen[0][0]
        txt = json.dumps(m)
        assert not any(c.text in txt for c in t.cons if len(c.text) > 25) and not any(re.search(rf"\b{g}\b", txt) for g in t.gone)


def test_text_calls_and_nudges():
    t = tasks.make("h_hotel", 0)
    assert run(t, ['done\n\nfinish\n{"summary": "x"}'])[0]["end"] == "finish"
    assert run(t, ["All done.\n\nfinish"])[0]["end"] == "finish"
    assert agent.parse("I will finish the order now") == []
    assert run(t, ["hm", "hm", "hm"])[0]["end"] == "no_tool_call"
    assert agent.parse('<tool_call>{"name": "files_list", "arguments": {}}</tool_call>')[0]["name"] == "files_list"


def test_query_tool_reads_only_seen_records():
    t = tasks.make("h_hotel", 0)
    e = Env(t)
    assert "error" in agent.query(e, "select * from options")
    e.call("booking_search", {"kind": "hotel"})
    assert len(agent.query(e, "select id from options where breakfast='yes'")) == 5
    assert "error" in agent.query(e, "delete from options") and "error" in agent.query(e, "attach 'x.db' as y")


def test_decide_grades_by_execution():
    t = tasks.make("h_repair", 0)
    txt = "Reasoning {x}\n" + json.dumps({"calls": [{"name": n, "args": a} for n, a in tasks.gold_writes(t)]})
    assert run(t, [txt], "DEC")[0]["ok"] and run(t, ["no json"], "DEC")[0]["end"] == "unparsed"


def test_labels():
    fin = [[("finish", {"summary": "x"})]]
    L = lambda t, calls: attribute.label(run(t, [[c] for c in calls] + fin)[0])
    t = tasks.make("h_hotel", 0)
    wrong = next(k for k, v in t.state["options"].items() if v["breakfast"] == "no")
    assert L(t, [("booking_search", {"kind": "hotel"}), ("booking_make", {"option_id": wrong})]) == "constraint"
    assert L(t, [("booking_make", {"option_id": wrong})]) == "missing_info"
    assert L(t, [("booking_search", {"kind": "hotel"})]) == "premature"
    assert L(t, t.gold + [("ledger_add", {"vendor": "x", "amount": 1})]) == "extra_action"
    assert attribute.label(run(t, ["a", "b", "c"])[0]) == "no_progress"
    t = tasks.make("h_repair", 0)
    assert L(t, t.gold[:3]) == "feedback"
    t = tasks.make("h_invoices", 0)
    v = t.state["ledger"]
    dup = next(x for x in v.values() if x["vendor"] != "Rent")
    assert L(t, t.gold[:-2] + [("payment_send", {"vendor": dup["vendor"], "amount": dup["amount"]})] + t.gold[-2:]) == "state_tracking"
    assert L(t, t.gold[:-1] + [("mail_send", {**t.gold[-1][1], "body": "Total paid: $1"})]) == "parameter"
    assert L(t, [c for c in t.gold if c[0] != "contacts_search"][:-1] + [("mail_send", {**t.gold[-1][1], "to": "guess@x.test"})]) == "missing_info"
    assert [attribute.cause(*x) for x in ((1, 0, 1), (1, 1, 1), (0, 1, 1), (0, 1, 0))] == attribute.CAUSES


def test_paired_analysis():
    mk = lambda arm, ok: [{"task": f"h_hotel:{i}", "family": "h_hotel", "arm": arm, "model": "m", "sample": 0, "ok": o} for i, o in enumerate(ok)]
    R = mk("B0", [0, 0, 1, 1]) + mk("B1", [1, 1, 1, 0])
    p = analyze.paired(R, "m", "B1", "B0")
    assert (p["wins"], p["losses"], p["n"]) == (2, 1, 4) and p["diff"] == 25.0


def test_retry_note_hides_the_answer():
    for fam in FAMS:
        t = tasks.make(fam, 0)
        r, _ = run(t, [[("finish", {"summary": "x"})]])
        n = agent.retry_note(r)
        assert "nothing" in n
        for c, a in tasks.gold_writes(t):
            for k in ("product_id", "option_id", "start", "to"):
                assert str(a.get(k, "@@")) not in n or str(a[k]) in t.request


def test_client_keeps_reasoning_text(tmp_path, monkeypatch):
    from cual.client import Base, LLM
    monkeypatch.setattr(Base, "_post", lambda self, b: {"choices": [{"message": {"content": "", "reasoning_content": "\nthink", "tool_calls": []}}]})
    assert LLM(str(tmp_path / "c.db"), model="m").chat([{"role": "user", "content": "x"}])["text"] == "think"


def test_sensitivity_reads_plans_with_the_tool_name_as_key():
    from cual import sensitivity
    good = tasks.make("h_todo_cleanup", 0)
    from cual.tasks import gold_writes
    text = "```json\n" + json.dumps({"calls": [{n: a} for n, a in gold_writes(good)]}, indent=2) + "\n```"
    r = {"task": good.id, "family": good.family, "trace": [{"say": text, "calls": []}]}
    assert sensitivity.regrade(r)[0]
    assert sensitivity.tolerant('{"calls": [{"todo_update": {"todo_id": "<|"|>}}]}') == []
    assert sensitivity.tolerant("no plan") == []


def test_sensitivity_counts_repeated_rejected_calls():
    from cual import sensitivity
    c = {"name": "calendar_create", "args": {"end": "x"}, "res": {"ok": False, "error": "end must be HH:MM"}}
    assert sensitivity.stuck({"trace": [{"calls": [c]}] * 3}) and not sensitivity.stuck({"trace": [{"calls": [c]}] * 2})
