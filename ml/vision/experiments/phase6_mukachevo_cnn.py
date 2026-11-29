"""Run the full-dataset Siamese CNN on every OSM building in the Mukachevo AOI.

Parallels src.phase6_mukachevo but uses the CNN (outputs/baseline_cnn_full.pt)
instead of the GBM. Produces its own CSV, summary figure, and folium map so
you can compare the two models side-by-side.
"""
from __future__ import annotations

import json
from pathlib import Path

import folium
import geopandas as gpd
import matplotlib as mpl
import matplotlib.colors as mcolors
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
import torch
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.windows import Window
from tqdm import tqdm

from src.baseline_cnn import SiameseChangeNet, PRE_CH, POST_CH
from src.locate_flex import WGS84, elements_to_gdf, overpass

BBOX_PATH = Path("data/labels/flex_mukachevo_bbox.json")
PARCEL_PATH = Path("data/labels/flex_mukachevo.geojson")
MODEL_PATH = Path("outputs/baseline_cnn_full.pt")

S2_BANDS = ["B02", "B03", "B04", "B08", "B8A", "B11", "B12"]
PRE_DIR = Path("data/raw/mukachevo/s2/2025-08-10")
POST_DIR = Path("data/raw/mukachevo/s2/2025-08-28")
S1_PRE = Path("data/raw/mukachevo/s1/pre_mean.tif")
S1_POST = Path("data/raw/mukachevo/s1/post_mean.tif")

OUT_CSV = Path("outputs/phase6_mukachevo_cnn_predictions.csv")
OUT_FIG = Path("outputs/phase6_mukachevo_cnn_summary.png")
OUT_MAP = Path("outputs/phase6_mukachevo_cnn_map.html")

CHIP_PX = 32
TARGET_RES_M = 10.0
EDGE_PAD_M = CHIP_PX * TARGET_RES_M / 2  # 160 m

ESRI_TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
ESRI_ATTR = "Tiles &copy; Esri — Maxar, Earthstar Geographics, GIS User Community"


def fetch_buildings(bbox) -> gpd.GeoDataFrame:
    minx, miny, maxx, maxy = bbox
    q = f"""
    [out:json][timeout:60];
    (
      way["building"]({miny},{minx},{maxy},{maxx});
      relation["building"]({miny},{minx},{maxy},{maxx});
    );
    out geom tags;
    """
    return elements_to_gdf(overpass(q).get("elements", []))


def read_centered(src, x, y, px) -> np.ndarray:
    half = px // 2
    row, col = src.index(x, y)
    res_x = abs(src.transform.a)
    res_y = abs(src.transform.e)
    half_m = half * TARGET_RES_M
    half_cols = int(round(half_m / res_x))
    half_rows = int(round(half_m / res_y))
    win = Window(col - half_cols, row - half_rows, 2 * half_cols, 2 * half_rows)
    return src.read(
        window=win, out_shape=(src.count, px, px),
        resampling=Resampling.bilinear, boundless=True, fill_value=0,
    ).astype(np.float32)


def inside_coverage(x, y, src) -> bool:
    b = src.bounds
    return (x > b.left + EDGE_PAD_M and x < b.right - EDGE_PAD_M
            and y > b.bottom + EDGE_PAD_M and y < b.top - EDGE_PAD_M)


