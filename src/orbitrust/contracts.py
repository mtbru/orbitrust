"""
Shared data formats of engine, service, front end and ML track.

These models are the contract: every file in contracts/examples must
validate against them, and contracts/schemas is generated from them.

Usage:
    python -m orbitrust schemas
"""

from __future__ import annotations

from typing import ClassVar, Literal
from datetime import date, datetime, time

from pydantic import BaseModel, Field, model_serializer, model_validator

Verdict = Literal["supported", "date_differs", "not_detectable", "inconclusive"]
PassState = Literal["clean", "unclear", "changed", "invalid", "thin"]
JobState = Literal["queued", "running", "done", "failed"]
Direction = Literal["ascending", "descending"]
ImageKind = Literal[
    "optical_before", "optical_after", "radar_before", "radar_after",
    "radar_change", "change_maps", "optical_change", "curve",
]
ImageSource = Literal["sentinel-1-grd", "sentinel-2-l2a", "engine"]
Parameter = float | int | str | None
Reference = Literal["same_pass", "centred_history"]


class OptionFields(BaseModel):
    """
    A model whose fields in UNSET_OMITTED are left out of its output
    while they are None: they belong to options that are off by default
    (config.REFERENCE, PATCH_DRAWS, ...), so a result with every option
    off serialises as it did before those options existed.
    """

    UNSET_OMITTED: ClassVar[tuple[str, ...]] = ()

    @model_serializer(mode="wrap")
    def omit_unset_options(self, handler):
        data = handler(self)
        for key in self.UNSET_OMITTED:
            if key in data and data[key] is None:
                del data[key]
        return data


class Pin(BaseModel):
    """A point on the map in EPSG:4326."""

    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class Claim(BaseModel):
    """One claim: a building and the date the claimant gives."""

    claim_id: str
    label: str = ""
    footprint: dict | None = None
    pin: Pin | None = None
    claimed_date: date
    claimed_time: time | None = None
    lang: Literal["en", "uk"] = "en"
    # The detection method for this claim, one of GET /api/scorers;
    # None runs the service's default (ORBITRUST_SCORER).
    scorer: str | None = None
    # A place whose Sentinel-1 passes are not all cached costs
    # processing units; the service runs it only with confirm true
    # (GET /api/estimate says what it would cost). Not part of a result.
    confirm: bool | None = None
    # With a pin: the OpenStreetMap way or relation of the place chosen
    # in the address search (GeocodeHit.osm_id); its outline is checked.
    osm_id: str | None = None

    @model_validator(mode="after")
    def one_place(self):
        """Exactly one of footprint (GeoJSON polygon) and pin."""
        if (self.footprint is None) == (self.pin is None):
            raise ValueError("give either a footprint or a pin")

        return self


class Engine(BaseModel):
    version: str
    commit: str


class MethodRef(OptionFields):
    """
    Which scorer and parameters produced a result.

    reference names what each pass was judged against when it is not the
    rank among the patches of the same pass: "centred_history" (see
    config.REFERENCE). Absent means "same_pass".
    """

    UNSET_OMITTED: ClassVar[tuple[str, ...]] = ("reference",)

    scorer: str
    parameters: dict[str, Parameter]
    reference: Reference | None = None


class Building(BaseModel):
    """The analysed building; footprint is GeoJSON in EPSG:4326."""

    id: str
    area_m2: float
    cells: int
    footprint: dict | None = None
    centroid: Pin | None = None
    tags: dict[str, str] = {}


class Chip(BaseModel):
    """The 3 km square around the building that every pass covers."""

    centre: Pin
    bounds: list[float] = Field(min_length=4, max_length=4)
    epsg: int
    size_px: int
    pixel_m: float


class ClaimedWindow(BaseModel):
    """
    The claimed day in the building's time zone (method parameter
    claim_timezone) plus the tolerance, in UTC.
    """

    claimed_date: date
    from_utc: datetime
    to_utc: datetime


class NeighbourBand(BaseModel):
    """Scores of the same-shaped patches around the building."""

    p50: float
    p90: float
    p99: float


