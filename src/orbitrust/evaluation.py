"""
Statistics for comparing scorers on labelled claims (backtest/cells.py).

Every scorer is set to the same false-alarm rate on placebo claims
(the same outlines a year earlier, where nothing changed), and its
recall on labelled buildings is read at that threshold. So two scorers
are compared at equal cost, not at their own thresholds.

Claims in one 2 km cell share passes, weather and patches, so they are
not independent. The intervals come from a cluster bootstrap: resample
the cells with replacement, re-estimate the threshold in every draw,
and take the percentile interval.

Levels are floats, higher is more change; NaN means "never scored" and
is never flagged, but counts in the denominator.
"""

import warnings

import numpy as np


def weighted(values, weights):
    values = np.asarray(values, dtype=float)
    if weights is None:
        return values, np.ones(len(values))
    return values, np.asarray(weights, dtype=float)


def threshold_at_rate(placebo, rate, weights=None):
    """
    The lowest observed level t whose share of placebo claims at or
    above t is at most rate.

    Ties cannot be split, so the share reached may lie below rate.
    inf if even the highest level flags more than rate; NaN if there
    is no placebo claim.
    """
    values, weights = weighted(placebo, weights)
    total = weights.sum()
    if total <= 0:
        return np.nan
    keep = ~np.isnan(values) & (weights > 0)
    levels, inverse = np.unique(values[keep], return_inverse=True)
    mass = np.bincount(inverse, weights=weights[keep], minlength=len(levels))
    at_or_above = np.cumsum(mass[::-1])[::-1] / total
    fine = np.flatnonzero(at_or_above <= rate + 1e-12)
    return float(levels[fine[0]]) if len(fine) else np.inf


def share_at(values, threshold, weights=None):
    """Weighted share of claims at or above threshold; NaN if none."""
    values, weights = weighted(values, weights)
    total = weights.sum()
    if total <= 0 or np.isnan(threshold):
        return np.nan
    flagged = np.zeros(len(values), dtype=bool)
    known = ~np.isnan(values)
    flagged[known] = values[known] >= threshold
    return float((weights * flagged).sum() / total)


def cell_weights(cells, draws, seed):
    """
    How often each of `cells` cells is drawn, per bootstrap draw:
    shape [draws, cells], every row sums to `cells`.
    """
    picks = np.random.default_rng(seed).integers(0, cells, size=(draws, cells))
    counts = np.zeros((draws, cells))
    np.add.at(counts, (np.repeat(np.arange(draws), cells), picks.ravel()), 1)
    return counts


def bootstrap(statistic, cells, draws=2000, seed=0):
    """
    statistic(weights) -> 1-d array, with weights one per cell (all
    ones for the point estimate). Returns the point estimate and the
    draws, shape [draws, len(point)].
    """
    point = np.asarray(statistic(np.ones(cells)), dtype=float)
    samples = np.array([statistic(w) for w in cell_weights(cells, draws, seed)], dtype=float)
    return point, samples.reshape(draws, len(point))


def percentile_interval(samples, level=0.95):
    """Per column: the central `level` share of draws, NaN left out."""
    tail = (1 - level) / 2 * 100
    samples = np.asarray(samples, dtype=float)
    out = np.full((samples.shape[1], 2), np.nan)
    for column in range(samples.shape[1]):
        values = samples[:, column]
        values = values[~np.isnan(values)]
        if len(values):
            out[column] = np.percentile(values, [tail, 100 - tail])
    return out


# A pass is changed at rank r and confirms at 1 - CONFIRM_SCALE (1 - r):
# r = 0.99 gives the verdict's RANK_CHANGED 0.99 / RANK_LASTING 0.95.
CONFIRM_SCALE = 5
TIE_EPS = 1e-6
MAD_SCALE = 1.4826


def matched_level(level, after, order, within=2):
    """
    One continuous level per claim for "changed and confirmed".

    level: per pass; after: per pass, inside the after-window; order:
    the scored passes in time order. For each after-window pass t with
    a known level and at least one of the next `within` passes in
    order: min(level_t, 1 - (1 - c) / CONFIRM_SCALE), c the best level
    of those next passes. The claim's level is the largest of these, so
    at threshold r it is found when some pass has level >= r and one
    of its next passes >= 1 - CONFIRM_SCALE (1 - r). NaN if no pass
    qualifies.
    """
    level = np.asarray(level, dtype=float)
    best = -np.inf
    for position, row in enumerate(order):
        if not after[row] or np.isnan(level[row]):
            continue
        following = level[list(order[position + 1 : position + 1 + within])]
        following = following[~np.isnan(following)]
        if not len(following):
            continue
        confirm = 1 - (1 - following.max()) / CONFIRM_SCALE
        best = max(best, min(level[row], confirm))
    return float(best) if np.isfinite(best) else np.nan


def tie_break(values, centre, spread):
    """
    A tiny monotone term that orders equal ranks by how far the value
    lies above its reference (robust z, squashed to below TIE_EPS), so
    a placebo rate can be met between rank steps of 1/300.
    """
    spread = np.maximum(np.asarray(spread, dtype=float), 1e-9)
    with np.errstate(invalid="ignore"):
        return TIE_EPS * np.tanh((np.asarray(values, dtype=float) - centre) / spread / 10)


def robust_centre(values, axis=None):
    """Median and scaled median absolute deviation, NaN left out."""
    values = np.asarray(values, dtype=float)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        centre = np.nanmedian(values, axis=axis)
        deviation = np.abs(values - (centre if axis is None else np.expand_dims(centre, axis)))
        spread = MAD_SCALE * np.nanmedian(deviation, axis=axis)
    return centre, np.maximum(spread, 1e-9)
