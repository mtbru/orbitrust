"""
Detection numbers on UNOSAT points: damaged against undamaged buildings.

For one 3 km chip, every OpenStreetMap building above a size limit is
scored by every scorer and ranked among its own 300 patches.
Damaged means a UNOSAT point of class 1 (destroyed) or 2 (severe) within
20 m of the outline; undamaged means no UNOSAT point within 50 m and
inside the area UNOSAT assessed.
Classes 3 and 4 are left out.

UNOSAT dates its image, not the event, so the claimed date is set
inside the known period of fighting, and "after" runs from the start of
the war to the image date.
Per scorer the report gives the AUC of the highest rank after the
start, and verdict-level detection and false alarms.
Scorers already in an existing report of the same chip and date are
kept, so new scorers can be added later.

Usage:
    python backtest/unosat.py --name irpin --centre 30.25232,50.52764
        --claimed 2022-03-10 --start 2022-02-24 --image 2022-03-31
"""

import sys
import json
import argparse
from pathlib import Path
from datetime import date, datetime, timezone

import pyogrio
import numpy as np
import geopandas as gpd
from shapely.geometry import box

from orbitrust.config import settings
from orbitrust.contracts import Claim
from orbitrust import cells, engine, scoring

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
LABELS = "damage/eth-zurich/unosat_labels.geojson"
AOIS = "damage/eth-zurich/unosat_aois.geojson"
DAMAGED_M = 20
CLEAR_M = 50
EDGE_M = 300
DETECTED = ["supported", "date_differs"]


def auc(positive, negative):
    """Probability that a damaged building outranks an undamaged one."""
    positive = np.asarray(positive, dtype=float)
    negative = np.asarray(negative, dtype=float)
    if len(positive) == 0 or len(negative) == 0:
        return None
    greater = (positive[:, None] > negative[None, :]).mean()
    ties = (positive[:, None] == negative[None, :]).mean()
    return round(float(greater + ties / 2), 4)


def buildings_in(chip, min_area):
    """OSM outlines inside the chip and away from its edge."""
    west, south, east, north = chip.bounds_lonlat()
    frame = pyogrio.read_dataframe(
        settings().buildings, bbox=(west, south, east, north), columns=["id", "building"]
    )
    frame = frame[frame.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(chip.epsg)
    inner = box(*chip.bbox).buffer(-EDGE_M)
    frame = frame[frame.area >= min_area]
    return frame[frame.geometry.within(inner)].drop_duplicates("id")


def labelled(frame, chip, data, image):
    """Damaged, undamaged or left out, from that image's points."""
    points = gpd.read_file(data / LABELS).to_crs(chip.epsg)
    points = points[points["date"].dt.date == image]
    assessed = gpd.read_file(data / AOIS).to_crs(chip.epsg)
    assessed = assessed[assessed["aoi"].isin(points["aoi"].unique())].union_all()

    labels = []
    for geometry in frame.geometry:
        near = points[points.distance(geometry) <= CLEAR_M]
        close = near[near.distance(geometry) <= DAMAGED_M]
        if close["damage"].isin([1, 2]).any():
            labels.append("damaged")
        elif near.empty and assessed.contains(geometry.centroid):
            labels.append("undamaged")
        else:
            labels.append("left_out")
    return labels


def evaluate(prepared, frame, labels, scorer, claimed, start, image_end):
    rows = []
    for [building_id, geometry, label] in zip(frame["id"], frame.geometry, labels, strict=True):
        if label == "left_out":
            continue
        footprint = cells.unproject(geometry, prepared.chip)
        mask = cells.footprint_mask(footprint, prepared.chip)
        analysis = engine.analyse(
            prepared.stack,
            prepared.tracks,
            prepared.test,
            mask,
            cells.seed_for(footprint, claimed),
            scorer,
            claimed,
            float(geometry.area),
        )
        calls = analysis.decision.calls
        after = [
            calls.rank[row]
            for row, moment in enumerate(prepared.stack.times)
            if calls.scored[row] and start <= moment <= image_end
        ]
        before = [
            calls.rank[row]
            for row, moment in enumerate(prepared.stack.times)
            if calls.scored[row] and moment < start
        ]
        rows.append(
            {
                "id": building_id,
                "label": label,
                "area_m2": round(float(geometry.area)),
                "verdict": analysis.decision.verdict,
                "max_rank_after": round(float(max(after)), 4) if after else None,
                "max_rank_before": round(float(max(before)), 4) if before else None,
            }
        )
    return rows


def summary(rows):
    damaged = [row for row in rows if row["label"] == "damaged"]
    clear = [row for row in rows if row["label"] == "undamaged"]
    hits = sum(1 for row in damaged if row["verdict"] in DETECTED)
    alarms = sum(1 for row in clear if row["verdict"] in DETECTED)
    return {
        "damaged": len(damaged),
        "undamaged": len(clear),
        "auc_max_rank_after": auc(
            [row["max_rank_after"] or 0 for row in damaged],
            [row["max_rank_after"] or 0 for row in clear],
        ),
        "detected_damaged": hits,
        "detected_undamaged": alarms,
        "recall": round(hits / len(damaged), 3) if damaged else None,
        "false_alarm_rate": round(alarms / len(clear), 3) if clear else None,
        "precision": round(hits / (hits + alarms), 3) if hits + alarms else None,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--name", required=True)
    parser.add_argument("--centre", required=True, help="lon,lat of the chip centre")
    parser.add_argument("--claimed", required=True)
    parser.add_argument("--start", required=True, help="first day of fighting")
    parser.add_argument("--image", required=True, help="date of the UNOSAT image")
    parser.add_argument("--min-area", type=float, default=2000)
    parser.add_argument("--data", default="../space-hack/data")
    parser.add_argument("--scorers", default=",".join(sorted(scoring.SCORERS)))
    args = parser.parse_args(argv)

    lon, lat = [float(value) for value in args.centre.split(",")]
    claimed = date.fromisoformat(args.claimed)
    start = datetime.fromisoformat(args.start).replace(tzinfo=timezone.utc)
    image = date.fromisoformat(args.image)
    image_end = datetime.combine(image, datetime.max.time(), timezone.utc)

    chip = cells.chip_around(lon, lat)
    centre = cells.unproject(box(*chip.bbox).centroid.buffer(15), chip)
    claim = Claim(claim_id=f"unosat-{args.name}", footprint=centre, claimed_date=claimed)
    prepared = engine.prepare(claim, chip=chip)
    frame = buildings_in(chip, args.min_area)
    labels = labelled(frame, chip, Path(args.data), image)
    print(
        args.name,
        "buildings",
        len(frame),
        {k: labels.count(k) for k in set(labels)},
        file=sys.stderr,
    )

    path = OUT / f"unosat-{args.name}.json"
    report = {"name": args.name, "chip": chip.key, "claimed": args.claimed, "scorers": {}}
    if path.exists():
        before = json.loads(path.read_text(encoding="utf-8"))
        if before["chip"] == chip.key and before["claimed"] == args.claimed:
            report["scorers"] = before["scorers"]
    for name in args.scorers.split(","):
        rows = evaluate(prepared, frame, labels, scoring.scorer(name), claimed, start, image_end)
        report["scorers"][name] = {"summary": summary(rows), "rows": rows}
        print(name, report["scorers"][name]["summary"], file=sys.stderr)

    OUT.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