class Pass(OptionFields):
    """
    One Sentinel-1 pass and what the engine saw on it.

    level: the value the state thresholds were applied to, present only
    when the reference is not the same-pass rank.
    """

    UNSET_OMITTED: ClassVar[tuple[str, ...]] = ("level",)

    time_utc: datetime
    platform: str
    rel_orbit: int
    direction: Direction
    period: Literal["normal", "test"]
    valid: bool
    thin: bool
    area_wide: bool
    score: float | None = None
    rank: float | None = None
    level: float | None = None
    own: float | None = None
    neighbours: NeighbourBand | None = None
    cells_changed: float | None = None
    state: PassState
    lasting: bool = False
    product: str
    quality: list[str] = []


class Track(BaseModel):
    """One relative orbit, and its bracket if it sees the change."""

    rel_orbit: int
    direction: Direction
    platforms: list[str] = []
    passes: int = 0
    sees_change: bool
    last_clean_utc: datetime | None = None
    first_changed_utc: datetime | None = None
    hours: float | None = None


class Bracket(BaseModel):
    from_utc: datetime
    to_utc: datetime
    hours: float
    rel_orbit: int | None = None


class Brackets(BaseModel):
    all_track: Bracket | None = None
    same_track: Bracket | None = None
    tracks_disagree: bool = False


class Patches(BaseModel):
    count: int
    seed: int


class Stability(BaseModel):
    """
    The verdict under several patch draws (PATCH_DRAWS).

    Each draw has its own seed, but the draws are not disjoint: on the
    simulated 3 km chip each set of 300 held 231-242 distinct places
    and two sets shared 87-100 of them, so "agree" can overstate how
    stable the verdict is where a chip offers few valid places.
    """

    draws: int
    agree: bool
    verdicts: list[Verdict]


class OpticalScene(BaseModel):
    """A Sentinel-2 scene over the chip; used_for marks the pictures."""

    time_utc: datetime
    platform: str
    product: str
    cloud_cover_tile: float | None = None
    cloud_share_chip: float | None = None
    used_for: Literal["before", "after"] | None = None


class ImageRef(BaseModel):
    """
    One picture of a result, with what a map and a credit line need.

    bounds are west, south, east, north in EPSG:4326, for map overlays.
    """

    name: str
    kind: ImageKind
    source: ImageSource
    title: str
    date_utc: datetime | None = None
    product: str | None = None
    bounds: list[float] | None = Field(default=None, min_length=4, max_length=4)
    width: int
    height: int
    url: str
    attribution: str = ""


class RecordRef(BaseModel):
    """The signed record behind a result and where to check it."""

    record_id: str
    issued_utc: datetime
    signed: bool
    timestamped: bool
    files: list[str] = []
    verify_url: str | None = None
    qr_url: str | None = None


class BuildingGroup(BaseModel):
    """Claims that share one building and so one computation."""

    building_id: str
    claim_ids: list[str]


class Damage(BaseModel):
    """
    How likely the building is damaged, and how much of it changed.

    probability: the chance that UNOSAT would call the building
    destroyed or severely damaged, given the radar and assuming that
    prior of the claims are real (orbitrust.calibration); low and high
    span 80 % of the refits of the fit. It is read from level, the
    review level under model, and never changes the verdict. A low
    value says the radar does not show damage, not that there is none.

    changed_share: of the building's radar cells (cell_m), the share
    whose departure reaches threshold on the pass where the level
    peaks (pass_utc) and again on one of the next passes. It measures
    changed backscatter, not the degree of destruction.

    note says why a value is missing.
    """

    probability: float | None = Field(default=None, ge=0, le=1)
    probability_low: float | None = Field(default=None, ge=0, le=1)
    probability_high: float | None = Field(default=None, ge=0, le=1)
    prior: float
    model: str
    calibration: str | None = None
    level: float | None = Field(default=None, ge=0, le=1)
    changed_share: float | None = Field(default=None, ge=0, le=1)
    changed_cells: int = 0
    building_cells: int = 0
    threshold: float
    cell_m: int
    pass_utc: datetime | None = None
    note: str | None = None


