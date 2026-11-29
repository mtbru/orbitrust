"""
HTTP endpoints for claims, batches, records, pictures and checks.

With mock mode every endpoint answers from contracts/examples, so the
front end can be built before the engine runs.
The endpoint list and examples are in docs/api.md; interactive docs
are served at /docs.

Usage:
    python -m orbitrust serve --mock
"""

import io
import csv
import json
from datetime import date
from enum import IntEnum
from typing import Literal

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response

from orbitrust import __version__, certificate_pdf
from orbitrust.config import settings
from orbitrust.service import common, estimate, methods, pages
from orbitrust.service.mock import MockBackend
from orbitrust.service.backend import EngineBackend, Refused
from orbitrust.contracts import (
    AreaAnswer,
    AreaState,
    BacktestReport,
    Batch,
    BatchAccepted,
    BatchList,
    BuildingList,
    CellGrid,
    Claim,
    Context,
    Coverage,
    Estimate,
    ExampleList,
    Footprint,
    GeocodeResult,
    Job,
    JobList,
    MethodInfo,
    Pin,
    PublicKey,
    Record,
    Result,
    ScorerList,
    Status,
    VerifyReport,
    VerifyRequest,
)

CSV_COLUMNS = ["claim_id", "label", "lat", "lon", "claimed_date"]
PNG = "image/png"
PDF = "application/pdf"

router = APIRouter(prefix="/api")


def backend(request):
    """The backend this app was created with."""
    return request.app.state.backend


def claims_from_csv(text):
    """Read claims from CSV with the columns in CSV_COLUMNS."""
    rows = csv.DictReader(io.StringIO(text))
    missing = [column for column in CSV_COLUMNS if column not in (rows.fieldnames or [])]
    if missing:
        raise ValueError(f"CSV is missing the columns {missing}")

    return [
        Claim(
            claim_id=row["claim_id"],
            label=row["label"],
            pin=Pin(lat=float(row["lat"]), lon=float(row["lon"])),
            claimed_date=row["claimed_date"],
        )
        for row in rows
    ]


@router.get("/health")
def health(request: Request):
    return {"status": "ok", "version": __version__, "mock": request.app.state.mock}


@router.get("/status", response_model=Status)
def status(request: Request):
    return backend(request).status()


@router.get("/method", response_model=MethodInfo)
def method(request: Request):
    return backend(request).method()


@router.get("/scorers", response_model=ScorerList)
def scorers(request: Request):
    """The detection methods a claim may name in its scorer field."""
    return backend(request).scorers()


@router.get("/geocode", response_model=GeocodeResult)
def geocode(request: Request, q: str):
    return backend(request).geocode(q)


@router.get("/suggest", response_model=GeocodeResult)
def suggest(request: Request, q: str, lang: str = "en"):
    """
    Up to six places while typing (OpenStreetMap data via Photon), in
    the shape of /geocode.
    """
    return backend(request).suggest(q, lang)


@router.get("/footprints", response_model=Footprint)
def footprints(request: Request, lat: float, lon: float, osm_id: str | None = None):
    """
    The outline under a point, or of the place an address search hit
    names (osm_id "way/53315512"); 404 if none.
    """
    return backend(request).footprint(lat, lon, osm_id)


@router.get("/buildings", response_model=BuildingList)
def buildings(request: Request, bbox: str):
    return backend(request).buildings(common.parse_bbox(bbox))


@router.get("/coverage", response_model=Coverage)
def coverage(request: Request, lat: float, lon: float, start: date, end: date):
    if start >= end:
        raise ValueError("start must be before end")

    return backend(request).coverage(lat, lon, start, end)


@router.get("/estimate", response_model=Estimate)
def estimate_check(
    request: Request, lat: float, lon: float, date: date, osm_id: str | None = None
):
    """What a check of the building here (or osm_id) would cost."""
    return backend(request).estimate(lat, lon, date, osm_id)


@router.get("/examples", response_model=ExampleList)
def examples(request: Request):
    """Buildings with a known event, offered under the search field."""
    return backend(request).examples()


@router.post(
    "/claims",
    response_model=Job,
    status_code=202,
    responses={409: {"description": "not cached: resend with confirm true (detail, estimate)"}},
)
def submit_claim(request: Request, claim: Claim):
    return backend(request).submit_claim(claim)


@router.get("/jobs", response_model=JobList)
def jobs(request: Request):
    """The latest jobs, newest first, for debugging."""
    return backend(request).job_list()


@router.get("/jobs/{job_id}", response_model=Job)
def job(request: Request, job_id: str):
    return backend(request).job(job_id)


@router.get("/results/{claim_id}", response_model=Result)
def result(request: Request, claim_id: str):
    return backend(request).result(claim_id)


@router.get("/results/{claim_id}/certificate", response_class=HTMLResponse)
def certificate(request: Request, claim_id: str, lang: str = "en"):
    return backend(request).certificate(claim_id, lang)


@router.get(
    "/results/{claim_id}/certificate.pdf",
    response_class=Response,
    responses={200: {"content": {PDF: {}}, "description": "the certificate, one A4 page"}},
)
def certificate_file(
    request: Request, claim_id: str, lang: Literal["en", "uk"] = "en", download: bool = False
):
    chosen = backend(request)
    data = chosen.certificate_pdf(claim_id, lang)
    name = certificate_pdf.file_name(chosen.result(claim_id).record_id)
    disposition = "attachment" if download else "inline"
    headers = {"Content-Disposition": f'{disposition}; filename="{name}"'}
    return Response(data, media_type=PDF, headers=headers)


