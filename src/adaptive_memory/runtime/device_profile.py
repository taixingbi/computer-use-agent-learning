"""P2-F device discovery with redaction of private identifiers.

collect() runs read-only system commands (system_profiler, sw_vers, sysctl, vm_stat, memory_pressure, lms) and
returns a JSON-able profile. redact() removes serial numbers, hardware/platform UUIDs, provisioning UDIDs,
usernames and home paths before anything is written to the repository. Nothing here changes system state.
"""
from __future__ import annotations

import getpass
import json
import os
import re
import subprocess
from pathlib import Path

CMDS = {
    "hardware": ["system_profiler", "SPHardwareDataType"],
    "software": ["system_profiler", "SPSoftwareDataType"],
    "power": ["system_profiler", "SPPowerDataType"],
    "sw_vers": ["sw_vers"],
    "memsize": ["sysctl", "hw.memsize"],
    "ncpu": ["sysctl", "hw.ncpu"],
    "perflevels": ["sysctl", "hw.perflevel0.physicalcpu", "hw.perflevel1.physicalcpu"],
    "vm_stat": ["vm_stat"],
    "memory_pressure": ["memory_pressure"],
    "swap": ["sysctl", "vm.swapusage"],
    "gpu": ["system_profiler", "SPDisplaysDataType"],
}
SENSITIVE_KEYS = re.compile(r"(serial|uuid|udid|provisioning|user name|computer name|hardware uuid|"
                            r"platform uuid|activation lock)", re.I)


def run(cmd, timeout=60) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"UNAVAILABLE: {e!r}"


def redact(text: str, user: str | None = None, extra: tuple[str, ...] = ()) -> str:
    user = user or getpass.getuser()
    out = []
    for line in text.splitlines():
        key = line.split(":", 1)[0]
        if ":" in line and SENSITIVE_KEYS.search(key):
            out.append(f"{key}: [REDACTED]")
            continue
        out.append(line)
    t = "\n".join(out)
    t = re.sub(r"\b[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\b", "[UUID]", t, flags=re.I)
    t = t.replace(str(Path.home()), "~")
    for s in (user, *extra):
        if s:
            t = re.sub(rf"\b{re.escape(s)}\b", "[USER]", t)
    return t


def _field(text, name):
    m = re.search(rf"^\s*{re.escape(name)}:\s*(.+)$", text, re.M)
    return m.group(1).strip() if m else None


def lmstudio_info() -> dict:
    lms = str(Path.home() / ".lmstudio" / "bin" / "lms")
    ver = re.sub(r"\x1b\[[0-9;]*m", "", run([lms, "version"]))
    m = re.search(r"CLI commit:\s*(\S+)", ver)
    info = {"lms_cli_commit": m.group(1) if m else None, "loaded": run([lms, "ps"])[:2000]}
    rt = run([lms, "runtime", "ls"])
    info["runtimes"] = rt[:2000] if not rt.startswith("UNAVAILABLE") else "UNAVAILABLE"
    app = Path("/Applications/LM Studio.app/Contents/Info.plist")
    if app.exists():
        info["app_version"] = run(["defaults", "read", str(app.with_suffix("")), "CFBundleShortVersionString"]).strip()
    return info


MODEL_DIRS = {  # LM Studio model ids -> artifact locations relative to ~/.lmstudio
    "google/gemma-4-e4b": "models/lmstudio-community/gemma-4-E4B-it-MLX-4bit",
    "qwen/qwen3-vl-8b": "models/lmstudio-community/Qwen3-VL-8B-Instruct-MLX-4bit",
    "text-embedding-nomic-embed-text-v1.5": ".internal/bundled-models/nomic-ai/nomic-embed-text-v1.5-GGUF",
}


def artifact_hashes(root: Path | None = None, dirs: dict | None = None) -> dict:
    """sha256 of every file of each model artifact (read-only). Paths are relative, so devices compare directly."""
    import hashlib
    root = root or Path.home() / ".lmstudio"
    res = {}
    for mid, rel in (dirs or MODEL_DIRS).items():
        d = root / rel
        if not d.is_dir():
            res[mid] = {"dir": rel, "missing": True}
            continue
        files = {}
        for f in sorted(p for p in d.rglob("*") if p.is_file()):
            h = hashlib.sha256()
            with open(f, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 22), b""):
                    h.update(chunk)
            files[str(f.relative_to(d))] = {"bytes": f.stat().st_size, "sha256": h.hexdigest()}
        res[mid] = {"dir": rel, "files": files,
                    "total_bytes": sum(v["bytes"] for v in files.values())}
    return res


def collect(device_id: str) -> dict:
    raw = {k: run(v) for k, v in CMDS.items()}
    hw = raw["hardware"]
    prof = {
        "device_id": device_id,
        "chip": _field(hw, "Chip"),
        "model_name": _field(hw, "Model Name"),
        "model_identifier": _field(hw, "Model Identifier"),
        "cpu_cores": _field(hw, "Total Number of Cores"),
        "gpu_cores": _field(raw["gpu"], "Total Number of Cores"),
        "memory": _field(hw, "Memory"),
        "memsize_bytes": int(raw["memsize"].split(":")[1]) if ":" in raw["memsize"] else None,
        "ncpu": raw["ncpu"].strip(),
        "perflevels": raw["perflevels"].strip(),
        "macos": " ".join(_field(raw["sw_vers"], k) or "" for k in ("ProductName", "ProductVersion", "BuildVersion")),
        "power_source_now": (re.search(r"Now drawing from '([^']+)'", run(["pmset", "-g", "batt"])) or [None, None])[1],
        "adapter_watts": (lambda m: int(m.group(1)) if m else None)(
            re.search(r"Wattage = (\d+)W", run(["pmset", "-g", "ac"]))),
        "low_power_mode": run(["pmset", "-g"]).count("lowpowermode         1") > 0,
        "swap": raw["swap"].strip(),
        "memory_pressure_summary": raw["memory_pressure"].strip().splitlines()[-1:] if raw["memory_pressure"] else None,
        "lmstudio": lmstudio_info(),
    }
    prof["raw_redacted"] = {k: redact(v) for k, v in raw.items()}
    return json.loads(redact(json.dumps(prof)))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("device_id")
    ap.add_argument("--out", type=Path, required=True, help="directory for device_profile.json / model_hashes.json")
    ap.add_argument("--hashes", action="store_true")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "device_profile.json").write_text(json.dumps(collect(a.device_id), indent=1))
    if a.hashes:
        (a.out / "model_hashes.json").write_text(json.dumps(artifact_hashes(), indent=1))
    print("wrote", a.out)
