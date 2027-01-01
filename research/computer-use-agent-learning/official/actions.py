"""Do the official actions arrive in the VM? Scroll up and down, typing, key press, each built by the official parser. No model.
Opens the tax folder's text file in a terminal pager for scrolling keys and types into a new terminal line. usage: HARNESS=... TERMFIX=1 actions.py OUT_DIR"""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, os.environ["HARNESS"])
from agents import qwen_cua as q
from alias_run import DETACH, paste_in_terminal
from context_replay import call
from feedback import changed_box, same_screen

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); boot = Path(__file__).with_name("boot.sh")
A = q.QwenOSWorldAgent(model="x", enable_bash=True, env=object())._inner; paste = q.Qwen35VLAgent._build_clipboard_paste_command
q._Qwen35VLPatched._build_clipboard_paste_command = staticmethod(lambda t: DETACH + paste_in_terminal(paste(t)))
PRE = "import os; os.environ.update(DISPLAY=':0',XAUTHORITY='/run/user/1000/gdm/Xauthority'); import pyautogui,time; pyautogui.FAILSAFE=False; "


def run(code):
    d = json.dumps({"command": ["python3", "-c", PRE + "\n" + code], "shell": False}).encode()
    return json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:43000/execute", d, {"Content-Type": "application/json"}), timeout=110))


def ssh(c): return subprocess.run([boot, "ssh", c], capture_output=True, text=True, timeout=60).stdout.strip()


def shot(n): subprocess.run([boot, "shot", out / f"{n}.png"], check=True, capture_output=True); return (out / f"{n}.png").read_bytes()


def act(*calls):
    for c in A.parse_response("Action: x.\n" + "\n".join(calls), 1280, 800, 1280, 800)[1]: run(c)
    time.sleep(3)


ssh("rm -f /tmp/typed; DISPLAY=:0 XAUTHORITY=/run/user/1000/gdm/Xauthority DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus setsid gnome-terminal --maximize -- bash -c 'seq 1 400; exec bash' >/dev/null 2>&1 &"); time.sleep(12)
s = [shot("start")]; MID = call("mouse_move", "coordinate", "[500, 500]")
act(MID, call("scroll", "pixels", "5")); s.append(shot("up")); act(MID, call("scroll", "pixels", "-50")); s.append(shot("down"))
act(call("type", "text", "echo hello-$((40+2)) > /tmp/typed")); act(call("key", "keys", '["enter"]')); time.sleep(2)
R = {"scroll_up_moves": not same_screen(changed_box(s[0], s[1])), "scroll_down_returns": not same_screen(changed_box(s[1], s[2])), "back_at_the_end": same_screen(changed_box(s[0], s[2])), "typed_and_entered": ssh("cat /tmp/typed") == "hello-42"}
ssh("rm -f /tmp/typed; pkill -f gnome-terminal-server"); print(json.dumps(R)); sys.exit(not all(list(R.values())[:2] + [R["typed_and_entered"]]))
