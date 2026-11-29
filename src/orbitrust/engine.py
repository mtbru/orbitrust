"""
The engine: one claim in, one result out.

analyse works on arrays only, so tests can feed it simulated passes.
run does the rest: outline, chip, pass list, rasters, analysis, and the
Result contract.

Usage:
    python -m orbitrust check claim.json
"""

import uuid
import subprocess
from pathlib import Path
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone

import httpx
import numpy as np
from scipy import ndimage
from shapely.geometry import shape

from orbitrust.config import settings
from orbitrust.scorers import classical
from orbitrust import (
    __version__,
    catalogue,
    calibration,
    cells,
    config,
    footprints,
    quality,
    rasters,
    scoring,
    texts,
    verdict,
    zones,
)
from orbitrust.contracts import (
    Bracket,
    Brackets,
    Building,
    Chip,
    ClaimedWindow,
    Damage,
    Engine,
    MethodRef,
    NeighbourBand,
    Pass,
    Patches,
    RecordRef,
    Result,
    Track,
)

PATCH_ATTEMPTS = 40000
KEEP_OUT_CELLS = 2
CHANGED_CELL_Z = 3.0
FETCH_WORKERS = 4
REPO = Path(__file__).resolve().parents[2]
DAMAGE_SCORERS = {}


@dataclass
class Analysis:
    building: np.ndarray
    patches: np.ndarray
    patch_masks: np.ndarray
    departure: np.ndarray
    decision: verdict.Decision
    stability: dict | None = None


def engine_commit():
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO,
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def built_up_map(stack):
    """Cells brighter in the normal than the chip's median cell."""
    normal = np.asarray(stack.normal, dtype=bool)
    if not normal.any():
        return np.zeros(cells.to_cells(stack.vv[:1])[0].shape, dtype=bool)

    with np.errstate(invalid="ignore"):
        brightness = np.nanmean(cells.to_cells(stack.vv[normal]), axis=0)
        return brightness > np.nanmedian(brightness)


def place_patches(building, built_up, seed, count=config.PATCHES):
    """
    Copies of the building's cell mask at random places in the chip.

    A place counts when the copy lies inside the chip, keeps two cells
    away from the building, and is at least BUILT_UP_SHARE built-up.
    """
    rows, cols = np.nonzero(building)
    if len(rows) == 0:
        return np.zeros((0, *building.shape), dtype=bool)

    keep_out = ndimage.binary_dilation(building, np.ones([3, 3]), iterations=KEEP_OUT_CELLS)
    rng = np.random.default_rng(seed)
    shifts = []
    for _ in range(PATCH_ATTEMPTS):
        dr = int(rng.integers(-rows.min(), building.shape[0] - rows.max()))
        dc = int(rng.integers(-cols.min(), building.shape[1] - cols.max()))
        if keep_out[rows + dr, cols + dc].any():
            continue
        if built_up[rows + dr, cols + dc].mean() < config.BUILT_UP_SHARE:
            continue
        shifts.append([dr, dc])
        if len(shifts) == count:
            break

    masks = np.zeros((len(shifts), *building.shape), dtype=bool)
    for index, [dr, dc] in enumerate(shifts):
        masks[index, rows + dr, cols + dc] = True
    return masks


def draw_seeds(seed, draws):
    """The claim's seed, then seed + 1, seed + 2, ... (one per draw)."""
    return [(int(seed) + k) % 2**64 if k else seed for k in range(draws)]


