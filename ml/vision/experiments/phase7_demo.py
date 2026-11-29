"""Phase 7 demo: an interactive map with S2 before/after image overlays,
prediction-coloured building footprints, and the Flex parcel highlighted.

Uses only folium + the artefacts produced in Phases 2 and 6.
"""
from __future__ import annotations

from pathlib import Path

import folium
import geopandas as gpd
import matplotlib as mpl
import matplotlib.colors as mcolors
import numpy as np
import pandas as pd
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.warp import calculate_default_transform, reproject

S2_BEFORE = Path("data/raw/mukachevo/s2/2025-08-10")
S2_AFTER = Path("data/raw/mukachevo/s2/2025-08-28")
PRED_CSV = Path("outputs/phase6_mukachevo_predictions.csv")
PARCEL = Path("data/labels/flex_mukachevo.geojson")
FLEX_BUILDINGS = Path("data/labels/flex_mukachevo_buildings.geojson")

OUT_BEFORE_PNG = Path("outputs/mukachevo_s2_before_rgb.png")
OUT_AFTER_PNG = Path("outputs/mukachevo_s2_after_rgb.png")
OUT_MAP = Path("outputs/phase7_demo_map.html")

ESRI_TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
ESRI_ATTR = "Tiles &copy; Esri — Maxar, Earthstar Geographics, GIS User Community"


def s2_rgb_to_png(scene_dir: Path, out_png: Path) -> list[float]:
    """Reproject S2 RGB (B04/B03/B02) to WGS84 and write a PNG with per-channel 2–98% stretch.

    Returns bounds [south, west, north, east] in WGS84 for folium.
    """
    bands = []
    bounds_ll = None
    for b in ["B04", "B03", "B02"]:
        with rasterio.open(scene_dir / f"{b}.tif") as src:
            dst_crs = "EPSG:4326"
            transform, w, h = calculate_default_transform(
                src.crs, dst_crs, src.width, src.height, *src.bounds
            )
            dst = np.zeros((h, w), dtype=np.float32)
            reproject(
                source=rasterio.band(src, 1),
                destination=dst,
                src_transform=src.transform, src_crs=src.crs,
                dst_transform=transform, dst_crs=dst_crs,
                resampling=Resampling.bilinear,
            )
            bands.append(dst)
            if bounds_ll is None:
                from rasterio.transform import array_bounds
                minx, miny, maxx, maxy = array_bounds(h, w, transform)
                bounds_ll = [miny, minx, maxy, maxx]
    rgb = np.stack(bands, axis=-1)
    valid = rgb[rgb > 0]
    lo, hi = np.percentile(valid, [2, 98]) if valid.size else (0, 1)
    rgb = np.clip((rgb - lo) / (hi - lo + 1e-6), 0, 1)
    img = (rgb * 255).astype(np.uint8)
    Image.fromarray(img).save(out_png)
    return bounds_ll


