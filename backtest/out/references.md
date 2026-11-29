# References on the label cells

Written by `backtest/cells.py --references-report` from `cache/cells/<tag>.json`.
Rows: A = same-pass rank alone among the 300 patches (verdict.call_passes, without today's area-wide clause), B = history rank among the pooled normal-period patch scores of the group (evaluation only), E = centred history (config.REFERENCE = "centred_history", computed by verdict.call_passes). No area-wide clause in any row.
Level per claim: the best after-window pass, min(level, 1 - (1 - c) / 5) with c the better of the next two scored passes, so threshold 0.99 means the verdict's 0.99 / 0.95; each pass level carries a tie-break below 1e-6 (robust excess over its reference). Date sets: real (claimed 2022-04-13), placebo (all dates -365 d) and winter (all dates -119 d, claimed 2021-12-15), the same outlines; every placebo and winter flag is a false alarm.
Thresholds: '-365 d only' = lowest level flagging at most 1 % of the -365 d placebo claims; 'both seasons' = the larger of that and the same on the winter claims (left out for a run without the winter set); 'today's 0.99 / 0.95' = the verdict's thresholds as they are. Printed thresholds carry the tie-break (below 1e-6), so set as RANK_CHANGED they act a hair lower. Recall interval: 95 %, cluster bootstrap over cells (2000 draws, seed 2022), the same cells drawn for all three date sets, thresholds re-estimated per draw. Draw change: of the positives found under any of the patch draws (seeds: claim seed, +1, +2) at the row's threshold, the share not found under all of them.
Unlabelled is not undamaged; Mariupol is the tuning area, north-west Kyiv is held out and not shown here.

## mariupol, run `mariupol-ref180`: normal period from -180 d to -30 d

10 cells; normal passes per cell and date set 23-25; patch placement from the -180 d stack.

| scorer | reference | threshold rule | threshold | positives found | -365 d placebo flagged | winter flagged | draw change |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `departure` | A: same-pass rank alone | -365 d only | 0.996667 | 45 of 1156 = 3.9% [1.7%, 6.6%] | 0.99% | 0.85% | 59% |
| `departure` | A: same-pass rank alone | both seasons | 0.996667 | 45 of 1156 = 3.9% [1.7%, 5.9%] | 0.99% | 0.85% | 59% |
| `departure` | A: same-pass rank alone | today's 0.99 / 0.95 | 0.99 | 103 of 1156 = 8.9% [5.7%, 14.5%] | 4.12% | 3.36% | 42% |
| `departure` | B: history rank (evaluation only) | -365 d only | 0.995152 | 187 of 1156 = 16.2% [10.2%, 22.3%] | 0.99% | 6.25% | 17% |
| `departure` | B: history rank (evaluation only) | both seasons | 0.999539 | 37 of 1156 = 3.2% [1.6%, 5.7%] | 0.18% | 0.99% | 47% |
| `departure` | B: history rank (evaluation only) | today's 0.99 / 0.95 | 0.99 | 276 of 1156 = 23.9% [18.3%, 30.2%] | 2.38% | 11.94% | 17% |
| `departure` | E: centred history (REFERENCE option) | -365 d only | 0.995636 | 160 of 1156 = 13.8% [9.0%, 19.9%] | 0.99% | 3.61% | 22% |
| `departure` | E: centred history (REFERENCE option) | both seasons | 0.999231 | 54 of 1156 = 4.7% [2.4%, 7.4%] | 0.22% | 0.99% | 33% |
| `departure` | E: centred history (REFERENCE option) | today's 0.99 / 0.95 | 0.99 | 241 of 1156 = 20.8% [16.8%, 26.9%] | 2.63% | 7.13% | 14% |

## mariupol, run `mariupol-ref180-logratio`: normal period from -180 d to -30 d

10 cells; normal passes per cell and date set 23-25; patch placement from the -180 d stack.

| scorer | reference | threshold rule | threshold | positives found | -365 d placebo flagged | winter flagged | draw change |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `logratio` | A: same-pass rank alone | -365 d only | 0.996667 | 37 of 1156 = 3.2% [1.7%, 4.0%] | 0.99% | 1.17% | 56% |
| `logratio` | A: same-pass rank alone | both seasons | 0.997333 | 24 of 1156 = 2.1% [1.4%, 3.1%] | 0.84% | 0.99% | 56% |
| `logratio` | A: same-pass rank alone | today's 0.99 / 0.95 | 0.99 | 70 of 1156 = 6.1% [3.9%, 7.4%] | 3.30% | 3.04% | 43% |
| `logratio` | B: history rank (evaluation only) | -365 d only | 0.996364 | 128 of 1156 = 11.1% [3.6%, 18.2%] | 0.99% | 5.42% | 32% |
| `logratio` | B: history rank (evaluation only) | both seasons | 0.999488 | 22 of 1156 = 1.9% [0.4%, 5.9%] | 0.24% | 0.99% | 70% |
| `logratio` | B: history rank (evaluation only) | today's 0.99 / 0.95 | 0.99 | 270 of 1156 = 23.4% [15.4%, 27.5%] | 2.60% | 13.63% | 23% |
| `logratio` | E: centred history (REFERENCE option) | -365 d only | 0.996970 | 81 of 1156 = 7.0% [2.5%, 13.0%] | 0.99% | 2.45% | 38% |
| `logratio` | E: centred history (REFERENCE option) | both seasons | 0.998975 | 33 of 1156 = 2.9% [0.8%, 6.3%] | 0.45% | 0.99% | 61% |
| `logratio` | E: centred history (REFERENCE option) | today's 0.99 / 0.95 | 0.99 | 202 of 1156 = 17.5% [11.9%, 20.6%] | 2.95% | 6.46% | 22% |

## mariupol, run `mariupol-ref395`: normal period from -395 d to -30 d

10 cells; normal passes per cell and date set 59-61; patch placement from the -180 d stack.

| scorer | reference | threshold rule | threshold | positives found | -365 d placebo flagged | winter flagged | draw change |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `departure` | A: same-pass rank alone | -365 d only | 0.996667 | 57 of 1156 = 4.9% [3.0%, 9.2%] | 0.99% | 0.93% | 56% |
| `departure` | A: same-pass rank alone | both seasons | 0.996667 | 57 of 1156 = 4.9% [2.8%, 8.8%] | 0.99% | 0.93% | 56% |
| `departure` | A: same-pass rank alone | today's 0.99 / 0.95 | 0.99 | 100 of 1156 = 8.7% [6.0%, 15.0%] | 3.14% | 2.93% | 40% |
| `departure` | B: history rank (evaluation only) | -365 d only | 0.995977 | 274 of 1156 = 23.7% [18.1%, 30.5%] | 0.99% | 2.87% | 16% |
| `departure` | B: history rank (evaluation only) | both seasons | 0.998452 | 170 of 1156 = 14.7% [6.3%, 21.2%] | 0.44% | 0.99% | 24% |
| `departure` | B: history rank (evaluation only) | today's 0.99 / 0.95 | 0.99 | 443 of 1156 = 38.3% [31.1%, 45.4%] | 2.90% | 7.36% | 6% |
| `departure` | E: centred history (REFERENCE option) | -365 d only | 0.995908 | 239 of 1156 = 20.7% [15.9%, 27.2%] | 0.99% | 2.34% | 13% |
| `departure` | E: centred history (REFERENCE option) | both seasons | 0.998602 | 133 of 1156 = 11.5% [6.6%, 18.3%] | 0.45% | 0.99% | 24% |
| `departure` | E: centred history (REFERENCE option) | today's 0.99 / 0.95 | 0.99 | 344 of 1156 = 29.8% [25.5%, 35.9%] | 2.75% | 5.51% | 9% |

## mariupol, run `mariupol-ref395-logratio`: normal period from -395 d to -30 d

10 cells; normal passes per cell and date set 59-61; patch placement from the -180 d stack.

| scorer | reference | threshold rule | threshold | positives found | -365 d placebo flagged | winter flagged | draw change |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `logratio` | A: same-pass rank alone | -365 d only | 0.996667 | 29 of 1156 = 2.5% [1.4%, 3.6%] | 0.99% | 1.02% | 60% |
| `logratio` | A: same-pass rank alone | both seasons | 0.996667 | 29 of 1156 = 2.5% [1.0%, 3.6%] | 0.98% | 0.99% | 60% |
| `logratio` | A: same-pass rank alone | today's 0.99 / 0.95 | 0.99 | 68 of 1156 = 5.9% [3.9%, 7.5%] | 3.40% | 2.83% | 46% |
| `logratio` | B: history rank (evaluation only) | -365 d only | 0.997195 | 104 of 1156 = 9.0% [3.6%, 12.4%] | 0.99% | 1.58% | 27% |
| `logratio` | B: history rank (evaluation only) | both seasons | 0.998453 | 64 of 1156 = 5.5% [2.8%, 10.6%] | 0.63% | 0.99% | 33% |
| `logratio` | B: history rank (evaluation only) | today's 0.99 / 0.95 | 0.99 | 267 of 1156 = 23.1% [16.6%, 26.0%] | 3.91% | 5.73% | 19% |
| `logratio` | E: centred history (REFERENCE option) | -365 d only | 0.997195 | 83 of 1156 = 7.2% [2.8%, 10.2%] | 0.99% | 1.35% | 30% |
| `logratio` | E: centred history (REFERENCE option) | both seasons | 0.998334 | 54 of 1156 = 4.7% [2.2%, 8.3%] | 0.74% | 0.99% | 40% |
| `logratio` | E: centred history (REFERENCE option) | today's 0.99 / 0.95 | 0.99 | 200 of 1156 = 17.3% [12.8%, 19.4%] | 3.72% | 4.37% | 23% |

## Six dated cases, options off and on


Written by `backtest/options.py` from runs of `backtest/run.py --options`. Flagged = supported or date_differs; brackets in hours, '(no)' when the event lies outside; verdicts and reasons are compared with the first setting (off (defaults)).

### `departure`

| setting | supported (of 6) | all-track brackets h | early date flagged | patches as claims flagged (of 120) | verdicts differing | reasons / notes added |
| --- | --- | --- | --- | --- | --- | --- |
| off (defaults) | 4 | kharkiv 120.1; mukachevo 35.8; kremenchuk 84.3; fontanka 167.9 | 0 | 3 | - | - |
| REFERENCE=centred_history | 5 | kharkiv 120.1; mukachevo 35.8; mariupol 288.0; kremenchuk 204.4; fontanka 167.9 | 0 | 3 | mariupol: not_detectable -> supported | - |
| AREA_WIDE=guarded | 4 | kharkiv 120.1; mukachevo 35.8; kremenchuk 84.3; fontanka 167.9 | 0 | 3 | - | - |
| CONFIRM_MIN_GAP_DAYS=5 | 4 | kharkiv 120.1; mukachevo 35.8; kremenchuk 84.3; fontanka 167.9 | 0 | 4 | - | - |
| PATCH_DRAWS=3 | 4 | kharkiv 120.1; mukachevo 35.8; kremenchuk 84.3; fontanka 167.9 | 0 | 3 | - | - |
| recommended set (centred history; CENTRED_RANK_CHANGED 0.9986; CENTRED_RANK_LASTING 0.993; gap 5; draws 3; 180-day normal) | 4 | kharkiv 120.1; mukachevo 35.8; kremenchuk 492.4; fontanka 167.9 | 0 | 2 | - | - |

### `logratio`

| setting | supported (of 6) | all-track brackets h | early date flagged | patches as claims flagged (of 120) | verdicts differing | reasons / notes added |
| --- | --- | --- | --- | --- | --- | --- |
| off (defaults) | 5 | kharkiv 120.1; mukachevo 144.0; mariupol 576.0; kremenchuk 576.0; fontanka 167.9 | 1 | 3 | - | - |
| REFERENCE=centred_history | 3 | mukachevo 59.7; mariupol 288.0; fontanka 167.9 | 1 | 4 | kharkiv: supported -> inconclusive; kremenchuk: supported -> not_detectable | kharkiv: change_before |
| AREA_WIDE=guarded | 5 | kharkiv 120.1; mukachevo 144.0; mariupol 576.0; kremenchuk 576.0; fontanka 167.9 | 1 | 3 | - | mariupol: note area_wide |
| CONFIRM_MIN_GAP_DAYS=5 | 5 | kharkiv 120.1; mukachevo 144.0; mariupol 576.0; kremenchuk 576.0; fontanka None (no) | 1 | 3 | - | - |
| PATCH_DRAWS=3 | 5 | kharkiv 120.1; mukachevo 144.0; mariupol 576.0; kremenchuk 576.0; fontanka 167.9 | 1 | 3 | - | mukachevo: note patch_draw; mariupol: note patch_draw |
| recommended set (centred history; CENTRED_RANK_CHANGED 0.9986; CENTRED_RANK_LASTING 0.993; gap 5; draws 3; 180-day normal) | 2 | mariupol 576.0; fontanka 167.9 | 1 | 0 | kharkiv: supported -> inconclusive; mukachevo: supported -> not_detectable; kremenchuk: supported -> not_detectable | kharkiv: change_before |

