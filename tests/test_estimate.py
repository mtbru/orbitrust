"""
Before a check: what it would fetch and cost, the confirmation a place
that is not cached needs, and jobs that a restart left behind.

The catalogue is faked; the cache is a temporary folder.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from orbitrust import catalogue, cells, rasters
from orbitrust.service import backend, estimate
from orbitrust.service.app import create_app

LON, LAT = 36.3346, 50.0281
SQUARE = {
    "type": "Polygon",
    "coordinates": [
        [
            [LON - 0.0005, LAT - 0.0003],
            [LON + 0.0005, LAT - 0.0003],
            [LON + 0.0005, LAT + 0.0003],
            [LON - 0.0005, LAT + 0.0003],
            [LON - 0.0005, LAT - 0.0003],
        ]
    ],
}
PLACE = {"building_id": "way/1", "footprint": SQUARE}
CLAIM = {"claim_id": "e-0001", "footprint": SQUARE, "claimed_date": "2024-05-25"}


def passes(count):
    start = datetime(2024, 1, 1, 15, 21, tzinfo=timezone.utc)
    return [
        catalogue.Acquisition(
            platform="S1A",
            abs_orbit=100 + i,
            rel_orbit=43,
            direction="ascending",
            start=start + timedelta(days=12 * i),
            end=start + timedelta(days=12 * i, seconds=25),
        )
        for i in range(count)
    ]


def cache_pass(acquisition):
    lon, lat = estimate.engine.centre_of(SQUARE)
    for path in rasters.cache_paths(cells.chip_around(lon, lat), acquisition):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"products": []}))


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_RESULTS", str(tmp_path / "results"))
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("ORBITRUST_UNITS_BUDGET", "400")
    monkeypatch.setenv("ORBITRUST_UNITS_CHECK_LIMIT", "100")
    found = passes(3)
    monkeypatch.setattr(catalogue, "acquisitions", lambda *args, **kwargs: found)
    monkeypatch.setattr(estimate, "example_places", lambda near=None: [])
    monkeypatch.setattr(backend, "place_for", lambda claim: PLACE)
    monkeypatch.setattr(backend.footprints, "at", lambda lon, lat: PLACE)
    monkeypatch.setattr(backend.EngineBackend, "run_claim", lambda self, claim, job_id: None)
    client = TestClient(create_app(mock=False))
    client.found = found
    return client


def test_estimate_counts_what_is_missing(service):
    cache_pass(service.found[0])
    found = estimate.for_place(PLACE, datetime(2024, 5, 25).date())

    assert [found.passes_total, found.passes_to_fetch, found.pictures_to_fetch] == [3, 2, 2]
    assert found.units_estimated == round(2 * 0.92 + 2 * 1.4, 1)
    assert found.cached is False and found.needs_confirm is True and found.allowed is True
    assert found.units_left_month == 400


def test_uncached_claim_needs_confirm(service):
    reply = service.post("/api/claims", json=CLAIM)
    assert reply.status_code == 409
    body = reply.json()
    assert body["estimate"]["passes_to_fetch"] == 3 and body["estimate"]["needs_confirm"]

    confirmed = service.post("/api/claims", json=CLAIM | {"confirm": True})
    assert confirmed.status_code == 202


def test_cached_place_needs_no_confirm(service):
    for acquisition in service.found:
        cache_pass(acquisition)
    assert service.post("/api/claims", json=CLAIM).status_code == 202


def test_example_needs_confirm_only_when_not_cached(service, monkeypatch):
    item = {"key": "here", "building_id": "way/1"}
    monkeypatch.setattr(estimate, "example_places", lambda near=None: [[item, PLACE]])
    params = {"lat": LAT, "lon": LON, "date": "2024-05-25"}
    found = service.get("/api/estimate", params=params).json()
    assert found["example"] == "here" and found["needs_confirm"] is True
    assert service.post("/api/claims", json=CLAIM).status_code == 409

    for acquisition in service.found:
        cache_pass(acquisition)
    assert service.get("/api/estimate", params=params).json()["needs_confirm"] is False
    assert service.post("/api/claims", json=CLAIM).status_code == 202


def test_over_the_limit_is_refused_even_confirmed(service, monkeypatch):
    monkeypatch.setenv("ORBITRUST_UNITS_CHECK_LIMIT", "1")
    reply = service.post("/api/claims", json=CLAIM | {"confirm": True})
    assert reply.status_code == 409
    assert reply.json()["estimate"]["allowed"] is False
    assert "above the limit" in reply.json()["detail"]


def test_over_the_monthly_budget_is_refused(service, monkeypatch):
    monkeypatch.setenv("ORBITRUST_UNITS_BUDGET", "60")
    rasters.count_request(58.0)
    reply = service.post("/api/claims", json=CLAIM | {"confirm": True})
    assert reply.status_code == 409
    assert "left this month" in reply.json()["detail"]


def test_job_of_an_earlier_run_answers_failed(service, tmp_path):
    folder = tmp_path / "results" / "jobs"
    folder.mkdir(parents=True)
    lost = {
        "job_id": "job-lost",
        "claim_id": "c-1",
        "state": "running",
        "message": "looking up passes",
        "created_utc": "2026-11-28T19:55:00Z",
    }
    (folder / "job-lost.json").write_text(json.dumps(lost))

    job = service.get("/api/jobs/job-lost").json()
    assert job["state"] == "failed" and job["error"] == backend.LOST_JOB
    assert service.get("/api/jobs/job-none").status_code == 404

    accepted = service.post("/api/claims", json=CLAIM | {"confirm": True}).json()
    listed = [item["job_id"] for item in service.get("/api/jobs").json()["jobs"]]
    assert listed == [accepted["job_id"], "job-lost"]


def test_mock_answers_estimate_examples_and_jobs():
    mock = TestClient(create_app(mock=True))
    examples = mock.get("/api/examples").json()["examples"]
    assert examples[0]["key"] == "kharkiv_epicentr" and examples[0]["cached"] is True
    params = {"lat": LAT, "lon": LON, "date": "2024-05-25"}
    assert mock.get("/api/estimate", params=params).json()["cached"] is True
    mock.post("/api/claims", json=CLAIM)
    assert len(mock.get("/api/jobs").json()["jobs"]) == 1


def test_examples_far_away_are_not_looked_up(monkeypatch):
    asked = []
    monkeypatch.setattr(estimate, "outline_of", lambda item: asked.append(item["key"]))
    monkeypatch.setattr(estimate, "outlines", {})
    assert estimate.example_at(8.65, 49.87) is None
    assert asked == []
    estimate.example_at(36.2749, 49.9093)
    assert asked == ["kharkiv_gagarina352"]


def test_example_outline_failure_is_kept_briefly(monkeypatch):
    asked = []

    def failing(item):
        asked.append(item["key"])
        raise RuntimeError("no Overpass instance answered")

    monkeypatch.setattr(estimate, "outline_of", failing)
    monkeypatch.setattr(estimate, "outlines", {})
    assert estimate.outline_cached("kharkiv_gagarina352") is None
    assert estimate.outline_cached("kharkiv_gagarina352") is None
    assert asked == ["kharkiv_gagarina352"]
