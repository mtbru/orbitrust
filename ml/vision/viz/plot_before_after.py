"""Phase 2 deliverable: 3-panel figure (true-colour before | true-colour after |
false-colour SWIR after) over the Flex plant in Mukachevo.

SWIR false-colour: B12/B8A/B04 — burned areas appear dark red, vegetation green.
"""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from rasterio.warp import transform_bounds
from rasterio.enums import Resampling

S2_DIR = Path("data/raw/mukachevo/s2")
OUT = Path("outputs/mukachevo_before_after.png")
PARCEL = Path("data/labels/flex_mukachevo.geojson")
BUILDINGS = Path("data/labels/flex_mukachevo_buildings.geojson")

BEFORE = S2_DIR / "2025-08-10"
AFTER = S2_DIR / "2025-08-28"


def _read(path: Path) -> tuple[np.ndarray, dict]:
    with rasterio.open(path) as src:
        return src.read(1), {"crs": src.crs, "transform": src.transform, "shape": (src.height, src.width)}


def _read_to_shape(path: Path, ref_meta: dict) -> np.ndarray:
    """Read a band and resample to the reference raster's shape (for 20 m -> 10 m)."""
    with rasterio.open(path) as src:
        return src.read(
            1,
            out_shape=ref_meta["shape"],
            resampling=Resampling.bilinear,
        )


def percentile_stretch(rgb: np.ndarray, p_low=2, p_high=98) -> np.ndarray:
    """Per-channel percentile clip + rescale to [0, 1]."""
    out = np.zeros_like(rgb, dtype=np.float32)
    for c in range(rgb.shape[-1]):
        band = rgb[..., c].astype(np.float32)
        lo, hi = np.percentile(band[band > 0], [p_low, p_high]) if (band > 0).any() else (0, 1)
        out[..., c] = np.clip((band - lo) / (hi - lo + 1e-6), 0, 1)
    return out


def rgb_true_colour(scene_dir: Path) -> tuple[np.ndarray, dict]:
    r, meta = _read(scene_dir / "B04.tif")
    g, _ = _read(scene_dir / "B03.tif")
    b, _ = _read(scene_dir / "B02.tif")
    rgb = np.stack([r, g, b], axis=-1)
    return percentile_stretch(rgb), meta


def rgb_swir(scene_dir: Path) -> tuple[np.ndarray, dict]:
    """B12 / B8A / B04 as R/G/B. B8A and B12 are 20 m -> resampled to 10 m (B04)."""
    r_meta = _read(scene_dir / "B04.tif")[1]
    r = _read_to_shape(scene_dir / "B12.tif", r_meta)
    g = _read_to_shape(scene_dir / "B8A.tif", r_meta)
    b, _ = _read(scene_dir / "B04.tif")
    rgb = np.stack([r, g, b], axis=-1)
    return percentile_stretch(rgb), r_meta


def overlay_vectors(ax, meta: dict) -> None:
    """Project parcel + buildings into the raster CRS and draw their outlines."""
    parcel = gpd.read_file(PARCEL).to_crs(meta["crs"])
    buildings = gpd.read_file(BUILDINGS).to_crs(meta["crs"])
    # Convert raster coords (projected metres) to axis display units via the
    # imshow extent set below.
    parcel.boundary.plot(ax=ax, color="#ff3030", linewidth=1.8)
    buildings.boundary.plot(ax=ax, color="#ffcc00", linewidth=1.2)


def extent_from_meta(meta: dict) -> list[float]:
    h, w = meta["shape"]
    t = meta["transform"]
    minx = t.c
    maxy = t.f
    maxx = minx + t.a * w
    miny = maxy + t.e * h  # t.e is negative
    return [minx, maxx, miny, maxy]


def main() -> None:
    tc_before, meta_b = rgb_true_colour(BEFORE)
    tc_after, meta_a = rgb_true_colour(AFTER)
    swir_after, meta_s = rgb_swir(AFTER)

    fig, axes = plt.subplots(1, 3, figsize=(18, 6.5))

    for ax, img, meta, title in [
        (axes[0], tc_before, meta_b, "Before (2025-08-10)\nTrue colour B04/B03/B02"),
        (axes[1], tc_after,  meta_a, "After (2025-08-28)\nTrue colour B04/B03/B02"),
        (axes[2], swir_after, meta_s, "After (2025-08-28)\nSWIR false colour B12/B8A/B04"),
    ]:
        ax.imshow(img, extent=extent_from_meta(meta), origin="upper")
        overlay_vectors(ax, meta)
        ax.set_title(title, fontsize=11)
        ax.set_xticks([]); ax.set_yticks([])

    fig.suptitle("Flex plant, Mukachevo — Sentinel-2 L2A", fontsize=13, y=1.02)
    fig.tight_layout()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=150, bbox_inches="tight")
    print(f"Saved {OUT}")


if __name__ == "__main__":
    main()
