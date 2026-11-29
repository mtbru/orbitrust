"""
Building outlines from an OpenStreetMap buildings GeoPackage.

The file is the HOT/oex export of Ukraine (ODbL), named by the
environment variable ORBITRUST_BUILDINGS; it has a spatial index, so a
small map area reads in well under a second.

Destroyed buildings often leave the export (OSM re-tags them as
abandoned or ruins), so an outline can also come from live OSM by id.
Where the file has no building (outside Ukraine, or no file at all),
outlines come from live OSM through the Overpass API: cached on disk,
one query per point or per 0.01 degree tile (without a file: one per
map view, read_area_overpass), with our User-Agent, the public
instances asked in turn within OVERPASS_BUDGET_S (overpass-api.de:
under 10,000 queries and 1 GB a day; overpass.private.coffee: free,
"share resources fairly"; both read on 28 Nov 2026).
ORBITRUST_OSM_LIVE=0 turns it off.

Outlines with an excluded tag (military, energy, transport,
communication) are marked, and the service refuses them.

A place chosen in the address search names its OSM way or relation;
its outline comes from the file, else from Nominatim's lookup by id
(one request per choice, cached on disk, our User-Agent, at most one a
second, within NOMINATIM_BUDGET_S), else from the point as above.
"""

import json
import math
import threading
import time

import geopandas as gpd
import httpx
import pyogrio
import numpy as np
from shapely.geometry import box, mapping, shape, Point, Polygon

from orbitrust.config import settings
from orbitrust import cells, config

TAG_FIELDS = ["building", "name", "name_en", "building_levels", "building_materials", "office"]
SEARCH_DEG = 0.003
NEAREST_M = 30
# Instances in order; none run by a party to the war, as the queries
# carry the places of claims. overpass.osm.ch is left out: it answers
# with an empty list outside Switzerland (28 Nov 2026), which would
# read as "no building here".
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
OVERPASS_AGENT = "orbitrust-hackathon-demo/0.1"
OVERPASS_MAX_FEATURES = 400
OVERPASS_CONNECT_S = 2
OVERPASS_BUDGET_S = 3
OVERPASS_PAUSE_S = 300
AROUND_M = 80
TILE_DEG = 0.01
MAX_TILES = 4
# Until when (epoch seconds) Overpass counts as down.
overpass_down = [0.0]
NOMINATIM_LOOKUP_URL = "https://nominatim.openstreetmap.org/lookup"
NOMINATIM_BUDGET_S = 3
NOMINATIM_PAUSE_S = 1.1
OSM_TYPES = {"way": "W", "relation": "R"}
OSM_TAG_NAMES = {"building:levels": "building_levels", "building:material": "building_materials"}
nominatim_lock = threading.Lock()
nominatim_last = [0.0]


def source():
    path = settings().buildings
    if path is None or not path.exists():
        raise RuntimeError("set ORBITRUST_BUILDINGS to the OpenStreetMap buildings GeoPackage")
    return path


def read_area_overpass(bbox, limit=None):
    """
    Outlines from live OSM when ORBITRUST_BUILDINGS is not set.

    Each box is cached under ORBITRUST_CACHE/osm_bbox, so the shared
    public Overpass servers see a view only once.
    """
    west, south, east, north = bbox
    cap = min(limit or OVERPASS_MAX_FEATURES, OVERPASS_MAX_FEATURES)
    key = f"{west:.5f}_{south:.5f}_{east:.5f}_{north:.5f}_l{cap}"
    path = settings().cache / "osm_bbox" / f"{key}.geojson"
    if path.exists():
        return gpd.read_file(path)

    query = (
        f"[out:json][timeout:60];"
        f"way[building]({south:.6f},{west:.6f},{north:.6f},{east:.6f});"
        f"out tags geom {cap};"
    )
    reply = overpass_post(query)

    rows = []
    for element in reply.get("elements", []):
        coords = [[point["lon"], point["lat"]] for point in element.get("geometry", [])]
        if len(coords) < 3:
            continue
        if coords[0] != coords[-1]:
            coords.append(coords[0])
        tags = element.get("tags", {})
        rows.append(
            {
                "id": f"way/{element['id']}",
                **{field: tags.get(field) for field in TAG_FIELDS},
                "geometry": Polygon(coords),
            }
        )
    if not rows:
        columns = ["id", *TAG_FIELDS, "geometry"]
        return gpd.GeoDataFrame(columns=columns, geometry="geometry", crs="EPSG:4326")

    frame = gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")
    frame = frame[frame.geometry.notna() & frame.geom_type.isin(["Polygon", "MultiPolygon"])]
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_file(path, driver="GeoJSON")
    return frame


