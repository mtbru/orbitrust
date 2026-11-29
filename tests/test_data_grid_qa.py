import numpy as np
from shapely.geometry import box

from orbitrust.data import fetch, qa
from orbitrust.data.footprints import pixel_table
from orbitrust.data.grid import Grid, utm_epsg


def test_utm_zones():
    assert utm_epsg(22.7, 48.4) == 32634
    assert utm_epsg(36.27, 49.9) == 32637
    assert utm_epsg(35.09, 48.55) == 32636


def test_grid_around_is_snapped_and_square():
    g = Grid.around(22.703046, 48.412837, 1000)
    assert g.shape == (200, 200)
    assert g.xmin % 10 == 0 and g.ymax % 10 == 0
    xs, ys = g.pixel_centres()
    assert xs[0] == g.xmin + 5 and ys[0] == g.ymax - 5
    assert Grid.from_dict(g.to_dict()) == g


def test_pu_estimate_matches_measured_value():
    # measured 28 Nov 2026: 300 x 300 px, VV+VH FLOAT32, orthorectified
    # -> 0.9155 PU
    assert abs(fetch.pu_estimate(Grid(32634, 0, 0, 3000, 3000)) - 0.9155) < 0.001


def test_pixel_table_with_buffer():
    g = Grid(32634, 0, 0, 100, 100)  # 10 x 10 px
    inner = box(20, 20, 40, 40)  # centres 25, 35 -> 2 x 2 px
    t0, t10 = pixel_table(g, [inner], 0)[0], pixel_table(g, [inner], 10)[0]
    assert len(t0) == 4 and len(t10) == 16
    assert set(t0) <= set(t10)


def test_geolocation_offset_finds_shift():
    rng = np.random.default_rng(1)
    vv = rng.exponential(0.1, (60, 60)).astype(np.float32)
    water = np.zeros((60, 60), bool)
    water[20:30, 10:50] = True
    vv[22:32, 11:51] *= 0.02  # radar water two rows down, one column right
    r = qa.geolocation_offset(vv, water)
    assert r["best_shift_px"] == (2, 1)
    assert not r["within_one_pixel"]
