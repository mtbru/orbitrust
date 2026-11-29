"""
Live OSM outlines when no GeoPackage is set, and the change maps.
"""

from datetime import datetime, timedelta, timezone

import httpx
import pytest
import numpy as np
from matplotlib.axes import Axes

from orbitrust import cells, footprints, pictures, scoring

BOX = [29.99, 49.99, 30.01, 50.01]
SQUARE = [[30.0, 50.0], [30.001, 50.0], [30.001, 50.001], [30.0, 50.001]]
REPLY = {
    "elements": [
        {
            "id": 7,
            "tags": {"building": "yes"},
            "geometry": [{"lon": lon, "lat": lat} for lon, lat in SQUARE],
        }
    ]
}


IMSHOW = Axes.imshow
CONTOUR = Axes.contour
DRAWN = {"images": [], "outlines": []}


def recording_imshow(axis, data, **kwargs):
    DRAWN["images"].append(np.asarray(data))
    return IMSHOW(axis, data, **kwargs)


def recording_contour(axis, data, **kwargs):
    DRAWN["outlines"].append(np.asarray(data))
    return CONTOUR(axis, data, **kwargs)


def unreachable(query):
    raise RuntimeError("Overpass must not be asked again")


def test_no_mirror_of_a_party_to_the_war():
    assert not any("mail.ru" in url or ".ru/" in url for url in footprints.OVERPASS_URLS)


def test_overpass_moves_on_when_a_mirror_fails(monkeypatch):
    monkeypatch.setattr(footprints, "overpass_down", [0.0])
    urls = []

    def mirrors(request):
        urls.append(str(request.url))
        if len(urls) == 1:
            raise httpx.ConnectError("down")
        return httpx.Response(200, json=REPLY)

    original = httpx.Client
    monkeypatch.setattr(
        footprints.httpx,
        "Client",
        lambda **kwargs: original(transport=httpx.MockTransport(mirrors), **kwargs),
    )
    assert footprints.overpass_post("query") == REPLY
    assert urls == footprints.OVERPASS_URLS[:2]


def test_read_area_falls_back_to_overpass_and_caches(monkeypatch, tmp_path):
    monkeypatch.delenv("ORBITRUST_BUILDINGS", raising=False)
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path))
    monkeypatch.setattr(footprints, "overpass_post", lambda query: REPLY)
    assert list(footprints.read_area(BOX)["id"]) == ["way/7"]

    monkeypatch.setattr(footprints, "overpass_post", unreachable)
    assert list(footprints.read_area(BOX)["id"]) == ["way/7"]


@pytest.mark.parametrize("with_s2", [False, True])
def test_change_maps_put_the_outline_on_the_change(monkeypatch, with_s2):
    rng = np.random.default_rng(3)
    mask = np.zeros((30, 30), dtype=bool)
    mask[18:24, 18:24] = True
    vv = 0.1 * rng.gamma(4.4, 1 / 4.4, (5, 90, 90))
    vv[4][cells.cells_to_pixels(mask)] *= 0.1
    start = datetime(2024, 1, 1, tzinfo=timezone.utc)
    stack = scoring.PassStack(
        times=[start + timedelta(days=12 * k) for k in range(5)],
        groups=["S1A-43"] * 5,
        normal=[True] * 4 + [False],
        vv=vv,
        vh=vv.copy(),
    )
    if with_s2:
        stack.s2 = rng.uniform(0.1, 0.3, (5, 10, 90, 90)).astype("float32")
    DRAWN["images"].clear()
    DRAWN["outlines"].clear()
    monkeypatch.setattr(Axes, "imshow", recording_imshow)
    monkeypatch.setattr(Axes, "contour", recording_contour)
    data = pictures.change_maps(stack, 4, mask, [30, 90, 30, 90], 2024)

    assert data.startswith(b"\x89PNG")
    assert len(DRAWN["images"]) == (3 if with_s2 else 1)
    radar, outline = DRAWN["images"][-1], DRAWN["outlines"][-1]
    assert radar.shape == outline.shape
    assert radar[outline > 0.5].mean() < radar[outline < 0.5].mean() - 5
