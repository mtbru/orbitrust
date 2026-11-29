"""Phase 1 confirmation plot: render the Flex parcel + inner buildings on a
satellite basemap so the user can verify the site before Phase 2.
"""
from __future__ import annotations

import json
from pathlib import Path

import folium
import geopandas as gpd

from src.locate_flex import UTM_CRS, WGS84, elements_to_gdf, overpass

OUT_MAP = Path("outputs/flex_mukachevo_confirm.html")
FOOTPRINT = Path("data/labels/flex_mukachevo.geojson")
BUILDINGS = Path("data/labels/flex_mukachevo_buildings.geojson")

ESRI_TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
ESRI_ATTR = "Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community"


def fetch_inner_buildings(parcel_way_id: int = 967236660) -> gpd.GeoDataFrame:
    """Get building polygons whose centroid falls inside the Flex parcel."""
    q = f"""
    [out:json][timeout:60];
    way({parcel_way_id});
    map_to_area->.p;
    (
      way(area.p)[building];
      relation(area.p)[building];
    );
    out geom tags;
    """
    return elements_to_gdf(overpass(q).get("elements", []))


def main() -> None:
    parcel = gpd.read_file(FOOTPRINT)
    print(f"Parcel: {len(parcel)} feature(s), total {parcel.to_crs(UTM_CRS).area.sum():,.0f} m^2")

    print("Fetching building footprints inside the parcel...")
    buildings = fetch_inner_buildings()
    print(f"Found {len(buildings)} inner buildings, total {buildings['area_m2'].sum():,} m^2")
    if len(buildings):
        buildings.to_file(BUILDINGS, driver="GeoJSON")
        print(f"Saved -> {BUILDINGS}")

    # Centre the map on the parcel centroid.
    c = parcel.to_crs(UTM_CRS).geometry.centroid.to_crs(WGS84).iloc[0]
    m = folium.Map(location=[c.y, c.x], zoom_start=16, tiles=None)
    folium.TileLayer(tiles=ESRI_TILES, attr=ESRI_ATTR, name="Esri World Imagery").add_to(m)
    folium.TileLayer("OpenStreetMap", name="OSM").add_to(m)

    folium.GeoJson(
        parcel.to_json(),
        name="Flex parcel (landuse=industrial)",
        style_function=lambda _: {"color": "#ff3333", "weight": 3, "fillOpacity": 0.0},
        tooltip=folium.GeoJsonTooltip(fields=["name", "area_m2"]),
    ).add_to(m)

    if len(buildings):
        folium.GeoJson(
            buildings.to_json(),
            name="Buildings inside parcel",
            style_function=lambda _: {"color": "#ffd000", "weight": 1.5, "fillOpacity": 0.25},
            tooltip=folium.GeoJsonTooltip(fields=["building", "area_m2"]),
        ).add_to(m)

    bbox_path = FOOTPRINT.parent / (FOOTPRINT.stem + "_bbox.json")
    bbox = json.loads(bbox_path.read_text())["bbox_wgs84"]
    folium.Rectangle(
        bounds=[[bbox[1], bbox[0]], [bbox[3], bbox[2]]],
        color="#00c8ff",
        weight=2,
        fill=False,
        tooltip="500 m buffer bbox",
    ).add_to(m)

    folium.LayerControl().add_to(m)
    OUT_MAP.parent.mkdir(parents=True, exist_ok=True)
    m.save(OUT_MAP)
    print(f"\nMap written to {OUT_MAP}  (open in a browser to confirm)")


if __name__ == "__main__":
    main()
