"""Phase 4: build the training dataset.

For every positive (UNOSAT point with damage in {3,4,5}) and every sampled
negative (OSM building >50 m from any UNOSAT point), extract a 32×32 chip at
10 m from the AOI's pre and post stacks:

  pre  : [s2_B02, s2_B03, s2_B04, s2_B08, s2_B8A, s2_B11, s2_B12, s1_VV, s1_VH]
  post : [s2_B02, s2_B03, s2_B04, s2_B08, s2_B8A, s2_B11, s2_B12, s1_VV, s1_VH]

Stacked along channel dim (pre first, post second) -> 18 channels total.

Values stored raw:
  S2: reflectance scaled 0..10000 (L2A convention), float32
  S1: linear σ⁰, float32
"""
from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import zarr
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.windows import Window

from src.aoi_config import MVP_AOIS

AOIS_PATH = Path("data/labels/unosat/unosat_aois.geojson")
LABELS_PATH = Path("data/labels/unosat/unosat_labels.geojson")
NEGS_DIR = Path("data/labels/aoi_buildings")
IMG_ROOT = Path("data/raw/aoi")

OUT_ZARR = Path("data/processed/chips.zarr")
OUT_CSV = Path("data/processed/chips_index.csv")

CHIP_PX = 32
TARGET_RES_M = 10.0
CHANNELS = [
    "pre_B02", "pre_B03", "pre_B04", "pre_B08", "pre_B8A", "pre_B11", "pre_B12",
    "pre_VV", "pre_VH",
    "post_B02", "post_B03", "post_B04", "post_B08", "post_B8A", "post_B11", "post_B12",
    "post_VV", "post_VH",
]
# Max negatives per AOI, capped at 2× positives in that AOI.
MAX_NEG_RATIO = 2


def open_rasters(aoi: str):
    d = IMG_ROOT / aoi
    return (
        rasterio.open(d / "s2_pre.tif"),
        rasterio.open(d / "s1_pre.tif"),
        rasterio.open(d / "s2_post.tif"),
        rasterio.open(d / "s1_post.tif"),
    )


def _read_centered(src: rasterio.DatasetReader, x: float, y: float, px: int) -> np.ndarray:
    """Read a px×px window centered on the projected coord (x,y).

    If the raster resolution is coarser than 10 m (S1 is sometimes 20 m), request
    out_shape=(bands, px, px) so bilinear resampling gives us the target 10 m grid.
    """
    half = px // 2
    # Native-resolution pixel of the centre.
    row, col = src.index(x, y)
    # Compute a window at *native* resolution that corresponds to px*10 m on the ground,
    # irrespective of the raster's own resolution. res_x = pixel width (metres).
    res_x = abs(src.transform.a)
    res_y = abs(src.transform.e)
    half_m = half * TARGET_RES_M
    half_cols = int(round(half_m / res_x))
    half_rows = int(round(half_m / res_y))
    win = Window(col - half_cols, row - half_rows, 2 * half_cols, 2 * half_rows)
    data = src.read(
        window=win,
        out_shape=(src.count, px, px),
        resampling=Resampling.bilinear,
        boundless=True,
        fill_value=0,
    )
    return data.astype(np.float32)


def extract_chip(
    srcs, xy_wgs: tuple[float, float], crs_to: dict[str, Transformer]
) -> np.ndarray | None:
    """Build an 18×32×32 chip from the four rasters."""
    s2_pre, s1_pre, s2_post, s1_post = srcs
    bands = []
    for src in (s2_pre, s1_pre, s2_post, s1_post):
        tx = crs_to[str(src.crs)]
        x, y = tx.transform(*xy_wgs)
        data = _read_centered(src, x, y, CHIP_PX)
        if data.shape != (src.count, CHIP_PX, CHIP_PX):
            return None
        bands.append(data)
    chip = np.concatenate(bands, axis=0)
    if chip.shape[0] != len(CHANNELS):
        return None
    return chip


