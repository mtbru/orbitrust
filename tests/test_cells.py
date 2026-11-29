"""
The per-cell measure for the map: a window of 41 x 41 cells around the
building, one grid per test-period pass, served beside the result.
"""

from types import SimpleNamespace
from datetime import datetime, timezone

import numpy as np
from fastapi.testclient import TestClient

from orbitrust import cells, store
from orbitrust.service.app import create_app


def fake_case():
    chip = cells.chip_around(36.3346, 50.0281)
    side = chip.size_cells
    mask = np.zeros((side, side), dtype=bool)
    mask[48:53, 49:54] = True
    times = [datetime(2024, 5, d, 15, 21, tzinfo=timezone.utc) for d in (1, 13, 25, 29)]
    departure = np.ones((4, side, side))
    departure[3][mask] = 5.0
    departure[3][0, 0] = np.nan
    prepared = SimpleNamespace(
        chip=chip,
        mask=mask,
        stack=SimpleNamespace(times=times),
        test=[False, False, True, True],
    )
    passes = [
        SimpleNamespace(time_utc=t, rel_orbit=43, state=s)
        for t, s in zip(times, ["clean", "clean", "clean", "changed"], strict=True)
    ]
    result = SimpleNamespace(claim_id="c-1", passes=passes)
    return result, prepared, SimpleNamespace(departure=departure)


def test_grid_window_and_passes():
    result, prepared, analysis = fake_case()
    grid = store.cell_grid(result, prepared, analysis)

    assert grid["window"]["rows"] == grid["window"]["cols"] == store.CELL_WINDOW
    assert len(grid["mask"]) == store.CELL_WINDOW
    assert sum(map(sum, grid["mask"])) == 25
    assert [p["state"] for p in grid["passes"]] == ["clean", "changed"]
    last = np.array(grid["passes"][1]["values"], dtype=float)
    assert np.all(last[np.array(grid["mask"]) == 1] == 5.0)
    corners = grid["window"]["corners"]
    assert (
        corners["NW"]["lat"] > corners["SW"]["lat"] and corners["NE"]["lon"] > corners["NW"]["lon"]
    )


def test_endpoint_404_without_cells_and_mock_serves_the_example(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_RESULTS", str(tmp_path))
    real = TestClient(create_app(mock=False))
    reply = real.get("/api/results/c-none/cells")
    assert reply.status_code == 404 and reply.json()["detail"] != "Not Found"

    mock = TestClient(create_app(mock=True))
    grid = mock.get("/api/results/demo-0001/cells").json()
    assert grid["claim_id"] == "demo-0001" and len(grid["passes"]) == 12
    assert sum(map(sum, grid["mask"])) == 25


def test_values_never_cross_the_threshold_by_rounding():
    result, prepared, analysis = fake_case()
    analysis.departure[3][prepared.mask] = 2.999
    analysis.departure[2][prepared.mask] = 3.0
    grid = store.cell_grid(result, prepared, analysis)
    mask = np.array(grid["mask"]) == 1
    below = np.array(grid["passes"][1]["values"], dtype=float)[mask]
    at = np.array(grid["passes"][0]["values"], dtype=float)[mask]
    assert np.all(below == 2.99) and np.all(below < grid["threshold"])
    assert np.all(at == 3.0)


def test_cell_size_comes_from_the_query_string():
    mock = TestClient(create_app(mock=True))
    for size in ["30", "10"]:
        assert mock.get(f"/api/results/demo-0001/cells?cell_m={size}").status_code == 200
    assert mock.get("/api/results/demo-0001/cells?cell_m=20").status_code == 422
