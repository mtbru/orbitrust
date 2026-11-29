"""
Back-test the engine on the dated cases in cases.json.

Per case and scorer it records the verdict, the brackets, whether they
contain the known time, and the rank on the first pass after the event
on each track.
False alarms come from the same building with a date 60 days early and
from 20 patches treated as claims; both reuse the cached rasters.

Writes out/summary.json and out/report.md; every number in the report
comes from that run.

Usage:
    python backtest/run.py
    python backtest/run.py --cases kharkiv_epicentr --scorers departure
    python backtest/run.py --options REFERENCE=centred_history --name x
"""

import sys
import json
import argparse
from pathlib import Path
from datetime import date, datetime, timedelta

import numpy as np

from orbitrust.contracts import Claim
from orbitrust import config, engine, footprints, scoring

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
EARLY_DAYS = 60
FALSE_ALARM_PATCHES = 20
READY = [
    "kharkiv_epicentr",
    "mukachevo_flex",
    "mariupol_theatre",
    "kremenchuk_amstor",
    "kyiv_retroville",
    "fontanka_riviera",
]


def load_cases(keys):
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))["cases"]
    return [case for case in cases if case["key"] in keys]


def claim_for(case, place, claimed_date, suffix=""):
    return Claim(
        claim_id=f"bt-{case['key']}{suffix}",
        label=case["name"],
        footprint=place["footprint"],
        claimed_date=claimed_date,
    )


def first_after(prepared, analysis, event):
    """Rank and state of the first pass after the event, per track."""
    calls = analysis.decision.calls
    out = {}
    order = sorted(range(len(prepared.keep)), key=lambda row: prepared.stack.times[row])
    for row in order:
        track = prepared.tracks[row]
        if prepared.stack.times[row] > event and calls.scored[row] and track not in out:
            out[track] = {
                "time": prepared.stack.times[row].isoformat(),
                "rank": round(float(calls.rank[row]), 4),
                "state": calls.state[row],
            }
    return out


def contains(bracket, moment):
    return bracket is not None and bracket[0] <= moment <= bracket[1]


def summarise(prepared, analysis, event):
    decision = analysis.decision
    calls = decision.calls
    before = [
        float(calls.rank[row])
        for row in range(len(prepared.keep))
        if prepared.test[row] and calls.scored[row] and prepared.stack.times[row] < event
    ]
    widths = {
        "all_track_h": hours(decision.all_track),
        "same_track_h": hours(decision.same_track),
    }
    return {
        "verdict": decision.verdict,
        "reasons": decision.reasons,
        **({"notes": decision.notes} if decision.notes else {}),
        "warnings": decision.warnings,
        "all_track": stamp(decision.all_track),
        "same_track": stamp(decision.same_track),
        "contains_event": (
            contains(decision.all_track, event) or contains(decision.same_track, event)
        ),
        **widths,
        "first_after": first_after(prepared, analysis, event),
        "max_rank_before": round(max(before), 4) if before else None,
        "patches": len(analysis.patch_masks),
        "scored_passes": int(calls.scored.sum()),
    }


def hours(bracket):
    if bracket is None:
        return None
    return round((bracket[1] - bracket[0]).total_seconds() / 3600, 1)


def stamp(bracket):
    if bracket is None:
        return None
    return [bracket[0].isoformat(), bracket[1].isoformat()]


def false_alarms(prepared, analysis, scorer):
    """Verdicts for patches treated as claims on the same chip."""
    counts = {}
    for mask in analysis.patch_masks[:FALSE_ALARM_PATCHES]:
        call = engine.analyse_prepared(prepared, scorer, mask).decision.verdict
        counts[call] = counts.get(call, 0) + 1
    return counts


def run_case(case, scorers, progress):
    centroid = case["centroid"]
    if case.get("footprint"):
        place = {"building_id": f"drawn-{case['key']}", "footprint": case["footprint"]}
    else:
        place = footprints.by_id_anywhere(case["osm"], centroid[0], centroid[1])
    event = datetime.fromisoformat(case["event_utc_estimate"].replace("Z", "+00:00"))
    claimed = date.fromisoformat(case["event_date"])
    true_claim = engine.prepare(claim_for(case, place, claimed), progress)
    early_claim = engine.prepare(
        claim_for(case, place, claimed - timedelta(days=EARLY_DAYS), "-early"), progress
    )

    out = {
        "key": case["key"],
        "name": case["name"],
        "event_utc": case["event_utc_estimate"],
        "area_m2": round(true_claim.area, 1),
        "cells": int(true_claim.mask.sum()),
        "passes": len(true_claim.found),
        "valid_passes": len(true_claim.keep),
        "scorers": {},
    }
    for name in scorers:
        scorer = scoring.scorer(name)
        analysis = engine.analyse_prepared(true_claim, scorer)
        early = engine.analyse_prepared(early_claim, scorer)
        out["scorers"][name] = {
            "true_date": summarise(true_claim, analysis, event),
            "early_date": {
                "verdict": early.decision.verdict,
                "reasons": early.decision.reasons,
            },
            "patches_as_claims": false_alarms(true_claim, analysis, scorer),
        }
    return out


def report_lines(results, scorers, options=""):
    lines = [
        "# Back-test",
        "",
        (
            f"Run {datetime.now():%Y-%m-%d %H:%M}; every number below comes from"
            " `summary.json` of this run."
        ),
        "",
    ]
    if options:
        lines += [f"Options: {options}.", ""]
    for name in scorers:
        lines += [
            f"## Scorer `{name}`",
            "",
            (
                "| case | verdict | bracket contains event | all-track h | same-track h"
                " | rank first pass after, per track | max rank before | date 60 d early"
                " | 20 patches as claims |"
            ),
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for case in results:
            row = case["scorers"][name]
            true = row["true_date"]
            ranks = ", ".join(
                f"{track}: {item['rank']:.2f}" for track, item in true["first_after"].items()
            )
            reasons = f" ({', '.join(true['reasons'])})" if true["reasons"] else ""
            if true.get("notes"):
                reasons += f" [notes: {', '.join(true['notes'])}]"
            early = row["early_date"]["verdict"]
            alarms = ", ".join(f"{k} {v}" for k, v in sorted(row["patches_as_claims"].items()))
            lines.append(
                f"| {case['name']} | {true['verdict']}{reasons} | {true['contains_event']}"
                f" | {true['all_track_h']} | {true['same_track_h']} | {ranks}"
                f" | {true['max_rank_before']} | {early} | {alarms} |"
            )
        lines.append("")
    return lines


def show_progress(done, total):
    if done == total or done % 20 == 0:
        print(f"  {done}/{total} passes", file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--cases", default=",".join(READY))
    parser.add_argument("--scorers", default=",".join(sorted(scoring.SCORERS)))
    parser.add_argument("--name", default="summary")
    parser.add_argument("--merge", default="", help="join earlier runs instead of running")
    parser.add_argument("--options", default="", help="NAME=VALUE,... set in config first")
    args = parser.parse_args(argv)
    config.apply_options(args.options)

    scorers = args.scorers.split(",")
    results = []
    if args.merge:
        for name in args.merge.split(","):
            results += json.loads((OUT / f"{name}.json").read_text(encoding="utf-8"))
    else:
        for case in load_cases(args.cases.split(",")):
            print(case["key"], file=sys.stderr)
            results.append(run_case(case, scorers, show_progress))

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{args.name}.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    report = "\n".join(report_lines(results, scorers, args.options)) + "\n"
    (OUT / f"{args.name}.md").write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
