# Pass quality from interference reports

Scorer `departure`; every number comes from `pass-quality.json` of this run.
Flagged: interference detected or persistent within 3 s of the time the slice passed the building.
Ranks are those of normal-period passes, flagged against the rest.

| case | passes | no report | flagged near building | flagged anywhere in slice | normal ranks flagged: n, median, share >= 0.99 | the rest | all passes | flagged left out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| kharkiv_epicentr | 37 | 0 | 0 | 30 | 0 None None | 25 0.607 0.04 | supported, 120.1 h | supported, 120.1 h |
| mukachevo_flex | 125 | 0 | 22 | 108 | 13 0.227 0.077 | 74 0.467 0.095 | supported, 35.8 h | inconclusive, 35.8 h |
| mariupol_theatre | 57 | 8 | 1 | 11 | 1 0.583 0.0 | 24 0.418 0.0 | not_detectable, None h | not_detectable, None h |
| kremenchuk_amstor | 54 | 0 | 6 | 30 | 4 0.263 0.0 | 32 0.47 0.031 | supported, 84.3 h | supported, 204.4 h |
| kyiv_retroville | 72 | 14 | 2 | 16 | 1 0.0 0.0 | 36 0.387 0.222 | inconclusive, None h | inconclusive, 167.9 h |
| fontanka_riviera | 70 | 0 | 0 | 10 | 0 None None | 35 0.49 0.057 | supported, 167.9 h | supported, 167.9 h |
