"""
Damage probability from a review level (engine.review_level).

backtest/calibrate.py fits a logistic regression on the UNOSAT labels
of the validation area, logit p = intercept + slope * logit(level),
and refits it on resampled buildings for an interval. The validation
area's share of damaged buildings is then replaced by the prior:

    logit p = intercept + slope * logit(level)
              - logit(share) + logit(prior)

The interval covers the fit only (INTERVAL of the refits), not the
step from one area to another; backtest/out/calibration.md shows how
well it holds on the test areas.
"""

import json
import hashlib
import functools
from pathlib import Path

import numpy as np

from orbitrust import config

PATH = Path(__file__).resolve().parent / "assets" / "calibration.json"
# Ranks come in steps of 1 / 300 patches; half a step keeps logit
# finite.
EDGE = 1 / 600
INTERVAL = 0.8


def logit(p):
    p = np.asarray(p, dtype=float)
    return np.log(p) - np.log1p(-p)


def expit(x):
    return 1 / (1 + np.exp(-np.asarray(x, dtype=float)))


def feature(level):
    """logit of the level, clipped to [EDGE, 1 - EDGE]."""
    return logit(np.clip(np.asarray(level, dtype=float), EDGE, 1 - EDGE))


@functools.lru_cache(maxsize=1)
def load():
    """The fits and the sha256 of their file."""
    data = PATH.read_bytes()
    return json.loads(data), hashlib.sha256(data).hexdigest()


def reference():
    """Name and short hash of the calibration file, for the record."""
    fits, digest = load()
    return f"{fits['id']} sha256:{digest[:16]}"


def probability(model, level, prior=None):
    """
    [p, low, high] for a level under model, at the prior; None when the
    model has no fit or the level is None.
    """
    fit = load()[0]["models"].get(model)
    if fit is None or level is None:
        return None
    prior = config.DAMAGE_PRIOR if prior is None else prior
    x = feature(level)
    shift = logit(prior) - logit(fit["share"])
    found = expit(fit["intercept"] + fit["slope"] * x + shift)
    refits = np.asarray(fit["bootstrap"], dtype=float)
    spread = expit(refits[:, 0] + refits[:, 1] * x + shift)
    low, high = np.quantile(spread, [(1 - INTERVAL) / 2, (1 + INTERVAL) / 2])
    return [round(float(found), 4), round(float(low), 4), round(float(high), 4)]
