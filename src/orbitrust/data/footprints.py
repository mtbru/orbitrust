"""Building outlines from OpenStreetMap (Overpass) and the
building-to-pixel table.

Outlines: OSM `building=*` ways and multipolygon relations inside a WGS
84 box. Pixel table: for each building, the grid pixels whose centres
fall inside the outline buffered by `buffer_m` (radar wall returns are
displaced toward the sensor).
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import requests
import shapely
from shapely.geometry import LineString, Polygon, mapping, shape
from shapely.ops import polygonize, unary_union

from . import config
from .grid import Grid, to_crs

OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
MIN_AREA_M2 = 50.0


def overpass(query: str, timeout: int = 180) -> dict:
    """Run an Overpass QL query (`[out:json]` expected), trying several
    mirrors.
    """
    last = None
    for url in OVERPASS_MIRRORS:
        for _attempt in range(2):
            try:
                r = requests.post(url, data={"data": query}, timeout=timeout,
                                  headers={"User-Agent": config.USER_AGENT})
                if r.status_code == 200 and r.text.lstrip().startswith("{"):
                    data = r.json()
                    if "remark" in data and not data.get("elements"):
                        last = f"{url}: {data['remark'][:200]}"
                        break
                    return data
                last = f"{url}: HTTP {r.status_code}"
            except requests.RequestException as e:
                last = f"{url}: {e}"
            time.sleep(5)
    raise RuntimeError(f"all Overpass mirrors failed; last: {last}")


def _ring(nodes: list[dict]) -> list[tuple[float, float]]:
    return [(n["lon"], n["lat"]) for n in nodes]


def _relation_polygon(rel: dict):
    outers = [LineString(_ring(m["geometry"])) for m in rel.get("members", [])
              if m.get("type") == "way" and m.get("role") == "outer" and m.get("geometry")]
    inners = [LineString(_ring(m["geometry"])) for m in rel.get("members", [])
              if m.get("type") == "way" and m.get("role") == "inner" and m.get("geometry")]
    if not outers:
        return None
    outer = unary_union(list(polygonize(unary_union(outers))))
    if inners:
        outer = outer.difference(unary_union(list(polygonize(unary_union(inners)))))
    return outer if not outer.is_empty else None


def osm_polygons(elements: list[dict]) -> list[dict]:
    """Overpass `out geom` elements -> [{'osm_id', 'tags',
    'geometry'(WGS 84 shapely)}].
    """
    out = []
    for el in elements:
        geom = None
        if el["type"] == "way" and el.get("geometry") and len(el["geometry"]) >= 4:
            ring = _ring(el["geometry"])
            if ring[0] == ring[-1]:
                geom = Polygon(ring)
        elif el["type"] == "relation":
            geom = _relation_polygon(el)
        if geom is None:
            continue
        if not geom.is_valid:
            geom = geom.buffer(0)
        if geom.is_empty:
            continue
        out.append({"osm_id": f"{el['type']}/{el['id']}", "tags": el.get("tags", {}),
                    "geometry": geom})
    return out


# Lifecycle prefixes keep destroyed or abandoned buildings in OSM, such
# as the Amstor mall in Kremenchuk (abandoned:building=yes).
BUILDING_KEYS = (
    "^(building|abandoned:building|ruins:building"
    "|destroyed:building|demolished:building)$"
)


def buildings_in_box(bbox_wgs84: tuple[float, float, float, float]) -> list[dict]:
    """
    OSM buildings (ways and multipolygon relations) intersecting
    (W, S, E, N), including lifecycle-prefixed building tags.
    """
    w, s, e, n = bbox_wgs84
    k = f'[~"{BUILDING_KEYS}"~"."]'
    q = (f"[out:json][timeout:170];(way{k}({s},{w},{n},{e});"
         f"relation{k}[\"type\"=\"multipolygon\"]({s},{w},{n},{e}););out geom;")
    return osm_polygons(overpass(q)["elements"])


def element(osm_id: str, at: str | None = None) -> dict | None:
    """
    One OSM way or relation by id ("way/123") with geometry and
    tags; `at` (ISO UTC time) reads it from the OSM history as of then.
    """
    kind, num = osm_id.split("/")
    when = f'[date:"{at}"]' if at else ""
    q = f"[out:json][timeout:60]{when};{kind}({num});out geom;"
    polys = osm_polygons(overpass(q)["elements"])
    return polys[0] if polys else None


def water_in_box(bbox_wgs84: tuple[float, float, float, float]) -> list[dict]:
    w, s, e, n = bbox_wgs84
    q = (f"[out:json][timeout:170];(way[\"natural\"=\"water\"]({s},{w},{n},{e});"
         f"relation[\"natural\"=\"water\"]({s},{w},{n},{e});"
         f"way[\"waterway\"=\"riverbank\"]({s},{w},{n},{e}););out geom;")
    return osm_polygons(overpass(q)["elements"])


def to_utm(polys: list[dict], epsg: int) -> list[dict]:
    """Add 'geometry_utm' and 'area_m2'; drop outlines under
    MIN_AREA_M2.
    """
    out = []
    for p in polys:
        g = to_crs(p["geometry"], 4326, epsg)
        if g.area >= MIN_AREA_M2:
            out.append(p | {"geometry_utm": g, "area_m2": float(g.area)})
    return out


def pixel_table(grid: Grid, geoms_utm: list, buffer_m: float = 10.0) -> list[np.ndarray]:
    """Per geometry: flat pixel indices (row * width + col) whose
    centres lie in the buffered outline.
    """
    xs, ys = grid.pixel_centres()
    xx, yy = np.meshgrid(xs, ys)
    pts = shapely.points(xx.ravel(), yy.ravel())
    tree = shapely.STRtree(pts)
    out = []
    for g in geoms_utm:
        gb = g.buffer(buffer_m) if buffer_m else g
        idx = tree.query(gb, predicate="contains")
        out.append(np.sort(idx).astype(np.int32))
    return out


def save_buildings(path: Path, polys: list[dict]) -> None:
    feats = [{"type": "Feature", "geometry": mapping(p["geometry"]),
              "properties": {"osm_id": p["osm_id"], "area_m2": round(p.get("area_m2", 0.0), 1),
                             **{k: v for k, v in p.items()
                                if k not in ("geometry", "geometry_utm", "tags", "osm_id",
                                             "area_m2")},
                             "building": p["tags"].get("building"), "name": p["tags"].get("name")}}
             for p in polys]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))


def load_buildings(path: Path, epsg: int) -> list[dict]:
    feats = json.loads(Path(path).read_text())["features"]
    out = []
    for f in feats:
        g = shape(f["geometry"])
        out.append(dict(f["properties"], geometry=g, geometry_utm=to_crs(g, 4326, epsg)))
    return out


def save_pixel_table(path: Path, ids: list[str], table: list[np.ndarray]) -> None:
    """npz with `ids`, concatenated `pixels` and `offsets` (CSR layout).
    """
    offsets = np.cumsum([0] + [len(t) for t in table]).astype(np.int64)
    pixels = np.concatenate(table) if table else np.zeros(0, np.int32)
    np.savez_compressed(path, ids=np.array(ids), pixels=pixels, offsets=offsets)


def building_counts(bboxes_wgs84: list[tuple[float, float, float, float]]) -> list[int]:
    """Number of OSM building ways per (W, S, E, N) box, in one Overpass
    request.
    """
    parts = "".join(f"way[\"building\"]({s},{w},{n},{e});out count;"
                    for w, s, e, n in bboxes_wgs84)
    data = overpass(f"[out:json][timeout:170];{parts}")
    counts = [int(el["tags"]["ways"]) for el in data["elements"] if el.get("type") == "count"]
    if len(counts) != len(bboxes_wgs84):
        raise RuntimeError(f"expected {len(bboxes_wgs84)} counts, got {len(counts)}")
    return counts
