"""Official runner with one adaptation: action names a model uses by mistake are mapped to the official ones.

Without it the official parser drops e.g. `click` without telling the model, which then repeats it.
Runs made this way are NOT the official agent configuration and are reported separately. The number of
rewritten replies is printed at the end. usage: same arguments as run_mypcbench.py; HARNESS=agent-harness dir
"""
import atexit, os, re, sys

ALIAS = {"click": "left_click", "press": "key", "hotkey": "key", "type_text": "type", "drag": "left_click_drag",
         "move": "mouse_move", "done": "terminate", "finish": "terminate"}
count = [0, 0]


def fix(text):
    def sub(m): return m.group(1) + ALIAS.get(m.group(2), m.group(2)) + m.group(3)
    new = re.sub(r"(<parameter=action>\s*)(\w+)(\s*</parameter>)", sub, text or "")
    count[0] += 1; count[1] += new != (text or "")
    return new


if __name__ == "__main__":
    sys.path.insert(0, os.environ["HARNESS"])
    from agents import qwen_cua
    inner = qwen_cua._Qwen35VLPatched.call_llm
    qwen_cua._Qwen35VLPatched.call_llm = lambda self, payload, model: fix(inner(self, payload, model))
    atexit.register(lambda: print(f"ALIAS: {count[1]} of {count[0]} replies rewritten"))
    import run_mypcbench
    run_mypcbench.main()
