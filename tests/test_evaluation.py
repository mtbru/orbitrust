"""
Placebo-matched thresholds, recall and the cell bootstrap, on a small
made-up table whose answers are worked out by hand.
"""

import numpy as np
import pytest

from orbitrust import evaluation

NAN = np.nan
# Ten placebo claims; NaN = never scored, counts in the denominator.
PLACEBO = [0.2, 0.5, 0.5, 0.7, 0.9, 0.9, 0.9, 1.0, NAN, NAN]
POSITIVES = [0.95, 1.0, 0.9, 0.4, NAN]


def test_threshold_at_a_reachable_rate():
    # share >= 1.0 is 1/10 = 0.1 <= 0.1; share >= 0.9 is 4/10
    assert evaluation.threshold_at_rate(PLACEBO, 0.1) == 1.0


def test_threshold_with_ties_stays_below_the_rate():
    # share >= 0.9 is 0.4, share >= 0.7 is 0.5: at 0.45 the three tied
    # 0.9 claims cannot be split, so the threshold is 0.9 (share 0.4)
    assert evaluation.threshold_at_rate(PLACEBO, 0.45) == 0.9
    assert evaluation.share_at(PLACEBO, 0.9) == pytest.approx(0.4)


def test_threshold_above_every_level_when_the_rate_is_too_small():
    # even the top level flags 0.1 > 0.05
    assert evaluation.threshold_at_rate(PLACEBO, 0.05) == np.inf
    assert evaluation.share_at(POSITIVES, np.inf) == 0.0


def test_recall_at_the_matched_threshold():
    # threshold 1.0: one of five positives (NaN counts, never flagged)
    assert evaluation.share_at(POSITIVES, 1.0) == pytest.approx(1 / 5)
    # threshold 0.9: 0.95, 1.0, 0.9 -> three of five
    assert evaluation.share_at(POSITIVES, 0.9) == pytest.approx(3 / 5)


def test_weights_count_claims_twice_or_not_at_all():
    weights = [1, 1, 1, 1, 0, 0, 0, 2, 1, 1]
    # placebo now 0.2, 0.5, 0.5, 0.7, 1.0, 1.0, NaN, NaN (8 claims):
    # share >= 1.0 is 2/8 = 0.25; share >= 0.7 is 3/8
    assert evaluation.threshold_at_rate(PLACEBO, 0.25, weights) == 1.0
    assert evaluation.threshold_at_rate(PLACEBO, 0.375, weights) == 0.7


def test_no_placebo_claims_gives_nan():
    assert np.isnan(evaluation.threshold_at_rate([], 0.01))
    assert np.isnan(evaluation.share_at(POSITIVES, np.nan))


# Three cells: placebo levels and positives per cell.
CELL_PLACEBO = np.array([0.2, 0.5, 0.9, 0.3, 0.6, 1.0, 0.1, 0.4, 0.8])
CELL_OF_PLACEBO = np.array([0, 0, 0, 1, 1, 1, 2, 2, 2])
CELL_POSITIVES = np.array([0.95, 0.5, 1.0, 0.7, 0.85, 0.3])
CELL_OF_POSITIVES = np.array([0, 0, 1, 1, 2, 2])


def matched_recall(weights, rate=1 / 9):
    threshold = evaluation.threshold_at_rate(CELL_PLACEBO, rate, weights[CELL_OF_PLACEBO])
    return [evaluation.share_at(CELL_POSITIVES, threshold, weights[CELL_OF_POSITIVES])]


def test_point_estimate_by_hand():
    # one placebo of nine at 1.0 -> threshold 1.0 -> one positive of six
    point, _ = evaluation.bootstrap(matched_recall, 3, draws=10, seed=1)
    assert point == pytest.approx([1 / 6])


def test_cell_weights_resample_whole_cells():
    counts = evaluation.cell_weights(3, 50, seed=4)
    assert counts.shape == (50, 3)
    assert (counts.sum(axis=1) == 3).all()


def test_bootstrap_is_deterministic_under_the_seed():
    _, first = evaluation.bootstrap(matched_recall, 3, draws=200, seed=7)
    _, again = evaluation.bootstrap(matched_recall, 3, draws=200, seed=7)
    _, other = evaluation.bootstrap(matched_recall, 3, draws=200, seed=8)
    assert np.array_equal(first, again, equal_nan=True)
    assert not np.array_equal(first, other, equal_nan=True)


def test_interval_contains_the_point_estimate():
    point, samples = evaluation.bootstrap(matched_recall, 3, draws=2000, seed=0)
    low, high = evaluation.percentile_interval(samples)[0]
    assert low <= point[0] <= high
    assert low < high


def test_one_cell_collapses_the_interval():
    def one_cell(weights):
        rows = np.zeros(len(PLACEBO), dtype=int)
        threshold = evaluation.threshold_at_rate(PLACEBO, 0.1, weights[rows])
        return [evaluation.share_at(POSITIVES, threshold, weights[np.zeros(5, dtype=int)])]

    point, samples = evaluation.bootstrap(one_cell, 1, draws=100, seed=3)
    low, high = evaluation.percentile_interval(samples)[0]
    assert low == high == point[0] == pytest.approx(1 / 5)
