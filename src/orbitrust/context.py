"""
Independent reports near a claim's place, for orientation only.

NASA FIRMS fire detections (375 m, twice a day) and VIINA news events
(ODbL), read from local copies in the folder ORBITRUST_CONTEXT
(firms/viirs-snpp_<year>_Ukraine.csv,
viina/event_info_latest_<year>.zip).
VIINA places most events at a town's centre, so its distances are rough.

None of this says anything about the building itself.
"""

import zipfile
import functools
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from orbitrust import config, texts, zones
from orbitrust.config import settings
from orbitrust.contracts import Context, ContextItem

EARTH_KM = 6371.0
FIRMS_COLUMNS = ["latitude", "longitude", "acq_date", "acq_time", "confidence", "frp"]
VIINA_COLUMNS = ["date", "time", "longitude", "latitude", "source", "url", "text"]
TEXT_CHARS = 200


def distance_km(lat, lon, lats, lons):
    lat, lon, lats, lons = [np.radians(np.asarray(v, dtype=float)) for v in [lat, lon, lats, lons]]
    a = np.sin((lats - lat) / 2) ** 2 + np.cos(lat) * np.cos(lats) * np.sin((lons - lon) / 2) ** 2
    return 2 * EARTH_KM * np.arcsin(np.sqrt(a))


@functools.lru_cache(maxsize=8)
def firms_year(year):
    folder = settings().context
    path = None if folder is None else folder / "firms" / f"viirs-snpp_{year}_Ukraine.csv"
    if path is None or not path.exists():
        return pd.DataFrame(columns=FIRMS_COLUMNS)
    return pd.read_csv(path, usecols=FIRMS_COLUMNS)


@functools.lru_cache(maxsize=8)
def viina_year(year):
    folder = settings().context
    path = None if folder is None else folder / "viina" / f"event_info_latest_{year}.zip"
    if path is None or not path.exists():
        return pd.DataFrame(columns=VIINA_COLUMNS)
    with zipfile.ZipFile(path) as archive, archive.open(archive.namelist()[0]) as handle:
        return pd.read_csv(handle, usecols=VIINA_COLUMNS, dtype={"date": str, "time": str})


def firms_items(lat, lon, start, end):
    items = []
    for year in sorted({start.year, end.year}):
        frame = firms_year(year)
        if frame.empty:
            continue
        days = pd.to_datetime(frame["acq_date"]).dt.date
        frame = frame[(days >= start) & (days <= end)]
        far = distance_km(lat, lon, frame["latitude"], frame["longitude"])
        for row, km in zip(
            frame[far <= config.CONTEXT_RADIUS_KM].itertuples(),
            far[far <= config.CONTEXT_RADIUS_KM],
            strict=True,
        ):
            hhmm = f"{int(row.acq_time):04d}"
            moment = datetime.strptime(f"{row.acq_date} {hhmm}", "%Y-%m-%d %H%M")
            items.append(
                ContextItem(
                    source="firms",
                    kind="fire detection",
                    time_utc=moment.replace(tzinfo=timezone.utc),
                    event_date=moment.date(),
                    distance_km=round(float(km), 2),
                    text=f"VIIRS hot spot, confidence {row.confidence}, {row.frp} MW",
                    url="https://firms.modaps.eosdis.nasa.gov/",
                    licence="NASA open data",
                )
            )
    return items


def viina_items(lat, lon, start, end):
    items = []
    for year in sorted({start.year, end.year}):
        frame = viina_year(year)
        if frame.empty:
            continue
        days = pd.to_datetime(frame["date"], format="%Y%m%d").dt.date
        frame = frame[(days >= start) & (days <= end)]
        far = distance_km(lat, lon, frame["latitude"], frame["longitude"])
        near = frame[far <= config.CONTEXT_RADIUS_KM]
        for row, km in zip(near.itertuples(), far[far <= config.CONTEXT_RADIUS_KM], strict=True):
            items.append(
                ContextItem(
                    source="viina",
                    kind=f"news report ({row.source})",
                    event_date=datetime.strptime(str(row.date), "%Y%m%d").date(),
                    distance_km=round(float(km), 2),
                    text=str(row.text)[:TEXT_CHARS],
                    url=row.url,
                    licence="ODbL 1.0, VIINA (Zhukov)",
                )
            )
    return items


def near(result):
    """Reports near the building, around the claimed date."""
    claimed = result.claimed.claimed_date
    start = claimed - timedelta(days=config.CONTEXT_DAYS_BEFORE)
    end = claimed + timedelta(days=config.CONTEXT_DAYS_AFTER)
    lat, lon = result.building.centroid.lat, result.building.centroid.lon
    inside = zones.in_ukraine(lon, lat)
    items = []
    if inside:
        items = firms_items(lat, lon, start, end) + viina_items(lat, lon, start, end)
    items.sort(key=lambda item: [item.event_date, item.distance_km])
    return Context(
        claim_id=result.claim_id,
        radius_km=config.CONTEXT_RADIUS_KM,
        days_before=config.CONTEXT_DAYS_BEFORE,
        days_after=config.CONTEXT_DAYS_AFTER,
        note=texts.CONTEXT_NOTE + ("" if inside else texts.CONTEXT_OUTSIDE_UKRAINE),
        items=items,
    )
