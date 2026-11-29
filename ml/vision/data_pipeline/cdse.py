"""Copernicus Data Space Ecosystem (CDSE) helpers: auth, STAC search, download.

CDSE exposes:
  - a Keycloak OAuth2 endpoint for tokens (needed for downloads, not search),
  - a STAC catalogue for discovery (open),
  - a zipper/OData endpoint for product downloads (token required).
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import requests
from dotenv import load_dotenv

CDSE_TOKEN_URL = (
    "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/"
    "protocol/openid-connect/token"
)
CDSE_STAC_URL = "https://stac.dataspace.copernicus.eu/v1"
CDSE_DOWNLOAD_URL = "https://zipper.dataspace.copernicus.eu/odata/v1/Products({pid})/$value"

# Mukachevo AOI, ~1 km around the Flex plant area. Replace with the exact
# OSM footprint in Phase 1 before any serious work.
MUKACHEVO_BBOX = (22.69, 48.42, 22.76, 48.46)  # (minx, miny, maxx, maxy) in WGS84


@dataclass
class Token:
    access_token: str
    expires_at: float  # unix seconds

    @property
    def expired(self) -> bool:
        # 30 s safety margin so a request doesn't race the expiry.
        return time.time() > self.expires_at - 30


class CDSEClient:
    def __init__(self, user: str | None = None, password: str | None = None):
        load_dotenv()
        self.user = user or os.environ["CDSE_USER"]
        self.password = password or os.environ["CDSE_PASSWORD"]
        self._token: Token | None = None
        self._session = requests.Session()

    def token(self) -> str:
        if self._token is None or self._token.expired:
            self._token = self._fetch_token()
        return self._token.access_token

    def _fetch_token(self) -> Token:
        resp = self._session.post(
            CDSE_TOKEN_URL,
            data={
                "client_id": "cdse-public",
                "grant_type": "password",
                "username": self.user,
                "password": self.password,
            },
            timeout=30,
        )
        resp.raise_for_status()
        payload = resp.json()
        return Token(
            access_token=payload["access_token"],
            expires_at=time.time() + float(payload.get("expires_in", 600)),
        )

    def search(
        self,
        collection: str,
        bbox: tuple[float, float, float, float],
        datetime: str,
        *,
        limit: int = 20,
        cql_filter: dict | None = None,
    ) -> list[dict]:
        """STAC POST /search. `datetime` uses ISO-T range: '<startT>/<endT>'.

        CDSE's Resto-based STAC requires full ISO datetimes (with 'T') and
        the cql-json filter dialect — not cql2-text and not the STAC `query`
        extension. Example filter:
            {"op": "and", "args": [
                {"op": "=",  "args": [{"property": "productType"}, "S2MSI2A"]},
                {"op": "<",  "args": [{"property": "cloudCover"}, 40]}
            ]}
        """
        body: dict = {
            "collections": [collection],
            "bbox": list(bbox),
            "datetime": datetime,
            "limit": limit,
        }
        if cql_filter:
            body["filter-lang"] = "cql-json"
            body["filter"] = cql_filter
        resp = self._session.post(f"{CDSE_STAC_URL}/search", json=body, timeout=60)
        if not resp.ok:
            raise RuntimeError(f"STAC search failed: {resp.status_code} {resp.text[:500]}")
        return resp.json().get("features", [])

    def download_product(self, product_id: str, out_path: Path) -> Path:
        """Download a full product ZIP. Prefer AOI cropping (openEO/SH) for real work."""
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        headers = {"Authorization": f"Bearer {self.token()}"}
        url = CDSE_DOWNLOAD_URL.format(pid=product_id)
        with self._session.get(url, headers=headers, stream=True, timeout=300) as r:
            r.raise_for_status()
            with out_path.open("wb") as f:
                for chunk in r.iter_content(chunk_size=1 << 20):
                    f.write(chunk)
        return out_path


def summarise_items(items: Iterable[dict]) -> None:
    for it in items:
        props = it.get("properties", {})
        print(
            f"- {it.get('id')}  "
            f"date={props.get('datetime', '?')}  "
            f"cloud={props.get('eo:cloud_cover', props.get('cloudCover', '?'))}"
        )


if __name__ == "__main__":
    # Phase 0 deliverable: auth check + list a few S2 L2A items over Mukachevo.
    client = CDSEClient()
    print(f"Authenticating as {client.user[:3]}***")
    _ = client.token()
    print("OK: got CDSE access token.")

    items = client.search(
        collection="sentinel-2-l2a",
        bbox=MUKACHEVO_BBOX,
        datetime="2025-07-15T00:00:00Z/2025-09-20T23:59:59Z",
        limit=20,
    )
    print(f"\nFound {len(items)} Sentinel-2 L2A items over Mukachevo:")
    summarise_items(items)
