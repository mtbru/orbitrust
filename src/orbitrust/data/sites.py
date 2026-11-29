"""Demo sites and calibration areas: boxes, dates and fetch windows.

Site boxes are 2 km x 2 km around the given point (1 km margin). The
points come from OpenStreetMap (building centroids) and are not
confirmed visually; Dnipro ATB is the best candidate only (OSM node
5858387085, inside industrial way 446718711).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from .grid import Grid


@dataclass(frozen=True)
class Site:
    name: str
    lon: float
    lat: float
    event_date: date  # calendar day in Ukrainian local time
    osm_id: str | None = None
    note: str = ""
    # take the outline from OSM as of this UTC time (the way has since
    # been changed or deleted), e.g. "2024-05-20T00:00:00Z"
    osm_date: str | None = None

    @property
    def grid(self) -> Grid:
        return Grid.around(self.lon, self.lat, 1000.0)

    def window(self, months_before: int = 16, days_after: int = 60) -> tuple[datetime, datetime]:
        """Fetch window: 16 months before the date to 60 days after."""
        d = self.event_date
        y, m = divmod(d.month - 1 - months_before, 12)
        start = date(d.year + y, m + 1, min(d.day, 28))
        end = d + timedelta(days=days_after)
        return (datetime(start.year, start.month, start.day, tzinfo=UTC),
                datetime(end.year, end.month, end.day, 23, 59, 59, tzinfo=UTC))


SITES: list[Site] = [  # Kharkiv first: its curve is needed first
    Site("kharkiv_epicentr", 36.33444, 50.02825, date(2024, 5, 25), "way/89761457",
         "Epicentr K hypermarket, Heroiv Pratsi 9A (now Neskorenykh), Kyivskyi district;"
         " two guided bombs ~16:00 local; OSM way tagged ruins 27 May 2024, deleted"
         " 21 Mar 2026, so the outline is taken from OSM history",
         osm_date="2024-05-20T00:00:00Z"),
    Site("kremenchuk_amstor", 33.424868, 49.07011, date(2022, 6, 27), "way/177581749",
         "Amstor mall; missile strike ~15:50 local (time not verified)"),
    Site("mukachevo_flex", 22.703046, 48.412837, date(2025, 8, 21), "way/360845339",
         "Flex plant main building; strike ~04:30 local"),
    Site("dnipro_atb", 35.0965, 48.5507, date(2026, 6, 3), "way/446718711",
         "ATB distribution centre RC7 - candidate site, NOT confirmed"),
    Site("ternopil_stusa8", 25.647561, 49.55814, date(2025, 11, 19), "way/232875996",
         "Apartment block vul. Stusa 8; night strike, time not verified"),
    # the Epicentr K store at house 352 (Osnovianskyi district, south
    # Kharkiv) was first mistaken for the struck one; no strike there in
    # 2024, kept as a control area
    Site("kharkiv_epicentr_south", 36.27489, 49.909302, date(2024, 5, 25), "way/128161999",
         "Epicentr K, house 352, Osnovianskyi district: NOT the store struck on 25 May 2024"),
]


@dataclass(frozen=True)
class CalibrationArea:
    name: str
    aoi: str  # UNOSAT AOI code in the label file
    start: datetime
    end: datetime
    platforms: tuple[str, ...] = ("S1A",)
    n_cells: int = 10
    label_filter: dict = field(default_factory=dict)
    bracket_note: str = ""


CALIBRATION: list[CalibrationArea] = [
    CalibrationArea("mariupol", "UKR1", datetime(2020, 3, 1, tzinfo=UTC),
                    datetime(2022, 7, 12, 23, 59, 59, tzinfo=UTC),
                    bracket_note="classes 1-2 seen intact on 14 Mar 2022 "
                                 "(inside UNOSAT's 14 Mar AOI), "
                                 "damaged on 7/8/12 May 2022 -> bracket [14 Mar, image date]"),
    CalibrationArea("kyiv_nw", "UKR2", datetime(2020, 3, 1, tzinfo=UTC),
                    datetime(2022, 5, 31, 23, 59, 59, tzinfo=UTC),
                    bracket_note="classes 1-2 on 31 Mar 2022 -> bracket [24 Feb, 31 Mar 2022]"),
]


@dataclass(frozen=True)
class ExtraControl:
    """A control box outside a calibration city, restricted to the
    city's tracks.
    """

    name: str
    calibration: str  # CalibrationArea.name whose window and platforms it shares
    lon: float
    lat: float
    tracks: tuple[str, ...]
    note: str = ""

    @property
    def grid(self) -> Grid:
        return Grid.around(self.lon, self.lat, 1000.0)


EXTRA_CONTROLS: list[ExtraControl] = [
    ExtraControl("mariupol_control_berdiansk", "mariupol", 36.79, 46.76, ("A043", "A116", "D094"),
                 "Berdiansk centre, ~55 km west of Mariupol; occupied 27 Feb 2022 without urban "
                 "fighting (to be checked by eye); only the Mariupol cells' tracks are fetched"),
]


def site(name: str) -> Site:
    return next(s for s in SITES if s.name == name)
