"""
Results on disk: pictures, the signed record and result.json.

One folder per claim under results/claims/<claim_id>, one per record
under results/records/<record_id>; no database.
The service only reads these folders.
"""

import io
import json
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from orbitrust.config import settings
from orbitrust.contracts import ImageRef, OpticalScene, Result
from orbitrust.scorers import classical
from orbitrust import cells, config, engine, optical, pictures, record, timestamp, trace

TRACE_WORKERS = 6
WHITE_LEVEL = 200
CLOUDY_SHARE = 0.05
OPTICAL_DAYS = 30
OPTICAL_TRIES = 3
CELL_WINDOW = 41
CELL_DECIMALS = 2
# The 10 m grid: at least FINE_WINDOW cells per side, the building
# and FINE_MARGIN cells around it (about 0.4 MB a claim).
FINE_WINDOW = 21
FINE_MARGIN = 10
HEAT_METRES = [30, 10]


def claim_folder(claim_id):
    return settings().results / "claims" / claim_id


def image_ref(result, name, kind, source, title, width, height, bounds=None, **extra):
    year = result.claimed.claimed_date.year
    return ImageRef(
        name=name,
        kind=kind,
        source=source,
        title=title,
        bounds=bounds or result.chip.bounds,
        width=width,
        height=height,
        url=f"/api/results/{result.claim_id}/images/{name}",
        attribution=f"Contains modified Copernicus Sentinel data {year}",
        **extra,
    )


def size_of(data):
    with Image.open(io.BytesIO(data)) as image:
        return image.size


def cloudy_share(data):
    """Share of near-white pixels: a cheap cloud check on the chip."""
    with Image.open(io.BytesIO(data)) as image:
        pixels = np.asarray(image.convert("RGB"))
    return float(np.mean((pixels > WHITE_LEVEL).all(axis=2)))


def optical_pick(chip, centre, start, end, used_for):
    """The least cloudy Sentinel-2 picture in a window."""
    found = optical.scenes(centre["lon"], centre["lat"], start, end)
    found = [scene for scene in found if scene["cloud_cover_tile"] is not None]
    found.sort(key=lambda scene: scene["cloud_cover_tile"])
    for scene in found[:OPTICAL_TRIES]:
        moment = optical.catalogue.parse_time(scene["time_utc"])
        data = optical.picture(chip, moment - timedelta(hours=1), moment + timedelta(hours=1))
        share = cloudy_share(data)
        if share < CLOUDY_SHARE:
            info = OpticalScene(
                time_utc=moment,
                platform=scene["platform"],
                product=scene["product"],
                cloud_cover_tile=scene["cloud_cover_tile"],
                cloud_share_chip=round(share, 4),
                used_for=used_for,
            )
            return data, info
    return None, None


def optical_pictures(result, chip):
    """Sentinel-2 before and after, around the bracket or the claim."""
    bracket = result.brackets.all_track or result.brackets.same_track
    before_end = bracket.from_utc if bracket else result.claimed.from_utc
    after_start = bracket.to_utc if bracket else result.claimed.to_utc
    centre = result.chip.centre.model_dump()
    out = []
    windows = [
        ["optical_before", before_end - timedelta(days=OPTICAL_DAYS), before_end, "before"],
        ["optical_after", after_start, after_start + timedelta(days=OPTICAL_DAYS), "after"],
    ]
    for kind, start, end, used_for in windows:
        data, scene = optical_pick(chip, centre, start, end, used_for)
        if data is not None:
            out.append([kind, data, scene])
    return out


def radar_pictures(result, prepared, analysis, window):
    stack = prepared.stack
    year = result.claimed.claimed_date.year
    before, after = pictures.radar_rows(result, stack)
    out = []
    for kind, row in [["radar_before", before], ["radar_after", after]]:
        if row is None:
            continue
        title = f"Sentinel-1 VV, {stack.times[row]:%d %b %Y %H:%M} UTC, {stack.groups[row]}"
        data = pictures.radar(stack.vv[row], prepared.mask, title, year, window)
        out.append([kind, data, stack.times[row]])
    if after is not None:
        title = f"Departure from normal, {stack.times[after]:%d %b %Y}"
        data = pictures.change(analysis.departure[after], prepared.mask, title, year, window)
        out.append(["radar_change", data, stack.times[after]])
        if stack.s2 is not None:
            maps = pictures.change_maps(stack, after, prepared.mask, window, year)
            out.append(["change_maps", maps, stack.times[after]])
    return out


def lookup_traces(products):
    """Catalogue entries and signed traces for every product."""
    with ThreadPoolExecutor(TRACE_WORKERS) as pool:
        found = list(pool.map(trace.lookup, products))
    return dict(zip(products, found, strict=True))


