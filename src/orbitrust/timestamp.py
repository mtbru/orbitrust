"""
RFC 3161 timestamps on records from freetsa.org, made with openssl.

Only the SHA-256 of the signed manifest bytes leaves the machine.
The token proves that the record existed at the stated time; the
authority's public certificates are in keys/freetsa/ (downloaded from
https://freetsa.org/files/ on 28 Nov 2026).
"""

import re
import shutil
import tempfile
import subprocess
from pathlib import Path
from datetime import datetime, timezone

import httpx

from orbitrust import net

TSA_URL = "https://freetsa.org/tsr"
CERTS = Path(__file__).resolve().parents[2] / "keys" / "freetsa"
TOKEN = "manifest.tsr"
TIME_LINE = re.compile(r"Time stamp: (.+)")


def openssl():
    found = shutil.which("openssl")
    if found is None:
        raise RuntimeError("openssl is not installed")
    return found


def run(arguments):
    return subprocess.run(
        [openssl(), *arguments], capture_output=True, text=True, timeout=60, check=False
    )


def request_token(data, client=None):
    """A timestamp token (DER bytes) for the given bytes."""
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "data"
        query = Path(folder) / "query.tsq"
        source.write_bytes(data)
        made = run(["ts", "-query", "-data", str(source), "-sha256", "-cert", "-out", str(query)])
        if made.returncode != 0:
            raise RuntimeError(f"openssl ts -query failed: {made.stderr[-300:]}")

        client = client or httpx.Client()
        headers = {"Content-Type": "application/timestamp-query"}
        reply = net.request(client, "POST", TSA_URL, content=query.read_bytes(), headers=headers)
        return reply.content


def check_token(data, token):
    """Whether the token matches the bytes, and the time it states."""
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "data"
        reply = Path(folder) / "reply.tsr"
        source.write_bytes(data)
        reply.write_bytes(token)
        checked = run(
            [
                "ts",
                "-verify",
                "-data",
                str(source),
                "-in",
                str(reply),
                "-CAfile",
                str(CERTS / "cacert.pem"),
                "-untrusted",
                str(CERTS / "tsa.crt"),
            ]
        )
        text = run(["ts", "-reply", "-in", str(reply), "-text"]).stdout

    found = TIME_LINE.search(text)
    moment = None
    if found:
        stamp = re.sub(r"\.\d+", "", found.group(1).strip())
        moment = datetime.strptime(stamp, "%b %d %H:%M:%S %Y %Z")
        moment = moment.replace(tzinfo=timezone.utc)
    return "Verification: OK" in checked.stdout + checked.stderr, moment
