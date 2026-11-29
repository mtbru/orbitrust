"""Copernicus Data Space Ecosystem client: auth, STAC search, product download.

Auth uses the public Keycloak password grant; STAC lives on the open
dataspace endpoint; downloads require a bearer token. The service reads
CDSE credentials from the file at ORBITRUST_CDSE_ENV, two lines:
    CDSE_USERNAME=...
    CDSE_PASSWORD=...
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import httpx

TOKEN_URL = (
    "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/"
    "protocol/openid-connect/token"
)
STAC_URL = "https://stac.dataspace.copernicus.eu/v1"
DOWNLOAD_URL = (
    "https://zipper.dataspace.copernicus.eu/odata/v1/Products({pid})/$value"
)


@dataclass
class _Token:
    access_token: str
    expires_at: float

    @property
    def expired(self) -> bool:
        return time.time() > self.expires_at - 30


def _read_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


class CDSEClient:
    def __init__(self, env_file: Path | None = None):
        if env_file is None:
            env_file = Path(".env.cdse")
        creds = _read_env_file(env_file)
        try:
            self.user = creds["CDSE_USERNAME"]
            self.password = creds["CDSE_PASSWORD"]
        except KeyError as e:
            raise RuntimeError(
                f"{env_file} missing {e.args[0]}; need CDSE_USERNAME and CDSE_PASSWORD"
            ) from e
        self._token: _Token | None = None
        self._client = httpx.Client(timeout=60.0, follow_redirects=True)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "CDSEClient":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def token(self) -> str:
        if self._token is None or self._token.expired:
            resp = self._client.post(
                TOKEN_URL,
                data={
                    "client_id": "cdse-public",
                    "grant_type": "password",
                    "username": self.user,
                    "password": self.password,
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            p = resp.json()
            self._token = _Token(
                access_token=p["access_token"],
                expires_at=time.time() + float(p.get("expires_in", 600)),
            )
        return self._token.access_token

    def search(
        self,
        collection: str,
        bbox: tuple[float, float, float, float],
        datetime: str,
        *,
        limit: int = 20,
    ) -> list[dict]:
        resp = self._client.post(
            f"{STAC_URL}/search",
            json={
                "collections": [collection],
                "bbox": list(bbox),
                "datetime": datetime,
                "limit": limit,
            },
        )
        if not resp.is_success:
            raise RuntimeError(f"STAC search failed: {resp.status_code} {resp.text[:400]}")
        return resp.json().get("features", [])

    def download_product(self, product_id: str, out_path: Path) -> Path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if out_path.exists() and out_path.stat().st_size > 50_000_000:
            return out_path
        tmp = out_path.with_suffix(out_path.suffix + ".part")
        with self._client.stream(
            "GET",
            DOWNLOAD_URL.format(pid=product_id),
            headers={"Authorization": f"Bearer {self.token()}"},
            timeout=600.0,
        ) as r:
            r.raise_for_status()
            with tmp.open("wb") as f:
                for chunk in r.iter_bytes(chunk_size=1 << 20):
                    f.write(chunk)
        tmp.rename(out_path)
        return out_path


def summarise(items: Iterable[dict]) -> None:
    for it in items:
        p = it.get("properties", {})
        print(
            f"- {it.get('id')}  date={p.get('datetime', '?')}  "
            f"cloud={p.get('eo:cloud_cover', '?')}"
        )