class Result(OptionFields):
    """
    Everything the engine found for one claim.

    reasons say why a verdict is inconclusive; notes are remarks on a
    decided verdict from options that are off by default (area_wide,
    patch_draw). notes and stability are absent while unset.
    """

    UNSET_OMITTED: ClassVar[tuple[str, ...]] = ("notes", "stability", "damage")

    claim_id: str
    record_id: str
    label: str = ""
    engine: Engine
    method: MethodRef
    building: Building
    chip: Chip
    claimed: ClaimedWindow
    passes: list[Pass]
    tracks: list[Track]
    brackets: Brackets
    verdict: Verdict
    verdict_text: str
    reasons: list[str] = []
    limits: list[str] = []
    warnings: list[str] = []
    patches: Patches
    notes: list[str] | None = None
    stability: Stability | None = None
    damage: Damage | None = None
    images: list[ImageRef] = []
    optical: list[OpticalScene] = []
    record: RecordRef
    group: BuildingGroup | None = None
    created_utc: datetime


class Job(BaseModel):
    """A running computation for one claim or one batch."""

    job_id: str
    kind: Literal["claim", "batch"] = "claim"
    claim_id: str | None = None
    batch_id: str | None = None
    state: JobState
    passes_done: int = 0
    passes_total: int = 0
    message: str = ""
    error: str | None = None
    created_utc: datetime | None = None
    updated_utc: datetime | None = None


class JobList(BaseModel):
    """The latest jobs of the service, newest first (for debugging)."""

    jobs: list[Job]


class Footprint(BaseModel):
    """A building outline as GeoJSON in EPSG:4326."""

    building_id: str
    area_m2: float
    centroid: Pin | None = None
    tags: dict[str, str] = {}
    footprint: dict
    excluded: bool = False
    excluded_reason: str | None = None


class BuildingList(BaseModel):
    """Buildings inside a map area, for picking one on the map."""

    bbox: list[float] = Field(min_length=4, max_length=4)
    buildings: list[Footprint]
    truncated: bool = False


class GeocodeHit(BaseModel):
    label: str
    lat: float
    lon: float
    kind: str = ""
    # The OpenStreetMap way or relation the hit names ("way/53315512"),
    # for GET /api/footprints?osm_id=…; None for points (nodes).
    osm_id: str | None = None


class GeocodeResult(BaseModel):
    """Places matching an address search, from OpenStreetMap."""

    query: str
    hits: list[GeocodeHit]
    attribution: str = "© OpenStreetMap contributors"


class PassInfo(BaseModel):
    time_utc: datetime
    platform: str
    rel_orbit: int
    direction: Direction
    product: str


class Coverage(BaseModel):
    """Which passes exist over a place, before any claim is run."""

    centre: Pin
    from_utc: datetime
    to_utc: datetime
    sentinel1: list[PassInfo]
    sentinel2: list[OpticalScene]
    passes_per_track: dict[str, int]


class Estimate(BaseModel):
    """
    What a check of one building on one date would fetch and cost,
    before it runs. Units are Sentinel Hub processing units.
    """

    centre: Pin
    building_id: str | None = None
    claimed_date: date
    # Every Sentinel-1 pass of the check is in the service's cache.
    cached: bool
    # Key of the example this building is (GET /api/examples), if any.
    example: str | None = None
    # Data must be fetched (cached false, examples too): POST
    # /api/claims answers 409 with this estimate unless the claim
    # carries confirm true.
    needs_confirm: bool
    passes_total: int
    passes_to_fetch: int
    pictures_to_fetch: int
    units_estimated: float
    seconds_estimated: int
    # This service's own tally for the calendar month (UTC), from its
    # cache folder; units spent elsewhere with the same login are not
    # in it.
    units_used_month: float
    units_budget_month: float
    units_left_month: float
    units_check_limit: float
    # False when the estimate exceeds the per-check limit or what is
    # left of the monthly budget; confirm does not override it.
    allowed: bool
    refusal: str | None = None
    usage_note: str


class CellWindow(BaseModel):
    """A square of cells, square in UTM; corners are its outer edges."""

    rows: int
    cols: int
    epsg: int
    corners: dict[Literal["NW", "NE", "SE", "SW"], Pin]


class CellPass(BaseModel):
    time_utc: datetime
    rel_orbit: int | None = None
    state: str | None = None
    # values[row][col], row 0 = north; None = no data.
    values: list[list[float | None]]


class CellGrid(BaseModel):
    """
    The classical per-cell measure around the building on every pass
    of the test period, for the map. Not part of the signed record.
    """

    claim_id: str
    measure: str
    unit: str
    threshold: float
    cell_m: int
    window: CellWindow
    # 1 for the cells that count for the building (outline + 20 m).
    mask: list[list[int]]
    passes: list[CellPass]
    # The claim's Result.damage, to print beside the map.
    changed_share: float | None = None
    probability: float | None = None


