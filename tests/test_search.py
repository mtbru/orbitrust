"""
Address search: the country option of /geocode and the suggestions of
/suggest (Photon), with the network faked.
"""

import pytest
from fastapi.testclient import TestClient

from orbitrust.service import backend
from orbitrust.service.app import create_app

PHOTON_REPLY = {
    "type": "FeatureCollection",
    "features": [
        {
            "geometry": {"type": "Point", "coordinates": [36.3334, 50.0276]},
            "properties": {
                "street": "Neskorenykh Street",
                "housenumber": "9A",
                "city": "Kharkiv",
                "country": "Ukraine",
                "countrycode": "UA",
                "osm_key": "place",
                "osm_value": "house",
                "type": "house",
            },
        },
        {
            "geometry": {"type": "Point", "coordinates": [36.2749, 49.9093]},
            "properties": {
                "name": "Epicentr K",
                "city": "Kharkiv",
                "country": "Ukraine",
                "osm_type": "W",
                "osm_id": 128161999,
                "osm_value": "doityourself",
            },
        },
        {"geometry": None, "properties": {"name": "no point"}},
    ],
}


class FakeReply:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


NOMINATIM_REPLY = [
    {"display_name": "Luisencenter, Darmstadt", "lat": "49.8718", "lon": "8.6516",
     "type": "mall", "osm_type": "way", "osm_id": 53315512},
    {"display_name": "Darmstadt", "lat": "49.87", "lon": "8.65",
     "type": "city", "osm_type": "relation", "osm_id": 62400},
    {"display_name": "Luisenplatz 5", "lat": "49.87", "lon": "8.65",
     "type": "house", "osm_type": "node", "osm_id": 1},
]


class FakeClient:
    """Stands in for httpx.Client; records every GET."""

    calls = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url, params=None, headers=None, timeout=None):
        FakeClient.calls.append({"url": url, "params": params, "headers": headers})
        if "photon" in url:
            return FakeReply(PHOTON_REPLY)
        if params.get("q") == "Luisencenter":
            return FakeReply(NOMINATIM_REPLY)
        return FakeReply([])


@pytest.fixture
def engine(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_RESULTS", str(tmp_path))
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(backend.httpx, "Client", lambda: FakeClient())
    monkeypatch.setattr(backend, "GEOCODE_PAUSE_S", 0)
    monkeypatch.setattr(backend, "SUGGEST_PAUSE_S", 0)
    FakeClient.calls = []
    return TestClient(create_app(mock=False))


def test_geocode_keeps_to_ukraine_by_default(engine, monkeypatch):
    monkeypatch.delenv("ORBITRUST_GEOCODE_COUNTRIES", raising=False)
    engine.get("/api/geocode", params={"q": "Marienplatz München"})
    assert FakeClient.calls[-1]["params"]["countrycodes"] == "ua"


def test_geocode_worldwide_when_the_option_is_empty(engine, monkeypatch):
    monkeypatch.setenv("ORBITRUST_GEOCODE_COUNTRIES", "")
    engine.get("/api/geocode", params={"q": "Marienplatz München"})
    assert "countrycodes" not in FakeClient.calls[-1]["params"]

    monkeypatch.setenv("ORBITRUST_GEOCODE_COUNTRIES", "ua, PL")
    engine.get("/api/geocode", params={"q": "Rynek Kraków"})
    assert FakeClient.calls[-1]["params"]["countrycodes"] == "ua,pl"


def test_geocode_hits_name_ways_and_relations(engine):
    hits = engine.get("/api/geocode", params={"q": "Luisencenter"}).json()["hits"]
    assert [hit["osm_id"] for hit in hits] == ["way/53315512", "relation/62400", None]


def test_suggest_asks_photon_and_shapes_hits(engine, monkeypatch):
    monkeypatch.delenv("ORBITRUST_GEOCODE_COUNTRIES", raising=False)
    reply = engine.get("/api/suggest", params={"q": "Neskorenykh 9"})
    assert reply.status_code == 200
    data = reply.json()

    call = FakeClient.calls[-1]
    assert call["url"] == backend.SUGGEST_URL
    assert ("countrycode", "UA") in call["params"]
    assert ("limit", 6) in call["params"]
    assert call["headers"]["User-Agent"] == backend.GEOCODE_AGENT
    assert data["query"] == "Neskorenykh 9"
    assert data["attribution"] == "© OpenStreetMap contributors"
    assert [hit["label"] for hit in data["hits"]] == [
        "Neskorenykh Street 9A, Kharkiv, Ukraine",
        "Epicentr K, Kharkiv, Ukraine",
    ]
    assert data["hits"][0] == {
        "label": "Neskorenykh Street 9A, Kharkiv, Ukraine",
        "lat": 50.0276,
        "lon": 36.3334,
        "kind": "house",
        "osm_id": None,
    }
    assert data["hits"][1]["osm_id"] == "way/128161999"


def test_suggest_caches_and_skips_short_text(engine, monkeypatch):
    monkeypatch.setenv("ORBITRUST_GEOCODE_COUNTRIES", "")
    engine.get("/api/suggest", params={"q": "Kharkiv"})
    engine.get("/api/suggest", params={"q": "  kharkiv "})
    assert len(FakeClient.calls) == 1
    assert not any(name == "countrycode" for name, _ in FakeClient.calls[0]["params"])

    assert engine.get("/api/suggest", params={"q": "Kh"}).json()["hits"] == []
    assert len(FakeClient.calls) == 1


def test_mock_suggests_canned_places():
    mock = TestClient(create_app(mock=True))
    hits = mock.get("/api/suggest", params={"q": "kharkiv"}).json()["hits"]
    assert len(hits) == 1 and abs(hits[0]["lat"] - 50.0281) < 0.001
    assert mock.get("/api/suggest", params={"q": "zz"}).json()["hits"] == []
