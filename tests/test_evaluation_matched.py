"""
The matched level and tie-break of orbitrust.evaluation, used by the
reference comparison of backtest/cells.py, on hand-worked values.
"""

import numpy as np
import pytest

from orbitrust import evaluation


def test_matched_level_by_hand():
    level = np.array([0.5, 0.995, 0.96, 0.2, 0.999])
    after = np.array([False, True, True, True, True])
    order = [0, 1, 2, 3, 4]
    # Pass 1: next two 0.96 and 0.2 -> confirm 1 - 0.04 / 5 = 0.992,
    # min(0.995, 0.992) = 0.992. Pass 2: min(0.96, 0.9998) = 0.96.
    # Pass 3: 0.2. Pass 4 has no later pass; pass 0 lies before.
    assert evaluation.matched_level(level, after, order) == pytest.approx(0.992)


def test_matched_level_threshold_099_is_the_verdicts_rule():
    # Changed at 0.99 and confirmed at exactly 0.95 reaches 0.99.
    level = np.array([0.99, 0.95])
    assert evaluation.matched_level(level, [True, True], [0, 1]) == pytest.approx(0.99)


def test_matched_level_skips_unknown_and_follows_order():
    level = np.array([np.nan, 1.0, np.nan, 0.97])
    after = np.array([True, True, True, True])
    # Time order 1, 2, 3, 0: pass 1's next two are 2 (NaN) and 3.
    assert evaluation.matched_level(level, after, [1, 2, 3, 0]) == pytest.approx(0.994)
    # Only pass 1 then pass 2 (unknown): nothing confirms.
    assert np.isnan(evaluation.matched_level(level, after, [1, 2]))


def test_tie_break_is_tiny_monotone_and_zero_at_the_centre():
    values = np.array([-5.0, 0.0, 1.0, 50.0])
    tie = evaluation.tie_break(values, 0.0, 1.0)
    assert tie[1] == 0.0
    assert np.all(np.diff(tie) > 0)
    assert np.all(np.abs(tie) < evaluation.TIE_EPS)


def test_robust_centre_per_row():
    values = np.array([[1.0, 2.0, 3.0, np.nan], [0.0, 0.0, 0.0, 10.0]])
    centre, spread = evaluation.robust_centre(values, axis=1)
    assert list(centre) == [2.0, 0.0]
    assert spread[0] == pytest.approx(1.4826)
    assert spread[1] == pytest.approx(1e-9)


def test_reference_table_without_a_winter_set():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backtest"))
    import cells as cell_test

    def row(label, level):
        return {
            "cell": "c0",
            "label": label,
            "departure": {"levels": {key: [level, level, level] for key in "ABE"}},
        }

    results = [
        {"dates": "real", "placebo": False, "rows": [row(1, 0.999), row(0, 0.2)]},
        {"dates": "placebo", "placebo": True, "rows": [row(0, 0.1), row(0, 0.5)]},
    ]
    lines = cell_test.reference_table(results, "departure", draws=20)
    assert len(lines) == 6
    assert not any("both seasons" in line for line in lines)
    assert all(line.count("| - |") == 1 for line in lines)
