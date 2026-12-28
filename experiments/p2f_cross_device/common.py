"""Shared P2-F helpers: device id, output dirs, preflight (one LLM loaded, normal pressure, power)."""
from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from adaptive_memory.config import load_config  # noqa: E402
from adaptive_memory.llm.client import LMStudioClient  # noqa: E402
from adaptive_memory.runtime import monitor as mon  # noqa: E402

DEVICE_DIRS = {"macbook_air_m5": "macbook", "mac_mini": "macmini"}


def load_script(name: str):
    """Import scripts/<name>.py (the existing P0/P2 benchmark implementations) without copying them."""
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def out_dir(device: str, exp: str) -> Path:
    d = ROOT / "results" / "p2f" / DEVICE_DIRS[device] / exp
    d.mkdir(parents=True, exist_ok=True)
    return d


def client(cfg=None) -> LMStudioClient:
    cfg = cfg or load_config("runtime.yaml")
    return LMStudioClient(cfg["server"]["base_url"], cfg["server"]["rest_base_url"], cfg["server"]["timeout_s"])


def preflight(device: str, exp: str, expect_model: str) -> dict:
    """Refuse to start unless exactly one generation model (expect_model) is loaded, memory pressure is normal
    and power is adequate. The result is written to <out>/preflight_<time>.json whether it passes or not."""
    c = client()
    loaded = [m for m in c.model_details() if m.get("state") == "loaded"]
    llms = [m["id"] for m in loaded if m.get("type") in ("llm", "vlm")]
    pf = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "device": device, "exp": exp, "loaded_llms": llms,
          "loaded_context": {m["id"]: m.get("loaded_context_length") for m in loaded},
          "pressure_level": mon.pressure_level(), "swap_mb": mon.swap_used_mb(), "power": mon.power_state(),
          "adapter_watts": mon.adapter_watts(), "power_guard": mon.power_guard()}
    pf["ok_one_llm"] = llms == [expect_model]
    pf["ok_pressure"] = pf["pressure_level"] <= 1
    pf["ok_power"] = pf["power_guard"] is None
    pf["ok"] = pf["ok_one_llm"] and pf["ok_pressure"] and pf["ok_power"]
    (out_dir(device, exp) / f"preflight_{time.strftime('%Y%m%dT%H%M%S')}.json").write_text(json.dumps(pf, indent=1))
    c.close()
    return pf
