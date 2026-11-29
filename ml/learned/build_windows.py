"""
Build the training and validation windows for the learned scorers.

Areas come from ml/split.json. Per area, chips of 3 km cover its
destroyed and severe UNOSAT points greedily (the validation area reuses
the Kyiv-west chips of backtest/unosat_chips.json). Per chip the
Sentinel-1A passes from NORMAL_START to 24 Feb 2022 form the normal,
and the passes from the UNOSAT image date to AFTER_DAYS later are the
"after" passes. Only Sentinel-1A, because Sentinel-1B stopped in
December 2021 and every "after" pass is 1A.

Windows (orbitrust.learned): on every "after" pass at each labelled
point (its class kept) and at OSM buildings with no UNOSAT point within
CLEAR_M (class 0), and on BEFORE_PASSES normal passes at each point of
classes 1 to 4 (kind "before", which is a negative). Points within
dated_case_buffer_km of a dated back-test case are left out.

Usage:
    python ml/learned/build_windows.py --dry-run
    python ml/learned/build_windows.py [--roles train,validation,test]
        [--out learned]
"""

import os
import sys
import json
import argparse
from pathlib import Path
from datetime import datetime, timedelta, timezone

import pyogrio
import numpy as np
import geopandas as gpd
from shapely.geometry import Point

from orbitrust.config import settings
from orbitrust import catalogue, cells, engine, learned, rasters

ROOT = Path(__file__).resolve().parents[2]
SPLIT = ROOT / "ml" / "split.json"
CHIPS = ROOT / "backtest" / "unosat_chips.json"
CASES = ROOT / "backtest" / "cases.json"
DATA = Path(os.environ.get("ORBITRUST_DATA", ROOT.parent / "space-hack" / "data"))
LABELS = DATA / "damage" / "eth-zurich" / "unosat_labels.geojson"
AOIS = DATA / "damage" / "eth-zurich" / "unosat_aois.geojson"
NORMAL_START = datetime(2021, 10, 1, tzinfo=timezone.utc)
NORMAL_END = datetime(2022, 2, 24, tzinfo=timezone.utc)
AFTER_DAYS = 20
PLATFORM = "S1A"
INNER_HALF_M = 1200
MAX_CHIPS = 3
MIN_NEW = 15
CLEAR_M = 50
MIN_BUILDING_M2 = 100
NEGATIVE_RATIO = 2
BEFORE_PASSES = 2
SEED = 2022


def out_dir(folder="learned"):
    return settings().cache / folder


def image_date(points):
    """The image date with the most destroyed or severe points."""
    severe = points[points["damage"].isin([1, 2])]
    return severe["date"].dt.date.value_counts().index[0]


def far_from_cases(points, buffer_km):
    """Points farther than buffer_km from every dated case."""
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    cases = cases["cases"] if isinstance(cases, dict) else cases
    centres = gpd.GeoSeries([Point(case["centroid"]) for case in cases], crs=4326)
    near = centres.to_crs(3857).buffer(buffer_km * 1000).union_all()
    return points[~points.to_crs(3857).within(near)]


def greedy_centres(points):
    """Chip centres that cover the most destroyed and severe points."""
    metric = points.to_crs(3857)
    severe = metric[metric["damage"].isin([1, 2])]
    xs = severe.geometry.x.to_numpy()
    ys = severe.geometry.y.to_numpy()
    covered = np.zeros(len(severe), dtype=bool)
    out = []
    scale = 1 / np.cos(np.radians(points.geometry.y.mean()))
    reach = INNER_HALF_M * scale
    while len(out) < MAX_CHIPS:
        best = [0, None]
        for index in np.flatnonzero(~covered):
            inside = (np.abs(xs - xs[index]) <= reach) & (np.abs(ys - ys[index]) <= reach)
            new = int(np.sum(inside & ~covered))
            if new > best[0]:
                best = [new, index]
        if best[0] < MIN_NEW:
            break
        index = best[1]
        covered |= (np.abs(xs - xs[index]) <= reach) & (np.abs(ys - ys[index]) <= reach)
        point = gpd.GeoSeries([Point(xs[index], ys[index])], crs=3857).to_crs(4326)[0]
        out.append([point.x, point.y])
    return out


def chips_for(aoi, points, role):
    if role in ["validation", "test"]:
        chips = json.loads(CHIPS.read_text(encoding="utf-8"))
        return [chip["centre"] for chip in chips if chip["aoi"] == aoi]
    return greedy_centres(points)


def passes_for(lon, lat, image):
    """Sentinel-1A passes of the normal and of the "after" window."""
    after_start = datetime.combine(image, datetime.min.time(), timezone.utc)
    after_end = after_start + timedelta(days=AFTER_DAYS)
    found = catalogue.acquisitions(lon, lat, NORMAL_START, after_end)
    return [
        item
        for item in found
        if item.platform == PLATFORM
        and (item.start < NORMAL_END or after_start <= item.start <= after_end)
    ]


