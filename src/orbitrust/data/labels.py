"""UNOSAT damage labels (via ETH Zurich, Zenodo record 14811504, CC BY
4.0) for calibration.

Fields per point: unosat_id, date (image date that showed the damage),
damage (1 destroyed, 2 severe, 3 moderate, 4 possible, 6 no visible
damage, ...), layer, gdb, city, aoi, ep, prev_date, prev_damage.
Attribution: UNOSAT; redistributed subsets are treated as CC BY-SA.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import requests
from shapely.geometry import Point, box
from shapely.ops import unary_union

from . import config
from .grid import Grid, to_crs, utm_epsg

ZENODO_URL = "https://zenodo.org/records/14811504/files/unosat_labels.geojson?download=1"
DESTROYED_OR_SEVERE = {1, 2}


def labels_path() -> Path:
    return config.CACHE_DIR / "labels" / "unosat_labels.geojson"


def download(force: bool = False) -> Path:
    path = labels_path()
    if path.exists() and not force:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    r = requests.get(ZENODO_URL, timeout=300, headers={"User-Agent": config.USER_AGENT})
    r.raise_for_status()
    json.loads(r.content)  # must be valid JSON before it is kept
    tmp = path.with_suffix(".part")
    tmp.write_bytes(r.content)
    tmp.replace(path)
    return path


def load(aoi: str | None = None) -> list[dict]:
    """Label points as dicts with `lon`, `lat` and the properties;
    optionally one AOI (e.g. UKR1).
    """
    data = json.loads(download().read_text())
    out = []
    for f in data["features"]:
        p = f["properties"]
        if aoi and p.get("aoi") != aoi:
            continue
        lon, lat = f["geometry"]["coordinates"][:2]
        out.append(dict(p, lon=lon, lat=lat))
    return out


@dataclass
class Cell:
    name: str
    grid: Grid
    n_target: int


def dense_cells(points: list[dict], n: int = 10, size_m: float = 2000.0,
                prefix: str = "cell") -> list[Cell]:
    """The `n` 2 km cells (on a UTM lattice anchored at whole
    kilometres) holding most points.
    """
    lon0 = float(np.median([p["lon"] for p in points]))
    lat0 = float(np.median([p["lat"] for p in points]))
    epsg = utm_epsg(lon0, lat0)
    xy = [to_crs(Point(p["lon"], p["lat"]), 4326, epsg) for p in points]
    keys: dict[tuple[int, int], int] = {}
    for q in xy:
        k = (int(q.x // size_m), int(q.y // size_m))
        keys[k] = keys.get(k, 0) + 1
    top = sorted(keys.items(), key=lambda kv: (-kv[1], kv))[:n]
    return [Cell(f"{prefix}{i:02d}", Grid(epsg, i0 * size_m, j0 * size_m, (i0 + 1) * size_m,
                                         (j0 + 1) * size_m), count)
            for i, ((i0, j0), count) in enumerate(top)]


def hull_utm(points: list[dict], epsg: int):
    return unary_union([to_crs(Point(p["lon"], p["lat"]), 4326, epsg) for p in points]).convex_hull


def control_candidates(hull, epsg: int, min_gap_m: float = 2000.0, size_m: float = 2000.0,
                       max_gap_m: float = 8000.0, step_m: float = 1000.0) -> list[Grid]:
    """2 km boxes whose every point is more than `min_gap_m` and at most
    `max_gap_m` from the hull.
    """
    x0, y0, x1, y1 = hull.bounds
    pad = max_gap_m + size_m
    out = []
    xs = np.arange((x0 - pad) // step_m * step_m, x1 + pad, step_m)
    ys = np.arange((y0 - pad) // step_m * step_m, y1 + pad, step_m)
    for x in xs:
        for y in ys:
            b = box(x, y, x + size_m, y + size_m)
            d = b.distance(hull)
            if min_gap_m < d <= max_gap_m:
                out.append(Grid(epsg, float(x), float(y), float(x + size_m), float(y + size_m)))
    return out


def match_to_buildings(points: list[dict], buildings: list[dict], epsg: int,
                       max_dist_m: float = 10.0) -> list[dict]:
    """Nearest building outline per label within `max_dist_m` (0 if
    inside); None if none.
    """
    import shapely

    geoms = [b["geometry_utm"] for b in buildings]
    tree = shapely.STRtree(geoms) if geoms else None
    out = []
    for p in points:
        q = to_crs(Point(p["lon"], p["lat"]), 4326, epsg)
        hit, dist = None, None
        if tree is not None:
            idx = tree.query(q.buffer(max_dist_m), predicate="intersects")
            if len(idx):
                ds = [geoms[i].distance(q) for i in idx]
                j = int(np.argmin(ds))
                hit, dist = buildings[idx[j]]["osm_id"], float(ds[j])
        out.append({"unosat_id": p.get("unosat_id"), "damage": p.get("damage"),
                    "date": p.get("date"),
                    "prev_damage": p.get("prev_damage"), "prev_date": p.get("prev_date"),
                    "lon": p["lon"], "lat": p["lat"], "osm_id": hit, "distance_m": dist})
    return out