def analyse(
    stack,
    tracks,
    test,
    building,
    seed,
    scorer,
    claimed_date,
    area_m2,
    built_up=None,
    draws=None,
    zone=None,
):
    """
    Scores of the building and its patches, then the decision.

    With PATCH_DRAWS (or draws) above 1, the claim is also judged on
    further independent patch sets; the decision stays the first set's
    and stability says whether the verdicts agree. built_up overrides
    the map the patches are placed on (default: from this stack).
    """
    draws = config.PATCH_DRAWS if draws is None else draws
    if not isinstance(draws, int) or isinstance(draws, bool) or draws < 1:
        raise ValueError(f"PATCH_DRAWS must be a whole number of at least 1, not {draws!r}")
    built_up = built_up_map(stack) if built_up is None else built_up
    patch_sets = [place_patches(building, built_up, s) for s in draw_seeds(seed, draws)]
    masks = np.concatenate([building[None], *patch_sets])
    scores = scorer.score(stack, cells.cells_to_pixels(masks))
    departure = classical.Departure().maps(stack)
    shift_map = classical.shift_map(stack)
    shift = classical.top_mean(shift_map[None], masks, config.TOP_SHARE)[0]

    decisions = []
    start = 1
    for patch_masks in patch_sets:
        columns = slice(start, start + len(patch_masks))
        start += len(patch_masks)
        evidence = verdict.Evidence(
            times=stack.times,
            tracks=tracks,
            groups=stack.groups,
            normal=stack.normal,
            test=test,
            building=scores[:, 0],
            patches=scores[:, columns],
        )
        others = shift[columns]
        shift_rank = float(np.mean(others < shift[0])) if len(others) else 0.0
        decisions.append(
            verdict.decide(
                evidence,
                claimed_date,
                area_m2,
                int(building.sum()),
                len(patch_masks),
                shift_rank,
                zone=zone,
            )
        )

    decision = decisions[0]
    stability = None
    if draws > 1:
        verdicts = [entry.verdict for entry in decisions]
        agree = len(set(verdicts)) == 1
        stability = {"draws": draws, "agree": agree, "verdicts": verdicts}
        if not agree:
            decision.notes.append("patch_draw")
    first = slice(1, 1 + len(patch_sets[0]))
    return Analysis(scores[:, 0], scores[:, first], patch_sets[0], departure, decision, stability)


def periods(claimed_date):
    """Start and end of the normal, end of the test, in UTC."""
    day = datetime.combine(claimed_date, time(0), timezone.utc)
    return [
        day + timedelta(days=config.NORMAL_START_DAYS),
        day + timedelta(days=config.NORMAL_END_DAYS),
        day + timedelta(days=config.TEST_END_DAYS),
    ]


def fetch_all(chip, found, progress=None):
    """Fetch every pass (four at a time); report progress as it goes."""
    done = [0]
    with httpx.Client() as client, ThreadPoolExecutor(FETCH_WORKERS) as pool:
        futures = [pool.submit(rasters.fetch, chip, acquisition, client) for acquisition in found]
        out = []
        for future in futures:
            out.append(future.result())
            done[0] += 1
            if progress is not None:
                progress(done[0], len(found))
    return out


def load_stack(chip, found, fetched, normal_end, left_out):
    """Read the rasters; keep the valid, unflagged ones in a Stack."""
    coverage = []
    vv_list = []
    vh_list = []
    for tif, _ in fetched:
        vv, vh, valid = rasters.read(tif)
        coverage.append(float(valid.mean()))
        vv_list.append(vv.astype("float32"))
        vh_list.append(vh.astype("float32"))

    keep = [
        i
        for i, share in enumerate(coverage)
        if share >= config.MIN_VALID_SHARE and i not in left_out
    ]
    shape = [0, chip.size_px, chip.size_px]
    stack = scoring.PassStack(
        times=[found[i].start for i in keep],
        groups=[found[i].group for i in keep],
        normal=[found[i].start < normal_end for i in keep],
        vv=np.stack([vv_list[i] for i in keep]) if keep else np.zeros(shape, "float32"),
        vh=np.stack([vh_list[i] for i in keep]) if keep else np.zeros(shape, "float32"),
    )
    return stack, keep, coverage


def thin_groups(stack):
    counts = {}
    for group, normal in zip(stack.groups, stack.normal, strict=True):
        counts[group] = counts.get(group, 0) + int(normal)
    return {group for group, count in counts.items() if count < config.MIN_NORMAL_PASSES}


def pass_list(found, fetched, keep, coverage, notes, analysis, building_mask, normal_end, thin):
    """The Pass contract for every pass, valid or not."""
    calls = analysis.decision.calls
    position = {index: row for row, index in enumerate(keep)}
    out = []
    for index, acquisition in enumerate(found):
        meta = fetched[index][1]
        row = position.get(index)
        entry = {
            "time_utc": acquisition.start,
            "platform": acquisition.platform,
            "rel_orbit": acquisition.rel_orbit,
            "direction": acquisition.direction,
            "period": "normal" if acquisition.start < normal_end else "test",
            "valid": row is not None,
            "thin": acquisition.group in thin,
            "area_wide": False,
            "state": "invalid",
            "product": ", ".join(meta.get("products", [])) or "unknown",
            "quality": coverage_note(coverage[index]) + notes[index],
        }
        if row is not None:
            entry["state"] = calls.state[row]
            if calls.scored[row]:
                patches = analysis.patches[row]
                patches = patches[~np.isnan(patches)]
                building_departure = analysis.departure[row][building_mask]
                entry.update(
                    score=round(float(analysis.building[row]), 4),
                    rank=round(float(calls.rank[row]), 4),
                    level=level_of(calls, row),
                    own=round(float(calls.own[row]), 4),
                    area_wide=bool(calls.area_wide[row]),
                    lasting=bool(calls.lasting[row]),
                    cells_changed=round(
                        float(np.nanmean(building_departure >= CHANGED_CELL_Z)), 4
                    ),
                )
                if len(patches):
                    p50, p90, p99 = np.percentile(patches, [50, 90, 99])
                    entry["neighbours"] = NeighbourBand(
                        p50=round(float(p50), 4),
                        p90=round(float(p90), 4),
                        p99=round(float(p99), 4),
                    )
        out.append(Pass(**entry))
    return out


