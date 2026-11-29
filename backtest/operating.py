"""
Precision against recall per scorer and reference, with thresholds
chosen on the validation chips and read once on the test chips.

Per labelled building of backtest/unosat_chips.json (role "dev" is the
validation area of ml/split.json): its level, the highest
persistence-aware rank after the start of fighting (cells.levels: a
pass counts at the lower of its own rank and the best of the next two
passes). References A (same-pass rank) and C (centred history) as in
backtest/references.py.

Two operating points per variant, both chosen on validation:
- insurer: the lowest threshold that flags at most INSURER_RATE of the
  undamaged buildings (precision first);
- claimant: the highest threshold that still finds CLAIMANT_RECALL of
  the damaged buildings (recall first).
On test: recall, false-alarm rate and precision at both thresholds,
and the average precision over all thresholds.

Usage:
    python backtest/operating.py --scorers departure,cnn_c12,cnn_s1_size
"""

import sys
import json
import argparse
from pathlib import Path
from datetime import date, datetime, timezone

import numpy as np
from shapely.geometry import box
from sklearn.metrics import average_precision_score

import unosat
from cells import levels
from references import ranks_of
from orbitrust import cells, engine, scoring

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
CHIPS = HERE / "unosat_chips.json"
ROLES = {"dev": "validation", "test": "test"}
MIN_AREA = 1000
SIZES = [1000, 2000]
INSURER_RATE = 0.02
CLAIMANT_RECALL = 0.8
REFERENCES = ["A", "C"]


def chip_rows(chip, scorer_names):
    """Level per scorer and reference of every labelled building."""
    lon, lat = chip["centre"]
    claimed = date.fromisoformat(chip["claimed"])
    start = datetime.fromisoformat(chip["start"]).replace(tzinfo=timezone.utc)
    image = date.fromisoformat(chip["image"])
    image_end = datetime.combine(image, datetime.max.time(), timezone.utc)
    square = cells.chip_around(lon, lat)
    centre = cells.unproject(box(*square.bbox).centroid.buffer(15), square)
    claim = unosat.Claim(claim_id=f"op-{chip['name']}", footprint=centre, claimed_date=claimed)
    prepared = engine.prepare(claim, chip=square)
    frame = unosat.buildings_in(square, MIN_AREA)
    labels = unosat.labelled(frame, square, Path("../space-hack/data"), image)
    stack = prepared.stack
    after = np.array([start <= moment <= image_end for moment in stack.times])
    scorers = {name: scoring.scorer(name) for name in scorer_names}
    rows = []
    for building_id, geometry, label in zip(frame["id"], frame.geometry, labels, strict=True):
        if label == "left_out":
            continue
        footprint = cells.unproject(geometry, square)
        mask = cells.footprint_mask(footprint, square)
        row = {"id": building_id, "label": label, "area_m2": round(float(geometry.area))}
        for name, scorer in scorers.items():
            analysis = engine.analyse(
                stack,
                prepared.tracks,
                prepared.test,
                mask,
                cells.seed_for(footprint, claimed),
                scorer,
                claimed,
                float(geometry.area),
            )
            calls = analysis.decision.calls
            scored, ranks = ranks_of(analysis, stack)
            order = np.array(sorted(np.flatnonzero(scored), key=lambda i: stack.times[i]))
            for reference in REFERENCES:
                level = levels(ranks[reference], calls.area_wide, calls.above_all, order)
                chosen = level[after & scored]
                chosen = chosen[~np.isnan(chosen)]
                row[f"{name}|{reference}"] = round(float(chosen.max()), 5) if len(chosen) else 0.0
            row[f"{name}|verdict"] = analysis.decision.verdict
        rows.append(row)
    return rows


def run(scorer_names):
    """Rows per chip; scorers already in a chip's file are kept."""
    for chip in json.loads(CHIPS.read_text(encoding="utf-8")):
        path = OUT / f"operating-{chip['name']}.json"
        done = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        missing = [name for name in scorer_names if not done or f"{name}|A" not in done[0]]
        if not missing:
            continue
        rows = chip_rows(chip, missing)
        if done:
            found = {row["id"]: row for row in rows}
            rows = [{**row, **found[row["id"]]} for row in done]
        path.write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print(chip["name"], len(rows), "buildings", file=sys.stderr)