class AreaWindow(BaseModel):
    from_utc: datetime
    to_utc: datetime


class AreaBuilding(BaseModel):
    building_id: str
    area_m2: float
    footprint: dict
    # supported and date_differs -> lasting_change; not_detectable ->
    # no_change_seen; inconclusive, excluded, too small ->
    # cannot_be_judged.
    class_: Literal["lasting_change", "no_change_seen", "cannot_be_judged"] = Field(alias="class")
    window: AreaWindow | None = None
    # A learned method's output, 0 to 1 (median over the passes since
    # the stated date); None for classical methods.
    value: float | None = None
    # As Result.damage. changed_share from the departure maps for every
    # judged building; probability only when the area's scorer is the
    # damage model (config.DAMAGE_MODEL), as its levels are at hand.
    changed_share: float | None = Field(default=None, ge=0, le=1)
    probability: float | None = Field(default=None, ge=0, le=1)

    model_config = {"populate_by_name": True}


class AreaValue(BaseModel):
    label: str


class AreaAnswer(BaseModel):
    """Every building in the claim's view, each checked on its own."""

    claim_id: str
    claimed_date: date
    scorer: str
    value: AreaValue | None = None
    buildings: list[AreaBuilding]
    truncated: bool = False


class AreaState(BaseModel):
    """An area check that is running or failed (no buildings yet)."""

    claim_id: str
    state: Literal["running", "failed"]
    error: str | None = None


class Example(BaseModel):
    """A building with a known event that the demo offers to check."""

    key: str
    label: str
    # What happened and on which date, as the source states it.
    line: str
    lat: float
    lon: float
    building_id: str
    claimed_date: date
    # The outcome the source or the back-test gives, in verdict terms.
    expected: str
    source: str
    # Every Sentinel-1 pass of the check is in this service's cache.
    cached: bool


class ExampleList(BaseModel):
    examples: list[Example]


class ContextItem(BaseModel):
    """An independent report near the place, for orientation only."""

    source: Literal["viina", "firms", "ucdp"]
    kind: str
    time_utc: datetime | None = None
    event_date: date
    distance_km: float
    text: str = ""
    url: str | None = None
    licence: str = ""


class Context(BaseModel):
    claim_id: str
    radius_km: float
    days_before: int
    days_after: int
    note: str
    items: list[ContextItem]


class BatchRow(OptionFields):
    """
    One line of the Register table; notes as in Result.

    priority orders the claims for review, from 0 to 1, higher first:
    how far the building stands out after the claimed date under the
    review scorer (Batch.priority_scorer). It never changes the
    verdict and is absent where it could not be computed.
    """

    UNSET_OMITTED: ClassVar[tuple[str, ...]] = (
        "notes",
        "priority",
        "probability",
        "changed_share",
    )

    claim_id: str
    label: str = ""
    record_id: str | None = None
    building_id: str | None = None
    area_m2: float | None = None
    claimed_date: date
    verdict: Verdict | None = None
    reasons: list[str] = []
    notes: list[str] | None = None
    bracket_from_utc: datetime | None = None
    bracket_to_utc: datetime | None = None
    needs_review: bool
    priority: float | None = Field(default=None, ge=0, le=1)
    # As Result.damage: damage probability and changed area, 0 to 1.
    probability: float | None = Field(default=None, ge=0, le=1)
    changed_share: float | None = Field(default=None, ge=0, le=1)
    group_size: int = 1
    thumbnail_url: str | None = None
    lat: float
    lon: float


class Batch(OptionFields):
    """
    A batch of claims; priority_scorer names the scorer behind the
    rows' priority and is absent when no row has one.
    """

    UNSET_OMITTED: ClassVar[tuple[str, ...]] = ("priority_scorer",)

    batch_id: str
    label: str = ""
    created_utc: datetime
    state: JobState
    rows_done: int
    rows_total: int
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)
    counts: dict[str, int]
    groups: list[BuildingGroup]
    rows: list[BatchRow]
    priority_scorer: str | None = None


class BatchAccepted(BaseModel):
    batch_id: str
    job_id: str
    claims: int


class BatchSummary(BaseModel):
    batch_id: str
    label: str = ""
    created_utc: datetime
    state: JobState
    rows_total: int
    counts: dict[str, int]


