# API

The backend serves JSON under `/api`.
Interactive docs with every model: <http://127.0.0.1:8000/docs> once the server runs.

```bash
pip install -r requirements.txt -r requirements-dev.txt
pip install -e .
python -m orbitrust serve --mock        # or set ORBITRUST_MOCK=1
```

In mock mode every endpoint answers from `contracts/examples/`; submitted claims and batches stay in memory until the server stops.
All numbers in the examples are made up and every label says "Example only"; pictures are grey placeholders of the right size.
Cross-origin requests are allowed, so a front-end dev server on another port can call it.

## Endpoints

### Service and wording

| method and path | answer |
| --- | --- |
| `GET /api/health` | `{"status": "ok", "version": "0.1.0", "mock": true}` |
| `GET /api/status` | `Status`: version, scorers, cached passes, results, Copernicus quota used this month |
| `GET /api/scorers` | `ScorerList`: every detection method a claim may name (`name`, `label`, `kind` classical or learned, `description`, `available`, `reason` when it cannot run here) and the `default`. The mock answers 501 (it has no methods) |
| `GET /api/method` | `MethodInfo`: verdict texts and colours, limits, credits, all parameters, and `reference` when passes are not judged by the same-pass rank (see below). Take every user-facing wording from here, never hard-code it |

### Map and place

