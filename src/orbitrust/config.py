"""
Method parameters and service settings in one place.

The values are starting points.

Change one only with a line in docs/decisions.md that names the
measurement behind the change.
"""

from __future__ import annotations

import os
from pathlib import Path
from dataclasses import dataclass

NORMAL_START_DAYS = -180
NORMAL_END_DAYS = -30
TEST_START_DAYS = -30
TEST_END_DAYS = 45

CHIP_SIDE_M = 3000
PIXEL_M = 10
CELL_PIXELS = 3
MIN_VALID_SHARE = 0.99
PASS_QUALITY = True
LEAVE_OUT_FLAGGED = False
RFI_MARGIN_S = 3.0
SWATH_MARGIN = 0.05

MIN_NORMAL_PASSES = 8
SPREAD_FLOOR_DB = 0.3
FOOTPRINT_BUFFER_M = 20
MIN_BUILDING_CELLS = 6
TOP_SHARE = 0.25

PATCHES = 300
MIN_PATCHES = 100
BUILT_UP_SHARE = 0.8

RANK_CHANGED = 0.99
RANK_CLEAN = 0.90
RANK_LASTING = 0.95
LASTING_WITHIN_PASSES = 2
AREA_WIDE_SHARE = 0.30
NORMAL_SHIFT_CHECK = True

# Options for the reference step (docs/proposal-reference.md); the
# defaults keep every verdict as it was.
# REFERENCE: what a pass's level is measured against.
#   "same_pass": rank among the patches of the same pass.
#   "centred_history": per pass, subtract the median patch score from
#   the building and every patch; rank the building among the pooled
#   centred patch scores of the normal passes of its group.
REFERENCE = "same_pass"
# Thresholds for the centred-history level (pass states and the
# confirmation); None = the RANK_* value. The change-before rule and the
# normal-shift check keep RANK_CHANGED.
CENTRED_RANK_CHANGED = None
CENTRED_RANK_CLEAN = None
CENTRED_RANK_LASTING = None
# AREA_WIDE: a pass where more than AREA_WIDE_SHARE of the patches
# exceed their own normal maximum, under REFERENCE = "same_pass".
#   "own_history": judge it by the building's own history.
#   "guarded": never "changed" through that clause; otherwise "unclear",
#   and the result names the area-wide change among its reasons.
AREA_WIDE = "own_history"
# Only passes at least this many days (less an hour of orbit jitter)
# after a changed pass confirm it.
CONFIRM_MIN_GAP_DAYS = 0
# Independent patch sets per claim; above 1 the result reports whether
# the verdict agrees across them (the verdict is the first set's).
PATCH_DRAWS = 1

CLAIM_TIMEZONE = "Europe/Kyiv"
CLAIM_TOLERANCE_HOURS = 48
MIN_FOOTPRINT_M2 = 2000
NOT_DETECTABLE_PASSES = 3
NOT_DETECTABLE_TRACKS = 2

MIN_EVENT_AGE_DAYS = 30
EXCLUDED_OSM_TAGS = [
    ["military", None],
    ["landuse", "military"],
    ["building", "military"],
    ["power", None],
    ["railway", None],
    ["aeroway", None],
    ["building", "train_station"],
    ["telecom", None],
    ["man_made", "mast"],
]

REQUEST_TIMEOUT_S = 60
REQUEST_RETRIES = 4

CONTEXT_RADIUS_KM = 2.0
CONTEXT_DAYS_BEFORE = 3
CONTEXT_DAYS_AFTER = 3
MAX_BUILDINGS_PER_AREA = 500
MAX_GEOCODE_HITS = 5

DEFAULT_SCORER = "departure"
# Orders the claims of a batch for review; never decides a verdict.
PRIORITY_SCORER = "departure_cnn"
# Damage probability (orbitrust.calibration): the model whose review
# level it reads, the share of real claims assumed before the radar is
# read, and the smallest building the calibration covers. Result.damage
# names them, so they stay out of parameters().
DAMAGE_MODEL = "departure_cnn"
DAMAGE_PRIOR = 0.5
DAMAGE_MIN_AREA_M2 = 1000
# The heat grid served by default: 30 m cells or 10 m pixels.
HEAT_M = 30
VERIFY_URL = "http://127.0.0.1:8000/verify?record={record_id}"


