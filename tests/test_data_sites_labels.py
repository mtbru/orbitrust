from datetime import UTC, date, datetime

from shapely.geometry import Polygon

from orbitrust.data import labels
from orbitrust.data.footprints import osm_polygons
from orbitrust.data.sites import SITES, Site


def test_site_window_16_months_before_60_days_after():
    s = Site("x", 36.27, 49.9, date(2024, 5, 25))
    start, end = s.window()
    assert start == datetime(2023, 1, 25, tzinfo=UTC)
    assert end.date() == date(2024, 7, 24)


def test_sites_order_and_box_size():
    assert SITES[0].name == "kharkiv_epicentr"
    for s in SITES:
        assert s.grid.shape == (200, 200)


def _pts(xy):
    return [{"lon": x, "lat": y, "damage": 1} for x, y in xy]


def test_dense_cells_pick_the_fullest_cell_first():
    pts = _pts([(37.55, 47.09)] * 5 + [(37.60, 47.10)] * 2)
    cells = labels.dense_cells(pts, n=2, prefix="c")
    assert [c.n_target for c in cells] == [5, 2]
    assert cells[0].grid.width == 200


def test_control_candidates_keep_their_distance():
    hull = Polygon([(0, 0), (4000, 0), (4000, 4000), (0, 4000)])
    for g in labels.control_candidates(hull, 32637, min_gap_m=2000, max_gap_m=5000, step_m=1000):
        d = g.polygon().distance(hull)
        assert 2000 < d <= 5000


def test_label_matching_within_10_m():
    from orbitrust.data.grid import to_crs

    bld = Polygon([(37.5500, 47.0900), (37.5502, 47.0900), (37.5502, 47.0902), (37.5500, 47.0902)])
    b = [{"osm_id": "way/1", "geometry_utm": to_crs(bld, 4326, 32637)}]
    pts = [{"lon": 37.5501, "lat": 47.0901, "damage": 1},  # inside
           {"lon": 37.5510, "lat": 47.0901, "damage": 2}]  # ~60 m east
    m = labels.match_to_buildings(pts, b, 32637)
    assert m[0]["osm_id"] == "way/1" and m[0]["distance_m"] == 0
    assert m[1]["osm_id"] is None


def test_osm_polygons_way_and_relation():
    ring = [{"lon": 0, "lat": 0}, {"lon": 1, "lat": 0}, {"lon": 1, "lat": 1}, {"lon": 0, "lat": 1},
            {"lon": 0, "lat": 0}]
    hole = [{"lon": 0.4, "lat": 0.4}, {"lon": 0.6, "lat": 0.4}, {"lon": 0.6, "lat": 0.6},
            {"lon": 0.4, "lat": 0.6}, {"lon": 0.4, "lat": 0.4}]
    els = [{"type": "way", "id": 1, "geometry": ring, "tags": {"building": "yes"}},
           {"type": "relation", "id": 2, "tags": {"building": "yes"},
            "members": [{"type": "way", "role": "outer", "geometry": ring},
                        {"type": "way", "role": "inner", "geometry": hole}]}]
    polys = osm_polygons(els)
    assert [p["osm_id"] for p in polys] == ["way/1", "relation/2"]
    assert abs(polys[1]["geometry"].area - 0.96) < 1e-9


def _way(osm_id, x0, y0, d=0.001, **tags):
    ring = [(x0, y0), (x0 + d, y0), (x0 + d, y0 + d), (x0, y0 + d), (x0, y0)]
    return {"type": "way", "id": osm_id, "tags": {"building": "yes", **tags},
            "geometry": [{"lon": x, "lat": y} for x, y in ring]}


def test_element_at_date_queries_osm_history(monkeypatch):
    from orbitrust.data import footprints as fp

    seen = []

    def fake(q, timeout=180):
        seen.append(q)
        return {"elements": [_way(7, 36.33, 50.02)]}

    monkeypatch.setattr(fp, "overpass", fake)
    el = fp.element("way/7", at="2024-05-20T00:00:00Z")
    assert '[date:"2024-05-20T00:00:00Z"]' in seen[0]
    assert el["osm_id"] == "way/7"
    fp.element("way/7")
    assert "date:" not in seen[1]


def test_site_target_from_osm_history_replaces_current(monkeypatch):
    from orbitrust.data import footprints as fp
    from orbitrust.data import prepare
    from orbitrust.data.grid import Grid

    grid = Grid.around(36.335, 50.028, 1000.0)
    monkeypatch.setattr(fp, "overpass", lambda q, timeout=180: {
        "elements": [_way(7, 36.334, 50.028, name="old store")]})
    a = prepare.Area("x", "site", grid, None, None, None,
                     {"osm_id": "way/7", "osm_date": "2024-05-20T00:00:00Z"})
    current = fp.to_utm(osm_polygons([_way(7, 36.330, 50.020), _way(8, 36.340, 50.030)]),
                        grid.epsg)
    target, how = prepare._site_target(a, current, None)
    assert how == "OSM history as of 2024-05-20T00:00:00Z"
    assert [b["osm_id"] for b in current] == ["way/8", "way/7"]
    assert target is current[-1] and target["tags"]["name"] == "old store"


def test_kharkiv_epicentr_is_the_struck_store():
    s = next(s for s in SITES if s.name == "kharkiv_epicentr")
    assert s.osm_id == "way/89761457" and s.osm_date
    assert abs(s.lat - 50.028) < 0.01 and abs(s.lon - 36.334) < 0.01
