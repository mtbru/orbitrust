"""
The signed record of a result.

The manifest holds what went in and what came out, never a name or an
address: the place is only the polygon.
It is serialised in a fixed way (keys sorted, no spaces, UTF-8) and
signed with an Ed25519 key that lives outside the repository.

verify checks, in this order: the signature against the published key,
the Copernicus traces of every product, and on request the stored
rasters against their SHA-256.

Usage:
    python -m orbitrust keygen --out ../keys/issuer.key
    python -m orbitrust verify results/records/r-1234
"""

import json
import time
import base64
import hashlib
import threading
from pathlib import Path
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

import httpx

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from orbitrust.config import settings
from orbitrust import texts, timestamp, trace
from orbitrust.contracts import PublicKey, VerifyCheck, VerifyReport

PUBLIC_KEY = Path(__file__).resolve().parents[2] / "keys" / "issuer.pub"
MANIFEST = "manifest.json"
SIGNATURE = "manifest.sig"
WHAT_IT_PROVES = (
    "The record proves who issued it, that it is unchanged, and which public"
    " Copernicus products went in."
)


def canonical(manifest):
    """The exact bytes that are signed."""
    return json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def keygen(private_path, public_path=PUBLIC_KEY):
    """Make a key pair; the private key goes outside the repository."""
    private_path = Path(private_path)
    if private_path.exists():
        raise FileExistsError(f"{private_path} exists; not overwriting a signing key")

    key = Ed25519PrivateKey.generate()
    private_path.parent.mkdir(parents=True, exist_ok=True)
    private_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    public_path.write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    return public_path


def private_key():
    path = settings().signing_key
    if path is None or not path.exists():
        raise RuntimeError("set ORBITRUST_SIGNING_KEY to the private key (orbitrust keygen)")
    return serialization.load_pem_private_key(path.read_bytes(), password=None)


def public_key(path=None):
    """
    The key at path; without one the public half of the configured
    signing key (ORBITRUST_SIGNING_KEY), else the repository's key, so
    a service publishes and checks the key it signs with.
    """
    if path is None:
        configured = settings().signing_key
        if configured is not None and configured.exists():
            return private_key().public_key()
        path = PUBLIC_KEY
    return serialization.load_pem_public_key(Path(path).read_bytes())


def raw_public(key):
    return key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def key_info(path=None):
    """The published key as the PublicKey contract."""
    raw = raw_public(public_key(path))
    return PublicKey(
        algorithm="Ed25519",
        key_id=hashlib.sha256(raw).hexdigest()[:16],
        public_key=base64.b64encode(raw).decode(),
    )


def manifest_for(result, rasters, traces):
    """
    The manifest of a result.

    rasters maps each pass time to the SHA-256 and products of its
    raster; traces maps each product name to its lookup.
    """
    passes = []
    for item in result.passes:
        stamp = item.time_utc.isoformat()
        passes.append(
            {
                **item.model_dump(mode="json", exclude={"neighbours"}),
                "raster_sha256": rasters.get(stamp, {}).get("sha256"),
            }
        )

    return {
        "record_id": result.record_id,
        "claim_id": result.claim_id,
        "issued_utc": result.record.issued_utc.isoformat(),
        "issuer_key_id": key_info().key_id,
        "engine": result.engine.model_dump(mode="json"),
        "method": result.method.model_dump(mode="json"),
        "building": {
            "id": result.building.id,
            "area_m2": result.building.area_m2,
            "footprint": result.building.footprint,
        },
        "chip": result.chip.model_dump(mode="json"),
        "claimed": result.claimed.model_dump(mode="json"),
        "passes": passes,
        "products": traces,
        "patches": result.patches.model_dump(mode="json"),
        "brackets": result.brackets.model_dump(mode="json"),
        "verdict": result.verdict,
        "verdict_text": result.verdict_text,
        "reasons": result.reasons,
        **({"notes": result.notes} if result.notes else {}),
        **({"stability": result.stability.model_dump(mode="json")} if result.stability else {}),
        "limits": texts.LIMITS,
        "what_it_proves": WHAT_IT_PROVES,
    }


def sign(manifest):
    """The base64 Ed25519 signature of the manifest bytes."""
    return base64.b64encode(private_key().sign(canonical(manifest))).decode()


