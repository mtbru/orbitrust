"""OAuth2 token for the Copernicus Data Space (Sentinel Hub APIs).

The token is cached in memory and refreshed 60 s before its `exp` claim.
"""

from __future__ import annotations

import base64
import json
import threading
import time

import requests

from . import config

_lock = threading.Lock()
_token: str | None = None
_expires_at: float = 0.0


def jwt_expiry(token: str) -> float:
    """Return the `exp` claim (Unix seconds) of a JWT without verifying
    it.
    """
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    return float(json.loads(base64.urlsafe_b64decode(payload))["exp"])


def _grant() -> dict[str, str]:
    """OAuth client credentials if set, else the CDSE user login.

    The login form (client `cdse-public`) is untested with the Sentinel
    Hub APIs; the OAuth client is the tested path.
    """
    cid = config.optional_secret("CDSE_CLIENT_ID")
    if cid:
        return {"grant_type": "client_credentials", "client_id": cid,
                "client_secret": config.secret("CDSE_CLIENT_SECRET")}
    return {"grant_type": "password", "client_id": "cdse-public",
            "username": config.secret("CDSE_USERNAME"),
            "password": config.secret("CDSE_PASSWORD")}


def get_token(session: requests.Session | None = None) -> str:
    global _token, _expires_at
    with _lock:
        if _token and time.time() < _expires_at - 60:
            return _token
        http = session or requests
        resp = http.post(
            config.TOKEN_URL,
            data=_grant(),
            headers={"User-Agent": config.USER_AGENT},
            timeout=30,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"token request failed: HTTP {resp.status_code}")
        _token = resp.json()["access_token"]
        _expires_at = jwt_expiry(_token)
        return _token


def token_expiry() -> float:
    """Expiry of the cached token (fetches one if needed)."""
    get_token()
    return _expires_at


def auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {get_token()}", "User-Agent": config.USER_AGENT}
