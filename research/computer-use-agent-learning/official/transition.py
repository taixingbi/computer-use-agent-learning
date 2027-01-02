"""D53: natural step pairs (screen before, announced action, screen after) and checks of whether the step did what it announced.
usage: transition.py pick OUT.jsonl                     draw the sample (docs/D53_PROTOCOL.md)
       transition.py sheets PAIRS.jsonl DIR             pictures for labelling, without any check's answer
       transition.py check PAIRS.jsonl MODEL OUT.jsonl  B2 and B4 with a local model; resumes
       transition.py score PAIRS.jsonl LABELS.json ANSWERS.jsonl...  """
import base64, json, random, re, sys, time, urllib.request
from pathlib import Path

C = Path.home() / ".cache"; URL = "http://127.0.0.1:1234/v1/chat/completions"
NATURAL = ("mypcbench-d45/runs/control", "mypcbench-d50/runs/example", "mypcbench-d52/runs")
KNOWN = ("mypcbench-d45/runs/control", "mypcbench-d45/runs/feedback", "mypcbench-d50/runs/original")
QUIET = {"wait", "screenshot", "terminate", "answer", "mouse_move"}


def intent(reply):
    m = re.search(r"Action:\s*(.+?)\s*(?:<tool_call>|$)", reply, re.S); return " ".join(m[1].split()) if m else ""


def call(reply):
    """The sent call as one readable line."""
    a = re.search(r"<parameter=action>\s*(\w+)", reply); rest = re.findall(r"<parameter=(?!action)(\w+)>\s*(.*?)\s*</parameter>", reply, re.S)
    return (a[1] if a else "none") + "".join(f" {k}={v}" for k, v in rest)


def pairs(base):
    for d in sorted((C / base).iterdir()):
        if not (d / "traj.jsonl").exists(): continue
        last = {r["step_num"]: r for r in map(json.loads, (d / "traj.jsonl").read_text().splitlines())}   # a step can have several rows; the last holds its final picture
        eff = {e["step"]: e for e in map(json.loads, d.with_suffix(".effect").read_text().splitlines())}
        for k, r in sorted(last.items()):
            a, b = last.get(k - 1, {}).get("screenshot_file"), r.get("screenshot_file")
            if k < 2 or k not in eff or not a or not b or not intent(r["response"]): continue
            yield {"id": f"{base.split('-')[1].split('/')[0]}-{Path(base).name}-{d.name}-{k}", "run": f"{base}/{d.name}", "step": k, "before": a, "after": b, "intent": intent(r["response"]),
                   "call": call(r["response"]), "click": [int(x) for x in m.groups()] if (m := re.search(r"[cC]lick\((\d+), (\d+)", r["action"] or "")) else None,
                   "unsent": bool(eff[k]["announced_not_sent"]), "sent": eff[k]["sent"], "b1_same": bool(eff[k]["same_screen"])}


def pick(n=6, known=30, seed=53):
    rnd = random.Random(seed); out = []
    for base in NATURAL:
        runs = {}
        for p in pairs(base):
            if not p["unsent"] and p["sent"] and not set(p["sent"]) <= QUIET: runs.setdefault(p["run"], []).append(p)
        for r in sorted(runs): out += [{**p, "set": "natural"} for p in sorted(rnd.sample(runs[r], min(n, len(runs[r]))), key=lambda p: p["step"])]
    return out + [{**p, "set": "known"} for p in rnd.sample([p for b in KNOWN for p in pairs(b) if p["unsent"]], known)]


def sheets(P, dest, per=2):
    from PIL import Image, ImageDraw
    Path(dest).mkdir(parents=True, exist_ok=True)
    for i in range(0, len(P), per):
        S = Image.new("RGB", (1600, 560 * per), "white"); D = ImageDraw.Draw(S)
        for j, p in enumerate(P[i:i + per]):
            y = 560 * j; D.text((6, y + 4), f"#{i + j}  {p['id']}\n{p['intent'][:250]}\nSENT: {p['call'][:220]}", fill="black", font_size=15)
            for x, f in ((0, p["before"]), (802, p["after"])):
                im = Image.open(C / p["run"] / f).convert("RGB")
                if p["click"] and x == 0:
                    a, b = p["click"]; ImageDraw.Draw(im).ellipse((a - 16, b - 16, a + 16, b + 16), outline="red", width=4)
                S.paste(im.resize((798, 499)), (x, y + 60))
        S.save(Path(dest, f"s{i // per:02}.png"))


EXPECT = 'The picture shows a computer screen. Next, this action is carried out:\n"{intent}"\nIn one or two sentences: what must be visible on the screen afterwards if the action works? Name concrete things.'
JUDGE = ('The first picture shows a computer screen before an action, the second one after it.\nAction: "{intent}"\n{extra}Did the action have its intended effect? Look at what really changed. '
         'A change of the screen alone is not enough, and the action may have failed.\nAnswer only with JSON: {{"change": "what changed, in a few words", "worked": true or false}}')


def ask(model, text, pictures, limit=300):
    c = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(Path(f).read_bytes()).decode()}} for f in pictures] + [{"type": "text", "text": text}]
    body = {"model": model, "temperature": 0, "max_tokens": limit, "messages": [{"role": "user", "content": c}]}
    if "3.5" in model: body["reasoning_effort"] = "none"
    t = time.time(); r = json.load(urllib.request.urlopen(urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=300))
    return {"text": r["choices"][0]["message"]["content"] or "", "s": round(time.time() - t, 2), "in": r["usage"]["prompt_tokens"], "out": r["usage"]["completion_tokens"]}


