"""
From scores to pass states, brackets and the verdict.

Everything here sees only the scores of the building and of its patches
per pass, never the rasters, so every scorer goes through the same
rules.

No verdict rejects a claim: "date_differs" and "not_detectable" send it
to a person.
"""

import warnings
from zoneinfo import ZoneInfo
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone

import numpy as np

from orbitrust import config

REASON_TEXT = {
    "too_small": "the building is too small for 10 m radar pixels",
    "too_few_patches": "too few comparable places around the building",
    "change_before": "the building already changed before the test period",
    "thin_normal": "too few earlier passes to know what normal looks like",
    "too_few_passes": "too few radar passes after the claimed date",
    "unconfirmed": "a change appears but no later pass confirms it yet",
    "no_clean_pass": "no pass shows the building unchanged before the change",
    "area_wide": (
        f"area-wide change: more than {config.AREA_WIDE_SHARE:.0%} of the comparable"
        " places changed on the same passes"
    ),
}
# Remarks on a decided verdict (Decision.notes, Result.notes).
NOTE_TEXT = {
    "area_wide": REASON_TEXT["area_wide"] + "; those passes were not judged",
    "patch_draw": "the verdict depends on where the comparable places were drawn",
}
REFERENCES = ("same_pass", "centred_history")
GAP_SLACK = timedelta(hours=1)
AREA_WIDE_MODES = ("own_history", "guarded")


@dataclass
class Evidence:
    """Per pass: when, which track and group, period, and the scores."""

    times: list[datetime]
    tracks: list[int]
    groups: list[str]
    normal: list[bool]
    test: list[bool]
    building: np.ndarray
    patches: np.ndarray


@dataclass
class Calls:
    """
    Per pass: rank, own, area-wide, state and whether it lasts.

    level is what the thresholds were applied to: the rank under
    REFERENCE = "same_pass", the centred-history level otherwise.
    guarded marks area-wide passes that AREA_WIDE = "guarded" left
    "unclear".
    """

    scored: np.ndarray
    rank: np.ndarray
    own: np.ndarray
    area_wide: np.ndarray
    above_all: np.ndarray
    state: list[str]
    lasting: np.ndarray
    unconfirmed: np.ndarray
    level: np.ndarray | None = None
    guarded: np.ndarray | None = None
    reference: str = "same_pass"


@dataclass
class TrackCall:
    rel_orbit: int
    passes: int
    sees_change: bool
    last_clean: datetime | None = None
    first_changed: datetime | None = None

    @property
    def hours(self):
        if self.last_clean is None or self.first_changed is None:
            return None
        return (self.first_changed - self.last_clean).total_seconds() / 3600


@dataclass
class Decision:
    verdict: str
    reasons: list[str]
    warnings: list[str]
    tracks: list[TrackCall]
    same_track: list | None
    all_track: list | None
    tracks_disagree: bool
    claimed: list[datetime]
    calls: Calls
    extra: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def claimed_window(claimed_date, tolerance_hours=config.CLAIM_TOLERANCE_HOURS, zone=None):
    """
    The claimed day in the building's zone (default
    config.CLAIM_TIMEZONE), in UTC, widened on both sides.
    """
    zone = ZoneInfo(zone or config.CLAIM_TIMEZONE)
    start = datetime.combine(claimed_date, time(0), zone).astimezone(timezone.utc)
    end = datetime.combine(claimed_date + timedelta(days=1), time(0), zone)
    margin = timedelta(hours=tolerance_hours)
    return [start - margin, end.astimezone(timezone.utc) + margin]


def leave_one_out_max(values, normal_index):
    """
    Per pass, the largest normal value, leaving the pass itself out.

    values has shape [passes, ...]; the result has the same shape.
    """
    shape = values.shape[1:]
    if len(normal_index) == 0:
        return np.full(values.shape, -np.inf)

    base = values[normal_index]
    order = np.argsort(np.where(np.isnan(base), -np.inf, base), axis=0)
    first = np.take_along_axis(base, order[-1:], axis=0)[0]
    second = np.take_along_axis(base, order[-2:-1], axis=0)[0] if len(base) > 1 else None
    out = np.broadcast_to(np.nan_to_num(first, nan=-np.inf), (len(values), *shape)).copy()

    for position, index in enumerate(normal_index):
        is_top = order[-1] == position
        fallback = np.full(shape, -np.inf) if second is None else second
        out[index] = np.where(is_top, np.nan_to_num(fallback, nan=-np.inf), out[index])

    return out


