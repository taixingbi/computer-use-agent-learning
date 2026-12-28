"""macOS desktop helpers: list windows, focus an allowlisted app.

Uses only public AppKit / Quartz APIs and never triggers or bypasses a TCC prompt:

* Listing running apps (NSWorkspace) needs no permission.
* Window bounds come from CGWindowListCopyWindowInfo, which needs no permission;
  window *titles* are only returned by macOS when Screen Recording is granted, so
  without it they are reported as null and ``permissions.screen_recording`` is false.
* Activating an app (NSRunningApplication.activateWithOptions_) needs no permission.
  Raising one specific window of an app would need Accessibility; that is reported
  as ``permission_required`` instead of attempted.
"""

from __future__ import annotations

import sys
import time

from .config import Config
from .errors import ErrorKind, ToolError

IS_MAC = sys.platform == "darwin"


def permissions() -> dict:
    if not IS_MAC:
        return {"platform": sys.platform, "screen_recording": False, "accessibility": False}
    import ApplicationServices
    import Quartz

    # Preflight functions only *check*; they never show a prompt.
    return {
        "platform": "darwin",
        "screen_recording": bool(Quartz.CGPreflightScreenCaptureAccess()),
        "accessibility": bool(ApplicationServices.AXIsProcessTrusted()),
    }


def _running_apps():
    from AppKit import NSWorkspace

    return [a for a in NSWorkspace.sharedWorkspace().runningApplications() if a.activationPolicy() == 0]


def list_windows(include_offscreen: bool = False) -> dict:
    if not IS_MAC:
        raise ToolError(ErrorKind.UNSUPPORTED, "Window listing is implemented for macOS only.")
    import Quartz

    perms = permissions()
    apps = _running_apps()
    front = None
    from AppKit import NSWorkspace

    fa = NSWorkspace.sharedWorkspace().frontmostApplication()
    if fa is not None:
        front = int(fa.processIdentifier())
    opts = Quartz.kCGWindowListExcludeDesktopElements
    if not include_offscreen:
        opts |= Quartz.kCGWindowListOptionOnScreenOnly
    raw = Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []
    by_pid: dict[int, list] = {}
    for w in raw:
        if int(w.get("kCGWindowLayer", 0)) != 0:
            continue
        b = w.get("kCGWindowBounds") or {}
        if float(b.get("Width", 0)) < 50 or float(b.get("Height", 0)) < 50:
            continue
        title = w.get("kCGWindowName")
        by_pid.setdefault(int(w.get("kCGWindowOwnerPID", -1)), []).append({
            "window_id": int(w.get("kCGWindowNumber", 0)),
            "title": (str(title) if title else None) if perms["screen_recording"] else None,
            "bounds": {k.lower(): int(float(b.get(k, 0))) for k in ("X", "Y", "Width", "Height")},
            "on_screen": bool(w.get("kCGWindowIsOnscreen", False)),
        })
    out = []
    for a in apps:
        pid = int(a.processIdentifier())
        out.append({
            "app": str(a.localizedName() or ""),
            "bundle_id": str(a.bundleIdentifier() or "") or None,
            "pid": pid,
            "active": pid == front,
            "hidden": bool(a.isHidden()),
            "windows": by_pid.get(pid, []),
        })
    out.sort(key=lambda x: (not x["active"], x["app"].lower()))
    return {
        "apps": out,
        "permissions": perms,
        "note": None if perms["screen_recording"] else
        "Window titles need the Screen Recording permission, which is not granted; titles are null. "
        "The server does not request or bypass it.",
    }


def focus(app: str | None, pid: int | None, cfg: Config, own_pids: list[int]) -> dict:
    if not IS_MAC:
        raise ToolError(ErrorKind.UNSUPPORTED, "Window focus is implemented for macOS only.")
    if not app and pid is None:
        raise ToolError(ErrorKind.INVALID_ARGUMENTS, "Give app (name) or pid.")
    apps = _running_apps()
    if pid is not None:
        cands = [a for a in apps if int(a.processIdentifier()) == pid]
    else:
        cands = [a for a in apps if str(a.localizedName() or "").lower() == app.strip().lower()]
    # The isolated Chrome has the same app name as the user's Chrome: prefer our own process.
    cands.sort(key=lambda a: int(a.processIdentifier()) not in own_pids)
    match = cands[0] if cands else None
    if match is None:
        raise ToolError(ErrorKind.ELEMENT_NOT_FOUND, f"No running app matches {app or pid}.",
                        hint="Call computer_list_windows to see running apps.")
    name = str(match.localizedName() or "")
    mpid = int(match.processIdentifier())
    if name.lower() not in cfg.focus_allowlist and mpid not in own_pids:
        raise ToolError(ErrorKind.APPROVAL_REQUIRED,
                        f"Focusing '{name}' is not on the focus allowlist; it needs user approval.",
                        hint="Allowed: " + ", ".join(cfg.focus_allowlist))
    from AppKit import NSApplicationActivateAllWindows

    if match.isHidden():
        match.unhide()
    ok = bool(match.activateWithOptions_(NSApplicationActivateAllWindows))
    time.sleep(0.3)
    from AppKit import NSWorkspace

    fa = NSWorkspace.sharedWorkspace().frontmostApplication()
    now_front = fa is not None and int(fa.processIdentifier()) == mpid
    return {"app": name, "pid": mpid, "activation_requested": ok, "frontmost": now_front,
            "note": None if now_front else "macOS did not bring the app to the front (focus-stealing prevention or no windows)."}
