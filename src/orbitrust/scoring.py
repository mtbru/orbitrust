"""
The interface between the engine and anything that scores change.

A scorer turns a stack of Sentinel-1 passes into one change score per
pass and mask; the engine does the rest (rank among patches, brackets,
verdict).

So a classical scorer and a trained network can be swapped and compared
on the same back-test.
See docs/architecture.md.
"""

from __future__ import annotations

from typing import Protocol
from datetime import datetime
from dataclasses import dataclass

import numpy as np

SCORERS = {}


@dataclass
class PassStack:
    """
    All passes of one chip, co-registered, in time order.

    vv and vh hold linear backscatter, shape [passes, rows, cols], 10 m
    pixels, NaN where a pass has no data.

    groups names satellite and relative orbit per pass, such as
    "S1A-43"; a normal is only ever built within one group.

    normal marks the passes of the normal period, which ends 30 days
    before the claimed date.
    A scorer never sees the claimed date.

    s2 is an optional Sentinel-2 L2A observation aligned to each S1
    pass (bands B02, B03, B04, B08, B8A, B11, B12 at 10 m), shape
    [passes, 7, rows, cols]; NaN where no cloud-free observation
    within the alignment window was found.
    s2_cloud marks cloudy or invalid pixels (True = unusable).
    Both default to None; scorers must handle that case.
    """

    times: list[datetime]
    groups: list[str]
    normal: list[bool]
    vv: np.ndarray
    vh: np.ndarray
    s2: np.ndarray | None = None
    s2_cloud: np.ndarray | None = None


class Scorer(Protocol):
    """
    Anything that scores change per pass and mask.

    A scorer may look at later passes, but a change after a pass must
    never raise that pass's score, because brackets and the
    confirmation rule assume it; tests/test_fairness.py checks this.
    """

    name: str

    def score(self, stack: PassStack, masks: np.ndarray) -> np.ndarray:
        """
        Return change scores, shape [passes, masks]; higher is more.

        masks is boolean, shape [masks, rows, cols].
        Mask 0 is the building, the others are same-shaped patches
        around it.

        Score every mask the same way, or the rank means nothing.
        """


def register(cls):
    """Class decorator that makes a scorer available by its name."""
    SCORERS[cls.name] = cls
    return cls


def scorer(name):
    """Create the registered scorer of that name."""
    import orbitrust.scorers  # noqa: F401 — side-effect: populates SCORERS

    if name not in SCORERS:
        raise KeyError(f"unknown scorer {name!r}; known: {sorted(SCORERS)}")
    return SCORERS[name]()
