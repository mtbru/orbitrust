# Back-test

Run 2026-11-28 16:06; every number below comes from `summary.json` of this run.

## Scorer `departure`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Epicentr K hypermarket, Heroiv Pratsi St (now Neskorenykh St), Kharkiv | supported | True | 120.1 | 288.0 | 116: 1.00, 43: 1.00 | 0.78 | not_detectable | inconclusive 2, not_detectable 18 |
| Flex electronics plant, Mukachevo (main building) | supported | True | 35.8 | 144.0 | 102: 1.00, 29: 1.00, 153: 1.00, 80: 1.00 | 0.96 | inconclusive | date_differs 1, inconclusive 4, not_detectable 15 |
| Drama Theatre, Mariupol | not_detectable | False | None | None | 43: 0.65, 94: 0.97 | 0.9667 | not_detectable | inconclusive 1, not_detectable 17, supported 2 |
| Amstor shopping centre, Kremenchuk | supported | True | 84.3 | 288.0 | 65: 1.00, 138: 0.99, 14: 1.00 | 0.8667 | not_detectable | inconclusive 1, not_detectable 19 |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | True | None | 288.0 | 36: 0.98, 87: 1.00, 160: 1.00 | 0.8367 | inconclusive | inconclusive 2, not_detectable 18 |
| Riviera shopping centre, Fontanka near Odesa | supported | True | 167.9 | 288.0 | 87: 1.00, 138: 1.00, 160: 1.00 | 1.0 | inconclusive | not_detectable 20 |

## Scorer `cnn_c12`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Epicentr K hypermarket, Heroiv Pratsi St (now Neskorenykh St), Kharkiv | supported | True | 120.1 | 288.0 | 116: 1.00, 43: 1.00 | 0.95 | not_detectable | inconclusive 2, not_detectable 18 |
| Flex electronics plant, Mukachevo (main building) | supported | True | 35.8 | 144.0 | 102: 1.00, 29: 0.99, 153: 1.00, 80: 1.00 | 0.9267 | not_detectable | inconclusive 5, not_detectable 15 |
| Drama Theatre, Mariupol | date_differs | False | 84.3 | 288.0 | 43: 0.65, 94: 0.64 | 0.6867 | not_detectable | date_differs 5, inconclusive 2, not_detectable 10, supported 3 |
| Amstor shopping centre, Kremenchuk | supported | True | 84.3 | 288.0 | 65: 1.00, 138: 1.00, 14: 1.00 | 0.9967 | not_detectable | date_differs 1, not_detectable 19 |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | False | None | None | 36: 1.00, 87: 0.25, 160: 0.04 | 0.9433 | inconclusive | not_detectable 20 |
| Riviera shopping centre, Fontanka near Odesa | inconclusive (change_before) | False | None | 288.0 | 87: 1.00, 138: 0.99, 160: 1.00 | 0.9933 | not_detectable | date_differs 1, inconclusive 2, not_detectable 17 |

## Scorer `cnn_c14`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Epicentr K hypermarket, Heroiv Pratsi St (now Neskorenykh St), Kharkiv | supported | True | 120.1 | 288.0 | 116: 1.00, 43: 1.00 | 0.83 | not_detectable | inconclusive 2, not_detectable 18 |
| Flex electronics plant, Mukachevo (main building) | supported | True | 35.8 | 144.0 | 102: 1.00, 29: 1.00, 153: 1.00, 80: 1.00 | 0.96 | not_detectable | inconclusive 3, not_detectable 17 |
| Drama Theatre, Mariupol | date_differs | False | 84.3 | 288.0 | 43: 0.74, 94: 0.57 | 0.7633 | date_differs | date_differs 9, inconclusive 2, not_detectable 7, supported 2 |
| Amstor shopping centre, Kremenchuk | supported | True | 204.4 | 288.0 | 65: 0.98, 138: 1.00, 14: 1.00 | 0.9633 | not_detectable | inconclusive 1, not_detectable 19 |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | False | None | None | 36: 1.00, 87: 0.58, 160: 0.21 | 0.86 | supported | not_detectable 20 |
| Riviera shopping centre, Fontanka near Odesa | inconclusive (change_before) | False | None | 288.0 | 87: 1.00, 138: 1.00, 160: 1.00 | 0.9967 | not_detectable | date_differs 1, inconclusive 1, not_detectable 18 |

