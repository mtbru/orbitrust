# Six dated cases, options off and on

Written by `backtest/options.py` from runs of `backtest/run.py --options`. Flagged = supported or date_differs; brackets in hours, '(no)' when the event lies outside; verdicts and reasons are compared with the first setting (off (defaults)).

## `departure`

| setting | supported (of 6) | all-track brackets h | early date flagged | patches as claims flagged (of 120) | verdicts differing | reasons / notes added |
| --- | --- | --- | --- | --- | --- | --- |
| off (defaults) | 4 | kharkiv 120.1; mukachevo 35.8; kremenchuk 84.3; fontanka 167.9 | 0 | 3 | - | - |
| REFERENCE=centred_history | 5 | kharkiv 120.1; mukachevo 35.8; mariupol 288.0; kremenchuk 204.4; fontanka 167.9 | 0 | 3 | mariupol: not_detectable -> supported | - |
| AREA_WIDE=guarded | 4 | kharkiv 120.1; mukachevo 35.8; kremenchuk 84.3; fontanka 167.9 | 0 | 3 | - | - |
| CONFIRM_MIN_GAP_DAYS=5 | 4 | kharkiv 120.1; mukachevo 35.8; kremenchuk 84.3; fontanka 167.9 | 0 | 4 | - | - |
| PATCH_DRAWS=3 | 4 | kharkiv 120.1; mukachevo 35.8; kremenchuk 84.3; fontanka 167.9 | 0 | 3 | - | - |
| recommended set (centred history; CENTRED_RANK_CHANGED 0.9986; CENTRED_RANK_LASTING 0.993; gap 5; draws 3; 180-day normal) | 4 | kharkiv 120.1; mukachevo 35.8; kremenchuk 492.4; fontanka 167.9 | 0 | 2 | - | - |

## `logratio`

| setting | supported (of 6) | all-track brackets h | early date flagged | patches as claims flagged (of 120) | verdicts differing | reasons / notes added |
| --- | --- | --- | --- | --- | --- | --- |
| off (defaults) | 5 | kharkiv 120.1; mukachevo 144.0; mariupol 576.0; kremenchuk 576.0; fontanka 167.9 | 1 | 3 | - | - |
| REFERENCE=centred_history | 3 | mukachevo 59.7; mariupol 288.0; fontanka 167.9 | 1 | 4 | kharkiv: supported -> inconclusive; kremenchuk: supported -> not_detectable | kharkiv: change_before |
| AREA_WIDE=guarded | 5 | kharkiv 120.1; mukachevo 144.0; mariupol 576.0; kremenchuk 576.0; fontanka 167.9 | 1 | 3 | - | mariupol: note area_wide |
| CONFIRM_MIN_GAP_DAYS=5 | 5 | kharkiv 120.1; mukachevo 144.0; mariupol 576.0; kremenchuk 576.0; fontanka None (no) | 1 | 3 | - | - |
| PATCH_DRAWS=3 | 5 | kharkiv 120.1; mukachevo 144.0; mariupol 576.0; kremenchuk 576.0; fontanka 167.9 | 1 | 3 | - | mukachevo: note patch_draw; mariupol: note patch_draw |
| recommended set (centred history; CENTRED_RANK_CHANGED 0.9986; CENTRED_RANK_LASTING 0.993; gap 5; draws 3; 180-day normal) | 2 | mariupol 576.0; fontanka 167.9 | 1 | 0 | kharkiv: supported -> inconclusive; mukachevo: supported -> not_detectable; kremenchuk: supported -> not_detectable | kharkiv: change_before |

