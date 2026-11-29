"""Phase 3: change-detection baselines on Mukachevo.

Computes four change signals (no training), runs zonal stats across three
masks (Flex buildings, Flex parcel, AOI-minus-parcel), and renders a 6-panel
change-map figure plus a CSV of stats.

Change signals:
  - dNBR = NBR_before - NBR_after, where NBR = (B8A - B12) / (B8A + B12)
  - Change-vector magnitude on reflectance bands (B02/B03/B04/B08/B8A/B11/B12)
  - S1 VV log-ratio in dB = 10·log10(post_mean / pre_mean)
  - S1 VH log-ratio in dB
"""
from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.warp import reproject
from rasterio.transform import array_bounds

S2_DIR = Path("data/raw/mukachevo/s2")
S1_DIR = Path("data/raw/mukachevo/s1")
PARCEL_PATH = Path("data/labels/flex_mukachevo.geojson")
BUILDINGS_PATH = Path("data/labels/flex_mukachevo_buildings.geojson")
AOI_BBOX_PATH = Path("data/labels/flex_mukachevo_bbox.json")

OUT_FIG = Path("outputs/mukachevo_change_maps.png")
OUT_CSV = Path("outputs/mukachevo_change_stats.csv")

BEFORE_DIR = S2_DIR / "2025-08-10"
AFTER_DIR = S2_DIR / "2025-08-28"
# Scene-wide reflectance scale factor for S2 L2A.
S2_SCALE = 10_000.0


def read_band(path: Path, ref_meta: dict | None = None) -> np.ndarray:
    """Read a band, optionally resampled to a reference raster's grid."""
    with rasterio.open(path) as src:
        if ref_meta is None:
            return src.read(1).astype(np.float32) / S2_SCALE
        out = np.zeros(ref_meta["shape"], dtype=np.float32)
        reproject(
            source=rasterio.band(src, 1),
            destination=out,
            src_transform=src.transform,
            src_crs=src.crs,
            dst_transform=ref_meta["transform"],
            dst_crs=ref_meta["crs"],
            resampling=Resampling.bilinear,
        )
        return out / S2_SCALE


def load_s2_stack(scene_dir: Path) -> tuple[dict, dict[str, np.ndarray]]:
    """Load all needed bands, upsampled to the 10 m B04 grid."""
    with rasterio.open(scene_dir / "B04.tif") as src:
        meta = {
            "crs": src.crs,
            "transform": src.transform,
            "shape": (src.height, src.width),
            "bounds": src.bounds,
        }
    bands = {}
    for b in ["B02", "B03", "B04", "B08", "B8A", "B11", "B12"]:
        bands[b] = read_band(scene_dir / f"{b}.tif", meta)
    return meta, bands


def compute_dnbr(before: dict, after: dict) -> np.ndarray:
    def nbr(s: dict) -> np.ndarray:
        num = s["B8A"] - s["B12"]
        den = s["B8A"] + s["B12"] + 1e-6
        return num / den
    return nbr(before) - nbr(after)


def compute_cva(before: dict, after: dict, bands=("B02", "B03", "B04", "B08", "B8A", "B11", "B12")) -> np.ndarray:
    sq = np.zeros_like(before["B04"])
    for b in bands:
        sq = sq + (after[b] - before[b]) ** 2
    return np.sqrt(sq)


def compute_s1_log_ratio() -> tuple[dict, np.ndarray, np.ndarray]:
    """Load S1 pre/post mean σ⁰ and compute 10·log10(post/pre) for VV and VH."""
    with rasterio.open(S1_DIR / "pre_mean.tif") as pre, \
         rasterio.open(S1_DIR / "post_mean.tif") as post:
        meta = {
            "crs": pre.crs,
            "transform": pre.transform,
            "shape": (pre.height, pre.width),
            "bounds": pre.bounds,
        }
        # S1 openEO output: band 1 = VV, band 2 = VH.
        pre_vv = pre.read(1).astype(np.float32)
        pre_vh = pre.read(2).astype(np.float32)
        post_vv = post.read(1).astype(np.float32)
        post_vh = post.read(2).astype(np.float32)

    with np.errstate(divide="ignore", invalid="ignore"):
        lr_vv = 10.0 * np.log10(np.where(pre_vv > 0, post_vv / pre_vv, np.nan))
        lr_vh = 10.0 * np.log10(np.where(pre_vh > 0, post_vh / pre_vh, np.nan))
    return meta, lr_vv, lr_vh


