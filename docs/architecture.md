# Architecture

```text
claim (place + date)
  │
  ├─ footprints   building outline from OpenStreetMap, area, safeguard tags
  ├─ catalogue    every Sentinel-1 pass over the place (CDSE STAC, no login)
  ├─ rasters      one 3 km chip per pass from the Process API, cached, with product names
  │
  ├─ scorer       one change score per pass and mask        ← learned or classical
  │
  ├─ engine       rank among 300 patches, pass states, brackets per orbit, verdict
  ├─ record       manifest, Ed25519 signature, Copernicus traces, timestamp
  ├─ certificate  HTML page with curve and before/after pictures
  │
  └─ service      HTTP endpoints (docs/api.md) for the claim view, the Register table, the check
```

| module | what |
| --- | --- |
| `contracts.py` | shared data formats |
| `config.py` | all method parameters, service settings |
| `scoring.py` | scorer interface and registry |
| `service/` | endpoints, mock backend, engine backend |
| `catalogue.py` | pass list |
| `rasters.py` | chips and cache |
| `cells.py`, `engine.py`, `verdict.py` | the method |
| `scorers/` | classical and learned scorers |
| `record.py`, `trace.py` | signed record and Copernicus traces |
| `certificate.py` | the page |
| `footprints.py` | outlines, map areas, address search, safeguards |
| `pictures.py` | Sentinel-2 before/after, radar and change pictures with bounds |
| `context.py` | independent reports near a place (VIINA, FIRMS, UCDP) |
| `texts.py` | verdict texts, colours, limits, credits |
| `service/common.py` | method info, QR codes, exports, placeholder pictures |

## Principles

- **The scorer is the only swappable part.** The rank, the brackets and the verdict rules stay fixed, so two scorers can be compared fairly.
- **No verdict rejects a claim.** A detection can support a claim; a missed detection says nothing.
- **Everything is re-runnable.** Every result lists the products, raster hashes, parameters and code commit it came from.
- **Files, not a database.** Results and records are JSON files in the cache folder; that is enough for a weekend and easy to inspect.
- **Mock first.** The front end works against `contracts/examples` until the engine answers.
