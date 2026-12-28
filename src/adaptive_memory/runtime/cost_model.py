"""Device-calibrated inference cost estimator (P2-F E-F4). No learning beyond least squares; no RL; no controller.

Model (per device, per model):  TTFT = a + b * U + c * U^2,   U = prompt_tokens - common_prefix_tokens
  a : fixed overhead (HTTP, scheduling, first decode step)
  b : per-token prefill cost of non-reused tokens; c : attention growth with U (c >= 0 enforced)
Optional recent-TTFT adjustment ("drift"): the prefill terms are scaled by s = observed / predicted TTFT of the
most recent request with U >= MIN_U_FOR_DRIFT, clipped to [0.5, 2]. This uses only information available before
the request is sent.

Inputs: prompt tokens, common-prefix tokens, retrieved memory tokens (part of the prompt; reported separately
because a controller chooses them), recent TTFT, active requests, observable memory pressure.
Outputs: predicted TTFT, feasible context budget (largest U whose predicted TTFT meets a target), risk indicator.

Only holdback-free TTFTs may be used for fitting (max_tokens=1 requests; P2-C report §5).
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass

import numpy as np

MIN_U_FOR_DRIFT = 2048
DRIFT_CLIP = (0.5, 2.0)


@dataclass
class CostModel:
    device: str
    a: float
    b: float
    c: float
    n_fit: int
    fit_rmse_s: float

    # ---------------- fitting ----------------
    @classmethod
    def fit(cls, device: str, U, ttft) -> "CostModel":
        U, y = np.asarray(U, float), np.asarray(ttft, float)
        if len(U) < 3 or np.ptp(U) < 1024:
            raise ValueError("degenerate calibration design: need >= 3 points spanning >= 1024 uncached tokens")
        X = np.c_[np.ones_like(U), U, U ** 2]
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
        if coef[2] < 0:   # enforce c >= 0: refit linear
            X2 = X[:, :2]
            c2, *_ = np.linalg.lstsq(X2, y, rcond=None)
            coef = np.r_[c2, 0.0]
        pred = X @ coef
        return cls(device, float(coef[0]), float(coef[1]), float(coef[2]), int(len(U)),
                   float(math.sqrt(np.mean((pred - y) ** 2))))

    def recalibrate(self, device: str, U, ttft) -> "CostModel":
        """Lightweight per-device recalibration: keep the shape (b/c ratio), refit overhead a and one scale k on
        the target device's (few) points:  TTFT = a' + k * (b U + c U^2)."""
        U, y = np.asarray(U, float), np.asarray(ttft, float)
        g = self.b * U + self.c * U ** 2
        X = np.c_[np.ones_like(U), g]
        (a2, k), *_ = np.linalg.lstsq(X, y, rcond=None)
        k = max(float(k), 1e-6)
        pred = X @ np.array([a2, k])
        return CostModel(device, float(a2), self.b * k, self.c * k, int(len(U)),
                         float(math.sqrt(np.mean((pred - y) ** 2))))

    # ---------------- prediction ----------------
    def predict(self, prompt_tokens: int, common_prefix_tokens: int = 0, drift: float = 1.0) -> float:
        U = max(0, prompt_tokens - common_prefix_tokens)
        return self.a + drift * (self.b * U + self.c * U * U)

    def drift_from(self, recent: list[tuple[int, int, float]]) -> float:
        """recent: [(prompt_tokens, common_prefix_tokens, observed_ttft)], newest last."""
        for P, C, t in reversed(recent):
            U = P - C
            if U >= MIN_U_FOR_DRIFT:
                p = self.b * U + self.c * U * U
                return float(min(max((t - self.a) / p, DRIFT_CLIP[0]), DRIFT_CLIP[1])) if p > 0 else 1.0
        return 1.0

    def feasible_uncached_budget(self, ttft_target_s: float, drift: float = 1.0) -> int:
        """Largest U with predicted TTFT <= target (0 if even U=0 misses it)."""
        rem = ttft_target_s - self.a
        if rem <= 0:
            return 0
        b, c = self.b * drift, self.c * drift
        if c <= 0:
            return int(rem / b) if b > 0 else 10 ** 9
        return int((-b + math.sqrt(b * b + 4 * c * rem)) / (2 * c))

    def estimate(self, *, prompt_tokens: int, common_prefix_tokens: int, memory_tokens: int,
                 recent: list[tuple[int, int, float]] | None = None, active_requests: int = 0,
                 pressure_level: int = 1, ttft_target_s: float = 2.0, loaded_context: int = 32768,
                 available_fraction: float | None = None) -> dict:
        drift = self.drift_from(recent or [])
        pred = self.predict(prompt_tokens, common_prefix_tokens, drift)
        # Serial server (parallel = 1): each active request ahead of this one adds its own predicted time.
        # This is an assumption, not measured in P2-F (all runs had active_requests = 0).
        queue_note = "unmeasured" if active_requests else None
        budget_U = self.feasible_uncached_budget(ttft_target_s, drift)
        risk, why = "low", []
        if pressure_level >= 2:
            risk = "high"; why.append(f"memory pressure level {pressure_level}")
        if available_fraction is not None and available_fraction < 0.15:
            risk = "high"; why.append(f"available memory {available_fraction:.0%}")
        if prompt_tokens > 0.9 * loaded_context:
            risk = "high"; why.append("prompt near loaded context")
        if risk == "low" and pred > ttft_target_s:
            risk = "medium"; why.append("predicted TTFT above target")
        return {"predicted_ttft_s": pred, "drift": drift, "uncached_tokens": max(0, prompt_tokens - common_prefix_tokens),
                "memory_tokens": memory_tokens, "feasible_uncached_budget": budget_U,
                "feasible_memory_budget": max(0, budget_U - max(0, prompt_tokens - common_prefix_tokens - memory_tokens)),
                "risk": risk, "risk_reasons": why, "active_requests": active_requests, "queue_note": queue_note}

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, s: str) -> "CostModel":
        return cls(**json.loads(s))


def errors(pred, obs) -> dict:
    pred, obs = np.asarray(pred, float), np.asarray(obs, float)
    ape = np.abs(pred - obs) / np.maximum(obs, 1e-6)
    ae = np.abs(pred - obs)
    return {"n": int(len(obs)), "mape": float(np.mean(ape)), "median_ape": float(np.median(ape)),
            "p90_ape": float(np.quantile(ape, 0.9)) if len(ape) else None, "mae_s": float(np.mean(ae)),
            "median_ae_s": float(np.median(ae))}


# ======================================================================================= P2-G
# Cached + uncached token cost. C = tokens restored from the prompt cache, U = prompt_tokens - C (uncached,
# including the final partial chunk the engine always recomputes). Candidate feature sets; the one used for
# held-out evaluation is selected on development data only.
FEATURES = {
    "old": ("1", "U", "U2"),                 # P2-F form, with U from whichever cache-state estimate is supplied
    "lin": ("1", "U", "C"),                  # + linear restore cost of cached tokens
    "attn": ("1", "U", "C", "UP"),           # + attention of new tokens over the whole context (U * P)
    "full": ("1", "U", "C", "UP", "U2"),
}


def _feat(names, P, C):
    P, C = np.asarray(P, float), np.asarray(C, float)
    U = P - C
    cols = {"1": np.ones_like(P), "U": U / 1e3, "C": C / 1e3, "UP": U * P / 1e6, "U2": U * U / 1e6}
    return np.c_[tuple(cols[n] for n in names)]


def _nnls(X, y, iters=500):
    """Least squares with all coefficients except the intercept constrained >= 0 (projected active set)."""
    free = np.ones(X.shape[1], bool)
    for _ in range(iters):
        coef = np.zeros(X.shape[1])
        sol, *_ = np.linalg.lstsq(X[:, free], y, rcond=None)
        coef[free] = sol
        neg = [j for j in range(1, X.shape[1]) if free[j] and coef[j] < 0]
        if not neg:
            return coef
        free[min(neg, key=lambda j: coef[j])] = False
    return coef


@dataclass
class CachedCostModel:
    device: str
    features: tuple
    coef: tuple
    n_fit: int
    fit_rmse_s: float

    @classmethod
    def fit(cls, device: str, features: str, P, C, ttft) -> "CachedCostModel":
        names = FEATURES[features]
        X, y = _feat(names, P, C), np.asarray(ttft, float)
        if len(y) < len(names) + 2:
            raise ValueError("too few calibration points")
        coef = _nnls(X, y)
        rmse = float(math.sqrt(np.mean((X @ coef - y) ** 2)))
        return cls(device, tuple(names), tuple(float(c) for c in coef), int(len(y)), rmse)

    def predict(self, prompt_tokens, cached_tokens):
        return float((_feat(self.features, [prompt_tokens], [min(cached_tokens, prompt_tokens)]) @ np.array(self.coef))[0])

    def predict_many(self, P, C):
        P, C = np.asarray(P, float), np.asarray(C, float)
        return _feat(self.features, P, np.minimum(C, P)) @ np.array(self.coef)

    def to_dict(self) -> dict:
        return asdict(self)


# ======================================================================================= P3-C
class CorrectedTTFT:
    """P3-C TTFT predictor for the controller (no fitting at run time; frozen P2-G model untouched).

    pred(P, C) = P2G(P, C) + [C > 0] (d0 + d1 C/1e3 + d2 U/1e3)            (cached-prefix correction, dev-fitted)
    With drift on, the uncached-work terms of P2G (U, U*P, U^2) are scaled by s, the median of the last `window`
    observed/predicted ratios of that part, taken from the controller's OWN completed requests with U >= min_u
    (online information only), clipped to `clip`. A global scale would not change which candidate is cheapest;
    scaling only the uncached work does, because it moves the cold-vs-cached trade-off.
    """

    def __init__(self, base: "CachedCostModel", d, drift: bool = True, window: int = 5, min_u: int = 1024,
                 clip=(0.5, 2.0)):
        if tuple(base.features) != ("1", "U", "C", "UP", "U2"):
            raise ValueError("expects the P2-G 'full' feature set")
        self.c = dict(zip(base.features, base.coef))
        self.d = tuple(d)
        self.drift, self.window, self.min_u, self.clip = drift, window, min_u, clip
        self.ratios: list[float] = []

    def _parts(self, P, C):
        C = min(C, P)
        U = P - C
        fixed = self.c["1"] + self.c["C"] * C / 1e3
        if C > 0:
            fixed += self.d[0] + self.d[1] * C / 1e3 + self.d[2] * U / 1e3
        work = self.c["U"] * U / 1e3 + self.c["UP"] * U * P / 1e6 + self.c["U2"] * U * U / 1e6
        return fixed, work, U

    @property
    def scale(self) -> float:
        if not self.drift or not self.ratios:
            return 1.0
        return float(min(max(np.median(self.ratios[-self.window:]), self.clip[0]), self.clip[1]))

    def __call__(self, P: int, C: int) -> float:
        fixed, work, _ = self._parts(P, C)
        return fixed + self.scale * work

    def observe(self, P: int, C_actual: int | None, C_pred: int, ttft: float | None) -> None:
        """After a request: C_actual is unknown online (server log), so the controller's own prediction is used."""
        if ttft is None:
            return
        C = C_pred if C_actual is None else C_actual
        fixed, work, U = self._parts(P, C)
        if U >= self.min_u and work > 0:
            self.ratios.append((ttft - fixed) / work)
