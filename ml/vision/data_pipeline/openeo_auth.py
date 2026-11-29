"""One-shot openEO CDSE auth check. Triggers device-code flow on first run,
caches the refresh token in ~/.local/share/openeo-python-client/ for reuse.
"""
from __future__ import annotations

import openeo

CDSE_OPENEO = "https://openeo.dataspace.copernicus.eu"


def main() -> None:
    conn = openeo.connect(CDSE_OPENEO)
    # authenticate_oidc() picks device-code flow when no browser is detected
    # and prints the verification URL + user code; caches token on success.
    conn.authenticate_oidc()
    print("\nAuth OK. Listing Sentinel-1 collections on CDSE openEO:")
    for c in conn.list_collections():
        cid = c.get("id", "")
        if "SENTINEL1" in cid.upper() or "SENTINEL-1" in cid.upper():
            print(f"  - {cid}: {c.get('title','')[:80]}")


if __name__ == "__main__":
    main()