def main() -> None:
    bbox = json.loads(BBOX_PATH.read_text())["bbox_wgs84"]
    bbox = [float(x) for x in bbox]
    print(f"AOI bbox: {bbox}")

    print("Fetching OSM buildings...")
    buildings = fetch_buildings(bbox)
    print(f"  {len(buildings)} buildings fetched.")

    pre_s2 = [rasterio.open(PRE_DIR / f"{b}.tif") for b in S2_BANDS]
    post_s2 = [rasterio.open(POST_DIR / f"{b}.tif") for b in S2_BANDS]
    pre_s1 = rasterio.open(S1_PRE)
    post_s1 = rasterio.open(S1_POST)
    all_srcs = pre_s2 + [pre_s1] + post_s2 + [post_s1]
    transformers = {str(s.crs): Transformer.from_crs(WGS84, s.crs, always_xy=True) for s in all_srcs}

    centroids = buildings.to_crs("EPSG:32634").geometry.centroid.to_crs(WGS84)
    buildings["lon"] = centroids.x
    buildings["lat"] = centroids.y
    parcel = gpd.read_file(PARCEL_PATH)
    buildings["in_flex_parcel"] = buildings.geometry.centroid.within(parcel.geometry.iloc[0])

    def chip_fits(row) -> bool:
        for src in all_srcs:
            x, y = transformers[str(src.crs)].transform(row["lon"], row["lat"])
            if not inside_coverage(x, y, src):
                return False
        return True

    buildings["chip_fits"] = buildings.apply(chip_fits, axis=1)
    kept = buildings[buildings["chip_fits"]].copy().reset_index(drop=True)
    print(f"  {len(kept)} buildings with full-chip coverage")

    print("Extracting chips...")
    chips = np.zeros((len(kept), 18, CHIP_PX, CHIP_PX), dtype=np.float32)
    for i, row in tqdm(kept.iterrows(), total=len(kept)):
        lon, lat = row["lon"], row["lat"]
        for j, src in enumerate(pre_s2):
            x, y = transformers[str(src.crs)].transform(lon, lat)
            chips[i, j] = read_centered(src, x, y, CHIP_PX)[0]
        x, y = transformers[str(pre_s1.crs)].transform(lon, lat)
        chips[i, 7:9] = read_centered(pre_s1, x, y, CHIP_PX)
        for j, src in enumerate(post_s2):
            x, y = transformers[str(src.crs)].transform(lon, lat)
            chips[i, 9 + j] = read_centered(src, x, y, CHIP_PX)[0]
        x, y = transformers[str(post_s1.crs)].transform(lon, lat)
        chips[i, 16:18] = read_centered(post_s1, x, y, CHIP_PX)

    for s in all_srcs:
        s.close()

    # Guard against NaN/inf before normalisation — same fix we used in training.
    chips = np.nan_to_num(chips, nan=0.0, posinf=1e4, neginf=-1e4)

    print("Loading CNN and predicting...")
    ckpt = torch.load(MODEL_PATH, weights_only=False)
    mean = ckpt["mean"].reshape(1, -1, 1, 1).astype(np.float32)
    std = np.maximum(ckpt["std"].reshape(1, -1, 1, 1).astype(np.float32), 1e-3)
    normed = (chips - mean) / std

    model = SiameseChangeNet()
    model.load_state_dict(ckpt["model_state"])
    model.eval()
    with torch.no_grad():
        x = torch.from_numpy(normed).float()
        logits = model(x)
        proba = torch.sigmoid(logits).numpy()
    kept["prob_damage"] = proba

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    kept[[
        "osm_type", "osm_id", "name", "building", "area_m2",
        "lat", "lon", "in_flex_parcel", "prob_damage",
    ]].to_csv(OUT_CSV, index=False)
    print(f"Saved -> {OUT_CSV}")

    flex_rows = kept[kept["in_flex_parcel"]]
    rest = kept[~kept["in_flex_parcel"]]
    print(f"\nFlex parcel ({len(flex_rows)} buildings):")
    print(flex_rows[["area_m2", "prob_damage"]].to_string(index=False))
    print(f"\nRest of town ({len(rest)}):")
    print(f"  mean={rest['prob_damage'].mean():.3f}  median={rest['prob_damage'].median():.3f}  max={rest['prob_damage'].max():.3f}")

    # Summary figure.
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    bins = np.linspace(0, 1, 40)
    axes[0].hist(rest["prob_damage"], bins=bins, alpha=0.7, color="#3bb", label=f"rest of town (n={len(rest)})")
    axes[0].hist(flex_rows["prob_damage"], bins=bins, alpha=0.9, color="#c33", label=f"Flex parcel (n={len(flex_rows)})")
    axes[0].axvline(0.5, color="k", ls=":", lw=1, label="τ=0.5")
    axes[0].set_xlabel("P(damage) — CNN full"); axes[0].set_ylabel("count")
    axes[0].set_title("Mukachevo buildings — CNN full score distribution")
    axes[0].legend()
    axes[1].scatter(rest["area_m2"], rest["prob_damage"], s=8, alpha=0.4, color="#2aa", label="rest of town")
    axes[1].scatter(flex_rows["area_m2"], flex_rows["prob_damage"], s=40, alpha=0.95,
                    color="#c33", label="Flex parcel", edgecolor="k", linewidth=0.6)
    axes[1].set_xscale("log")
    axes[1].set_xlabel("building area (m²)"); axes[1].set_ylabel("P(damage) — CNN full")
    axes[1].set_title("Score vs building area (CNN full)")
    axes[1].legend()
    fig.tight_layout()
    fig.savefig(OUT_FIG, dpi=140, bbox_inches="tight")
    print(f"Saved -> {OUT_FIG}")

    # Folium map.
    cmap = mpl.colormaps["RdYlGn_r"]
    norm = mcolors.Normalize(vmin=0, vmax=1)
    center = [(bbox[1] + bbox[3]) / 2, (bbox[0] + bbox[2]) / 2]
    m = folium.Map(location=center, zoom_start=16, tiles=None)
    folium.TileLayer(ESRI_TILES, attr=ESRI_ATTR, name="Esri Imagery").add_to(m)
    folium.TileLayer("OpenStreetMap", name="OSM").add_to(m)
    for _, row in kept.iterrows():
        color = mcolors.to_hex(cmap(norm(row["prob_damage"])))
        folium.GeoJson(
            row["geometry"].__geo_interface__,
            style_function=lambda _f, c=color: {"color": c, "weight": 1.5, "fillColor": c, "fillOpacity": 0.55},
            tooltip=(f"<b>{row.get('name') or '(unnamed)'}</b><br>osm_id={row['osm_id']}<br>"
                     f"area={row.get('area_m2','?')} m²<br><b>P(damage, CNN)={row['prob_damage']:.3f}</b>"),
        ).add_to(m)
    folium.GeoJson(parcel.to_json(),
        style_function=lambda _f: {"color": "#111", "weight": 2.5, "fillOpacity": 0.0, "dashArray": "6,4"},
        name="Flex parcel").add_to(m)
    folium.LayerControl().add_to(m)
    m.save(OUT_MAP)
    print(f"Saved -> {OUT_MAP}")


if __name__ == "__main__":
    main()
