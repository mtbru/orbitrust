"""
Every building in view: started by POST, answered by GET; a 404 with
its own detail before anything was asked, {state: running} while it
runs, the failure with its reason. The computation itself is faked
here; the class mapping and the cases judged without a computation are
tested directly.
"""

import json
import time

from fastapi.testclient import TestClient

from orbitrust import config
from orbitrust.service import area
from orbitrust.service.app import create_app

ANSWER = {
    "claim_id": "c-1",
    "claimed_date": "2024-05-25",
    "scorer": "departure",
    "value": None,
    "buildings": [
        {
            "building_id": "way/1",
            "area_m2": 3000.0,
            "footprint": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]},
            "class": "lasting_change",
            "window": {"from_utc": "2024-05-24T15:21:23Z", "to_utc": "2024-05-29T15:29:34Z"},
            "value": None,
        }
    ],
    "truncated": False,
}


def service(tmp_path, monkeypatch, check):
    monkeypatch.setenv("ORBITRUST_RESULTS", str(tmp_path))
    folder = tmp_path / "claims" / "c-1"
    folder.mkdir(parents=True)
    (folder / "cells.json").write_text("{}")
    monkeypatch.setattr(area, "check", check)
    return TestClient(create_app(mock=False))


def wait(client):
    for _ in range(200):
        body = client.get("/api/results/c-1/area").json()
        if body.get("state") != "running":
            return body
        time.sleep(0.01)
    raise AssertionError("still running")


def test_not_asked_then_answer(tmp_path, monkeypatch):
    client = service(tmp_path, monkeypatch, lambda claim_id: ANSWER)
    reply = client.get("/api/results/c-1/area")
    assert reply.status_code == 404 and reply.json()["detail"] != "Not Found"

    started = client.post("/api/results/c-1/area")
    assert started.status_code == 202 and started.json()["state"] == "running"
    body = wait(client)
    assert body["buildings"][0]["class"] == "lasting_change"
    assert body["buildings"][0]["window"]["from_utc"].startswith("2024-05-24T15:21:23")


def test_failure_is_kept_with_its_reason(tmp_path, monkeypatch):
    def failing(claim_id):
        raise RuntimeError("no rasters")

    client = service(tmp_path, monkeypatch, failing)
    client.post("/api/results/c-1/area")
    body = wait(client)
    assert body == {"claim_id": "c-1", "state": "failed", "error": "no rasters"}


def test_result_without_cells_cannot_start(tmp_path, monkeypatch):
    client = service(tmp_path, monkeypatch, lambda claim_id: ANSWER)
    assert client.post("/api/results/c-none/area").status_code == 404


def test_small_and_excluded_are_not_judged():
    small = {"building_id": "way/2", "area_m2": config.MIN_FOOTPRINT_M2 - 1, "footprint": {}}
    excluded = {"building_id": "way/3", "area_m2": 9000, "footprint": {}, "excluded": True}
    for place in [small, excluded]:
        entry = area.judge(None, None, place, None, None)
        assert entry["class"] == "cannot_be_judged" and entry["window"] is None
    assert area.CLASS_OF["date_differs"] == "lasting_change"
    assert area.CLASS_OF["not_detectable"] == "no_change_seen"


def test_mock_answers_after_a_post():
    mock = TestClient(create_app(mock=True))
    assert mock.get("/api/results/demo-0001/area").status_code == 404
    assert mock.post("/api/results/demo-0001/area").status_code == 202
    body = mock.get("/api/results/demo-0001/area").json()
    own = [b for b in body["buildings"] if b["building_id"] == "case/kharkiv_epicentr"]
    assert own and own[0]["class"] == "lasting_change"
    json.dumps(body)


def test_value_label_names_the_method_as_listed():
    from orbitrust.service import methods

    name = next(iter(methods.LABELS))
    assert area.value_label(name) == f"Output of the model “{methods.LABELS[name]}”, 0 to 1"
    assert area.value_label("no_label") == "Output of the model “no_label”, 0 to 1"
