"""
Fairness checks that every registered scorer must pass.

The engine ranks the building (mask 0, at the chip centre) among
same-shaped patches, per pass; that rank only means something if the
scorer treats all masks alike, wherever they sit, and if a later change
cannot make an earlier pass look changed.

Each check is a helper that raises AssertionError, so the deliberately
unfair scorers at the bottom can show that the check bites.
"""

import dataclasses
from datetime import timedelta

import pytest
import numpy as np

from test_engine import EVENT, building_mask, simulate
from orbitrust import cells, config, engine, scoring

# The simulated chip cut to 40 by 40 cells around the building (still
# at the centre), and fewer patches than the engine's 300: this keeps
# the pixel scorer fast and changes nothing about what is checked.
CROP_CELLS = slice(29, 69)
PATCHES = 60
SEED = 7

# Off-centre position: 12 cells down and 12 cells left, a whole number
# of cells so the 3 by 3 cell grid still lines up; the building then
# lies at least 12 cells from the wrap-around seam of np.roll.
SHIFT_PX = (12 * config.CELL_PIXELS, -12 * config.CELL_PIXELS)

# Check 3 puts the step at the claimed event (test period) and inside
# the normal period, whose passes the verdict also ranks.
STEPS = {"claimed": EVENT, "in_normal": EVENT - timedelta(days=100)}

# Tolerances for checks 2 and 3. Both compare scores of identical
# input: check 2 the same pixels moved by whole cells, check 3 passes
# that are bit-identical in both stacks (simulate draws the same
# speckle with or without a step). A scorer that is translation-fair
# and does not raise earlier passes gives the same numbers up to the
# order of summation, so only float rounding is allowed; any real
# position bias or look-ahead is many orders of magnitude larger.
RTOL = 1e-6
ATOL = 1e-9


def cropped(stack):
    k = config.CELL_PIXELS
    window = slice(CROP_CELLS.start * k, CROP_CELLS.stop * k)
    return with_arrays(stack, stack.vv[:, window, window], stack.vh[:, window, window])


def masks_for(stack):
    building = building_mask()[CROP_CELLS, CROP_CELLS]
    # Anywhere counts as built-up: the crop is nearly all town, so the
    # engine's brighter-than-median rule would leave too few places.
    anywhere = np.ones_like(building)
    patches = engine.place_patches(building, anywhere, SEED, count=PATCHES)
    assert len(patches) == PATCHES
    return cells.cells_to_pixels(np.concatenate([building[None], patches]))


def with_arrays(stack, vv, vh, keep=None):
    """A copy of the stack with new arrays, optionally fewer passes."""
    if keep is None:
        keep = range(len(stack.times))
    keep = list(keep)
    return scoring.PassStack(
        times=[stack.times[i] for i in keep],
        groups=[stack.groups[i] for i in keep],
        normal=[stack.normal[i] for i in keep],
        vv=vv[keep],
        vh=vh[keep],
    )


@pytest.fixture(scope="module")
def stacks():
    with_step = cropped(simulate(step_at=EVENT)[0])
    without_step = cropped(simulate(step_at=None)[0])
    return with_step, without_step, masks_for(with_step)


@pytest.fixture(scope="module")
def step_in_normal():
    return cropped(simulate(step_at=STEPS["in_normal"])[0])


# ---- the checks


def check_mask_order(scorer, stack, masks):
    """Permuted masks give permuted columns; mask 0 is not special."""
    order = np.random.default_rng(3).permutation(len(masks))
    order = np.roll(order, -int(np.flatnonzero(order == 0)[0]) - 1)
    assert order[0] != 0

    plain = scorer.score(stack, masks)
    permuted = scorer.score(stack, masks[order])
    np.testing.assert_allclose(
        permuted,
        plain[:, order],
        rtol=RTOL,
        atol=ATOL,
        equal_nan=True,
        err_msg=f"{scorer.name}: permuted masks give other scores",
    )


