"""Record actual model artifacts, quantization, runtime and context configuration (read-only)."""
from __future__ import annotations

import hashlib
import json
import platform
import re
import subprocess
from pathlib import Path

LMS = Path.home() / ".lmstudio" / "bin" / "lms"
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def _run(cmd: list[str]) -> str:
    try:
        return _ANSI.sub("", subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"unavailable: {e!r}"


def _sha256_small(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() and path.stat().st_size < 50_000_000 else None


def model_dir_summary(model_dir: Path) -> dict:
    """Describe files without modifying or fully hashing multi-GB weights."""
    model_dir = model_dir.expanduser()
    if not model_dir.exists():
        return {"path": str(model_dir), "exists": False}
    files = {p.name: p.stat().st_size for p in sorted(model_dir.iterdir()) if p.is_file()}
    out = {"path": str(model_dir), "exists": True, "files_bytes": files,
           "weights_total_bytes": sum(v for k, v in files.items() if k.endswith((".safetensors", ".gguf"))),
           "sha256": {k: _sha256_small(model_dir / k) for k in ("config.json", "tokenizer.json", "chat_template.jinja")
                      if (model_dir / k).exists()}}
    cfg = model_dir / "config.json"
    if cfg.exists():
        c = json.loads(cfg.read_text())
        q = c.get("quantization") or c.get("quantization_config") or {}
        overrides = {k: v for k, v in q.items() if isinstance(v, dict)}
        bits_override = sorted({v.get("bits") for v in overrides.values()})
        tc = c.get("text_config", c)
        out["config"] = {
            "architectures": c.get("architectures"), "model_type": c.get("model_type"),
            "quantization_default": {k: v for k, v in q.items() if not isinstance(v, dict)},
            "quantization_n_layer_overrides": len(overrides), "quantization_override_bits": bits_override,
            "quantization_override_example_keys": list(overrides)[:3],
            **{k: tc.get(k) for k in ("num_hidden_layers", "hidden_size", "num_attention_heads", "num_key_value_heads",
                                      "head_dim", "sliding_window", "max_position_embeddings", "vocab_size") if k in tc},
        }
    return out


def record_environment(client, model_dirs: dict[str, str]) -> dict:
    return {
        "host": {"platform": platform.platform(), "machine": platform.machine(),
                 "cpu": _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip(),
                 "mem_bytes": int(_run(["sysctl", "-n", "hw.memsize"]).strip() or 0),
                 "perf_cores": _run(["sysctl", "-n", "hw.perflevel0.physicalcpu"]).strip(),
                 "eff_cores": _run(["sysctl", "-n", "hw.perflevel1.physicalcpu"]).strip(),
                 "macos": _run(["sw_vers"]).strip(), "python": platform.python_version()},
        "lmstudio": {"lms_version": _run([str(LMS), "version"]).strip()[-200:],
                     "lms_ps": _run([str(LMS), "ps"]), "lms_runtime_ls": _run([str(LMS), "runtime", "ls"])},
        "openai_models": client.list_models(),
        "rest_model_details": client.model_details(),
        "artifacts": {k: model_dir_summary(Path(v)) for k, v in model_dirs.items()},
    }
