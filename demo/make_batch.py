"""
Write demo/claims.json: made-up claims for the Register demo.

Every claim is invented; the buildings and dates are public cases.
It mixes the dated back-test cases (one with a wrong date on purpose,
and the intact Epicentr store), and Irpin buildings that UNOSAT
assessed, one block with five claims to show grouping.

Usage:
    python demo/make_batch.py
"""

import sys
import json
from pathlib import Path

import pyogrio

from orbitrust import footprints
from orbitrust.config import settings

HERE = Path(__file__).resolve().parent
CASES = HERE.parent / "backtest" / "cases.json"
IRPIN = HERE.parent / "backtest" / "out" / "unosat-irpin.json"
IRPIN_DATE = "2022-03-10"
FLATS = 5
CASE_DATES = {
    "kharkiv_epicentr": ["2024-05-25", "2024-06-10"],
    "kremenchuk_amstor": ["2022-06-27"],
    "mukachevo_flex": ["2025-08-21"],
    "mariupol_theatre": ["2022-03-16"],
}
INTACT = {
    "label": "Epicentr K, Gagarina 352, Kharkiv (store not hit)",
    "osm": "way/128161999",
    "centre": [36.27489, 49.909302],
    "date": "2024-05-25",
}


def case_claims():
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    out = []
    for case in cases:
        for number, day in enumerate(CASE_DATES.get(case["key"], []), start=1):
            claim = {
                "claim_id": f"demo-{case['key'].replace('_', '-')}-{number}",
                "label": case["name"] + (" (wrong date on purpose)" if number > 1 else ""),
                "claimed_date": day,
            }
            if case.get("footprint"):
                claim["footprint"] = case["footprint"]
            else:
                lon, lat = case["centroid"]
                claim["footprint"] = footprints.by_id_anywhere(case["osm"], lon, lat)["footprint"]
            out.append(claim)
    return out


def irpin_claims():
    report = json.loads(IRPIN.read_text(encoding="utf-8"))
    rows = report["scorers"]["departure"]["rows"]
    centre = [30.25232, 50.52764]
    frame = pyogrio.read_dataframe(
        settings().buildings,
        bbox=(centre[0] - 0.03, centre[1] - 0.02, centre[0] + 0.03, centre[1] + 0.02),
        columns=["id"],
    )
    points = {
        row["id"]: geometry.representative_point()
        for row, geometry in zip(frame.to_dict("records"), frame.geometry, strict=True)
    }
    largest = max(
        (row for row in rows if row["label"] == "damaged"), key=lambda row: row["area_m2"]
    )
    out = []
    for index, row in enumerate(sorted(rows, key=lambda row: -row["area_m2"]), start=1):
        point = points[row["id"]]
        copies = FLATS if row["id"] == largest["id"] else 1
        for flat in range(1, copies + 1):
            suffix = f", flat {flat}" if copies > 1 else ""
            out.append(
                {
                    "claim_id": f"demo-irpin-{index:02d}-{flat}",
                    "label": f"Irpin building {index}{suffix} (made-up claim)",
                    "pin": {"lat": round(point.y, 6), "lon": round(point.x, 6)},
                    "claimed_date": IRPIN_DATE,
                }
            )
    return out


def main():
    lon, lat = INTACT["centre"]
    intact = {
        "claim_id": "demo-kharkiv-gagarina-352",
        "label": INTACT["label"],
        "pin": {"lat": lat, "lon": lon},
        "claimed_date": INTACT["date"],
    }
    claims = case_claims() + [intact] + irpin_claims()
    note = "Made-up claims for the demo; buildings and dates are public cases."
    path = HERE / "claims.json"
    path.write_text(json.dumps({"note": note, "claims": claims}, indent=1), encoding="utf-8")
    print(len(claims), "claims written to", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
