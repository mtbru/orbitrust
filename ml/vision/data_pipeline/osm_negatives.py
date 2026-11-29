"""Phase 4: pull OSM buildings in each MVP AOI and keep those far enough from
any UNOSAT damage point to serve as training negatives.

A 50 m buffer is intentionally generous — Sentinel-2 pixels are 10 m, so a
nearer building would share pixels with a known-damaged one.
"""
from __future__ import annotations

import time
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import MultiPolygon, Polygon

from src.aoi_config import MVP_AOIS
from src.locate_flex import HEADERS, OVERPASS_URL, WGS84, elements_to_gdf
import requests

AOIS_PATH = Path("data/labels/unosat/unosat_aois.geojson")
LABELS_PATH = Path("data/labels/unosat/unosat_labels.geojson")
OUT_DIR = Path("data/labels/aoi_buildings")
EXCLUSION_RADIUS_M = 50.0


def overpass_buildings_in_bbox(bbox: tuple[float, float, float, float]) -> gpd.GeoDataFrame:
    """All building ways + relations in a WGS84 (minx, miny, maxx, maxy) bbox."""
    minx, miny, maxx, maxy = bbox
    q = f"""
    [out:json][timeout:180];
    (
      way["building"]({miny},{minx},{maxy},{maxx});
      relation["building"]({miny},{minx},{maxy},{maxx});
    );
    out geom tags;
    """
    for attempt in range(3):
        r = requests.post(OVERPASS_URL, data={"data": q}, headers=HEADERS, timeout=240)
        if r.ok:
            return elements_to_gdf(r.json().get("elements", []))
        print(f"  Overpass {r.status_code}, retrying in 10s...")
        time.sleep(10)
    r.raise_for_status()
    return gpd.GeoDataFrame({"geometry": gpd.GeoSeries([], crs=WGS84)}, crs=WGS84)


def build_negatives_for_aoi(aoi_id: str, aoi_geom, labels: gpd.GeoDataFrame, utm: str) -> gpd.GeoDataFrame:
    print(f"\n== {aoi_id}: fetching OSM buildings in bbox {aoi_geom.bounds}")
    buildings = overpass_buildings_in_bbox(aoi_geom.bounds)
    if buildings.empty:
        print("  Overpass returned 0 buildings.")
        return buildings

    # Keep only buildings whose centroid lies inside the AOI polygon.
    in_aoi = buildings[buildings.geometry.centroid.within(aoi_geom)].copy()
    print(f"  {len(buildings)} total, {len(in_aoi)} inside AOI polygon")

    # Project to metric CRS; filter by distance to nearest UNOSAT point.
    bldg_m = in_aoi.to_crs(utm).reset_index(drop=True)
    labs_m = labels.to_crs(utm)
    # Spatial index + nearest query for scale. sjoin_nearest can emit >1 row
    # per left feature when multiple nearest points tie at the same distance;
    # collapse to the min distance per source index.
    joined = gpd.sjoin_nearest(
        bldg_m[["geometry"]],
        labs_m[["geometry"]],
        how="left",
        distance_col="nearest_label_m",
    )
    nearest = joined.groupby(level=0)["nearest_label_m"].min()
    bldg_m["nearest_label_m"] = nearest.reindex(bldg_m.index).values
    far = bldg_m[bldg_m["nearest_label_m"] > EXCLUSION_RADIUS_M].copy()
    print(f"  {len(far)} buildings >{EXCLUSION_RADIUS_M:.0f} m from any UNOSAT point (negatives)")
    return far.to_crs(WGS84)


def pick_utm_crs(aoi_geom) -> str:
    """Pick a sensible UTM zone from the AOI centroid longitude."""
    lon = aoi_geom.centroid.x
    zone = int((lon + 180) / 6) + 1
    # Ukraine covers UTM zones 34-37N.
    return f"EPSG:326{zone:02d}"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    aois = gpd.read_file(AOIS_PATH)
    all_labels = gpd.read_file(LABELS_PATH)

    for aoi_id in MVP_AOIS:
        aoi_row = aois[aois["aoi"] == aoi_id].iloc[0]
        labs = all_labels[all_labels["aoi"] == aoi_id]
        utm = pick_utm_crs(aoi_row.geometry)
        negs = build_negatives_for_aoi(aoi_id, aoi_row.geometry, labs, utm)
        out = OUT_DIR / f"{aoi_id}_negatives.geojson"
        if not negs.empty:
            # Keep a slim column set to stay small on disk.
            keep = [c for c in ["osm_type", "osm_id", "name", "building", "area_m2", "nearest_label_m", "geometry"]
                    if c in negs.columns]
            negs[keep].to_file(out, driver="GeoJSON")
            print(f"  saved -> {out} ({len(negs):,} negatives)")


if __name__ == "__main__":
    main()
