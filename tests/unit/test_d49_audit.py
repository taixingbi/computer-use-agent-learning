import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/computer-use-agent-learning/official"))
from audit import faults, norm


def call(**p): return "<tool_call>\n<function=computer_use>\n" + "".join(f"<parameter={k}>\n{v}\n</parameter>\n" for k, v in p.items()) + "</function>\n</tool_call>"


def test_kinds():
    assert faults("Action: Scroll down.\n" + call(action="mouse_move", coordinate="[1, 2]")) == ["scroll_not_sent"]
    assert faults("Action: Drag it.\n" + call(action="mouse_move", coordinate="[1, 2]")) == ["drag_or_multiclick_not_sent"]
    assert faults("Action: Type.\n" + call(action="type")) == ["type_without_text"] and faults("Action: Press.\n" + call(action="key")) == ["key_without_keys"]
    assert faults("x" + call(action="click", coordinate="[1, 2]")) == ["unknown_action"] and faults("only words") == ["no_valid_call"]
    ok = "Action: Click.\n" + call(action="left_click", coordinate="[1, 2]")
    assert faults(ok) == [] and faults(ok, norm(ok)) == ["same_call_again"]
    assert faults("x" + call(action="terminate", status="success")) == ["ended_with_success"]
    assert faults("x<tool_call>\n<function=bash>\n<parameter=command>ls</parameter>\n</function>\n</tool_call>") == []
