# Back-test

Run 2026-11-28 17:40; every number below comes from `summary.json` of this run.

## Scorer `departure`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Epicentr K hypermarket, Heroiv Pratsi St (now Neskorenykh St), Kharkiv | supported | True | 120.1 | 288.0 | 116: 1.00, 43: 1.00 | 0.78 | not_detectable | inconclusive 2, not_detectable 18 |
| Flex electronics plant, Mukachevo (main building) | supported | True | 35.8 | 144.0 | 102: 1.00, 29: 1.00, 153: 1.00, 80: 1.00 | 0.96 | inconclusive | date_differs 1, inconclusive 4, not_detectable 15 |
| Drama Theatre, Mariupol | not_detectable | False | None | None | 43: 0.65, 94: 0.97 | 0.9667 | not_detectable | inconclusive 1, not_detectable 17, supported 2 |
| Amstor shopping centre, Kremenchuk | supported | True | 84.3 | 288.0 | 65: 1.00, 138: 0.99, 14: 1.00 | 0.8667 | not_detectable | inconclusive 1, not_detectable 19 |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | True | None | 288.0 | 36: 0.98, 87: 1.00, 160: 1.00 | 0.8367 | inconclusive | inconclusive 2, not_detectable 18 |
| Riviera shopping centre, Fontanka near Odesa | supported | True | 167.9 | 288.0 | 87: 1.00, 138: 1.00, 160: 1.00 | 1.0 | inconclusive | not_detectable 20 |

## Scorer `cnn_s1_size`

| case | verdict | bracket contains event | all-track h | same-track h | rank first pass after, per track | max rank before | date 60 d early | 20 patches as claims |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Epicentr K hypermarket, Heroiv Pratsi St (now Neskorenykh St), Kharkiv | supported | True | 120.1 | 288.0 | 116: 1.00, 43: 1.00 | 0.8367 | not_detectable | inconclusive 2, not_detectable 18 |
| Flex electronics plant, Mukachevo (main building) | supported | True | 35.8 | 144.0 | 102: 1.00, 29: 0.98, 153: 1.00, 80: 1.00 | 0.98 | not_detectable | date_differs 1, inconclusive 1, not_detectable 18 |
| Drama Theatre, Mariupol | date_differs | False | 84.3 | 288.0 | 43: 0.67, 94: 0.56 | 0.6467 | date_differs | date_differs 7, not_detectable 11, supported 2 |
| Amstor shopping centre, Kremenchuk | supported | True | 84.3 | 288.0 | 65: 0.99, 138: 0.99, 14: 1.00 | 0.9533 | not_detectable | inconclusive 2, not_detectable 18 |
| Retroville shopping centre, Kyiv | inconclusive (change_before) | True | 84.3 | 288.0 | 36: 1.00, 87: 1.00, 160: 1.00 | 0.9067 | supported | not_detectable 20 |
| Riviera shopping centre, Fontanka near Odesa | supported | False | None | 288.0 | 87: 1.00, 138: 1.00, 160: 1.00 | 1.0 | date_differs | date_differs 1, inconclusive 1, not_detectable 18 |

