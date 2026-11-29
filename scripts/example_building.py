"""
Put the struck Kharkiv store into the mock's examples, with its real result.

The examples used way/128161999 (Gagarina 352), another Epicentr store
that was not hit. The struck store on Heroiv Pratsi Street (back-test
case kharkiv_epicentr) replaces it in contracts/examples: the outline,
the neighbouring buildings and the pass list come from a running real
service, the result from a real check of claim demo-0001 on it.

Usage (repo root, real service on :8100 with the demo buildings file):
    curl -X POST :8100/api/claims -d '{"claim_id": "demo-0001",
      "label": "Example only: Epicentr K, Heroiv Pratsi St, Kharkiv",
      "pin": {"lat": 50.02811, "lon": 36.33462},
      "claimed_date": "2024-05-25", "scorer": "departure"}'
    python scripts/example_building.py results/claims/demo-0001/result.json
"""

import csv
import io
import sys
import json
import argparse
from pathlib import Path

import httpx

EXAMPLES = Path(__file__).resolve().parents[1] / "contracts" / "examples"
LABEL = "Example only: Epicentr K, Heroiv Pratsi St, Kharkiv"
PIN = {"lat": 50.02811, "lon": 36.33462}
# Around the store: the store and its nearest neighbours.
BBOX = [36.3325, 50.0270, 36.3365, 50.0292]
MAX_BUILDINGS = 6
RECORD_ID = "r-example-0001"
CLAIM_ID = "demo-0001"
SAME_BUILDING = ["demo-0001", "demo-0002"]


def load(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def save(name, data):
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    (EXAMPLES / f"{name}.json").write_text(text, encoding="utf-8")


def get(service, path, **params):
    reply = httpx.get(f"{service}{path}", params=params, timeout=120)
    reply.raise_for_status()
    return reply.json()


def example_result(real):
    """The real result, renamed to the example's claim and record."""
    text = json.dumps(real).replace(real["record_id"], RECORD_ID)
    result = json.loads(text)
    result["claim_id"] = CLAIM_ID
    result["label"] = LABEL
    result["group"] = {"building_id": result["building"]["id"], "claim_ids": SAME_BUILDING}
    return result


def example_record(result):
    record = load("record")
    record.update(
        record_id=RECORD_ID,
        claim_id=CLAIM_ID,
        label=LABEL,
        building_id=result["building"]["id"],
        verdict=result["verdict"],
        issued_utc=result["record"]["issued_utc"],
        signed=result["record"]["signed"],
        timestamped=result["record"]["timestamped"],
        files=result["record"]["files"],
    )
    return record


def example_buildings(service, building_id):
    found = get(service, "/api/buildings", bbox=",".join(map(str, BBOX)))
    store = [item for item in found["buildings"] if item["building_id"] == building_id]
    others = [item for item in found["buildings"] if item["building_id"] != building_id]
    return {
        "bbox": BBOX,
        "buildings": (store + others)[:MAX_BUILDINGS],
        "truncated": len(found["buildings"]) > MAX_BUILDINGS,
    }


def example_batch(result):
    batch = load("batch")
    centroid = result["building"]["centroid"]
    brackets = result["brackets"]["all_track"]
    for row in batch["rows"]:
        if row["claim_id"] not in SAME_BUILDING:
            continue
        row.update(
            building_id=result["building"]["id"],
            area_m2=result["building"]["area_m2"],
            lat=round(centroid["lat"], 5),
            lon=round(centroid["lon"], 5),
            verdict=result["verdict"],
            bracket_from_utc=brackets["from_utc"],
            bracket_to_utc=brackets["to_utc"],
        )
        if row["claim_id"] == CLAIM_ID:
            row["label"] = LABEL
    batch["groups"] = [{"building_id": result["building"]["id"], "claim_ids": SAME_BUILDING}]
    lats = [row["lat"] for row in batch["rows"]]
    lons = [row["lon"] for row in batch["rows"]]
    batch["bbox"] = [min(lons), min(lats), max(lons), max(lats)]
    return batch


def example_csv(result):
    path = EXAMPLES / "claims.csv"
    rows = list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))
    centroid = result["building"]["centroid"]
    for row in rows:
        if row["claim_id"] == CLAIM_ID:
            row.update(label=LABEL, lat=f"{centroid['lat']:.5f}", lon=f"{centroid['lon']:.5f}")
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(out.getvalue(), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("result", type=Path, help="result.json of the real check demo-0001")
    parser.add_argument("--service", default="http://127.0.0.1:8100")
    args = parser.parse_args(argv)

    real = json.loads(args.result.read_text(encoding="utf-8"))
    result = example_result(real)
    building_id = result["building"]["id"]
    footprint = get(args.service, "/api/footprints", **PIN)
    if footprint["building_id"] != building_id:
        sys.exit(f"the service's building {footprint['building_id']} is not {building_id}")

    save("result", result)
    save("record", example_record(result))
    save("footprint", footprint)
    save("buildings", example_buildings(args.service, building_id))

    claim = load("claim")
    claim.update(label=LABEL, footprint=footprint["footprint"])
    save("claim", claim)

    coverage = load("coverage")
    window = {"start": coverage["from_utc"][:10], "end": coverage["to_utc"][:10]}
    save("coverage", get(args.service, "/api/coverage", **PIN, **window))

    geocode = load("geocode")
    geocode["query"] = "Epicentr Heroiv Pratsi Kharkiv"
    geocode["hits"][0].update(label=LABEL, **PIN)
    save("geocode", geocode)

    save("batch", example_batch(result))
    example_csv(result)


if __name__ == "__main__":
    main()
