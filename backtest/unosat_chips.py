"""
Pick one 3 km chip per UNOSAT area for backtest/unosat.py.

The areas and their roles were fixed before any of them was scored:
"dev" areas may be looked at while the method changes, "test" areas
are scored once at the end.
Only areas whose damage happened by early May 2022 qualify, because
the normal must end before 24 Feb 2022, so the claimed date is at most
25 Mar and the stack ends 45 days later.

Per area, chips are chosen greedily: each next centre is the damaged
building whose 2.4 km inner square holds the most damaged OSM
buildings above the size limit that no earlier chip holds, until a chip
would add fewer than MIN_NEW or the area has MAX_CHIPS.
A building inside two chips counts once, in the first.

Usage:
    python backtest/unosat_chips.py
"""

import sys
import json
from pathlib import Path
from datetime import date

import pyogrio
import numpy as np
import geopandas as gpd

from orbitrust import cells
from orbitrust.config import settings

HERE = Path(__file__).resolve().parent
DATA = HERE.parent.parent / "space-hack" / "data"
LABELS = "damage/eth-zurich/unosat_labels.geojson"
AOIS = "damage/eth-zurich/unosat_aois.geojson"
OUT = HERE / "unosat_chips.json"
CLAIMED = "2022-03-25"
START = "2022-02-24"
LAST_IMAGE = date(2022, 5, 31)
MIN_AREA = 1000
INNER_HALF_M = 1200
DAMAGED_M = 20
CLEAR_M = 50
MIN_NEW = 2
MAX_CHIPS = 6
AREAS = [
    {"name": "kyiv-west", "aoi": "UKR2", "role": "dev"},
    {"name": "chernihiv", "aoi": "UKR6", "role": "test"},
    {"name": "borodyanka", "aoi": "UKR8", "role": "test"},
    {"name": "makariv", "aoi": "UKR9", "role": "test"},
    {"name": "trostianets", "aoi": "UKR13", "role": "test"},
    {"name": "okhtyrka", "aoi": "UKR15", "role": "test"},
    {"name": "mariupol", "aoi": "UKR1", "role": "test"},
]


def image_date(points):
    """The image date with the most destroyed or severe points."""
    severe = points[points["damage"].isin([1, 2])]
    days = severe["date"].dt.date
    counts = days[days <= LAST_IMAGE].value_counts()
    return counts.index[0] if len(counts) else None


def buildings(aoi, epsg):
    west, south, east, north = aoi.to_crs(4326).total_bounds
    frame = pyogrio.read_dataframe(
        settings().buildings, bbox=(west, south, east, north), columns=["id"]
    )
    frame = frame[frame.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(epsg)
    return frame[frame.area >= MIN_AREA].drop_duplicates("id").reset_index(drop=True)


def label(frame, points, outline):
    """
    damaged, undamaged or left_out per building, as unosat.py does.
    """
    near = gpd.sjoin_nearest(
        frame[["geometry"]],
        points[["damage", "geometry"]],
        max_distance=CLEAR_M,
        distance_col="distance",
        how="left",
    )
    out = []
    for index in range(len(frame)):
        rows = near.loc[[index]]
        close = rows[rows["distance"] <= DAMAGED_M]
        if close["damage"].isin([1, 2]).any():
            out.append("damaged")
        elif rows["distance"].isna().all() and outline.contains(frame.geometry[index].centroid):
            out.append("undamaged")
        else:
            out.append("left_out")
    return np.array(out)


def centres(frame, labels):
    """Greedy chip centres and the damaged buildings each one adds."""
    xs = frame.geometry.centroid.x.to_numpy()
    ys = frame.geometry.centroid.y.to_numpy()
    damaged = labels == "damaged"
    covered = np.zeros(len(frame), dtype=bool)
    out = []
    while len(out) < MAX_CHIPS:
        best = [0, None]
        for index in np.flatnonzero(damaged & ~covered):
            inside = (np.abs(xs - xs[index]) <= INNER_HALF_M) & (
                np.abs(ys - ys[index]) <= INNER_HALF_M
            )
            new = int(np.sum(inside & damaged & ~covered))
            if new > best[0]:
                best = [new, index]
        if best[0] < MIN_NEW:
            break
        index = best[1]
        inside = (np.abs(xs - xs[index]) <= INNER_HALF_M) & (
            np.abs(ys - ys[index]) <= INNER_HALF_M
        )
        out.append([index, best[0], int(np.sum(inside & (labels == "undamaged") & ~covered))])
        covered |= inside
    return out


def pick(area, points, aois):
    chosen = points[points["aoi"] == area["aoi"]]
    image = image_date(chosen)
    chosen = chosen[chosen["date"].dt.date == image]
    aoi = aois[aois["aoi"] == area["aoi"]]
    lon, lat = chosen.to_crs(4326).geometry.union_all().centroid.coords[0]
    epsg = cells.utm_epsg(lon, lat)
    frame = buildings(aoi, epsg)
    labels = label(frame, chosen.to_crs(epsg), aoi.to_crs(epsg).union_all())
    out = []
    for number, [index, damaged, undamaged] in enumerate(centres(frame, labels), start=1):
        centre = gpd.GeoSeries([frame.geometry.centroid[index]], crs=epsg).to_crs(4326)[0]
        out.append(
            {
                "name": f"{area['name']}-{number}",
                "aoi": area["aoi"],
                "role": area["role"],
                "image": str(image),
                "claimed": CLAIMED,
                "start": START,
                "centre": [round(centre.x, 5), round(centre.y, 5)],
                "damaged_new": damaged,
                "undamaged_new": undamaged,
            }
        )
    return out


def main():
    points = gpd.read_file(DATA / LABELS)
    aois = gpd.read_file(DATA / AOIS)
    picked = []
    for area in AREAS:
        for found in pick(area, points, aois):
            print(found, file=sys.stderr)
            picked.append(found)
    OUT.write_text(json.dumps(picked, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
