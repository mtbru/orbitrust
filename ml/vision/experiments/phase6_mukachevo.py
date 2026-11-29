"""Phase 6: run the trained GBM on every OSM building in the Mukachevo AOI.

Uses the Phase 2 before/after imagery (S2 2025-08-10 / 2025-08-28, S1 means).
Deliverable: prediction map + score distribution for Flex vs the rest of town,
plus an honest write-up on failure modes if any.

Chip layout matches Phase 4 exactly (18 channels, 32×32 @ 10 m).
"""
from __future__ import annotations

import json
from pathlib import Path

import folium
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from joblib import load
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.windows import Window
from tqdm import tqdm

from src.baseline_gbm import chip_features
from src.locate_flex import WGS84, elements_to_gdf, overpass

BBOX_PATH = Path("data/labels/flex_mukachevo_bbox.json")
PARCEL_PATH = Path("data/labels/flex_mukachevo.geojson")
MODEL_PATH = Path("outputs/baseline_gbm.joblib")

S2_BANDS = ["B02", "B03", "B04", "B08", "B8A", "B11", "B12"]
PRE_DIR = Path("data/raw/mukachevo/s2/2025-08-10")
POST_DIR = Path("data/raw/mukachevo/s2/2025-08-28")
S1_PRE = Path("data/raw/mukachevo/s1/pre_mean.tif")
S1_POST = Path("data/raw/mukachevo/s1/post_mean.tif")

OUT_CSV = Path("outputs/phase6_mukachevo_predictions.csv")
OUT_FIG = Path("outputs/phase6_mukachevo_summary.png")
OUT_MAP = Path("outputs/phase6_mukachevo_map.html")

CHIP_PX = 32
TARGET_RES_M = 10.0
# Hard cap on distance from raster edge so the chip never samples padding.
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


def read_centered(src, x: float, y: float, px: int) -> np.ndarray:
    half = px // 2
    row, col = src.index(x, y)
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
        boundless=True, fill_value=0,
    )
    return data.astype(np.float32)


def open_sources():
    pre_s2 = [rasterio.open(PRE_DIR / f"{b}.tif") for b in S2_BANDS]
    post_s2 = [rasterio.open(POST_DIR / f"{b}.tif") for b in S2_BANDS]
    pre_s1 = rasterio.open(S1_PRE)
    post_s1 = rasterio.open(S1_POST)
    return pre_s2, pre_s1, post_s2, post_s1


def inside_coverage(x: float, y: float, src) -> bool:
    """True iff (x, y) in src.crs is far enough from any raster edge for a full chip."""
    b = src.bounds
    return (x > b.left + EDGE_PAD_M and x < b.right - EDGE_PAD_M
            and y > b.bottom + EDGE_PAD_M and y < b.top - EDGE_PAD_M)


