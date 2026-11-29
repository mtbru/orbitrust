"""Phase 4: for each MVP AOI fetch S1 + S2 pre/post rasters via CDSE openEO.

S1: descending-orbit mean σ⁰ (VV, VH) — cloud-independent, 2 bands.
S2: cloud-masked median composite (B02/B03/B04/B08/B8A/B11/B12) at 10 m — 7 bands.

Outputs: data/raw/aoi/<AOI>/{s1_pre, s1_post, s2_pre, s2_post}.tif
"""
from __future__ import annotations

import time
from pathlib import Path

import geopandas as gpd
import openeo

from src.aoi_config import MVP_AOIS, POST_WINDOWS, S1_PRE, S2_PRE

CDSE_OPENEO = "https://openeo.dataspace.copernicus.eu"
AOIS_PATH = Path("data/labels/unosat/unosat_aois.geojson")
OUT_ROOT = Path("data/raw/aoi")


def _spatial_extent(geom) -> dict:
    minx, miny, maxx, maxy = geom.bounds
    return {"west": minx, "east": maxx, "south": miny, "north": maxy, "crs": "EPSG:4326"}


def fetch_s1(conn, extent, start, end, out: Path) -> None:
    if out.exists():
        print(f"  [cached] {out.name}")
        return
    cube = conn.load_collection(
        "SENTINEL1_GRD",
        spatial_extent=extent,
        temporal_extent=[start, end],
        bands=["VV", "VH"],
        properties={
            "sat:orbit_state": lambda v: v == "DESCENDING",
            "sar:instrument_mode": lambda v: v == "IW",
        },
    )
    cube = cube.sar_backscatter(coefficient="sigma0-ellipsoid")
    cube = cube.reduce_dimension(dimension="t", reducer="mean")
    print(f"  -> {out.name}")
    cube.download(out, format="GTiff")


def fetch_s2(conn, extent, start, end, out: Path) -> None:
    if out.exists():
        print(f"  [cached] {out.name}")
        return
    cube = conn.load_collection(
        "SENTINEL2_L2A",
        spatial_extent=extent,
        temporal_extent=[start, end],
        bands=["B02", "B03", "B04", "B08", "B8A", "B11", "B12", "SCL"],
        # Scene-level cloud filter avoids pulling scenes we'd mask away anyway.
        # CDSE openEO only supports eq/lte/gte/array_contains — use <= not <.
        properties={"eo:cloud_cover": lambda v: v <= 50},
    )
    # Mask SCL cloud/shadow classes: 3=cloud shadow, 8=medium cloud, 9=high cloud,
    # 10=cirrus. Leave the rest (keeps veg/bare/water/snow).
    scl = cube.band("SCL")
    bad = (scl == 3) | (scl == 8) | (scl == 9) | (scl == 10)
    cube = cube.mask(bad)
    # Drop SCL so the output has only reflectance bands.
    cube = cube.filter_bands(["B02", "B03", "B04", "B08", "B8A", "B11", "B12"])
    # Pixel-wise median composite is cloud-robust and preserves one timestep worth of radiometry.
    cube = cube.reduce_dimension(dimension="t", reducer="median")
    print(f"  -> {out.name}")
    cube.download(out, format="GTiff")


def process_aoi(conn, aoi_id: str, geom) -> None:
    out_dir = OUT_ROOT / aoi_id
    out_dir.mkdir(parents=True, exist_ok=True)
    extent = _spatial_extent(geom)
    pw = POST_WINDOWS[aoi_id]

    print(f"\n== {aoi_id}  bbox={geom.bounds}")
    t0 = time.time()
    fetch_s1(conn, extent, *S1_PRE,       out_dir / "s1_pre.tif")
    fetch_s1(conn, extent, *pw["s1"],     out_dir / "s1_post.tif")
    fetch_s2(conn, extent, *S2_PRE,       out_dir / "s2_pre.tif")
    fetch_s2(conn, extent, *pw["s2"],     out_dir / "s2_post.tif")
    print(f"  {aoi_id} total time: {time.time()-t0:.1f}s")


def main() -> None:
    aois = gpd.read_file(AOIS_PATH)
    conn = openeo.connect(CDSE_OPENEO).authenticate_oidc()
    for aoi_id in MVP_AOIS:
        row = aois[aois["aoi"] == aoi_id].iloc[0]
        process_aoi(conn, aoi_id, row.geometry)
    print("\nAll AOI imagery fetched.")


if __name__ == "__main__":
    main()