@router.get(
    "/results/{claim_id}/certificate.png",
    response_class=Response,
    responses={200: {"content": {PNG: {}}, "description": "page 1 of the certificate PDF"}},
)
def certificate_picture(request: Request, claim_id: str, lang: Literal["en", "uk"] = "en"):
    return Response(backend(request).certificate_png(claim_id, lang), media_type=PNG)


@router.get("/results/{claim_id}/images/{name}")
def image(request: Request, claim_id: str, name: str):
    return Response(backend(request).image(claim_id, name), media_type=PNG)


class CellSize(IntEnum):
    """The cell edge of GET /results/{id}/cells, in metres."""

    pixel = 10
    cell = 30


@router.get("/results/{claim_id}/cells", response_model=CellGrid)
def cells(request: Request, claim_id: str, cell_m: CellSize | None = None):
    """
    Departure around the building per pass, per 30 m cell or 10 m
    pixel (default ORBITRUST_HEAT_M); 404 if none.
    """
    return backend(request).cells(claim_id, None if cell_m is None else int(cell_m))


@router.post("/results/{claim_id}/area", response_model=AreaState, status_code=202)
def start_area(request: Request, claim_id: str):
    """Start checking every building in the claim's view."""
    return backend(request).start_area(claim_id)


@router.get("/results/{claim_id}/area", response_model=AreaAnswer | AreaState)
def area(request: Request, claim_id: str):
    """The answer; {state: running} while it runs; 404 if not asked."""
    return backend(request).area(claim_id)


@router.get("/results/{claim_id}/qr.png")
def qr(request: Request, claim_id: str):
    return Response(backend(request).qr(claim_id), media_type=PNG)


@router.get("/results/{claim_id}/context", response_model=Context)
def context(request: Request, claim_id: str):
    return backend(request).context(claim_id)


@router.get("/results/{claim_id}/files/{name}")
def file(request: Request, claim_id: str, name: str):
    media = "application/json" if name.endswith(".json") else "application/octet-stream"
    return Response(backend(request).file(claim_id, name), media_type=media)


@router.get("/records/{record_id}", response_model=Record)
def record(request: Request, record_id: str):
    return backend(request).record(record_id)


@router.get("/records/{record_id}/files/{name}")
def record_file(request: Request, record_id: str, name: str):
    media = "application/json" if name.endswith(".json") else "application/octet-stream"
    return Response(backend(request).record_file(record_id, name), media_type=media)


@router.post("/batches", response_model=BatchAccepted, status_code=202)
async def submit_batch(request: Request, label: str = "", scorer: str | None = None):
    body = (await request.body()).decode("utf-8")
    if request.headers.get("content-type", "").startswith("text/csv"):
        claims = [claim.model_copy(update={"scorer": scorer}) for claim in claims_from_csv(body)]
    else:
        payload = json.loads(body)
        if not isinstance(payload, dict) or "claims" not in payload:
            raise ValueError('the JSON body needs a "claims" list')
        claims = [Claim.model_validate(item) for item in payload["claims"]]
        label = label or payload.get("label", "")

    return backend(request).submit_batch(claims, label)


@router.get("/batches", response_model=BatchList)
def batches(request: Request):
    return backend(request).batches()


@router.get("/batches/{batch_id}", response_model=Batch)
def batch(request: Request, batch_id: str):
    return backend(request).batch(batch_id)


@router.get("/batches/{batch_id}/export.csv")
def batch_export_csv(request: Request, batch_id: str):
    return Response(common.batch_csv(backend(request).batch(batch_id)), media_type="text/csv")


@router.get("/batches/{batch_id}/export.geojson")
def batch_export_geojson(request: Request, batch_id: str):
    text = common.batch_geojson(backend(request).batch(batch_id))
    return Response(text, media_type="application/geo+json")


@router.post("/verify", response_model=VerifyReport)
def verify(request: Request, check: VerifyRequest):
    return backend(request).verify(check)


@router.get("/key", response_model=PublicKey)
def key(request: Request):
    return backend(request).key()


@router.get("/backtest", response_model=BacktestReport)
def backtest(request: Request):
    return backend(request).backtest()


def not_found(request, error):
    return JSONResponse({"detail": f"not found: {error}"}, status_code=404)


def not_built(request, error):
    return JSONResponse({"detail": str(error)}, status_code=501)


def refused(request, error):
    return JSONResponse({"detail": f"refused: {error}"}, status_code=403)


def unavailable(request, error):
    return JSONResponse({"detail": str(error)}, status_code=503)


def needs_confirm(request, error):
    return JSONResponse(
        {"detail": str(error), "estimate": error.estimate.model_dump(mode="json")},
        status_code=409,
    )


def bad_input(request, error):
    return JSONResponse({"detail": str(error)}, status_code=422)


def create_app(mock=None):
    """Build the app; mock=None takes the mode from ORBITRUST_MOCK."""
    mock = settings().mock if mock is None else mock

    app = FastAPI(title="OrbiTrust", version=__version__)
    app.state.mock = mock
    app.state.backend = MockBackend() if mock else EngineBackend()
    app.include_router(router)
    app.include_router(pages.router)

    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"])
    app.add_exception_handler(KeyError, not_found)
    app.add_exception_handler(NotImplementedError, not_built)
    app.add_exception_handler(Refused, refused)
    app.add_exception_handler(methods.Unavailable, unavailable)
    app.add_exception_handler(estimate.NeedsConfirm, needs_confirm)
    app.add_exception_handler(ValueError, bad_input)
    return app
