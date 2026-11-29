"""
What a check would fetch and cost before it runs, and the examples.

A check reads every Sentinel-1 pass over the chip from 180 days before
the claimed date to 45 days after; a pass not in the cache costs one
Process API request. The unit and time figures are measurements of
28 Nov 2026 (3 km chip): 0.92 units per pass, about 1.4 units per
Sentinel-2 picture, about 3.4 s per pass and 1.5 s per Copernicus
trace. They are estimates; the usage file counts what was really spent.

The search for passes is cached on disk (searchcache), so an estimate
of a known place sends no request.
"""

import json
import time
from pathlib import Path
from datetime import datetime, timezone

import httpx
from shapely.geometry import Point, shape

from orbitrust import catalogue, cells, engine, footprints, rasters
from orbitrust.config import settings
from orbitrust.contracts import Estimate, Example, ExampleList, Pin

UNITS_PER_PASS = 0.92
UNITS_PER_PICTURE = 1.4
PICTURES = 2
SECONDS_BASE = 5
SECONDS_PER_PASS = 3.4
SECONDS_PER_TRACE = 1.5
SECONDS_PICTURES = 12
EXAMPLES = Path(__file__).with_name("examples.json")
NEAR_DEG = 0.02
FAILED_KEEP_S = 600
outlines = {}
USAGE_NOTE = (
    "Counted by this service in its cache folder for the calendar month (UTC); "
    "units spent with the same login elsewhere are not included."
)


class NeedsConfirm(Exception):
    """A claim that would cost units and was not confirmed."""

    def __init__(self, estimate):
        super().__init__(estimate.refusal or "this place is not cached: confirm the cost")
        self.estimate = estimate


def example_list():
    """The examples as stored, without the cached flag."""
    return json.loads(EXAMPLES.read_text(encoding="utf-8"))["examples"]


def outline_of(item):
    """An example's outline: stored with it, from the file, else OSM."""
    if item.get("footprint"):
        return stored_outline(item)
    if item["building_id"].startswith("way/"):
        return footprints.by_id_anywhere(item["building_id"], item["lon"], item["lat"])
    return footprints.by_id(item["building_id"], item["lon"], item["lat"])


def stored_outline(item):
    lon, lat = engine.centre_of(item["footprint"])
    chip = cells.chip_around(lon, lat)
    return {
        "building_id": item["building_id"],
        "footprint": item["footprint"],
        "area_m2": round(cells.area_m2(item["footprint"], chip), 1),
    }


def example_places(near=None):
    """
    Each example with its outline, or None where none is found (live
    OpenStreetMap may be down). near=(lon, lat) keeps the examples
    within NEAR_DEG of a point, so a claim elsewhere looks up none.
    """
    out = []
    for item in example_list():
        if (
            near is not None
            and max(abs(item["lon"] - near[0]), abs(item["lat"] - near[1])) > NEAR_DEG
        ):
            continue
        out.append([item, outline_cached(item["key"])])
    return out


def outline_cached(key):
    """An example's outline, remembered; a failure for FAILED_KEEP_S."""
    held = outlines.get(key)
    if held is not None and (held[1] is not None or time.time() - held[0] < FAILED_KEEP_S):
        return held[1]
    item = next(entry for entry in example_list() if entry["key"] == key)
    try:
        place = outline_of(item)
    except (KeyError, RuntimeError, httpx.HTTPError):
        place = None
    outlines[key] = (time.time(), place)
    return place


def example_at(lon, lat, building_id=None):
    """The key of the example at this point or with this id, if any."""
    point = Point(lon, lat)
    for item, place in example_places(near=(lon, lat)):
        if building_id is not None and building_id == item["building_id"]:
            return item["key"]
        if place is not None and shape(place["footprint"]).buffer(1e-5).contains(point):
            return item["key"]
    return None


def missing_traces(chip, found):
    """Products of cached passes without a cached Copernicus trace."""
    count = 0
    for acquisition in found:
        tif, meta = rasters.cache_paths(chip, acquisition)
        if not meta.exists():
            continue
        for product in json.loads(meta.read_text()).get("products", []):
            if not (settings().cache / "trace" / f"{product}.json").exists():
                count += 1
    return count


def pictures_cached(chip):
    folder = settings().cache / "s2" / chip.key
    return folder.exists() and any(folder.glob("*.png"))


def for_centre(lon, lat, claimed_date, building_id=None):
    """The estimate for a check whose outline is centred here."""
    chip = cells.chip_around(lon, lat)
    normal_start, _, test_end = engine.periods(claimed_date)
    test_end = min(test_end, datetime.now(timezone.utc))
    found = catalogue.acquisitions(lon, lat, normal_start, test_end)
    to_fetch = [a for a in found if not all(p.exists() for p in rasters.cache_paths(chip, a))]
    pictures = 0 if pictures_cached(chip) else PICTURES
    units = len(to_fetch) * UNITS_PER_PASS + pictures * UNITS_PER_PICTURE
    traces = len(to_fetch) + missing_traces(chip, found)
    seconds = (
        SECONDS_BASE
        + len(to_fetch) * SECONDS_PER_PASS
        + traces * SECONDS_PER_TRACE
        + (SECONDS_PICTURES if pictures else 0)
    )

    config = settings()
    used = rasters.usage_this_month()["units"]
    left = max(config.units_budget_month - used, 0.0)
    refusal = None
    if units > config.units_check_limit:
        refusal = f"about {units:.0f} units, above the limit of {config.units_check_limit:.0f}"
    elif units > left:
        refusal = f"about {units:.0f} units, more than the {left:.0f} left this month"
    example = example_at(lon, lat, building_id)
    cached = not to_fetch
    return Estimate(
        centre=Pin(lat=lat, lon=lon),
        building_id=building_id,
        claimed_date=claimed_date,
        cached=cached,
        example=example,
        needs_confirm=config.confirm_uncached and not cached,
        passes_total=len(found),
        passes_to_fetch=len(to_fetch),
        pictures_to_fetch=pictures,
        units_estimated=round(units, 1),
        seconds_estimated=round(seconds),
        units_used_month=round(used, 1),
        units_budget_month=config.units_budget_month,
        units_left_month=round(left, 1),
        units_check_limit=config.units_check_limit,
        allowed=refusal is None,
        refusal=refusal,
        usage_note=USAGE_NOTE,
    )


def for_place(place, claimed_date):
    """The estimate for an outline ({"building_id", "footprint"})."""
    lon, lat = engine.centre_of(place["footprint"])
    return for_centre(lon, lat, claimed_date, place.get("building_id"))


def check(place, claim):
    """Raise NeedsConfirm unless the claim may run as sent."""
    estimate = for_place(place, claim.claimed_date)
    if not estimate.allowed:
        raise NeedsConfirm(estimate)
    if estimate.needs_confirm and not claim.confirm:
        raise NeedsConfirm(estimate)
    return estimate


def examples():
    """The examples with their cached flag."""
    out = []
    for item, place in example_places():
        if place is None:
            cached = False
        else:
            date = datetime.fromisoformat(item["claimed_date"]).date()
            cached = for_place(place, date).cached
        out.append(Example(**item, cached=cached))
    return ExampleList(examples=out)
