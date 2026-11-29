"""
Cached rasters of one area as a `scoring.PassStack`.

Reads `cache/rasters/<area>/*.tif` (written by `fetch`) in time order.
Groups are "<satellite>-<relative orbit>", such as "S1A-43".
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import numpy as np

from ..scoring import PassStack
from . import config
from .catalog import Pass
from .fetch import read_raster
from .grid import Grid


def area_dir(area: str) -> Path:
    return config.CACHE_DIR / "rasters" / area


def cached_passes(area: str, include_empty: bool = False) -> list[Pass]:
    """
    Passes with a complete cache entry, in time order. Passes for
    which Sentinel Hub found no scene (`orbits_in_window` 0, all
    no-data, e.g. a box at the swath edge) are left out unless
    `include_empty`.
    """
    out = []
    for meta in sorted(area_dir(area).glob("*_S1*.json")):
        if not meta.with_suffix(".tif").exists():
            continue
        m = json.loads(meta.read_text())
        if include_empty or m.get("orbits_in_window", 1) != 0:
            out.append(Pass.from_dict(m["pass"]))
    return sorted(out, key=lambda p: p.start)


def area_grid(area: str) -> Grid:
    return Grid.from_dict(json.loads((area_dir(area) / "grid.json").read_text()))


def group(p: Pass) -> str:
    return f"{p.platform}-{p.relative_orbit}"


def load_stack(area: str, normal_before: datetime) -> PassStack:
    """
    All cached non-empty passes of an area; `normal` marks passes
    that start before `normal_before` (timezone-aware UTC).
    """
    passes = cached_passes(area)
    if not passes:
        raise FileNotFoundError(f"no cached rasters for {area!r} in {area_dir(area)}")
    arrays = [read_raster(area_dir(area) / f"{p.key}.tif") for p in passes]
    return PassStack(
        times=[p.start for p in passes],
        groups=[group(p) for p in passes],
        normal=[p.start < normal_before for p in passes],
        vv=np.stack([a[0] for a in arrays]),
        vh=np.stack([a[1] for a in arrays]),
    )
