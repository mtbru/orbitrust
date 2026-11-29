"""
The engine on simulated Sentinel-1 stacks.

Speckle is gamma noise with 4.4 looks on a fixed scene of bright
built-up town on the west and darker
fields on the east; the building is a 5 by 8 cell block
whose backscatter drops by 3 dB at the event.
"""

from types import SimpleNamespace
from datetime import date, datetime, timedelta, timezone

import pytest
import numpy as np

from orbitrust.scorers import classical
from orbitrust import cells, config, engine, scoring, verdict

CLAIMED = date(2024, 5, 25)
EVENT = datetime(2024, 5, 25, 13, tzinfo=timezone.utc)
LOOKS = 4.4
TRACKS = [[43, 0], [116, 5]]
SIDE = 300


def scene(rng):
    """Per pixel mean power: built-up cells and fields, VV and VH."""
    built = rng.random((SIDE // 3, SIDE // 3)) < 0.9
    built[:, 70:] = False
    vv = np.where(built, 10 ** (-0.6), 10 ** (-1.5))
    vv = cells.cells_to_pixels(vv) * 10 ** (rng.normal(0, 0.15, (SIDE, SIDE)))
    return vv, vv * 10 ** (-0.7)


def building_mask():
    mask = np.zeros((SIDE // 3, SIDE // 3), dtype=bool)
    mask[46:51, 46:54] = True
    return mask


def simulate(step_at=None, step_db=-3.0, seed=1):
    """A stack of passes on two tracks, every 12 days each."""
    rng = np.random.default_rng(seed)
    vv_mean, vh_mean = scene(rng)
    pixels = cells.cells_to_pixels(building_mask())
    start, normal_end, end = engine.periods(CLAIMED)

    passes = []
    for rel_orbit, offset in TRACKS:
        moment = start + timedelta(days=offset, hours=15)
        while moment < end:
            passes.append([moment, rel_orbit])
            moment += timedelta(days=12)
    passes.sort()

    vv_list = []
    vh_list = []
    for moment, _ in passes:
        factor = np.ones((SIDE, SIDE))
        if step_at is not None and moment > step_at:
            factor[pixels] = 10 ** (step_db / 10)
        vv_list.append(vv_mean * factor * rng.gamma(LOOKS, 1 / LOOKS, (SIDE, SIDE)))
        vh_list.append(vh_mean * factor * rng.gamma(LOOKS, 1 / LOOKS, (SIDE, SIDE)))

    stack = scoring.PassStack(
        times=[moment for moment, _ in passes],
        groups=[f"S1A-{rel_orbit}" for _, rel_orbit in passes],
        normal=[moment < normal_end for moment, _ in passes],
        vv=np.stack(vv_list),
        vh=np.stack(vh_list),
    )
    tracks = [rel_orbit for _, rel_orbit in passes]
    test = [moment >= normal_end for moment, _ in passes]
    return stack, tracks, test


def run(stack, tracks, test, scorer="departure"):
    return engine.analyse(
        stack, tracks, test, building_mask(), 7, scoring.scorer(scorer), CLAIMED, 5000.0
    )


def test_step_gives_supported_with_the_right_bracket():
    analysis = run(*simulate(step_at=EVENT))
    decision = analysis.decision

    assert decision.verdict == "supported", decision.reasons
    start, end = decision.all_track
    assert start < EVENT < end
    assert (end - start) <= timedelta(days=12)
    assert len(analysis.patch_masks) == config.PATCHES


def test_no_step_gives_not_detectable():
    decision = run(*simulate(step_at=None)).decision
    assert decision.verdict == "not_detectable", decision.reasons


@pytest.mark.parametrize("days", [60, 100, 140])
def test_step_in_the_normal_period_gives_change_before(days):
    decision = run(*simulate(step_at=EVENT - timedelta(days=days))).decision
    assert decision.verdict == "inconclusive"
    assert "change_before" in decision.reasons


def test_wrong_date_gives_date_differs():
    stack, tracks, test = simulate(step_at=EVENT + timedelta(days=30))
    decision = run(stack, tracks, test).decision
    assert decision.verdict == "date_differs", decision.reasons


def test_small_building_is_inconclusive():
    stack, tracks, test = simulate(step_at=EVENT)
    analysis = engine.analyse(
        stack, tracks, test, building_mask(), 7, scoring.scorer("departure"), CLAIMED, 900.0
    )
    assert analysis.decision.verdict == "inconclusive"
    assert "too_small" in analysis.decision.reasons


CLASSICAL = sorted(
    name for name, found in scoring.SCORERS.items() if found.__module__ == classical.__name__
)


@pytest.mark.parametrize("name", CLASSICAL)
def test_every_classical_scorer_sees_the_step(name):
    decision = run(*simulate(step_at=EVENT), scorer=name).decision
    assert decision.verdict == "supported", [name, decision.reasons]


def test_patches_are_reproducible_and_keep_away():
    built = np.ones((100, 100), dtype=bool)
    first = engine.place_patches(building_mask(), built, 11)
    second = engine.place_patches(building_mask(), built, 11)
    assert np.array_equal(first, second)

    near = np.zeros((100, 100), dtype=bool)
    near[44:53, 44:56] = True
    assert not (first & near).any()
    assert (first.sum(axis=(1, 2)) == building_mask().sum()).all()


def test_cells_average_in_linear_power():
    power = np.ones((3, 3))
    power[0, 0] = 10.0
    assert cells.to_cells(power)[0, 0] == pytest.approx(10 * np.log10(18 / 9))


def test_claimed_window_is_kyiv_day_widened():
    start, end = verdict.claimed_window(date(2024, 5, 25))
    assert start == datetime(2024, 5, 22, 21, tzinfo=timezone.utc)
    assert end == datetime(2024, 5, 27, 21, tzinfo=timezone.utc)


def test_top_mean_skips_nan():
    maps = np.array([[[1.0, 2.0], [np.nan, 4.0]]])
    masks = np.ones((1, 2, 2), dtype=bool)
    assert classical.top_mean(maps, masks, 0.5)[0, 0] == pytest.approx(3.0)


def test_review_level_caps_each_pass_by_the_next_two():
    rank = np.array([0.2, 0.999, 0.5, 0.995, 1.0])
    calls = SimpleNamespace(
        rank=rank,
        scored=np.ones(5, dtype=bool),
        area_wide=np.zeros(5, dtype=bool),
        above_all=np.zeros(5, dtype=bool),
    )
    times = [EVENT + timedelta(days=12 * k) for k in range(5)]
    assert engine.review_level(calls, times, [False, True, True, True, True]) == 0.995
    assert engine.review_level(calls, times, [False] * 4 + [True]) is None


def test_review_level_ranks_a_step_above_no_step():
    stack, tracks, test = simulate(step_at=EVENT)
    plain, plain_tracks, plain_test = simulate(step_at=None)
    high = engine.review_level(run(stack, tracks, test).decision.calls, stack.times, test)
    calls = run(plain, plain_tracks, plain_test).decision.calls
    low = engine.review_level(calls, plain.times, plain_test)
    assert high >= 0.99 > low