| method and path | answer |
| --- | --- |
| `GET /api/geocode?q=` | `GeocodeResult`: places matching an address, from OpenStreetMap (Nominatim); limited to the countries in `ORBITRUST_GEOCODE_COUNTRIES` (ISO codes, comma list; default `ua`, empty = worldwide) |
| `GET /api/suggest?q=&lang=en` | `GeocodeResult`, up to six places while typing, from Photon (OpenStreetMap data; Nominatim's policy forbids autocomplete). Under three characters no hits; same country option; answers cached ten minutes; `lang` en, de or fr, otherwise the local names |
| `GET /api/footprints?lat=&lon=` | `Footprint`: the building under a pin, outline, area, tags; `excluded` and `excluded_reason` when a safeguard applies |
| `GET /api/buildings?bbox=west,south,east,north` | `BuildingList`: outlines inside a map area, for picking a building; `truncated` if there were more than 500 |
| `GET /api/coverage?lat=&lon=&start=&end=` | `Coverage`: the Sentinel-1 passes and Sentinel-2 scenes over a place between two dates (ISO), before any claim is run |

### One claim

| method and path | answer |
| --- | --- |
| `POST /api/claims` | body `Claim`; 202 and a `Job`. `scorer` (optional) names the method from `/api/scorers`; without it the service default runs. An unknown method answers 422, one that cannot run on this service 503 with the reason |
| `GET /api/jobs/{job_id}` | `Job`: `queued`, `running`, `done`, `failed`; passes done of total; `message` says what runs now |
| `GET /api/results/{claim_id}` | `Result` (see below) |
| `GET /api/results/{claim_id}/images/{name}` | PNG; the names and their metadata are in `result.images` |
| `GET /api/results/{claim_id}/qr.png` | PNG with a QR code that opens the check page |
| `GET /api/results/{claim_id}/certificate?lang=en` | the certificate as HTML (`lang` is `en` or `uk`); print it to PDF in the browser |
| `GET /api/results/{claim_id}/certificate.pdf?lang=en` | the certificate as one A4 PDF page (`application/pdf`, `lang` is `en` or `uk`), shown inline; with `download=1` sent as an attachment named `orbitrust-certificate-<record id>.pdf`. The same result gives the same bytes (creation date = the record's issue time), so the file can be hashed. It is a rendering of the result: the signed record is the manifest, which the PDF names by record id and reaches through its QR code |
| `GET /api/results/{claim_id}/certificate.png?lang=en` | page 1 of the PDF as a PNG, 1240 px wide (A4 at 150 dpi), rendered with PDFium from the same bytes as the PDF; kept beside the result after the first request |
| `GET /api/results/{claim_id}/cells?cell_m=30` | `CellGrid`: the departure around the building on every pass of the test period, per 30 m cell (`cell_m=30`) or per 10 m pixel (`cell_m=10`, noisier: speckle is not averaged); default `ORBITRUST_HEAT_M` (30). `mask` marks the building, `threshold` is the departure that counts as changed, `changed_share` and `probability` repeat `result.damage` for the map's legend. Not part of the signed record |
| `POST /api/results/{claim_id}/area`, `GET` the same | `AreaAnswer`: every building in the claim's view checked on its own; each has `changed_share`, and `probability` when the area runs with the damage model |
| `GET /api/results/{claim_id}/context` | `Context`: independent reports near the place around the claimed date (news events, fire detections), for orientation only |
| `GET /api/results/{claim_id}/files/{name}` | `manifest.json`, later also `manifest.sig` and `manifest.tsr` |

### Records and checks (the QR code leads here)

| method and path | answer |
| --- | --- |
| `GET /api/records/{record_id}` | `Record`: claim, verdict, when issued, signed or not, files |
| `GET /api/records/{record_id}/files/{name}` | the record's files |
| `POST /api/verify` | body `VerifyRequest` (`{"record_id": "..."}`, or `manifest` plus `signature`; `rerun: true` recomputes from Copernicus); answer `VerifyReport`, one line per check, `ok` is `null` when a check did not run |
| `GET /api/key` | `PublicKey`: the Ed25519 key that signs the records |

### Batches (the Register view)

| method and path | answer |
| --- | --- |
| `POST /api/batches` | body `{"claims": [Claim, ...], "label": "..."}`, or CSV with `content-type: text/csv` and `?label=`; 202 and `BatchAccepted` (batch id and job id) |
| `GET /api/batches` | `BatchList`: all batches with state and counts |
| `GET /api/batches/{batch_id}` | `Batch`: rows, counts per verdict, groups of claims that share a building, progress (`rows_done` of `rows_total`), `bbox` to fit the map |
| `GET /api/batches/{batch_id}/export.csv` | the table as CSV |
| `GET /api/batches/{batch_id}/export.geojson` | the rows as GeoJSON points, for GIS tools |

### Proof

| method and path | answer |
| --- | --- |
| `GET /api/backtest` | `BacktestReport`: the dated cases with verdicts and bracket widths, a summary, and the learned against classical comparison |

CSV columns for batches: `claim_id,label,lat,lon,claimed_date` (see `contracts/examples/claims.csv`).
Always available in mock mode: `GET /api/results/demo-0001`, `GET /api/batches/batch-example`, `GET /api/records/r-example-0001`.

**Flow for one claim:** `POST /api/claims` → poll `GET /api/jobs/{job_id}` every second or two until `done` → `GET /api/results/{claim_id}`.
In mock mode the job is `done` at once.

Which scorer runs is internal (`ORBITRUST_SCORER`); users never choose it, and `result.method.scorer` names it for the record.

The reference step has options that are off by default (`docs/proposal-reference.md`). While they are off, a result
and `GET /api/method` look exactly as before: the fields below are absent and the parameters do not list the options.
`result.method.reference` (and `reference` in `GET /api/method`) appears when passes are judged by `centred_history`
(the building against the patches' normal period, after subtracting each pass's median patch score); absent means
`same_pass` (the building's rank among the 300 patches of the same pass). Clients that do not read these fields keep working.
`reasons` keeps its meaning: why a verdict is inconclusive (with `AREA_WIDE = "guarded"` that can be `area_wide`:
an area-wide change left passes unjudged). Remarks on a decided verdict go into `notes`, present only when an option
produces one: `area_wide` (some passes were left unjudged, the verdict stands on the others) and `patch_draw` (the
verdict depends on the patch draw). The certificate prints them under "Notes", the batch CSV in a `notes` column.

## What a result holds

| field | use |
| --- | --- |
| `verdict`, `verdict_text`, `reasons` | the headline; show `verdict_text` as it is |
| `brackets.all_track`, `brackets.same_track` | "between X and Y"; the all-track bracket is narrower, the same-track bracket is safer |
| `passes` | one entry per radar pass: time, orbit, state, `score`, `rank` (share of the 300 neighbours below the building), `level` (only when `method.reference` is not `same_pass`: the value the state thresholds were applied to), `neighbours` (median, 90th and 99th percentile of the neighbours' scores), `cells_changed` |
| `tracks` | per relative orbit: whether it sees the change and its own bracket |
| `building` | outline (GeoJSON), centroid, area, tags |
| `chip` | the 3 km square that was analysed, with its map bounds |
| `images` | pictures with kind, source, date, product, bounds, size, URL and credit |
| `optical` | the Sentinel-2 scenes considered, with cloud share inside the chip; `used_for` marks the before and after pictures |
| `record` | record id, signed or not, check URL, QR URL |
| `group` | other claims in the same building that share this result |
| `notes` | only with an option on: remarks on a decided verdict (`area_wide`, `patch_draw`), not reasons |
| `limits`, `warnings` | the fixed limits paragraph, and anything unusual about this case |
| `method`, `engine` | scorer, parameters, `reference` (only when not `same_pass`), version and commit that produced it |
| `damage` | `probability` (with `probability_low` and `probability_high`, 80 % of refits) that UNOSAT would call the building destroyed or severely damaged, assuming `prior` of claims are real (0.5); `level` and `model` it is read from; `calibration` names the fit. `changed_share` of the building's `building_cells` radar cells whose departure reaches `threshold` on the pass `pass_utc` and again on one of the next passes. `note` says why a value is missing (building under 1,000 m², model not available). Never changes the verdict |
| `stability` | only when the engine draws several patch sets (`patch_draws` above 1): `draws`, `agree`, and the verdict under each draw; the verdict shown is the first draw's. The draws have their own seeds but are not disjoint (on the simulated 3 km chip two sets of 300 shared 87–100 places, each held 231–242 distinct ones), so `agree` can overstate stability where a chip offers few valid places |

## Pictures and their sources

| kind | source | what it shows |
| --- | --- | --- |
| `optical_before`, `optical_after` | Sentinel-2 L2A true colour, from the Copernicus Data Space, clearest scenes before and after the bracket | what a person can read; can be missing when every scene is cloudy |
| `radar_before`, `radar_after` | the Sentinel-1 chips the engine used (last pass without and first pass with the change) | what the method actually measured |
| `radar_change` | the change of every cell against its normal | where in the chip something changed |
| `change_maps` | the engine, from Sentinel-2 (dNBR, change vector) and Sentinel-1 (log-ratio); only when Sentinel-2 is loaded (`ORBITRUST_S2=1`) | three views of the change around the building; dNBR misleads in spring, so it is context, not evidence |
| `curve` | drawn by the engine | the building's score per pass against the band of its neighbours, for the printed certificate |

Every map picture has `bounds` (west, south, east, north in EPSG:4326): lay it onto the map as an image overlay, for example `L.imageOverlay(url, [[south, west], [north, east]])` in Leaflet.
Show `attribution` next to every picture ("Contains modified Copernicus Sentinel data 2024").

For the interactive chart, draw the curve yourself from `passes`: the building's `score` per pass as a line, the `neighbours` band (p50 to p99) as a grey area behind it, pass states as point colours, the claimed window and the bracket as shaded intervals.
That picture is our core evidence: the building leaves the band of its 300 neighbours.

Base map: OpenStreetMap tiles with "© OpenStreetMap contributors".
There is no free, legal source of very-high-resolution images for this use; do not use Google or Esri imagery.

## Errors

| code | meaning |
| --- | --- |
| 404 | unknown claim, job, batch, record, picture or file |
| 422 | input that does not fit the contract (FastAPI names the field), a bad `bbox`, a start date after the end date |
| 403 | refused by a safeguard: the event is less than 30 days old, or the building is military, energy or transport infrastructure |
| 501 | not built yet (only without mock mode) |

## Verdicts

The engine never rejects a claim.
Take the texts and colours from `GET /api/method`; for reference:

| verdict | colour | meaning |
| --- | --- | --- |
| `supported` | green | a lasting change, and the claimed date fits the bracket |
| `date_differs` | amber | a lasting change at another time; for review by a person |
| `not_detectable` | grey | no lasting change found; says nothing about whether damage occurred |
| `inconclusive` | grey | not enough to say; `reasons` lists why |

Never show a verdict in red as if a claim were refused.
`needs_review` in a batch row is true for everything except `supported`.
`priority` in a batch row orders the claims for review, from 0 to 1, higher first. It is how far the building stands out after the claimed date under the review scorer that `Batch.priority_scorer` names (`departure_cnn` by default, `ORBITRUST_PRIORITY_SCORER`; empty turns it off).
It never changes the verdict, which comes from `departure` alone. Rows without it (failed, or the review scorer could not run) have no `priority` field.
`probability` and `changed_share` in a batch row repeat `result.damage`; absent when unset.
Show the probability as a percent with its range and the sentence that a low value does not rule damage out (`orbitrust.texts.damage_rows`, as on the certificate).
The Ukrainian texts (`uk`) are still empty on purpose: a native speaker writes them.

## Address search

`GET /api/geocode` will use OpenStreetMap's Nominatim, which allows at most one request per second.
Search when the user presses enter or pauses typing, not on every key.

## With the real engine (`ORBITRUST_MOCK=0`)

The same endpoints, answered by `src/orbitrust/service/backend.py`.

- `POST /api/claims` starts a background job; a claim takes about one minute when its radar passes are cached and a few minutes when not (one Copernicus request per pass, 40 to 150 passes). Poll `GET /api/jobs/{job_id}`; `message` says which pass it is on.
- Refusals come as 403 with the reason: a claimed date younger than 30 days, or a building tagged as military, energy, transport or communication.
- A pin finds the building in the OpenStreetMap file. Destroyed buildings are often missing there (mappers delete or re-tag them), so the claimant page should also let people draw the outline; a drawn outline goes into `footprint`.
- Results, pictures and signed records are files under `ORBITRUST_RESULTS`; they survive a restart, jobs do not.
- `POST /api/verify` with a `record_id` also re-fetches every product's Copernicus trace, which takes a few seconds.
- `GET /api/backtest` reads `backtest/out/summary.json`, written by `python backtest/run.py`.
- Each pass's `quality` lists notes: `coverage 97%` for a pass with too little data, and interference that the product's own report found near the building, such as `interference detected, VH IW2`. Such passes still count, and the notes are there to be shown (see `backtest/out/pass-quality.md`).

## Contracts

The Python models in `src/orbitrust/contracts.py` are the source of truth.
`contracts/schemas/*.schema.json` are generated from them (`python -m orbitrust schemas`), and `contracts/examples/*.json` must validate against them; `pytest` checks both, so a stale schema fails the tests.

Changing a contract needs the agreement of backend and front end: change the model, regenerate the schemas, update the examples, run the tests, all in one commit.
