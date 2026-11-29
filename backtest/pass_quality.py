"""
How often interference reports flag a pass, and what leaving them out
does.

Per dated case: passes with a report, passes flagged near the building
and anywhere in the slice, the ranks of flagged against unflagged
passes in the normal period, and the verdict with and without the
flagged passes.
Reads only cached rasters; the reports are fetched once and cached.

Usage:
    python backtest/pass_quality.py
"""

import sys
import json
from pathlib import Path
from datetime import date

import numpy as np

from orbitrust.contracts import Claim
from run import hours, load_cases, READY
from orbitrust import config, engine, footprints, quality, scoring

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
SCORER = "departure"


def place_of(case):
    if case.get("footprint"):
        return {"building_id": f"drawn-{case['key']}", "footprint": case["footprint"]}
    return footprints.by_id_anywhere(case["osm"], case["centroid"][0], case["centroid"][1])


def anywhere(prepared, index):
    """Whether any report of the pass's products flags it, wherever."""
    for name in prepared.fetched[index][1].get("products", []):
        for item in quality.report(name)["reports"]:
            if any(entry["detected"] for entry in item["noise"]):
                return True
            if any(entry["persistent"] > 0 for entry in item["bursts"]):
                return True
    return False


def normal_ranks(prepared, analysis, flagged):
    calls = analysis.decision.calls
    out = {"flagged": [], "other": []}
    for row, index in enumerate(prepared.keep):
        if prepared.stack.normal[row] and calls.scored[row]:
            out["flagged" if index in flagged else "other"].append(float(calls.rank[row]))
    return out


def describe(ranks):
    """Count, median and share at 0.99 or more of a list of ranks."""
    if not ranks:
        return {"n": 0, "median": None, "high": None}
    values = np.array(ranks)
    return {
        "n": len(values),
        "median": round(float(np.median(values)), 3),
        "high": round(float(np.mean(values >= config.RANK_CHANGED)), 3),
    }


def table(results):
    lines = [
        "# Pass quality from interference reports",
        "",
        f"Scorer `{SCORER}`; every number comes from `pass-quality.json` of this run.",
        (
            "Flagged: interference detected or persistent within"
            f" {config.RFI_MARGIN_S:.0f} s of the time the slice passed the building."
        ),
        "Ranks are those of normal-period passes, flagged against the rest.",
        "",
        (
            "| case | passes | no report | flagged near building | flagged anywhere in slice"
            " | normal ranks flagged: n, median, share >= 0.99 | the rest | all passes"
            " | flagged left out |"
        ),
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in results:
        cells = [
            row["key"],
            row["passes"],
            row["without_report"],
            row["flagged_near_building"],
            row["flagged_anywhere_in_slice"],
            " ".join(str(value) for value in row["normal_flagged"].values()),
            " ".join(str(value) for value in row["normal_other"].values()),
            f"{row['with_all']['verdict']}, {row['with_all']['all_track_h']} h",
            f"{row['flagged_left_out']['verdict']}, {row['flagged_left_out']['all_track_h']} h",
        ]
        lines.append("| " + " | ".join(str(cell) for cell in cells) + " |")
    return "\n".join(lines) + "\n"


def verdict_of(prepared, scorer):
    decision = engine.analyse_prepared(prepared, scorer).decision
    return {
        "verdict": decision.verdict,
        "reasons": decision.reasons,
        "all_track_h": hours(decision.all_track),
        "same_track_h": hours(decision.same_track),
        "valid_passes": len(prepared.keep),
    }


def run_case(case, scorer):
    claim = Claim(
        claim_id=f"pq-{case['key']}",
        label=case["name"],
        footprint=place_of(case)["footprint"],
        claimed_date=date.fromisoformat(case["event_date"]),
    )
    config.LEAVE_OUT_FLAGGED = False
    kept = engine.prepare(claim)
    notes = kept.notes
    flagged = {i for i, texts in enumerate(notes) if any(map(quality.is_flag, texts))}
    missing = sum(1 for texts in notes if any(t.startswith("no interference") for t in texts))
    analysis = engine.analyse_prepared(kept, scorer)
    ranks = normal_ranks(kept, analysis, flagged)

    config.LEAVE_OUT_FLAGGED = True
    left = engine.prepare(claim)
    return {
        "key": case["key"],
        "passes": len(kept.found),
        "without_report": missing,
        "flagged_near_building": len(flagged),
        "flagged_anywhere_in_slice": sum(anywhere(kept, i) for i in range(len(kept.found))),
        "flag_texts": sorted({t for i in flagged for t in notes[i]}),
        "normal_flagged": describe(ranks["flagged"]),
        "normal_other": describe(ranks["other"]),
        "with_all": verdict_of(kept, scorer),
        "flagged_left_out": verdict_of(left, scorer),
    }


def main():
    scorer = scoring.scorer(SCORER)
    results = [run_case(case, scorer) for case in load_cases(READY)]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "pass-quality.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    report = table(results)
    (OUT / "pass-quality.md").write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