def raster_facts(prepared):
    return {
        acquisition.start.isoformat(): {
            "sha256": meta.get("sha256"),
            "products": meta.get("products", []),
        }
        for acquisition, [_, meta] in zip(prepared.found, prepared.fetched, strict=True)
    }


def floor_to(values, decimals):
    """
    Values cut (toward minus infinity) to so many decimals, so a served
    value never reaches a threshold the exact value is below.
    """
    scale = 10.0**decimals
    with np.errstate(invalid="ignore"):
        return np.floor(values * scale + 1e-9) / scale


def corner_points(chip, west, south, east, north):
    xs, ys = chip.to_lonlat().transform([west, east, east, west], [north, north, south, south])
    return {
        name: {"lat": round(y, 7), "lon": round(x, 7)}
        for name, x, y in zip(["NW", "NE", "SE", "SW"], xs, ys, strict=True)
    }


def grid_corner(mask, size_cells, side):
    """Top and left cell of a square of side cells centred on mask."""
    rows, cols = np.nonzero(mask)
    limit = size_cells - side
    top = int(np.clip((rows.min() + rows.max()) // 2 - side // 2, 0, limit))
    left = int(np.clip((cols.min() + cols.max()) // 2 - side // 2, 0, limit))
    return top, left


def fine_side(mask):
    """Cells per side of the 10 m grid: the building and FINE_MARGIN."""
    rows, cols = np.nonzero(mask)
    span = max(rows.max() - rows.min(), cols.max() - cols.min()) + 1
    return int(min(CELL_WINDOW, max(FINE_WINDOW, span + 2 * FINE_MARGIN)))


def cell_grid(result, prepared, analysis, metres=None):
    """
    The departure around the building on each pass of the test period,
    for the map (cells.json beside the result; not part of the record).

    metres 30 (default): every 30 m cell of a window of CELL_WINDOW
    cells. metres 10: every 10 m pixel, the departure per pixel against
    the pixel's own normal (the "pixel" scorer), over the building and
    FINE_MARGIN cells; noisier, as speckle is not averaged. Values cut,
    not rounded, to CELL_DECIMALS; row 0 = north; four corners, as the
    window is square in UTM and turned against north in degrees.
    """
    chip, mask = prepared.chip, prepared.mask
    fine = metres is not None and metres < chip.cell_m
    side = fine_side(mask) if fine else CELL_WINDOW
    top, left = grid_corner(mask, chip.size_cells, side)
    step = config.CELL_PIXELS if fine else 1
    window = (
        slice(top * step, (top + side) * step),
        slice(left * step, (left + side) * step),
    )
    maps = classical.PixelDeparture().maps(prepared.stack) if fine else analysis.departure
    grid_mask = cells.cells_to_pixels(mask) if fine else mask
    west = chip.west + left * chip.cell_m
    north = chip.south + chip.side_m - top * chip.cell_m
    size = side * chip.cell_m

    by_time = {item.time_utc: item for item in result.passes}
    passes = []
    for row, (moment, in_test) in enumerate(zip(prepared.stack.times, prepared.test, strict=True)):
        if not in_test:
            continue
        values = floor_to(maps[row][window].astype(float), CELL_DECIMALS)
        listed = by_time.get(moment)
        passes.append(
            {
                "time_utc": moment.isoformat().replace("+00:00", "Z"),
                "rel_orbit": listed.rel_orbit if listed else None,
                "state": listed.state if listed else None,
                "values": [
                    [None if not np.isfinite(value) else float(value) for value in line]
                    for line in values
                ],
            }
        )
    damage = getattr(result, "damage", None)
    return {
        "claim_id": result.claim_id,
        "measure": "departure",
        "unit": f"spreads from the {'pixel' if fine else 'cell'}'s own normal",
        "threshold": engine.CHANGED_CELL_Z,
        "cell_m": int(chip.pixel_m if fine else chip.cell_m),
        "window": {
            "rows": side * step,
            "cols": side * step,
            "epsg": chip.epsg,
            "corners": corner_points(chip, west, north - size, west + size, north),
        },
        "mask": grid_mask[window].astype(int).tolist(),
        "passes": passes,
        "changed_share": damage.changed_share if damage else None,
        "probability": damage.probability if damage else None,
    }


def grid_name(metres):
    """cells.json for 30 m cells, cells-10m.json for 10 m pixels."""
    return "cells.json" if metres in [None, 30] else f"cells-{metres}m.json"


def cells_of(claim_id, metres=None):
    path = claim_folder(claim_id) / grid_name(metres)
    if not path.exists():
        raise KeyError(f"no cells for {claim_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def pair_change_image(result, folder, pair, bounds):
    """The change between the before and after pictures on the page."""
    (before, first), (after, second) = pair["optical_before"], pair["optical_after"]
    data = pictures.pair_change(before, after, optical.GAIN)
    (folder / "optical_change.png").write_bytes(data)
    width, height = size_of(data)
    title = f"Change between {first.time_utc:%d %b %Y} and {second.time_utc:%d %b %Y}"
    return image_ref(
        result,
        "optical_change.png",
        "optical_change",
        "sentinel-2-l2a",
        title,
        width,
        height,
        bounds=bounds,
        date_utc=second.time_utc,
    )


def save(result, prepared, analysis, with_optical=True, with_traces=True):
    """Write pictures, record and result.json; return the Result."""
    folder = claim_folder(result.claim_id)
    images_folder = folder / "images"
    images_folder.mkdir(parents=True, exist_ok=True)
    images = []

    data = pictures.curve(result)
    (images_folder / "curve.png").write_bytes(data)
    width, height = size_of(data)
    images.append(
        image_ref(result, "curve.png", "curve", "engine", "Change score per pass", width, height)
    )

    window = cells.detail_window(prepared.mask, prepared.chip)
    bounds = cells.window_bounds(prepared.chip, window)
    for kind, data, moment in radar_pictures(result, prepared, analysis, window):
        name = f"{kind}.png"
        (images_folder / name).write_bytes(data)
        width, height = size_of(data)
        if kind == "change_maps":
            title = "Change maps: dNBR, CVA, S1 log-ratio"
            source = "engine"
        elif kind == "optical_change":
            title = "Change-vector magnitude (S2 reflectance)"
            source = "sentinel-2-l2a"
        elif kind == "radar_change":
            title = "Radar change"
            source = "sentinel-1-grd"
        else:
            title = f"Radar, {moment:%d %b %Y}"
            source = "sentinel-1-grd"
        images.append(
            image_ref(
                result,
                name,
                kind,
                source,
                title,
                width,
                height,
                bounds=bounds,
                date_utc=moment,
            )
        )

    scenes = []
    pair = {}
    if with_optical:
        for kind, data, scene in optical_pictures(result, prepared.chip):
            name = f"{kind}.png"
            data = pictures.crop_png(data, window, prepared.chip.size_px)
            (images_folder / name).write_bytes(data)
            width, height = size_of(data)
            images.append(
                image_ref(
                    result,
                    name,
                    kind,
                    "sentinel-2-l2a",
                    f"Sentinel-2, {scene.time_utc:%d %b %Y}",
                    width,
                    height,
                    bounds=bounds,
                    date_utc=scene.time_utc,
                    product=scene.product,
                )
            )
            scenes.append(scene)
            pair[kind] = (data, scene)
        if len(pair) == 2:
            images.append(pair_change_image(result, images_folder, pair, bounds))

    products = sorted(
        {name for item in result.passes if item.valid for name in item.product.split(", ")}
    )
    traces = lookup_traces(products) if with_traces else {}
    manifest = record.manifest_for(result, raster_facts(prepared), traces)
    record_folder = record.folder_of(result.record_id)
    files = record.write(manifest, record_folder)

    url = settings().verify_url.format(record_id=result.record_id)
    final = result.model_copy(
        update={
            "images": images,
            "optical": scenes,
            "record": result.record.model_copy(
                update={
                    "signed": True,
                    "timestamped": timestamp.TOKEN in files,
                    "files": files,
                    "verify_url": url,
                    "qr_url": f"/api/results/{result.claim_id}/qr.png",
                }
            ),
        }
    )
    for metres in HEAT_METRES:
        grid = cell_grid(final, prepared, analysis, metres)
        (folder / grid_name(metres)).write_text(
            json.dumps(grid, separators=(",", ":")), encoding="utf-8"
        )
    (folder / "result.json").write_text(final.model_dump_json(indent=1), encoding="utf-8")
    (record_folder / "result.json").write_text(final.model_dump_json(indent=1), encoding="utf-8")
    return final


def load(claim_id):
    path = claim_folder(claim_id) / "result.json"
    if not path.exists():
        raise KeyError(claim_id)
    return Result.model_validate_json(path.read_text(encoding="utf-8"))


def load_record_result(record_id):
    path = record.folder_of(record_id) / "result.json"
    if not path.exists():
        raise KeyError(record_id)
    return Result.model_validate_json(path.read_text(encoding="utf-8"))


def image(claim_id, name):
    path = claim_folder(claim_id) / "images" / name
    if not path.exists() or path.parent.name != "images":
        raise KeyError(name)
    return path.read_bytes()


def all_results():
    root = settings().results / "claims"
    out = []
    for path in sorted(root.glob("*/result.json")):
        out.append(json.loads(path.read_text(encoding="utf-8")))
    return out