def has_file():
    path = settings().buildings
    return path is not None and path.exists()


def read_area(bbox, limit=None):
    """
    Outlines whose box meets a [west, south, east, north] box: from the
    outline file, or from live OSM when there is none (and
    ORBITRUST_OSM_LIVE is on).
    """
    path = settings().buildings
    if not has_file():
        if not settings().osm_live:
            source()
        return read_area_overpass(bbox, limit)
    frame = pyogrio.read_dataframe(path, bbox=tuple(bbox), max_features=limit)
    return frame[frame.geometry.notna() & frame.geom_type.isin(["Polygon", "MultiPolygon"])]


def excluded_reason(tags):
    """Why an outline is excluded, or None."""
    for key, value in config.EXCLUDED_OSM_TAGS:
        found = tags.get(key)
        if found is not None and (value is None or found == value):
            return f"excluded: {key}={found} (energy, military, transport or communication)"
    return None


def describe(row):
    """One outline as the fields of the Footprint contract."""
    geometry = row.geometry
    centre = geometry.representative_point()
    chip = cells.chip_around(centre.x, centre.y)
    tags = {
        name: str(row[name])
        for name in TAG_FIELDS
        if name in row and row[name] is not None and str(row[name]) not in ["", "nan", "None"]
    }
    reason = excluded_reason(tags)
    return {
        "building_id": str(row["id"]),
        "area_m2": round(cells.area_m2(mapping(geometry), chip), 1),
        "centroid": {"lat": centre.y, "lon": centre.x},
        "tags": tags,
        "footprint": mapping(geometry),
        "excluded": reason is not None,
        "excluded_reason": reason,
    }


def pick(rows, lon, lat):
    """The smallest outline under a point, or the nearest in 30 m."""
    if not rows:
        raise KeyError(f"no building near {lat:.5f}, {lon:.5f}")

    point = Point(lon, lat)
    inside = [row for row in rows if shape(row["footprint"]).contains(point)]
    if inside:
        return min(inside, key=lambda row: row["area_m2"])

    chip = cells.chip_around(lon, lat)
    here = cells.project(mapping(point), chip)
    distances = [cells.project(row["footprint"], chip).distance(here) for row in rows]
    nearest = int(np.argmin(distances))
    if distances[nearest] > NEAREST_M:
        raise KeyError(f"no building within {NEAREST_M} m of {lat:.5f}, {lon:.5f}")
    return rows[nearest]


def at_in_file(lon, lat):
    """The outline under a point in the outline file."""
    frame = read_area([lon - SEARCH_DEG, lat - SEARCH_DEG, lon + SEARCH_DEG, lat + SEARCH_DEG])
    return pick([describe(row) for _, row in frame.iterrows()], lon, lat)


def at(lon, lat):
    """
    The outline under a point, or the nearest one within 30 m: from the
    file, else from live OSM around the point. Without a file,
    read_area has asked live OSM already.
    """
    try:
        return at_in_file(lon, lat)
    except (KeyError, RuntimeError):
        if not settings().osm_live:
            raise
        if not has_file():
            raise KeyError(f"no building near {lat:.5f}, {lon:.5f}") from None
    try:
        rows = around_live(lon, lat)
    except RuntimeError:
        raise KeyError(f"no building near {lat:.5f}, {lon:.5f}") from None
    return pick(rows, lon, lat)


def by_id(building_id, lon, lat):
    """An outline by its OpenStreetMap id, searched near a point."""
    frame = read_area([lon - SEARCH_DEG, lat - SEARCH_DEG, lon + SEARCH_DEG, lat + SEARCH_DEG])
    found = frame[frame["id"].astype(str) == building_id]
    if found.empty:
        raise KeyError(f"{building_id} not found near {lat:.5f}, {lon:.5f}")
    return describe(found.iloc[0])


