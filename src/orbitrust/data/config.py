"""
Paths, endpoints and secrets of the data part.

Cache folder: ORBITRUST_DATA_CACHE (its own variable, so it does not
clash with the engine's ORBITRUST_CACHE); default `cache/` at the
repository root.

Secrets are read from the environment, then from `.env` at the
repository root, then from the file named by ORBITRUST_CDSE_ENV
(default `.env.cdse`). Names: CDSE_CLIENT_ID and CDSE_CLIENT_SECRET
(Sentinel Hub OAuth client, preferred) or CDSE_USERNAME and
CDSE_PASSWORD (Copernicus Data Space login); EARTHDATA_USERNAME and
EARTHDATA_PASSWORD for the validation-only coherence check.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[3]
CACHE_DIR = Path(os.environ.get("ORBITRUST_DATA_CACHE") or REPO_ROOT / "cache")

TOKEN_URL = (
    "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
)
PROCESS_URL = "https://sh.dataspace.copernicus.eu/api/v1/process"
STATISTICS_URL = "https://sh.dataspace.copernicus.eu/api/v1/statistics"
STAC_URL = "https://stac.dataspace.copernicus.eu/v1"
ODATA_URL = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"

USER_AGENT = "orbitrust/0.1 (research prototype)"

_loaded = False


def load_env() -> None:
    """Load `.env`, then the CDSE env file, once; set variables win."""
    global _loaded
    if not _loaded:
        load_dotenv(REPO_ROOT / ".env", override=False)
        cdse = Path(os.environ.get("ORBITRUST_CDSE_ENV", ".env.cdse"))
        if not cdse.is_absolute():
            cdse = REPO_ROOT / cdse
        if cdse.exists():
            load_dotenv(cdse, override=False)
        _loaded = True


def optional_secret(name: str) -> str | None:
    load_env()
    return os.environ.get(name) or None


def secret(name: str) -> str:
    value = optional_secret(name)
    if not value:
        raise RuntimeError(f"{name} is not set (environment, .env or ORBITRUST_CDSE_ENV)")
    return value