def reference_field():
    """config.REFERENCE for a result; None (left out) by default."""
    return None if config.REFERENCE == "same_pass" else config.REFERENCE


def level_of(calls, row):
    """The judged level when it is not the rank, else None."""
    if calls.reference == "same_pass" or np.isnan(calls.level[row]):
        return None
    return round(float(calls.level[row]), 4)


def coverage_note(share):
    return [] if share >= config.MIN_VALID_SHARE else [f"coverage {share:.0%}"]


def pass_notes(found, fetched, lon, lat):
    """Quality notes per pass, and the passes to leave out for them."""
    if not config.PASS_QUALITY:
        return [[] for _ in found], set()

    notes = quality.for_passes(found, fetched, lon, lat)
    flagged = {i for i, texts in enumerate(notes) if any(map(quality.is_flag, texts))}
    return notes, flagged if config.LEAVE_OUT_FLAGGED else set()


def track_list(found, decision):
    out = []
    for call in decision.tracks:
        members = [a for a in found if a.rel_orbit == call.rel_orbit]
        out.append(
            Track(
                rel_orbit=call.rel_orbit,
                direction=members[0].direction,
                platforms=sorted({a.platform for a in members}),
                passes=len(members),
                sees_change=call.sees_change,
                last_clean_utc=call.last_clean,
                first_changed_utc=call.first_changed,
                hours=None if call.hours is None else round(call.hours, 1),
            )
        )
    return out


def bracket_of(values):
    if values is None:
        return None
    hours = (values[1] - values[0]).total_seconds() / 3600
    rel_orbit = values[2] if len(values) > 2 else None
    return Bracket(
        from_utc=values[0], to_utc=values[1], hours=round(hours, 1), rel_orbit=rel_orbit
    )


def wording(decision):
    """The verdict's headline and line (reasons for inconclusive)."""
    phrases = [verdict.REASON_TEXT.get(reason, reason) for reason in decision.reasons]
    return texts.verdict_text(decision.verdict, phrases)


def resolve_footprint(claim):
    """
    The claim's outline, the place it chose in the address search
    (osm_id), or the building under its pin.
    """
    if claim.footprint is not None:
        return {"building_id": f"drawn-{claim.claim_id}", "footprint": claim.footprint}
    if getattr(claim, "osm_id", None):
        return footprints.chosen(claim.osm_id, claim.pin.lon, claim.pin.lat)
    return footprints.at(claim.pin.lon, claim.pin.lat)


def centre_of(geometry):
    point = shape(geometry).representative_point()
    return point.x, point.y


@dataclass
class Prepared:
    """Everything about a claim that does not depend on the scorer."""

    claim: object
    place: dict
    lon: float
    lat: float
    chip: cells.Chip
    mask: np.ndarray
    area: float
    normal_end: datetime
    found: list
    fetched: list
    stack: scoring.PassStack
    keep: list
    coverage: list
    notes: list
    tracks: list
    test: list
    seed: int
    # The zone of the claimed day at the building (zones.zone_at).
    zone: str = config.CLAIM_TIMEZONE


