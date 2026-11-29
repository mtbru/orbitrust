"""One Sentinel-1 raster per pass from the Sentinel Hub Process API on
CDSE, with a resumable cache.

Per pass: VV and VH sigma0 (ellipsoid), orthorectified on COPERNICUS_30,
FLOAT32 linear power, on a fixed UTM grid. The request's time range is
the catalogue pass (all its products) plus a small margin, so exactly
one pass is in it; the evalscript reports the products Sentinel Hub
used.

Cache: `cache/rasters/<area>/<pass key>.tif` (GeoTIFF as returned) and
`<pass key>.json` (pass, grid, request window, products used, processing
units). A pass with both files is never fetched again.
"""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import requests
import tifffile

from . import auth, config
from .catalog import Pass, iso
from .grid import Grid

EVALSCRIPT = """//VERSION=3
function setup() {
  return {
    input: [{bands: ["VV", "VH", "dataMask"]}],
    output: {id: "default", bands: 2, sampleType: "FLOAT32"},
    mosaicking: "ORBIT"
  };
}
function updateOutputMetadata(scenes, inputMetadata, outputMetadata) {
  outputMetadata.userData = {
    serviceVersion: inputMetadata.serviceVersion,
    orbits: scenes.orbits.map(function (o) {
      return {dateFrom: o.dateFrom, dateTo: o.dateTo,
              tiles: o.tiles.map(function (t) {
                return {date: t.date, productId: t.productId, dataPath: t.dataPath, shId: t.shId};
              })};
    })
  };
}
function evaluatePixel(samples) {
  for (var i = 0; i < samples.length; i++) {
    if (samples[i].dataMask === 1) { return [samples[i].VV, samples[i].VH]; }
  }
  return [NaN, NaN];
}
"""

PROCESSING = {"orthorectify": True, "demInstance": "COPERNICUS_30",
              "backCoeff": "SIGMA0_ELLIPSOID", "speckleFilter": {"type": "NONE"}}
WINDOW_MARGIN = timedelta(seconds=30)
MIN_INTERVAL_S = 1.0  # at most one request per second


def pu_estimate(grid: Grid, bands: int = 2) -> float:
    """Processing units for one request (CDSE rules: 512x512 px, 3
    bands, x2 FLOAT32, x2 orthorectify).
    """
    area = max(grid.width * grid.height / (512 * 512), 0.01)
    return max(area * (bands / 3) * 2 * 2, 0.005)


def request_window(p: Pass) -> tuple[datetime, datetime]:
    return p.start - WINDOW_MARGIN, p.end + WINDOW_MARGIN


def process_body(grid: Grid, p: Pass) -> dict:
    t0, t1 = request_window(p)
    return {
        "input": {
            "bounds": {"bbox": grid.bbox(), "properties": {"crs": grid.crs_url}},
            "data": [{
                "type": "sentinel-1-grd",
                "dataFilter": {
                    "timeRange": {"from": iso(t0), "to": iso(t1)},
                    "acquisitionMode": "IW", "polarization": "DV", "resolution": "HIGH",
                    "orbitDirection": p.direction.upper(),
                },
                "processing": PROCESSING,
            }],
        },
        "output": {
            "width": grid.width, "height": grid.height,
            "responses": [
                {"identifier": "default", "format": {"type": "image/tiff"}},
                {"identifier": "userdata", "format": {"type": "application/json"}},
            ],
        },
        "evalscript": EVALSCRIPT,
    }


class QuotaError(RuntimeError):
    pass


@dataclass
class Fetcher:
    """Sends Process API requests at most once per second, with retries
    on 429/5xx.
    """

    session: requests.Session = field(default_factory=requests.Session)
    pu_spent: float = 0.0
    requests_sent: int = 0
    _last: float = 0.0

    def _wait(self) -> None:
        dt = time.monotonic() - self._last
        if dt < MIN_INTERVAL_S:
            time.sleep(MIN_INTERVAL_S - dt)
        self._last = time.monotonic()

    def post(self, url: str, body: dict, accept: str, retries: int = 5) -> requests.Response:
        delay = 5.0
        for attempt in range(retries + 1):
            self._wait()
            headers = auth.auth_headers() | {"Accept": accept, "Content-Type": "application/json"}
            try:
                resp = self.session.post(url, json=body, headers=headers, timeout=180)
            except requests.RequestException:  # network hiccup
                if attempt == retries:
                    raise
                time.sleep(delay)
                delay *= 2
                continue
            self.requests_sent += 1
            pu = resp.headers.get("x-processingunits-spent")
            if pu:
                self.pu_spent += float(pu)
            if resp.status_code == 200:
                return resp
            text = resp.text[:500]
            if resp.status_code == 403 and "quota" in text.lower():
                raise QuotaError(text)
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                wait = float(resp.headers.get("retry-after") or 0) / 1000 or delay
                time.sleep(max(wait, 1.0))
                delay *= 2
                continue
            if resp.status_code == 429 and "quota" in text.lower():
                raise QuotaError(text)
            raise RuntimeError(f"HTTP {resp.status_code}: {text}")
        raise RuntimeError("unreachable")