def in_bbox(bbox, limit=config.MAX_BUILDINGS_PER_AREA, min_area_m2=0):
    """Outlines in a map area, largest first; truncated at limit."""
    try:
        rows = [describe(row) for _, row in read_area(bbox).iterrows()]
    except RuntimeError:
        rows = []
    if not rows and settings().osm_live and has_file():
        try:
            rows = in_bbox_live(bbox)
        except RuntimeError:
            rows = []
    rows = [row for row in rows if row["area_m2"] >= min_area_m2]
    rows.sort(key=lambda row: row["area_m2"], reverse=True)
    return rows[:limit], len(rows) > limit


def overpass_post(query):
    """
    The answer of the first Overpass instance that gives one, within
    OVERPASS_BUDGET_S in all; after a failure no instance is asked for
    OVERPASS_PAUSE_S, so a lookup never waits on an unreachable service.
    """
    if time.time() < overpass_down[0]:
        raise RuntimeError("OpenStreetMap (Overpass) did not answer a moment ago")
    errors = []
    started = time.monotonic()
    with httpx.Client(headers={"User-Agent": OVERPASS_AGENT}) as client:
        for url in OVERPASS_URLS:
            left = OVERPASS_BUDGET_S - (time.monotonic() - started)
            if left <= 0.5:
                break
            timeout = httpx.Timeout(left, connect=min(OVERPASS_CONNECT_S, left))
            try:
                reply = client.post(url, data={"data": query}, timeout=timeout)
            except httpx.TransportError as error:
                errors.append(f"{url}: {type(error).__name__}")
                continue
            if reply.status_code == 200:
                return reply.json()
            errors.append(f"{url}: {reply.status_code}")
    overpass_down[0] = time.time() + OVERPASS_PAUSE_S
    raise RuntimeError(f"no Overpass instance answered: {'; '.join(errors) or 'no time left'}")


def from_element(element):
    """One Overpass way (out tags geom) as the Footprint fields."""
    ring = [[point["lon"], point["lat"]] for point in element["geometry"]]
    tags = element.get("tags", {})
    polygon = Polygon(ring)
    centre = polygon.representative_point()
    chip = cells.chip_around(centre.x, centre.y)
    reason = excluded_reason(tags)
    return {
        "building_id": f"way/{element['id']}",
        "area_m2": round(cells.area_m2(mapping(polygon), chip), 1),
        "centroid": {"lat": centre.y, "lon": centre.x},
        "tags": {key: str(value) for key, value in tags.items() if key in TAG_FIELDS + ["note"]},
        "footprint": mapping(polygon),
        "excluded": reason is not None,
        "excluded_reason": reason,
    }


def building_ways(query, path):
    """Closed building ways of an Overpass query, cached at path."""
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))

    elements = overpass_post(query).get("elements", [])
    rows = [
        from_element(element)
        for element in elements
        if element.get("type") == "way"
        and len(element.get("geometry", [])) >= 4
        and element["geometry"][0] == element["geometry"][-1]
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows), encoding="utf-8")
    return rows


def around_live(lon, lat):
    """Live OSM buildings within AROUND_M of a point (to 4 decimals)."""
    lat, lon = round(lat, 4), round(lon, 4)
    query = f'[out:json][timeout:30];way["building"](around:{AROUND_M},{lat},{lon});out tags geom;'
    path = settings().cache / "osm" / "around" / f"{lat:.4f}_{lon:.4f}.json"
    return building_ways(query, path)


def tiles(bbox):
    """The TILE_DEG tiles a [west, south, east, north] box meets."""
    west, south, east, north = (math.floor(value / TILE_DEG) for value in bbox)
    return [[x, y] for x in range(west, east + 1) for y in range(south, north + 1)]


def in_bbox_live(bbox):
    """Live OSM buildings in a small map area, by cached tiles."""
    found = tiles(bbox)
    if len(found) > MAX_TILES:
        return []

    rows = {}
    for x, y in found:
        south, west = round(y * TILE_DEG, 4), round(x * TILE_DEG, 4)
        north, east = round(south + TILE_DEG, 4), round(west + TILE_DEG, 4)
        area = f"{south},{west},{north},{east}"
        query = f'[out:json][timeout:60];way["building"]({area});out tags geom;'
        path = settings().cache / "osm" / "tiles" / f"{south:.4f}_{west:.4f}.json"
        for row in building_ways(query, path):
            rows[row["building_id"]] = row
    view = box(*bbox)
    return [row for row in rows.values() if view.intersects(shape(row["footprint"]))]


