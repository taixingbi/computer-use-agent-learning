from pathlib import Path

import pytest

from adaptive_memory.runtime.prompts import PromptBuilder, synthetic_text

TOK = Path("~/.lmstudio/models/lmstudio-community/gemma-4-E4B-it-MLX-4bit").expanduser()


def test_synthetic_text_deterministic():
    assert synthetic_text(5, 1) == synthetic_text(5, 1) != synthetic_text(5, 2)


@pytest.mark.skipif(not (TOK / "tokenizer.json").exists(), reason="Gemma tokenizer not present")
@pytest.mark.parametrize("target", [512, 2048, 16384])
def test_prompt_builder_exact_length(target):
    pb = PromptBuilder(TOK, 9)
    text, pred = pb.build(target, seed=3, nonce="abc")
    assert pred == target
