"""
Every building in view, each checked on its own against the claim's
stated date (the map's "Buildings around").

The claim's rasters are already in the cache, so this sends no new
satellite request: the claim is prepared again from the cache and the
same scorer judges each building with its own comparison places. The
view is the 41 x 41 cell window of the claim's cells. Buildings smaller
than the engine's minimum, or excluded, are listed as cannot be judged
without a computation.

Kept as area.json beside the result; not part of the signed record.
"""

import json
from datetime import timezone

import numpy as np

from orbitrust import calibration, cells, config, engine, footprints, store
from orbitrust.contracts import Claim
from orbitrust.service import methods

MAX_BUILDINGS = 300
CLASS_OF = {
    "supported": "lasting_change",
    "date_differs": "lasting_change",
    "not_detectable": "no_change_seen",
    "inconclusive": "cannot_be_judged",
}


def path_of(claim_id):
    return store.claim_folder(claim_id) / "area.json"


def view_bounds(grid):
    """[west, south, east, north] around the cell window's corners."""
    corners = grid["window"]["corners"].values()
    lons = [corner["lon"] for corner in corners]
    lats = [corner["lat"] for corner in corners]
    return [min(lons), min(lats), max(lons), max(lats)]


def value_label(name):
    """The legend title of a learned method's 0-to-1 output."""
    return f"Output of the model “{methods.LABELS.get(name, name)}”, 0 to 1"


def window_of(bracket):
    if bracket is None:
        return None
    return {
        "from_utc": bracket[0].astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "to_utc": bracket[1].astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


def value_of(scorer, building_scores, times, claimed_date):
    """
    The median of a learned scorer's output over the passes since the
    stated date; None for classical scorers (their score is a rank-like
    measure, not 0 to 1).
    """
    if methods.kind_of(type(scorer)) != "learned":
        return None
    since = [
        score
        for score, moment in zip(building_scores, times, strict=True)
        if moment.date() >= claimed_date and np.isfinite(score)
    ]
    return round(float(np.median(since)), 3) if since else None


def judge(prepared, scorer, place, built_up, claimed_date):
    """One building's class, window and value."""
    geometry = place["footprint"]
    entry = {
        "building_id": place["building_id"],
        "area_m2": place["area_m2"],
        "footprint": geometry,
        "class": "cannot_be_judged",
        "window": None,
        "value": None,
        "changed_share": None,
        "probability": None,
    }
    if place.get("excluded") or place["area_m2"] < config.MIN_FOOTPRINT_M2:
        return entry

    mask = cells.footprint_mask(geometry, prepared.chip)
    if mask.sum() < config.MIN_BUILDING_CELLS:
        return entry
    analysis = engine.analyse(
        prepared.stack,
        prepared.tracks,
        prepared.test,
        mask,
        cells.seed_for(geometry, claimed_date),
        scorer,
        claimed_date,
        cells.area_m2(geometry, prepared.chip),
        built_up=built_up,
        zone=prepared.zone,
    )
    decision = analysis.decision
    entry["class"] = CLASS_OF.get(decision.verdict, "cannot_be_judged")
    entry["window"] = window_of(decision.all_track or decision.same_track)
    entry["value"] = value_of(scorer, analysis.building, prepared.stack.times, claimed_date)
    area_m2 = cells.area_m2(geometry, prepared.chip)
    entry["changed_share"], entry["probability"] = damage_of(
        prepared, scorer, analysis, mask, area_m2
    )
    return entry


def damage_of(prepared, scorer, analysis, mask, area_m2):
    """
    [changed share, probability] of one building (engine.damage); the
    probability only under the damage model, whose level is at hand,
    and for buildings the calibration covers.
    """
    calls = analysis.decision.calls
    times = prepared.stack.times
    level, index = engine.review_peak(calls, times, prepared.test)
    share = engine.changed_share(analysis.departure, mask, times, calls.scored, index)[0]
    probability = None
    covered = area_m2 >= config.DAMAGE_MIN_AREA_M2
    if scorer.name == config.DAMAGE_MODEL and level is not None and covered:
        found = calibration.probability(config.DAMAGE_MODEL, level)
        probability = found[0] if found else None
    return [share, probability]


def check(claim_id):
    """The area answer for a stored result."""
    result = store.load(claim_id)
    grid = store.cells_of(claim_id)
    scorer = methods.scorer(result.method.scorer)
    claim = Claim(
        claim_id=claim_id,
        footprint=result.building.footprint,
        claimed_date=result.claimed.claimed_date,
    )
    prepared = engine.prepare(claim, chip=None)
    built_up = engine.built_up_map(prepared.stack)
    places, truncated = footprints.in_bbox(view_bounds(grid), limit=MAX_BUILDINGS)
    learned = methods.kind_of(type(scorer)) == "learned"
    return {
        "claim_id": claim_id,
        "claimed_date": result.claimed.claimed_date.isoformat(),
        "scorer": result.method.scorer,
        "value": {"label": value_label(scorer.name)} if learned else None,
        "buildings": [
            judge(prepared, scorer, place, built_up, result.claimed.claimed_date)
            for place in places
        ],
        "truncated": truncated,
    }


def run(claim_id):
    """Compute and keep the answer, or the failure with its reason."""
    path = path_of(claim_id)
    try:
        answer = check(claim_id)
    except Exception as error:
        answer = {"claim_id": claim_id, "state": "failed", "error": str(error)}
    path.write_text(json.dumps(answer, separators=(",", ":")), encoding="utf-8")


def stored(claim_id):
    """The kept answer, or None."""
    path = path_of(claim_id)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
