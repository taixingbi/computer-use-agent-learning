"""Official runner with small adaptations.
1. Action names a model uses by mistake are mapped to the official ones.
2. Typing returns at once. The official agent pastes through xclip, which keeps the control API's output
   pipe open, so every typed text blocks for 120 s although it arrives. Same text, same key press.

3. Only with TOOLFMT=json: tool calls are written as JSON, the format Qwen3-VL was trained on, and translated
   to the official XML before the official parser reads them. With XML, Qwen3-VL-8B leaves out `text` and `keys`.
4. D45, only with the variable set: TERMFIX=1 pastes with Ctrl+Shift+V when a terminal has the focus (the official
   Ctrl+V does nothing there); FEEDBACK=0|1 logs steps without effect, 1 also tells the model (feedback.py);
   CONTEXT=original|example|clean logs every request; example adds a prompt text, clean also leaves failed steps out (D50, clean_history.py);
   PIN_DATE=YYYY-MM-DD keeps the date in the prompt equal to the date in the VM.
TOOLFMT=official switches 1 and 3 off: the model's replies reach the official parser unchanged, only typing is detached.

Without 1 the official parser drops e.g. `click` without telling the model, which then repeats it.
Runs made this way are NOT the official agent configuration and are reported separately. The number of
rewritten replies is printed at the end. usage: same arguments as run_mypcbench.py; HARNESS=agent-harness dir
"""
import atexit, json, os, re, sys

ALIAS = {"click": "left_click", "press": "key", "hotkey": "key", "type_text": "type", "drag": "left_click_drag",
         "move": "mouse_move", "done": "terminate", "finish": "terminate"}
count = [0, 0]


DETACH = "import os; _n = os.open(os.devnull, os.O_WRONLY); os.dup2(_n, 1); os.dup2(_n, 2)\n"


TERMINAL = """
def _terminal():
    try:
        from Xlib import display, X
        d = display.Display(); w = d.screen().root.get_full_property(d.intern_atom('_NET_ACTIVE_WINDOW'), X.AnyPropertyType).value[0]
        return 'terminal' in ' '.join(d.create_resource_object('window', w).get_wm_class() or ()).lower()
    except Exception: return False
"""


def paste_in_terminal(code):
    """The official paste command, with Shift added if a terminal window has the focus."""
    new = code.replace("pyautogui.hotkey('ctrl', 'v')", "pyautogui.hotkey(*(('ctrl', 'shift', 'v') if _terminal() else ('ctrl', 'v')))")
    assert new != code
    return TERMINAL + new


def pin_date(day):
    """The prompt takes the date from this computer; the VM stays at the day of its snapshot."""
    import datetime as m
    y = [int(x) for x in day.split("-")]
    class Pinned(m.datetime):
        @classmethod
        def today(cls): return cls(*y)
    m.datetime = Pinned


def fix(text):
    def sub(m): return m.group(1) + ALIAS.get(m.group(2), m.group(2)) + m.group(3)
    new = re.sub(r"(<parameter=action>\s*)(\w+)(\s*</parameter>)", sub, text or "")
    count[0] += 1; count[1] += new != (text or "")
    return new


JSON_CALL = """<tool_call>
{"name": "computer_use", "arguments": {"action": "example_action", "example_parameter": "value"}}
</tool_call>

"""
JSON_BASH = """<tool_call>
{"name": "bash", "arguments": {"command": "your shell command here"}}
</tool_call>"""


def to_json_prompt(text):
    """The official system prompt with its XML examples replaced by JSON ones; nothing else changes."""
    text = re.sub(r"<tool_call>\n<function=example_function_name>.*?</tool_call>\n\n", lambda m: JSON_CALL, text, flags=re.S)
    text = re.sub(r"<tool_call>\n<function=bash>.*?</tool_call>", lambda m: JSON_BASH, text, flags=re.S)
    text = text.replace("Invoke it via the same XML format", "Invoke it via the same JSON format")
    return text.replace("an inner <function=...></function> block must be nested within <tool_call></tool_call> XML tags",
                        "a JSON object with name and arguments must be nested within <tool_call></tool_call> XML tags")


