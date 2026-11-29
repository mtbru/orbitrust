"""Fixed UTM pixel grids: one per site, identical for every pass."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import box


def utm_epsg(lon: float, lat: float) -> int:
    zone = int(math.floor((lon + 180) / 6)) + 1
    return (32600 if lat >= 0 else 32700) + zone


@dataclass(frozen=True)
class Grid:
    """North-up grid; (xmin, ymax) is the outer corner of pixel (row 0,
    col 0).
    """

    epsg: int
    xmin: float
    ymin: float
    xmax: float
    ymax: float
    res: float = 10.0

    @property
    def width(self) -> int:
        return round((self.xmax - self.xmin) / self.res)

    @property
    def height(self) -> int:
        return round((self.ymax - self.ymin) / self.res)

    @property
    def shape(self) -> tuple[int, int]:
        return self.height, self.width

    @property
    def crs_url(self) -> str:
        return f"http://www.opengis.net/def/crs/EPSG/0/{self.epsg}"

    @classmethod
    def around(cls, lon: float, lat: float, half_size_m: float = 1000.0,
               res: float = 10.0) -> "Grid":
        """Square grid centred (to the nearest pixel edge) on a WGS 84
        point.
        """
        epsg = utm_epsg(lon, lat)
        x, y = Transformer.from_crs(4326, epsg, always_xy=True).transform(lon, lat)
        cx, cy = round(x / res) * res, round(y / res) * res
        return cls(epsg, cx - half_size_m, cy - half_size_m, cx + half_size_m, cy + half_size_m,
                   res)

    @classmethod
    def covering(cls, geom_wgs84, epsg: int | None = None, margin_m: float = 0.0,
                 res: float = 10.0) -> "Grid":
        """Grid covering a WGS 84 geometry plus a margin, edges snapped
        to the resolution.
        """
        if epsg is None:
            c = geom_wgs84.centroid
            epsg = utm_epsg(c.x, c.y)
        g = to_crs(geom_wgs84, 4326, epsg)
        x0, y0, x1, y1 = g.bounds
        snap = lambda v, f: f(v / res) * res  # noqa: E731
        return cls(epsg, snap(x0 - margin_m, math.floor), snap(y0 - margin_m, math.floor),
                   snap(x1 + margin_m, math.ceil), snap(y1 + margin_m, math.ceil), res)

    def bbox(self) -> list[float]:
        return [self.xmin, self.ymin, self.xmax, self.ymax]

    def polygon(self):
        return box(*self.bbox())

    def polygon_wgs84(self):
        return to_crs(self.polygon(), self.epsg, 4326)

    def pixel_centres(self) -> tuple[np.ndarray, np.ndarray]:
        """x of each column and y of each row (pixel centres)."""
        xs = self.xmin + (np.arange(self.width) + 0.5) * self.res
        ys = self.ymax - (np.arange(self.height) + 0.5) * self.res
        return xs, ys

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Grid":
        return cls(**d)


def to_crs(geom, src_epsg: int, dst_epsg: int):
    t = Transformer.from_crs(src_epsg, dst_epsg, always_xy=True)
    return shapely.transform(geom, lambda c: np.column_stack(t.transform(c[:, 0], c[:, 1])))
