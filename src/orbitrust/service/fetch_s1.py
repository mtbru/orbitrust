"""Sentinel-1 RTC fetch via Planetary Computer.

For a bounding box and a time range, returns per-pass VV/VH arrays
reprojected onto a fixed UTM grid, with pass times and groups
(satellite + relative orbit, e.g. "S1A-43") attached. The result
plugs straight into PassStack: the caller only has to flag which
passes are baseline (normal = True for passes before
claimed_date - 30 days).

PC's sentinel-1-rtc is anonymous, no quota, terrain-corrected gamma0
- the same product distribution the vision CNN was trained on.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import NamedTuple

import numpy as np
import planetary_computer as pc
import pystac_client
import rasterio
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.warp import reproject

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
COLLECTION = "sentinel-1-rtc"


@dataclass
class BBox:
    lon_min: float
    lat_min: float
    lon_max: float
    lat_max: float

    def as_tuple(self) -> tuple[float, float, float, float]:
        return (self.lon_min, self.lat_min, self.lon_max, self.lat_max)


class PassReads(NamedTuple):
    times: list[datetime]
    groups: list[str]
    vv: np.ndarray
    vh: np.ndarray
    crs: str
    transform: rasterio.Affine
    rows: int
    cols: int


def _utm_crs(lon: float, lat: float) -> str:
    zone = int((lon + 180.0) // 6) + 1
    hemi = 32600 if lat >= 0 else 32700
    return f"EPSG:{hemi + zone}"


def _target_grid(bbox: BBox, rows: int, cols: int) -> tuple[str, rasterio.Affine]:
    cx = (bbox.lon_min + bbox.lon_max) / 2
    cy = (bbox.lat_min + bbox.lat_max) / 2
    crs = _utm_crs(cx, cy)
    tx = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    xs, ys = tx.transform(
        [bbox.lon_min, bbox.lon_max, bbox.lon_min, bbox.lon_max],
        [bbox.lat_min, bbox.lat_min, bbox.lat_max, bbox.lat_max],
    )
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    transform = from_bounds(minx, miny, maxx, maxy, cols, rows)
    return crs, transform


def _group_tag(props: dict) -> str:
    platform = str(props.get("platform", "")).lower()
    m = re.match(r"sentinel-1([a-z])", platform)
    letter = m.group(1).upper() if m else "?"
    orbit = props.get("sat:relative_orbit", props.get("sentinel:relative_orbit", "?"))
    return f"S1{letter}-{orbit}"


def _read_band(url: str, crs: str, transform: rasterio.Affine, rows: int, cols: int) -> np.ndarray:
    with rasterio.open(url) as src:
        dst = np.full((rows, cols), np.nan, dtype=np.float32)
        reproject(
            source=rasterio.band(src, 1),
            destination=dst,
            src_transform=src.transform,
            src_crs=src.crs,
            dst_transform=transform,
            dst_crs=crs,
            resampling=Resampling.bilinear,
        )
    return dst


def fetch_passes(
    bbox: BBox,
    start: datetime,
    end: datetime,
    rows: int = 300,
    cols: int = 300,
) -> PassReads:
    crs, transform = _target_grid(bbox, rows, cols)

    catalog = pystac_client.Client.open(STAC_URL, modifier=pc.sign_inplace)
    search = catalog.search(
        collections=[COLLECTION],
        bbox=bbox.as_tuple(),
        datetime=f"{start.strftime('%Y-%m-%dT%H:%M:%SZ')}/{end.strftime('%Y-%m-%dT%H:%M:%SZ')}",
    )
    items = sorted(search.item_collection(), key=lambda it: it.properties["datetime"])

    buckets: dict[tuple[str, str], list[tuple[datetime, np.ndarray, np.ndarray]]] = defaultdict(list)
    for item in items:
        if "vv" not in item.assets or "vh" not in item.assets:
            continue
        try:
            vv_arr = _read_band(item.assets["vv"].href, crs, transform, rows, cols)
            vh_arr = _read_band(item.assets["vh"].href, crs, transform, rows, cols)
        except Exception as e:
            print(f"[fetch_s1] skip {item.id}: {e}")
            continue
        t = datetime.fromisoformat(item.properties["datetime"].replace("Z", "+00:00")).replace(tzinfo=None)
        group = _group_tag(item.properties)
        pass_key = (group, t.strftime("%Y-%m-%dT%H:%M"))
        buckets[pass_key].append((t, vv_arr, vh_arr))

    times: list[datetime] = []
    groups: list[str] = []
    vvs: list[np.ndarray] = []
    vhs: list[np.ndarray] = []
    for (group, _), slices in sorted(buckets.items(), key=lambda kv: kv[0][1]):
        slice_times = [s[0] for s in slices]
        vv_stack = np.stack([s[1] for s in slices], axis=0)
        vh_stack = np.stack([s[2] for s in slices], axis=0)
        times.append(min(slice_times))
        groups.append(group)
        vvs.append(np.nanmean(vv_stack, axis=0))
        vhs.append(np.nanmean(vh_stack, axis=0))

    if not vvs:
        return PassReads(
            times=[], groups=[],
            vv=np.zeros((0, rows, cols), dtype=np.float32),
            vh=np.zeros((0, rows, cols), dtype=np.float32),
            crs=crs, transform=transform, rows=rows, cols=cols,
        )

    return PassReads(
        times=times, groups=groups,
        vv=np.stack(vvs, axis=0), vh=np.stack(vhs, axis=0),
        crs=crs, transform=transform, rows=rows, cols=cols,
    )
