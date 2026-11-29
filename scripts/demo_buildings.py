"""
A small buildings GeoPackage for the demo, in the layout of the HOT
export that ORBITRUST_BUILDINGS names (columns id, building, name).

It holds the outlines the back-test uses, so a claim picked on the map
runs on the same outline as the back-test: the dated cases' drawn
outlines from backtest/cases.json (OpenStreetMap no longer has the
Kharkiv Epicentr), the outlines stored with the examples
(src/orbitrust/service/examples.json) and every OpenStreetMap outline
in the engine's cache (cache/osm). --extra adds the buildings of
another GeoPackage around them, minus any that overlap a case outline.

Usage:
    python scripts/demo_buildings.py --out cache/demo-buildings.gpkg
    python scripts/demo_buildings.py --extra x.gpkg --out out.gpkg
"""

import json
import argparse
from pathlib import Path

import geopandas
import pyogrio
from shapely.geometry import shape

REPO = Path(__file__).resolve().parents[1]
CASES = REPO / "backtest" / "cases.json"
EXAMPLES = REPO / "src" / "orbitrust" / "service" / "examples.json"
OVERLAP_SHARE = 0.2


def case_rows():
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    return [
        {
            "id": f"case/{case['key']}",
            "building": "yes",
            "name": case["name"],
            "geometry": shape(case["footprint"]),
        }
        for case in cases
        if case.get("footprint")
    ]


def example_rows():
    examples = json.loads(EXAMPLES.read_text(encoding="utf-8"))["examples"]
    return [
        {
            "id": item["building_id"],
            "building": "yes",
            "name": item["label"],
            "geometry": shape(item["footprint"]),
        }
        for item in examples
        if item.get("footprint")
    ]


def cached_rows(folder):
    rows = []
    for path in sorted(Path(folder).glob("*.json")):
        found = json.loads(path.read_text(encoding="utf-8"))
        tags = found.get("tags", {})
        rows.append(
            {
                "id": found["building_id"],
                "building": tags.get("building", "yes"),
                "name": tags.get("name"),
                "geometry": shape(found["footprint"]),
            }
        )
    return rows


def without_overlaps(frame, outlines):
    """Drop features sharing over OVERLAP_SHARE of their area."""
    keep = []
    for geometry in frame.geometry:
        area = geometry.area or 1.0
        keep.append(all(geometry.intersection(o).area / area <= OVERLAP_SHARE for o in outlines))
    return frame[keep]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--cache", default=str(REPO / "cache"), help="the engine's cache folder")
    parser.add_argument("--extra", default="", help="another buildings GeoPackage to add")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    own = case_rows() + example_rows() + cached_rows(Path(args.cache) / "osm")
    seen = set()
    own = [row for row in own if not (row["id"] in seen or seen.add(row["id"]))]
    frame = geopandas.GeoDataFrame(own, crs="EPSG:4326")
    if args.extra:
        extra = pyogrio.read_dataframe(args.extra)
        extra = extra[~extra["id"].astype(str).isin(seen)]
        extra = without_overlaps(extra, [row["geometry"] for row in own])
        extra = extra[["id", "building", "name", "geometry"]]
        frame = geopandas.GeoDataFrame(
            list(frame.to_dict("records")) + list(extra.to_dict("records")), crs="EPSG:4326"
        )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    frame.to_file(out, layer="buildings", driver="GPKG")
    print(f"{out}: {len(frame)} outlines ({len(own)} from the back-test and the cache)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
