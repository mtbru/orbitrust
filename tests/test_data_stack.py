import json
from datetime import UTC, datetime

import numpy as np
import tifffile

from orbitrust.data import config, stack
from orbitrust.data.catalog import Pass
from orbitrust.data.grid import Grid


def _write(area_dir, p: Pass, value: float, orbits: int = 1):
    a = np.full((4, 4, 2), value, np.float32)
    tifffile.imwrite(area_dir / f"{p.key}.tif", a)
    meta = {"pass": p.to_dict(), "orbits_in_window": orbits}
    (area_dir / f"{p.key}.json").write_text(json.dumps(meta))


def test_load_stack_orders_and_flags(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)
    d = tmp_path / "rasters" / "x"
    d.mkdir(parents=True)
    (d / "grid.json").write_text(json.dumps(Grid(32637, 0, 0, 40, 40).to_dict()))
    t1 = datetime(2024, 5, 29, 15, 29, tzinfo=UTC)
    t0 = datetime(2024, 5, 24, 15, 21, tzinfo=UTC)
    p1 = Pass("S1A", 116, "ascending", t1, t1, 1, "AA")
    p0 = Pass("S1A", 43, "ascending", t0, t0, 2, "BB")
    _write(d, p1, 0.2)
    _write(d, p0, 0.1)
    s = stack.load_stack("x", normal_before=datetime(2024, 5, 25, tzinfo=UTC))
    assert s.times == [t0, t1]
    assert s.groups == ["S1A-43", "S1A-116"]
    assert s.normal == [True, False]
    assert s.vv.shape == (2, 4, 4) and s.vh.shape == (2, 4, 4)
    assert np.allclose(s.vv[0], 0.1)
    assert stack.area_grid("x").shape == (4, 4)


def test_load_stack_skips_empty_passes(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)
    d = tmp_path / "rasters" / "x"
    d.mkdir(parents=True)
    t0 = datetime(2024, 5, 24, 15, 21, tzinfo=UTC)
    t1 = datetime(2024, 5, 29, 15, 29, tzinfo=UTC)
    _write(d, Pass("S1A", 43, "ascending", t0, t0, 1, "AA"), 0.1)
    _write(d, Pass("S1A", 116, "ascending", t1, t1, 2, "BB"), np.nan, orbits=0)
    assert len(stack.cached_passes("x")) == 1
    assert len(stack.cached_passes("x", include_empty=True)) == 2
    assert stack.load_stack("x", normal_before=t1).groups == ["S1A-43"]


def test_backfill_sidecar_adds_hash_and_request(tmp_path):
    from orbitrust.data import fetch

    t = datetime(2024, 5, 24, 15, 21, tzinfo=UTC)
    p = Pass("S1A", 43, "ascending", t, t, 1, "AA")
    _write(tmp_path, p, 0.1)
    meta = tmp_path / f"{p.key}.json"
    meta.write_text(json.dumps({"pass": p.to_dict(), "grid": Grid(32637, 0, 0, 40, 40).to_dict()}))
    assert fetch.backfill_sidecar(tmp_path / f"{p.key}.tif")
    m = json.loads(meta.read_text())
    assert len(m["tif_sha256"]) == 64
    assert m["request"]["output"]["width"] == 4
    assert not fetch.backfill_sidecar(tmp_path / f"{p.key}.tif")
