"""P4-D0 revisit-probability predictors: inference only, pure Python (no numpy), so the same frozen parameters
run in the analysis venv and inside the MLX harness. Fitting lives in revisit.py.

Every predictor maps the feature dict of traces.features() to a probability that the session is accessed again
within the model's horizon. LRU and LFU also expose their raw ranking score (used for PR-AUC / ROC-AUC); their
probabilities come from a train-set calibration table over the same single variable.
"""
from __future__ import annotations

import bisect
import math

AGE_EDGES = (2, 5, 10, 20, 30, 45, 60, 90, 120, 180, 300, 600, 1200)      # 14 age bins (s)
N_EDGES = (2, 3, 4, 6, 10)                                                 # n = 1, 2, 3, 4-5, 6-9, 10+


def age_bin(age):
    return bisect.bisect_right(AGE_EDGES, age)


def n_bin(n):
    return bisect.bisect_right(N_EDGES, n)


def logit_x(f):
    la = math.log1p(f["age"])
    llg = math.log1p(f["last_gap"])
    x = [1.0, la, la * la / 10.0, math.log(f["n"]), f["has_gap"], llg, math.log1p(f["mean_gap"]),
         f["has_gap"] * (la - llg), math.log1p(f["sess_age"]), math.log(f["inp_blocks"]),
         math.log1p(f["rate60"]), math.log1p(f["reuse_distance"])]
    b = age_bin(f["age"])
    x.extend(1.0 if b == k else 0.0 for k in range(1, len(AGE_EDGES) + 1))
    return x


def _sigmoid(z):
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def raw_score(kind, f):
    """Ranking score (higher = more likely to be revisited)."""
    if kind == "lru":
        return -f["age"]
    if kind == "lfu":
        return float(f["n"])
    raise KeyError(kind)


def prob(model, f):
    """model: dict with 'kind' and its fitted parameters (see revisit.fit_*)."""
    k = model["kind"]
    if k == "base":
        return model["p"]
    if k in ("lru", "agetab"):          # agetab: the same age table, but ranked by its probability
        return model["table"][age_bin(f["age"])]
    if k == "lfu":
        return model["table"][n_bin(f["n"])]
    if k == "hist":
        lam = (f["n"] - 1 + model["a"]) / (f["sess_age"] + model["b"])
        return 1.0 - math.exp(-lam * model["H"])
    if k == "rf":
        return model["table"][age_bin(f["age"])][n_bin(f["n"])]
    if k == "logit":
        x = logit_x(f)
        mu, sd, w = model["mu"], model["sd"], model["w"]
        z = w[0] + sum(wi * (xi - m) / s for wi, xi, m, s in zip(w[1:], x[1:], mu[1:], sd[1:]))
        return _sigmoid(z)
    raise KeyError(k)


def score(model, f):
    """Score used for ranking metrics: the raw variable for LRU/LFU, the probability otherwise."""
    if model["kind"] in ("lru", "lfu"):
        return raw_score(model["kind"], f)
    return prob(model, f)
