"""D45: tell the model when its last action did not do what it announced, or changed nothing on the screen.
Both arms log the same checks; only FEEDBACK=1 shows them to the model, as one line next to the new screenshot.
usage: feedback.py RUNS_DIR...   counts steps without effect from the logs (RUNS_DIR/TASK.effect). No model, no judge."""
import io, json, re, subprocess, sys, tempfile
from pathlib import Path
from mismatch import check

TOP, TOL, CARET = 32, 24, (12, 24)   # clock bar in pixels; colour tolerance; largest area still taken for a blinking text cursor


def changed_box(a, b):
    """Bounding box of what differs between two screenshots (PNG bytes) below the clock bar, or None."""
    from PIL import Image, ImageChops
    a, b = (Image.open(io.BytesIO(x)).convert("RGB") for x in (a, b))
    if a.size != b.size: return (0, 0, *b.size)
    w, h = a.size
    r, g, bl = ImageChops.difference(a, b).crop((0, TOP, w, h)).split()
    return ImageChops.lighter(ImageChops.lighter(r, g), bl).point(lambda v: 255 if v > TOL else 0).getbbox()


def same_screen(box): return box is None or (box[2] - box[0] <= CARET[0] and box[3] - box[1] <= CARET[1])


def assess(reply, before, after):
    """What the last reply announced and sent, and whether the screen changed. Waiting and shell commands need no visible effect."""
    sent = re.findall(r"<parameter=action>\s*(\w+)", reply); box = changed_box(before, after)
    exempt = "<function=bash>" in reply or (bool(sent) and set(sent) <= {"wait", "screenshot", "terminate", "answer"})
    missing = [k for k, _, ok in check(reply) if not ok]
    return {"sent": sent, "announced_not_sent": missing, "box": box, "same_screen": same_screen(box) and not exempt,
            "no_effect": bool(missing) or (same_screen(box) and not exempt)}


def line(a):
    """The one line shown to the model. Facts only, no advice."""
    out = []
    if a["announced_not_sent"]:
        k = " and a ".join(a["announced_not_sent"]); out.append(f"You announced a {k}, but the action you sent was {', '.join(a['sent']) or 'none'}. The {k} was not carried out.")
    if a["same_screen"]: out.append("The screen did not change after your last action.")
    return "Note: " + " ".join(out) if out else ""


def add_notes(messages, notes):
    """Put each note into the message that holds the screenshot after that step. notes: {step number: line}"""
    users = [m for m in messages if m["role"] == "user"]
    for step, text in notes.items():
        if text and step < len(users):          # users[0] is the first screen, users[n] the screen after step n
            c = users[step]["content"]; c.insert(len(c) - 1, {"type": "text", "text": "\n" + text})
    return messages


def without_pointer():
    """The screen as QEMU draws it. The agent's own screenshots contain the mouse pointer, so a click that did nothing would look like a change."""
    with tempfile.TemporaryDirectory() as d:
        f = Path(d, "s.png"); subprocess.run([Path(__file__).with_name("boot.sh"), "shot", f], check=True, capture_output=True, timeout=30)
        return f.read_bytes()


def install(inner_class, log, show, grab=without_pointer):
    """Wrap the agent: check every step, log it, and add the notes if show is true. The model still sees the agent's own screenshot."""
    predict, call = inner_class.predict, inner_class.call_llm

    def new_predict(self, instruction, obs):
        n = len(self.responses); screen = grab()
        if n == 0: self._notes, self._screen = {}, None
        elif self._screen:
            a = assess(self.responses[-1], self._screen, screen); self._notes[n] = line(a) if show else ""
            with open(log, "a") as f: f.write(json.dumps({"step": n, **a, "shown": self._notes[n]}) + "\n")
        self._screen = screen
        return predict(self, instruction, obs)

    def new_call(self, payload, model):
        add_notes(payload["messages"], self._notes)
        return call(self, payload, model)
    inner_class.predict, inner_class.call_llm = new_predict, new_call


def totals(path):
    R = [json.loads(x) for x in Path(path).read_text().splitlines()]
    return {"steps": len(R), "no_effect": sum(r["no_effect"] for r in R), "same_screen": sum(r["same_screen"] for r in R),
            "announced_not_sent": sum(bool(r["announced_not_sent"]) for r in R), "shown": sum(bool(r["shown"]) for r in R)}


if __name__ == "__main__":
    for d in sys.argv[1:]:
        S = {}
        for f in sorted(Path(d).glob("*.effect")):
            t = totals(f); print(Path(d).name, f.stem, json.dumps(t)); S = {k: S.get(k, 0) + v for k, v in t.items()}
        print(Path(d).name, "ALL", json.dumps(S))
