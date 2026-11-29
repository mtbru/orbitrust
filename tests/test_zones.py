"""
The claimed day's time zone comes from the place: Kyiv inside Ukraine
without asking, elsewhere the country (Nominatim reverse, faked) and
the system's zone table; UTC without an answer.
"""

from datetime import date, datetime, timezone

import httpx
import pytest

from orbitrust import context, verdict, zones

DARMSTADT = (8.6516, 49.8718)


@pytest.fixture
def reverse(tmp_path, monkeypatch):
    """Nominatim reverse answers `reply` (a dict or an exception)."""
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path))
    monkeypatch.setattr(zones, "LOOKUP_PAUSE_S", 0)
    state = {"reply": {"address": {"country_code": "de"}}, "asked": []}

    def handler(request):
        state["asked"].append(request)
        if isinstance(state["reply"], Exception):
            raise state["reply"]
        return httpx.Response(200, json=state["reply"])

    original = httpx.Client
    monkeypatch.setattr(
        zones.httpx,
        "Client",
        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs),
    )
    return state


def test_ukraine_is_kyiv_without_asking(reverse):
    assert zones.zone_at(36.27489, 49.909302) == "Europe/Kyiv"
    assert reverse["asked"] == []


def test_germany_is_berlin_once(reverse):
    assert zones.zone_at(*DARMSTADT) == "Europe/Berlin"
    assert zones.zone_at(8.65, 49.87) == "Europe/Berlin"
    assert len(reverse["asked"]) == 1
    request = reverse["asked"][0]
    assert request.url.params["zoom"] == "3"
    assert request.headers["user-agent"] == zones.AGENT
    assert max(request.extensions["timeout"].values()) <= 3


def test_country_with_several_zones_takes_the_nearest(reverse):
    reverse["reply"] = {"address": {"country_code": "us"}}
    assert zones.zone_at(-122.42, 37.77) == "America/Los_Angeles"


@pytest.mark.parametrize(
    "reply", [httpx.ConnectTimeout("slow"), {"error": "Unable to geocode"}], ids=["down", "sea"]
)
def test_no_answer_is_utc(reverse, reply):
    reverse["reply"] = reply
    assert zones.zone_at(*DARMSTADT) == "UTC"


def test_live_off_asks_nothing(reverse, monkeypatch):
    monkeypatch.setenv("ORBITRUST_OSM_LIVE", "0")
    assert zones.zone_at(*DARMSTADT) == "UTC"
    assert reverse["asked"] == []


def test_claimed_day_in_berlin_time():
    start, end = verdict.claimed_window(date(2024, 5, 25), zone="Europe/Berlin")
    assert start == datetime(2024, 5, 22, 22, tzinfo=timezone.utc)
    assert end == datetime(2024, 5, 27, 22, tzinfo=timezone.utc)


def test_context_outside_ukraine_is_empty_with_a_note():
    class Place:
        lat, lon = DARMSTADT[1], DARMSTADT[0]

    class Result:
        claim_id = "c"

        class claimed:
            claimed_date = date(2024, 5, 25)

        class building:
            centroid = Place

    found = context.near(Result)
    assert found.items == []
    assert "Ukraine only" in found.note
