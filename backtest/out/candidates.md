# Back-test

Run 2026-11-28 07:28; every number below comes from `summary.json` of this run.

## Scorer `bright`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | True | None | 288.0 | 36: 0.98, 87: 1.00, 160: 1.00 | 0.7467 | inconclusive | date_differs 1, not_detectable 19 |
| Riviera shopping centre, Fontanka near Odesa | supported | True | 167.9 | 288.0 | 87: 1.00, 138: 1.00, 160: 1.00 | 1.0 | inconclusive | not_detectable 20 |

## Scorer `departure`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | True | None | 288.0 | 36: 0.98, 87: 1.00, 160: 1.00 | 0.8367 | inconclusive | inconclusive 2, not_detectable 18 |
| Riviera shopping centre, Fontanka near Odesa | supported | True | 167.9 | 288.0 | 87: 1.00, 138: 1.00, 160: 1.00 | 1.0 | inconclusive | not_detectable 20 |

## Scorer `departure_all`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | True | 167.9 | 288.0 | 36: 0.97, 87: 1.00, 160: 1.00 | 0.7633 | inconclusive | date_differs 1, inconclusive 1, not_detectable 18 |
| Riviera shopping centre, Fontanka near Odesa | supported | True | 167.9 | 288.0 | 87: 1.00, 138: 1.00, 160: 1.00 | 1.0 | inconclusive | inconclusive 1, not_detectable 19 |

## Scorer `departure_drop`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | False | None | 288.0 | 36: 0.30, 87: 1.00, 160: 1.00 | 1.0 | inconclusive | not_detectable 20 |
| Riviera shopping centre, Fontanka near Odesa | inconclusive (change_before) | False | None | 288.0 | 87: 1.00, 138: 1.00, 160: 1.00 | 1.0 | inconclusive | not_detectable 20 |

## Scorer `departure_meanstd`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | True | 84.3 | 288.0 | 36: 1.00, 87: 1.00, 160: 1.00 | 0.6533 | inconclusive | not_detectable 20 |
| Riviera shopping centre, Fontanka near Odesa | supported | True | 167.9 | 288.0 | 87: 1.00, 138: 1.00, 160: 1.00 | 1.0 | inconclusive | not_detectable 20 |

## Scorer `departure_rss`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | True | 167.9 | 288.0 | 36: 0.98, 87: 1.00, 160: 1.00 | 0.89 | inconclusive | inconclusive 2, not_detectable 18 |
| Riviera shopping centre, Fontanka near Odesa | supported | True | 167.9 | 288.0 | 87: 1.00, 138: 1.00, 160: 1.00 | 1.0 | inconclusive | not_detectable 20 |

## Scorer `departure_vv`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | True | None | 288.0 | 36: 0.91, 87: 1.00, 160: 1.00 | 0.9633 | supported | inconclusive 2, not_detectable 18 |
| Riviera shopping centre, Fontanka near Odesa | supported | False | None | 288.0 | 87: 1.00, 138: 1.00, 160: 1.00 | 1.0 | inconclusive | inconclusive 1, not_detectable 19 |

## Scorer `logratio`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | True | 84.3 | 288.0 | 36: 1.00, 87: 1.00, 160: 1.00 | 0.7767 | supported | inconclusive 2, not_detectable 18 |
| Riviera shopping centre, Fontanka near Odesa | supported | True | 167.9 | 288.0 | 87: 1.00, 138: 0.97, 160: 1.00 | 1.0 | inconclusive | date_differs 1, inconclusive 1, not_detectable 18 |

## Scorer `pixel`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | True | 167.9 | 288.0 | 36: 0.94, 87: 1.00, 160: 1.00 | 0.9367 | inconclusive | inconclusive 2, not_detectable 18 |
| Riviera shopping centre, Fontanka near Odesa | supported | True | 167.9 | 288.0 | 87: 1.00, 138: 1.00, 160: 1.00 | 1.0 | inconclusive | not_detectable 20 |