def zonal_stats(arr: np.ndarray, meta: dict, geoms: gpd.GeoSeries) -> dict:
    """Mean/std/count of `arr` under the union of `geoms`, aligned to `meta`."""
    geoms = geoms.to_crs(meta["crs"])
    mask = geometry_mask(
        geoms.geometry, out_shape=meta["shape"],
        transform=meta["transform"], invert=True, all_touched=False,
    )
    vals = arr[mask]
    vals = vals[np.isfinite(vals)]
    if len(vals) == 0:
        return {"n": 0, "mean": np.nan, "std": np.nan, "median": np.nan}
    return {
        "n": int(vals.size),
        "mean": float(vals.mean()),
        "std": float(vals.std()),
        "median": float(np.median(vals)),
    }


def make_aoi_minus_parcel_series(aoi_bbox, parcel: gpd.GeoDataFrame) -> gpd.GeoSeries:
    from shapely.geometry import box
    aoi_poly = box(*aoi_bbox)
    aoi_gdf = gpd.GeoDataFrame({"geometry": [aoi_poly]}, crs="EPSG:4326")
    # Buffer parcel slightly so adjacent damaged pixels don't leak into control.
    parcel_buf = parcel.to_crs("EPSG:32634").buffer(50).to_crs("EPSG:4326")
    diff = aoi_gdf.geometry.iloc[0].difference(parcel_buf.iloc[0])
    return gpd.GeoDataFrame({"geometry": [diff]}, crs="EPSG:4326")


def diverging_plot(ax, arr: np.ndarray, meta: dict, title: str, vlim: float, cmap="RdBu_r"):
    extent_tf = meta["transform"]
    h, w = meta["shape"]
    left, bottom, right, top = array_bounds(h, w, extent_tf)
    im = ax.imshow(arr, extent=[left, right, bottom, top], origin="upper",
                   vmin=-vlim, vmax=vlim, cmap=cmap)
    ax.set_title(title, fontsize=10)
    ax.set_xticks([]); ax.set_yticks([])
    return im


def overlay_vectors(ax, crs, parcel, buildings):
    parcel.to_crs(crs).boundary.plot(ax=ax, color="#111", linewidth=1.6)
    buildings.to_crs(crs).boundary.plot(ax=ax, color="#ffd400", linewidth=1.0)


