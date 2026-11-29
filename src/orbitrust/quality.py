"""
Pass quality from each product's interference report.

Sentinel-1 products carry annotation/rfi/rfi-*.xml for each polarisation
(measured on 28 Nov 2026 for the COG products the Process API reads).
They hold noise-based detections and one report per burst, each with
its swath and its time along the track.

The time the slice passed the building and the sub-swath it lies in
come from the slice outline in the STAC catalogue, so both are
estimates; only reports within config.RFI_MARGIN_S of that time, on
that sub-swath or the next one within config.SWATH_MARGIN, count.
Listing and download need a Copernicus user login (an OAuth client's
token is refused) and do not count against the Process API quota.
Without that login a pass gets the note "interference report not
read" at once; a failed download is remembered for FAILURE_KEEP_S, so
a check does not wait for the same failure again.
"""

import json
import time
from xml.etree import ElementTree
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np
from shapely.geometry import shape

from orbitrust.config import settings
from orbitrust import config, net, rasters, trace

DOWNLOAD_URL = "https://download.dataspace.copernicus.eu/odata/v1/Products"
WORKERS = 6
NOT_FOUND = [404]
FLAG_STARTS = ["interference detected", "persistent interference"]
SWATHS = ["IW1", "IW2", "IW3"]
# How long a failed report download is not tried again.
FAILURE_KEEP_S = 3600


def parse_utc(text):
    return datetime.fromisoformat(text.strip()).replace(tzinfo=timezone.utc)


def number(node, path):
    found = node.find(path)
    return float(found.text) if found is not None and found.text else 0.0


def parse(data):
    """The parts of one interference report that the flags use."""
    root = ElementTree.fromstring(data)
    noise = [
        {
            "time": item.findtext("noiseSensingTime"),
            "swath": item.findtext("swath"),
            "detected": item.findtext("rfiDetected") == "true",
        }
        for item in root.iter("rfiDetectionFromNoiseReport")
    ]
    bursts = [
        {
            "time": item.findtext("azimuthTime"),
            "swath": item.findtext("swath"),
            "affected_lines": number(item, "timeDomainRfiReport/percentageAffectedLines"),
            "affected_samples": number(item, "timeDomainRfiReport/avgPercentageAffectedSamples"),
            "max_bandwidth": number(
                item, "frequencyDomainRfiBurstReport/isolatedRfiReport/maxPercentageAffectedBW"
            ),
            "persistent": number(
                item, "frequencyDomainRfiBurstReport/percentageBlocksPersistentRfi"
            ),
        }
        for item in root.iter("rfiBurstReport")
    ]
    return {
        "polarisation": root.findtext("adsHeader/polarisation"),
        "mitigation": root.findtext("rfiMitigationApplied"),
        "noise": noise,
        "bursts": bursts,
    }


def product_id(name, client):
    """The OData id of a product, from the trace cache if there."""
    cached = settings().cache / "trace" / f"{name}.json"
    entries = json.loads(cached.read_text())["catalogue"] if cached.exists() else []
    if not any(entry["name"] == name for entry in entries):
        entries = trace.catalogue_entries(name, client)
    for entry in entries:
        if entry["name"] == name:
            return entry["id"]
    return None


def node_path(name, parts):
    return "".join(f"/Nodes({part})" for part in [name, *parts])


def report_files(identifier, name, client):
    url = f"{DOWNLOAD_URL}({identifier}){node_path(name, ['annotation', 'rfi'])}/Nodes"
    headers = {"Authorization": f"Bearer {rasters.download_token(client)}"}
    reply = client.get(url, headers=headers, timeout=60, follow_redirects=True)
    if reply.status_code in NOT_FOUND:
        return []
    reply.raise_for_status()
    data = reply.json()
    return [item["Name"] for item in data.get("result", data.get("value", []))]


def download(identifier, name, file_name, client):
    url = f"{DOWNLOAD_URL}({identifier}){node_path(name, ['annotation', 'rfi', file_name])}/$value"
    headers = {"Authorization": f"Bearer {rasters.download_token(client)}"}
    return net.request(client, "GET", url, headers=headers, follow_redirects=True).content


def fetch_report(name, client):
    rasters.download_token(client)
    found = {"product": name, "reports": [], "note": None}
    identifier = product_id(name, client)
    if identifier is None:
        found["note"] = "product not in the catalogue"
        return found

    files = report_files(identifier, name, client)
    if not files:
        found["note"] = "no interference report in the product"
    for file_name in files:
        found["reports"].append(parse(download(identifier, name, file_name, client)))
    return found


