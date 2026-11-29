"""Sentinel-2 L2A fetch, aligned to an S1 pass timeline.

For each S1 pass at time t, pick the best cloud-free S2 L2A observation
within +/- ALIGN_DAYS and read seven bands over an AOI, cropped and
resampled to a fixed 10 m grid. B11 and B12 are native 20 m and are
resampled bilinear to 10 m on read.

Where no observation qualifies, the corresponding row is NaN and the
cloud mask is all True; the vision scorer falls back to S1-only for
that pass.

CDSE quota: each qualifying S1 pass triggers one product download (via
STAC asset URL with a CDSE bearer token on /vsizip/). Products are
cached under the product id in ORBITRUST_CACHE/s2.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import numpy as np
import planetary_computer as pc
import pystac_client
import rasterio
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.transform import from_bounds as transform_from_bounds
from rasterio.warp import reproject
from rasterio.windows import Window, from_bounds

from orbitrust.service.cdse import CDSEClient

PC_STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
PC_COLLECTION = "sentinel-2-l2a"
ALIGN_DAYS = 7
CLOUD_COVER_MAX = 60.0
S2_BANDS = ("B02", "B03", "B04", "B08", "B8A", "B11", "B12")
SCL_CLOUD_CLASSES = (3, 8, 9, 10)  # shadow, med cloud, high cloud, cirrus


class S2Window(NamedTuple):
    s2: np.ndarray
    cloud: np.ndarray


@dataclass
class BBox:
    lon_min: float
    lat_min: float
    lon_max: float
    lat_max: float

    def as_tuple(self) -> tuple[float, float, float, float]:
        return (self.lon_min, self.lat_min, self.lon_max, self.lat_max)


def _band_asset_key(band: str) -> str:
    return f"{band}_20m" if band in ("B8A", "B11", "B12") else f"{band}_10m"


def _path_in_zip(s3_href: str) -> str:
    before_safe, after_safe = s3_href.split(".SAFE/", 1)
    safe_name = before_safe.rsplit("/", 1)[-1] + ".SAFE"
    return f"{safe_name}/{after_safe}"


def _read_band_window(
    zip_path: Path,
    s3_href: str,
    bbox_wgs84: BBox,
    rows: int,
    cols: int,
) -> np.ndarray:
    vsipath = f"/vsizip/{zip_path}/{_path_in_zip(s3_href)}"
    with rasterio.open(vsipath) as src:
        tx = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
        minx, miny = tx.transform(bbox_wgs84.lon_min, bbox_wgs84.lat_min)
        maxx, maxy = tx.transform(bbox_wgs84.lon_max, bbox_wgs84.lat_max)
        win = from_bounds(minx, miny, maxx, maxy, src.transform)
        win = win.round_offsets().round_lengths()
        win = win.intersection(Window(0, 0, src.width, src.height))
        data = src.read(
            1,
            window=win,
            out_shape=(rows, cols),
            resampling=Resampling.bilinear,
        )
    return data.astype(np.float32)


def _pick_scene(
    client: CDSEClient,
    bbox: BBox,
    center: datetime,
) -> dict | None:
    start = (center - timedelta(days=ALIGN_DAYS)).strftime("%Y-%m-%dT00:00:00Z")
    end = (center + timedelta(days=ALIGN_DAYS)).strftime("%Y-%m-%dT23:59:59Z")
    items = client.search(
        collection="sentinel-2-l2a",
        bbox=bbox.as_tuple(),
        datetime=f"{start}/{end}",
        limit=50,
    )
    items = [
        it for it in items
        if float(it["properties"].get("eo:cloud_cover", 100)) < CLOUD_COVER_MAX
    ]
    if not items:
        return None
    items.sort(key=lambda it: float(it["properties"].get("eo:cloud_cover", 100)))
    return items[0]


def _cache_dir() -> Path:
    base = Path(os.environ.get("ORBITRUST_CACHE", "cache")) / "s2"
    base.mkdir(parents=True, exist_ok=True)
    return base


def fetch_aligned(
    s1_times: list[datetime],
    bbox: BBox,
    rows: int = 300,
    cols: int = 300,
    env_file: Path | None = None,
) -> S2Window:
    n = len(s1_times)
    s2 = np.full((n, len(S2_BANDS), rows, cols), np.nan, dtype=np.float32)
    cloud = np.ones((n, rows, cols), dtype=bool)

    if n == 0:
        return S2Window(s2=s2, cloud=cloud)

    cache = _cache_dir()
    with CDSEClient(env_file=env_file) as client:
        for i, t in enumerate(s1_times):
            item = _pick_scene(client, bbox, t)
            if item is None:
                continue
            zip_path = cache / f"{item['id']}.zip"
            client.download_product(item["id"], zip_path)
            try:
                for b, band in enumerate(S2_BANDS):
                    asset_key = _band_asset_key(band)
                    if asset_key not in item["assets"]:
                        continue
                    href = item["assets"][asset_key]["href"]
                    s2[i, b] = _read_band_window(zip_path, href, bbox, rows, cols)
                scl_key = "SCL_20m"
                if scl_key in item["assets"]:
                    scl = _read_band_window(
                        zip_path, item["assets"][scl_key]["href"], bbox, rows, cols
                    ).astype(np.int16)
                    cloud[i] = np.isin(scl, SCL_CLOUD_CLASSES)
                else:
                    cloud[i] = False
            except Exception as e:
                s2[i] = np.nan
                cloud[i] = True
                print(f"[fetch_s2] pass {i} ({t.date()}) failed: {e}")
    return S2Window(s2=s2, cloud=cloud)


def _read_band_pc(
    url: str, crs: str, transform: rasterio.Affine, rows: int, cols: int, nearest: bool = False
) -> np.ndarray:
    with rasterio.open(url) as src:
        dst = np.full((rows, cols), np.nan, dtype=np.float32)
        reproject(
            source=rasterio.band(src, 1),
            destination=dst,
            src_transform=src.transform,
            src_crs=src.crs,
            dst_transform=transform,
            dst_crs=crs,
            resampling=Resampling.nearest if nearest else Resampling.bilinear,
        )
    return dst


def fetch_aligned_pc(
    s1_times: list[datetime],
    chip,
    rows: int | None = None,
    cols: int | None = None,
) -> S2Window:
    """S2 aligned to S1 times via Planetary Computer; anonymous, no quota.

    Reads S2 bands directly from COG assets; dedupes by item id so each
    S2 scene is read once even if multiple S1 passes point at it.
    """
    rows = rows or chip.size_px
    cols = cols or chip.size_px
    crs = f"EPSG:{chip.epsg}"
    transform = transform_from_bounds(
        chip.west, chip.south,
        chip.west + chip.side_m, chip.south + chip.side_m,
        cols, rows,
    )

    n = len(s1_times)
    s2 = np.full((n, len(S2_BANDS), rows, cols), np.nan, dtype=np.float32)
    cloud = np.ones((n, rows, cols), dtype=bool)
    if n == 0:
        return S2Window(s2=s2, cloud=cloud)

    bbox = chip.bounds_lonlat() if hasattr(chip, "bounds_lonlat") else None
    if bbox is None:
        raise RuntimeError("chip must expose bounds_lonlat()")

    overall_start = min(s1_times) - timedelta(days=ALIGN_DAYS)
    overall_end = max(s1_times) + timedelta(days=ALIGN_DAYS)
    catalog = pystac_client.Client.open(PC_STAC_URL, modifier=pc.sign_inplace)
    items = list(catalog.search(
        collections=[PC_COLLECTION],
        bbox=tuple(bbox),
        datetime=f"{overall_start.strftime('%Y-%m-%dT%H:%M:%SZ')}/{overall_end.strftime('%Y-%m-%dT%H:%M:%SZ')}",
    ).item_collection())
    items = [it for it in items
             if float(it.properties.get("eo:cloud_cover", 100)) < CLOUD_COVER_MAX]
    if not items:
        return S2Window(s2=s2, cloud=cloud)

    item_times = {
        it.id: datetime.fromisoformat(it.properties["datetime"].replace("Z", "+00:00")).replace(tzinfo=None)
        for it in items
    }
    items_by_id = {it.id: it for it in items}

    used: dict[str, list[int]] = {}
    for i, t in enumerate(s1_times):
        t_naive = t.replace(tzinfo=None) if t.tzinfo else t
        best = None
        best_dt = None
        for item_id, it_t in item_times.items():
            dt = abs((it_t - t_naive).total_seconds())
            if best is None or dt < best_dt:
                best = item_id
                best_dt = dt
        if best is not None and best_dt <= ALIGN_DAYS * 86400:
            used.setdefault(best, []).append(i)

    for item_id, s1_indices in used.items():
        item = items_by_id[item_id]
        try:
            bands = [
                _read_band_pc(item.assets[b].href, crs, transform, rows, cols)
                for b in S2_BANDS if b in item.assets
            ]
            if len(bands) != len(S2_BANDS):
                continue
            bands_arr = np.stack(bands, axis=0)
            scl = _read_band_pc(item.assets["SCL"].href, crs, transform, rows, cols, nearest=True)
            cloud_arr = np.isin(scl.astype(np.int16), SCL_CLOUD_CLASSES)
        except Exception as e:
            print(f"[fetch_s2_pc] {item_id}: {e}")
            continue
        for idx in s1_indices:
            s2[idx] = bands_arr
            cloud[idx] = cloud_arr

    return S2Window(s2=s2, cloud=cloud)
