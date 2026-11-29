"""
A backend that answers every endpoint from contracts/examples.

Submitted claims and batches are kept in memory, so a front end can
run the whole flow (submit, poll, show, verify) before the engine works.

All numbers in the examples are made up; pictures are grey placeholders.
"""

import html
import json
import itertools
from pathlib import Path
from datetime import datetime, timezone

from orbitrust import certificate_pdf
from orbitrust.service import common
from orbitrust.contracts import (
    AreaAnswer,
    AreaState,
    BacktestReport,
    Batch,
    BatchAccepted,
    BatchList,
    BatchSummary,
    BuildingList,
    CellGrid,
    Context,
    Coverage,
    Estimate,
    ExampleList,
    Footprint,
    GeocodeHit,
    GeocodeResult,
    Job,
    JobList,
    PublicKey,
    Record,
    Result,
    Status,
    VerifyReport,
)

EXAMPLES = Path(__file__).resolve().parents[3] / "contracts" / "examples"
# Canned answers of /api/suggest: places of the back-test cases.
SUGGESTIONS = [
    GeocodeHit(
        label="Example only: Epicentr K, Neskorenykh St 9A (Heroiv Pratsi), Kharkiv, Ukraine",
        lat=50.02811,
        lon=36.33462,
        kind="retail",
    ),
    GeocodeHit(
        label="Example only: Drama Theatre, Mariupol, Ukraine",
        lat=47.09603,
        lon=37.54859,
        kind="theatre",
    ),
    GeocodeHit(
        label="Example only: Amstor mall, Kremenchuk, Ukraine",
        lat=49.0701,
        lon=33.42487,
        kind="retail",
    ),
    GeocodeHit(
        label="Example only: Novus, Tsentralna St 2, Irpin, Ukraine",
        lat=50.5176,
        lon=30.24795,
        kind="supermarket",
    ),
]


def load(name):
    """Read one example file as a dict."""
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def now():
    return datetime.now(timezone.utc)


def render_certificate(result, lang):
    """A bare HTML stand-in for the certificate page."""
    record = html.escape(result.record_id)
    qr_url = html.escape(result.record.qr_url or "")
    year = result.claimed.claimed_date.year
    parts = [
        f'<!doctype html><html lang="{html.escape(lang)}">',
        '<head><meta charset="utf-8">',
        f"<title>Certificate {record}</title></head>",
        "<body><h1>Certificate (mock)</h1>",
        f"<p>Record {record}, claim {html.escape(result.claim_id)},",
        f" {html.escape(result.label)}</p>",
        f"<p><strong>{html.escape(result.verdict_text)}</strong></p>",
    ]
    for image in result.images:
        parts.append(f'<figure><img src="{html.escape(image.url)}" width="300" alt="">')
        parts.append(f"<figcaption>{html.escape(image.title)}</figcaption></figure>")
    parts.append("<ul>")
    parts.extend(f"<li>{html.escape(line)}</li>" for line in result.limits)
    parts.append("</ul>")
    parts.append(f'<img src="{qr_url}" alt="QR">')
    parts.append(f"<p>Contains modified Copernicus Sentinel data {year}</p>")
    parts.append("</body></html>")
    return "".join(parts)