def report(name, client=None):
    """
    The parsed interference reports of one product, cached; a failure
    raises and is cached for FAILURE_KEEP_S.
    """
    path = settings().cache / "rfi" / f"{name}.json"
    if path.exists():
        found = json.loads(path.read_text())
        if "failed_at" not in found:
            return found
        if time.time() - found["failed_at"] < FAILURE_KEEP_S:
            raise RuntimeError(f"failed recently: {found['error']}")

    client = client or httpx.Client()
    try:
        found = fetch_report(name, client)
    except rasters.NoUserLogin:
        raise
    except (RuntimeError, httpx.HTTPError) as error:
        write_json(path, {"product": name, "failed_at": time.time(), "error": str(error)})
        raise
    write_json(path, found)
    return found


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def share_between(first, last):
    """Where the origin lies on the way from first to last, 0 to 1."""
    axis = last - first
    return float(np.clip(-first @ axis / (axis @ axis), 0, 1))


def slice_position(outline, direction, lon, lat):
    """
    Where the point lies in the slice: along it from the first line, and
    across it from the near edge.

    Sentinel-1 looks to the right, so the near edge (IW1) is the west
    side on ascending passes and the east side on descending ones.
    """
    corners = list(shape(outline).minimum_rotated_rectangle.exterior.coords)[:4]
    scale = np.cos(np.radians(lat))
    points = [np.array([(x - lon) * scale, y - lat]) for x, y in corners]
    edges = [[points[i], points[(i + 1) % 4]] for i in range(4)]
    edges.sort(key=lambda edge: abs(edge[0][1] - edge[1][1]))
    middles = [np.mean(edge, axis=0) for edge in edges]
    south, north = sorted(middles[:2], key=lambda point: point[1])
    west, east = sorted(middles[2:], key=lambda point: point[0])
    along = share_between(south, north)
    across = share_between(west, east)
    if direction == "descending":
        return 1 - along, 1 - across
    return along, across


def swaths_at(across):
    """
    The sub-swaths a point at this share across the slice may lie in.
    """
    margin = config.SWATH_MARGIN
    count = len(SWATHS)
    return [
        name
        for index, name in enumerate(SWATHS)
        if index / count - margin <= across <= (index + 1) / count + margin
    ]


def time_over(outline, start, end, direction, lon, lat):
    """When the slice passed the point, estimated from its outline."""
    along, _ = slice_position(outline, direction, lon, lat)
    return start + (end - start) * along


def near(items, moment, swaths):
    margin = config.RFI_MARGIN_S
    return [
        item
        for item in items
        if item["swath"] in swaths
        and abs((parse_utc(item["time"]) - moment).total_seconds()) <= margin
    ]


def flags(found, moment, swaths=None):
    """
    Why a product's reports near this time and swath flag the pass.
    """
    swaths = swaths or SWATHS
    out = []
    for item in found["reports"]:
        polarisation = item["polarisation"]
        detected = sorted(
            {entry["swath"] for entry in near(item["noise"], moment, swaths) if entry["detected"]}
        )
        if detected:
            out.append(f"interference detected, {polarisation} {'/'.join(detected)}")
        persistent = [
            entry for entry in near(item["bursts"], moment, swaths) if entry["persistent"] > 0
        ]
        if persistent:
            worst = max(entry["persistent"] for entry in persistent)
            out.append(f"persistent interference, {polarisation}, {worst:.0f} % of blocks")
    return out


def pass_quality(acquisition, products, lon, lat, client):
    """Flags and notes for one pass, from its products."""
    out = []
    for name in products:
        part = acquisition.slices.get(name.replace(".SAFE", ""))
        try:
            found = report(name, client)
        except (RuntimeError, httpx.HTTPError):
            out.append("interference report not read")
            continue
        if found["note"]:
            out.append(found["note"])
            continue
        if part is None:
            out.append("time over the building unknown")
            continue
        along, across = slice_position(part["outline"], acquisition.direction, lon, lat)
        moment = part["start"] + (part["end"] - part["start"]) * along
        out += flags(found, moment, swaths_at(across))
    return sorted(set(out))


def is_flag(text):
    return any(text.startswith(start) for start in FLAG_STARTS)


def for_passes(found, fetched, lon, lat):
    """Quality notes for every pass, in the order of found."""
    with httpx.Client(timeout=60) as client, ThreadPoolExecutor(WORKERS) as pool:
        jobs = [
            pool.submit(pass_quality, acquisition, meta.get("products", []), lon, lat, client)
            for acquisition, [_, meta] in zip(found, fetched, strict=True)
        ]
        return [job.result() for job in jobs]