def centred_level(building, patches, groups, normal, scored):
    """
    The building's level against the centred history of its group.

    Per pass, the median of the valid patch scores is subtracted from
    the building and from every patch. The level is the share of the
    pooled centred patch scores of the group's normal passes (building
    scored) that lie below the centred building; a normal pass leaves
    its own patches out of the pool. NaN where the pool is empty.
    """
    building = np.asarray(building, dtype=float)
    patches = np.asarray(patches, dtype=float)
    groups = np.asarray(groups)
    base = np.asarray(normal, dtype=bool) & scored
    level = np.full(len(building), np.nan)
    if patches.ndim != 2 or patches.shape[1] == 0:
        return level

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        median = np.nanmedian(patches, axis=1)
    centred = patches - median[:, None]
    target = building - median

    for group in np.unique(groups):
        rows = np.flatnonzero(groups == group)
        pool_rows = rows[base[rows]]
        values = {row: np.sort(centred[row][~np.isnan(centred[row])]) for row in pool_rows}
        pool = np.sort(np.concatenate([values[row] for row in pool_rows] or [np.zeros(0)]))
        for row in rows:
            if not scored[row] or np.isnan(target[row]):
                continue
            below = np.searchsorted(pool, target[row], side="left")
            size = len(pool)
            if row in values:
                below -= np.searchsorted(values[row], target[row], side="left")
                size -= len(values[row])
            if size > 0:
                level[row] = below / size
    return level


def thresholds(reference):
    """Changed, clean and lasting thresholds for the judged level."""
    plain = [config.RANK_CHANGED, config.RANK_CLEAN, config.RANK_LASTING]
    if reference == "same_pass":
        return plain
    centred = [config.CENTRED_RANK_CHANGED, config.CENTRED_RANK_CLEAN, config.CENTRED_RANK_LASTING]
    return [p if c is None else c for p, c in zip(plain, centred, strict=True)]


def call_passes(evidence):
    """Rank, own, area-wide and state of every pass (5.8, 5.9)."""
    if config.REFERENCE not in REFERENCES:
        raise ValueError(f"REFERENCE must be one of {REFERENCES}, not {config.REFERENCE!r}")
    gap = config.CONFIRM_MIN_GAP_DAYS
    if isinstance(gap, bool) or not isinstance(gap, (int, float)) or not gap >= 0:
        raise ValueError(f"CONFIRM_MIN_GAP_DAYS must be a number of at least 0, not {gap!r}")
    if config.AREA_WIDE not in AREA_WIDE_MODES:
        raise ValueError(f"AREA_WIDE must be one of {AREA_WIDE_MODES}, not {config.AREA_WIDE!r}")
    building = np.asarray(evidence.building, dtype=float)
    patches = np.asarray(evidence.patches, dtype=float)
    normal = np.asarray(evidence.normal, dtype=bool)
    scored = ~np.isnan(building)
    normal_index = np.flatnonzero(normal & scored)

    with np.errstate(invalid="ignore"):
        valid_patches = ~np.isnan(patches)
        below = (patches < building[:, None]) & valid_patches
        count = valid_patches.sum(axis=1)
        rank = np.where(count > 0, below.sum(axis=1) / np.maximum(count, 1), np.nan)

        own_normal = building[normal_index]
        own = np.array(
            [
                (
                    np.mean(own_normal[normal_index != index] < value)
                    if len(own_normal) > 1
                    else np.nan
                )
                for index, value in enumerate(building)
            ]
        )

        patch_max = leave_one_out_max(patches, normal_index)
        patch_above = (patches > patch_max) & valid_patches
        area_wide = patch_above.sum(axis=1) > config.AREA_WIDE_SHARE * np.maximum(count, 1)
        building_max = leave_one_out_max(building[:, None], normal_index)[:, 0]
        above_all = building > building_max

    # The area-wide clause judges a pass by the building's own history;
    # only for the same-pass rank and AREA_WIDE = "own_history".
    same_pass = config.REFERENCE == "same_pass"
    if same_pass:
        level = rank
    else:
        level = centred_level(building, patches, evidence.groups, normal, scored)
    changed_at, clean_at, lasting_at = thresholds(config.REFERENCE)
    clause = area_wide & same_pass & (config.AREA_WIDE == "own_history")
    guarded = area_wide & same_pass & (config.AREA_WIDE == "guarded") & scored

    state = []
    for index in range(len(building)):
        if not scored[index] or np.isnan(level[index]):
            state.append("thin")
        elif level[index] >= changed_at or (clause[index] and above_all[index]):
            state.append("changed")
        elif guarded[index]:
            state.append("unclear")
        elif (not clause[index] and level[index] < clean_at) or (
            clause[index] and own[index] < config.RANK_CLEAN
        ):
            state.append("clean")
        else:
            state.append("unclear")

    guarded = guarded & np.array([entry != "changed" for entry in state], dtype=bool)
    lasting, unconfirmed = confirm(
        evidence.times, state, level, clause, above_all, scored, lasting_at
    )
    return Calls(
        scored,
        rank,
        own,
        area_wide,
        above_all,
        state,
        lasting,
        unconfirmed,
        level=level,
        guarded=guarded,
        reference=config.REFERENCE,
    )