def to_xml(text):
    """JSON tool calls to the official XML. A call that is not valid JSON stays as it is."""
    def sub(m):
        try:
            c = json.loads(m.group(1)); name, args = c["name"], c["arguments"]
            pars = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v)}\n</parameter>\n" for k, v in args.items())
        except (ValueError, KeyError, TypeError, AttributeError): return m.group(0)
        return f"<tool_call>\n<function={name}>\n{pars}</function>\n</tool_call>"
    return re.sub(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", sub, text or "", flags=re.S)


def use_json(agent_class):
    inner, said = agent_class.call_llm, {}
    def call(self, payload, model):
        for m in payload["messages"]:
            for part in m["content"] if isinstance(m["content"], list) else []:
                if m["role"] == "system" and part["type"] == "text": part["text"] = to_json_prompt(part["text"])
                if m["role"] == "assistant" and part["type"] == "text": part["text"] = said.get(part["text"], part["text"])
            if m["role"] == "assistant" and isinstance(m["content"], str): m["content"] = said.get(m["content"], m["content"])
        raw = inner(self, payload, model); new = fix(to_xml(raw)); said[new] = raw
        return new
    agent_class.call_llm = call


def log_usage(path):
    """Record tokens and time of every model call; appends to a file if a path is given. Changes nothing in the call."""
    import time
    from openai.resources.chat.completions import Completions
    rows, inner = [], Completions.create
    def create(self, *a, **k):
        t = time.time(); r = inner(self, *a, **k); u = getattr(r, "usage", None)
        d = getattr(u, "completion_tokens_details", None)
        rows.append({"prompt_tokens": getattr(u, "prompt_tokens", None), "completion_tokens": getattr(u, "completion_tokens", None),
                     "reasoning_tokens": getattr(d, "reasoning_tokens", None), "finish": r.choices[0].finish_reason, "s": round(time.time() - t, 1)})
        if path:
            with open(path, "a") as f: f.write(json.dumps(rows[-1]) + "\n")
        return r
    Completions.create = create
    return rows


if __name__ == "__main__":
    sys.path.insert(0, os.environ["HARNESS"])
    if os.environ.get("USAGE"): log_usage(os.environ["USAGE"])
    if os.environ.get("PIN_DATE"): pin_date(os.environ["PIN_DATE"])
    from agents import qwen_cua
    inner = qwen_cua._Qwen35VLPatched.call_llm
    if os.environ.get("TOOLFMT") not in ("json", "official"):   # JSON mode applies fix() itself; official: replies untouched
        qwen_cua._Qwen35VLPatched.call_llm = lambda self, payload, model: fix(inner(self, payload, model))
    A = qwen_cua.Qwen35VLAgent
    if os.environ.get("TOOLFMT") == "json": use_json(A)
    paste = A._build_clipboard_paste_command
    term = paste_in_terminal if os.environ.get("TERMFIX") == "1" else (lambda code: code)
    A._build_clipboard_paste_command = staticmethod(lambda text: DETACH + term(paste(text)))
    if os.environ.get("CONTEXT"):        # D50: original | example | clean; before feedback, which looks at the full record
        import clean_history
        clean_history.install(qwen_cua._Qwen35VLPatched, os.environ["USAGE"].replace(".usage", ".context"), os.environ["CONTEXT"])
    if os.environ.get("FEEDBACK"):
        import feedback
        feedback.install(qwen_cua._Qwen35VLPatched, os.environ["USAGE"].replace(".usage", ".effect"), os.environ["FEEDBACK"] == "1")
    atexit.register(lambda: print(f"ALIAS: {count[1]} of {count[0]} replies rewritten"))
    import run_mypcbench
    run_mypcbench.main()