def worked(text):
    m = re.search(r'"worked"\s*:\s*(true|false)', text, re.I); return None if not m else m[1].lower() == "true"


def check(P, model, out):
    done = {json.loads(x)["id"] for x in Path(out).read_text().splitlines()} if Path(out).exists() else set()
    for p in P:
        if p["id"] in done: continue
        a, b = C / p["run"] / p["before"], C / p["run"] / p["after"]
        b2 = ask(model, JUDGE.format(intent=p["intent"], extra=""), [a, b]); e = ask(model, EXPECT.format(intent=p["intent"]), [a], 150)
        b4 = ask(model, JUDGE.format(intent=p["intent"], extra=f"Expected afterwards: {' '.join(e['text'].split())}\n"), [a, b])
        with open(out, "a") as f: f.write(json.dumps({"id": p["id"], "model": model, "B2": {**b2, "worked": worked(b2["text"])}, "expect": e, "B4": {**b4, "worked": worked(b4["text"])}}, ensure_ascii=False) + "\n")


def rates(rows):
    """rows: [(truly failed, flagged)]"""
    tp, fn = sum(t and f for t, f in rows), sum(t and not f for t, f in rows); fp, tn = sum(f and not t for t, f in rows), sum(not t and not f for t, f in rows); q = lambda a, b: round(a / b, 3) if b else None
    return {"tp": tp, "fn": fn, "fp": fp, "tn": tn, "precision": q(tp, tp + fp), "recall": q(tp, tp + fn), "fpr": q(fp, fp + tn), "fnr": q(fn, tp + fn), "accuracy": q(tp + tn, len(rows))}


def interval(items, f, n=4000, seed=53):
    """95% interval of f(items), drawing whole runs. items: [(run, x)]"""
    G = {}; [G.setdefault(r, []).append(x) for r, x in items]; K = sorted(G); rnd = random.Random(seed)
    v = sorted(x for x in (f([y for k in rnd.choices(K, k=len(K)) for y in G[k]]) for _ in range(n)) if x is not None)
    return [round(v[int(.025 * len(v))], 3), round(v[int(.975 * len(v)) - 1], 3)] if v else None


def score(P, L, A):
    nat = [p for p in P if p["set"] == "natural"]; clear = [p for p in nat if L[p["id"]]["label"] != "unclear"]; bad = lambda p: L[p["id"]]["label"] in ("none", "wrong")
    missed = [p for p in clear if L[p["id"]]["label"] == "wrong" and not p["b1_same"]]; share = lambda v: sum(v) / len(v) if v else None
    out = {"natural": len(nat), "clear": len(clear), "labels": {k: sum(L[p["id"]]["label"] == k for p in nat) for k in ("ok", "none", "wrong", "unclear")}, "vain": sum(bool(L[p["id"]].get("vain")) for p in nat),
           "failed_share": [round(share([bad(p) for p in clear]), 3), interval([(p["run"], bad(p)) for p in clear], share)],
           "wrong_missed_by_B1": {"n": len(missed), "share": round(len(missed) / len(clear), 3), "interval": interval([(p["run"], p in missed) for p in clear], share), "runs": len({p["run"] for p in missed})}, "checks": {}}
    known = [p for p in P if p["set"] == "known"]; checks = {"B0": {p["id"]: False for p in P}, "B1": {p["id"]: p["b1_same"] for p in P}}; cost = {}
    for rows in A:
        m = rows[0]["model"].split("/")[-1]
        for b in ("B2", "B4"):
            checks[f"{b} {m}"] = {r["id"]: r[b]["worked"] is False for r in rows}; parts = [[r[b]] + ([r["expect"]] if b == "B4" else []) for r in rows]
            cost[f"{b} {m}"] = {"s_median": sorted(sum(x["s"] for x in y) for y in parts)[len(parts) // 2], "tokens_mean": round(sum(x["in"] + x["out"] for y in parts for x in y) / len(parts)), "unreadable": sum(r[b]["worked"] is None for r in rows)}
    for name, F in checks.items():
        use = [p for p in clear if p["id"] in F]; r = rates([(bad(p), F[p["id"]]) for p in use])
        r["fpr_interval"] = interval([(p["run"], F[p["id"]]) for p in use if not bad(p)], share); r["recall_interval"] = interval([(p["run"], F[p["id"]]) for p in use if bad(p)], share)
        r["wrong_missed_by_B1_found"] = [sum(F.get(p["id"], False) for p in missed), len(missed)]; r["known_found"] = [sum(F.get(p["id"], False) for p in known), len(known)]; out["checks"][name] = {**r, **cost.get(name, {})}
    return out


if __name__ == "__main__":
    cmd, *a = sys.argv[1:]; rd = lambda f: [json.loads(x) for x in Path(f).read_text().splitlines()]
    if cmd == "pick": P = pick(); Path(a[0]).parent.mkdir(parents=True, exist_ok=True); Path(a[0]).write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in P)); print(len(P), "pairs")
    elif cmd == "sheets": sheets([p for p in rd(a[0]) if p["set"] == "natural"], a[1])
    elif cmd == "check": check(rd(a[0]), a[1], a[2])
    elif cmd == "score": print(json.dumps(score(rd(a[0]), json.loads(Path(a[1]).read_text()), [rd(f) for f in a[2:]]), indent=1))
