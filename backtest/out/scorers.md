# Scorers compared

Written by `backtest/compare.py` from `summary.json` and `unosat-*.json`.
Dated cases: verdict with the true date, all-track bracket widths in hours where the bracket contains the event, verdicts that flag a date 60 days early, and patches treated as claims that get flagged.
UNOSAT: AUC of the highest rank after the start of fighting (damaged against undamaged), and buildings flagged (supported or date differs) per label, as found of decidable (outline >= 2000 m2, below it every verdict is inconclusive), then in brackets found of all sizes.

| scorer | dated: supported | brackets (h) | early date flagged | patches flagged | UNOSAT |
| --- | --- | --- | --- | --- | --- |
| `bright` | 3 of 6 | 120.1, 35.8, 84.3, 167.9 | 0 of 6 | 5 of 120 | irpin: AUC 0.7812, damaged 3 of 8 (3 of 12), undamaged 0 of 5 (0 of 24); kharkiv: AUC 0.5132, damaged 0 of 1 (0 of 2), undamaged 0 of 18 (0 of 95) |
| `departure` | 4 of 6 | 120.1, 35.8, 84.3, 167.9 | 0 of 6 | 3 of 120 | irpin: AUC 0.7812, damaged 3 of 8 (3 of 12), undamaged 0 of 5 (0 of 24); kharkiv: AUC 0.8053, damaged 0 of 1 (0 of 2), undamaged 1 of 18 (1 of 95) |
| `departure_all` | 4 of 6 | 120.1, 35.8, 576.0, 84.3, 167.9, 167.9 | 0 of 6 | 6 of 120 | irpin: AUC 0.7656, damaged 3 of 8 (3 of 12), undamaged 0 of 5 (0 of 24); kharkiv: AUC 0.8421, damaged 0 of 1 (0 of 2), undamaged 0 of 18 (0 of 95) |
| `departure_drop` | 3 of 6 | 120.1, 35.8, 84.3 | 0 of 6 | 4 of 120 | irpin: AUC 0.7031, damaged 2 of 8 (2 of 12), undamaged 0 of 5 (0 of 24); kharkiv: AUC 0.6263, damaged 0 of 1 (0 of 2), undamaged 2 of 18 (2 of 95) |
| `departure_meanstd` | 4 of 6 | 120.1, 59.7, 864.0, 84.3, 84.3, 167.9 | 0 of 6 | 4 of 120 | irpin: AUC 0.8646, damaged 3 of 8 (3 of 12), undamaged 0 of 5 (0 of 24); kharkiv: AUC 0.8632, damaged 0 of 1 (0 of 2), undamaged 0 of 18 (0 of 95) |
| `departure_rss` | 4 of 6 | 120.1, 35.8, 84.3, 167.9, 167.9 | 1 of 6 | 3 of 120 | irpin: AUC 0.7969, damaged 3 of 8 (3 of 12), undamaged 0 of 5 (0 of 24); kharkiv: AUC 0.8395, damaged 0 of 1 (0 of 2), undamaged 1 of 18 (1 of 95) |
| `departure_vv` | 4 of 6 | 120.1, 35.8, 84.3 | 1 of 6 | 3 of 120 | irpin: AUC 0.7309, damaged 3 of 8 (3 of 12), undamaged 0 of 5 (0 of 24); kharkiv: AUC 0.4447, damaged 0 of 1 (0 of 2), undamaged 0 of 18 (0 of 95) |
| `logratio` | 5 of 6 | 120.1, 144.0, 576.0, 576.0, 84.3, 167.9 | 1 of 6 | 3 of 120 | irpin: AUC 0.7674, damaged 4 of 8 (4 of 12), undamaged 0 of 5 (0 of 24); kharkiv: AUC 0.8526, damaged 0 of 1 (0 of 2), undamaged 0 of 18 (0 of 95) |
| `pixel` | 4 of 6 | 120.1, 35.8, 288.0, 84.3, 167.9, 167.9 | 0 of 6 | 3 of 120 | irpin: AUC 0.7135, damaged 3 of 8 (3 of 12), undamaged 0 of 5 (0 of 24); kharkiv: AUC 0.8684, damaged 0 of 1 (0 of 2), undamaged 0 of 18 (0 of 95) |
