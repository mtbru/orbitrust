"""
Three references for a building's score, on the UNOSAT chips and the
dated cases.

A: the same-pass rank among the patches (the verdict as it is).
B: the history rank, the score ranked among the pooled normal-period
   patch scores of the group (backtest/cells.py, evaluation only).
C: the centred history rank: as B, after each pass's median patch
   score is taken off every score of that pass. A change of the whole
   image cancels, while a minority of damaged patches barely moves the
   median.

Per reference a pass is changed at RANK_CHANGED or more and lasting
when one of the next two passes reaches RANK_LASTING (verdict.confirm).
B and C keep the area-wide clause of the verdict.
UNOSAT chips: the highest persistence-aware level after the start of
fighting (cells.levels) and "found", a lasting changed pass in that
window, damaged against undamaged.
Dated cases: the first lasting changed pass of the test period and
the latest clean pass before it, whether that bracket holds the event,
and whether a claimed date 60 days early finds a change.
Reads cached rasters only.

Usage:
    python backtest/references.py --part unosat --roles dev,test
    python backtest/references.py --part dated
"""

import sys
import json
import argparse
from pathlib import Path
from datetime import date, datetime, timedelta, timezone

import numpy as np
from shapely.geometry import box

import unosat
from unosat import auc
from cells import history_rank, levels
from run import claim_for, EARLY_DAYS, load_cases, READY
from orbitrust import cells, config, engine, footprints, scoring, verdict

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
CHIPS = HERE / "unosat_chips.json"
NAMES = ["A", "B", "C"]
SIZES = [1000, 2000]
SCORER = "departure"
MIN_AREA = 1000


def centred(building, patches):
    """Scores with each pass's median patch score taken off."""
    with np.errstate(all="ignore"):
        offset = np.nanmedian(patches, axis=1)
    return building - offset, patches - offset[:, None]


def ranks_of(analysis, stack):
    """The A, B and C rank of every pass."""
    calls = analysis.decision.calls
    scored = calls.scored & ~np.isnan(calls.rank)
    building, patches = centred(analysis.building, analysis.patches)
    return scored, {
        "A": calls.rank,
        "B": history_rank(analysis.building, analysis.patches, stack.groups, stack.normal, scored),
        "C": history_rank(building, patches, stack.groups, stack.normal, scored),
    }


def states_of(rank, scored, calls):
    out = []
    for row in range(len(rank)):
        if not scored[row]:
            out.append("thin")
        elif rank[row] >= config.RANK_CHANGED or (calls.area_wide[row] and calls.above_all[row]):
            out.append("changed")
        elif rank[row] < config.RANK_CLEAN:
            out.append("clean")
        else:
            out.append("unclear")
    return out


def calls_of(analysis, stack):
    """Per reference: rank, state and lasting of every pass."""
    calls = analysis.decision.calls
    scored, ranks = ranks_of(analysis, stack)
    out = {}
    for name, rank in ranks.items():
        if name == "A":
            out[name] = [rank, list(calls.state), np.asarray(calls.lasting)]
            continue
        state = states_of(rank, scored, calls)
        lasting, _ = verdict.confirm(
            stack.times, state, rank, calls.area_wide, calls.above_all, scored
        )
        out[name] = [rank, state, lasting]
    return scored, out


def chip_rows(chip):
    """Levels and found flags of every labelled building in a chip."""
    lon, lat = chip["centre"]
    claimed = date.fromisoformat(chip["claimed"])
    start = datetime.fromisoformat(chip["start"]).replace(tzinfo=timezone.utc)
    image = date.fromisoformat(chip["image"])
    image_end = datetime.combine(image, datetime.max.time(), timezone.utc)
    square = cells.chip_around(lon, lat)
    centre = cells.unproject(box(*square.bbox).centroid.buffer(15), square)
    claim = unosat.Claim(claim_id=f"ref-{chip['name']}", footprint=centre, claimed_date=claimed)
    prepared = engine.prepare(claim, chip=square)
    frame = unosat.buildings_in(square, MIN_AREA)
    labels = unosat.labelled(frame, square, Path("../space-hack/data"), image)
    scorer = scoring.scorer(SCORER)
    stack = prepared.stack
    after = np.array([start <= moment <= image_end for moment in stack.times])
    rows = []
    for building_id, geometry, label in zip(frame["id"], frame.geometry, labels, strict=True):
        if label == "left_out":
            continue
        footprint = cells.unproject(geometry, square)
        mask = cells.footprint_mask(footprint, square)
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
        scored, found = calls_of(analysis, stack)
        order = np.array(sorted(np.flatnonzero(scored), key=lambda i: stack.times[i]))
        row = {"id": building_id, "label": label, "area_m2": round(float(geometry.area))}
        for name, [rank, state, lasting] in found.items():
            level = levels(rank, calls.area_wide, calls.above_all, order)
            chosen = level[after & scored]
            chosen = chosen[~np.isnan(chosen)]
            row[f"level_{name}"] = round(float(chosen.max()), 4) if len(chosen) else None
            row[f"found_{name}"] = bool(
                any(after[i] and state[i] == "changed" and lasting[i] for i in range(len(state)))
            )
        rows.append(row)
    return rows


