"""Unattended data preparation: pass lists, outlines, labels, pixel
tables and rasters.

    # boxes, pass lists, unit forecast (no rasters)
    python -m orbitrust.data.prepare plan
    python -m orbitrust.data.prepare run [--max-pu 3000] \
        [--only AREA ...]

Areas: the five sites (2 km boxes, 16 months before to 60 days after the
date) and, per calibration city, ten label-dense 2 km cells plus one
control box more than 2 km outside the hull of the labels (Sentinel-1A
only). Everything is cached under `cache/`; a rerun fetches only what is
missing. Logs: `cache/logs/prepare.log` and
`cache/logs/fetch_summary.json`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from shapely.geometry import Point

from . import catalog, config, fetch, labels
from . import footprints as fp
from .grid import Grid, to_crs
from .sites import CALIBRATION, EXTRA_CONTROLS, SITES

BUFFER_M = 10.0
CONTROL_MIN_DIST_M = 200.0


@dataclass
class Area:
    name: str
    kind: str  # "site" | "cell" | "control"
    grid: Grid
    start: datetime
    end: datetime
    platforms: tuple[str, ...] | None
    meta: dict

    @property
    def dir(self) -> Path:
        return config.CACHE_DIR / "sites" / self.name


def _log(msg: str) -> None:
    line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    path = config.CACHE_DIR / "logs" / "prepare.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        f.write(line + "\n")


def calibration_areas() -> list[Area]:
    """Ten dense cells and one control box per calibration city
    (deterministic; cached).
    """
    out = []
    for ca in CALIBRATION:
        cache = config.CACHE_DIR / "sites" / f"{ca.name}_layout.json"
        if cache.exists():
            layout = json.loads(cache.read_text())
        else:
            pts = labels.load(ca.aoi)
            target = [p for p in pts if p["damage"] in labels.DESTROYED_OR_SEVERE]
            if ca.name == "mariupol":
                target = [p for p in target if p.get("prev_damage") == 6
                          and str(p.get("prev_date", "")).startswith("2022-03-14")]
            cells = labels.dense_cells(target, ca.n_cells, prefix=f"{ca.name}_cell")
            epsg = cells[0].grid.epsg
            hull = labels.hull_utm(pts, epsg)
            cands = labels.control_candidates(hull, epsg, max_gap_m=5000, step_m=2000)
            counts = fp.building_counts([c.polygon_wgs84().bounds for c in cands])
            best = max(range(len(cands)), key=lambda i: counts[i])
            layout = {
                "cells": [{"name": c.name, "grid": c.grid.to_dict(), "n_target_labels": c.n_target}
                          for c in cells],
                "control": {"name": f"{ca.name}_control", "grid": cands[best].to_dict(),
                            "osm_buildings": counts[best],
                            "distance_to_label_hull_m": cands[best].polygon().distance(hull)},
                "label_hull_utm_wkt": hull.wkt,
                "target_rule": "damage in {1,2}" + (" and prev_damage=6 on 2022-03-14"
                                                    if ca.name == "mariupol" else ""),
                "bracket_note": ca.bracket_note,
            }
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(layout, indent=1))
        for c in layout["cells"]:
            out.append(Area(c["name"], "cell", Grid.from_dict(c["grid"]), ca.start, ca.end,
                            ca.platforms, {"aoi": ca.aoi, "n_target_labels": c["n_target_labels"],
                                           "bracket_note": ca.bracket_note}))
        c = layout["control"]
        out.append(Area(c["name"], "control", Grid.from_dict(c["grid"]), ca.start, ca.end,
                        ca.platforms, {"aoi": ca.aoi, "osm_buildings": c["osm_buildings"],
                                       "distance_to_label_hull_m": c["distance_to_label_hull_m"]}))
    return out


def all_areas() -> list[Area]:
    sites = [Area(s.name, "site", s.grid, *s.window(), None,
                  {"lon": s.lon, "lat": s.lat, "event_date": s.event_date.isoformat(),
                   "osm_id": s.osm_id, "note": s.note, "osm_date": s.osm_date}) for s in SITES]
    cal = {c.name: c for c in CALIBRATION}
    extra = [Area(x.name, "control", x.grid, cal[x.calibration].start, cal[x.calibration].end,
                  cal[x.calibration].platforms,
                  {"lon": x.lon, "lat": x.lat, "tracks": list(x.tracks), "note": x.note})
             for x in EXTRA_CONTROLS]
    return sites + calibration_areas() + extra


def area_passes(a: Area) -> list[catalog.Pass]:
    path = a.dir / "passes.json"
    if path.exists():
        return catalog.load(path)
    ps = catalog.passes(a.grid.polygon_wgs84(), a.start, a.end, platforms=a.platforms)
    if a.meta.get("tracks"):
        ps = [p for p in ps if p.track in a.meta["tracks"]]
    a.dir.mkdir(parents=True, exist_ok=True)
    catalog.save(ps, path)
    return ps


def _site_target(a: Area, blds: list[dict], pt) -> tuple[dict, str]:
    """
    The site's outline: the named OSM element if it is a building;
    if it is an area (e.g. a fenced yard), the largest building inside
    it; else the outline nearest to the point.
    """
    osm_id = a.meta.get("osm_id")
    if osm_id and a.meta.get("osm_date"):
        el = fp.element(osm_id, at=a.meta["osm_date"])
        if el is None:
            raise RuntimeError(f"{osm_id} not in OSM as of {a.meta['osm_date']}")
        el = fp.to_utm([el], a.grid.epsg)[0]
        blds[:] = [b for b in blds if b["osm_id"] != osm_id] + [el]
        return el, f"OSM history as of {a.meta['osm_date']}"
    named = [b for b in blds if b["osm_id"] == osm_id]
    if named:
        return named[0], "named outline"
    el = fp.element(osm_id) if osm_id else None
    if el is not None:
        el = fp.to_utm([el], a.grid.epsg)[0]
        inside = [b for b in blds if el["geometry_utm"].contains(b["geometry_utm"].centroid)]
        if inside:
            return (max(inside, key=lambda b: b["area_m2"]),
                    f"largest building inside {osm_id}")
        blds.append(el)
        return el, f"named element {osm_id} (not tagged as a building)"
    nearest = min(blds, key=lambda b: b["geometry_utm"].distance(pt))
    return nearest, "nearest outline to the point"


def prepare_footprints(a: Area) -> dict:
    """Outlines, roles, pixel table and (cells) label matches; skipped
    if already done.
    """
    done = a.dir / "footprints.json"
    if done.exists():
        return json.loads(done.read_text())
    blds = fp.to_utm(fp.buildings_in_box(a.grid.polygon_wgs84().bounds), a.grid.epsg)
    summary: dict = {"n_buildings": len(blds), "buffer_m": BUFFER_M}
    if a.kind == "site":
        pt = to_crs(Point(a.meta["lon"], a.meta["lat"]), 4326, a.grid.epsg)
        target, how = _site_target(a, blds, pt)
        for b in blds:
            d = b["geometry_utm"].distance(target["geometry_utm"])
            b["role"] = ("target" if b is target
                         else ("control" if d > CONTROL_MIN_DIST_M else "near"))
        summary |= {"target_osm_id": target["osm_id"], "target_area_m2": target["area_m2"],
                    "target_from": how,
                    "n_controls": sum(b["role"] == "control" for b in blds)}
    else:
        for b in blds:
            b["role"] = a.kind
    if a.kind == "cell":
        cell_poly = a.grid.polygon_wgs84()
        pts = [p for p in labels.load(a.meta["aoi"])
               if cell_poly.contains(Point(p["lon"], p["lat"]))]
        matches = labels.match_to_buildings(pts, blds, a.grid.epsg, max_dist_m=10.0)
        (a.dir / "labels.json").write_text(json.dumps(matches))
        hit = [m for m in matches if m["osm_id"]]
        summary |= {"n_labels": len(matches), "n_labels_matched_10m": len(hit),
                    "n_labels_class12": sum(m["damage"] in (1, 2) for m in matches),
                    "n_labels_class12_matched": sum(m["damage"] in (1, 2) for m in hit)}
    table = fp.pixel_table(a.grid, [b["geometry_utm"] for b in blds], BUFFER_M)
    fp.save_buildings(a.dir / "buildings.geojson", blds)
    fp.save_pixel_table(a.dir / "pixels.npz", [b["osm_id"] for b in blds], table)
    summary["pixels_per_building_median"] = (sorted(len(t) for t in table)[len(table) // 2]
                                             if table else 0)
    done.write_text(json.dumps(summary, indent=1))
    return summary


def plan(areas: list[Area]) -> tuple[list[tuple[Area, list[catalog.Pass]]], float, int]:
    rows, total_pu, total_req = [], 0.0, 0
    for a in areas:
        ps = area_passes(a)
        todo = [p for p in ps if not fetch.is_cached(config.CACHE_DIR / "rasters" / a.name, p)]
        pu = len(todo) * fetch.pu_estimate(a.grid)
        total_pu += pu
        total_req += len(todo)
        a.dir.mkdir(parents=True, exist_ok=True)
        (a.dir / "area.json").write_text(json.dumps(
            {"name": a.name, "kind": a.kind, "grid": a.grid.to_dict(),
             "start": catalog.iso(a.start), "end": catalog.iso(a.end),
             "platforms": a.platforms, "meta": a.meta}, indent=1))
        tracks = sorted({p.track for p in ps})
        _log(f"plan {a.name}: {len(ps)} passes ({len(todo)} to fetch), tracks {','.join(tracks)}, "
             f"platforms {','.join(sorted({p.platform for p in ps}))}, ~{pu:.1f} PU")
        rows.append((a, ps))
    _log(f"forecast: {total_req} requests, ~{total_pu:.0f} PU")
    return rows, total_pu, total_req


def run(areas: list[Area], max_pu: float) -> int:
    rows, total_pu, _ = plan(areas)
    if total_pu > max_pu:
        _log(f"ABORT: forecast {total_pu:.0f} PU above limit {max_pu:.0f}")
        return 2
    fetcher = fetch.Fetcher()
    summary_path = config.CACHE_DIR / "logs" / "fetch_summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    status = 0
    for a, ps in rows:
        try:
            fs = prepare_footprints(a)
            _log(f"footprints {a.name}: {json.dumps(fs)}")
        except Exception as e:  # noqa: BLE001 - outlines can be redone later
            _log(f"footprints {a.name} FAILED: {e}")
        t0 = time.time()
        try:
            res = fetch.fetch_area(a.name, a.grid, ps, fetcher, log=_log)
        except fetch.QuotaError as e:
            _log(f"QUOTA stop at {a.name}: {e}")
            status = 3
            break
        prev = summary.get(a.name, {})
        summary[a.name] = {"passes": len(ps), "fetched": res.fetched, "skipped": res.skipped,
                           "failed": res.failed, "pu": round(res.pu, 3),
                           "pu_total": round(prev.get("pu_total", 0) + res.pu, 3),
                           "errors": res.errors[:20],
                           "updated": datetime.now().isoformat(timespec="seconds")}
        summary_path.write_text(json.dumps(summary, indent=1))
        _log(f"fetch {a.name}: fetched {res.fetched}, skipped {res.skipped}, failed {res.failed}, "
             f"{res.pu:.2f} PU, {time.time() - t0:.0f} s")
    _log(f"run done: {fetcher.requests_sent} requests, {fetcher.pu_spent:.1f} PU this run")
    return status


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["plan", "run", "backfill"])
    ap.add_argument("--max-pu", type=float, default=3000.0)
    ap.add_argument("--only", nargs="*", help="area names or prefixes")
    a = ap.parse_args(argv)
    areas = all_areas()
    if a.only:
        areas = [x for x in areas if any(x.name.startswith(o) for o in a.only)]
    if a.cmd == "plan":
        plan(areas)
        return 0
    if a.cmd == "backfill":
        n = 0
        for x in areas:
            for tif in sorted((config.CACHE_DIR / "rasters" / x.name).glob("*_S1*.tif")):
                n += fetch.backfill_sidecar(tif)
        _log(f"backfill: {n} sidecars completed")
        return 0
    return run(areas, a.max_pu)


if __name__ == "__main__":
    sys.exit(main())