def prepare(claim, progress=None, chip=None):
    """Outline, chip, pass list and rasters for a claim."""
    place = resolve_footprint(claim)
    geometry = place["footprint"]
    lon, lat = centre_of(geometry)
    chip = chip or cells.chip_around(lon, lat)

    normal_start, normal_end, test_end = periods(claim.claimed_date)
    test_end = min(test_end, datetime.now(timezone.utc))
    found = catalogue.acquisitions(lon, lat, normal_start, test_end)
    fetched = fetch_all(chip, found, progress)
    notes, left_out = pass_notes(found, fetched, lon, lat)
    stack, keep, coverage = load_stack(chip, found, fetched, normal_end, left_out)

    if settings().s2 and len(stack.times) > 0:
        from orbitrust.service import fetch_s2
        try:
            window = fetch_s2.fetch_aligned_pc(stack.times, chip)
            stack.s2 = window.s2
            stack.s2_cloud = window.cloud
        except Exception as e:
            notes.append(f"S2 fetch failed, falling back to S1-only: {e}")

    return Prepared(
        claim=claim,
        place=place,
        lon=lon,
        lat=lat,
        chip=chip,
        mask=cells.footprint_mask(geometry, chip),
        area=cells.area_m2(geometry, chip),
        normal_end=normal_end,
        found=found,
        fetched=fetched,
        stack=stack,
        keep=keep,
        coverage=coverage,
        notes=notes,
        tracks=[found[i].rel_orbit for i in keep],
        test=[found[i].start >= normal_end for i in keep],
        seed=cells.seed_for(geometry, claim.claimed_date),
        zone=zones.zone_at(lon, lat),
    )


def analyse_prepared(prepared, scorer, mask=None):
    """Analyse a prepared claim for its building or another mask."""
    return analyse(
        prepared.stack,
        prepared.tracks,
        prepared.test,
        prepared.mask if mask is None else mask,
        prepared.seed,
        scorer,
        prepared.claim.claimed_date,
        prepared.area,
        zone=prepared.zone,
    )


def review_peak(calls, times, test):
    """
    [level, pass index] of the test pass where the building stands out
    most, from 0 to 1; [None, None] when no test pass can be capped.

    Per scored pass its rank among the patches, capped by the best of
    the next LASTING_WITHIN_PASSES passes, as the confirmation rule
    asks; an area-wide pass above the building's own normal maximum
    counts as 1.
    """
    level = np.where(calls.area_wide & calls.above_all, 1.0, calls.rank)
    order = sorted(np.flatnonzero(calls.scored), key=lambda index: times[index])
    best = [None, None]
    for position, index in enumerate(order):
        following = level[order[position + 1 : position + 1 + config.LASTING_WITHIN_PASSES]]
        following = following[~np.isnan(following)]
        if not test[index] or np.isnan(level[index]) or not len(following):
            continue
        capped = float(min(level[index], following.max()))
        if best[0] is None or capped > best[0]:
            best = [capped, int(index)]
    return best


def review_level(calls, times, test):
    """The level of review_peak, rounded; None without one."""
    found = review_peak(calls, times, test)[0]
    return None if found is None else round(found, 4)


def changed_share(departure, mask, times, scored, index):
    """
    [share, changed cells, building cells] of the building's cells
    whose departure reaches CHANGED_CELL_Z on pass index and again on
    one of the next LASTING_WITHIN_PASSES scored passes.
    """
    inside = int(mask.sum())
    if index is None or not inside:
        return [None, 0, inside]
    order = sorted(np.flatnonzero(scored), key=lambda row: times[row])
    position = order.index(index) if index in order else None
    if position is None:
        return [None, 0, inside]
    following = order[position + 1 : position + 1 + config.LASTING_WITHIN_PASSES]
    with np.errstate(invalid="ignore"):
        now = departure[index][mask] >= CHANGED_CELL_Z
        later = np.zeros_like(now)
        for row in following:
            later |= departure[row][mask] >= CHANGED_CELL_Z
    changed = int(np.sum(now & later)) if following else int(np.sum(now))
    return [round(changed / inside, 4), changed, inside]


def damage_model():
    """The scorer of config.DAMAGE_MODEL; None if it cannot run."""
    if config.DAMAGE_MODEL not in DAMAGE_SCORERS:
        try:
            DAMAGE_SCORERS[config.DAMAGE_MODEL] = scoring.scorer(config.DAMAGE_MODEL)
        except (ImportError, FileNotFoundError, KeyError):
            DAMAGE_SCORERS[config.DAMAGE_MODEL] = None
    return DAMAGE_SCORERS[config.DAMAGE_MODEL]


def damage_analysis(prepared, scorer, analysis):
    """The claim under the damage model; its own if it is the same."""
    if scorer.name == config.DAMAGE_MODEL:
        return analysis
    model = damage_model()
    return None if model is None else analyse_prepared(prepared, model)