def run_unosat(roles):
    for chip in json.loads(CHIPS.read_text(encoding="utf-8")):
        path = OUT / f"references-{chip['name']}.json"
        if chip["role"] not in roles or path.exists():
            continue
        rows = chip_rows(chip)
        path.write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print(chip["name"], len(rows), "buildings", file=sys.stderr)


def pooled(roles):
    """Rows of the chips of these roles, each building once."""
    seen = set()
    out = []
    for chip in json.loads(CHIPS.read_text(encoding="utf-8")):
        path = OUT / f"references-{chip['name']}.json"
        if chip["role"] not in roles or not path.exists():
            continue
        for row in json.loads(path.read_text(encoding="utf-8")):
            if row["id"] not in seen:
                seen.add(row["id"])
                out.append(row)
    return out


def unosat_table(roles):
    rows = pooled(roles)
    lines = [
        f"## UNOSAT chips, roles {', '.join(roles)} (scorer `{SCORER}`)",
        "",
        (
            "| reference | size | damaged | undamaged | AUC of the level after | damaged found"
            " | undamaged found |"
        ),
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name in NAMES:
        for size in SIZES:
            chosen = [row for row in rows if row["area_m2"] >= size]
            damaged = [row for row in chosen if row["label"] == "damaged"]
            clear = [row for row in chosen if row["label"] == "undamaged"]
            cells_out = [
                name,
                f">= {size} m2",
                len(damaged),
                len(clear),
                auc(
                    [row[f"level_{name}"] or 0 for row in damaged],
                    [row[f"level_{name}"] or 0 for row in clear],
                ),
                sum(row[f"found_{name}"] for row in damaged),
                sum(row[f"found_{name}"] for row in clear),
            ]
            lines.append("| " + " | ".join(str(cell) for cell in cells_out) + " |")
    return lines


def first_change(prepared, analysis):
    """
    Per reference: the first lasting changed test pass and the clean
    pass before.
    """
    stack = prepared.stack
    scored, found = calls_of(analysis, stack)
    order = sorted(np.flatnonzero(scored), key=lambda i: stack.times[i])
    out = {}
    for name, [_, state, lasting] in found.items():
        first = next(
            (i for i in order if prepared.test[i] and state[i] == "changed" and lasting[i]), None
        )
        clean = None
        if first is not None:
            before = [i for i in order if stack.times[i] < stack.times[first]]
            clean = next((i for i in reversed(before) if state[i] == "clean"), None)
        out[name] = [
            None if clean is None else stack.times[clean],
            None if first is None else stack.times[first],
        ]
    return out


def dated_lines():
    scorer = scoring.scorer(SCORER)
    lines = [
        f"## Dated cases (scorer `{SCORER}`)",
        "",
        (
            "First lasting changed pass of the test period, the latest clean pass before it (any"
            " track), and whether a claimed date 60 days early finds a change."
        ),
        "",
        (
            "| case | reference | last clean | first changed | hours | holds the event"
            " | early date finds a change |"
        ),
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for case in load_cases(READY):
        if case.get("footprint"):
            place = {"building_id": f"drawn-{case['key']}", "footprint": case["footprint"]}
        else:
            place = footprints.by_id_anywhere(
                case["osm"], case["centroid"][0], case["centroid"][1]
            )
        event = datetime.fromisoformat(case["event_utc_estimate"].replace("Z", "+00:00"))
        claimed = date.fromisoformat(case["event_date"])
        true_claim = engine.prepare(claim_for(case, place, claimed))
        early_claim = engine.prepare(
            claim_for(case, place, claimed - timedelta(days=EARLY_DAYS), "-early")
        )
        true_found = first_change(true_claim, engine.analyse_prepared(true_claim, scorer))
        early_found = first_change(early_claim, engine.analyse_prepared(early_claim, scorer))
        for name in NAMES:
            clean, first = true_found[name]
            hours = None
            holds = False
            if clean is not None and first is not None:
                hours = round((first - clean).total_seconds() / 3600, 1)
                holds = clean <= event <= first
            cells_out = [
                case["key"],
                name,
                "-" if clean is None else clean.strftime("%Y-%m-%d"),
                "-" if first is None else first.strftime("%Y-%m-%d"),
                hours,
                holds,
                early_found[name][1] is not None,
            ]
            lines.append("| " + " | ".join(str(cell) for cell in cells_out) + " |")
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--part", choices=["unosat", "dated"], required=True)
    parser.add_argument("--roles", default="dev,test")
    args = parser.parse_args(argv)

    if args.part == "unosat":
        roles = args.roles.split(",")
        run_unosat(roles)
        lines = []
        for chosen in [["dev"], ["test"], roles]:
            lines += unosat_table(chosen) + [""]
        name = "references-unosat"
    else:
        lines = dated_lines()
        name = "references-dated"
    report = "\n".join([f"# References A, B and C ({name})", ""] + lines) + "\n"
    (OUT / f"{name}.md").write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
