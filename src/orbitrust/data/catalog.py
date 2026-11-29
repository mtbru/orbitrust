"""Sentinel-1 GRD pass lists from the Copernicus Data Space catalogues
(no login needed).

STAC (`stac.dataspace.copernicus.eu/v1`) gives platform, relative orbit,
direction and UTC times; it names products as `..._COG`. OData gives the
original `.SAFE` product names, which are the ones to cite. Products of
one datatake that overlap the area (slices) are merged into one pass;
the pass key is track plus start time.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Iterable

import requests
from shapely.geometry import box, mapping, shape
from shapely.geometry.base import BaseGeometry

from . import config

# Sentinel-1C data are used only from this date on (end of commissioning
# / in spec).
S1C_FIRST_DAY = datetime(2025, 5, 19, tzinfo=UTC)
DROPPED_PLATFORMS = {"S1B"}


def parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


def iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def product_stem(name: str) -> str:
    """Name without the 4-hex product suffix and extension: identical
    for COG and SAFE.
    """
    parts = name.split(".")[0].split("_")
    return "_".join(parts[:8])


@dataclass
class Pass:
    platform: str  # "S1A", "S1C", "S1D"
    relative_orbit: int
    direction: str  # "ascending" | "descending"
    start: datetime
    end: datetime
    absolute_orbit: int
    datatake: str  # hex datatake id from the product name
    stac_ids: list[str] = field(default_factory=list)
    safe_names: list[str] = field(default_factory=list)

    @property
    def track(self) -> str:
        return f"{self.direction[0].upper()}{self.relative_orbit:03d}"

    @property
    def key(self) -> str:
        """Cache key: track plus start time (a pass may span two
        products).
        """
        return f"{self.track}_{self.start:%Y%m%dT%H%M%S}_{self.platform}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["start"] = iso(self.start)
        d["end"] = iso(self.end)
        d["key"] = self.key
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Pass":
        d = {k: v for k, v in d.items() if k != "key"}
        d["start"] = parse_time(d["start"])
        d["end"] = parse_time(d["end"])
        return cls(**d)


def _as_geometry(area: BaseGeometry | dict | tuple) -> BaseGeometry:
    if isinstance(area, BaseGeometry):
        return area
    if isinstance(area, dict):
        return shape(area)
    if len(area) == 2:  # (lon, lat) point
        from shapely.geometry import Point

        return Point(area)
    return box(*area)


def _stac_items(geom: BaseGeometry, start: datetime, end: datetime,
                session: requests.Session) -> Iterable[dict]:
    body = {
        "collections": ["sentinel-1-grd"],
        "intersects": mapping(geom),
        "datetime": f"{iso(start)}/{iso(end)}",
        "limit": 200,
    }
    url, method = f"{config.STAC_URL}/search", "POST"
    while True:
        if method == "POST":
            resp = session.post(url, json=body, timeout=120)
        else:  # a GET next-link carries its own query
            resp = session.get(url, timeout=120)
        resp.raise_for_status()
        page = resp.json()
        yield from page["features"]
        nxt = next((lk for lk in page.get("links", []) if lk.get("rel") == "next"), None)
        if not nxt:
            return
        url, method = nxt["href"], nxt.get("method", "GET").upper()
        if method == "POST":
            body = nxt.get("body", body)


def _odata_safe_names(geom: BaseGeometry, start: datetime, end: datetime,
                      session: requests.Session) -> dict[str, str]:
    """Map product stem -> newest `.SAFE` name (OData), for IW GRDH
    products.
    """
    wkt = geom.wkt if geom.geom_type != "Point" else geom.buffer(1e-4).envelope.wkt
    flt = (
        "Collection/Name eq 'SENTINEL-1' "
        f"and OData.CSC.Intersects(area=geography'SRID=4326;{wkt}') "
        f"and ContentDate/Start gt {iso(start)} and ContentDate/Start lt {iso(end)} "
        "and Attributes/OData.CSC.StringAttribute/any(att:att/Name eq 'productType' "
        "and att/OData.CSC.StringAttribute/Value eq 'IW_GRDH_1S')"
    )
    params = {"$filter": flt, "$top": "1000", "$orderby": "ContentDate/Start asc"}
    url = config.ODATA_URL
    best: dict[str, tuple[str, str]] = {}
    while url:
        resp = session.get(url, params=params, timeout=120)
        resp.raise_for_status()
        page = resp.json()
        for p in page.get("value", []):
            name = p["Name"]
            if not name.endswith(".SAFE") or "_COG" in name:
                continue
            stamp = p.get("PublicationDate") or ""
            stem = product_stem(name)
            if stem not in best or stamp > best[stem][1]:
                best[stem] = (name, stamp)
        url = page.get("@odata.nextLink")
        params = None
    return {k: v[0] for k, v in best.items()}


def keep_pass(platform: str, start: datetime, platforms: Iterable[str] | None = None) -> bool:
    if platform in DROPPED_PLATFORMS:
        return False
    if platform == "S1C" and start < S1C_FIRST_DAY:
        return False
    return platforms is None or platform in set(platforms)


def group_passes(items: Iterable[dict]) -> list[Pass]:
    """Merge STAC items of one datatake into passes; drop duplicate
    products.
    """
    by_take: dict[tuple, Pass] = {}
    seen_stems: set[str] = set()
    for it in items:
        p = it["properties"]
        if (p.get("sar:instrument_mode") != "IW"
                or not str(p.get("product:type", "")).startswith("IW_GRDH")):
            continue
        if not {"VV", "VH"} <= set(p.get("sar:polarizations", [])):
            continue
        stem = product_stem(it["id"])
        if stem in seen_stems:
            continue
        seen_stems.add(stem)
        platform = "S1" + p["platform"][-1].upper()
        start = parse_time(p.get("start_datetime") or p["datetime"])
        end = parse_time(p.get("end_datetime") or p["datetime"])
        datatake = stem.split("_")[7]
        k = (platform, int(p["sat:absolute_orbit"]), datatake)
        if k not in by_take:
            by_take[k] = Pass(platform, int(p["sat:relative_orbit"]), p["sat:orbit_state"],
                              start, end, int(p["sat:absolute_orbit"]), datatake)
        ps = by_take[k]
        ps.start, ps.end = min(ps.start, start), max(ps.end, end)
        ps.stac_ids.append(it["id"])
    passes = sorted(by_take.values(), key=lambda x: x.start)
    for ps in passes:
        ps.stac_ids.sort()
    return passes


def passes(area, start: datetime, end: datetime, platforms: Iterable[str] | None = None,
           with_safe_names: bool = True, session: requests.Session | None = None) -> list[Pass]:
    """Sentinel-1 IW GRDH dual-pol passes over `area` with start in
    [start, end].

    `area`: shapely geometry, GeoJSON dict, (lon, lat) or (W, S, E, N)
    in WGS 84. Sentinel-1B and Sentinel-1C before 19 May 2025 are
    dropped; `platforms` narrows further.
    """
    geom = _as_geometry(area)
    http = session or requests.Session()
    http.headers.setdefault("User-Agent", config.USER_AGENT)
    result = [ps for ps in group_passes(_stac_items(geom, start, end, http))
              if keep_pass(ps.platform, ps.start, platforms)]
    if with_safe_names and result:
        names = _odata_safe_names(geom, start, end, http)
        for ps in result:
            ps.safe_names = sorted(n for sid in ps.stac_ids
                                   if (n := names.get(product_stem(sid))))
    return result


def save(passes_: list[Pass], path) -> None:
    with open(path, "w") as f:
        json.dump([p.to_dict() for p in passes_], f, indent=1)


def load(path) -> list[Pass]:
    with open(path) as f:
        return [Pass.from_dict(d) for d in json.load(f)]
