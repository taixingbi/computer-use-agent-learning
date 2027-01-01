"""D46: would the model send the scroll it announces if the prompt asked for it in another way? Replays recorded D45 states, no VM.
The official agent builds the request and the official parser reads the reply; only the lines in EDITS differ between A, B and C.
usage: HARNESS=agent-harness dir, as run.sh:  format_replay.py RUNS_DIR OUT.jsonl PASSES STOP_HHMM   replay (RUNS_DIR/TASK/traj.jsonl with screenshots)
       format_replay.py --count OUT.jsonl              table and decision
       format_replay.py --parser TRAJ.jsonl...         do scroll calls in recorded replies reach the runner's action list?"""
import json, os, re, subprocess, sys, time
from pathlib import Path
from mismatch import check

# control runs of D45, steps >= 9 (the screen before step 1 was not saved; from step 9 on it is folded away, so the request is exact)
STATES = [("long_horizon-f006", 9), ("preference_inference-f023", 9), ("aggregation-f004", 17), ("hard_app-f007", 15), ("long_horizon-f006", 15),
          ("preference_inference-f023", 15), ("aggregation-f004", 21), ("hard_app-f007", 24), ("long_horizon-f006", 23), ("preference_inference-f023", 22)]
ONE = "2) A single <tool_call>...</tool_call> block.\n"
ORDER = "- Output exactly in the order: Action, <tool_call>.\n"
EDITS = {"A": [],
         "B": [(ONE, "2) One <tool_call>...</tool_call> block. To scroll, you may send two blocks in the same response: first mouse_move, then scroll.\n"),
               (ORDER, "- Output exactly in the order: Action, <tool_call> (or two <tool_call> blocks when scrolling).\n")],
         "C": [(ORDER, ORDER + "- To scroll, send action=scroll with pixels directly. Do not send a mouse_move before it.\n")]}


def edit(text, arm):
    for old, new in EDITS.get(arm, []):
        assert text.count(old) == 1; text = text.replace(old, new)
    return text


def classify(reply, code, finish="stop"):
    """One label per reply. 'scroll': a scroll with an amount other than 0 is in the list the runner would execute."""
    calls = re.findall(r"<tool_call>(.*?)</tool_call>", reply, re.S); sent = re.findall(r"<parameter=action>\s*(\w+)", reply)
    written = [c for c in calls if re.search(r"<function=computer_use>.*<parameter=action>\s*h?scroll\s*</parameter>.*</function>", c, re.S)]
    amount = [float(m[1]) for c in written if (m := re.search(r"<parameter=pixels>\s*(-?\d+(?:\.\d+)?)\s*</parameter>", c))]
    valid = [a for a in amount if int(a)]; ran = [int(x) for c in code for x in re.findall(r"^pyautogui\.scroll\((-?\d+)\)$", c) if int(x)]
    head = " ".join(reply.split("<tool_call>")[0].lower().split()); up, down = (bool(re.search(rf"scroll\w*\b.*\b{w}", head)) for w in ("up", "down"))
    if finish == "length": label = "cut_off"
    elif ran: label = "scroll"
    elif valid: label = "dropped_by_parser"
    elif written or "scroll" in " ".join(sent): label = "invalid_scroll"
    elif sent and set(sent) == {"mouse_move"}: label = "mouse_move_only"
    elif not code: label = "invalid"
    else: label = "other_action"
    return {"label": label, "sent": sent, "announced_scroll": any(k == "scroll" for k, _, _ in check(reply)), "scroll_written": len(written), "scroll_valid": len(valid),
            "scroll_parsed": len(ran), "amounts": ran, "coordinate_in_scroll": any("<parameter=coordinate>" in c for c in written),
            "direction_ok": (ran[0] > 0) == up if ran and up != down else None}


def decide(rows):
    """Rule fixed in docs/D46_PROTOCOL.md before any reply was seen."""
    n = {}
    for r in rows: n.setdefault((r["arm"], r["pass"]), []).append(r["label"])
    full = [p for p in {r["pass"] for r in rows} if all(len(n.get((a, p), [])) == len(STATES) for a in "ABC")]
    if not full: return "INCONCLUSIVE"
    got = lambda a, p: n[a, p].count("scroll")
    if sum(r["label"] == "dropped_by_parser" for r in rows) >= 3: return "PARSER ISSUE"
    if any(got("A", p) > 3 for p in full): return "INCONCLUSIVE"
    gain = {a: min(got(a, p) - got("A", p) for p in full) for a in "BC"}; level = {a: min(got(a, p) for p in full) for a in "BC"}
    good = [a for a in "BC" if gain[a] >= 5 and level[a] >= 7]
    if good: return "FIX CANDIDATE: " + ", ".join(good)
    return "NO-GO" if max(gain.values()) < 3 else "INCONCLUSIVE"


def safe():
    sh = lambda *c: subprocess.run(c, capture_output=True, text=True).stdout.split()[-1]
    h, m = int(sh("notifyutil", "-g", "com.apple.system.thermalpressurelevel")), int(sh("sysctl", "-n", "kern.memorystatus_vm_pressure_level"))
    return h < 3 and m < 4, h, m


