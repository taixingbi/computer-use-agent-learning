"""PB-C2 bounded feedback controller (pure logic; no I/O, so it is unit-testable and replayable on recorded traces).

Controlled variable: the per-request-cycle TROUGH of headroom, compensated for the stressor's own allocation:
    y(t) = min over the last W s of (headroom_i + held_i)  -  held(t)
  * W = 6 s = one request period of the fixed Qwen workload. PB-C1 showed raw headroom swinging ~700 MiB with
    each request; the W = 6 s trough is much steadier (PB-C1 Q traces: p5-p95 spread 432-570 MiB vs ~1,000-1,100
    MiB raw), so the controller does not chase the per-request swing.
  * Storing headroom + held (the headroom the system would have without the stressor) makes the controller's own
    allocations and releases visible at once instead of after W s (justified by PB-C1 N1-N3: 1.01 MiB headroom
    per MiB held). Feedback still corrects any mismatch.
Actions (MiB, multiples of 64; never above cap, never below 0):
  allocate  y > DEAD_HI for UP_PERSIST s (no persistence needed when y > H + RAMP_MARGIN)
            step = clamp(y - SETPOINT, UP_MIN, UP_MAX), at most every UP_INTERVAL s, and only if y - step >= DEAD_LO
  release   y < DEAD_LO: step = clamp(SETPOINT - y, DOWN_MIN, DOWN_MAX), at most every DOWN_INTERVAL s
  emergency y < L: as release, but DOWN_MAX doubled and interval EMERG_INTERVAL
  hold      DEAD_LO <= y <= DEAD_HI (hysteresis deadband 5,184-5,440 inside the band 4,864-5,632)
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

# Frozen for PB-C2 after the replay sweep (protocol section 4): setpoint 5,312, deadband +-128 MiB.
PARAMS = {"L": 4864.0, "H": 5632.0, "W": 6.0, "DEAD_LO": 5184.0, "DEAD_HI": 5440.0, "SETPOINT": 5312.0,
          "RAMP_MARGIN": 512.0, "UP_PERSIST": 3.0, "UP_MIN": 64, "UP_MAX": 256, "UP_INTERVAL": 2.0,
          "DOWN_MIN": 64, "DOWN_MAX": 256, "DOWN_INTERVAL": 2.0, "EMERG_INTERVAL": 1.0, "cap_mb": 4096,
          "COMPENSATE": True}


def _q64(x: float) -> int:
    return int(x // 64) * 64


@dataclass
class TroughController:
    p: dict = field(default_factory=lambda: dict(PARAMS))
    target: float = 0.0
    _win: deque = field(default_factory=deque)
    _last_up: float = -1e9
    _last_down: float = -1e9
    _above_since: float | None = None
    t0: float | None = None

    def update(self, t: float, headroom: float, held: float) -> tuple[float, str | None, float]:
        """Feed one observation (headroom and MiB actually held now); returns (new target, action or None, y)."""
        p = self.p
        if self.t0 is None:
            self.t0 = t
        comp = p.get("COMPENSATE", True)
        self._win.append((t, headroom + held if comp else headroom))
        while self._win and t - self._win[0][0] > p["W"]:
            self._win.popleft()
        y = min(e for _, e in self._win) - (held if comp else 0.0)
        if t - self.t0 < p["W"]:                      # window not yet full: observe only
            return self.target, None, y
        self._above_since = (self._above_since if self._above_since is not None else t) if y > p["DEAD_HI"] else None
        act = None
        if y < p["DEAD_LO"] and self.target > 0:
            emerg = y < p["L"]
            if t - self._last_down >= (p["EMERG_INTERVAL"] if emerg else p["DOWN_INTERVAL"]):
                step = min(max(_q64(p["SETPOINT"] - y), p["DOWN_MIN"]), p["DOWN_MAX"] * (2 if emerg else 1))
                self.target = max(0.0, self.target - step)
                act = "emergency" if emerg else "release"
                self._last_down = t
        elif self._above_since is not None and (y > p["H"] + p["RAMP_MARGIN"]
                                                or t - self._above_since >= p["UP_PERSIST"]):
            step = min(max(_q64(y - p["SETPOINT"]), p["UP_MIN"]), p["UP_MAX"])
            if (t - self._last_up >= p["UP_INTERVAL"] and y - step >= p["DEAD_LO"]
                    and self.target + step <= p["cap_mb"]):
                self.target += step; act = "allocate"; self._last_up = t
        return self.target, act, y


def rolling_min(ts, hs, W):
    """Trailing W-second minimum of hs at each ts (the scoring definition of the trough)."""
    out, q = [], deque()
    for t, h in zip(ts, hs):
        q.append((t, h))
        while t - q[0][0] > W:
            q.popleft()
        out.append(min(x for _, x in q))
    return out
