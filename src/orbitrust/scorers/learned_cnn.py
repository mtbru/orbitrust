"""
Learned scorers on departure windows (orbitrust.learned).

cnn_c12 was trained with UNOSAT classes 1 and 2 as positives, cnn_c14
with classes 1 to 4; everything else is the same (ml/learned/).
Per pass and mask: the window of signed departures around the mask's
centre cell, scored by the network; NaN where the pass's group has no
normal (thin) or the centre has no data.
"""

from pathlib import Path

import numpy as np
from scipy.stats import rankdata

from orbitrust import config
from orbitrust.scoring import register
from orbitrust.scorers import classical

try:
    from orbitrust import learned
except ImportError:  # torch is optional (requirements-ml.txt)
    learned = None

WEIGHTS = Path(__file__).resolve().parents[3] / "ml" / "weights"


def mask_centres(masks):
    """
    Row and column of each mask's centre cell; masks come in pixels.
    """
    k = config.CELL_PIXELS
    rows = []
    cols = []
    for mask in masks:
        found_rows, found_cols = np.nonzero(mask)
        if len(found_rows) == 0:
            rows.append(mask.shape[0] // (2 * k))
            cols.append(mask.shape[1] // (2 * k))
            continue
        rows.append(int(found_rows.mean() // k))
        cols.append(int(found_cols.mean() // k))
    return rows, cols


class CnnDeparture:
    """A network over departure windows; subclasses set the weights."""

    name = "cnn"
    weights = ""
    channels = 2
    magnitude = False

    def __init__(self):
        if learned is None:
            raise ImportError(f"{self.name} needs torch (requirements-ml.txt)")
        path = WEIGHTS / self.weights
        if not path.exists():
            raise FileNotFoundError(f"{self.name}: weights missing at {path}")
        self.net = learned.load(path, self.channels, self.magnitude)

    def maps(self, stack):
        key = classical.cache_key("departure_cells", stack)
        found = classical.recall(key, stack)
        if found is not None:
            return found
        return classical.remember(key, stack, learned.departure_cells(stack))

    def score(self, stack, masks):
        maps = self.maps(stack)
        rows, cols = mask_centres(masks)
        batch = learned.windows(maps, rows, cols)
        passes, count = batch.shape[:2]
        scores = learned.predict(self.net, batch.reshape(passes * count, *batch.shape[2:]))
        scores = scores.reshape(passes, count).astype(float)
        return np.where(learned.centre_known(maps, rows, cols), scores, np.nan)


@register
class CnnC12(CnnDeparture):
    """Trained with UNOSAT classes 1 and 2 (destroyed, severe)."""

    name = "cnn_c12"
    weights = "cnn_c12.pt"


@register
class CnnC14(CnnDeparture):
    """Trained with UNOSAT classes 1 to 4 (destroyed to possible)."""

    name = "cnn_c14"
    weights = "cnn_c14.pt"


@register
class CnnSize(CnnDeparture):
    """
    Classes 1 and 2, with the size of the change and synthetic steps.
    """

    name = "cnn_s1_size"
    weights = "cnn_s1_size.pt"
    magnitude = True


def mask_ranks(scores):
    """
    Per pass, each mask's rank among the masks with a score, in (0, 1].

    Ties share their mean rank; NaN stays NaN.
    """
    out = np.full(scores.shape, np.nan)
    for row, values in enumerate(scores):
        known = ~np.isnan(values)
        if known.any():
            out[row, known] = rankdata(values[known]) / known.sum()
    return out


@register
class DepartureCnn:
    """
    The mean of the departure rank and the cnn_c12 rank per pass.

    Ranks are taken among the masks of the same pass, so the two
    scales need no calibration; NaN where either scorer has none.
    """

    name = "departure_cnn"

    def __init__(self):
        self.departure = classical.Departure()
        self.cnn = CnnC12()

    def score(self, stack, masks):
        first = mask_ranks(self.departure.score(stack, masks))
        second = mask_ranks(self.cnn.score(stack, masks))
        return (first + second) / 2
