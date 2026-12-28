from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def load_config(name: str) -> dict[str, Any]:
    path = Path(name)
    if not path.is_absolute() and not path.exists():
        path = REPO_ROOT / "configs" / name
    with open(path) as f:
        return yaml.safe_load(f)
