"""
Classical scorers: how far a pass departs from its group's normal.

departure is the baseline: 30 m cells averaged
in linear power, median and spread per cell over the normal passes of
the group, the larger departure of VV and VH, and the mean of the top
quarter of the cells in a mask.

The other scorers change one of these choices each, so the back-test
shows which choice matters.
Passes in the normal period are compared with a normal that leaves
them out.
"""

import weakref
import warnings

import numpy as np

from orbitrust import cells, config
from orbitrust.scoring import register

MAD_SCALE = 1.4826
MASK_BLOCK = 64
CACHE_SIZE = 6

map_cache = {}


def cache_key(name, stack):
    """Maps depend only on the stack; reuse them for every mask."""
    return (name, id(stack), len(stack.times), stack.times[0] if stack.times else None)


def recall(key, stack):
    """The cached maps of exactly this stack, or None."""
    entry = map_cache.get(key)
    if entry is None or entry[0]() is not stack:
        return None
    return entry[1]


def remember(key, stack, value):
    if len(map_cache) >= CACHE_SIZE:
        map_cache.pop(next(iter(map_cache)))
    map_cache[key] = [weakref.ref(stack), value]
    return value


def neighbourhood(values, radius, how):
    """
    Mean or median over the (2 radius + 1) square around each cell.

    values has the cells in its last two axes; NaN cells are skipped.
    """
    if radius == 0:
        return values
    rows, cols = values.shape[-2:]
    pad = [[0, 0]] * (values.ndim - 2) + [[radius, radius], [radius, radius]]
    padded = np.pad(values, pad, constant_values=np.nan)
    shifted = np.stack(
        [
            padded[..., dy : dy + rows, dx : dx + cols]
            for dy in range(2 * radius + 1)
            for dx in range(2 * radius + 1)
        ]
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        if how == "median":
            return np.nanmedian(shifted, axis=0)
        return np.nanmean(shifted, axis=0)


def normal_stats(values, robust, pool=0, spread_how=None):
    """
    Centre and spread per cell over the passes in axis 0.

    robust picks median and MAD, otherwise mean and standard deviation;
    spread_how ("mad" or "std") overrides the spread alone.
    With pool above 0 the spread is the median spread of the cells
    within that many cells, which is steadier when a group has few
    passes.
    """
    spread_how = spread_how or ("mad" if robust else "std")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        median = np.nanmedian(values, axis=0)
        centre = median if robust else np.nanmean(values, axis=0)
        if spread_how == "mad":
            spread = MAD_SCALE * np.nanmedian(np.abs(values - median), axis=0)
        else:
            spread = np.nanstd(values, axis=0, ddof=1)

    spread = neighbourhood(spread, pool, "median")
    return centre, np.maximum(spread, config.SPREAD_FLOOR_DB)


def group_departures(values, groups, normal, robust=True, normalise=True, pool=0, spread_how=None):
    """
    Departure of every pass from the normal of its group.

    values has shape [passes, rows, cols] in dB.
    Groups with fewer normal passes than MIN_NORMAL_PASSES give NaN.
    """
    out = np.full(values.shape, np.nan)
    groups = np.asarray(groups)
    normal = np.asarray(normal, dtype=bool)

    for group in np.unique(groups):
        members = np.flatnonzero(groups == group)
        base = members[normal[members]]
        if len(base) < config.MIN_NORMAL_PASSES:
            continue

        centre, spread = normal_stats(values[base], robust, pool, spread_how)
        for index in members:
            if normal[index]:
                own = values[base[base != index]]
                own_centre, own_spread = normal_stats(own, robust, pool, spread_how)
            else:
                own_centre, own_spread = centre, spread
            difference = values[index] - own_centre
            out[index] = difference / own_spread if normalise else difference

    return out


def normal_shift(values, groups, normal):
    """
    How far the late half of each group's normal moved from the early
    half.

    The two medians are compared in units of the spread within the
    halves, which a step inside the normal does not inflate.
    The result is the mean over groups, NaN where no group qualifies.
    """
    groups = np.asarray(groups)
    normal = np.asarray(normal, dtype=bool)
    shifts = []
    for group in np.unique(groups):
        base = np.flatnonzero((groups == group) & normal)
        if len(base) < config.MIN_NORMAL_PASSES:
            continue

        early, late = base[: len(base) // 2], base[len(base) // 2 :]
        early_centre, early_spread = normal_stats(values[early], True)
        late_centre, late_spread = normal_stats(values[late], True)
        spread = np.sqrt((early_spread**2 + late_spread**2) / 2)
        shifts.append((late_centre - early_centre) / spread)

    if not shifts:
        return np.full(values.shape[1:], np.nan)
    return np.mean(shifts, axis=0)


def shift_map(stack):
    """The larger normal shift of VV and VH per cell."""
    key = cache_key("normal_shift", stack)
    if recall(key, stack) is not None:
        return recall(key, stack)

    vv = normal_shift(cells.to_cells(stack.vv), stack.groups, stack.normal)
    vh = normal_shift(cells.to_cells(stack.vh), stack.groups, stack.normal)
    return remember(key, stack, np.fmax(np.abs(vv), np.abs(vh)))


def combine(vv, vh, how):
    """One departure per cell from the VV and VH departures."""
    if how == "max":
        return np.fmax(np.abs(vv), np.abs(vh))
    if how == "rss":
        return np.sqrt((vv**2 + vh**2) / 2)
    if how == "drop":
        return np.clip(np.fmax(-vv, -vh), 0, None)
    if how == "vv":
        return np.abs(vv)
    raise ValueError(f"unknown combination {how!r}")


def to_db(power):
    return 10 * np.log10(np.maximum(power, cells.DB_FLOOR))


def cell_max_db(power):
    """The brightest pixel of each 3 by 3 cell, in dB."""
    k = config.CELL_PIXELS
    rows, cols = power.shape[-2] // k, power.shape[-1] // k
    blocks = power[..., : rows * k, : cols * k].reshape(*power.shape[:-2], rows, k, cols, k)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        return to_db(np.nanmax(blocks, axis=(-3, -1)))


def masks_on(maps, masks):
    """The pixel masks at the resolution of the departure maps."""
    if maps.shape[-2:] == masks.shape[-2:]:
        return masks
    k = masks.shape[-1] // maps.shape[-1]
    return masks[:, k // 2 :: k, k // 2 :: k]


def top_mean(maps, masks, share):
    """
    Mean of the top share of each mask's values, per pass.

    maps has shape [passes, rows, cols], masks [masks, rows, cols].
    NaN values are skipped; a mask with no values gives NaN.
    """
    flat = maps.reshape(len(maps), -1)
    flat = np.where(np.isnan(flat), -np.inf, flat)
    masks = masks.reshape(len(masks), -1)
    sizes = masks.sum(axis=1)
    out = np.full((len(maps), len(masks)), np.nan)

    for size in np.unique(sizes[sizes > 0]):
        chosen = np.flatnonzero(sizes == size)
        top = max(1, int(np.ceil(share * size)))
        for start in range(0, len(chosen), MASK_BLOCK):
            block = chosen[start : start + MASK_BLOCK]
            index = np.array([np.flatnonzero(masks[m]) for m in block])
            values = -np.sort(-flat[:, index], axis=2)[:, :, :top]
            values = np.where(np.isinf(values), np.nan, values)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", category=RuntimeWarning)
                out[:, block] = np.nanmean(values, axis=2)

    return out


class Classical:
    """A departure scorer; subclasses set the choices below."""

    name = "classical"
    level = "cell"
    robust = True
    normalise = True
    how = "max"
    share = config.TOP_SHARE
    pool = 0
    smooth = 0
    spread_how = None

    def values(self, power):
        if self.level == "cell":
            return cells.to_cells(power)
        if self.level == "bright":
            return cell_max_db(power)
        return to_db(power)

    def maps(self, stack):
        """Departure per pass and cell (or pixel), NaN where unknown."""
        key = cache_key(self.name, stack)
        if recall(key, stack) is not None:
            return recall(key, stack)

        vv = group_departures(
            self.values(stack.vv),
            stack.groups,
            stack.normal,
            self.robust,
            self.normalise,
            self.pool,
            self.spread_how,
        )
        vh = group_departures(
            self.values(stack.vh),
            stack.groups,
            stack.normal,
            self.robust,
            self.normalise,
            self.pool,
            self.spread_how,
        )
        combined = neighbourhood(combine(vv, vh, self.how), self.smooth, "mean")
        return remember(key, stack, combined)

    def score(self, stack, masks):
        maps = self.maps(stack)
        return top_mean(maps, masks_on(maps, masks), self.share)


@register
class Departure(Classical):
    """The baseline scorer."""

    name = "departure"


@register
class DepartureAll(Classical):
    """All cells of the mask instead of the top quarter."""

    name = "departure_all"
    share = 1.0


@register
class DepartureMeanStd(Classical):
    """Mean and standard deviation instead of median and MAD."""

    name = "departure_meanstd"
    robust = False


@register
class LogRatio(Classical):
    """The change in dB, not divided by the spread."""

    name = "logratio"
    normalise = False


@register
class DepartureRss(Classical):
    """VV and VH combined as root mean square instead of the larger."""

    name = "departure_rss"
    how = "rss"


@register
class DepartureDrop(Classical):
    """Only a drop in backscatter counts."""

    name = "departure_drop"
    how = "drop"


@register
class DepartureVv(Classical):
    """VV only."""

    name = "departure_vv"
    how = "vv"


@register
class BrightLoss(Classical):
    """The brightest pixel per cell: strong corner reflections."""

    name = "bright"
    level = "bright"


@register
class PixelDeparture(Classical):
    """Departures per 10 m pixel, no averaging into cells first."""

    name = "pixel"
    level = "pixel"


@register
class DepartureSmooth(Classical):
    """Departures averaged over 3 by 3 cells (90 m) before scoring."""

    name = "departure_smooth"
    smooth = 1


@register
class DeparturePooled(Classical):
    """The spread pooled as the median over 3 by 3 cells."""

    name = "departure_pooled"
    pool = 1


@register
class DepartureHalf(Classical):
    """The top half of the mask's cells instead of the top quarter."""

    name = "departure_half"
    share = 0.5


@register
class DepartureMedianStd(Classical):
    """Median as the centre, standard deviation as the spread."""

    name = "departure_medstd"
    spread_how = "std"


@register
class DepartureMeanMad(Classical):
    """Mean as the centre, MAD as the spread."""

    name = "departure_meanmad"
    robust = False
    spread_how = "mad"
