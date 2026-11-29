"""
The mock service answers every endpoint; the engine says 501 for now.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from orbitrust.contracts import BatchRow
from orbitrust.service.app import create_app
from orbitrust.service.backend import EngineBackend

EXAMPLES = Path(__file__).resolve().parents[1] / "contracts" / "examples"
PNG_START = b"\x89PNG"
VERDICTS = ["supported", "date_differs", "not_detectable", "inconclusive"]


@pytest.fixture
def client():
    return TestClient(create_app(mock=True))


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def test_health_status_method(client):
    assert client.get("/api/health").json()["mock"] is True
    assert client.get("/api/status").json()["quota"]["requests_limit"] == 10000

    method = client.get("/api/method").json()
    assert {entry["verdict"] for entry in method["verdicts"]} == set(VERDICTS)
    assert "scorers" not in method


def test_map_helpers(client):
    hits = client.get("/api/geocode", params={"q": "Kharkiv"}).json()
    assert hits["query"] == "Kharkiv"

    footprint = client.get("/api/footprints", params={"lat": 49.909, "lon": 36.275})
    assert footprint.json()["area_m2"] > 0

    area = client.get("/api/buildings", params={"bbox": "36.27,49.90,36.28,49.91"})
    assert area.json()["bbox"] == [36.27, 49.90, 36.28, 49.91]
    assert client.get("/api/buildings", params={"bbox": "1,2,3"}).status_code == 422

    window = {"lat": 49.909, "lon": 36.275, "start": "2024-04-15", "end": "2024-06-15"}
    assert client.get("/api/coverage", params=window).json()["sentinel1"]
    reversed_window = window | {"start": "2024-06-15", "end": "2024-04-15"}
    assert client.get("/api/coverage", params=reversed_window).status_code == 422


def test_claim_flow(client):
    claim = example("claim") | {"claim_id": "test-0042"}
    job = client.post("/api/claims", json=claim)
    assert job.status_code == 202
    assert client.get(f"/api/jobs/{job.json()['job_id']}").json()["state"] == "done"

    result = client.get("/api/results/test-0042").json()
    assert result["claim_id"] == "test-0042"
    assert result["verdict"] in VERDICTS
    assert result["record"]["qr_url"].endswith("/qr.png")

    page = client.get("/api/results/test-0042/certificate", params={"lang": "uk"})
    assert "Copernicus" in page.text

    manifest = client.get("/api/results/test-0042/files/manifest.json")
    assert manifest.json()["record_id"] == result["record_id"]


def test_pictures(client):
    result = client.get("/api/results/demo-0001").json()
    for image in result["images"]:
        reply = client.get(image["url"])
        assert reply.status_code == 200
        assert reply.content.startswith(PNG_START)

    assert client.get("/api/results/demo-0001/images/nothing.png").status_code == 404
    assert client.get("/api/results/demo-0001/qr.png").content.startswith(PNG_START)


def test_context_and_records(client):
    context = client.get("/api/results/demo-0001/context").json()
    assert context["note"]

    record = client.get("/api/records/r-example-0001").json()
    assert record["claim_id"] == "demo-0001"
    assert client.get("/api/records/r-example-0001/files/manifest.json").status_code == 200
    assert client.get("/api/records/unknown").status_code == 404


def test_unknown_ids_give_404(client):
    assert client.get("/api/results/nobody").status_code == 404
    assert client.get("/api/jobs/nothing").status_code == 404
    assert client.get("/api/batches/none").status_code == 404


def test_batches(client):
    sent = client.post("/api/batches", json={"claims": [example("claim")], "label": "test"})
    assert sent.status_code == 202
    batch = client.get(f"/api/batches/{sent.json()['batch_id']}").json()
    assert batch["label"] == "test"
    assert sum(batch["counts"].values()) == len(batch["rows"])

    text = (EXAMPLES / "claims.csv").read_text(encoding="utf-8")
    sent = client.post("/api/batches", content=text, headers={"content-type": "text/csv"})
    assert sent.json()["claims"] == 2

    listed = client.get("/api/batches").json()["batches"]
    assert len(listed) == 3

    table = client.get("/api/batches/batch-example/export.csv")
    assert table.text.startswith("claim_id,")

    points = client.get("/api/batches/batch-example/export.geojson").json()
    assert points["type"] == "FeatureCollection"
    assert len(points["features"]) == len(batch["rows"])


def test_bad_batch_gives_422(client):
    assert client.post("/api/batches", json={"rows": []}).status_code == 422

    bad = "claim_id,lat\nx,1\n"
    reply = client.post("/api/batches", content=bad, headers={"content-type": "text/csv"})
    assert reply.status_code == 422


def test_verify_key_backtest(client):
    report = client.post("/api/verify", json={"record_id": "r-1"}).json()
    assert report["record_id"] == "r-1"
    assert client.post("/api/verify", json={}).status_code == 422

    assert client.get("/api/key").json()["algorithm"] == "Ed25519"
    assert client.get("/api/backtest").json()["cases"]


def test_engine_backend_without_results(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_RESULTS", str(tmp_path))
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path / "cache"))
    engine = TestClient(create_app(mock=False))
    assert engine.get("/api/health").json()["mock"] is False
    assert engine.get("/api/method").status_code == 200
    assert engine.get("/api/status").json()["results"] == 0

    assert engine.get("/api/results/demo-0001").status_code == 404
    assert engine.get("/api/results/..%2F..%2Fetc").status_code == 404
    assert engine.get("/api/batches").json() == {"batches": []}

    too_new = {"claim_id": "new", "pin": {"lat": 49.9, "lon": 36.3}, "claimed_date": "2099-01-01"}
    assert engine.post("/api/claims", json=too_new).status_code == 403


def test_fallback_pages(client):
    assert "/api/verify" in client.get("/fallback/verify", params={"record": "r-1"}).text
    assert "/api/batches" in client.get("/fallback/register").text


def test_batch_row_priority_is_absent_until_set():
    row = {"claim_id": "a", "claimed_date": "2024-05-25", "needs_review": False}
    row |= {"lat": 0, "lon": 0}
    assert "priority" not in BatchRow(**row).model_dump()
    assert BatchRow(**row, priority=0.97).model_dump()["priority"] == 0.97


def test_priority_off_or_failing_gives_none(monkeypatch):
    backend = EngineBackend()
    monkeypatch.setenv("ORBITRUST_PRIORITY_SCORER", "")
    assert backend.priority_of(None) is None
    monkeypatch.setenv("ORBITRUST_PRIORITY_SCORER", "no_such_scorer")
    assert backend.priority_of(None) is None
