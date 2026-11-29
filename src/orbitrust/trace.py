"""
The chain from our rasters to Copernicus's signed product records.

The Process API names the cloud-optimised product it read (a _COG.SAFE).
The OData catalogue lists it and the original product with checksums,
and the Traceability Service holds a signed trace for the COG product
whose input is the original product, with its BLAKE3 hash.

Measured on 28 Nov 2026: the traces of these products list no
per-file hashes, so the record cites the product hashes.
"""

import json
from datetime import datetime, timezone

import httpx

from orbitrust import net
from orbitrust.config import settings

ODATA_URL = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
TRACE_URL = "https://trace.dataspace.copernicus.eu/api/v1/traces/name/{name}"
SHARED_PARTS = 9


def shared_prefix(name):
    """The part of a product name that the COG and original share."""
    return "_".join(name.replace(".SAFE", "").split("_")[:SHARED_PARTS])


def catalogue_entries(name, client):
    """OData entries whose name starts like this product's name."""
    query = {"$filter": f"startswith(Name,'{shared_prefix(name)}')"}
    reply = net.request(client, "GET", ODATA_URL, params=query).json()
    return [
        {
            "name": entry["Name"],
            "id": entry["Id"],
            "size": entry.get("ContentLength"),
            "checksums": {item["Algorithm"]: item["Value"] for item in entry.get("Checksum", [])},
        }
        for entry in reply.get("value", [])
    ]


def signed_trace(name, client):
    """The latest trace of a product, reduced to its facts."""
    reply = net.request(client, "GET", TRACE_URL.format(name=f"{name}.zip")).json()
    if not reply:
        return None

    entry = reply[-1]
    product = entry["product"]
    signature = entry.get("signature") or {}
    return {
        "name": product["name"],
        "hash": product["hash"],
        "hash_algorithm": entry.get("hash_algorithm"),
        "size": product.get("size"),
        "event": entry.get("event"),
        "inputs": product.get("inputs") or [],
        "files": product.get("contents") or [],
        "signature": signature.get("signature"),
    }


def lookup(name, client=None):
    """Catalogue entries and the signed trace of one product, cached."""
    path = settings().cache / "trace" / f"{name}.json"
    if path.exists():
        return json.loads(path.read_text())

    client = client or httpx.Client()
    found = {
        "product": name,
        "catalogue": catalogue_entries(name, client),
        "trace": signed_trace(name, client),
        "looked_up_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(found, indent=1))
    return found


def recheck(stored, client=None):
    """Fetch the trace again and compare the product's hash."""
    client = client or httpx.Client()
    if stored.get("trace") is None:
        return False, "no trace was stored"

    now = signed_trace(stored["product"], client)
    if now is None:
        return False, "the trace service no longer knows the product"
    if now["hash"] != stored["trace"]["hash"]:
        return False, "the product hash changed"
    return True, "found, hash unchanged"
