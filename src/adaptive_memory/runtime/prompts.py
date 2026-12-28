"""Token-exact synthetic prompt construction.

The prompt is built with the model's own tokenizer (tokenizer.json, read-only from the
LM Studio model directory) so that the *server-reported* prompt_tokens equals the target.
The chat-template overhead is measured once against the server. Every benchmark request
still records the server's usage.prompt_tokens as the ground truth.
"""
from __future__ import annotations

import random
from pathlib import Path

from tokenizers import Tokenizer

_SUBJ = ["The courier", "A field engineer", "The archivist", "Our neighbour", "The night nurse",
         "A ferry captain", "The botanist", "The auditor", "A violin teacher", "The surveyor"]
_VERB = ["delivered", "catalogued", "repaired", "inspected", "photographed", "measured",
         "relabelled", "misplaced", "recovered", "described"]
_OBJ = ["seven crates of copper wire", "a faded nautical chart", "the east wing boiler",
        "forty jars of quince jam", "a broken weather vane", "the old signal lamp",
        "three ledgers of tide records", "a box of glass beads", "the greenhouse irrigation valve",
        "a set of brass compasses"]
_PLACE = ["at the northern depot", "near the harbour gate", "behind the municipal library",
          "in the orchard annex", "beside the tram terminus", "on the mezzanine floor",
          "inside the pump house", "at the cliff-top observatory"]
_TIME = ["on Tuesday morning", "after the storm", "before dawn", "during the spring audit",
         "late on Friday", "in the second week of March", "just after lunch", "at the end of the shift"]

INSTRUCTION = ("\n\nTask: Ignore the log above. Write a numbered list of invented city names, "
               "one per line, and keep going without stopping.")


def synthetic_text(n_sentences: int, seed: int) -> str:
    rng = random.Random(seed)
    out = []
    for i in range(n_sentences):
        out.append(f"Entry {i:05d}: {rng.choice(_SUBJ)} {rng.choice(_VERB)} {rng.choice(_OBJ)} "
                   f"{rng.choice(_PLACE)} {rng.choice(_TIME)}.")
    return " ".join(out)


class PromptBuilder:
    def __init__(self, tokenizer_dir: str | Path, template_overhead: int):
        self.tok = Tokenizer.from_file(str(Path(tokenizer_dir).expanduser() / "tokenizer.json"))
        self.overhead = template_overhead

    def n_tokens(self, text: str) -> int:
        return len(self.tok.encode(text, add_special_tokens=False).ids)

    def build(self, target_total_tokens: int, seed: int, nonce: str | None = None) -> tuple[str, int]:
        """Return (user_text, predicted_total_prompt_tokens)."""
        header = (f"[session {nonce}] " if nonce else "") + "Maintenance log:\n"
        budget = target_total_tokens - self.overhead - self.n_tokens(header) - self.n_tokens(INSTRUCTION)
        if budget <= 0:
            raise ValueError(f"target {target_total_tokens} too small for template + instruction")
        filler = synthetic_text(max(4, budget // 20 + 50), seed)
        ids = self.tok.encode(filler, add_special_tokens=False).ids
        n = min(budget, len(ids))
        text = ""
        for _ in range(8):  # decode/re-encode can shift boundaries; iterate to exact length
            body = self.tok.decode(ids[:n])
            text = header + body + INSTRUCTION
            got = self.n_tokens(text) + self.overhead
            if got == target_total_tokens:
                break
            n += target_total_tokens - got
        return text, self.n_tokens(text) + self.overhead
