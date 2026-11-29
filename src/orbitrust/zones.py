"""
The time zone of a claimed day: the local day at the building.

Inside Ukraine's box it is config.CLAIM_TIMEZONE without asking
anything. Elsewhere the country comes from Nominatim's reverse lookup
(one request per 0.1 degree, cached on disk, our User-Agent, at most
one a second, within LOOKUP_BUDGET_S) and the zone from the system's
time zone table (zone1970.tab): the zone of that country nearest the
point. Without an answer the day is taken in UTC.
"""

import json
import math
import threading
import time
import zoneinfo
from pathlib import Path
from importlib import resources

import httpx

from orbitrust import config
from orbitrust.config import settings

# West, south, east, north: Ukraine with its border regions.
UKRAINE_BOX = (22.1, 44.3, 40.3, 52.4)
REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
AGENT = "orbitrust-hackathon-demo/0.1"
LOOKUP_BUDGET_S = 3
LOOKUP_PAUSE_S = 1.1
FALLBACK = "UTC"
lock = threading.Lock()
last = [0.0]


def in_ukraine(lon, lat):
    west, south, east, north = UKRAINE_BOX
    return west <= lon <= east and south <= lat <= north


def table_path():
    """
    zone1970.tab of the system, else of the tzdata package (Windows has
    no system table, so zoneinfo.TZPATH is empty there).
    """
    for folder in zoneinfo.TZPATH:
        path = Path(folder) / "zone1970.tab"
        if path.exists():
            return path
    try:
        found = resources.files("tzdata") / "zoneinfo" / "zone1970.tab"
    except ModuleNotFoundError:
        return None
    return Path(str(found)) if found.is_file() else None


def table():
    """(country codes, lat, lon, zone) rows of zone1970.tab."""
    path = table_path()
    if path is None:
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        codes, place, zone = line.split("\t")[:3]
        rows.append((codes.split(","), *iso6709(place), zone))
    return rows


def iso6709(text):
    """Degrees (lat, lon) of a zone.tab coordinate like +5230+01322."""
    split = max(text.rfind("+"), text.rfind("-"))
    values = []
    for part, width in [(text[:split], 2), (text[split:], 3)]:
        sign = -1 if part[0] == "-" else 1
        digits = part[1:]
        degrees = int(digits[:width])
        minutes = int(digits[width : width + 2])
        seconds = int(digits[width + 2 : width + 4] or 0)
        values.append(sign * (degrees + minutes / 60 + seconds / 3600))
    return values


def zone_of_country(code, lon, lat):
    """The zone whose table entry names the country first, nearest."""
    rows = [row for row in table() if row[0][0] == code.upper()]
    if not rows:
        return None
    scale = math.cos(math.radians(lat))

    def distance(row):
        return (row[1] - lat) ** 2 + ((row[2] - lon) * scale) ** 2

    return min(rows, key=distance)[3]


def country_at(lon, lat):
    """The ISO country code at a point (Nominatim), or None."""
    key = f"{round(lat, 1):.1f}_{round(lon, 1):.1f}"
    path = settings().cache / "osm" / "country" / f"{key}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8")).get("country_code")
    if not settings().osm_live:
        return None

    with lock:
        wait = last[0] + LOOKUP_PAUSE_S - time.time()
        if wait > 0:
            time.sleep(wait)
        last[0] = time.time()
        params = {"lat": lat, "lon": lon, "zoom": 3, "format": "jsonv2"}
        timeout = httpx.Timeout(LOOKUP_BUDGET_S, connect=min(2, LOOKUP_BUDGET_S))
        try:
            with httpx.Client(headers={"User-Agent": AGENT}) as client:
                reply = client.get(REVERSE_URL, params=params, timeout=timeout)
            code = reply.json().get("address", {}).get("country_code")
        except (httpx.HTTPError, ValueError, AttributeError):
            return None
    if reply.status_code != 200 or not code:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"country_code": code}), encoding="utf-8")
    return code


def zone_at(lon, lat):
    """The IANA zone of the claimed day at a point."""
    if in_ukraine(lon, lat):
        return config.CLAIM_TIMEZONE
    code = country_at(lon, lat)
    return (code and zone_of_country(code, lon, lat)) or FALLBACK
