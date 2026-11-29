"""
Methods per claim: the list of scorers with availability, and a claim's
optional scorer field reaching the engine.
"""

import time

import pytest
from fastapi.testclient import TestClient

from orbitrust import engine, scoring, store
from orbitrust.service import estimate, methods
from orbitrust.service.app import create_app

CLAIM = {
    "claim_id": "m-0001",
    "pin": {"lat": 50.0281, "lon": 36.3346},
    "claimed_date": "2024-05-25",
}


class Broken:
    """A scorer whose dependency is missing on this machine."""

    name = "broken_for_test"

    def __init__(self):
        raise ImportError("broken_for_test needs a module that is not installed")


@pytest.fixture
def broken():
    import orbitrust.scorers  # noqa: F401

    scoring.SCORERS[Broken.name] = Broken
    methods.built.pop(Broken.name, None)
    yield Broken.name
    scoring.SCORERS.pop(Broken.name)
    methods.built.pop(Broken.name, None)


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_RESULTS", str(tmp_path))
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("ORBITRUST_SCORER", "departure")
    return TestClient(create_app(mock=False))


def test_listing_names_every_scorer_default_first(service, broken):
    listing = service.get("/api/scorers").json()
    names = [item["name"] for item in listing["scorers"]]

    assert listing["default"] == "departure"
    assert names[0] == "departure"
    assert sorted(names) == sorted(scoring.SCORERS)
    entry = next(item for item in listing["scorers"] if item["name"] == broken)
    assert entry["available"] is False
    assert "not installed" in entry["reason"]
    departure = listing["scorers"][0]
    assert departure["available"] is True and departure["kind"] == "classical"
    assert departure["label"] and departure["description"]


def test_claim_with_unknown_method_gives_422(service):
    reply = service.post("/api/claims", json=CLAIM | {"scorer": "no_such_method"})
    assert reply.status_code == 422
    assert "unknown method" in reply.json()["detail"]


def test_claim_with_unavailable_method_gives_503(service, broken):
    reply = service.post("/api/claims", json=CLAIM | {"scorer": broken})
    assert reply.status_code == 503
    assert "cannot run on this service" in reply.json()["detail"]
    batch = {"claims": [CLAIM | {"scorer": broken}]}
    assert service.post("/api/batches", json=batch).status_code == 503


def test_claim_method_reaches_engine(service, monkeypatch):
    seen = []

    def fake_run(claim, scorer_name=None, progress=None, chip=None):
        seen.append(scorer_name)
        raise RuntimeError("stop after the engine call")

    monkeypatch.setattr(engine, "run", fake_run)
    monkeypatch.setattr(store, "save", lambda *args, **kwargs: None)
    monkeypatch.setattr("orbitrust.service.backend.place_for", lambda claim: {})
    monkeypatch.setattr(estimate, "check", lambda place, claim: None)

    jobs = [
        service.post("/api/claims", json=CLAIM | {"claim_id": "m-a", "scorer": "logratio"}),
        service.post("/api/claims", json=CLAIM | {"claim_id": "m-b"}),
    ]
    for job in jobs:
        assert job.status_code == 202
        for _ in range(100):
            state = service.get(f"/api/jobs/{job.json()['job_id']}").json()["state"]
            if state == "failed":
                break
            time.sleep(0.02)
    assert sorted(seen, key=str) == sorted(["logratio", None], key=str)


def test_mock_has_no_method_list():
    mock = TestClient(create_app(mock=True))
    assert mock.get("/api/scorers").status_code == 501
    assert mock.post("/api/claims", json=CLAIM | {"scorer": "logratio"}).status_code == 202
