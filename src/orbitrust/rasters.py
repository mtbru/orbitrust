"""
Sentinel-1 chips from the Sentinel Hub Process API on CDSE, cached.

One request per pass: gamma0 (ellipsoid) in linear power, VV, VH and
the data mask, orthorectified on the Copernicus 30 m DEM, 10 m pixels.
The reply also names the products the service read.

A cached pass is never requested again: one GeoTIFF and one JSON per
chip and pass, the JSON holding the request, the product names and the
SHA-256 of the GeoTIFF.
"""

import io
import json
import time
import hashlib
import tarfile
import threading
from pathlib import Path
from datetime import datetime, timedelta, timezone

import httpx
import rasterio
import numpy as np

from orbitrust import net
from orbitrust.config import settings

TOKEN_URL = (
    "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
)
PROCESS_URL = "https://sh.dataspace.copernicus.eu/api/v1/process"
PASS_MARGIN_S = 60
TOKEN_MARGIN_S = 60

EVALSCRIPT = """//VERSION=3
function setup() {
  return {
    input: [{bands: ["VV", "VH", "dataMask"]}],
    output: {id: "default", bands: 3, sampleType: "FLOAT32"},
    mosaicking: "TILE"
  };
}

function evaluatePixel(samples) {
  for (var i = 0; i < samples.length; i++) {
    if (samples[i].dataMask === 1) {
      return [samples[i].VV, samples[i].VH, 1];
    }
  }
  return [0, 0, 0];
}

function updateOutputMetadata(scenes, inputMetadata, outputMetadata) {
  outputMetadata.userData = {
    tiles: scenes.tiles.map(function (tile) {
      return {product: tile.sentinel1ProductId, date: tile.date, path: tile.dataPath};
    })
  };
}
"""

lock = threading.Lock()
token_cache = {}


class NoUserLogin(RuntimeError):
    """The login file names no Copernicus user."""


def read_values(path):
    """The KEY=value lines of a file."""
    values = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            name, value = line.split("=", 1)
            values[name.strip()] = value.strip().strip('"').strip("'")
    return values


def read_login(path):
    """CDSE_USERNAME and CDSE_PASSWORD from a KEY=value file."""
    values = read_values(path)
    missing = [name for name in ["CDSE_USERNAME", "CDSE_PASSWORD"] if not values.get(name)]
    if missing:
        raise RuntimeError(f"{path} lacks {missing}")

    return values["CDSE_USERNAME"], values["CDSE_PASSWORD"]


def grant(path):
    """
    The token request: an OAuth client (CDSE_CLIENT_ID and
    CDSE_CLIENT_SECRET) if the file names one, else the user login.
    """
    values = read_values(path)
    if values.get("CDSE_CLIENT_ID") and values.get("CDSE_CLIENT_SECRET"):
        return {
            "grant_type": "client_credentials",
            "client_id": values["CDSE_CLIENT_ID"],
            "client_secret": values["CDSE_CLIENT_SECRET"],
        }

    username, password = read_login(path)
    return {
        "grant_type": "password",
        "username": username,
        "password": password,
        "client_id": "cdse-public",
    }


def user_grant(path):
    """The user login's token request, or None if the file has none."""
    values = read_values(path) if Path(path).exists() else {}
    if not (values.get("CDSE_USERNAME") and values.get("CDSE_PASSWORD")):
        return None

    return {
        "grant_type": "password",
        "username": values["CDSE_USERNAME"],
        "password": values["CDSE_PASSWORD"],
        "client_id": "cdse-public",
    }


def cached_token(kind, data, client):
    """An access token of one kind, renewed before it expires."""
    with lock:
        held = token_cache.get(kind, {})
        if held.get("expires", 0) > time.time() + TOKEN_MARGIN_S:
            return held["access"]

        reply = net.request(client, "POST", TOKEN_URL, data=data).json()
        token_cache[kind] = {
            "access": reply["access_token"],
            "expires": time.time() + reply.get("expires_in", 600),
        }
        return token_cache[kind]["access"]


def token(client):
    """A Process API access token, renewed before it expires."""
    return cached_token("process", grant(settings().cdse_env), client)


