"""
The reference-step options of config.py on the simulated stacks of
test_engine.py: REFERENCE, AREA_WIDE, CONFIRM_MIN_GAP_DAYS and
PATCH_DRAWS. Each is off by default; the tests switch one on.

Scenarios (all after the claimed event, both polarisations):
- step: the building alone drops 3 dB (test_engine.simulate);
- chip shift: every pixel of the chip drops 1 dB or rises 2 dB, the
  building included, so nothing about the building itself changed;
- town: the building drops 3 dB together with 20 % of the town;
- transient: the building drops 3 dB on the two passes within 30 hours
  of the event (two tracks one day apart), then recovers.
"""

import dataclasses
from datetime import timedelta

import numpy as np
import pytest

import test_engine
from test_engine import EVENT, SIDE, building_mask, run, simulate
from orbitrust import cells, config, engine, scoring, verdict


def damage_blocks(stack, share, seed=3):
    """The same -3 dB step on random 5 by 8 cell blocks of the town."""
    rng = np.random.default_rng(seed)
    blocks = np.zeros((SIDE // 3, SIDE // 3), dtype=bool)
    while blocks[:, :70].mean() < share:
        row, col = int(rng.integers(0, 95)), int(rng.integers(0, 62))
        if not (abs(row - 46) < 15 and abs(col - 46) < 15):
            blocks[row : row + 5, col : col + 8] = True
    pixels = cells.cells_to_pixels(blocks)
    for index, moment in enumerate(stack.times):
        if moment > EVENT:
            stack.vv[index][pixels] *= 10**-0.3
            stack.vh[index][pixels] *= 10**-0.3
    return stack


def shift_chip(stack, db):
    """Every pixel of every pass after the event, by db."""
    for index, moment in enumerate(stack.times):
        if moment > EVENT:
            stack.vv[index] *= 10 ** (db / 10)
            stack.vh[index] *= 10 ** (db / 10)
    return stack


def chip_shift(db, seed=1):
    stack, tracks, test = simulate(step_at=None, seed=seed)
    return shift_chip(stack, db), tracks, test


def town(seed=1):
    stack, tracks, test = simulate(step_at=EVENT, seed=seed)
    return damage_blocks(stack, 0.20), tracks, test


@pytest.fixture
def centred(monkeypatch):
    monkeypatch.setattr(config, "REFERENCE", "centred_history")


@pytest.fixture
def guarded(monkeypatch):
    monkeypatch.setattr(config, "AREA_WIDE", "guarded")


def found(decision):
    return decision.verdict in ("supported", "date_differs")


# REFERENCE = "centred_history"


def test_centred_level_by_hand():
    # Pass medians 1, 2, 2 and 3: centred patches [-1, 0, 1],
    # [-1, 0, 1], [0, 0, 2]; centred building 0, 1, 3, 0.
    building = np.array([1.0, 3.0, 5.0, 3.0])
    patches = np.array([[0, 1, 2], [1, 2, 3], [2, 2, 4], [3, 3, 3]], dtype=float)
    groups = ["a", "a", "a", "b"]
    normal = np.array([True, True, False, False])
    level = verdict.centred_level(building, patches, groups, normal, ~np.isnan(building))
    # Normal passes leave their own patches out: 1 and 2 of 3 below.
    assert level[0] == pytest.approx(1 / 3)
    assert level[1] == pytest.approx(2 / 3)
    # The test pass against both normal passes: 6 of 6 below.
    assert level[2] == 1.0
    # Group b has no normal pass.
    assert np.isnan(level[3])


def test_centred_step_is_supported(centred):
    decision = run(*simulate(step_at=EVENT)).decision
    assert decision.verdict == "supported", decision.reasons
    assert decision.calls.reference == "centred_history"


def test_centred_no_change_is_not_found(centred):
    decision = run(*simulate(step_at=None)).decision
    assert decision.verdict == "not_detectable", decision.reasons


@pytest.mark.parametrize("db", [-1.0, 2.0])
def test_chip_shift_is_found_only_through_the_area_wide_clause(monkeypatch, db):
    # departure scores each pass on its own (no persistence), as the
    # review's finding on the area-wide clause used.
    stack, tracks, test = chip_shift(db)
    today = run(stack, tracks, test).decision
    calls = today.calls
    assert today.verdict == "supported", today.reasons
    lasting = np.flatnonzero(calls.lasting)
    assert len(lasting) and calls.area_wide[lasting].all()
    assert (calls.rank[lasting] < config.RANK_CHANGED).all()

    monkeypatch.setattr(config, "REFERENCE", "centred_history")
    option = run(stack, tracks, test).decision
    assert not found(option), option.reasons


class MeanDb(scoring.Scorer):
    """Minus the building's mean VV in dB: needs no normal period."""

    name = "mean_db"

    def score(self, stack, masks):
        vv = 10 * np.log10(stack.vv)
        return np.stack([-np.nanmean(vv[:, mask], axis=1) for mask in masks], axis=1)


def without_normals(stack, tracks, test, rel_orbits):
    """Move these tracks' test passes to a group without normals."""
    groups = [
        f"S1C-{track}" if is_test and track in rel_orbits else group
        for group, track, is_test in zip(stack.groups, tracks, test, strict=True)
    ]
    return dataclasses.replace(stack, groups=groups), tracks, test


def run_with(scorer, stack, tracks, test):
    return engine.analyse(
        stack, tracks, test, building_mask(), 7, scorer, test_engine.CLAIMED, 5000.0
    )


def test_centred_step_seen_by_one_group_matches_the_same_pass_rank(monkeypatch):
    claim = without_normals(*simulate(step_at=EVENT), {116})
    today = run_with(MeanDb(), *claim).decision
    monkeypatch.setattr(config, "REFERENCE", "centred_history")
    option = run_with(MeanDb(), *claim).decision
    assert today.verdict == "supported", today.reasons
    assert option.verdict == today.verdict, option.reasons


def test_centred_groups_without_normals_are_not_passes_after(monkeypatch):
    # Every test pass lies in a group without normal passes: the centred
    # history cannot judge them, so it must not say "not detectable".
    claim = without_normals(*simulate(step_at=EVENT), {43, 116})
    monkeypatch.setattr(config, "REFERENCE", "centred_history")
    decision = run_with(MeanDb(), *claim).decision
    assert decision.verdict == "inconclusive"
    assert "too_few_passes" in decision.reasons


def test_unknown_reference_is_refused(monkeypatch):
    monkeypatch.setattr(config, "REFERENCE", "history")
    with pytest.raises(ValueError):
        run(*simulate(step_at=None))


# AREA_WIDE = "guarded"


@pytest.mark.parametrize("db", [-1.0, 2.0])
def test_guarded_chip_shift_is_not_supported_and_says_why(guarded, db):
    decision = run(*chip_shift(db)).decision
    assert decision.verdict == "inconclusive"
    assert "area_wide" in decision.reasons
    assert "area-wide change" in engine.wording(decision).lower()
    guarded_states = {decision.calls.state[i] for i in np.flatnonzero(decision.calls.guarded)}
    assert guarded_states == {"unclear"}


def test_guarded_step_alone_is_unaffected(guarded):
    decision = run(*simulate(step_at=EVENT)).decision
    assert decision.verdict == "supported", decision.reasons
    assert "area_wide" not in decision.reasons


def test_centred_history_judges_area_wide_passes_like_any_other(centred, guarded):
    decision = run(*chip_shift(-1.0)).decision
    assert decision.calls.area_wide.any()
    assert not decision.calls.guarded.any()
    assert "area_wide" not in decision.reasons
    assert decision.verdict == "not_detectable", decision.reasons


# Town damage: centred history against the same-pass rank alone


def test_town_damage_is_found_by_centred_history_not_by_the_rank(monkeypatch):
    stack, tracks, test = town()
    today = run(stack, tracks, test).decision
    calls = today.calls
    lasting = [i for i in range(len(calls.state)) if calls.lasting[i]]
    # Today it is found, but only through the area-wide clause.
    assert today.verdict == "supported"
    assert lasting and all(calls.rank[i] < config.RANK_CHANGED for i in lasting)

    monkeypatch.setattr(config, "AREA_WIDE", "guarded")
    rank_only = run(stack, tracks, test).decision
    assert not found(rank_only), rank_only.reasons

    monkeypatch.setattr(config, "REFERENCE", "centred_history")
    option = run(stack, tracks, test).decision
    assert option.verdict == "supported", option.reasons


def test_town_damage_over_seeds(monkeypatch):
    monkeypatch.setattr(config, "AREA_WIDE", "guarded")
    rank_only = [found(run(*town(seed)).decision) for seed in (1, 2, 3)]
    monkeypatch.setattr(config, "REFERENCE", "centred_history")
    option = [found(run(*town(seed)).decision) for seed in (1, 2, 3)]
    assert all(option)
    assert not all(rank_only)


# CONFIRM_MIN_GAP_DAYS


@pytest.fixture
def one_day_apart(monkeypatch):
    """Two tracks whose passes lie one day apart (then eleven)."""
    monkeypatch.setattr(test_engine, "TRACKS", [[43, 0], [116, 1]])


def transient(hours=30, seed=1):
    stack, tracks, test = simulate(step_at=None, seed=seed)
    pixels = cells.cells_to_pixels(building_mask())
    hit = []
    for index, moment in enumerate(stack.times):
        if EVENT < moment <= EVENT + timedelta(hours=hours):
            stack.vv[index][pixels] *= 10**-0.3
            stack.vh[index][pixels] *= 10**-0.3
            hit.append(tracks[index])
    return (stack, tracks, test), hit


def test_one_day_disturbance_lasts_only_without_a_gap(monkeypatch, one_day_apart):
    claim, hit = transient()
    assert sorted(hit) == [43, 116]

    today = run(*claim).decision
    assert today.verdict == "supported", today.reasons

    monkeypatch.setattr(config, "CONFIRM_MIN_GAP_DAYS", 5)
    option = run(*claim).decision
    assert not option.calls.lasting.any()
    assert not found(option), option.reasons


def test_real_step_still_lasts_with_a_gap(monkeypatch, one_day_apart):
    monkeypatch.setattr(config, "CONFIRM_MIN_GAP_DAYS", 5)
    decision = run(*simulate(step_at=EVENT)).decision
    assert decision.verdict == "supported", decision.reasons


def confirm_by_hand():
    """A changed pass confirmed 24 h later, then two clean passes."""
    times = [EVENT + timedelta(hours=h) for h in (0, 12, 24, 400, 420)]
    state = ["changed", "clean", "changed", "clean", "clean"]
    rank = np.array([1.0, 0.5, 1.0, 0.5, 0.5])
    off = np.zeros(5, dtype=bool)
    return verdict.confirm(times, state, rank, off, off, np.ones(5, dtype=bool))


def test_without_a_gap_the_pass_a_day_later_confirms():
    lasting, unconfirmed = confirm_by_hand()
    assert list(lasting) == [True, False, False, False, False]
    assert not unconfirmed.any()


def test_with_a_gap_only_passes_five_days_later_count(monkeypatch):
    monkeypatch.setattr(config, "CONFIRM_MIN_GAP_DAYS", 5)
    lasting, unconfirmed = confirm_by_hand()
    assert not lasting.any()
    assert not unconfirmed.any()


# PATCH_DRAWS


@pytest.fixture
def three_draws(monkeypatch):
    monkeypatch.setattr(config, "PATCH_DRAWS", 3)


def test_one_draw_reports_no_stability():
    analysis = run(*simulate(step_at=EVENT))
    assert analysis.stability is None


def test_clear_step_agrees_across_draws(three_draws):
    analysis = run(*simulate(step_at=EVENT))
    assert analysis.stability == {
        "draws": 3,
        "agree": True,
        "verdicts": ["supported", "supported", "supported"],
    }
    assert "patch_draw" not in analysis.decision.reasons
    assert len(analysis.patch_masks) == config.PATCHES


def test_marginal_case_depends_on_the_draw(three_draws):
    # A -0.4 dB step: found under two of the three patch sets (seed
    # found by trying simulator seeds 1 to 8 at -0.4 dB).
    stack, tracks, test = simulate(step_at=EVENT, step_db=-0.4, seed=2)
    analysis = run(stack, tracks, test)
    stability = analysis.stability
    assert stability["agree"] is False
    assert stability["verdicts"][0] == analysis.decision.verdict
    assert len(set(stability["verdicts"])) > 1
    assert "patch_draw" in analysis.decision.notes
    assert "patch_draw" not in analysis.decision.reasons


def test_first_draw_is_todays_decision(three_draws, monkeypatch):
    claim = simulate(step_at=EVENT, step_db=-0.4, seed=2)
    option = run(*claim)
    monkeypatch.setattr(config, "PATCH_DRAWS", 1)
    today = run(*claim)
    assert option.decision.verdict == today.decision.verdict
    assert np.array_equal(option.patch_masks, today.patch_masks)
    assert np.array_equal(option.patches, today.patches, equal_nan=True)


def test_draw_seeds_follow_the_claim_seed():
    assert engine.draw_seeds(7, 3) == [7, 8, 9]
    assert engine.draw_seeds(2**64 - 1, 2) == [2**64 - 1, 0]


# Centred thresholds (CENTRED_RANK_*)


def centred_evidence(test_values):
    """
    Ten normal passes and the given test passes, one group, 100
    patches 0..99 on every pass (centred: -49.5..49.5). A building at
    centred value 49 ranks 0.99 against the pool, at 50 it ranks 1.0.
    """
    normal_values = [0.0] * 10
    values = normal_values + list(test_values)
    count = len(values)
    times = [EVENT + timedelta(days=12 * (i - 10)) for i in range(count)]
    return verdict.Evidence(
        times=times,
        tracks=[43] * count,
        groups=["S1A-43"] * count,
        normal=[i < 10 for i in range(count)],
        test=[i >= 10 for i in range(count)],
        building=np.array(values) + 49.5,
        patches=np.tile(np.arange(100.0), (count, 1)),
    )


def test_centred_thresholds_default_to_the_rank_thresholds(centred):
    calls = verdict.call_passes(centred_evidence([49.0, 49.0, 0.0]))
    assert calls.level[10] == pytest.approx(0.99)
    assert calls.state[10:] == ["changed", "changed", "clean"]
    assert list(calls.lasting[10:]) == [True, False, False]


def test_centred_thresholds_apply_to_states_and_confirmation(centred, monkeypatch):
    monkeypatch.setattr(config, "CENTRED_RANK_CHANGED", 0.9986)
    monkeypatch.setattr(config, "CENTRED_RANK_LASTING", 0.993)
    calls = verdict.call_passes(centred_evidence([49.0, 50.0, 49.0, 0.0]))
    # 0.99 is no longer changed; 1.0 is, and 0.99 after it does not
    # confirm at 0.993.
    assert calls.state[10:] == ["unclear", "changed", "unclear", "clean"]
    assert not calls.lasting.any()


def test_centred_thresholds_leave_the_change_before_rule_alone(centred, monkeypatch):
    # Two consecutive normal passes at 0.99 (leave-one-out): a change
    # before the test period at RANK_CHANGED, whatever the centred one.
    evidence = centred_evidence([0.0, 0.0])
    building = evidence.building.copy()
    building[[8, 9]] = 49.0 + 49.5
    evidence = dataclasses.replace(evidence, building=building)
    monkeypatch.setattr(config, "CENTRED_RANK_CHANGED", 0.9986)
    calls = verdict.call_passes(evidence)
    assert calls.level[8] == pytest.approx(0.99)
    assert verdict.changed_before(evidence, calls)


def test_recommended_set_still_finds_a_step(monkeypatch):
    monkeypatch.setattr(config, "REFERENCE", "centred_history")
    monkeypatch.setattr(config, "CENTRED_RANK_CHANGED", 0.9986)
    monkeypatch.setattr(config, "CENTRED_RANK_LASTING", 0.993)
    monkeypatch.setattr(config, "CONFIRM_MIN_GAP_DAYS", 5)
    assert run(*simulate(step_at=EVENT)).decision.verdict == "supported"
    assert run(*simulate(step_at=None)).decision.verdict == "not_detectable"


# Notes on a decided verdict


def test_guarded_area_wide_on_a_decided_verdict_is_a_note(monkeypatch):
    # Seed 2: the building's rank still finds the step on some passes
    # while others are area-wide.
    monkeypatch.setattr(config, "AREA_WIDE", "guarded")
    decision = run(*town(seed=2)).decision
    assert decision.verdict == "supported"
    assert decision.reasons == []
    assert decision.notes == ["area_wide"]


def test_notes_reach_certificate_csv_manifest_and_backtest():
    import json
    from pathlib import Path

    from orbitrust import certificate, record
    from orbitrust.contracts import Batch, BatchRow, Result
    from orbitrust.service.common import batch_csv

    example = Path(__file__).resolve().parents[1] / "contracts" / "examples" / "result.json"
    result = Result.model_validate(json.loads(example.read_text(encoding="utf-8")))
    noted = result.model_copy(update={"notes": ["patch_draw"]})

    page = certificate.render(noted)
    assert "Notes: " + verdict.NOTE_TEXT["patch_draw"] in page
    assert "Notes:" not in certificate.render(result)
    assert record.manifest_for(noted, {}, {})["notes"] == ["patch_draw"]
    assert "notes" not in record.manifest_for(result, {}, {})

    rows = [
        BatchRow(claim_id="a", claimed_date="2024-05-25", needs_review=False, lat=0, lon=0),
        BatchRow(
            claim_id="b",
            claimed_date="2024-05-25",
            needs_review=False,
            lat=0,
            lon=0,
            notes=["area_wide"],
        ),
    ]
    batch = Batch.model_construct(rows=rows)
    lines = batch_csv(batch).splitlines()
    assert lines[0].endswith(",notes")
    assert lines[2].endswith(",area_wide")

    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backtest"))
    import run as backtest_run

    true = {
        "verdict": "supported",
        "reasons": [],
        "notes": ["patch_draw"],
        "contains_event": True,
        "all_track_h": 12.0,
        "same_track_h": 12.0,
        "first_after": {},
        "max_rank_before": 0.5,
    }
    case = {
        "name": "case",
        "scorers": {
            "departure": {
                "true_date": true,
                "early_date": {"verdict": "not_detectable"},
                "patches_as_claims": {},
            }
        },
    }
    table = "\n".join(backtest_run.report_lines([case], ["departure"]))
    assert "| case | supported [notes: patch_draw] |" in table


def test_certificate_names_the_reference_and_its_level():
    import json
    from pathlib import Path

    from orbitrust import certificate
    from orbitrust.contracts import Result

    example = Path(__file__).resolve().parents[1] / "contracts" / "examples" / "result.json"
    result = Result.model_validate(json.loads(example.read_text(encoding="utf-8")))
    page = certificate.render(result)
    assert "Reference:" not in page and "<th>level</th>" not in page

    method = result.method.model_copy(update={"reference": "centred_history"})
    passes = [item.model_copy(update={"level": 0.9991}) for item in result.passes]
    centred = result.model_copy(update={"method": method, "passes": passes})
    page = certificate.render(centred)
    assert "Reference: each pass judged by the building" in page
    assert "<th>rank</th><th>level</th>" in page
    assert "<td>0.9991</td>" in page


@pytest.mark.parametrize("draws", [0, -1, 1.5, True])
def test_patch_draws_must_be_at_least_one(monkeypatch, draws):
    monkeypatch.setattr(config, "PATCH_DRAWS", draws)
    with pytest.raises(ValueError, match="PATCH_DRAWS"):
        run(*simulate(step_at=None))


@pytest.mark.parametrize("gap", [-1, "5", None])
def test_confirm_gap_must_be_a_number_of_at_least_zero(monkeypatch, gap):
    monkeypatch.setattr(config, "CONFIRM_MIN_GAP_DAYS", gap)
    with pytest.raises(ValueError, match="CONFIRM_MIN_GAP_DAYS"):
        run(*simulate(step_at=None))


@pytest.mark.parametrize(
    ["later", "counts"],
    [[timedelta(days=5, minutes=-8), True], [timedelta(days=4, hours=22), False]],
)
def test_gap_allows_minutes_of_orbit_jitter(monkeypatch, later, counts):
    # A pass five days minus 8 minutes later counts at a 5-day gap (one
    # hour of slack); one two hours short does not.
    monkeypatch.setattr(config, "CONFIRM_MIN_GAP_DAYS", 5)
    times = [EVENT, EVENT + later, EVENT + timedelta(days=12)]
    state = ["changed", "changed", "clean"]
    rank = np.array([1.0, 1.0, 0.5])
    off = np.zeros(3, dtype=bool)
    lasting, _ = verdict.confirm(times, state, rank, off, off, np.ones(3, dtype=bool))
    assert lasting[0] == counts


def test_apply_options_takes_the_types_of_the_defaults(monkeypatch):
    for name in ["REFERENCE", "CENTRED_RANK_CHANGED", "CONFIRM_MIN_GAP_DAYS", "PATCH_DRAWS"]:
        monkeypatch.setattr(config, name, getattr(config, name))
    config.apply_options(
        "REFERENCE=centred_history, CENTRED_RANK_CHANGED=0.9986,"
        "CONFIRM_MIN_GAP_DAYS=5,PATCH_DRAWS=3"
    )
    assert config.REFERENCE == "centred_history"
    assert config.CENTRED_RANK_CHANGED == 0.9986
    assert config.CONFIRM_MIN_GAP_DAYS == 5 and isinstance(config.CONFIRM_MIN_GAP_DAYS, int)
    assert config.PATCH_DRAWS == 3
    with pytest.raises(ValueError, match="unknown"):
        config.apply_options("NO_SUCH_OPTION=1")
