"""The official MyPCBench setup must never pass a real provider key to the VM, agent or judge."""
import os
import subprocess
from pathlib import Path

D = Path(__file__).resolve().parents[2] / "research/computer-use-agent-learning/official"


def test_env_drops_real_keys_and_stays_local():
    env = dict(os.environ, OPENAI_API_KEY="real", GEMINI_API_KEY="real", GOOGLE_API_KEY="real",
               ANTHROPIC_API_KEY="real", OPENAI_BASE_URL="https://api.openai.com/v1")
    out = subprocess.run(["bash", "-c", f"source '{D}/env.sh'; env"], env=env, text=True,
                         capture_output=True, check=True).stdout
    assert "real" not in [line.split("=", 1)[-1] for line in out.splitlines()]
    assert "OPENAI_BASE_URL=http://127.0.0.1:" in out


def test_boot_script_is_valid_and_loopback_only():
    subprocess.run(["bash", "-n", str(D / "boot.sh")], check=True)
    text = (D / "boot.sh").read_text()
    assert "hostfwd=tcp::" not in text and "-vnc" not in text


def test_alias_changes_only_wrong_action_names():
    import importlib.util
    spec = importlib.util.spec_from_file_location("alias_run", D / "alias_run.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    call = "Click it\n<parameter=action>\n%s\n</parameter>\n<parameter=text>\nclick\n</parameter>"
    assert m.fix(call % "click") == call % "left_click"
    for ok in ("left_click", "type", "terminate", "right_click"):
        assert m.fix(call % ok) == call % ok
    assert m.count == [5, 1]


def test_json_calls_become_official_xml():
    import importlib.util
    spec = importlib.util.spec_from_file_location("alias_run2", D / "alias_run.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    raw = 'Press\n<tool_call>\n{"name": "computer_use", "arguments": {"action": "key", "keys": ["enter"]}}\n</tool_call>'
    xml = m.to_xml(raw)
    assert "<function=computer_use>" in xml and '<parameter=keys>\n["enter"]\n</parameter>' in xml
    assert m.to_xml(xml) == xml                                  # official calls pass through
    broken = '<tool_call>\n{"name": "computer_use", "arguments": \n}</tool_call>'
    assert m.to_xml(broken) == broken                            # never repaired silently
    prompt = "a\n<tool_call>\n<function=example_function_name>\nx\n</function>\n</tool_call>\n\nb"
    assert '"arguments"' in m.to_json_prompt(prompt) and m.to_json_prompt("plain") == "plain"