@dataclass
class Settings:
    """Where the service finds its data, keys and mode."""

    mock: bool
    cache: Path
    cdse_env: Path
    signing_key: Path | None
    buildings: Path | None
    verify_url: str
    scorer: str
    priority_scorer: str
    heat_m: int
    results: Path
    context: Path | None
    s2: bool
    geocode_countries: list[str]
    units_budget_month: float
    units_check_limit: float
    confirm_uncached: bool
    osm_live: bool


def settings():
    """Read the service settings from the environment."""
    key = os.environ.get("ORBITRUST_SIGNING_KEY")
    buildings = os.environ.get("ORBITRUST_BUILDINGS")
    context = os.environ.get("ORBITRUST_CONTEXT")

    return Settings(
        mock=os.environ.get("ORBITRUST_MOCK", "0") == "1",
        cache=Path(os.environ.get("ORBITRUST_CACHE", "cache")),
        cdse_env=Path(os.environ.get("ORBITRUST_CDSE_ENV", ".env.cdse")),
        signing_key=Path(key) if key else None,
        buildings=Path(buildings) if buildings else None,
        verify_url=os.environ.get("ORBITRUST_VERIFY_URL", VERIFY_URL),
        scorer=os.environ.get("ORBITRUST_SCORER", DEFAULT_SCORER),
        priority_scorer=os.environ.get("ORBITRUST_PRIORITY_SCORER", PRIORITY_SCORER),
        heat_m=int(os.environ.get("ORBITRUST_HEAT_M", HEAT_M)),
        results=Path(os.environ.get("ORBITRUST_RESULTS", "results")),
        context=Path(context) if context else None,
        s2=os.environ.get("ORBITRUST_S2", "0") == "1",
        # ISO codes the address search keeps to; empty = worldwide.
        geocode_countries=[
            code.strip().lower()
            for code in os.environ.get("ORBITRUST_GEOCODE_COUNTRIES", "ua").split(",")
            if code.strip()
        ],
        # Processing units this service may spend per month and per
        # check; a check of a place not cached needs confirm.
        units_budget_month=float(os.environ.get("ORBITRUST_UNITS_BUDGET", "400")),
        units_check_limit=float(os.environ.get("ORBITRUST_UNITS_CHECK_LIMIT", "100")),
        confirm_uncached=os.environ.get("ORBITRUST_CONFIRM_UNCACHED", "1") == "1",
        # Outlines from live OSM where the outline file has none.
        osm_live=os.environ.get("ORBITRUST_OSM_LIVE", "1") == "1",
    )


# Options listed here appear among the parameters only when they differ
# from their default, so a result with every option off reads as before.
OPTION_DEFAULTS = {
    "REFERENCE": "same_pass",
    "AREA_WIDE": "own_history",
    "CONFIRM_MIN_GAP_DAYS": 0,
    "PATCH_DRAWS": 1,
}


def apply_options(text):
    """
    Set parameters from "NAME=VALUE,NAME=VALUE" (back-test runs): the
    value takes the type of the current one; one that is None by
    default takes a number.
    """
    for item in filter(None, (part.strip() for part in text.split(","))):
        name, value = (part.strip() for part in item.split("=", 1))
        name = name.upper()
        if name not in globals() or not name.isupper():
            raise ValueError(f"unknown parameter {name!r}")
        old = globals()[name]
        if isinstance(old, bool):
            new = value.lower() in ("1", "true", "yes")
        elif isinstance(old, str):
            new = value
        elif isinstance(old, int) and "." not in value:
            new = int(value)
        else:
            new = float(value)
        globals()[name] = new


KEPT_OUT = [
    "VERIFY_URL",
    "PRIORITY_SCORER",
    "DAMAGE_MODEL",
    "DAMAGE_PRIOR",
    "DAMAGE_MIN_AREA_M2",
    "HEAT_M",
]


def parameters():
    """All single-value method parameters by name, for display."""
    return {
        name.lower(): value
        for name, value in globals().items()
        if name.isupper()
        and isinstance(value, (int, float, str))
        and name not in KEPT_OUT
        and not (name in OPTION_DEFAULTS and value == OPTION_DEFAULTS[name])
    }
