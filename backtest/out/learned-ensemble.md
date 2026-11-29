# Back-test

Run 2026-11-28 20:04; every number below comes from `summary.json` of this run.

## Scorer `departure`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Epicentr K hypermarket, Heroiv Pratsi St (now Neskorenykh St), Kharkiv | supported | True | 120.1 | 288.0 | 116: 1.00, 43: 1.00 | 0.78 | not_detectable | inconclusive 2, not_detectable 18 |
| Flex electronics plant, Mukachevo (main building) | supported | True | 35.8 | 144.0 | 102: 1.00, 29: 1.00, 153: 1.00, 80: 1.00 | 0.96 | inconclusive | date_differs 1, inconclusive 4, not_detectable 15 |
| Drama Theatre, Mariupol | not_detectable | False | None | None | 43: 0.65, 94: 0.97 | 0.9667 | not_detectable | inconclusive 1, not_detectable 17, supported 2 |
| Amstor shopping centre, Kremenchuk | supported | True | 84.3 | 288.0 | 65: 1.00, 138: 0.99, 14: 1.00 | 0.8667 | not_detectable | inconclusive 1, not_detectable 19 |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | True | None | 288.0 | 36: 0.98, 87: 1.00, 160: 1.00 | 0.8367 | inconclusive | inconclusive 2, not_detectable 18 |
| Riviera shopping centre, Fontanka near Odesa | supported | True | 167.9 | 288.0 | 87: 1.00, 138: 1.00, 160: 1.00 | 1.0 | inconclusive | not_detectable 20 |

## Scorer `departure_cnn`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Epicentr K hypermarket, Heroiv Pratsi St (now Neskorenykh St), Kharkiv | supported | True | 120.1 | 288.0 | 116: 1.00, 43: 1.00 | 0.97 | not_detectable | inconclusive 1, not_detectable 19 |
| Flex electronics plant, Mukachevo (main building) | supported | True | 35.8 | 144.0 | 102: 1.00, 29: 1.00, 153: 1.00, 80: 1.00 | 0.85 | inconclusive | date_differs 1, inconclusive 4, not_detectable 15 |
| Drama Theatre, Mariupol | not_detectable | False | None | None | 43: 0.66, 94: 0.87 | 0.8633 | not_detectable | date_differs 1, inconclusive 1, not_detectable 17, supported 1 |
| Amstor shopping centre, Kremenchuk | supported | True | 84.3 | 288.0 | 65: 1.00, 138: 1.00, 14: 1.00 | 0.9667 | inconclusive | date_differs 1, inconclusive 1, not_detectable 18 |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | False | None | None | 36: 1.00, 87: 0.71, 160: 0.53 | 0.4467 | supported | not_detectable 20 |
| Riviera shopping centre, Fontanka near Odesa | inconclusive (change_before) | False | None | 288.0 | 87: 1.00, 138: 1.00, 160: 1.00 | 1.0 | not_detectable | inconclusive 1, not_detectable 19 |

