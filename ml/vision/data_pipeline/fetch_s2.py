"""Phase 2: fetch Sentinel-2 L2A before/after for Mukachevo, crop bands to AOI.

Picks the cleanest (lowest cloud) scene in each window, downloads the full
product ZIP via the OData zipper (requires CDSE bearer token), and uses
rasterio's /vsizip/ driver to windowed-read each band at the AOI.

Per-band GeoTIFFs land in data/raw/mukachevo/<date>/<band>.tif.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import rasterio
from rasterio.windows import Window, from_bounds
from pyproj import Transformer
from tqdm import tqdm

from src.cdse import CDSEClient

AOI_BBOX_PATH = Path("data/labels/flex_mukachevo_bbox.json")
RAW_DIR = Path("data/raw/mukachevo")

# All at their native (finest-available) resolution.
BANDS = {
    "B02": "10m", "B03": "10m", "B04": "10m", "B08": "10m",
    "B8A": "20m", "B11": "20m", "B12": "20m", "SCL": "20m",
}


def pick_scene(client: CDSEClient, start: str, end: str, bbox) -> dict:
    items = client.search(
        collection="sentinel-2-l2a",
        bbox=bbox,
        datetime=f"{start}T00:00:00Z/{end}T23:59:59Z",
        limit=50,
    )
    # Scene-level cloud filter; per-AOI cloud (SCL) is checked after crop.
    items = [i for i in items if i["properties"].get("eo:cloud_cover", 100) < 40]
    if not items:
        raise RuntimeError(f"No sufficiently clear scenes in {start}..{end}")
    items.sort(key=lambda it: it["properties"].get("eo:cloud_cover", 100))
    return items[0]


def download_product_zip(client: CDSEClient, item: dict, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 50_000_000:
        print(f"  [cached] {dest.name} ({dest.stat().st_size / 1e6:.0f} MB)")
        return dest
    href = item["assets"]["Product"]["href"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".zip.part")
    headers = {"Authorization": f"Bearer {client.token()}"}
    # Allow one redirect roundtrip through download.dataspace.copernicus.eu.
    with client._session.get(href, headers=headers, stream=True, timeout=600, allow_redirects=True) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        with tmp.open("wb") as f, tqdm(
            total=total, unit="B", unit_scale=True, desc=f"  {dest.name}"
        ) as bar:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)
                bar.update(len(chunk))
    tmp.rename(dest)
    return dest


def path_in_zip(s3_href: str) -> str:
    """Convert S3 asset URL to the path inside the product ZIP.

    s3://eodata/Sentinel-2/MSI/L2A/.../<X>.SAFE/foo/bar.jp2 -> <X>.SAFE/foo/bar.jp2
    """
    before_safe, after_safe = s3_href.split(".SAFE/", 1)
    safe_name = before_safe.rsplit("/", 1)[-1] + ".SAFE"
    return f"{safe_name}/{after_safe}"


def crop_band(zip_path: Path, s3_href: str, aoi_wgs84, out_tif: Path) -> None:
    vsipath = f"/vsizip/{zip_path}/{path_in_zip(s3_href)}"
    with rasterio.open(vsipath) as src:
        tx = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
        minx, miny = tx.transform(aoi_wgs84[0], aoi_wgs84[1])
        maxx, maxy = tx.transform(aoi_wgs84[2], aoi_wgs84[3])
        win = from_bounds(minx, miny, maxx, maxy, src.transform).round_offsets().round_lengths()
        # Clip to raster bounds defensively.
        win = win.intersection(Window(0, 0, src.width, src.height))
        data = src.read(1, window=win)
        transform = src.window_transform(win)
        profile = {
            "driver": "GTiff", "height": data.shape[0], "width": data.shape[1],
            "count": 1, "dtype": data.dtype, "crs": src.crs,
            "transform": transform, "compress": "deflate", "tiled": True,
        }
    out_tif.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(out_tif, "w", **profile) as dst:
        dst.write(data, 1)


def process_scene(client: CDSEClient, item: dict, aoi_wgs84, out_root: Path) -> dict:
    date = item["properties"]["datetime"][:10]
    print(f"\n== {item['id']}  date={date}  scene_cloud={item['properties'].get('eo:cloud_cover'):.2f}%")
    zip_path = RAW_DIR / "zips" / f"{item['id']}.zip"
    download_product_zip(client, item, zip_path)

    scene_dir = out_root / date
    print(f"  cropping bands -> {scene_dir}")
    for band, res in BANDS.items():
        asset_key = f"{band}_{res}"
        if asset_key not in item["assets"]:
            print(f"  WARN: asset {asset_key} not in item, skipping")
            continue
        s3_href = item["assets"][asset_key]["href"]
        out_tif = scene_dir / f"{band}.tif"
        crop_band(zip_path, s3_href, aoi_wgs84, out_tif)
    return {
        "id": item["id"],
        "date": date,
        "scene_cloud": item["properties"].get("eo:cloud_cover"),
        "dir": str(scene_dir),
    }


def main() -> None:
    aoi = json.loads(AOI_BBOX_PATH.read_text())["bbox_wgs84"]
    aoi = [float(x) for x in aoi]
    print(f"AOI bbox (WGS84): {aoi}")

    client = CDSEClient()
    client.token()  # warm up / fail fast if creds bad
    print("Auth OK.")

    print("\nPicking BEFORE scene (2025-07-15 .. 2025-08-20)...")
    before = pick_scene(client, "2025-07-15", "2025-08-20", aoi)
    print(f"  -> {before['id']}  cloud={before['properties'].get('eo:cloud_cover'):.2f}%")

    print("Picking AFTER scene (2025-08-21 .. 2025-09-20)...")
    after = pick_scene(client, "2025-08-21", "2025-09-20", aoi)
    print(f"  -> {after['id']}  cloud={after['properties'].get('eo:cloud_cover'):.2f}%")

    manifest = {
        "before": process_scene(client, before, aoi, RAW_DIR / "s2"),
        "after": process_scene(client, after, aoi, RAW_DIR / "s2"),
    }
    (RAW_DIR / "s2_manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"\nDone. Manifest -> {RAW_DIR / 's2_manifest.json'}")


if __name__ == "__main__":
    main()