def from_overpass(osm_id):
    """
    An outline by its OSM id ("way/123") from the live Overpass API.

    Cached, because Overpass is a shared public service.
    """
    kind, number = osm_id.split("/")
    path = settings().cache / "osm" / f"{kind}_{number}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    if kind != "way":
        raise KeyError(f"{osm_id}: only ways are supported")

    query = f"[out:json][timeout:60];way({number});out tags geom;"
    reply = overpass_post(query)
    if not reply.get("elements"):
        raise KeyError(f"{osm_id} not found in OpenStreetMap")

    found = from_element(reply["elements"][0])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(found), encoding="utf-8")
    return found


def by_id_anywhere(osm_id, lon, lat):
    """An outline from the local file, otherwise from Overpass."""
    try:
        return by_id(osm_id, lon, lat)
    except KeyError:
        return from_overpass(osm_id)


def osm_parts(osm_id):
    """("way", 123) from "way/123"; KeyError for anything else."""
    kind, _, number = str(osm_id).partition("/")
    if kind not in OSM_TYPES or not number.isdigit():
        raise KeyError(f"{osm_id}: not an OpenStreetMap way or relation")
    return kind, int(number)


def from_feature(osm_id, feature):
    """A Nominatim lookup feature (GeoJSON) as the Footprint fields."""
    geometry = shape(feature["geometry"])
    if geometry.geom_type not in ["Polygon", "MultiPolygon"]:
        raise KeyError(f"{osm_id} has no outline ({geometry.geom_type})")
    props = feature.get("properties", {})
    tags = {str(key): str(value) for key, value in (props.get("extratags") or {}).items()}
    if props.get("category") and props.get("type"):
        tags.setdefault(props["category"], props["type"])
    if props.get("name"):
        tags.setdefault("name", props["name"])
    reason = excluded_reason(tags)
    centre = geometry.representative_point()
    chip = cells.chip_around(centre.x, centre.y)
    shown = {OSM_TAG_NAMES.get(key, key): value for key, value in tags.items()}
    return {
        "building_id": osm_id,
        "area_m2": round(cells.area_m2(mapping(geometry), chip), 1),
        "centroid": {"lat": centre.y, "lon": centre.x},
        "tags": {key: value for key, value in shown.items() if key in TAG_FIELDS},
        "footprint": mapping(geometry),
        "excluded": reason is not None,
        "excluded_reason": reason,
    }


def from_nominatim(osm_id):
    """
    The outline of an OSM way or relation from Nominatim's lookup.

    Cached on disk; at most one request a second (Nominatim's policy),
    answered or given up within NOMINATIM_BUDGET_S.
    """
    kind, number = osm_parts(osm_id)
    path = settings().cache / "osm" / f"{kind}_{number}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))

    with nominatim_lock:
        wait = nominatim_last[0] + NOMINATIM_PAUSE_S - time.time()
        if wait > 0:
            time.sleep(wait)
        nominatim_last[0] = time.time()
        params = {
            "osm_ids": f"{OSM_TYPES[kind]}{number}",
            "format": "geojson",
            "polygon_geojson": 1,
            "extratags": 1,
        }
        timeout = httpx.Timeout(NOMINATIM_BUDGET_S, connect=min(2, NOMINATIM_BUDGET_S))
        try:
            with httpx.Client(headers={"User-Agent": OVERPASS_AGENT}) as client:
                reply = client.get(NOMINATIM_LOOKUP_URL, params=params, timeout=timeout)
        except httpx.TransportError as error:
            message = f"{osm_id}: OpenStreetMap (Nominatim) did not answer: {error}"
            raise KeyError(message) from None
    if reply.status_code != 200:
        raise KeyError(f"{osm_id}: OpenStreetMap (Nominatim) answered {reply.status_code}")
    try:
        features = reply.json().get("features", [])
    except ValueError:
        raise KeyError(f"{osm_id}: OpenStreetMap (Nominatim) sent no JSON") from None
    if not features:
        raise KeyError(f"{osm_id} not found in OpenStreetMap")

    text = json.dumps(from_feature(osm_id, features[0]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return json.loads(text)


def chosen(osm_id, lon, lat):
    """
    The outline of a place chosen in the address search: by its OSM id
    from the file, else from Nominatim, else the outline at the point.
    """
    if has_file():
        try:
            return by_id(osm_id, lon, lat)
        except KeyError:
            pass
    if settings().osm_live:
        try:
            return from_nominatim(osm_id)
        except KeyError:
            pass
    return at(lon, lat)
