"""
Catalogue searches are answered from disk while valid.

A window that ended long ago is kept for a month, one that reaches
near today for an hour; the cached answer equals the catalogue's.
"""

from datetime import datetime, timedelta, timezone

import httpx

from orbitrust import catalogue, optical, searchcache

NOW = datetime(2026, 11, 28, 20, 0, tzinfo=timezone.utc)

ITEM = {
    "id": "S1A_IW_GRDH_1SDV_X",
    "geometry": {"type": "Polygon", "coordinates": [[[36, 50], [37, 50], [37, 51], [36, 50]]]},
    "properties": {
        "platform": "sentinel-1a",
        "sat:absolute_orbit": 1,
        "sat:relative_orbit": 43,
        "sat:orbit_state": "ascending",
        "datetime": "2024-05-24T15:21:00Z",
        "sar:instrument_mode": "IW",
        "sar:polarizations": ["VV", "VH"],
        "eo:cloud_cover": 12.0,
    },
}


def counting_client(calls):
    def answer(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"features": [ITEM], "links": []})

    return httpx.Client(transport=httpx.MockTransport(answer))


def test_lifetime_settled_and_recent():
    assert searchcache.lifetime(NOW - timedelta(days=30), NOW) == searchcache.KEEP_SETTLED_S
    assert searchcache.lifetime(NOW - timedelta(days=1), NOW) == searchcache.KEEP_RECENT_S


def test_pass_list_is_asked_once(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path))
    calls = []
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    end = datetime(2024, 7, 1, tzinfo=timezone.utc)
    with counting_client(calls) as client:
        first = catalogue.acquisitions(36.3, 50.0, start, end, client)
        again = catalogue.acquisitions(36.3, 50.0, start, end, client)
    assert len(calls) == 1
    assert [a.key for a in first] == [a.key for a in again] == ["20240524T152100_S1A_043"]
    assert len(list((tmp_path / "search" / "s1").glob("*.json"))) == 1


def test_scene_search_is_asked_once_and_expires(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path))
    calls = []
    clock = [1_000_000.0]
    monkeypatch.setattr(searchcache.time, "time", lambda: clock[0])
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=20)
    with counting_client(calls) as client:
        first = optical.scenes(36.3, 50.0, start, end, client)
        optical.scenes(36.3, 50.0, start, end, client)
        assert len(calls) == 1
        clock[0] += searchcache.KEEP_RECENT_S + 1
        again = optical.scenes(36.3, 50.0, start, end, client)
    assert len(calls) == 2
    assert first == again
    assert first[0]["cloud_cover_tile"] == 12.0


def test_other_place_is_another_search(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path))
    calls = []
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    end = datetime(2024, 2, 1, tzinfo=timezone.utc)
    with counting_client(calls) as client:
        catalogue.acquisitions(36.3, 50.0, start, end, client)
        catalogue.acquisitions(36.4, 50.0, start, end, client)
    assert len(calls) == 2
