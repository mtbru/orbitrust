"""Checks of fetched rasters against independent references (no oracle
exists for the values).

- `geolocation_offset`: shift (pixels) of OSM water at which the radar
  is darkest.
- `statistics_mean`: the Statistical API's mean over a polygon for one
  pass, to compare with the mean computed from the cached raster.
- `quicklook`: a PNG of VV and VH in dB.
"""

from __future__ import annotations

from datetime import timedelta

import numpy as np
from shapely.geometry import mapping

from . import config
from .catalog import Pass, iso
from .fetch import PROCESSING, Fetcher
from .grid import Grid


def db(x):
    with np.errstate(divide="ignore", invalid="ignore"):
        return 10 * np.log10(x)


def rasterize(grid: Grid, geoms_utm: list) -> np.ndarray:
    """Boolean mask of pixel centres inside any geometry."""
    import shapely

    xs, ys = grid.pixel_centres()
    xx, yy = np.meshgrid(xs, ys)
    pts = shapely.points(xx.ravel(), yy.ravel())
    mask = np.zeros(pts.shape, bool)
    for g in geoms_utm:
        mask |= shapely.contains(g, pts)
    return mask.reshape(grid.shape)


def geolocation_offset(vv_linear: np.ndarray, osm_water: np.ndarray, max_shift: int = 4) -> dict:
    """Integer shift (drow, dcol) of the OSM water mask at which the
    radar is darkest.

    Water is dark in VV. The OSM mask is moved by up to `max_shift`
    pixels in each direction and the mean VV under it is computed
    (linear, then dB); a minimum at (0, 0), or within one pixel of it,
    means the raster lies within one pixel of OpenStreetMap.
    `contrast_db` is the land mean (pixels 2-4 px outside the water)
    minus the water mean at the best shift.
    """
    from scipy.ndimage import binary_dilation

    m = max_shift
    core = (slice(m, -m), slice(m, -m))
    v = vv_linear[core]
    scores = {}
    for dr in range(-m, m + 1):
        for dc in range(-m, m + 1):
            mask = np.roll(np.roll(osm_water, dr, axis=0), dc, axis=1)[core]
            scores[(dr, dc)] = float(db(np.nanmean(v[mask])))
    best = min(scores, key=scores.get)
    water = np.roll(np.roll(osm_water, best[0], axis=0), best[1], axis=1)[core]
    ring = binary_dilation(water, iterations=4) & ~binary_dilation(water, iterations=2)
    return {"best_shift_px": best, "mean_db_best": scores[best], "mean_db_zero": scores[(0, 0)],
            "contrast_db": float(db(np.nanmean(v[ring])) - scores[best]),
            "water_px_osm": int(osm_water.sum()), "within_one_pixel": max(map(abs, best)) <= 1}


STATS_EVALSCRIPT = """//VERSION=3
function setup() {
  return {input: [{bands: ["VV", "VH", "dataMask"]}],
          output: [{id: "s1", bands: 2, sampleType: "FLOAT32"}, {id: "dataMask", bands: 1}]};
}
function evaluatePixel(s) { return {s1: [s.VV, s.VH], dataMask: [s.dataMask]}; }
"""


def statistics_mean(fetcher: Fetcher, polygon_utm, epsg: int, p: Pass, res: float = 10.0) -> dict:
    """Statistical API mean of linear VV and VH over a UTM polygon for
    one pass.
    """
    # The Statistical API needs intervals of at least one day: use the
    # pass's UTC day; the caller must make sure no other pass in the
    # same direction falls on that day.
    t0 = p.start.replace(hour=0, minute=0, second=0, microsecond=0)
    t1 = t0 + timedelta(days=1)
    body = {
        "input": {
            "bounds": {"geometry": mapping(polygon_utm),
                       "properties": {"crs": f"http://www.opengis.net/def/crs/EPSG/0/{epsg}"}},
            "data": [{"type": "sentinel-1-grd",
                      "dataFilter": {"acquisitionMode": "IW", "polarization": "DV",
                                     "resolution": "HIGH",
                                     "orbitDirection": p.direction.upper()},
                      "processing": PROCESSING}],
        },
        "aggregation": {
            "timeRange": {"from": iso(t0), "to": iso(t1)},
            "aggregationInterval": {"of": "P1D", "lastIntervalBehavior": "SHORTEN"},
            "resx": res, "resy": res, "evalscript": STATS_EVALSCRIPT,
        },
    }
    resp = fetcher.post(config.STATISTICS_URL, body, accept="application/json")
    data = resp.json()["data"]
    if not data:
        raise RuntimeError("Statistical API returned no interval")
    bands = data[0]["outputs"]["s1"]["bands"]
    return {"interval": data[0]["interval"], "VV": bands["B0"]["stats"],
            "VH": bands["B1"]["stats"],
            "processing_units": resp.headers.get("x-processingunits-spent")}


def quicklook(arr: np.ndarray, path, title: str = "") -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(10, 5), constrained_layout=True)
    for ax, band, name, (lo, hi) in zip(axes, arr, ("VV", "VH"), ((-25, 5), (-30, -5)),
                                        strict=False):
        im = ax.imshow(db(band), cmap="gray", vmin=lo, vmax=hi)
        ax.set_title(f"{name} sigma0 (dB)")
        ax.set_axis_off()
        fig.colorbar(im, ax=ax, shrink=0.7)
    fig.suptitle(f"{title}\nContains modified Copernicus Sentinel data", fontsize=9)
    fig.savefig(path, dpi=110)
    plt.close(fig)