def replay(runs, out, passes, stop, arms="ABC", history=lambda reply, arm: reply):
    """history: what an earlier reply looks like in the request (D47)."""
    from alias_run import log_usage, pin_date
    sys.path.insert(0, os.environ["HARNESS"]); usage = log_usage(None); pin_date("2026-12-31")
    from agents import qwen_cua as q
    agent = q.QwenOSWorldAgent(model="qwen/qwen3.5-9b", enable_bash=True, env=object()); I = agent._inner; inner = I.call_llm; arm = "A"
    def call(payload, model):
        part = payload["messages"][0]["content"][0]; part["text"] = edit(part["text"], arm)
        reply = inner(payload, model); thought.append(I._last_reasoning); return reply
    I.call_llm = call; out = Path(out).resolve(); os.chdir(out.parent)
    have = {(r["pass"], r["task"], r["step"], r["arm"]) for r in map(json.loads, out.read_text().splitlines())} if out.exists() else set()     # resume
    for p in range(1, passes + 1):
        for task, step in STATES:
            d = Path(runs, task); R = {}
            for r in map(json.loads, (d / "traj.jsonl").read_text().splitlines()): R[r["step_num"]] = r       # several actions in one step: the last screenshot counts
            old = json.loads(Path(runs, f"{task}.usage").read_text().splitlines()[step - 1])
            for arm in arms:
                if (p, task, step, arm) in have: continue
                ok, h, m = safe()
                if not ok or time.strftime("%H%M") >= stop: print("STOP", "heat", h, "mem", m, time.strftime("%T"), flush=True); return
                I.reset(); thought = []; shot = lambda k: (d / R[k]["screenshot_file"]).read_bytes()
                for k in range(1, step):                                                                    # the state before this step
                    I.screenshots.append(q_image(q, shot(k - 1) if k > 1 else shot(1), I)); I._update_folding_state(len(I.screenshots))
                    I.responses.append(history(R[k]["response"], arm)); I.actions.append(I.parse_response(R[k]["response"], 1280, 800, 1280, 800)[0]); I.reasonings.append("")
                reply, code = I.predict(json.loads((d / "rubric_bundle.json").read_text())["task"]["instruction"], {"screenshot": shot(step - 1)}); u = usage[-1]
                assert I.folded_prefix_k >= 1      # the unsaved first screen was not in the request
                row = {"pass": p, "task": task, "step": step, "arm": arm, **classify(reply, code, u["finish"]), "code": code, "reply": reply, "reasoning": thought[0], "usage": u,
                       "recorded_prompt_tokens": old["prompt_tokens"], "same_as_recorded": reply == R[step]["response"], "heat": h, "mem": m}
                with open(out, "a") as f: f.write(json.dumps(row, ensure_ascii=False) + "\n")
                print(time.strftime("%T"), p, task, step, arm, row["label"], row["sent"], row["amounts"], u["s"], "s prompt", u["prompt_tokens"], old["prompt_tokens"], row["same_as_recorded"] if arm == arms[0] else "", flush=True)
    print("DONE", flush=True)


def q_image(q, png, agent):
    import importlib
    return importlib.import_module(q.Qwen35VLAgent.__module__).process_image(png, min_pixels=agent.min_pixels, max_pixels=agent.max_pixels)


def parser_check(files):
    """Every recorded reply: scroll calls written against scrolls in the runner's log (one log row per executed action)."""
    n = {"replies": 0, "replies_with_scroll": 0, "scroll_calls": 0, "scrolls_executed": 0}
    for f in files:
        S = {}
        for r in map(json.loads, Path(f).read_text().splitlines()): S.setdefault(r["step_num"], []).append(r)
        for rows in S.values():
            c = classify(rows[0]["response"], [r["action"] for r in rows]); n["replies"] += 1
            n["replies_with_scroll"] += c["scroll_written"] > 0; n["scroll_calls"] += c["scroll_written"]; n["scrolls_executed"] += c["scroll_parsed"]
    return n


def table(rows, arms="ABC"):
    L = ("scroll", "mouse_move_only", "other_action", "invalid_scroll", "dropped_by_parser", "invalid", "cut_off"); out = []
    for p in sorted({r["pass"] for r in rows}):
        for a in arms:
            x = [r for r in rows if r["pass"] == p and r["arm"] == a]
            out.append({"pass": p, "arm": a, "n": len(x), **{k: sum(r["label"] == k for r in x) for k in L}, "announced": sum(r["announced_scroll"] for r in x),
                        "valid_scroll_calls": sum(r["scroll_valid"] for r in x), "parsed": sum(r["scroll_parsed"] for r in x), "wrong_direction": sum(r["direction_ok"] is False for r in x),
                        "amounts": [v for r in x for v in r["amounts"]], "same_as_recorded": sum(r["same_as_recorded"] for r in x)})
    return out


if __name__ == "__main__":
    if sys.argv[1] == "--parser": print(json.dumps(parser_check(sys.argv[2:])))
    elif sys.argv[1] == "--count":
        rows = [json.loads(x) for x in Path(sys.argv[2]).read_text().splitlines()]
        for t in table(rows): print(json.dumps(t))
        print(decide(rows))
    else: replay(sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4])
