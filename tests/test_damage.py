"""
Damage probability, changed area and the 10 m heat grid.
"""

from types import SimpleNamespace

import pytest
import numpy as np
from test_engine import EVENT, CLAIMED, run, simulate, building_mask

from orbitrust.scorers import classical
from orbitrust.certificate_pdf import Facts
from orbitrust.contracts import Damage, BatchRow
from orbitrust import cells, config, engine, store, texts, calibration


def prepared_for(stack, test, area=5000.0):
    return SimpleNamespace(
        stack=stack,
        test=test,
        mask=building_mask(),
        area=area,
        chip=cells.chip_around(36.27, 49.91),
    )


def damage_of(step_at, area=5000.0):
    stack, tracks, test = simulate(step_at=step_at)
    analysis = run(stack, tracks, test)
    return engine.damage(prepared_for(stack, test, area), analysis, analysis)


def test_probability_grows_with_the_level_and_brackets_itself():
    found = [calibration.probability("departure_cnn", level) for level in [0.5, 0.9, 0.99, 1]]
    assert [entry[0] for entry in found] == sorted(entry[0] for entry in found)
    assert all(low <= p <= high for p, low, high in found)
    assert calibration.probability("no_such_model", 0.9) is None
    assert calibration.probability("departure_cnn", None) is None


def test_prior_shifts_the_odds_exactly():
    low = calibration.probability("departure_cnn", 0.95, prior=0.1)[0]
    high = calibration.probability("departure_cnn", 0.95, prior=0.5)[0]
    shift = calibration.logit(high) - calibration.logit(low)
    assert shift == pytest.approx(calibration.logit(0.5) - calibration.logit(0.1), abs=1e-3)


def test_a_step_gives_a_high_probability_and_changed_area(monkeypatch):
    monkeypatch.setattr(config, "DAMAGE_MODEL", "departure")
    stepped = damage_of(EVENT)
    plain = damage_of(None)
    assert stepped.probability > 0.9 > plain.probability
    assert stepped.changed_share > 0.5 > plain.changed_share
    assert stepped.building_cells == building_mask().sum()
    assert stepped.pass_utc > EVENT


def test_small_building_gets_no_probability_but_a_changed_area(monkeypatch):
    monkeypatch.setattr(config, "DAMAGE_MODEL", "departure")
    found = damage_of(EVENT, area=600.0)
    assert found.probability is None
    assert "1,000 m²" in found.note
    assert found.changed_share is not None


def test_without_the_model_only_the_changed_area():
    stack, tracks, test = simulate(step_at=EVENT)
    analysis = run(stack, tracks, test)
    found = engine.damage(prepared_for(stack, test), analysis, None)
    assert found.probability is None and found.level is None
    assert "cannot run" in found.note
    assert found.changed_share > 0.5


def test_batch_row_leaves_out_unset_numbers():
    row = {"claim_id": "a", "claimed_date": CLAIMED, "needs_review": False}
    row |= {"lat": 0, "lon": 0}
    dumped = BatchRow(**row).model_dump()
    assert "probability" not in dumped and "changed_share" not in dumped
    assert BatchRow(**row, probability=0.9).model_dump()["probability"] == 0.9


def test_heat_grid_at_10_m_has_three_times_the_rows():
    stack, _, test = simulate(step_at=EVENT)
    prepared = prepared_for(stack, test)
    passes = [SimpleNamespace(time_utc=time, rel_orbit=43, state="clean") for time in stack.times]
    result = SimpleNamespace(claim_id="c-1", passes=passes, damage=None)
    analysis = SimpleNamespace(departure=classical.Departure().maps(stack))
    coarse = store.cell_grid(result, prepared, analysis)
    fine = store.cell_grid(result, prepared, analysis, 10)
    side = store.fine_side(prepared.mask)

    assert coarse["cell_m"] == 30 and coarse["window"]["rows"] == store.CELL_WINDOW
    assert fine["cell_m"] == 10 and fine["window"]["rows"] == 3 * side
    assert len(fine["passes"][0]["values"]) == 3 * side
    assert np.sum(fine["mask"]) == 9 * np.sum(coarse["mask"])
    assert store.grid_name(10) == "cells-10m.json" and store.grid_name(30) == "cells.json"


def test_certificate_rows_say_what_the_numbers_mean():
    damage = Damage(
        probability=0.91,
        probability_low=0.84,
        probability_high=0.95,
        prior=0.5,
        model="departure_cnn",
        changed_share=0.64,
        changed_cells=9,
        building_cells=14,
        threshold=3.0,
        cell_m=30,
    )
    rows = dict(texts.damage_rows(damage))
    assert rows["Damage probability"].startswith("91 % (84 % to 95 %)")
    assert "as likely real as not" in rows["Damage probability"]
    assert rows["Changed area"] == "64 % of 14 radar cells of 30 m"
    missing = Damage(prior=0.5, model="departure_cnn", threshold=3.0, cell_m=30, note="x")
    assert dict(texts.damage_rows(missing))["Damage probability"] == "not computed: x"

    building = SimpleNamespace(id="way/1", centroid=None, area_m2=5000.0, cells=14)
    result = SimpleNamespace(label="", building=building, damage=damage, reasons=[])
    labels = [label for label, _ in Facts.building_rows(SimpleNamespace(result=result, lang="en"))]
    assert labels[-1] == "Damage probability" and "Changed area" not in labels