class MockBackend:
    """Answers from the example files; remembers what was submitted."""

    def __init__(self):
        self.jobs = {}
        self.stored_batches = {}
        self.certificate_pngs = {}
        self.areas = set()
        self.counter = itertools.count(1)

    def next_id(self, prefix):
        return f"{prefix}-{next(self.counter):04d}"

    def known_claims(self):
        return {job.claim_id for job in self.jobs.values()} | {load("result")["claim_id"]}

    def status(self):
        return Status.model_validate(load("status"))

    def method(self):
        return common.method_info()

    def scorers(self):
        raise NotImplementedError("the mock has no detection methods; it answers with examples")

    def geocode(self, query):
        return GeocodeResult.model_validate(load("geocode") | {"query": query})

    def suggest(self, query, lang="en"):
        words = [word for word in query.lower().split() if len(word) >= 3]
        hits = [
            hit
            for hit in SUGGESTIONS
            if words and any(word in hit.label.lower() for word in words)
        ]
        return GeocodeResult(query=query, hits=hits)

    def footprint(self, lat, lon, osm_id=None):
        return Footprint.model_validate(load("footprint"))

    def buildings(self, bbox):
        return BuildingList.model_validate(load("buildings") | {"bbox": bbox})

    def coverage(self, lat, lon, start, end):
        return Coverage.model_validate(load("coverage"))

    def estimate(self, lat, lon, claimed_date, osm_id=None):
        return Estimate.model_validate(load("estimate"))

    def examples(self):
        return ExampleList.model_validate(load("examples"))

    def submit_claim(self, claim):
        job = Job.model_validate(load("job")).model_copy(
            update={
                "job_id": self.next_id("job"),
                "claim_id": claim.claim_id,
                "created_utc": now(),
                "updated_utc": now(),
            }
        )
        self.jobs[job.job_id] = job
        return job

    def job(self, job_id):
        return self.jobs[job_id]

    def job_list(self):
        jobs = sorted(self.jobs.values(), key=lambda job: job.created_utc, reverse=True)
        return JobList(jobs=jobs)

    def result(self, claim_id):
        if claim_id not in self.known_claims():
            raise KeyError(claim_id)

        data = load("result")
        text = json.dumps(data).replace(data["claim_id"], claim_id)
        return Result.model_validate(json.loads(text))

    def certificate(self, claim_id, lang):
        return render_certificate(self.result(claim_id), lang)

    def certificate_pdf(self, claim_id, lang):
        """The real PDF layout over the example result and key."""
        result = self.result(claim_id)
        names = {image.name for image in result.images}

        def picture(name):
            return self.image(claim_id, name) if name in names else None

        return certificate_pdf.render(result, lang, load("key")["key_id"], picture)

    def certificate_png(self, claim_id, lang):
        key = (claim_id, lang)
        if key not in self.certificate_pngs:
            pdf = self.certificate_pdf(claim_id, lang)
            self.certificate_pngs[key] = common.first_page_png(pdf)
        return self.certificate_pngs[key]

    def image(self, claim_id, name):
        image = {item.name: item for item in self.result(claim_id).images}[name]
        return common.placeholder_png(image.width, image.height, f"example: {image.title}")

    def cells(self, claim_id, cell_m=None):
        """The struck store's real 30 m cells, for every known claim."""
        if claim_id not in self.known_claims():
            raise KeyError(claim_id)
        return CellGrid.model_validate(load("cells") | {"claim_id": claim_id})

    def start_area(self, claim_id):
        if claim_id not in self.known_claims():
            raise KeyError(claim_id)
        self.areas.add(claim_id)
        return AreaState(claim_id=claim_id, state="running")

    def area(self, claim_id):
        """The struck store's real area answer once asked for."""
        if claim_id not in self.areas:
            raise KeyError(f"no area check asked for {claim_id}")
        return AreaAnswer.model_validate(load("area") | {"claim_id": claim_id})

    def qr(self, claim_id):
        return common.qr_png(self.result(claim_id).record.verify_url or claim_id)

    def context(self, claim_id):
        if claim_id not in self.known_claims():
            raise KeyError(claim_id)

        return Context.model_validate(load("context") | {"claim_id": claim_id})

    def file(self, claim_id, name):
        if name != "manifest.json":
            raise KeyError(name)

        return self.result(claim_id).model_dump_json(indent=2).encode()

    def record(self, record_id):
        example = Record.model_validate(load("record"))
        if record_id != example.record_id:
            raise KeyError(record_id)

        return example

    def record_file(self, record_id, name):
        return self.file(self.record(record_id).claim_id, name)

    def submit_batch(self, claims, label):
        batch_id = self.next_id("batch")
        example = Batch.model_validate(load("batch"))
        self.stored_batches[batch_id] = example.model_copy(
            update={"batch_id": batch_id, "label": label, "created_utc": now()}
        )
        return BatchAccepted(batch_id=batch_id, job_id=self.next_id("job"), claims=len(claims))

    def batches(self):
        stored = [Batch.model_validate(load("batch"))] + list(self.stored_batches.values())
        return BatchList(
            batches=[
                BatchSummary(
                    batch_id=batch.batch_id,
                    label=batch.label,
                    created_utc=batch.created_utc,
                    state=batch.state,
                    rows_total=batch.rows_total,
                    counts=batch.counts,
                )
                for batch in stored
            ]
        )

    def batch(self, batch_id):
        example = Batch.model_validate(load("batch"))
        if batch_id == example.batch_id:
            return example

        return self.stored_batches[batch_id]

    def verify(self, request):
        report = VerifyReport.model_validate(load("verify"))
        record_id = request.record_id or report.record_id
        return report.model_copy(update={"record_id": record_id, "checked_utc": now()})

    def key(self):
        return PublicKey.model_validate(load("key"))

    def backtest(self):
        return BacktestReport.model_validate(load("backtest"))