def build_for_aoi(aoi: str):
    labels = gpd.read_file(LABELS_PATH)
    labels = labels[labels["aoi"] == aoi]
    pos = labels[labels["damage"].isin([3, 4, 5])].copy()
    pos["label"] = 1
    pos["source"] = "unosat"
    pos["id"] = pos["unosat_id"].astype(str)
    pos["damage_class"] = pos["damage"]

    negs_path = NEGS_DIR / f"{aoi}_negatives.geojson"
    if not negs_path.exists():
        print(f"  {aoi}: no negatives file ({negs_path}), skipping")
        return None
    negs = gpd.read_file(negs_path)
    # Use building centroids as reference points.
    negs = negs.copy()
    negs["geometry"] = negs.geometry.centroid
    n_neg = min(len(negs), MAX_NEG_RATIO * len(pos))
    negs = negs.sample(n=n_neg, random_state=42).reset_index(drop=True)
    negs["label"] = 0
    negs["source"] = "osm"
    negs["id"] = "osm_" + negs.get("osm_id", pd.Series(range(len(negs)))).astype(str)
    negs["damage_class"] = -1

    print(f"  {aoi}: {len(pos):,} positives + {len(negs):,} negatives")
    return pd.concat([
        pos[["id", "source", "label", "damage_class", "geometry"]].assign(aoi=aoi,
            city=pos["city"].fillna("")),
        negs[["id", "source", "label", "damage_class", "geometry"]].assign(aoi=aoi, city=""),
    ], ignore_index=True)


def main() -> None:
    frames = []
    for aoi in MVP_AOIS:
        f = build_for_aoi(aoi)
        if f is not None:
            frames.append(f)
    if not frames:
        raise SystemExit("No AOI data available. Run fetch_aoi_imagery + osm_negatives first.")
    full = pd.concat(frames, ignore_index=True).reset_index(drop=True)
    full["lon"] = full.geometry.x
    full["lat"] = full.geometry.y

    OUT_ZARR.parent.mkdir(parents=True, exist_ok=True)
    root = zarr.open(str(OUT_ZARR), mode="w")
    chips = root.create_dataset(
        "chips",
        shape=(len(full), len(CHANNELS), CHIP_PX, CHIP_PX),
        chunks=(128, len(CHANNELS), CHIP_PX, CHIP_PX),
        dtype="float32",
    )
    root.attrs["channels"] = CHANNELS
    root.attrs["chip_px"] = CHIP_PX
    root.attrs["target_res_m"] = TARGET_RES_M

    # Open one rasterio handle per AOI, cache CRS transformers.
    writer_idx = 0
    failed = 0
    for aoi in MVP_AOIS:
        aoi_rows = full[full["aoi"] == aoi]
        if aoi_rows.empty:
            continue
        srcs = open_rasters(aoi)
        crs_to = {
            str(src.crs): Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
            for src in srcs
        }
        print(f"\n{aoi}: extracting {len(aoi_rows):,} chips...")
        for gi, row in aoi_rows.iterrows():
            chip = extract_chip(srcs, (row["lon"], row["lat"]), crs_to)
            if chip is None:
                failed += 1
                continue
            chips[writer_idx] = chip
            writer_idx += 1
        for s in srcs:
            s.close()

    print(f"\n{writer_idx:,} chips written  ({failed} failed)")
    # Trim trailing zeros in zarr by recording the actual count.
    root.attrs["n_valid"] = writer_idx

    # Index CSV — ordered to match chip array.
    idx = full.iloc[:writer_idx][["id", "aoi", "city", "lat", "lon", "label", "damage_class", "source"]]
    idx.insert(0, "chip_idx", range(len(idx)))
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    idx.to_csv(OUT_CSV, index=False)
    print(f"Saved zarr -> {OUT_ZARR}")
    print(f"Saved index -> {OUT_CSV}")


if __name__ == "__main__":
    main()