def cell_of(chip, x, y):
    col = int((x - chip.west) // chip.cell_m)
    row = int((chip.south + chip.side_m - y) // chip.cell_m)
    return row, col


def inside(chip, row, col):
    low = learned.HALF
    high = chip.size_cells - learned.HALF
    return low <= row < high and low <= col < high


def negatives(chip, aoi_shape, points, generator, limit):
    """OSM buildings in the chip with no UNOSAT point within CLEAR_M."""
    west, south, east, north = chip.bounds_lonlat()
    frame = pyogrio.read_dataframe(
        settings().buildings, bbox=(west, south, east, north), columns=["id"]
    )
    frame = frame[frame.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(chip.epsg)
    frame = frame[frame.area >= MIN_BUILDING_M2].drop_duplicates("id")
    frame = frame[frame.centroid.within(aoi_shape.to_crs(chip.epsg).union_all())]
    near = gpd.sjoin_nearest(
        frame[["id", "geometry"]], points.to_crs(chip.epsg)[["geometry"]], max_distance=CLEAR_M
    )
    frame = frame[~frame["id"].isin(near["id"])]
    order = generator.permutation(len(frame))[:limit]
    centres = frame.geometry.centroid.iloc[order]
    return list(zip(frame["id"].iloc[order], centres.x, centres.y, strict=True))


def chip_windows(centre, aoi_shape, points, every_point, image, generator, seen):
    lon, lat = centre
    chip = cells.chip_around(lon, lat)
    found = passes_for(lon, lat, image)
    fetched = engine.fetch_all(chip, found)
    stack, _, _ = engine.load_stack(chip, found, fetched, NORMAL_END, set())
    if not len(stack.times):
        return []
    maps = learned.departure_cells(stack)
    after_start = datetime.combine(image, datetime.min.time(), timezone.utc)
    after = [index for index, moment in enumerate(stack.times) if moment >= after_start]
    normal = [index for index, flag in enumerate(stack.normal) if flag]

    sites = []
    local = points.to_crs(chip.epsg)
    for unosat_id, damage, geometry in zip(
        local["unosat_id"], local["damage"], local.geometry, strict=True
    ):
        row, col = cell_of(chip, geometry.x, geometry.y)
        if inside(chip, row, col) and f"p{unosat_id}" not in seen:
            seen.add(f"p{unosat_id}")
            sites.append([f"p{unosat_id}", int(damage), row, col])
    count = sum(1 for site in sites if 1 <= site[1] <= 4)
    for building_id, x, y in negatives(
        chip, aoi_shape, every_point, generator, NEGATIVE_RATIO * count
    ):
        row, col = cell_of(chip, x, y)
        if inside(chip, row, col) and f"b{building_id}" not in seen:
            seen.add(f"b{building_id}")
            sites.append([f"b{building_id}", 0, row, col])
    if not sites:
        return []

    rows = [site[2] for site in sites]
    cols = [site[3] for site in sites]
    batch = learned.windows(maps, rows, cols)
    known = learned.centre_known(maps, rows, cols)
    out = []
    for position, [site_id, damage, row, col] in enumerate(sites):
        place = [site_id, chip.key, row, col]
        for index in after:
            if known[index, position]:
                out.append([batch[index, position], damage, "after", *place])
        if 1 <= damage <= 4:
            chosen = [index for index in normal if known[index, position]]
            picks = generator.permutation(len(chosen))[:BEFORE_PASSES]
            for pick in picks:
                out.append([batch[chosen[pick], position], damage, "before", *place])
    return out


def plan(areas, points_by_aoi):
    """Chips and passes per area, with the count of uncached rasters."""
    rows = []
    for aoi, role in areas:
        points = points_by_aoi[aoi]
        image = image_date(points)
        for centre in chips_for(aoi, points[points["date"].dt.date == image], role):
            chip = cells.chip_around(*centre)
            found = passes_for(centre[0], centre[1], image)
            new = sum(1 for item in found if not rasters.cache_paths(chip, item)[0].exists())
            rows.append([aoi, role, str(image), centre, len(found), new])
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--roles", default="train,validation")
    parser.add_argument("--out", default="learned", help="folder in the cache")
    args = parser.parse_args(argv)

    split = json.loads(SPLIT.read_text(encoding="utf-8"))
    areas = [[aoi, role] for role in args.roles.split(",") for aoi in split[role]]
    labels = gpd.read_file(LABELS)
    labels = far_from_cases(labels, split["dated_case_buffer_km"])
    aois = gpd.read_file(AOIS)
    points_by_aoi = {aoi: labels[labels["aoi"] == aoi] for aoi, _ in areas}

    if args.dry_run:
        rows = plan(areas, points_by_aoi)
        for row in rows:
            print(*row, file=sys.stderr)
        print("chips", len(rows), "new rasters", sum(row[5] for row in rows), file=sys.stderr)
        return 0

    out_dir(args.out).mkdir(parents=True, exist_ok=True)
    generator = np.random.default_rng(SEED)
    for aoi, role in areas:
        points = points_by_aoi[aoi]
        image = image_date(points)
        dated = points[points["date"].dt.date == image]
        aoi_shape = aois[aois["aoi"] == aoi]
        seen = set()
        found = []
        for centre in chips_for(aoi, dated, role):
            found += chip_windows(centre, aoi_shape, dated, points, image, generator, seen)
        if not found:
            continue
        np.savez_compressed(
            out_dir(args.out) / f"{aoi}.npz",
            x=np.stack([item[0] for item in found]).astype("float16"),
            damage=np.array([item[1] for item in found], dtype="int8"),
            kind=np.array([item[2] for item in found]),
            site=np.array([item[3] for item in found]),
            chip=np.array([item[4] for item in found]),
            row=np.array([item[5] for item in found], dtype="int16"),
            col=np.array([item[6] for item in found], dtype="int16"),
            image=np.array(str(image)),
        )
        print(aoi, role, len(found), "windows", file=sys.stderr)
    return 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