def raster_paths(area_dir: Path, p: Pass) -> tuple[Path, Path]:
    return area_dir / f"{p.key}.tif", area_dir / f"{p.key}.json"


def is_cached(area_dir: Path, p: Pass) -> bool:
    tif, meta = raster_paths(area_dir, p)
    return tif.exists() and meta.exists()


def fetch_pass(fetcher: Fetcher, grid: Grid, p: Pass, area_dir: Path) -> dict:
    """Fetch one pass raster into the cache; returns the sidecar
    metadata.
    """
    tif_path, meta_path = raster_paths(area_dir, p)
    area_dir.mkdir(parents=True, exist_ok=True)
    pu_before = fetcher.pu_spent
    resp = fetcher.post(config.PROCESS_URL, process_body(grid, p), accept="application/tar")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(resp.content)) as tar:
        for m in tar.getmembers():
            if m.isfile():
                files[Path(m.name).name] = tar.extractfile(m).read()
    tif_bytes = next(v for k, v in files.items() if k.endswith((".tif", ".tiff")))
    userdata = json.loads(next((v for k, v in files.items() if k.endswith(".json")), b"{}"))
    tiles = [t for o in userdata.get("orbits", []) for t in o.get("tiles", [])]
    t0, t1 = request_window(p)
    meta = {
        "pass": p.to_dict(),
        "request": process_body(grid, p),
        "tif_sha256": hashlib.sha256(tif_bytes).hexdigest(),
        "grid": grid.to_dict(),
        "request_window": [iso(t0), iso(t1)],
        "processing": PROCESSING,
        "orbits_in_window": len(userdata.get("orbits", [])),
        "products_used": sorted({t.get("productId") or t.get("dataPath", "") for t in tiles}),
        "userdata": userdata,
        "processing_units": round(fetcher.pu_spent - pu_before, 4),
        "fetched_utc": iso(datetime.now(UTC)),
    }
    tmp = tif_path.with_suffix(".tif.part")
    tmp.write_bytes(tif_bytes)
    tmp.replace(tif_path)
    meta_path.write_text(json.dumps(meta, indent=1))  # written last: marks the pass complete
    return meta


def read_raster(tif_path: Path) -> np.ndarray:
    """(2, H, W) float32 array: VV, VH linear sigma0; NaN where no data.
    """
    arr = tifffile.imread(tif_path)
    if arr.ndim == 3 and arr.shape[-1] == 2:
        arr = np.moveaxis(arr, -1, 0)
    return arr.astype(np.float32)


def geotiff_grid(tif_path: Path) -> tuple[tuple, tuple, tuple]:
    """(shape, pixel scale, tie point) from the GeoTIFF tags, for grid
    identity checks.
    """
    with tifffile.TiffFile(tif_path) as tf:
        page = tf.pages[0]
        tags = page.tags
        scale = tuple(tags["ModelPixelScaleTag"].value) if "ModelPixelScaleTag" in tags else ()
        tie = tuple(tags["ModelTiepointTag"].value) if "ModelTiepointTag" in tags else ()
        return page.shape, scale, tie


@dataclass
class AreaLog:
    area: str
    fetched: int = 0
    skipped: int = 0
    failed: int = 0
    pu: float = 0.0
    errors: list[str] = field(default_factory=list)


def fetch_area(area: str, grid: Grid, passes: list[Pass], fetcher: Fetcher,
               root: Path | None = None, log=print) -> AreaLog:
    """Fetch every pass of an area that is not cached yet; never raises
    on a single failure.
    """
    area_dir = (root or config.CACHE_DIR / "rasters") / area
    area_dir.mkdir(parents=True, exist_ok=True)
    (area_dir / "grid.json").write_text(json.dumps(grid.to_dict()))
    res = AreaLog(area)
    for i, p in enumerate(passes):
        if is_cached(area_dir, p):
            res.skipped += 1
            continue
        try:
            meta = fetch_pass(fetcher, grid, p, area_dir)
            res.fetched += 1
            res.pu += meta["processing_units"]
        except QuotaError:
            raise
        except Exception as e:  # noqa: BLE001 - logged and counted, run continues
            res.failed += 1
            res.errors.append(f"{p.key}: {e}"[:300])
        if (i + 1) % 25 == 0:
            log(f"{area}: {i + 1}/{len(passes)} fetched={res.fetched} skipped={res.skipped} "
                f"failed={res.failed} pu={res.pu:.2f}")
    return res


def backfill_sidecar(tif_path: Path) -> bool:
    """
    Add `request` and `tif_sha256` to a sidecar written before they
    existed. Returns True if the sidecar changed.
    """
    meta_path = tif_path.with_suffix(".json")
    meta = json.loads(meta_path.read_text())
    if "tif_sha256" in meta and "request" in meta:
        return False
    p = Pass.from_dict(meta["pass"])
    meta["request"] = process_body(Grid.from_dict(meta["grid"]), p)
    meta["tif_sha256"] = hashlib.sha256(tif_path.read_bytes()).hexdigest()
    meta_path.write_text(json.dumps(meta, indent=1))
    return True
