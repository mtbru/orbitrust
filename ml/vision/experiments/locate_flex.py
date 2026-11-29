"""Phase 1: find the Flex electronics plant in Mukachevo via OSM.

Strategy:
  1. Name search — any way/relation in Mukachevo tagged Flex / Флекс.
  2. Fallback — list the largest industrial polygons in town so the user can pick.

Coordinates are never invented: everything is derived from OSM Overpass.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import geopandas as gpd
import requests
from shapely.geometry import MultiPolygon, Polygon, mapping, shape

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
# Overpass blocks the default python-requests UA with 406; it wants a named caller.
HEADERS = {"User-Agent": "cassini-hackathon/0.1 (contact: local)"}
OUT_DIR = Path("data/labels")

# UTM 34N covers western Ukraine; used only for area/buffer calcs.
UTM_CRS = "EPSG:32634"
WGS84 = "EPSG:4326"


def overpass(query: str, retries: int = 3) -> dict:
    for attempt in range(retries):
        r = requests.post(
            OVERPASS_URL, data={"data": query}, headers=HEADERS, timeout=120
        )
        if r.ok:
            return r.json()
        # Overpass is flaky; back off and retry on 429/504.
        time.sleep(5 * (attempt + 1))
    r.raise_for_status()
    return {}


def _way_polygon(elem: dict) -> Polygon | None:
    coords = [(p["lon"], p["lat"]) for p in elem.get("geometry", [])]
    if len(coords) < 4 or coords[0] != coords[-1]:
        return None
    return Polygon(coords)


def _relation_polygon(elem: dict) -> Polygon | MultiPolygon | None:
    outers: list[Polygon] = []
    inners: list[Polygon] = []
    for m in elem.get("members", []):
        if m.get("type") != "way":
            continue
        coords = [(p["lon"], p["lat"]) for p in m.get("geometry", [])]
        if len(coords) < 4:
            continue
        if coords[0] != coords[-1]:
            coords.append(coords[0])
        poly = Polygon(coords)
        (outers if m.get("role") == "outer" else inners).append(poly)
    if not outers:
        return None
    if len(outers) == 1:
        return outers[0]
    return MultiPolygon(outers)


def elements_to_gdf(elements: list[dict]) -> gpd.GeoDataFrame:
    rows = []
    for e in elements:
        geom = _way_polygon(e) if e["type"] == "way" else _relation_polygon(e)
        if geom is None:
            continue
        rows.append(
            {
                "osm_type": e["type"],
                "osm_id": e["id"],
                "name": e.get("tags", {}).get("name", ""),
                "name_en": e.get("tags", {}).get("name:en", ""),
                "operator": e.get("tags", {}).get("operator", ""),
                "landuse": e.get("tags", {}).get("landuse", ""),
                "building": e.get("tags", {}).get("building", ""),
                "industrial": e.get("tags", {}).get("industrial", ""),
                "geometry": geom,
            }
        )
    if not rows:
        return gpd.GeoDataFrame(
            {"geometry": gpd.GeoSeries([], crs=WGS84)}, crs=WGS84
        )
    gdf = gpd.GeoDataFrame(rows, crs=WGS84)
    gdf["area_m2"] = gdf.to_crs(UTM_CRS).geometry.area.round().astype(int)
    return gdf


# Mukachevo city boundary = OSM relation 2283083 (admin_level=9).
# Overpass area IDs are relation_id + 3_600_000_000.
MUKACHEVO_AREA_ID = 3_600_000_000 + 2_283_083


def search_named_flex() -> gpd.GeoDataFrame:
    """Look for any Mukachevo feature whose name contains Flex / Флекс."""
    # Also search a broad bbox around the city, because the plant sometimes
    # sits just outside the strict admin polygon (industrial parks often do).
    q = f"""
    [out:json][timeout:60];
    (
      area({MUKACHEVO_AREA_ID})->.a;
      way(area.a)["name"~"[Фф]лекс|[Ff]lex",i];
      way(area.a)["name:en"~"flex",i];
      way(area.a)["operator"~"flex",i];
      way(area.a)["brand"~"flex",i];
      relation(area.a)["name"~"[Фф]лекс|[Ff]lex",i];
      // broader ~10 km bbox around Mukachevo
      way["name"~"[Фф]лекс|[Ff]lex",i](48.38,22.60,48.50,22.85);
      way["operator"~"flex",i](48.38,22.60,48.50,22.85);
      relation["name"~"[Фф]лекс|[Ff]lex",i](48.38,22.60,48.50,22.85);
    );
    out geom tags;
    """
    return elements_to_gdf(overpass(q).get("elements", []))


def list_industrial(min_area_m2: int = 5_000) -> gpd.GeoDataFrame:
    """All industrial landuses / large non-residential buildings in Mukachevo."""
    q = f"""
    [out:json][timeout:90];
    area({MUKACHEVO_AREA_ID})->.a;
    (
      way(area.a)[landuse=industrial];
      relation(area.a)[landuse=industrial];
      way(area.a)[building=industrial];
      way(area.a)[building=warehouse];
      way(area.a)[building=factory];
      way(area.a)[building=manufacture];
    );
    out geom tags;
    """
    gdf = elements_to_gdf(overpass(q).get("elements", []))
    if gdf.empty:
        return gdf
    return gdf[gdf["area_m2"] >= min_area_m2].sort_values("area_m2", ascending=False)


def save_candidate(gdf: gpd.GeoDataFrame, out_path: Path) -> dict:
    """Save a single-feature footprint + a 500 m buffered bbox in WGS84."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    gdf = gdf.to_crs(WGS84)
    gdf.to_file(out_path, driver="GeoJSON")

    # Buffer in UTM metres, reproject back.
    buffered = gdf.to_crs(UTM_CRS).buffer(500).to_crs(WGS84)
    minx, miny, maxx, maxy = buffered.total_bounds
    bbox = {"type": "bbox_500m", "bbox_wgs84": [minx, miny, maxx, maxy]}
    (out_path.parent / (out_path.stem + "_bbox.json")).write_text(
        json.dumps(bbox, indent=2)
    )
    return bbox