def confirm(times, state, rank, area_wide, above_all, scored, lasting_at=None):
    """
    A changed pass lasts when one of the next two passes agrees.

    rank is the level the thresholds apply to; area_wide marks the
    passes the area-wide clause may confirm. Only passes at least
    CONFIRM_MIN_GAP_DAYS after the changed pass count as the next two,
    less GAP_SLACK: passes of neighbouring tracks lie whole days apart
    give or take minutes, and that must not decide whether one counts.
    lasting_at defaults to RANK_LASTING.
    """
    lasting_at = config.RANK_LASTING if lasting_at is None else lasting_at
    order = sorted(range(len(times)), key=lambda index: times[index])
    ordered = [index for index in order if scored[index] and not np.isnan(rank[index])]
    lasting = np.zeros(len(state), dtype=bool)
    unconfirmed = np.zeros(len(state), dtype=bool)
    gap = timedelta(days=config.CONFIRM_MIN_GAP_DAYS)
    if gap:
        gap -= GAP_SLACK

    for position, index in enumerate(ordered):
        if state[index] != "changed":
            continue
        after_gap = [i for i in ordered[position + 1 :] if times[i] - times[index] >= gap]
        following = after_gap[: config.LASTING_WITHIN_PASSES]
        agrees = [
            rank[later] >= lasting_at or (area_wide[later] and above_all[later])
            for later in following
        ]
        if any(agrees):
            lasting[index] = True
        elif len(following) < config.LASTING_WITHIN_PASSES:
            unconfirmed[index] = True

    return lasting, unconfirmed


def call_tracks(evidence, calls):
    """Per relative orbit: does it see the change, and when."""
    tracks = []
    times = np.array(evidence.times, dtype=object)
    for rel_orbit in sorted(set(evidence.tracks)):
        members = [i for i, track in enumerate(evidence.tracks) if track == rel_orbit]
        members.sort(key=lambda i: evidence.times[i])
        scored = [i for i in members if calls.scored[i]]
        changed = [i for i in scored if evidence.test[i] and calls.lasting[i]]
        call = TrackCall(rel_orbit=rel_orbit, passes=len(members), sees_change=bool(changed))
        if changed:
            first = changed[0]
            call.first_changed = times[first]
            clean = [
                i
                for i in scored
                if evidence.test[i] and calls.state[i] == "clean" and times[i] < times[first]
            ]
            before = [i for i in scored if evidence.normal[i] and times[i] < times[first]]
            if clean:
                call.last_clean = times[clean[-1]]
            elif before:
                call.last_clean = times[before[-1]]
        tracks.append(call)

    return tracks


