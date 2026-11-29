"""
Sentinel-2 true-colour pictures of the chip, before and after.

One Process API request per picture: L2A, the least cloudy scene in a
time window, bands B04, B03 and B02, scaled for display, as PNG.
The scene list comes from the public STAC catalogue, with cloud cover.
"""

import json
import hashlib
from datetime import timedelta

import httpx

from orbitrust.config import settings
from orbitrust import catalogue, net, rasters, searchcache

STAC_COLLECTION = "sentinel-2-l2a"
GAIN = 2.5

EVALSCRIPT = """//VERSION=3
function setup() {
  return {
    input: [{bands: ["B04", "B03", "B02", "dataMask"]}],
    output: {bands: 4, sampleType: "UINT8"}
  };
}

function evaluatePixel(sample) {
  return [
    255 * Math.min(1, GAIN * sample.B04),
    255 * Math.min(1, GAIN * sample.B03),
    255 * Math.min(1, GAIN * sample.B02),
    255 * sample.dataMask
  ];
}
""".replace("GAIN", str(GAIN))


def scenes(lon, lat, start, end, client=None):
    """Sentinel-2 L2A scenes over a point, tile cloud cover, cached."""
    body = {
        "collections": [STAC_COLLECTION],
        "intersects": {"type": "Point", "coordinates": [lon, lat]},
        "datetime": f"{start:%Y-%m-%dT%H:%M:%SZ}/{end:%Y-%m-%dT%H:%M:%SZ}",
        "limit": 100,
    }

    def fetch():
        reply = net.request(client or httpx.Client(), "POST", catalogue.STAC_URL, json=body)
        return reply.json()["features"]

    items = searchcache.cached("s2", body, end, fetch)
    out = []
    for item in items:
        props = item["properties"]
        out.append(
            {
                "time_utc": props["datetime"],
                "platform": props.get("platform", ""),
                "product": item["id"],
                "cloud_cover_tile": props.get("eo:cloud_cover"),
            }
        )
    return sorted(out, key=lambda scene: scene["time_utc"])


def request_body(chip, start, end, width):
    return {
        "input": {
            "bounds": {
                "bbox": chip.bbox,
                "properties": {"crs": f"http://www.opengis.net/def/crs/EPSG/0/{chip.epsg}"},
            },
            "data": [
                {
                    "type": "sentinel-2-l2a",
                    "dataFilter": {
                        "timeRange": {
                            "from": f"{start:%Y-%m-%dT%H:%M:%SZ}",
                            "to": f"{end:%Y-%m-%dT%H:%M:%SZ}",
                        },
                        "mosaickingOrder": "leastCC",
                    },
                }
            ],
        },
        "output": {
            "width": width,
            "height": width,
            "responses": [{"identifier": "default", "format": {"type": "image/png"}}],
        },
        "evalscript": EVALSCRIPT,
    }


def picture(chip, start, end, width=600, client=None):
    """A true-colour PNG of the least cloudy scene, cached."""
    body = request_body(chip, start, end, width)
    key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]
    path = settings().cache / "s2" / chip.key / f"{start:%Y%m%d}_{end:%Y%m%d}_{key}.png"
    if path.exists():
        return path.read_bytes()

    client = client or httpx.Client()
    headers = {"Authorization": f"Bearer {rasters.token(client)}", "Accept": "image/png"}
    reply = net.request(client, "POST", rasters.PROCESS_URL, json=body, headers=headers)
    rasters.count_request(float(reply.headers.get("x-processingunits-spent", 0) or 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(reply.content)
    return reply.content


def window_before(moment, days=20):
    return moment - timedelta(days=days), moment


def window_after(moment, days=20):
    return moment, moment + timedelta(days=days)
