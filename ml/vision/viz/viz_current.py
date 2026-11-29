"""Static plot of everything we've collected so far (Phase 1 outputs)."""
from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt

LABELS = Path("data/labels")
OUT = Path("outputs/phase1_overview.png")


def main() -> None:
    parcel = gpd.read_file(LABELS / "flex_mukachevo.geojson")
    buildings = gpd.read_file(LABELS / "flex_mukachevo_buildings.geojson")
    bbox = json.loads((LABELS / "flex_mukachevo_bbox.json").read_text())["bbox_wgs84"]

    fig, ax = plt.subplots(figsize=(9, 9))
    parcel.boundary.plot(ax=ax, color="#ff3333", linewidth=2.5, label="Flex parcel")
    buildings.plot(
        ax=ax, facecolor="#ffd000", edgecolor="#b89000", alpha=0.6, label="Buildings"
    )
    ax.plot(
        [bbox[0], bbox[2], bbox[2], bbox[0], bbox[0]],
        [bbox[1], bbox[1], bbox[3], bbox[3], bbox[1]],
        color="#00a0d8", linewidth=1.5, linestyle="--", label="500 m bbox",
    )

    for _, b in buildings.iterrows():
        c = b.geometry.centroid
        ax.annotate(f"{b['area_m2']:,} m²", (c.x, c.y), ha="center", fontsize=8)

    ax.set_xlabel("Longitude (°E)")
    ax.set_ylabel("Latitude (°N)")
    ax.set_title(
        f"Flex, Mukachevo — parcel {parcel.to_crs(32634).area.sum():,.0f} m²  |  "
        f"{len(buildings)} buildings {buildings['area_m2'].sum():,} m²"
    )
    ax.set_aspect("equal")
    ax.legend(loc="lower right")
    ax.grid(alpha=0.3)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    plt.tight_layout()
    plt.savefig(OUT, dpi=150)
    print(f"Saved {OUT}")


if __name__ == "__main__":
    main()