class BatchList(BaseModel):
    batches: list[BatchSummary]


class Record(BaseModel):
    """What the check page shows first when opened from a QR code."""

    record_id: str
    claim_id: str
    label: str = ""
    building_id: str
    verdict: Verdict
    issued_utc: datetime
    signed: bool
    timestamped: bool
    files: list[str] = []


class VerifyRequest(BaseModel):
    """Check a stored record by id, or a manifest with its signature."""

    record_id: str | None = None
    manifest: dict | None = None
    signature: str | None = None
    rerun: bool = False

    @model_validator(mode="after")
    def something_to_check(self):
        """A record id, or a manifest together with its signature."""
        if self.record_id is None and (self.manifest is None or self.signature is None):
            raise ValueError("give a record_id, or a manifest and a signature")

        return self


class VerifyCheck(BaseModel):
    """One step of the check; ok is None when the step did not run."""

    name: str
    ok: bool | None = None
    detail: str = ""


class VerifyReport(BaseModel):
    record_id: str
    ok: bool
    checked_utc: datetime | None = None
    checks: list[VerifyCheck]


class PublicKey(BaseModel):
    algorithm: Literal["Ed25519"]
    key_id: str = ""
    public_key: str


class VerdictText(BaseModel):
    """
    headline: the verdict in a few words, printed large. en: the line
    under it; inconclusive's is a template, {reasons} = the reason
    phrases (MethodInfo.reasons) joined with "; ", first letter capital.
    """

    verdict: Verdict
    colour: str
    headline: str
    en: str
    uk: str | None = None


class MethodInfo(OptionFields):
    """
    Wording and parameters, so no screen hard-codes them.

    reference as in MethodRef: absent means "same_pass".
    """

    UNSET_OMITTED: ClassVar[tuple[str, ...]] = ("reference",)

    version: str
    parameters: dict[str, Parameter]
    reference: Reference | None = None
    verdicts: list[VerdictText]
    reasons: dict[str, str] = Field(
        default_factory=dict, description="Reason code (Result.reasons) to its phrase."
    )
    limits: list[str]
    credits: list[str]


class Quota(BaseModel):
    """Copernicus Data Space use this month, as far as we counted it."""

    month: str
    requests_used: int
    requests_limit: int
    processing_units_used: float
    processing_units_limit: float


class Status(BaseModel):
    version: str
    mock: bool
    scorers: list[str]
    cached_passes: int | None = None
    results: int | None = None
    quota: Quota | None = None


class ScorerInfo(BaseModel):
    """One detection method a claim may name, and whether it runs here."""

    name: str
    label: str
    kind: Literal["classical", "learned"]
    description: str = ""
    available: bool
    reason: str | None = None


class ScorerList(BaseModel):
    """The methods of this service; default runs when a claim names none."""

    default: str
    scorers: list[ScorerInfo]


class BacktestCase(BaseModel):
    key: str
    name: str
    event_date: date
    verdict: Verdict | None = None
    all_track_hours: float | None = None
    same_track_hours: float | None = None
    contains_date: bool | None = None
    status: str = ""


class ScorerScore(BaseModel):
    """Detection numbers of one scorer on one held-out split."""

    scorer: str
    split: str
    n_damaged: int
    n_undamaged: int
    precision: float | None = None
    recall: float | None = None
    false_alarm_rate: float | None = None
    median_bracket_hours: float | None = None


class BacktestReport(BaseModel):
    generated_utc: datetime
    scorer: str
    cases: list[BacktestCase]
    summary: dict[str, Parameter]
    comparison: list[ScorerScore]


MODELS = {
    "key": PublicKey,
    "job": Job,
    "jobs": JobList,
    "batch": Batch,
    "claim": Claim,
    "method": MethodInfo,
    "record": Record,
    "result": Result,
    "status": Status,
    "scorers": ScorerList,
    "verify": VerifyReport,
    "context": Context,
    "batches": BatchList,
    "geocode": GeocodeResult,
    "backtest": BacktestReport,
    "coverage": Coverage,
    "estimate": Estimate,
    "cells": CellGrid,
    "area": AreaAnswer,
    "examples": ExampleList,
    "buildings": BuildingList,
    "footprint": Footprint,
    "batch_accepted": BatchAccepted,
    "verify_request": VerifyRequest,
}