def check_position(scorer, stack, masks):
    """
    A building with a step off the chip centre scores as at the centre.

    The whole scene, speckle, step and patches are moved together, so
    only the position in the chip differs.
    """
    moved = with_arrays(
        stack,
        np.roll(stack.vv, SHIFT_PX, axis=(1, 2)),
        np.roll(stack.vh, SHIFT_PX, axis=(1, 2)),
    )
    moved_masks = np.roll(masks, SHIFT_PX, axis=(1, 2))

    centre = scorer.score(stack, masks)[:, 0]
    off_centre = scorer.score(moved, moved_masks)[:, 0]
    after = np.array([t > EVENT for t in stack.times])
    assert np.nanmin(centre[after]) > np.nanmax(
        centre[~after]
    ), f"{scorer.name}: the step is not seen at the centre"
    np.testing.assert_allclose(
        off_centre,
        centre,
        rtol=RTOL,
        atol=ATOL,
        equal_nan=True,
        err_msg=f"{scorer.name}: the building scores differently off centre",
    )


def check_no_raising_look_ahead(scorer, with_step, without_step, masks, step_at):
    """A step after pass t does not raise the building's score at t."""
    before = np.array([t < step_at for t in with_step.times])
    assert np.array_equal(with_step.vv[before], without_step.vv[before])

    stepped = scorer.score(with_step, masks)[before, 0]
    clean = scorer.score(without_step, masks)[before, 0]
    rise = stepped - clean
    limit = ATOL + RTOL * np.abs(clean)
    raised = np.flatnonzero(rise > limit)
    assert not len(raised), (
        f"{scorer.name}: a later step raises passes {raised.tolist()} "
        f"by up to {np.nanmax(rise):.3g}"
    )


def check_thin_group(scorer, stack, masks):
    """A group with too few normal passes gives NaN, the others not."""
    thin = stack.groups[0]
    normal_of_thin = [i for i, g in enumerate(stack.groups) if g == thin and stack.normal[i]]
    dropped = set(normal_of_thin[config.MIN_NORMAL_PASSES - 1 :])
    keep = [i for i in range(len(stack.times)) if i not in dropped]
    thinned = with_arrays(stack, stack.vv, stack.vh, keep)
    in_thin = np.array([g == thin for g in thinned.groups])
    assert sum(thinned.normal[i] for i in np.flatnonzero(in_thin)) < config.MIN_NORMAL_PASSES

    scores = scorer.score(thinned, masks)
    assert np.isnan(
        scores[in_thin]
    ).all(), f"{scorer.name}: a thin group gives scores instead of NaN"
    assert not np.isnan(
        scores[~in_thin]
    ).all(), f"{scorer.name}: the group with enough normal passes gives only NaN"


# ---- every registered scorer

# A registered scorer that fails a check is not changed here; its case
# is listed as (check, scorer name): reason and runs as a strict xfail.
KNOWN_FAILURES = {
    ("look_ahead_in_normal", "logratio"): (
        "a step inside the normal pulls the leave-one-out median of the "
        "normal; without dividing by the spread, which the step inflates, "
        "the earlier normal passes then depart by up to 1.5 dB"
    ),
    ("position", "cnn_c12"): (
        "the network scores patterns it was trained on, not the size of a "
        "change: the uniform simulated step scores 0.02, below the passes "
        "before it, so the step is not seen at the centre"
    ),
    ("position", "cnn_c14"): "as cnn_c12: the uniform simulated step is not seen",
    ("position", "departure_cnn"): "half of it is cnn_c12, which does not see the uniform step",
    ("look_ahead_in_normal", "cnn_c14"): (
        "a step inside the normal moves the shared normal a little and the "
        "network amplifies it: earlier passes rise by up to 0.03"
    ),
    ("look_ahead_in_normal", "cnn_s1_size"): (
        "as cnn_c14: the shared normal moves a little with a later step, and "
        "earlier passes rise by up to 0.03"
    ),
    ("position", "vision"): (
        "trained on 60-day means, scored on single passes: the simulated step "
        "is not seen at the centre (docs/decisions.md, 28 Nov)"
    ),
    ("look_ahead_in_normal", "vision"): (
        "its before image is the median of all normal passes, so a later "
        "normal pass enters the before of earlier ones"
    ),
    ("thin_group", "vision"): "scores groups with fewer than MIN_NORMAL_PASSES normal passes",
}


