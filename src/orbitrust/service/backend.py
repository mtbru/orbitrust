"""
What the endpoints need from a backend, and the real one.

Both backends (mock and engine) have the same methods.
Each method returns a model from orbitrust.contracts (or bytes, HTML
or text where noted), raises KeyError when an id is unknown, or raises
Refused when a safeguard applies.

The engine backend runs claims and batches in background threads and
keeps results as files (see orbitrust.store); jobs live in memory.
"""

import re
import hashlib
import json
import time
import uuid
import logging
import functools
import threading
from pathlib import Path
from datetime import date, datetime, timedelta, timezone

import httpx

from orbitrust.service import area, common, estimate, methods
from orbitrust.config import settings
from orbitrust import (
    __version__,
    catalogue,
    cells,
    certificate,
    certificate_pdf,
    config,
    context,
    engine,
    footprints,
    optical,
    rasters,
    record,
    scoring,
    store,
    timestamp,
)
from orbitrust.contracts import (
    AreaAnswer,
    AreaState,
    BacktestCase,
    BacktestReport,
    Batch,
    BatchAccepted,
    BatchList,
    BatchRow,
    BatchSummary,
    BuildingGroup,
    BuildingList,
    Coverage,
    Footprint,
    GeocodeHit,
    GeocodeResult,
    Job,
    JobList,
    OpticalScene,
    PassInfo,
    Quota,
    Record,
    Status,
)

GEOCODE_URL = "https://nominatim.openstreetmap.org/search"
JOBS_LISTED = 50
LOST_JOB = "the service was restarted while this check ran; run it again"
GEOCODE_AGENT = "orbitrust-hackathon-demo/0.1"
GEOCODE_PAUSE_S = 1.1
# Search-as-you-type: Nominatim's usage policy forbids autocomplete;
# Photon (OpenStreetMap data, komoot) is meant for it under fair use.
SUGGEST_URL = "https://photon.komoot.io/api"
SUGGEST_PAUSE_S = 0.2
SUGGEST_LANGS = {"en", "de", "fr"}
SUGGEST_HITS = 6
SUGGEST_MIN_CHARS = 3
SUGGEST_CACHE_S = 600
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$")
BACKTEST = Path(__file__).resolve().parents[3] / "backtest" / "out" / "summary.json"
QUOTA_REQUESTS = 10000
QUOTA_UNITS = 10000.0
REVIEW_VERDICTS = ["date_differs", "inconclusive"]
LOG = logging.getLogger(__name__)
CHIP_MARGIN_M = 450


class Refused(Exception):
    """A safeguard applies: too recent an event or an excluded site."""


def safe_id(value):
    """Ids end up in paths; allow only plain names."""
    if not SAFE_ID.match(value) or ".." in value:
        raise KeyError(value)
    return value


def now():
    return datetime.now(timezone.utc)


def check_date(claim):
    """Refuse claims about events younger than MIN_EVENT_AGE_DAYS."""
    youngest = date.today() - timedelta(days=config.MIN_EVENT_AGE_DAYS)
    if claim.claimed_date > youngest:
        raise Refused(f"no result for events younger than {config.MIN_EVENT_AGE_DAYS} days")


def check_safeguards(claim, place):
    """Refuse recent events and excluded sites."""
    check_date(claim)
    if place.get("excluded"):
        raise Refused(place["excluded_reason"])


def place_for(claim):
    """The outline of a claim, with its exclusion check."""
    return engine.resolve_footprint(claim)


def shared_chip(place, claimed_date, chips):
    """
    A chip whose rasters are already there, if the building lies well
    inside it: first one of this batch with the same claimed date, then
    any chip in the cache.

    Claims in one district then share one stack of rasters.
    """
    lon, lat = engine.centre_of(place["footprint"])
    for chip, day in chips:
        if day == claimed_date and cells.holds(chip, lon, lat, CHIP_MARGIN_M):
            return chip
    for chip in cells.cached_chips(settings().cache / "s1"):
        if cells.holds(chip, lon, lat, CHIP_MARGIN_M):
            chips.append([chip, claimed_date])
            return chip

    chip = cells.chip_around(lon, lat)
    chips.append([chip, claimed_date])
    return chip


def for_claim(result, claim, group):
    """A group's result for one claim, with its own record id."""
    record_id = f"r-{uuid.uuid4().hex[:12]}"
    return result.model_copy(
        update={
            "claim_id": claim.claim_id,
            "label": claim.label,
            "record_id": record_id,
            "record": result.record.model_copy(update={"record_id": record_id}),
            "group": group,
        }
    )