def overlaps(bracket, window):
    return bracket[0] < window[1] and bracket[1] > window[0]


def changed_before(evidence, calls):
    """Two consecutive normal passes ranked at or above RANK_CHANGED."""
    order = sorted(
        (i for i in range(len(evidence.times)) if evidence.normal[i] and calls.scored[i]),
        key=lambda i: evidence.times[i],
    )
    level = calls.rank if calls.level is None else calls.level
    high = [level[i] >= config.RANK_CHANGED for i in order]
    return any(a and b for a, b in zip(high, high[1:], strict=False))


def decide(
    evidence, claimed_date, area_m2, building_cells, patch_count, shift_rank=0.0, zone=None
):
    """The verdict, its reasons and brackets."""
    calls = call_passes(evidence)
    tracks = call_tracks(evidence, calls)
    window = claimed_window(claimed_date, zone=zone)
    seeing = [track for track in tracks if track.sees_change and track.last_clean is not None]

    same_track = None
    if seeing:
        best = min(seeing, key=lambda track: track.hours)
        same_track = [best.last_clean, best.first_changed, best.rel_orbit]

    all_track = None
    disagree = False
    if seeing:
        start = max(track.last_clean for track in seeing)
        end = min(track.first_changed for track in seeing)
        if start < end:
            all_track = [start, end]
        else:
            disagree = len(seeing) > 1

    reasons = []
    warnings = []
    if building_cells < config.MIN_BUILDING_CELLS or area_m2 < config.MIN_FOOTPRINT_M2:
        reasons.append("too_small")
    if patch_count < config.MIN_PATCHES:
        reasons.append("too_few_patches")
    if changed_before(evidence, calls) or (
        config.NORMAL_SHIFT_CHECK and shift_rank >= config.RANK_CHANGED
    ):
        reasons.append("change_before")
    if disagree:
        warnings.append("the tracks disagree on when the change happened")

    # Under the centred history a pass of a group without normal passes
    # has no level and is not judged: it does not count as a pass after.
    judged = calls.scored
    if calls.reference != "same_pass":
        judged = calls.scored & ~np.isnan(calls.level)
    after = [
        evidence.tracks[i]
        for i in range(len(evidence.times))
        if judged[i] and evidence.times[i] > window[1] - timedelta(hours=48)
    ]
    enough_after = (
        len(after) >= config.NOT_DETECTABLE_PASSES
        and len(set(after)) >= config.NOT_DETECTABLE_TRACKS
    )
    guarded_test = calls.guarded is not None and any(
        calls.guarded[i] and evidence.test[i] for i in range(len(evidence.times))
    )

    if reasons:
        verdict = "inconclusive"
    elif any(track.sees_change for track in tracks) and not seeing:
        verdict = "inconclusive"
        reasons.append("no_clean_pass")
    elif seeing:
        candidates = [[t.last_clean, t.first_changed] for t in seeing]
        if all_track is not None:
            candidates.append(all_track)
        hit = any(overlaps(bracket, window) for bracket in candidates)
        verdict = "supported" if hit else "date_differs"
    elif enough_after and not calls.unconfirmed.any() and not guarded_test:
        verdict = "not_detectable"
    else:
        verdict = "inconclusive"
        if calls.unconfirmed.any():
            reasons.append("unconfirmed")
        if not calls.scored.any():
            reasons.append("thin_normal")
        if not enough_after:
            reasons.append("too_few_passes")
    notes = []
    if guarded_test:
        (reasons if verdict == "inconclusive" else notes).append("area_wide")

    return Decision(
        verdict=verdict,
        reasons=reasons,
        warnings=warnings,
        tracks=tracks,
        same_track=same_track,
        all_track=all_track,
        tracks_disagree=disagree,
        claimed=window,
        calls=calls,
        notes=notes,
    )