def registered(check, *before):
    """A case per registered scorer; strict xfail if known to fail."""
    out = []
    for name in sorted(scoring.SCORERS):
        reason = KNOWN_FAILURES.get((check, name))
        marks = [pytest.mark.xfail(reason=reason, strict=True)] if reason else []
        out.append(pytest.param(*before, name, marks=marks, id="-".join([*before, name])))
    return out


@pytest.mark.parametrize("name", registered("mask_order"))
def test_mask_order_does_not_matter(name, stacks):
    with_step, _, masks = stacks
    check_mask_order(scoring.scorer(name), with_step, masks)


@pytest.mark.parametrize("name", registered("position"))
def test_position_in_the_chip_does_not_matter(name, stacks):
    with_step, _, masks = stacks
    check_position(scoring.scorer(name), with_step, masks)


@pytest.mark.parametrize(
    "step,name",
    [case for step in STEPS for case in registered(f"look_ahead_{step}", step)],
)
def test_later_step_does_not_raise_earlier_passes(step, name, stacks, step_in_normal):
    with_step, without_step, masks = stacks
    if step == "in_normal":
        with_step = step_in_normal
    check_no_raising_look_ahead(scoring.scorer(name), with_step, without_step, masks, STEPS[step])


@pytest.mark.parametrize("name", registered("thin_group"))
def test_thin_group_gives_nan(name, stacks):
    with_step, _, masks = stacks
    check_thin_group(scoring.scorer(name), with_step, masks)


# ---- unfair scorers: each check must catch its own


class Unfair:
    """The departure scorer with one deliberate flaw added."""

    name = "unfair"

    def __init__(self):
        self.base = scoring.scorer("departure")


class FavoursMaskZero(Unfair):
    name = "favours_mask_zero"

    def score(self, stack, masks):
        scores = self.base.score(stack, masks)
        scores[:, 0] += 1.0
        return scores


class FavoursCentre(Unfair):
    """Masks near the chip centre score higher."""

    name = "favours_centre"

    def score(self, stack, masks):
        rows, cols = np.indices(masks.shape[1:])
        sizes = masks.sum(axis=(1, 2))
        row = (masks * rows).sum(axis=(1, 2)) / sizes
        col = (masks * cols).sum(axis=(1, 2)) / sizes
        side = masks.shape[-1]
        distance = np.hypot(row - side / 2, col - side / 2) / side
        return self.base.score(stack, masks) - distance[None, :]


class LooksAhead(Unfair):
    """Adds the next pass's departure to each pass."""

    name = "looks_ahead"

    def score(self, stack, masks):
        scores = self.base.score(stack, masks)
        out = scores.copy()
        out[:-1] += np.nan_to_num(np.clip(scores[1:], 0, None))
        return out


class PoolsGroups(Unfair):
    """Builds one normal over all groups, so no group is ever thin."""

    name = "pools_groups"

    def score(self, stack, masks):
        pooled = dataclasses.replace(stack, groups=["all"] * len(stack.groups))
        return self.base.score(pooled, masks)


def test_mask_order_catches_a_scorer_that_favours_mask_zero(stacks):
    with_step, _, masks = stacks
    with pytest.raises(AssertionError, match="permuted masks"):
        check_mask_order(FavoursMaskZero(), with_step, masks)


def test_position_catches_a_scorer_that_favours_the_centre(stacks):
    with_step, _, masks = stacks
    with pytest.raises(AssertionError, match="off centre"):
        check_position(FavoursCentre(), with_step, masks)


def test_look_ahead_catches_a_scorer_that_adds_the_next_pass(stacks):
    with_step, without_step, masks = stacks
    with pytest.raises(AssertionError, match="later step raises"):
        check_no_raising_look_ahead(LooksAhead(), with_step, without_step, masks, EVENT)


def test_thin_group_catches_a_scorer_that_pools_groups(stacks):
    with_step, _, masks = stacks
    with pytest.raises(AssertionError, match="thin group"):
        check_thin_group(PoolsGroups(), with_step, masks)