def pooled(role):
    """Rows of the chips of one role, each building once."""
    seen = set()
    out = []
    for chip in json.loads(CHIPS.read_text(encoding="utf-8")):
        path = OUT / f"operating-{chip['name']}.json"
        if ROLES[chip["role"]] != role or not path.exists():
            continue
        for row in json.loads(path.read_text(encoding="utf-8")):
            if row["id"] not in seen:
                seen.add(row["id"])
                out.append(row)
    return out


def split_levels(rows, key, size):
    chosen = [row for row in rows if row["area_m2"] >= size]
    damaged = np.array([row[key] for row in chosen if row["label"] == "damaged"])
    clear = np.array([row[key] for row in chosen if row["label"] == "undamaged"])
    return damaged, clear


def insurer_threshold(clear):
    """The lowest level that flags at most INSURER_RATE of the clear."""
    allowed = int(np.floor(INSURER_RATE * len(clear)))
    ordered = np.sort(clear)[::-1]
    return float(ordered[allowed] + 1e-9) if allowed < len(ordered) else 0.0


def claimant_threshold(damaged):
    """
    The highest level that still finds CLAIMANT_RECALL of the damaged.
    """
    ordered = np.sort(damaged)[::-1]
    needed = int(np.ceil(CLAIMANT_RECALL * len(ordered)))
    return float(ordered[max(needed - 1, 0)])


def at(damaged, clear, threshold):
    found = int(np.sum(damaged >= threshold))
    alarms = int(np.sum(clear >= threshold))
    return {
        "threshold": round(threshold, 4),
        "recall": round(found / max(len(damaged), 1), 3),
        "false_alarm_rate": round(alarms / max(len(clear), 1), 3),
        "precision": round(found / (found + alarms), 3) if found + alarms else None,
        "found": found,
        "alarms": alarms,
    }


def evaluate(scorer_names):
    valid = pooled("validation")
    test = pooled("test")
    results = {}
    for name in scorer_names:
        for reference in REFERENCES:
            key = f"{name}|{reference}"
            if not valid or key not in valid[0]:
                continue
            v_damaged, v_clear = split_levels(valid, key, MIN_AREA)
            points = {
                "insurer": insurer_threshold(v_clear),
                "claimant": claimant_threshold(v_damaged),
            }
            entry = {}
            for size in SIZES:
                damaged, clear = split_levels(test, key, size)
                labels = np.concatenate([np.ones(len(damaged)), np.zeros(len(clear))])
                entry[str(size)] = {
                    "damaged": len(damaged),
                    "undamaged": len(clear),
                    "average_precision": round(
                        float(average_precision_score(labels, np.concatenate([damaged, clear]))),
                        3,
                    ),
                    **{point: at(damaged, clear, value) for point, value in points.items()},
                }
            results[key] = entry
    return results


def table(results):
    lines = [
        "# Operating points: insurer and claimant",
        "",
        (
            f"Thresholds chosen on the validation chips (buildings of {MIN_AREA} m² or more):"
            f" insurer = at most {INSURER_RATE:.0%} of undamaged buildings flagged, claimant ="
            f" at least {CLAIMANT_RECALL:.0%} of damaged buildings found. Read once on the test"
            " chips. A = same-pass rank, C = centred history."
        ),
        "",
        (
            "| scorer, reference | size | average precision | insurer: recall, false alarms,"
            " precision | claimant: recall, false alarms, precision |"
        ),
        "| --- | --- | --- | --- | --- |",
    ]
    for key, entry in results.items():
        for size, found in entry.items():
            cells_out = [
                f"`{key.split('|')[0]}`, {key.split('|')[1]}",
                f">= {size} m²",
                found["average_precision"],
                ", ".join(
                    str(found["insurer"][part])
                    for part in ["recall", "false_alarm_rate", "precision"]
                ),
                ", ".join(
                    str(found["claimant"][part])
                    for part in ["recall", "false_alarm_rate", "precision"]
                ),
            ]
            lines.append("| " + " | ".join(str(cell) for cell in cells_out) + " |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--scorers", default="departure,cnn_c12,cnn_s1_size")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args(argv)

    names = args.scorers.split(",")
    if not args.report_only:
        run(names)
    results = evaluate(names)
    (OUT / "operating.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    report = table(results)
    (OUT / "operating.md").write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
