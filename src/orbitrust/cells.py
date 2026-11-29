"""
The chip around a building, its 30 m cells, and masks on the cells.

The chip is a square in the UTM zone of the site whose lower-left corner
is snapped to whole cells, so cells line up across passes.
Row 0 of every raster is the northern edge.

Cells average 3 by 3 pixels in linear power before converting to dB.
"""

import hashlib
from pathlib import Path
from dataclasses import dataclass

import shapely
import numpy as np
from pyproj import Transformer
from shapely.ops import transform
from shapely.geometry import mapping, shape

from orbitrust import config

DB_FLOOR = 1e-6
DETAIL_M = 1200
DETAIL_MARGIN_PX = 20


@dataclass
class Chip:
    """A square of the ground in a UTM projection."""

    epsg: int
    west: float
    south: float
    side_m: float = config.CHIP_SIDE_M
    pixel_m: float = config.PIXEL_M

    @property
    def size_px(self):
        return int(round(self.side_m / self.pixel_m))

    @property
    def cell_m(self):
        return self.pixel_m * config.CELL_PIXELS

    @property
    def size_cells(self):
        return self.size_px // config.CELL_PIXELS

    @property
    def bbox(self):
        return [self.west, self.south, self.west + self.side_m, self.south + self.side_m]

    @property
    def key(self):
        return f"{self.epsg}_{self.west:.0f}_{self.south:.0f}_{self.side_m:.0f}"

    def to_lonlat(self):
        return Transformer.from_crs(self.epsg, 4326, always_xy=True)

    def from_lonlat(self):
        return Transformer.from_crs(4326, self.epsg, always_xy=True)

    def bounds_lonlat(self):
        """[west, south, east, north] in degrees, enclosing the chip."""
        west, south, east, north = self.bbox
        xs, ys = self.to_lonlat().transform([west, east, east, west], [south, south, north, north])
        return [min(xs), min(ys), max(xs), max(ys)]

    def cell_centres(self):
        """x and y of every cell centre, each shaped [rows, cols]."""
        offsets = (np.arange(self.size_cells) + 0.5) * self.cell_m
        xs = self.west + offsets
        ys = self.south + self.side_m - offsets
        return np.meshgrid(xs, ys)


def detail_window(mask, chip, side_m=DETAIL_M):
    """
    Pixel rows and columns [top, bottom, left, right] of a square of at
    least side_m around the building cells, kept inside the chip.
    """
    rows, cols = np.nonzero(cells_to_pixels(mask))
    if len(rows) == 0:
        return [0, chip.size_px, 0, chip.size_px]

    extent = max(rows.max() - rows.min(), cols.max() - cols.min()) + 2 * DETAIL_MARGIN_PX
    side = min(chip.size_px, max(int(side_m / chip.pixel_m), int(extent)))
    centre = [(rows.min() + rows.max()) // 2, (cols.min() + cols.max()) // 2]
    top = int(np.clip(centre[0] - side // 2, 0, chip.size_px - side))
    left = int(np.clip(centre[1] - side // 2, 0, chip.size_px - side))
    return [top, top + side, left, left + side]


def window_bounds(chip, window):
    """[west, south, east, north] in degrees around a pixel window."""
    top, bottom, left, right = window
    west = chip.west + left * chip.pixel_m
    east = chip.west + right * chip.pixel_m
    north = chip.south + chip.side_m - top * chip.pixel_m
    south = chip.south + chip.side_m - bottom * chip.pixel_m
    xs, ys = chip.to_lonlat().transform([west, east, east, west], [south, south, north, north])
    return [min(xs), min(ys), max(xs), max(ys)]


def cached_chips(root):
    """Chips that have rasters in the cache folder, from their keys."""
    out = []
    for folder in sorted(Path(root).glob("*_*_*_*")):
        epsg, west, south, side = folder.name.split("_")
        out.append(Chip(epsg=int(epsg), west=float(west), south=float(south), side_m=float(side)))
    return out


def holds(chip, lon, lat, margin_m):
    """
    Whether a point lies inside the chip, at least margin_m from its
    edge.
    """
    if chip.epsg != utm_epsg(lon, lat):
        return False
    x, y = chip.from_lonlat().transform(lon, lat)
    west, south, east, north = chip.bbox
    return west + margin_m <= x <= east - margin_m and south + margin_m <= y <= north - margin_m


def utm_epsg(lon, lat):
    zone = int((lon + 180) // 6) + 1
    return (32600 if lat >= 0 else 32700) + zone


def chip_around(lon, lat, side_m=config.CHIP_SIDE_M):
    """The chip centred on a point, corner snapped to whole cells."""
    epsg = utm_epsg(lon, lat)
    x, y = Transformer.from_crs(4326, epsg, always_xy=True).transform(lon, lat)
    cell = config.PIXEL_M * config.CELL_PIXELS
    west = np.floor((x - side_m / 2) / cell) * cell
    south = np.floor((y - side_m / 2) / cell) * cell
    return Chip(epsg=epsg, west=float(west), south=float(south), side_m=side_m)


def project(geometry, chip):
    """A GeoJSON geometry in degrees as a shape in chip metres."""
    return transform(chip.from_lonlat().transform, shape(geometry))


def unproject(geom, chip):
    """A shapely shape in chip metres as GeoJSON in degrees."""
    return mapping(transform(chip.to_lonlat().transform, geom))


def footprint_mask(footprint, chip, buffer_m=config.FOOTPRINT_BUFFER_M):
    """Cells whose centre lies in the buffered footprint."""
    geom = project(footprint, chip).buffer(buffer_m)
    xs, ys = chip.cell_centres()
    return shapely.contains_xy(geom, xs, ys)


def area_m2(footprint, chip):
    return float(project(footprint, chip).area)


def to_cells(power):
    """Average 3 by 3 pixels in linear power, then convert to dB.

    power has shape [..., rows, cols]; NaN pixels make their cell NaN.
    """
    k = config.CELL_PIXELS
    rows, cols = power.shape[-2] // k, power.shape[-1] // k
    trimmed = power[..., : rows * k, : cols * k]
    blocks = trimmed.reshape(*power.shape[:-2], rows, k, cols, k)
    mean = blocks.mean(axis=(-3, -1))
    return 10 * np.log10(np.maximum(mean, DB_FLOOR))


def cells_to_pixels(mask):
    """A cell mask repeated to pixel resolution."""
    k = config.CELL_PIXELS
    return np.repeat(np.repeat(mask, k, axis=-2), k, axis=-1)


def seed_for(footprint, claimed_date):
    """A seed that a re-run of the same claim reproduces."""
    text = f"{shape(footprint).wkt}|{claimed_date}"
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "big")
