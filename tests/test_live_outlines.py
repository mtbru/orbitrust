"""
Outlines from live OpenStreetMap where the outline file has none.

Overpass is faked: one answer per query, cached on disk, the instances
asked in turn.
"""

import time

import geopandas as gpd
import httpx
import pytest
from shapely.geometry import Polygon
from fastapi.testclient import TestClient

from orbitrust import engine, footprints
from orbitrust.contracts import Claim
from orbitrust.service import backend, estimate
from orbitrust.service.app import create_app

LON, LAT = 8.6512, 49.8728


def way(number, west, south, size=0.0004, tags=None):
    ring = [
        [west, south],
        [west + size, south],
        [west + size, south + size],
        [west, south + size],
        [west, south],
    ]
    return {
        "type": "way",
        "id": number,
        "tags": tags or {"building": "yes"},
        "geometry": [{"lon": x, "lat": y} for x, y in ring],
    }


def outline_file(path):
    """An outline file with one building far from the test point."""
    far = Polygon([[30.0, 50.0], [30.001, 50.0], [30.001, 50.001], [30.0, 50.001]])
    frame = gpd.GeoDataFrame({"id": ["way/9"], "building": ["yes"]}, geometry=[far], crs=4326)
    frame.to_file(path, driver="GPKG")
    return path


@pytest.fixture
def live(tmp_path, monkeypatch):
    """The outline file has no building here; Overpass is faked."""
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path))
    monkeypatch.setenv("ORBITRUST_BUILDINGS", str(outline_file(tmp_path / "ukraine.gpkg")))
    queries = []

    def answer(query):
        queries.append(query)
        return {"elements": [way(1, LON - 0.0002, LAT - 0.0002), way(2, LON + 0.001, LAT)]}

    monkeypatch.setattr(footprints, "overpass_post", answer)
    return queries


def test_point_outside_the_file_finds_the_live_building(live):
    found = footprints.at(LON, LAT)
    assert found["building_id"] == "way/1"
    assert found["area_m2"] > 0 and found["excluded"] is False
    footprints.at(LON, LAT)
    assert len(live) == 1


def test_no_building_near_is_404(live):
    with pytest.raises(KeyError):
        footprints.at(LON + 0.01, LAT + 0.01)


def test_map_area_by_tiles(live):
    found, truncated = footprints.in_bbox([LON - 0.003, LAT - 0.003, LON + 0.003, LAT + 0.003])
    assert sorted(row["building_id"] for row in found) == ["way/1", "way/2"]
    assert truncated is False
    assert len(live) == len(footprints.tiles([LON - 0.003, LAT - 0.003, LON + 0.003, LAT + 0.003]))


def test_large_area_asks_nothing(live):
    assert footprints.in_bbox([8.0, 49.0, 9.0, 50.0]) == ([], False)
    assert live == []


def test_live_off(live, monkeypatch, tmp_path):
    monkeypatch.setenv("ORBITRUST_OSM_LIVE", "0")
    with pytest.raises(KeyError):
        footprints.at(LON, LAT)
    assert footprints.in_bbox([LON - 0.001, LAT - 0.001, LON + 0.001, LAT + 0.001]) == ([], False)

    monkeypatch.setenv("ORBITRUST_BUILDINGS", str(tmp_path / "none.gpkg"))
    with pytest.raises(RuntimeError):
        footprints.at(LON, LAT)
    assert live == []


def test_instances_asked_in_turn(monkeypatch):
    monkeypatch.setattr(footprints, "overpass_down", [0.0])
    asked = []

    def handler(request):
        asked.append(request.url.host)
        if request.url.host == "overpass-api.de":
            raise httpx.ConnectError("refused")
        assert request.headers["user-agent"] == footprints.OVERPASS_AGENT
        return httpx.Response(200, json={"elements": []})

    original = httpx.Client

    def client(**kwargs):
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(footprints.httpx, "Client", client)
    assert footprints.overpass_post("[out:json];") == {"elements": []}
    assert asked == ["overpass-api.de", "overpass.private.coffee"]


def test_unreachable_overpass_answers_fast_and_pauses(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path))
    monkeypatch.setenv("ORBITRUST_BUILDINGS", str(tmp_path / "none.gpkg"))
    monkeypatch.setattr(footprints, "overpass_down", [0.0])
    asked = []

    def unreachable(request):
        asked.append(request.url.host)
        raise httpx.ConnectError("Network is unreachable")

    original = httpx.Client
    monkeypatch.setattr(
        footprints.httpx,
        "Client",
        lambda **kwargs: original(transport=httpx.MockTransport(unreachable), **kwargs),
    )
    started = time.monotonic()
    with pytest.raises(KeyError):
        footprints.at(LON, LAT)
    assert footprints.in_bbox([LON - 0.001, LAT - 0.001, LON + 0.001, LAT + 0.001]) == ([], False)
    with pytest.raises(KeyError):
        footprints.at(LON + 0.002, LAT)
    assert time.monotonic() - started < 3
    assert asked == ["overpass-api.de", "overpass.private.coffee"]
    assert not (tmp_path / "osm" / "around").exists()