def main() -> None:
    parcel = gpd.read_file(PARCEL_PATH)
    buildings = gpd.read_file(BUILDINGS_PATH)
    aoi_bbox = json.loads(AOI_BBOX_PATH.read_text())["bbox_wgs84"]
    control = make_aoi_minus_parcel_series(aoi_bbox, parcel)

    print("Loading S2 bands (10 m grid, upsampled from 20 m where needed)...")
    s2_meta, before = load_s2_stack(BEFORE_DIR)
    _,       after  = load_s2_stack(AFTER_DIR)

    print("Computing dNBR + CVA...")
    dnbr = compute_dnbr(before, after)
    cva = compute_cva(before, after)

    print("Computing S1 VV/VH log-ratio (dB)...")
    s1_meta, lr_vv, lr_vh = compute_s1_log_ratio()

    print("\nZonal stats (metric | Flex buildings | Flex parcel | AOI minus parcel):")
    zones = {
        "flex_buildings": buildings,
        "flex_parcel": parcel,
        "aoi_minus_parcel": control,
    }
    metrics = {
        "dNBR (optical burn index)":            (dnbr, s2_meta),
        "CVA (band change magnitude)":          (cva, s2_meta),
        "S1 VV log-ratio (dB)":                 (lr_vv, s1_meta),
        "S1 VH log-ratio (dB)":                 (lr_vh, s1_meta),
    }
    rows = []
    for mname, (arr, meta) in metrics.items():
        row = {"metric": mname}
        for zname, zgdf in zones.items():
            s = zonal_stats(arr, meta, zgdf)
            row[f"{zname}_n"] = s["n"]
            row[f"{zname}_mean"] = s["mean"]
            row[f"{zname}_std"] = s["std"]
            print(
                f"  {mname:40s} | "
                f"{zname:18s} n={s['n']:5d}  mean={s['mean']:+.4f}  std={s['std']:.4f}"
            )
        rows.append(row)
        print()
    df = pd.DataFrame(rows)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_CSV, index=False)
    print(f"Saved stats -> {OUT_CSV}")

    print("\nRendering 2x3 change-map figure...")
    fig, axes = plt.subplots(2, 3, figsize=(16, 10))
    # Panel limits chosen so useful detail dominates.
    dnbr_vlim = max(0.4, float(np.nanpercentile(np.abs(dnbr), 98)))
    cva_vlim = max(0.1, float(np.nanpercentile(cva, 99)))
    lr_vlim = max(3.0, float(np.nanpercentile(np.abs(np.concatenate([lr_vv.flatten(), lr_vh.flatten()])), 98)))

    im = diverging_plot(axes[0, 0], dnbr, s2_meta, "dNBR  (before − after)", dnbr_vlim)
    overlay_vectors(axes[0, 0], s2_meta["crs"], parcel, buildings)
    fig.colorbar(im, ax=axes[0, 0], shrink=0.75)

    im = axes[0, 1].imshow(
        cva, extent=[*array_bounds(s2_meta["shape"][0], s2_meta["shape"][1], s2_meta["transform"])[:2],
                     *array_bounds(s2_meta["shape"][0], s2_meta["shape"][1], s2_meta["transform"])[2:]],
        origin="upper", vmin=0, vmax=cva_vlim, cmap="magma")
    axes[0, 1].set_title("Change-vector magnitude (reflectance)", fontsize=10)
    axes[0, 1].set_xticks([]); axes[0, 1].set_yticks([])
    overlay_vectors(axes[0, 1], s2_meta["crs"], parcel, buildings)
    fig.colorbar(im, ax=axes[0, 1], shrink=0.75)

    # SWIR after as human-readable context.
    with rasterio.open(AFTER_DIR / "B12.tif") as src:
        b12_after_raw = src.read(1).astype(np.float32)
    swir = b12_after_raw / np.nanpercentile(b12_after_raw, 99) if np.nanpercentile(b12_after_raw, 99) > 0 else b12_after_raw
    im = axes[0, 2].imshow(swir, extent=[*array_bounds(b12_after_raw.shape[0], b12_after_raw.shape[1], src.transform)[:2],
                                          *array_bounds(b12_after_raw.shape[0], b12_after_raw.shape[1], src.transform)[2:]],
                           origin="upper", cmap="magma", vmin=0, vmax=1.0)
    axes[0, 2].set_title("S2 B12 (SWIR) after — context", fontsize=10)
    axes[0, 2].set_xticks([]); axes[0, 2].set_yticks([])
    overlay_vectors(axes[0, 2], src.crs, parcel, buildings)

    im = diverging_plot(axes[1, 0], lr_vv, s1_meta, "S1 VV log-ratio (dB)", lr_vlim)
    overlay_vectors(axes[1, 0], s1_meta["crs"], parcel, buildings)
    fig.colorbar(im, ax=axes[1, 0], shrink=0.75)

    im = diverging_plot(axes[1, 1], lr_vh, s1_meta, "S1 VH log-ratio (dB)", lr_vlim)
    overlay_vectors(axes[1, 1], s1_meta["crs"], parcel, buildings)
    fig.colorbar(im, ax=axes[1, 1], shrink=0.75)

    # Blank / legend panel.
    axes[1, 2].axis("off")
    axes[1, 2].text(
        0.02, 0.95,
        "Overlays:\n"
        "  black = Flex parcel\n"
        "  yellow = OSM building footprints\n\n"
        "Legend:\n"
        "  dNBR > 0 → vegetation / roof loss\n"
        "  CVA     → total band-space change\n"
        "  S1 log-ratio < 0 → scattering drop\n"
        "  S1 log-ratio > 0 → scattering rise\n",
        va="top", fontsize=10, family="monospace",
    )

    fig.suptitle("Mukachevo — change detection baselines  (before 2025-08-10 / after 2025-08-28)", fontsize=12, y=1.00)
    fig.tight_layout()
    OUT_FIG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_FIG, dpi=150, bbox_inches="tight")
    print(f"Saved figure -> {OUT_FIG}")


if __name__ == "__main__":
    main()
