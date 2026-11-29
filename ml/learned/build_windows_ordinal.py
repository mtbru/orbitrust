"""
Build training windows for the ordinal CNN prototype.

Only "after" windows at UNOSAT points of classes 1-4; no negatives (no
OSM buildings file needed) and no "before" windows. Reuses build_windows
functions where possible, so the window format matches cnn_c12's.

Usage:
    python ml/learned/build_windows_ordinal.py --roles train,validation
"""

import os
import sys
import json
import argparse
from pathlib import Path
from datetime import datetime, timezone

import pyogrio
import numpy as np
import geopandas as gpd
from shapely.geometry import Point

from orbitrust.config import settings
from orbitrust import catalogue, cells, engine, learned, rasters

ROOT = Path(__file__).resolve().parents[2]
SPLIT = Path(os.environ.get("ORB_ORDINAL_SPLIT", ROOT / "ml" / "split.json"))
CASES = ROOT / "backtest" / "cases.json"
DATA = Path(os.environ.get("ORBITRUST_DATA", ROOT.parent / "space-hack" / "data"))
LABELS = DATA / "damage" / "eth-zurich" / "unosat_labels.geojson"
AOIS = DATA / "damage" / "eth-zurich" / "unosat_aois.geojson"
CHIPS = ROOT / "backtest" / "unosat_chips.json"

# Mirror build_windows.py
from ml.learned.build_windows import (
    NORMAL_START, NORMAL_END, AFTER_DAYS, PLATFORM, INNER_HALF_M, MAX_CHIPS,
    MIN_NEW, SEED, image_date, far_from_cases, greedy_centres, chips_for,
    passes_for, cell_of, inside,
)


BEFORE_PASSES_PER_SITE = 2  # normal-period windows per site, labelled undamaged


def chip_windows_ordinal(centre, points, image, seen, generator):
    """'after' windows labelled with UNOSAT class, plus 'before' windows
    at the same points labelled class 0 (undamaged)."""
    lon, lat = centre
    chip = cells.chip_around(lon, lat)
    found = passes_for(lon, lat, image)
    fetched = engine.fetch_all(chip, found)
    stack, _, _ = engine.load_stack(chip, found, fetched, NORMAL_END, set())
    if not len(stack.times):
        return []
    maps = learned.departure_cells(stack)
    after_start = datetime.combine(image, datetime.min.time(), timezone.utc)
    after = [i for i, m in enumerate(stack.times) if m >= after_start]
    normal = [i for i, flag in enumerate(stack.normal) if flag]

    sites = []
    local = points.to_crs(chip.epsg)
    for unosat_id, damage, geometry in zip(
        local["unosat_id"], local["damage"], local.geometry, strict=True
    ):
        if not (1 <= int(damage) <= 4):
            continue
        row, col = cell_of(chip, geometry.x, geometry.y)
        if inside(chip, row, col) and f"p{unosat_id}" not in seen:
            seen.add(f"p{unosat_id}")
            sites.append([f"p{unosat_id}", int(damage), row, col])
    if not sites:
        return []

    rows = [s[2] for s in sites]
    cols = [s[3] for s in sites]
    batch = learned.windows(maps, rows, cols)
    known = learned.centre_known(maps, rows, cols)
    out = []
    for pos, [site_id, damage, row, col] in enumerate(sites):
        for idx in after:
            if known[idx, pos]:
                out.append([batch[idx, pos], damage, "after", site_id, chip.key, row, col])
        chosen = [idx for idx in normal if known[idx, pos]]
        picks = generator.permutation(len(chosen))[:BEFORE_PASSES_PER_SITE]
        for pick in picks:
            idx = chosen[pick]
            out.append([batch[idx, pos], 0, "before", site_id, chip.key, row, col])
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--roles", default="train,validation")
    parser.add_argument("--out", default="learned_ordinal")
    args = parser.parse_args(argv)

    split = json.loads(SPLIT.read_text(encoding="utf-8"))
    areas = [[aoi, role] for role in args.roles.split(",") for aoi in split[role]]
    labels = gpd.read_file(LABELS)
    labels = far_from_cases(labels, split["dated_case_buffer_km"])
    points_by_aoi = {aoi: labels[labels["aoi"] == aoi] for aoi, _ in areas}

    out_dir = settings().cache / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    generator = np.random.default_rng(SEED)
    for aoi, role in areas:
        points = points_by_aoi[aoi]
        if len(points) == 0:
            print(aoi, role, "no points, skipping", file=sys.stderr)
            continue
        image = image_date(points)
        dated = points[points["date"].dt.date == image]
        seen = set()
        found = []
        centres = chips_for(aoi, dated, role)
        print(aoi, role, "image", image, "chips", len(centres), file=sys.stderr)
        for centre in centres:
            found += chip_windows_ordinal(centre, dated, image, seen, generator)
        if not found:
            print(aoi, role, "no windows", file=sys.stderr)
            continue
        np.savez_compressed(
            out_dir / f"{aoi}.npz",
            x=np.stack([item[0] for item in found]).astype("float16"),
            damage=np.array([item[1] for item in found], dtype="int8"),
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
