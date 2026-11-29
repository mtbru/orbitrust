# Front end

The OrbiTrust web app: find a building, give the date, run the check, read the claim view with its certificate PDF, and check a record from its QR code.
Vite, React and TypeScript, Leaflet for the maps, the chart drawn as plain SVG; it talks only to the service's HTTP API (`docs/api.md`).

## Install, run, test

Node 24 or newer. The whole demo (engine :8100, mock :8101, front end :5174) starts from the repository root with `scripts/demo.sh start`, see the root README.
In this folder:

```bash
npm ci
npm run dev                                       # http://localhost:5173, /api goes to the engine on :8100
ORBITRUST_API=http://127.0.0.1:8000 npm run dev   # against another service, e.g. python -m orbitrust serve --mock
npm run build                                     # type check and bundle
npm run lint
node --test src/head.test.ts src/damage.test.ts src/components/chartText.test.ts src/components/resultmap/model.test.ts
```

`npm run gen:api` regenerates the API types in `src/api/schema.d.ts` from a running service after a contract change.

| path | page |
| --- | --- |
| `/` | new claim: find the building, give the date, run the check (`/new` redirects here) |
| `/claims/<claim_id>` | claim view with the certificate PDF |
| `/verify?record=<record_id>` | check page for the certificate's QR code |

## Detection approaches

The services the app can use are listed in `approaches.json` (`live`: the engine service, `mock`: fixed example answers); `approaches.local.json` (not in git, same shape) adds or overrides entries on one machine.
Each entry gets the proxy prefix `/via/<id>/api`, and `?via=<id>` in a link opens that approach (`?via=<id>:<method>` also names the method); the page itself has no selection.
