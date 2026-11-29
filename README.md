# OrbiTrust

12th CASSINI Hackathon, Darmstadt, 27 to 29 Nov 2026, challenge 2: space-enabled crisis response and civil resilience.

Demo video (29 s): [docs/demo-video.mp4](docs/demo-video.mp4).

For a building in Ukraine and the date a claimant gives for the damage, we look at every Copernicus Sentinel-1 radar pass over it, find between which two passes a lasting change appeared, and issue a signed record that anyone can check and re-run from open data.
OrbiTrust is the product; the record it issues is called the certificate.
Intended first user: the Register of Damage for Ukraine, which checks such claims by hand today; claimants get the same certificate for free.

## Team

| who | does |
| --- | --- |
| Robin | backend, engine, classical scorers |
| Flo | learned scorer |
| Michi, Sandra | front end: [web/README.md](web/README.md) |
| Lars, Sandra, maybe Jan | back-test cases, customer, pitch, business, submission |

## Start

Python 3.12.

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
pip install -e .
python -m orbitrust serve --mock                              # http://127.0.0.1:8000/docs
pytest
```

The ML track adds `pip install -r requirements-ml.txt`.
Settings come from environment variables, see [.env.example](.env.example).

## Demo: the real engine in the browser

```bash
(cd web && npm ci)          # once
scripts/demo.sh start       # engine service :8100, mock :8101, front end :5174
scripts/demo.sh status
scripts/demo.sh stop
```

`start` waits until all three answer and prints what runs on which port; logs and pids go to `results/demo/`.
Open http://127.0.0.1:5174/new, search a place, click the building, give the date and run the check.
The page has no method selection: checks run the engine service's default scorer, and a link with `?via=live:<scorer>` runs another one (`GET /api/scorers` lists them); `?via=mock` opens the mock.
Each check names its method (`scorer` in the claim), so results of different methods stay side by side, and the signed record keeps the scorer that produced them.

What the engine service uses (environment variables, defaults in the script header):

- Copernicus login: `ORBITRUST_CDSE_ENV`, default `.env` here or in the main checkout when this is a git worktree. Needed for passes and Sentinel-2 pictures that are not cached yet.
- Raster cache: `ORBITRUST_CACHE`, default `cache/` (`cache/s1/<chip>/` per pass; copy a teammate's to save processing units).
- Buildings: `ORBITRUST_BUILDINGS`; without one the script makes `cache/demo-buildings.gpkg` from the back-test outlines (`scripts/demo_buildings.py`, `DEMO_BUILDINGS_EXTRA=<gpkg>` adds the buildings of another file around them).
- Signing key: `ORBITRUST_SIGNING_KEY`; without one the script makes a demo key in `results/demo/`, whose records do not verify against `keys/issuer.pub`.

## Layout

| path | what |
| --- | --- |
| `src/orbitrust/contracts.py` | shared data formats (the contract between everyone) |
| `src/orbitrust/scoring.py` | interface for learned and classical scorers |
| `src/orbitrust/config.py` | all method parameters |
| `src/orbitrust/texts.py` | verdict texts, limits, credits (shown through `GET /api/method`) |
| `src/orbitrust/service/` | HTTP endpoints, mock backend, engine backend |
| `contracts/` | example files and generated JSON schemas |
| `docs/` | [API](docs/api.md), [architecture](docs/architecture.md), [decisions](docs/decisions.md), [disclosure](docs/disclosure.md) |
| `web/` | front end |
| `ml/` | training and evaluation scripts |
| `backtest/` | dated cases and the back-test |
| `tests/` | `pytest` |

## Working together

- `main` holds the contracts and endpoints.
- A change to `src/orbitrust/contracts.py` or an endpoint needs the agreement of backend and front end: model, schemas (`python -m orbitrust schemas`), examples and tests in one commit.
- Fresh code rule of the hackathon: all code is written here, during the event, or comes from a public library.
- Never commit secrets (`.env`, `.env.cdse`, private keys) or data (rasters, downloads); the only model weights in git are the small trained files in `ml/weights/`.
- Commit messages: lower case, one short line like a bullet point, under six words ("add batch map view").

## Code style

- PEP 8: code lines at most 99 characters, comments and docstrings at most 72.
- No imports inside functions. Imports at the top in groups (`__future__`, standard library, installed packages, our own), separated by a blank line, sorted by line length within a group.
- No functions defined inside other functions; pass values as parameters or with `functools.partial`.
- Module-level constants with several values are lists, not tuples.
- Few comments, short, saying why.
- Module docstrings: `"""` on its own line, a one-line summary, a blank line, one sentence per line, a usage block indented by four spaces.
- Before a merge: `ruff check src tests`, `black -l 99 src tests`, `pytest`.

## Data and credits

Contains modified Copernicus Sentinel data 2021–2025.
Building outlines © OpenStreetMap contributors (ODbL).
Damage labels: UNOSAT, and the ETH Zurich label set (Zenodo 14811504, CC BY 4.0).

## Licences

- Code: MIT, see [LICENSE](LICENSE). The fonts in `src/orbitrust/assets/fonts/` keep their SIL Open Font License 1.1 (`OFL.md` there).
- Data derived from OpenStreetMap, © OpenStreetMap contributors, ODbL 1.0: the building outlines in `src/orbitrust/service/examples.json`, `contracts/examples/area.json`, `contracts/examples/buildings.json`, `demo/claims.json`, `ml/vision/labels/flex_mukachevo.geojson` and `ml/vision/labels/flex_mukachevo_buildings.geojson`, and the OpenStreetMap ids and building areas in `backtest/cases.json` and `backtest/out/`.
- UNOSAT damage labels via ETH Zurich in `ml/vision/labels/unosat/`: CC BY 4.0, source notice in [that folder's README](ml/vision/labels/unosat/README.md).
- Copernicus: Contains modified Copernicus Sentinel data 2021–2025.