OSM_KINDS = {"W": "way", "R": "relation", "way": "way", "relation": "relation"}


def osm_ref(osm_type, osm_id):
    """The "way/…" or "relation/…" a geocoder hit names, else None."""
    kind = OSM_KINDS.get(osm_type or "")
    if kind is None or osm_id is None:
        return None
    return f"{kind}/{int(osm_id)}"


def suggestion(feature):
    """A Photon feature as a GeocodeHit: name, street, place."""
    props = feature.get("properties", {})
    coordinates = (feature.get("geometry") or {}).get("coordinates")
    if not coordinates:
        return None
    street = " ".join(filter(None, [props.get("street"), props.get("housenumber")]))
    parts = [
        props.get("name"),
        street,
        props.get("district"),
        props.get("city"),
        props.get("state"),
        props.get("country"),
    ]
    label = []
    for part in parts:
        if part and part not in label:
            label.append(part)
    return GeocodeHit(
        label=", ".join(label),
        lat=float(coordinates[1]),
        lon=float(coordinates[0]),
        kind=props.get("osm_value") or props.get("type") or "",
        osm_id=osm_ref(props.get("osm_type"), props.get("osm_id")),
    )


class EngineBackend:
    """The real backend: engine, record and checks."""

    def __init__(self):
        self.lock = threading.Lock()
        self.jobs = {}
        self.batches_running = {}
        self.last_geocode = 0.0
        self.review_scorers = {}
        self.last_suggest = 0.0
        self.suggestions = {}
        self.areas_running = set()

    def job_path(self, job_id):
        return settings().results / "jobs" / f"{safe_id(job_id)}.json"

    def keep_job(self, job):
        """Hold a job in memory and on disk (with the lock held)."""
        self.jobs[job.job_id] = job
        path = self.job_path(job.job_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(job.model_dump_json(), encoding="utf-8")

    def update_job(self, job_id, **changes):
        with self.lock:
            job = self.jobs[job_id]
            self.keep_job(job.model_copy(update={**changes, "updated_utc": now()}))

    def stored_job(self, job_id):
        """
        A job of an earlier run of the service, from disk. One that was
        still queued or running there was lost with that process: it
        answers as failed with the reason, so a page stops waiting.
        """
        path = self.job_path(job_id)
        if not path.exists():
            raise KeyError(job_id)
        job = Job.model_validate_json(path.read_text(encoding="utf-8"))
        if job.state in ("queued", "running"):
            job = job.model_copy(
                update={
                    "state": "failed",
                    "message": "failed",
                    "error": LOST_JOB,
                    "updated_utc": now(),
                }
            )
            self.keep_job(job)
        return job

    def status(self):
        usage = rasters.usage_this_month()
        results = len(list((settings().results / "claims").glob("*/result.json")))
        cached = len(list((settings().cache / "s1").glob("*/*.tif")))
        return Status(
            version=__version__,
            mock=False,
            scorers=sorted(scoring.SCORERS),
            cached_passes=cached,
            results=results,
            quota=Quota(
                month=now().strftime("%Y-%m"),
                requests_used=usage["requests"],
                requests_limit=QUOTA_REQUESTS,
                processing_units_used=round(usage["units"], 2),
                processing_units_limit=QUOTA_UNITS,
            ),
        )

    def method(self):
        return common.method_info()

    def scorers(self):
        return methods.listing()

    def geocode(self, query):
        with self.lock:
            wait = self.last_geocode + GEOCODE_PAUSE_S - time.time()
            if wait > 0:
                time.sleep(wait)
            self.last_geocode = time.time()

        params = {
            "q": query,
            "format": "jsonv2",
            "limit": config.MAX_GEOCODE_HITS,
        }
        countries = settings().geocode_countries
        if countries:
            params["countrycodes"] = ",".join(countries)
        headers = {"User-Agent": GEOCODE_AGENT}
        with httpx.Client() as client:
            reply = client.get(GEOCODE_URL, params=params, headers=headers, timeout=20)
        reply.raise_for_status()
        hits = [
            GeocodeHit(
                label=item.get("display_name", ""),
                lat=float(item["lat"]),
                lon=float(item["lon"]),
                kind=item.get("type", ""),
                osm_id=osm_ref(item.get("osm_type"), item.get("osm_id")),
            )
            for item in reply.json()
        ]
        return GeocodeResult(query=query, hits=hits)

    def suggest(self, query, lang="en"):
        """Places while the claimant types (Photon), cached briefly."""
        text = " ".join(query.split())
        if len(text) < SUGGEST_MIN_CHARS:
            return GeocodeResult(query=query, hits=[])
        countries = settings().geocode_countries
        key = (text.lower(), tuple(countries), lang)
        with self.lock:
            found = self.suggestions.get(key)
            if found and found[0] > time.time() - SUGGEST_CACHE_S:
                return found[1].model_copy(update={"query": query})
            wait = self.last_suggest + SUGGEST_PAUSE_S - time.time()
            if wait > 0:
                time.sleep(wait)
            self.last_suggest = time.time()

        params = [("q", text), ("limit", SUGGEST_HITS)]
        if lang in SUGGEST_LANGS:
            params.append(("lang", lang))
        params += [("countrycode", code.upper()) for code in countries]
        headers = {"User-Agent": GEOCODE_AGENT}
        with httpx.Client() as client:
            reply = client.get(SUGGEST_URL, params=params, headers=headers, timeout=10)
        reply.raise_for_status()
        hits = [
            hit for hit in map(suggestion, reply.json().get("features", [])) if hit is not None
        ]
        result = GeocodeResult(query=query, hits=hits[:SUGGEST_HITS])
        with self.lock:
            if len(self.suggestions) > 500:
                self.suggestions.clear()
            self.suggestions[key] = (time.time(), result)
        return result

    def footprint(self, lat, lon, osm_id=None):
        if osm_id:
            return Footprint(**footprints.chosen(osm_id, lon, lat))
        return Footprint(**footprints.at(lon, lat))

    def buildings(self, bbox):
        found, truncated = footprints.in_bbox(bbox)
        return BuildingList(
            bbox=bbox,
            buildings=[Footprint(**item) for item in found],
            truncated=truncated,
        )

    def estimate(self, lat, lon, claimed_date, osm_id=None):
        """The cost of checking the building here on this date."""
        try:
            if osm_id:
                place = footprints.chosen(osm_id, lon, lat)
            else:
                place = footprints.at(lon, lat)
        except KeyError:
            return estimate.for_centre(lon, lat, claimed_date)
        return estimate.for_place(place, claimed_date)

    def examples(self):
        return estimate.examples()

    def coverage(self, lat, lon, start, end):
        start_utc = datetime.combine(start, datetime.min.time(), timezone.utc)
        end_utc = datetime.combine(end, datetime.min.time(), timezone.utc)
        found = catalogue.acquisitions(lon, lat, start_utc, end_utc)
        per_track = {}
        for item in found:
            key = f"{item.rel_orbit:03d} {item.direction}"
            per_track[key] = per_track.get(key, 0) + 1
        scenes = optical.scenes(lon, lat, start_utc, end_utc)
        return Coverage(
            centre={"lat": lat, "lon": lon},
            from_utc=start_utc,
            to_utc=end_utc,
            sentinel1=[
                PassInfo(
                    time_utc=item.start,
                    platform=item.platform,
                    rel_orbit=item.rel_orbit,
                    direction=item.direction,
                    product=item.items[0],
                )
                for item in found
            ],
            sentinel2=[
                OpticalScene(
                    time_utc=catalogue.parse_time(scene["time_utc"]),
                    platform=scene["platform"],
                    product=scene["product"],
                    cloud_cover_tile=scene["cloud_cover_tile"],
                )
                for scene in scenes
            ],
            passes_per_track=per_track,
        )

    def report_progress(self, job_id, done, total):
        self.update_job(
            job_id,
            passes_done=done,
            passes_total=total,
            message=f"radar pass {done} of {total}",
        )

    def run_claim(self, claim, job_id):
        """Run one claim to a stored, signed result."""
        try:
            self.update_job(job_id, state="running", message="looking up passes")
            progress = functools.partial(self.report_progress, job_id)
            result, prepared, analysis = engine.run(
                claim, scorer_name=claim.scorer, progress=progress
            )
            self.update_job(job_id, message="pictures, Copernicus traces and signature")
            store.save(result, prepared, analysis)
            self.update_job(job_id, state="done", message="done")
        except Exception as error:
            self.update_job(job_id, state="failed", error=str(error), message="failed")

    def submit_claim(self, claim):
        safe_id(claim.claim_id)
        methods.check(claim.scorer)
        check_date(claim)
        place = place_for(claim)
        check_safeguards(claim, place)
        estimate.check(place, claim)
        job = Job(
            job_id=f"job-{uuid.uuid4().hex[:10]}",
            claim_id=claim.claim_id,
            state="queued",
            created_utc=now(),
            updated_utc=now(),
        )
        with self.lock:
            self.keep_job(job)
        threading.Thread(target=self.run_claim, args=[claim, job.job_id], daemon=True).start()
        return job

    def job(self, job_id):
        with self.lock:
            if job_id in self.jobs:
                return self.jobs[job_id]
            return self.stored_job(job_id)

    def job_list(self):
        """The latest jobs of this and earlier runs, newest first."""
        folder = settings().results / "jobs"
        paths = sorted(folder.glob("*.json"), key=lambda path: path.stat().st_mtime)
        found = [self.job(path.stem) for path in reversed(paths[-JOBS_LISTED:])]
        return JobList(jobs=sorted(found, key=lambda job: job.created_utc, reverse=True))

    def result(self, claim_id):
        return store.load(safe_id(claim_id))

    def certificate(self, claim_id, lang):
        """HTML text."""
        return certificate.render(self.result(claim_id), lang)

    def certificate_pdf(self, claim_id, lang):
        """PDF bytes; the key id comes from the signed manifest."""
        result = self.result(claim_id)
        manifest = record.folder_of(safe_id(result.record_id)) / record.MANIFEST
        key_id = None
        if manifest.exists():
            key_id = json.loads(manifest.read_text(encoding="utf-8")).get("issuer_key_id")

        def picture(name):
            try:
                return self.image(claim_id, name)
            except KeyError:
                return None

        return certificate_pdf.render(result, lang, key_id, picture)

    def certificate_png(self, claim_id, lang):
        """
        Page 1 of the PDF as PNG bytes, kept beside the result under the
        PDF's digest, so a changed certificate gets a new picture.
        """
        pdf = self.certificate_pdf(claim_id, lang)
        digest = hashlib.sha256(pdf).hexdigest()[:16]
        folder = store.claim_folder(safe_id(claim_id))
        path = folder / f"certificate-{lang}-{digest}.png"
        if path.exists():
            return path.read_bytes()
        for old in folder.glob(f"certificate-{lang}*.png"):
            old.unlink()
        data = common.first_page_png(pdf)
        path.write_bytes(data)
        return data

    def image(self, claim_id, name):
        """PNG bytes."""
        return store.image(safe_id(claim_id), safe_id(name))

    def cells(self, claim_id, cell_m=None):
        return store.cells_of(safe_id(claim_id), cell_m or settings().heat_m)

    def start_area(self, claim_id):
        """Start the area check in the background (needs the cells)."""
        store.cells_of(safe_id(claim_id))
        with self.lock:
            if claim_id not in self.areas_running:
                self.areas_running.add(claim_id)
                threading.Thread(target=self.run_area, args=[claim_id], daemon=True).start()
        return AreaState(claim_id=claim_id, state="running")

    def run_area(self, claim_id):
        try:
            area.run(claim_id)
        finally:
            with self.lock:
                self.areas_running.discard(claim_id)

    def area(self, claim_id):
        safe_id(claim_id)
        with self.lock:
            if claim_id in self.areas_running:
                return AreaState(claim_id=claim_id, state="running")
        found = area.stored(claim_id)
        if found is None:
            raise KeyError(f"no area check asked for {claim_id}")
        if "buildings" not in found:
            return AreaState.model_validate(found)
        return AreaAnswer.model_validate(found)

    def qr(self, claim_id):
        """PNG bytes."""
        return common.qr_png(self.result(claim_id).record.verify_url)

    def context(self, claim_id):
        return context.near(self.result(claim_id))

    def file(self, claim_id, name):
        """File bytes."""
        return self.record_file(self.result(claim_id).record_id, name)

    def record(self, record_id):
        result = store.load_record_result(safe_id(record_id))
        return Record(
            record_id=result.record_id,
            claim_id=result.claim_id,
            label=result.label,
            building_id=result.building.id,
            verdict=result.verdict,
            issued_utc=result.record.issued_utc,
            signed=result.record.signed,
            timestamped=result.record.timestamped,
            files=result.record.files,
        )

    def record_file(self, record_id, name):
        """File bytes."""
        if name not in [record.MANIFEST, record.SIGNATURE, timestamp.TOKEN]:
            raise KeyError(name)
        path = record.folder_of(safe_id(record_id)) / name
        if not path.exists():
            raise KeyError(name)
        return path.read_bytes()

    def run_batch(self, batch_id, claims, job_id):
        """Run a batch, once per building and claimed date."""
        groups = {}
        for claim in claims:
            try:
                place = place_for(claim)
            except KeyError:
                place = {"building_id": f"unknown-{claim.claim_id}"}
            key = (place["building_id"], claim.claimed_date, claim.scorer)
            groups.setdefault(key, []).append([claim, place])

        self.update_job(job_id, state="running", passes_total=len(claims))
        done = 0
        chips = []
        for members in groups.values():
            first_claim, place = members[0]
            try:
                check_safeguards(first_claim, place)
                chip = shared_chip(place, first_claim.claimed_date, chips)
                result, prepared, analysis = engine.run(
                    first_claim, scorer_name=first_claim.scorer, chip=chip
                )
                priority = self.priority_of(prepared, result)
                group = BuildingGroup(
                    building_id=result.building.id,
                    claim_ids=[claim.claim_id for claim, _ in members],
                )
                for claim, _ in members:
                    copy = for_claim(result, claim, group if len(members) > 1 else None)
                    store.save(copy, prepared, analysis, with_optical=claim is first_claim)
                    done += 1
                    self.batch_row_done(batch_id, claim, copy, len(members), priority)
            except Exception as error:
                for claim, _ in members:
                    done += 1
                    self.batch_row_failed(batch_id, claim, str(error))
            self.update_job(job_id, passes_done=done, message=f"claim {done} of {len(claims)}")

        self.finish_batch(batch_id)
        self.update_job(job_id, state="done", message="done")

    def priority_of(self, prepared, result=None):
        """
        The review level under settings().priority_scorer; None when it
        is off ("") or cannot run (no torch, no weights). Never fails a
        row and never touches its verdict. When it is the damage model,
        the level of result.damage is reused.
        """
        name = settings().priority_scorer
        if not name:
            return None
        found = getattr(result, "damage", None)
        if name == config.DAMAGE_MODEL and found is not None and found.level is not None:
            return found.level
        try:
            with self.lock:
                if name not in self.review_scorers:
                    self.review_scorers[name] = scoring.scorer(name)
                scorer = self.review_scorers[name]
            return engine.review_priority(prepared, scorer)
        except Exception as error:
            LOG.warning("no review priority from %s: %s", name, error)
            return None

    def batch_path(self, batch_id):
        return settings().results / "batches" / f"{safe_id(batch_id)}.json"

    def write_batch(self, batch):
        path = self.batch_path(batch.batch_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(batch.model_dump_json(indent=1), encoding="utf-8")

    def batch_row_done(self, batch_id, claim, result, group_size, priority=None):
        bracket = result.brackets.all_track or result.brackets.same_track
        row = BatchRow(
            claim_id=claim.claim_id,
            label=claim.label,
            record_id=result.record_id,
            building_id=result.building.id,
            area_m2=result.building.area_m2,
            claimed_date=claim.claimed_date,
            verdict=result.verdict,
            reasons=result.reasons,
            notes=result.notes,
            bracket_from_utc=bracket.from_utc if bracket else None,
            bracket_to_utc=bracket.to_utc if bracket else None,
            needs_review=result.verdict in REVIEW_VERDICTS,
            priority=priority,
            probability=result.damage.probability if result.damage else None,
            changed_share=result.damage.changed_share if result.damage else None,
            group_size=group_size,
            thumbnail_url=f"/api/results/{claim.claim_id}/images/curve.png",
            lat=result.building.centroid.lat,
            lon=result.building.centroid.lon,
        )
        self.add_row(batch_id, row)

    def batch_row_failed(self, batch_id, claim, error):
        pin = claim.pin or {"lat": 0.0, "lon": 0.0}
        row = BatchRow(
            claim_id=claim.claim_id,
            label=claim.label,
            claimed_date=claim.claimed_date,
            verdict=None,
            reasons=[error[:200]],
            needs_review=True,
            lat=pin.lat if claim.pin else 0.0,
            lon=pin.lon if claim.pin else 0.0,
        )
        self.add_row(batch_id, row)

    def add_row(self, batch_id, row):
        with self.lock:
            batch = self.batches_running[batch_id]
            rows = batch.rows + [row]
            counts = {}
            for item in rows:
                key = item.verdict or "failed"
                counts[key] = counts.get(key, 0) + 1
            batch = batch.model_copy(
                update={"rows": rows, "rows_done": len(rows), "counts": counts}
            )
            self.batches_running[batch_id] = batch
        self.write_batch(batch)

    def finish_batch(self, batch_id):
        with self.lock:
            batch = self.batches_running.pop(batch_id)
        groups = {}
        for row in batch.rows:
            if row.building_id:
                groups.setdefault(row.building_id, []).append(row.claim_id)
        lats = [row.lat for row in batch.rows if row.lat]
        lons = [row.lon for row in batch.rows if row.lon]
        bbox = [min(lons), min(lats), max(lons), max(lats)] if lats else None
        scored = any(row.priority is not None for row in batch.rows)
        batch = batch.model_copy(
            update={
                "state": "done",
                "bbox": bbox,
                "priority_scorer": settings().priority_scorer if scored else None,
                "groups": [
                    BuildingGroup(building_id=key, claim_ids=ids)
                    for key, ids in groups.items()
                    if len(ids) > 1
                ],
            }
        )
        self.write_batch(batch)

    def submit_batch(self, claims, label):
        for claim in claims:
            safe_id(claim.claim_id)
            methods.check(claim.scorer)
        batch_id = f"batch-{uuid.uuid4().hex[:10]}"
        job = Job(
            job_id=f"job-{uuid.uuid4().hex[:10]}",
            kind="batch",
            batch_id=batch_id,
            state="queued",
            created_utc=now(),
            updated_utc=now(),
        )
        batch = Batch(
            batch_id=batch_id,
            label=label,
            created_utc=now(),
            state="running",
            rows_done=0,
            rows_total=len(claims),
            counts={},
            groups=[],
            rows=[],
        )
        with self.lock:
            self.keep_job(job)
            self.batches_running[batch_id] = batch
        self.write_batch(batch)
        threading.Thread(
            target=self.run_batch, args=[batch_id, claims, job.job_id], daemon=True
        ).start()
        return BatchAccepted(batch_id=batch_id, job_id=job.job_id, claims=len(claims))

    def batches(self):
        root = settings().results / "batches"
        out = []
        for path in sorted(root.glob("*.json")):
            batch = Batch.model_validate_json(path.read_text(encoding="utf-8"))
            out.append(
                BatchSummary(
                    batch_id=batch.batch_id,
                    label=batch.label,
                    created_utc=batch.created_utc,
                    state=batch.state,
                    rows_total=batch.rows_total,
                    counts=batch.counts,
                )
            )
        return BatchList(batches=out)

    def batch(self, batch_id):
        path = self.batch_path(batch_id)
        if not path.exists():
            raise KeyError(batch_id)
        return Batch.model_validate_json(path.read_text(encoding="utf-8"))

    def verify(self, request):
        if request.record_id is not None:
            folder = record.folder_of(safe_id(request.record_id))
            if not (folder / record.MANIFEST).exists():
                raise KeyError(request.record_id)
            return record.verify_folder(folder, online=True, rerun=request.rerun)
        return record.verify(request.manifest, request.signature, online=True)

    def key(self):
        return record.key_info()

    def backtest(self):
        if not BACKTEST.exists():
            raise KeyError("no back-test run yet")
        cases = json.loads(BACKTEST.read_text(encoding="utf-8"))
        name = settings().scorer
        rows = []
        for case in cases:
            found = case["scorers"].get(name)
            if found is None:
                continue
            true = found["true_date"]
            rows.append(
                BacktestCase(
                    key=case["key"],
                    name=case["name"],
                    event_date=case["event_utc"][:10],
                    verdict=true["verdict"],
                    all_track_hours=true["all_track_h"],
                    same_track_hours=true["same_track_h"],
                    contains_date=true["contains_event"],
                    status="; ".join(
                        true["reasons"] + [f"note: {n}" for n in true.get("notes", [])]
                    ),
                )
            )
        return BacktestReport(
            generated_utc=datetime.fromtimestamp(BACKTEST.stat().st_mtime, timezone.utc),
            scorer=name,
            cases=rows,
            summary={
                "cases": len(rows),
                "brackets_containing_event": sum(1 for row in rows if row.contains_date),
            },
            comparison=[],
        )