def build_map() -> folium.Map:
    print("Reprojecting S2 before/after to WGS84 PNGs...")
    before_bounds = s2_rgb_to_png(S2_BEFORE, OUT_BEFORE_PNG)
    after_bounds = s2_rgb_to_png(S2_AFTER, OUT_AFTER_PNG)
    print(f"  bounds (S,W,N,E): {before_bounds}")

    preds = pd.read_csv(PRED_CSV)
    parcel = gpd.read_file(PARCEL)
    buildings = gpd.read_file(FLEX_BUILDINGS)

    # Join predictions back to OSM footprints — we need the full building geometry
    # for folium (CSV only has centroid lat/lon).
    from src.locate_flex import overpass, elements_to_gdf
    bbox = [
        buildings.total_bounds[0] - 0.02, buildings.total_bounds[1] - 0.02,
        buildings.total_bounds[2] + 0.02, buildings.total_bounds[3] + 0.02,
    ]
    print("Fetching OSM building polygons for the AOI...")
    q = f"""
    [out:json][timeout:60];
    (
      way["building"]({bbox[1]},{bbox[0]},{bbox[3]},{bbox[2]});
      relation["building"]({bbox[1]},{bbox[0]},{bbox[3]},{bbox[2]});
    );
    out geom tags;
    """
    all_osm = elements_to_gdf(overpass(q).get("elements", []))
    all_osm["osm_id"] = all_osm["osm_id"].astype(int)
    merged = all_osm.merge(preds[["osm_id", "prob_damage", "in_flex_parcel"]], on="osm_id", how="inner")
    print(f"  joined {len(merged)} building polygons with predictions.")

    cmap = mpl.colormaps["RdYlGn_r"]
    norm = mcolors.Normalize(vmin=0, vmax=1)

    center = [sum(before_bounds[::2]) / 2, sum(before_bounds[1::2]) / 2]
    m = folium.Map(location=center, zoom_start=16, tiles=None)
    # Basemaps.
    folium.TileLayer(ESRI_TILES, attr=ESRI_ATTR, name="Esri Imagery (current)").add_to(m)
    folium.TileLayer("OpenStreetMap", name="OSM").add_to(m)

    # S2 overlays — use FeatureGroup so they're individually toggleable.
    folium.raster_layers.ImageOverlay(
        image=str(OUT_BEFORE_PNG),
        bounds=[[before_bounds[0], before_bounds[1]], [before_bounds[2], before_bounds[3]]],
        name="S2 before (2025-08-10)", opacity=1.0, interactive=False,
    ).add_to(m)
    folium.raster_layers.ImageOverlay(
        image=str(OUT_AFTER_PNG),
        bounds=[[after_bounds[0], after_bounds[1]], [after_bounds[2], after_bounds[3]]],
        name="S2 after (2025-08-28)", opacity=1.0, interactive=False, show=False,
    ).add_to(m)

    # Prediction layer.
    pred_group = folium.FeatureGroup(name="Predictions (P(damage), red = destroyed)")
    for _, row in merged.iterrows():
        color = mcolors.to_hex(cmap(norm(row["prob_damage"])))
        tooltip = (
            f"<b>{row.get('name') or '(unnamed)'}</b><br>"
            f"osm_id={row['osm_id']}<br>"
            f"building={row.get('building','?')}<br>"
            f"area={row.get('area_m2','?')} m²<br>"
            f"<b>P(damage)={row['prob_damage']:.3f}</b>"
            + ("<br><i>Inside Flex parcel</i>" if row.get("in_flex_parcel") else "")
        )
        folium.GeoJson(
            row["geometry"].__geo_interface__,
            style_function=lambda _f, c=color: {
                "color": c, "weight": 1.5, "fillColor": c, "fillOpacity": 0.55,
            },
            tooltip=tooltip,
        ).add_to(pred_group)
    pred_group.add_to(m)

    # Flex parcel outline.
    folium.GeoJson(
        parcel.to_json(),
        style_function=lambda _f: {"color": "#111", "weight": 3, "fillOpacity": 0.0, "dashArray": "8,6"},
        name="Flex parcel (OSM way 967236660)",
    ).add_to(m)

    # Legend.
    legend_html = """
    <div style="position: fixed; bottom: 30px; left: 20px; z-index: 9999;
                background: white; padding: 10px 12px; border-radius: 6px;
                font-family: sans-serif; font-size: 12px; box-shadow: 0 1px 4px rgba(0,0,0,0.3);">
      <b>Cassini — Flex Mukachevo demo</b><br>
      Toggle S2 <b>before</b> / <b>after</b> in the layers panel to see the strike.<br>
      Building colour = GBM P(damage).
      <div style="margin-top:6px;">
        <span style="display:inline-block;width:14px;height:14px;background:#1a9850;"></span> 0
        <span style="display:inline-block;width:14px;height:14px;background:#fee08b;margin-left:8px;"></span> 0.5
        <span style="display:inline-block;width:14px;height:14px;background:#d73027;margin-left:8px;"></span> 1
      </div>
      <div style="margin-top:4px; color:#666;">Model: HistGradientBoosting trained on UNOSAT UKR1+UKR2, tested on UKR6.</div>
    </div>
    """
    m.get_root().html.add_child(folium.Element(legend_html))

    folium.LayerControl(collapsed=False).add_to(m)
    return m


def main() -> None:
    OUT_MAP.parent.mkdir(parents=True, exist_ok=True)
    m = build_map()
    m.save(OUT_MAP)
    print(f"\nSaved demo map -> {OUT_MAP}")


if __name__ == "__main__":
    main()