def damage(prepared, analysis, review):
    """
    Result.damage: the changed area from the departure maps on the pass
    where review peaks, and the probability from its level
    (orbitrust.calibration). review None: no probability, as the model
    cannot run here.
    """
    times = prepared.stack.times
    note = None
    if review is None:
        note = "the damage model cannot run here (no torch or no weights)"
    calls = (analysis if review is None else review).decision.calls
    level, index = review_peak(calls, times, prepared.test)
    scored = calls.scored
    share, changed, inside = changed_share(analysis.departure, prepared.mask, times, scored, index)
    found = None
    if review is not None and level is not None:
        if prepared.area < config.DAMAGE_MIN_AREA_M2:
            note = f"buildings under {config.DAMAGE_MIN_AREA_M2:,} m² are outside the calibration"
        else:
            found = calibration.probability(config.DAMAGE_MODEL, level)
            if found is None:
                note = f"no calibration for {config.DAMAGE_MODEL}"
    elif level is None:
        note = "no pass of the test period can be judged"
    return Damage(
        probability=found[0] if found else None,
        probability_low=found[1] if found else None,
        probability_high=found[2] if found else None,
        prior=config.DAMAGE_PRIOR,
        model=config.DAMAGE_MODEL,
        calibration=calibration.reference() if found else None,
        level=None if review is None or level is None else round(level, 4),
        changed_share=share,
        changed_cells=changed,
        building_cells=inside,
        threshold=CHANGED_CELL_Z,
        cell_m=int(prepared.chip.cell_m),
        pass_utc=None if index is None else times[index],
        note=note,
    )


def review_priority(prepared, scorer):
    """
    The review level of a prepared claim under another scorer.

    For ordering many claims (config.PRIORITY_SCORER); the claim's
    verdict comes from its own analysis and is not touched.
    """
    analysis = analyse_prepared(prepared, scorer)
    return review_level(analysis.decision.calls, prepared.stack.times, prepared.test)


def assemble(prepared, analysis, scorer, review=None):
    """The Result contract of an analysed claim."""
    claim = prepared.claim
    decision = analysis.decision
    if not prepared.keep and "too_few_passes" not in decision.reasons:
        decision.reasons.append("too_few_passes")

    created = datetime.now(timezone.utc)
    record_id = f"r-{uuid.uuid4().hex[:12]}"
    centre = {"lat": prepared.lat, "lon": prepared.lon}
    chip = prepared.chip
    passes = pass_list(
        prepared.found,
        prepared.fetched,
        prepared.keep,
        prepared.coverage,
        prepared.notes,
        analysis,
        prepared.mask,
        prepared.normal_end,
        thin_groups(prepared.stack),
    )

    return Result(
        claim_id=claim.claim_id,
        record_id=record_id,
        label=claim.label,
        engine=Engine(version=__version__, commit=engine_commit()),
        method=MethodRef(
            scorer=scorer.name,
            parameters=config.parameters() | {"claim_timezone": prepared.zone},
            reference=reference_field(),
        ),
        building=Building(
            id=prepared.place["building_id"],
            area_m2=round(prepared.area, 1),
            cells=int(prepared.mask.sum()),
            footprint=prepared.place["footprint"],
            centroid=centre,
            tags=prepared.place.get("tags", {}),
        ),
        chip=Chip(
            centre=centre,
            bounds=chip.bounds_lonlat(),
            epsg=chip.epsg,
            size_px=chip.size_px,
            pixel_m=chip.pixel_m,
        ),
        claimed=ClaimedWindow(
            claimed_date=claim.claimed_date,
            from_utc=decision.claimed[0],
            to_utc=decision.claimed[1],
        ),
        passes=passes,
        tracks=track_list(prepared.found, decision),
        brackets=Brackets(
            all_track=bracket_of(decision.all_track),
            same_track=bracket_of(decision.same_track),
            tracks_disagree=decision.tracks_disagree,
        ),
        verdict=decision.verdict,
        verdict_text=wording(decision),
        reasons=decision.reasons,
        limits=texts.LIMITS,
        warnings=decision.warnings,
        patches=Patches(count=len(analysis.patch_masks), seed=prepared.seed),
        notes=decision.notes or None,
        stability=analysis.stability,
        record=RecordRef(record_id=record_id, issued_utc=created, signed=False, timestamped=False),
        damage=damage(prepared, analysis, review),
        created_utc=created,
    )


def run(claim, scorer_name=None, progress=None, chip=None):
    """Run the engine on one claim: the Result, and what led to it."""
    scorer = scoring.scorer(scorer_name or settings().scorer)
    prepared = prepare(claim, progress, chip)
    analysis = analyse_prepared(prepared, scorer)
    review = damage_analysis(prepared, scorer, analysis)
    return assemble(prepared, analysis, scorer, review), prepared, analysis
