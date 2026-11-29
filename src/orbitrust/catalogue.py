"""
Sentinel-1 passes over a place, from the public CDSE STAC catalogue.

Items with the same platform and absolute orbit are slices of one pass
and are merged into one pass with the earliest start and latest end;
each slice keeps its outline and times for the pass quality check.

A group is one relative orbit on one platform; a track is one relative
orbit on any platform.
"""

from datetime import datetime
from dataclasses import dataclass, field

import httpx

from orbitrust import net, searchcache

STAC_URL = "https://stac.dataspace.copernicus.eu/v1/search"
COLLECTION = "sentinel-1-grd"
PAGE_SIZE = 200
PRODUCT_TYPE = "IW_GRDH_1S"


@dataclass
class Acquisition:
    """One Sentinel-1 pass over the place."""

    platform: str
    abs_orbit: int
    rel_orbit: int
    direction: str
    start: datetime
    end: datetime
    items: list[str] = field(default_factory=list)
    slices: dict = field(default_factory=dict)

    @property
    def group(self):
        return f"{self.platform}-{self.rel_orbit}"

    @property
    def key(self):
        return f"{self.start:%Y%m%dT%H%M%S}_{self.platform}_{self.rel_orbit:03d}"


def parse_time(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def platform_code(name):
    """'sentinel-1a' becomes 'S1A'."""
    return "S1" + name[-1].upper()


def is_dual_iw(item):
    """An IW product with both VV and VH."""
    props = item["properties"]
    return (
        props.get("sar:instrument_mode") == "IW"
        and sorted(props.get("sar:polarizations", [])) == ["VH", "VV"]
        and props.get("product:type", PRODUCT_TYPE) == PRODUCT_TYPE
    )


def search_items(lon, lat, start, end, client=None):
    """Sentinel-1 GRD items over a point in a UTC window, cached."""
    body = {
        "collections": [COLLECTION],
        "intersects": {"type": "Point", "coordinates": [lon, lat]},
        "datetime": f"{start:%Y-%m-%dT%H:%M:%SZ}/{end:%Y-%m-%dT%H:%M:%SZ}",
        "limit": PAGE_SIZE,
    }
    return searchcache.cached("s1", body, end, lambda: fetch_items(body, client))


def fetch_items(body, client=None):
    """Every page of one STAC search."""
    client = client or httpx.Client()
    items = []
    reply = net.request(client, "POST", STAC_URL, json=body)

    while True:
        page = reply.json()
        items.extend(page["features"])
        following = [link for link in page.get("links", []) if link["rel"] == "next"]
        if not following or not page["features"]:
            return items

        link = following[0]
        if link.get("method", "GET").upper() == "POST":
            reply = net.request(client, "POST", link["href"], json=link.get("body", body))
        else:
            reply = net.request(client, "GET", link["href"])


def merge_slices(items):
    """One Acquisition per platform and absolute orbit."""
    passes = {}
    for item in items:
        if not is_dual_iw(item):
            continue

        props = item["properties"]
        platform = platform_code(props["platform"])
        key = (platform, props["sat:absolute_orbit"])
        start = parse_time(props.get("start_datetime") or props["datetime"])
        end = parse_time(props.get("end_datetime") or props["datetime"])
        if key not in passes:
            passes[key] = Acquisition(
                platform=platform,
                abs_orbit=props["sat:absolute_orbit"],
                rel_orbit=props["sat:relative_orbit"],
                direction=props["sat:orbit_state"],
                start=start,
                end=end,
            )

        found = passes[key]
        found.start = min(found.start, start)
        found.end = max(found.end, end)
        found.items.append(item["id"])
        found.slices[item["id"]] = {"outline": item["geometry"], "start": start, "end": end}

    return sorted(passes.values(), key=lambda acquisition: acquisition.start)


def acquisitions(lon, lat, start, end, client=None):
    """The passes over a point between two UTC times, slices merged."""
    return merge_slices(search_items(lon, lat, start, end, client))