def write(manifest, folder, stamp=True):
    """
    manifest.json, manifest.sig and, if the authority answers,
    manifest.tsr in the record's folder; returns the file names.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / MANIFEST).write_text(
        json.dumps(manifest, indent=1, sort_keys=True, ensure_ascii=False), encoding="utf-8"
    )
    (folder / SIGNATURE).write_text(sign(manifest) + "\n", encoding="ascii")
    files = [MANIFEST, SIGNATURE]
    if not stamp:
        return files

    try:
        token = timestamp.request_token(canonical(manifest))
    except (RuntimeError, OSError):
        return files

    (folder / timestamp.TOKEN).write_bytes(token)
    return files + [timestamp.TOKEN]


def folder_of(record_id):
    return settings().results / "records" / record_id


def check_signature(manifest, signature, key=None):
    key = key or public_key()
    try:
        key.verify(base64.b64decode(signature), canonical(manifest))
    except (InvalidSignature, ValueError):
        return VerifyCheck(name="signature", ok=False, detail="the signature does not match")
    return VerifyCheck(name="signature", ok=True, detail="Ed25519 signature matches the key")


# Products asked at once, over one connection.
TRACE_WORKERS = 8
# A fully positive trace check of the same products is reused this
# long: Copernicus was asked then and found every product unchanged.
TRACE_REUSE_S = 300
# Digest of the products -> (monotonic time, wall time, detail).
trace_answers = {}
trace_lock = threading.Lock()


def recheck_all(products):
    """(name, ok, detail) per product, a few at a time."""
    with httpx.Client() as client, ThreadPoolExecutor(TRACE_WORKERS) as pool:
        answers = pool.map(lambda stored: trace.recheck(stored, client), products.values())
        return [(name, *answer) for name, answer in zip(products, answers, strict=True)]


def check_traces(manifest, online):
    """
    Every product of the record asked again at Copernicus. A fully
    positive answer for the same products is reused for TRACE_REUSE_S
    and says when Copernicus was asked; a failure is never reused.
    """
    products = manifest.get("products", {})
    if not online:
        return VerifyCheck(name="copernicus_traces", ok=None, detail="not requested")
    if not products:
        return VerifyCheck(name="copernicus_traces", ok=None, detail="no products listed")

    key = hashlib.sha256(canonical(products)).hexdigest()
    with trace_lock:
        found = trace_answers.get(key)
    if found and time.monotonic() - found[0] < TRACE_REUSE_S:
        detail = f"{found[2]} (checked with Copernicus at {found[1]:%H:%M:%S} UTC)"
        return VerifyCheck(name="copernicus_traces", ok=True, detail=detail)

    failures = [f"{name}: {detail}" for name, ok, detail in recheck_all(products) if not ok]
    count = len(products) - len(failures)
    detail = f"{count} of {len(products)} products found, hashes unchanged"
    if failures:
        detail += "; " + "; ".join(failures[:3])
    else:
        with trace_lock:
            trace_answers[key] = (time.monotonic(), datetime.now(timezone.utc), detail)
    return VerifyCheck(name="copernicus_traces", ok=not failures, detail=detail)


def check_rasters(manifest, rerun):
    """Compare cached rasters with the SHA-256 in the manifest."""
    if not rerun:
        return VerifyCheck(name="rerun", ok=None, detail="not requested")

    stored = {item["time_utc"]: item.get("raster_sha256") for item in manifest["passes"]}
    root = settings().cache / "s1"
    found = {}
    for path in root.glob("*/*.json"):
        meta = json.loads(path.read_text())
        found[meta.get("sha256")] = path
    missing = [time for time, digest in stored.items() if digest and digest not in found]
    if missing:
        return VerifyCheck(
            name="rerun", ok=False, detail=f"{len(missing)} rasters differ or are not cached"
        )
    return VerifyCheck(name="rerun", ok=True, detail=f"{len(stored)} rasters match their SHA-256")


def check_timestamp(manifest, token):
    if token is None:
        return VerifyCheck(name="timestamp", ok=None, detail="no timestamp token in this record")
    try:
        ok, moment = timestamp.check_token(canonical(manifest), token)
    except RuntimeError as error:
        return VerifyCheck(name="timestamp", ok=None, detail=str(error))

    if not ok:
        return VerifyCheck(name="timestamp", ok=False, detail="the token does not match")
    when = f"{moment:%d %b %Y %H:%M} UTC" if moment else "an unread time"
    return VerifyCheck(name="timestamp", ok=True, detail=f"freetsa.org stamped it at {when}")


def verify(manifest, signature, online=False, rerun=False, key=None, token=None):
    """All checks of a record, as the VerifyReport contract."""
    checks = [
        check_signature(manifest, signature, key),
        check_timestamp(manifest, token),
        check_traces(manifest, online),
        check_rasters(manifest, rerun),
    ]
    return VerifyReport(
        record_id=manifest.get("record_id", "unknown"),
        ok=all(check.ok is not False for check in checks),
        checked_utc=datetime.now(timezone.utc),
        checks=checks,
    )


def verify_folder(folder, online=False, rerun=False):
    folder = Path(folder)
    manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    signature = (folder / SIGNATURE).read_text(encoding="ascii").strip()
    token_path = folder / timestamp.TOKEN
    token = token_path.read_bytes() if token_path.exists() else None
    return verify(manifest, signature, online, rerun, token=token)