def download_token(client):
    """
    A token the download service accepts.

    It takes only a user login's token: an OAuth client's token gets
    401 "Token audience not allowed" (DAT-ZIP-609, measured on
    28 Nov 2026). Without CDSE_USERNAME and CDSE_PASSWORD in the login
    file this raises at once, without a request.
    """
    data = user_grant(settings().cdse_env)
    if data is None:
        raise NoUserLogin("the download service needs a Copernicus user login")
    return cached_token("download", data, client)


def request_body(chip, acquisition):
    start = acquisition.start - timedelta(seconds=PASS_MARGIN_S)
    end = acquisition.end + timedelta(seconds=PASS_MARGIN_S)
    return {
        "input": {
            "bounds": {
                "bbox": chip.bbox,
                "properties": {"crs": f"http://www.opengis.net/def/crs/EPSG/0/{chip.epsg}"},
            },
            "data": [
                {
                    "type": "sentinel-1-grd",
                    "dataFilter": {
                        "timeRange": {
                            "from": f"{start:%Y-%m-%dT%H:%M:%SZ}",
                            "to": f"{end:%Y-%m-%dT%H:%M:%SZ}",
                        },
                        "acquisitionMode": "IW",
                        "polarization": "DV",
                        "resolution": "HIGH",
                    },
                    "processing": {
                        "orthorectify": True,
                        "demInstance": "COPERNICUS_30",
                        "backCoeff": "GAMMA0_ELLIPSOID",
                    },
                }
            ],
        },
        "output": {
            "resx": chip.pixel_m,
            "resy": chip.pixel_m,
            "responses": [
                {"identifier": "default", "format": {"type": "image/tiff"}},
                {"identifier": "userdata", "format": {"type": "application/json"}},
            ],
        },
        "evalscript": EVALSCRIPT,
    }


def cache_paths(chip, acquisition):
    folder = settings().cache / "s1" / chip.key
    return folder / f"{acquisition.key}.tif", folder / f"{acquisition.key}.json"


def count_request(units):
    """Add one request to this month's tally in the cache folder."""
    path = settings().cache / "usage.json"
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    with lock:
        usage = json.loads(path.read_text()) if path.exists() else {}
        entry = usage.setdefault(month, {"requests": 0, "units": 0.0})
        entry["requests"] += 1
        entry["units"] += units
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(usage, indent=1))


def usage_this_month():
    path = settings().cache / "usage.json"
    usage = json.loads(path.read_text()) if path.exists() else {}
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    return usage.get(month, {"requests": 0, "units": 0.0})


def fetch(chip, acquisition, client=None):
    """The chip on one pass: path of the GeoTIFF and its metadata."""
    tif, meta = cache_paths(chip, acquisition)
    if tif.exists() and meta.exists():
        return tif, json.loads(meta.read_text())

    client = client or httpx.Client()
    body = request_body(chip, acquisition)
    headers = {"Authorization": f"Bearer {token(client)}", "Accept": "application/tar"}
    reply = net.request(client, "POST", PROCESS_URL, json=body, headers=headers)
    units = float(reply.headers.get("x-processingunits-spent", 0) or 0)
    count_request(units)

    with tarfile.open(fileobj=io.BytesIO(reply.content)) as archive:
        image = archive.extractfile("default.tif").read()
        userdata = json.loads(archive.extractfile("userdata.json").read())

    tif.parent.mkdir(parents=True, exist_ok=True)
    tif.write_bytes(image)
    products = sorted(
        {tile["product"] for tile in userdata.get("tiles", []) if tile.get("product")}
    )
    record = {
        "request": body,
        "products": products,
        "tiles": userdata.get("tiles", []),
        "sha256": hashlib.sha256(image).hexdigest(),
        "units": units,
        "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    meta.write_text(json.dumps(record, indent=1))
    return tif, record


def read(tif):
    """VV and VH (linear, NaN off the mask) and the data mask."""
    with rasterio.open(tif) as source:
        vv, vh, valid = source.read().astype("float64")

    valid = valid > 0.5
    vv[~valid] = np.nan
    vh[~valid] = np.nan
    return vv, vh, valid
