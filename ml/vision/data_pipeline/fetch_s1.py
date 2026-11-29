"""Phase 2 (S1 ARD): fetch Sentinel-1 GRD IW VV+VH from CDSE openEO, sigma0-calibrated
and cropped to the Mukachevo AOI, split into pre- and post-strike stacks on the
same relative orbit so the log-ratio in Phase 3 is geometry-consistent.

Outputs:
  data/raw/mukachevo/s1/pre_stack.nc   -- xarray cube, dates x bands (VV, VH)
  data/raw/mukachevo/s1/post_stack.nc
  data/raw/mukachevo/s1/pre_mean.tif   -- 2-band GTiff: [VV_mean, VH_mean]
  data/raw/mukachevo/s1/post_mean.tif
"""
from __future__ import annotations

import json
from pathlib import Path

import openeo

AOI_BBOX_PATH = Path("data/labels/flex_mukachevo_bbox.json")
OUT_DIR = Path("data/raw/mukachevo/s1")

# Relative orbit 80 descending has scenes every 12 days: Aug 02/14/20 pre,
# Aug 26 / Sep 07 / Sep 19 post. Same viewing geometry on both sides.
REL_ORBIT = 80
PRE_WINDOW = ("2025-07-30", "2025-08-21")   # pre-strike: expect Aug 02, 14, 20
POST_WINDOW = ("2025-08-22", "2025-09-20")  # post-strike: expect Aug 26, Sep 07, Sep 19

CDSE_OPENEO = "https://openeo.dataspace.copernicus.eu"


def _bbox_spatial_extent(bbox: list[float]) -> dict:
    west, south, east, north = bbox
    return {"west": west, "east": east, "south": south, "north": north, "crs": "EPSG:4326"}


def build_cube(conn: openeo.Connection, aoi_bbox, start: str, end: str):
    cube = conn.load_collection(
        "SENTINEL1_GRD",
        spatial_extent=_bbox_spatial_extent(aoi_bbox),
        temporal_extent=[start, end],
        bands=["VV", "VH"],
        properties={
            # CDSE openEO property names for S1 GRD filtering.
            "sat:orbit_state": lambda v: v == "DESCENDING",
            "sat:relative_orbit": lambda v: v == REL_ORBIT,
            "sar:instrument_mode": lambda v: v == "IW",
        },
    )
    # sigma0 calibration; ellipsoid flattening is fine for the flat Mukachevo
    # valley and ~1000× faster than full terrain correction.
    cube = cube.sar_backscatter(coefficient="sigma0-ellipsoid")
    return cube


def fetch_window(conn, aoi_bbox, label: str, start: str, end: str) -> None:
    print(f"\n== {label}: {start} .. {end}")
    cube = build_cube(conn, aoi_bbox, start, end)

    # Full time stack for later (speckle analysis, per-date work).
    stack_path = OUT_DIR / f"{label}_stack.nc"
    print(f"  -> {stack_path}")
    cube.download(stack_path, format="netCDF")

    # Temporal mean collapses speckle; one 2-band GTiff per side.
    mean_cube = cube.reduce_dimension(dimension="t", reducer="mean")
    mean_path = OUT_DIR / f"{label}_mean.tif"
    print(f"  -> {mean_path}")
    mean_cube.download(mean_path, format="GTiff")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    aoi = json.loads(AOI_BBOX_PATH.read_text())["bbox_wgs84"]
    aoi = [float(x) for x in aoi]
    print(f"AOI bbox (WGS84): {aoi}")

    conn = openeo.connect(CDSE_OPENEO).authenticate_oidc()
    fetch_window(conn, aoi, "pre",  *PRE_WINDOW)
    fetch_window(conn, aoi, "post", *POST_WINDOW)
    print("\nDone.")


if __name__ == "__main__":
    main()