def test_slow_instance_is_cut_by_the_budget(monkeypatch):
    monkeypatch.setattr(footprints, "overpass_down", [0.0])
    timeouts = []

    def handler(request):
        timeouts.append(request.extensions["timeout"])
        raise httpx.ReadTimeout("slow")

    original = httpx.Client
    monkeypatch.setattr(
        footprints.httpx,
        "Client",
        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs),
    )
    with pytest.raises(RuntimeError):
        footprints.overpass_post("[out:json];")
    assert all(t["connect"] <= footprints.OVERPASS_CONNECT_S for t in timeouts)
    assert all(t["read"] <= footprints.OVERPASS_BUDGET_S for t in timeouts)


# The outline of a place chosen in the address search, by its OSM id
# (Nominatim's lookup faked).

SQUARE = [[LON, LAT], [LON + 0.0006, LAT], [LON + 0.0006, LAT + 0.0006], [LON, LAT + 0.0006]]


def lookup_feature(geometry=None, category="shop", kind="mall", extratags=None):
    return {
        "type": "Feature",
        "geometry": geometry or {"type": "Polygon", "coordinates": [SQUARE + [SQUARE[0]]]},
        "properties": {
            "osm_type": "way",
            "osm_id": 53315512,
            "category": category,
            "type": kind,
            "name": "Luisencenter",
            "extratags": extratags or {"building": "retail", "building:levels": "3"},
        },
    }


@pytest.fixture
def nominatim(live, monkeypatch):
    """Nominatim answers `reply`: a feature, an exception or None."""
    monkeypatch.setattr(footprints, "NOMINATIM_PAUSE_S", 0)
    state = {"reply": lookup_feature(), "asked": []}

    def handler(request):
        state["asked"].append(request)
        if isinstance(state["reply"], Exception):
            raise state["reply"]
        features = [state["reply"]] if state["reply"] else []
        return httpx.Response(200, json={"type": "FeatureCollection", "features": features})

    original = httpx.Client
    monkeypatch.setattr(
        footprints.httpx,
        "Client",
        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs),
    )
    return state


def test_chosen_place_outline_from_nominatim_once(nominatim, live):
    found = footprints.chosen("way/53315512", LON, LAT)
    assert found["building_id"] == "way/53315512"
    assert found["tags"] == {"building": "retail", "name": "Luisencenter", "building_levels": "3"}
    assert found["excluded"] is False
    assert 2000 < found["area_m2"] < 3500

    request = nominatim["asked"][0]
    assert request.url.host == "nominatim.openstreetmap.org"
    assert request.url.params["osm_ids"] == "W53315512"
    assert request.url.params["polygon_geojson"] == "1"
    assert request.headers["user-agent"] == footprints.OVERPASS_AGENT

    assert footprints.chosen("way/53315512", LON, LAT) == found
    assert len(nominatim["asked"]) == 1
    assert live == []


def test_chosen_place_with_excluded_tags_is_marked(nominatim):
    nominatim["reply"] = lookup_feature(category="military", kind="barracks")
    found = footprints.chosen("relation/7", LON, LAT)
    assert nominatim["asked"][0].url.params["osm_ids"] == "R7"
    assert found["excluded"] is True and "military" in found["excluded_reason"]


@pytest.mark.parametrize(
    "reply",
    [
        lookup_feature(geometry={"type": "LineString", "coordinates": SQUARE}),
        None,
        httpx.ConnectTimeout("slow"),
    ],
    ids=["no-outline", "not-found", "unreachable"],
)
def test_chosen_place_without_lookup_falls_back_to_the_point(nominatim, live, reply):
    nominatim["reply"] = reply
    found = footprints.chosen("way/53315512", LON, LAT)
    assert found["building_id"] == "way/1"
    assert len(live) == 1


def test_chosen_node_is_not_looked_up(nominatim, live):
    assert footprints.chosen("node/5", LON, LAT)["building_id"] == "way/1"
    assert nominatim["asked"] == []


def test_lookup_is_bound_to_three_seconds(nominatim):
    footprints.chosen("way/53315512", LON, LAT)
    timeout = nominatim["asked"][0].extensions["timeout"]
    assert max(timeout.values()) <= footprints.NOMINATIM_BUDGET_S <= 3


def test_service_takes_the_chosen_osm_id(nominatim, tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_RESULTS", str(tmp_path / "results"))
    client = TestClient(create_app(mock=False), raise_server_exceptions=False)
    point = {"lat": LAT, "lon": LON}
    reply = client.get("/api/footprints", params=point | {"osm_id": "way/53315512"})
    assert reply.status_code == 200 and reply.json()["building_id"] == "way/53315512"
    assert client.get("/api/footprints", params=point).json()["building_id"] == "way/1"

    asked = []
    monkeypatch.setattr(
        estimate, "for_place", lambda place, day: asked.append(place["building_id"])
    )  # the answer itself (None) fails validation; only the place counts
    client.get("/api/estimate", params=point | {"date": "2024-05-25", "osm_id": "way/53315512"})
    assert asked == ["way/53315512"]

    claim = Claim(claim_id="c", pin=point, osm_id="way/53315512", claimed_date="2024-05-25")
    assert backend.place_for(claim)["building_id"] == "way/53315512"
    assert engine.resolve_footprint(claim)["building_id"] == "way/53315512"
    assert backend.place_for(claim.model_copy(update={"osm_id": None}))["building_id"] == "way/1"