def main() -> None:
    bbox = json.loads(BBOX_PATH.read_text())["bbox_wgs84"]
    bbox = [float(x) for x in bbox]
    print(f"Mukachevo AOI bbox (WGS84): {bbox}")

    print("\nFetching OSM buildings in AOI...")
    buildings = fetch_buildings(bbox)
    if buildings.empty:
        raise SystemExit("No OSM buildings in AOI.")
    print(f"  {len(buildings)} buildings fetched.")

    pre_s2, pre_s1, post_s2, post_s1 = open_sources()
    all_srcs = pre_s2 + [pre_s1] + post_s2 + [post_s1]
    # One transformer per distinct raster CRS.
    transformers = {str(s.crs): Transformer.from_crs(WGS84, s.crs, always_xy=True) for s in all_srcs}

    # Centroid -> coverage check.
    parcel = gpd.read_file(PARCEL_PATH)
    centroids = buildings.to_crs("EPSG:32634").geometry.centroid.to_crs(WGS84)
    buildings["lon"] = centroids.x
    buildings["lat"] = centroids.y
    buildings["in_flex_parcel"] = buildings.geometry.centroid.within(parcel.geometry.iloc[0])

    # Keep only buildings whose chip fits inside every source raster.
    def chip_fits(row) -> bool:
        for src in all_srcs:
            tx = transformers[str(src.crs)]
            x, y = tx.transform(row["lon"], row["lat"])
            if not inside_coverage(x, y, src):
                return False
        return True

    buildings["chip_fits"] = buildings.apply(chip_fits, axis=1)
    kept = buildings[buildings["chip_fits"]].copy().reset_index(drop=True)
    dropped = len(buildings) - len(kept)
    print(f"  {len(kept)} buildings have a full chip inside coverage ({dropped} dropped near edge).")

    # Extract chips + features.
    print("Extracting chips and computing features...")
    feats = []
    for _, row in tqdm(kept.iterrows(), total=len(kept)):
        chip = np.zeros((18, CHIP_PX, CHIP_PX), dtype=np.float32)
        lon, lat = row["lon"], row["lat"]
        for i, src in enumerate(pre_s2):
            x, y = transformers[str(src.crs)].transform(lon, lat)
            chip[i] = read_centered(src, x, y, CHIP_PX)[0]
        x, y = transformers[str(pre_s1.crs)].transform(lon, lat)
        chip[7:9] = read_centered(pre_s1, x, y, CHIP_PX)
        for i, src in enumerate(post_s2):
            x, y = transformers[str(src.crs)].transform(lon, lat)
            chip[9 + i] = read_centered(src, x, y, CHIP_PX)[0]
        x, y = transformers[str(post_s1.crs)].transform(lon, lat)
        chip[16:18] = read_centered(post_s1, x, y, CHIP_PX)
        feats.append(chip_features(chip))

    for src in all_srcs:
        src.close()

    X = pd.DataFrame(feats)
    X.replace([np.inf, -np.inf], np.nan, inplace=True)

    print("\nLoading trained GBM and predicting...")
    bundle = load(MODEL_PATH)
    clf = bundle["model"]
    feature_names = bundle["feature_names"]
    # Realign columns in case feature order differs.
    X = X.reindex(columns=feature_names)
    proba = clf.predict_proba(X.to_numpy())[:, 1]
    kept["prob_damage"] = proba

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    kept[[
        "osm_type", "osm_id", "name", "building", "area_m2",
        "lat", "lon", "in_flex_parcel", "prob_damage",
    ]].to_csv(OUT_CSV, index=False)
    print(f"Saved predictions -> {OUT_CSV}")

    # Summary stats.
    flex_rows = kept[kept["in_flex_parcel"]]
    rest_rows = kept[~kept["in_flex_parcel"]]
    print()
    print(f"Flex parcel buildings (n={len(flex_rows)}):")
    print(f"  mean P={flex_rows['prob_damage'].mean():.3f}  max={flex_rows['prob_damage'].max():.3f}")
    print(f"  per building: {flex_rows[['area_m2','prob_damage']].to_string(index=False)}")
    print(f"Surrounding buildings (n={len(rest_rows)}):")
    print(f"  mean P={rest_rows['prob_damage'].mean():.3f}  median={rest_rows['prob_damage'].median():.3f}  max={rest_rows['prob_damage'].max():.3f}")

    # Summary figure.
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    bins = np.linspace(0, 1, 40)
    axes[0].hist(rest_rows["prob_damage"], bins=bins, alpha=0.7, color="#3bb", label=f"rest of town (n={len(rest_rows)})")
    axes[0].hist(flex_rows["prob_damage"], bins=bins, alpha=0.9, color="#c33", label=f"Flex parcel (n={len(flex_rows)})")
    axes[0].axvline(0.10, color="k", ls="--", lw=1, label="τ=0.10 (F1-best on UKR6)")
    axes[0].axvline(0.50, color="k", ls=":", lw=1, label="τ=0.50 (default)")
    axes[0].set_xlabel("P(damage)"); axes[0].set_ylabel("count")
    axes[0].set_title("Mukachevo buildings — GBM score distribution")
    axes[0].legend()

    # Scatter area vs score.
    axes[1].scatter(rest_rows["area_m2"], rest_rows["prob_damage"],
                    s=8, alpha=0.4, color="#2aa", label="rest of town")
    axes[1].scatter(flex_rows["area_m2"], flex_rows["prob_damage"],
                    s=40, alpha=0.95, color="#c33", label="Flex parcel", edgecolor="k", linewidth=0.6)
    axes[1].set_xscale("log")
    axes[1].set_xlabel("building area (m²)"); axes[1].set_ylabel("P(damage)")
    axes[1].set_title("Score vs building area")
    axes[1].legend()
    fig.tight_layout()
    fig.savefig(OUT_FIG, dpi=140, bbox_inches="tight")
    print(f"Saved summary -> {OUT_FIG}")

    # Folium map.
    import matplotlib as mpl
    import matplotlib.colors as mcolors
    cmap = mpl.colormaps["RdYlGn_r"]
    norm = mcolors.Normalize(vmin=0, vmax=1)
    center_lat = (bbox[1] + bbox[3]) / 2
    center_lon = (bbox[0] + bbox[2]) / 2
    m = folium.Map(location=[center_lat, center_lon], zoom_start=16, tiles=None)
    folium.TileLayer(ESRI_TILES, attr=ESRI_ATTR, name="Esri Imagery").add_to(m)
    folium.TileLayer("OpenStreetMap", name="OSM").add_to(m)

    for _, row in kept.iterrows():
        color = mcolors.to_hex(cmap(norm(row["prob_damage"])))
        folium.GeoJson(
            row["geometry"].__geo_interface__,
            style_function=lambda feat, c=color: {"color": c, "weight": 1.5, "fillColor": c, "fillOpacity": 0.55},
            tooltip=(f"<b>{row.get('name') or '(unnamed)'}</b><br>"
                     f"osm_id={row['osm_id']}<br>area={row.get('area_m2','?')} m²<br>"
                     f"<b>P(damage)={row['prob_damage']:.3f}</b>"),
        ).add_to(m)

    # Flex parcel outline for reference.
    folium.GeoJson(parcel.to_json(),
        style_function=lambda _: {"color": "#111", "weight": 2.5, "fillOpacity": 0.0, "dashArray": "6,4"},
        name="Flex parcel"
    ).add_to(m)
    folium.LayerControl().add_to(m)
    m.save(OUT_MAP)
    print(f"Saved map -> {OUT_MAP}")


if __name__ == "__main__":
    main()
