"""
Sentinel-2 windows aligned with the departure windows of
build_windows.py.

Per chip three cloud-masked median composites of Sentinel-2 L2A
(B04, B08, B11, B12; SCL classes 4 to 7 count as clear), each one
Process API request:

- "post": from the UNOSAT image date to AFTER_DAYS later, as the
  "after" passes;
- "pre": the same season one year earlier (DAYS on either side);
- "base": the same season two years earlier.

"after" windows get post minus pre, "before" windows pre minus base, so
both compare one season with the same season and a "before" window
holds no change. Channels per 30 m cell: the four band differences
(times BAND_SCALE), the change of NBR (times NBR_SCALE), and the clear
share of both composites; NaN set to 0 and clipped like the S1 input.

Usage:
    python ml/learned/s2.py --folder learned-v2 [--dry-run]
"""

import sys
import argparse
from datetime import date, datetime, timedelta, timezone

import httpx
import rasterio
import numpy as np

from orbitrust.config import settings
from orbitrust import cells, config, learned, net, rasters

AFTER_DAYS = 20
DAYS = 30
BAND_SCALE = 10.0
NBR_SCALE = 5.0
CHANNELS = 6
EVALSCRIPT = """//VERSION=3
function setup() {
  return {
    input: [{bands: ["B04", "B08", "B11", "B12", "SCL", "dataMask"]}],
    output: {bands: 5, sampleType: "FLOAT32"},
    mosaicking: "ORBIT"
  };
}
const CLEAR = [4, 5, 6, 7];
function median(values) {
  values.sort(function (a, b) { return a - b; });
  const half = Math.floor(values.length / 2);
  return values.length % 2 ? values[half] : (values[half - 1] + values[half]) / 2;
}
function evaluatePixel(samples) {
  const bands = [[], [], [], []];
  for (const s of samples) {
    if (s.dataMask === 1 && CLEAR.includes(s.SCL)) {
      bands[0].push(s.B04); bands[1].push(s.B08);
      bands[2].push(s.B11); bands[3].push(s.B12);
    }
  }
  if (bands[0].length === 0) return [0, 0, 0, 0, 0];
  return [median(bands[0]), median(bands[1]), median(bands[2]), median(bands[3]), 1];
}
"""


def chip_of(key):
    epsg, west, south, side = key.split("_")
    return cells.Chip(epsg=int(epsg), west=float(west), south=float(south), side_m=float(side))


def periods(image):
    """The post, pre and base composite windows for an image date."""
    start = datetime.combine(image, datetime.min.time(), timezone.utc)
    out = {"post": [start, start + timedelta(days=AFTER_DAYS)]}
    for name, years in [["pre", 1], ["base", 2]]:
        centre = start - timedelta(days=365 * years)
        out[name] = [centre - timedelta(days=DAYS), centre + timedelta(days=DAYS)]
    return out


def body(chip, start, end):
    return {
        "input": {
            "bounds": {
                "bbox": chip.bbox,
                "properties": {"crs": f"http://www.opengis.net/def/crs/EPSG/0/{chip.epsg}"},
            },
            "data": [
                {
                    "type": "sentinel-2-l2a",
                    "dataFilter": {
                        "timeRange": {
                            "from": f"{start:%Y-%m-%dT%H:%M:%SZ}",
                            "to": f"{end:%Y-%m-%dT%H:%M:%SZ}",
                        }
                    },
                }
            ],
        },
        "output": {
            "width": chip.size_px,
            "height": chip.size_px,
            "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}],
        },
        "evalscript": EVALSCRIPT,
    }


def path_of(chip, start, end):
    return settings().cache / "s2c" / chip.key / f"{start:%Y%m%d}_{end:%Y%m%d}.tif"


def composite(chip, start, end, client):
    """
    Bands [5, rows, cols] of one composite, fetched once and cached.
    """
    path = path_of(chip, start, end)
    if not path.exists():
        headers = {"Authorization": f"Bearer {rasters.token(client)}", "Accept": "image/tiff"}
        reply = net.request(
            client, "POST", rasters.PROCESS_URL, json=body(chip, start, end), headers=headers
        )
        rasters.count_request(float(reply.headers.get("x-processingunits-spent", 0) or 0))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(reply.content)
    with rasterio.open(path) as source:
        return source.read().astype("float64")


def to_cells(bands):
    """Clear-pixel means per 30 m cell and the clear share."""
    k = config.CELL_PIXELS
    clear = bands[4] > 0.5
    rows, cols = clear.shape[0] // k, clear.shape[1] // k
    share = clear[: rows * k, : cols * k].reshape(rows, k, cols, k).mean(axis=(1, 3))
    out = []
    for band in bands[:4]:
        values = np.where(clear, band, np.nan)[: rows * k, : cols * k]
        with np.errstate(all="ignore"):
            out.append(np.nanmean(values.reshape(rows, k, cols, k), axis=(1, 3)))
    return np.stack(out), share


def nbr(cell_bands):
    """(B08 - B12) / (B08 + B12)."""
    with np.errstate(all="ignore"):
        return (cell_bands[1] - cell_bands[3]) / (cell_bands[1] + cell_bands[3])


def change_maps(later, earlier):
    """The CHANNELS maps of one comparison, shape [6, rows, cols]."""
    later_bands, later_share = later
    earlier_bands, earlier_share = earlier
    bands = (later_bands - earlier_bands) * BAND_SCALE
    burn = (nbr(later_bands) - nbr(earlier_bands)) * NBR_SCALE
    return np.concatenate([bands, burn[None], (later_share * earlier_share)[None]])


def windows_of(maps, rows, cols):
    """Windows [n, 6, W, W] around cells of static maps."""
    return learned.windows(maps[None], rows, cols)[0]


def build(folder, dry_run):
    used = rasters.usage_this_month()["requests"]
    root = settings().cache / folder
    with httpx.Client(timeout=120) as client:
        for path in sorted(root.glob("UKR*.npz")):
            if path.name.endswith("-s2.npz"):
                continue
            data = np.load(path)
            image = date.fromisoformat(str(data["image"]))
            windows = periods(image)
            out = np.zeros([len(data["kind"]), CHANNELS, learned.WINDOW, learned.WINDOW])
            for key in sorted(set(data["chip"])):
                chip = chip_of(key)
                if dry_run:
                    missing = [w for w in windows.values() if not path_of(chip, *w).exists()]
                    print(path.stem, key, "new composites", len(missing), file=sys.stderr)
                    continue
                found = {
                    name: to_cells(composite(chip, *span, client))
                    for name, span in windows.items()
                }
                after = change_maps(found["post"], found["pre"])
                before = change_maps(found["pre"], found["base"])
                chosen = data["chip"] == key
                for kind, maps in [["after", after], ["before", before]]:
                    rows_of = chosen & (data["kind"] == kind)
                    if rows_of.any():
                        out[rows_of] = windows_of(maps, data["row"][rows_of], data["col"][rows_of])
            if not dry_run:
                np.savez_compressed(root / f"{path.stem}-s2.npz", s2=out.astype("float16"))
                valid = out[:, CHANNELS - 1, learned.HALF, learned.HALF] > 0.5
                print(
                    path.stem,
                    "S2 windows",
                    len(out),
                    "valid centre",
                    round(float(valid.mean()), 3),
                    file=sys.stderr,
                )
    print("requests", used, "->", rasters.usage_this_month()["requests"], file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--folder", default="learned-v2")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    build(args.folder, args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
