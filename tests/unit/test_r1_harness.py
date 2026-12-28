"""Paper B R1 harness: development checks of the scripted (non-LLM) path. These are not the R1 validation smokes."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "experiments", "r1"))

from driver import episode  # noqa: E402
from r1_run import expected_label, kill, manipulated  # noqa: E402
from tasks import make_task  # noqa: E402


def test_namespaces_refuse_reserved_seeds():
    make_task("kv", 1000)
    for seed in (2000, 3000, 4000, 999):
        with pytest.raises(ValueError):
            make_task("kv", seed)


def test_tasks_are_stable():
    assert make_task("outbox", 1001) == make_task("outbox", 1001)


@pytest.mark.parametrize("strategy", ["B0", "B3", "B4", "B5"])
def test_failure_free_recovers(tmp_path, strategy):
    v = episode(make_task("kv", 1002), strategy, str(tmp_path / "r"))["verdict"]
    assert v["category"] == "recovered" and v["recheck_ok"]


def test_ack_loss_duplicates_without_keys_not_with(tmp_path):
    t = make_task("outbox", 1003)
    v4 = episode(t, "B4", str(tmp_path / "b4"), fault=kill("post_effect_pre_ack", 1))["verdict"]
    v5 = episode(t, "B5", str(tmp_path / "b5"), fault=kill("post_effect_pre_ack", 1))["verdict"]
    assert v4["duplicates"] == 1 and v4["overclaim"]
    assert v5["duplicates"] == 0 and v5["category"] == "recovered"


def test_label_rule_matches_oracle(tmp_path):
    t = make_task("file", 1004)
    for s in ("B0", "B3"):
        v = episode(t, s, str(tmp_path / s), fault=kill("post_durable", 1))["verdict"]
        lab = expected_label(t, s, "post_durable", 1)
        assert (v["category"], v["duplicates"]) == (lab["category"], lab["duplicates"])


def test_constructed_duplicate_and_omission(tmp_path):
    t = make_task("outbox", 1005)
    lab, v = manipulated(t, "dup_and_omit", str(tmp_path / "m"))
    assert (v["duplicates"], v["omissions"], v["category"]) == (1, 1, "completed_with_duplicate")