def main() -> None:
    print("Searching OSM for Flex/Флекс in Mukachevo...")
    named = search_named_flex()
    if not named.empty:
        print(f"Found {len(named)} named match(es):")
        for _, row in named.iterrows():
            print(
                f"  {row.osm_type} {row.osm_id}  name={row['name']!r}  "
                f"name:en={row['name_en']!r}  op={row.operator!r}  "
                f"area={row.area_m2} m^2"
            )
        out = OUT_DIR / "flex_mukachevo.geojson"
        bbox = save_candidate(named, out)
        print(f"\nSaved footprint -> {out}")
        print(f"Saved 500 m bbox -> {out.parent / (out.stem + '_bbox.json')}: {bbox['bbox_wgs84']}")
    else:
        print("No named Flex/Флекс match. Falling back to largest industrial polygons.\n")
        ind = list_industrial()
        if ind.empty:
            print("No industrial polygons found. Check Mukachevo admin boundary tags.")
            return
        print(f"Top {min(10, len(ind))} industrial polygons by area:")
        for i, (_, row) in enumerate(ind.head(10).iterrows(), 1):
            name = row["name"] or row["name_en"] or "(unnamed)"
            tags = row["landuse"] or row["building"] or row["industrial"]
            print(f"  [{i}] {row.osm_type} {row.osm_id}  {name!r}  tag={tags}  area={row.area_m2:,} m^2")
        out = OUT_DIR / "mukachevo_industrial_candidates.geojson"
        out.parent.mkdir(parents=True, exist_ok=True)
        ind.to_file(out, driver="GeoJSON")
        print(f"\nSaved all candidates -> {out}")


if __name__ == "__main__":
    main()
