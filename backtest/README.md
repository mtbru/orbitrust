# Back-test

`cases.json` lists dated civilian sites with their sources; `run.py` will run the engine on every case and write `out/report.md`.

Per case the report gives the verdict, both brackets and their widths, and whether the bracket contains the known date.
False alarms come from running the same engine on 20 patches per case and on the building with a made-up date 60 days earlier.

No single accuracy number, and every miss is listed by name.
The candidates under `candidates_to_confirm` need two sources each before they join.

## Cell test

`cells.py` is the standard comparison of scorers. It runs every OSM outline in twenty cached 2 km cells (ten in Mariupol, ten in north-west Kyiv) through `engine.analyse` unchanged, as a claim, and once more with all dates one year earlier (placebo: nothing changed then). A building is positive if a UNOSAT point of class 1 or 2 lies within 10 m (in Mariupol only points seen undamaged on 14 Mar 2022), unlabelled if UNOSAT has no point there.

### What it needs

The label-cell cache (passes as 2 km rasters, outlines, labels), about 1.4 GB, not in git. Either get it as a file from a teammate who has it, or fetch it with your own Copernicus Data Space account (about 2,000 processing units of the 10,000 a month): `python -m orbitrust.data.prepare plan`, then `python -m orbitrust.data.prepare run --only mariupol_cell kyiv_nw_cell`. Point `ORBITRUST_DATA_CACHE` at the folder that holds `rasters/`, `sites/` and `labels/`; without it the script stops with a one-line message.

### How to run

```
export ORBITRUST_DATA_CACHE=/path/to/cache
python backtest/cells.py --areas mariupol --placebo --scorers departure,logratio
python backtest/cells.py --areas kyiv_nw --placebo --scorers departure,logratio
python backtest/cells.py --report mariupol,kyiv_nw --scorers departure,logratio
```

`--scorers` defaults to every registered scorer. A run keeps its claims in `cache/cells/<area>.json` (one file per area, the next run replaces it); `--report` reads them, shows each run with the scorers it holds and writes `out/cells.md` (about 5 s, most of it the bootstrap). Measured on 16 cores (14 workers): `departure` and `logratio` with placebo dates take about 3.5 min on Mariupol (18,819 claims) and 1.5 min on north-west Kyiv (9,476). All nine registered scorers at once are far slower: that Mariupol run had not finished after 78 minutes on 14 workers and was stopped, so name the scorers you compare; `--workers` sets the processes (default: cores minus two). Optional `--aois unosat_aois.geojson` (UNOSAT's assessed areas, Zenodo 14811504) adds the share of each cell that UNOSAT assessed.

### Reference comparison

The same run can compare what a pass is judged against (`config.REFERENCE`, `docs/proposal-reference.md`):

```
python backtest/cells.py --areas mariupol --placebo --winter --draws 3 --scorers departure --name ref180
python backtest/cells.py --areas mariupol --placebo --winter --draws 3 --scorers departure \
    --normal-start-days -395 --name ref395
python backtest/cells.py --references-report mariupol-ref180,mariupol-ref395 --scorers departure
```

- `--winter` adds a second placebo: the same outlines with all dates 119 days earlier (claimed 2021-12-15), so a threshold must hold in two seasons.
- `--draws 3` scores each claim on three patch draws (the claim's seed, +1, +2) and keeps, per draw, the level of three references: A the same-pass rank, B the history rank, E the centred history (`REFERENCE = "centred_history"`, computed by `verdict.call_passes`).
- `--normal-start-days -395` starts the normal period about a year before the claim; the patches stay where the engine's 180-day stack puts them, so only the normal changes. The engine itself would place them on its own longer stack and fetch about twice the passes.
- `--references-report` writes `out/references.md`: per reference the threshold that flags at most 1 % of the -365 d placebo, and the one that flags at most 1 % on both placebo sets, with the positives found (95 % cell-bootstrap interval), the flagged share of each placebo set, and the share of found positives whose state changes across the draws.

### Options on the dated cases

`backtest/run.py --options "NAME=VALUE,..."` sets `config` values for one run; `backtest/options.py` puts several such runs side by side in `out/options.md` (and `--references-report` appends it):

```
python backtest/run.py --scorers departure,logratio --name opt-off
python backtest/run.py --scorers departure,logratio --name opt-ref \
    --options REFERENCE=centred_history,CENTRED_RANK_CHANGED=0.9986,CENTRED_RANK_LASTING=0.993
python backtest/options.py --scorers departure,logratio --runs "off:opt-off,centred:opt-ref"
```

The per-run files `out/opt-*.json|md` are working files; keep `out/summary.*` for the default run.

### How to read the table

- **Placebo-matched recall** is the comparison. Every scorer is set to the same false-alarm rate on the placebo claims (1 %, and `departure`'s as-is rate), and recall is the share of positives it then finds, by size class and for all sizes. Compare scorers here, not at their own thresholds.
- **Intervals** come from resampling whole cells (claims in one cell share passes and weather), 2,000 draws, threshold re-estimated in each. The last column is the difference to `departure` in the same draw: if its interval contains 0, the cell test does not separate the two scorers.
- **Reference A** is the engine's same-pass rank; **B** is a history rank computed in the script for evaluation only (the engine does not use it).
- **As-is counts** ("changed and confirmed", the engine's rule, size rule ignored) stay beside the matched tables.
- Unlabelled is not undamaged: UNOSAT did not assess every building, so flags on unlabelled buildings can be real damage. Mariupol is the tuning area; north-west Kyiv is held out, so choose settings on Mariupol only and read Kyiv once.
