"""
Command line of the orbitrust package.

serve runs the HTTP service, schemas writes the JSON schemas of the
contracts, check runs one claim, batch runs a CSV of claims, verify
checks a record, keygen makes the issuer's signing key.

Usage:
    python -m orbitrust serve --mock
    python -m orbitrust check claim.json
    python -m orbitrust batch claims.csv --label demo
    python -m orbitrust verify results/records/r-1234 --online
    python -m orbitrust keygen --out ../orbitrust-keys/issuer.key
"""

import sys
import json
import time
import argparse
from pathlib import Path

import uvicorn

from orbitrust import __version__, record
from orbitrust.contracts import Claim, MODELS
from orbitrust.service.backend import EngineBackend
from orbitrust.service.app import claims_from_csv, create_app

SCHEMAS = Path(__file__).resolve().parents[2] / "contracts" / "schemas"
POLL_S = 2


def serve(args):
    uvicorn.run(create_app(mock=args.mock or None), host=args.host, port=args.port)
    return 0


def schemas(args):
    args.out.mkdir(parents=True, exist_ok=True)

    for name, model in sorted(MODELS.items()):
        path = args.out / f"{name}.schema.json"
        path.write_text(json.dumps(model.model_json_schema(), indent=2) + "\n", encoding="utf-8")
        print("wrote", path)

    return 0


def check(args):
    claim = Claim.model_validate_json(Path(args.claim).read_text(encoding="utf-8"))
    backend = EngineBackend()
    job = backend.submit_claim(claim)
    while backend.job(job.job_id).state in ["queued", "running"]:
        time.sleep(POLL_S)
        print(backend.job(job.job_id).message, file=sys.stderr)

    finished = backend.job(job.job_id)
    if finished.state == "failed":
        print("failed:", finished.error, file=sys.stderr)
        return 1

    result = backend.result(claim.claim_id)
    print(result.verdict, "|", result.verdict_text)
    print("record", result.record_id, "in", record.folder_of(result.record_id))
    return 0


def read_claims(path):
    """Claims from a CSV of pins, or a JSON list (with outlines)."""
    text = Path(path).read_text(encoding="utf-8")
    if path.endswith(".json"):
        return [Claim.model_validate(item) for item in json.loads(text)["claims"]]
    return claims_from_csv(text)


def batch(args):
    claims = read_claims(args.csv)
    backend = EngineBackend()
    accepted = backend.submit_batch(claims, args.label)
    while backend.job(accepted.job_id).state in ["queued", "running"]:
        time.sleep(POLL_S)

    found = backend.batch(accepted.batch_id)
    print(accepted.batch_id, found.counts)
    return 0


def verify(args):
    report = record.verify_folder(args.folder, online=args.online, rerun=args.rerun)
    for item in report.checks:
        mark = {True: "ok  ", False: "FAIL", None: "--  "}[item.ok]
        print(mark, item.name, "-", item.detail)
    return 0 if report.ok else 1


def keygen(args):
    print("public key written to", record.keygen(args.out))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="orbitrust", description=__doc__.splitlines()[1])
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    serve_parser = commands.add_parser("serve", help="run the HTTP service")
    serve_parser.add_argument("--mock", action="store_true", help="answer from examples")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8000)
    serve_parser.set_defaults(func=serve)

    schema_parser = commands.add_parser("schemas", help="write the JSON schemas")
    schema_parser.add_argument("--out", type=Path, default=SCHEMAS)
    schema_parser.set_defaults(func=schemas)

    check_parser = commands.add_parser("check", help="run the engine on one claim file")
    check_parser.add_argument("claim")
    check_parser.set_defaults(func=check)

    batch_parser = commands.add_parser("batch", help="run the engine on a CSV of claims")
    batch_parser.add_argument("csv", help="claims as CSV (pins) or JSON")
    batch_parser.add_argument("--label", default="")
    batch_parser.set_defaults(func=batch)

    verify_parser = commands.add_parser("verify", help="check a signed record")
    verify_parser.add_argument("folder")
    verify_parser.add_argument("--online", action="store_true", help="recheck the traces")
    verify_parser.add_argument("--rerun", action="store_true", help="recheck the rasters")
    verify_parser.set_defaults(func=verify)

    key_parser = commands.add_parser("keygen", help="make the issuer's signing key")
    key_parser.add_argument("--out", type=Path, required=True)
    key_parser.set_defaults(func=keygen)

    args = parser.parse_args(argv)
    return args.func(args)
