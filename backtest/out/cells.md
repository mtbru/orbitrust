# Detection on the label cells

Written by `backtest/cells.py --report` from the runs in `cache/cells/*.json`.
A = same-pass rank among the 300 patches (verdict.call_passes as it is); B = history rank among the pooled normal-period patch scores of the group, with the same own-history clause and confirmation. Found = a pass in the after-window changed and confirmed by one of the next two passes (size rule ignored).
Matched tables: every scorer is set to the same flag rate on the placebo claims (the same outlines and dates one year earlier), by a threshold on its level: the best after-window pass level, each pass capped by the better of the next two (a continuous stand-in for changed and confirmed). Recall is the share of positives at or above that threshold; one threshold for all sizes. Rates: 1 %, and `departure`'s as-is placebo rate (held fixed in the bootstrap).
Intervals: 95 % percentile, cluster bootstrap over cells (2000 draws, seed 2022): the cells are resampled with replacement, positives and placebo claims of a drawn cell go in together, and the threshold is re-estimated in every draw. The last column is the paired difference to `departure` in the same draw; an interval that contains 0 does not separate the two scorers.
Unlabelled means UNOSAT has no point there, not that the building is undamaged: in a war zone part of the unlabelled flags can be real damage (see the assessed share). Mariupol is the tuning area; north-west Kyiv is held out: choose settings on Mariupol only.
Contamination has a chance level without any change (a pass beats the maximum of n normal passes about 1/(n+1) of the time), so compare test with placebo dates; the direct count of changed patches is `backtest/patch_change.py`.

## mariupol (tuning), run `mariupol`

10 cells, claimed 2022-04-13, after-window from 2022-03-14 to the label's image date; UNOSAT assessed share of the cells: unknown.

### Placebo-matched recall

#### Reference A (same-pass rank among the patches), placebo rate 1 %

| scorer | threshold | placebo flagged | recall <450 (n=990) | recall 450-2000 (n=149) | recall >2000 (n=17) | recall all (n=1156) | all: minus `departure` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `departure` | 0.9967 | 0.78% | 0.024 [0.011, 0.039] | 0.047 [0.000, 0.085] | 0.176 [0.000, 0.263] | 0.029 [0.016, 0.042] | - |
| `logratio` | 0.9967 | 0.79% | 0.022 [0.015, 0.038] | 0.148 [0.016, 0.299] | 0.294 [0.111, 0.600] | 0.042 [0.020, 0.072] | +0.013 [-0.013, +0.045] |

#### Reference A (same-pass rank among the patches), placebo rate `departure` as is (4.1%)

| scorer | threshold | placebo flagged | recall <450 (n=990) | recall 450-2000 (n=149) | recall >2000 (n=17) | recall all (n=1156) | all: minus `departure` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `departure` | 0.9800 | 3.72% | 0.081 [0.042, 0.159] | 0.114 [0.073, 0.174] | 0.235 [0.000, 0.345] | 0.087 [0.053, 0.154] | - |
| `logratio` | 0.9767 | 3.59% | 0.063 [0.045, 0.103] | 0.228 [0.089, 0.354] | 0.471 [0.250, 0.800] | 0.090 [0.058, 0.142] | +0.003 [-0.064, +0.051] |

#### Reference B (history rank, evaluation only), placebo rate 1 %

| scorer | threshold | placebo flagged | recall <450 (n=990) | recall 450-2000 (n=149) | recall >2000 (n=17) | recall all (n=1156) | all: minus `departure` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `departure` | 0.9911 | 0.97% | 0.140 [0.085, 0.217] | 0.201 [0.127, 0.297] | 0.647 [0.333, 0.925] | 0.156 [0.106, 0.219] | - |
| `logratio` | 0.9925 | 0.97% | 0.111 [0.046, 0.177] | 0.309 [0.130, 0.450] | 0.706 [0.333, 0.909] | 0.145 [0.066, 0.217] | -0.010 [-0.116, +0.047] |

#### Reference B (history rank, evaluation only), placebo rate `departure` as is (4.1%)

| scorer | threshold | placebo flagged | recall <450 (n=990) | recall 450-2000 (n=149) | recall >2000 (n=17) | recall all (n=1156) | all: minus `departure` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `departure` | 0.9692 | 4.12% | 0.308 [0.241, 0.387] | 0.503 [0.372, 0.622] | 0.765 [0.643, 1.000] | 0.340 [0.275, 0.411] | - |
| `logratio` | 0.9676 | 4.12% | 0.319 [0.254, 0.385] | 0.584 [0.422, 0.717] | 0.824 [0.625, 0.945] | 0.361 [0.289, 0.429] | +0.021 [-0.045, +0.053] |

### `departure`: as-is counts (changed and confirmed)

| size m2 | positives | unlabelled | AUC max rank after | A: found pos | A: flagged unl. | A: placebo flagged | B: found pos | B: flagged unl. | B: placebo flagged |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| <450 | 990 | 6825 | 0.5863 | 81 | 240 | 362 of 8945 (4.0%) | 216 | 535 | 208 of 8945 (2.3%) |
| 450-2000 | 149 | 534 | 0.6533 | 21 | 24 | 51 of 1195 (4.3%) | 48 | 78 | 30 of 1195 (2.5%) |
| >2000 | 17 | 33 | 0.6586 | 5 | 4 | 10 of 131 (7.6%) | 12 | 6 | 6 of 131 (4.6%) |
| all | 1156 | 7392 | 0.594 | 107 | 268 | 423 of 10271 (4.1%) | 276 | 619 | 244 of 10271 (2.4%) |

### `logratio`: as-is counts (changed and confirmed)

| size m2 | positives | unlabelled | AUC max rank after | A: found pos | A: flagged unl. | A: placebo flagged | B: found pos | B: flagged unl. | B: placebo flagged |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| <450 | 990 | 6825 | 0.5562 | 55 | 198 | 258 of 8945 (2.9%) | 209 | 558 | 194 of 8945 (2.2%) |
| 450-2000 | 149 | 534 | 0.6154 | 30 | 35 | 68 of 1195 (5.7%) | 64 | 87 | 63 of 1195 (5.3%) |
| >2000 | 17 | 33 | 0.7184 | 11 | 8 | 13 of 131 (9.9%) | 14 | 13 | 10 of 131 (7.6%) |
| all | 1156 | 7392 | 0.5675 | 96 | 241 | 339 of 10271 (3.3%) | 287 | 658 | 267 of 10271 (2.6%) |

#### Contamination (share of patches above their own normal maximum)

| scorer | dates | passes (cell x pass) | median share | p90 share | 1-30 % | above 30 % | positives own-history only |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `departure` | test | 130 | 0.100 | 0.180 | 130 | 0 | 571 of 1156 |
| `departure` | placebo | 120 | 0.030 | 0.053 | 117 | 0 | - |
| `logratio` | test | 130 | 0.135 | 0.240 | 126 | 4 | 736 of 1156 |
| `logratio` | placebo | 120 | 0.042 | 0.080 | 120 | 0 | - |

## kyiv_nw (held out), run `kyiv_nw`

10 cells, claimed 2022-03-10, after-window from 2022-02-24 to the label's image date; UNOSAT assessed share of the cells: 0.25, 0.10, 1.00, 1.00, 0.99, 1.00, 0.54, 0.82, 0.71, 0.92.

### Placebo-matched recall

#### Reference A (same-pass rank among the patches), placebo rate 1 %

| scorer | threshold | placebo flagged | recall <450 (n=336) | recall 450-2000 (n=47) | recall >2000 (n=18) | recall all (n=401) | all: minus `departure` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `departure` | 0.9833 | 0.93% | 0.054 [0.025, 0.086] | 0.043 [0.000, 0.102] | 0.389 [0.167, 0.706] | 0.067 [0.041, 0.102] | - |
| `logratio` | 0.9967 | 0.58% | 0.003 [0.000, 0.030] | 0.000 [0.000, 0.062] | 0.222 [0.000, 0.401] | 0.012 [0.003, 0.045] | -0.055 [-0.086, -0.017] |

#### Reference A (same-pass rank among the patches), placebo rate `departure` as is (1.5%)

| scorer | threshold | placebo flagged | recall <450 (n=336) | recall 450-2000 (n=47) | recall >2000 (n=18) | recall all (n=401) | all: minus `departure` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `departure` | 0.9800 | 1.17% | 0.065 [0.034, 0.103] | 0.085 [0.000, 0.150] | 0.444 [0.167, 0.737] | 0.085 [0.051, 0.118] | - |
| `logratio` | 0.9900 | 1.44% | 0.018 [0.000, 0.045] | 0.021 [0.000, 0.073] | 0.278 [0.100, 0.467] | 0.030 [0.007, 0.055] | -0.055 [-0.097, -0.018] |

#### Reference B (history rank, evaluation only), placebo rate 1 %

| scorer | threshold | placebo flagged | recall <450 (n=336) | recall 450-2000 (n=47) | recall >2000 (n=18) | recall all (n=401) | all: minus `departure` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `departure` | 0.9662 | 0.97% | 0.161 [0.087, 0.241] | 0.170 [0.053, 0.270] | 0.722 [0.500, 0.880] | 0.187 [0.113, 0.263] | - |
| `logratio` | 0.9892 | 0.99% | 0.018 [0.003, 0.086] | 0.021 [0.000, 0.077] | 0.500 [0.421, 0.600] | 0.040 [0.021, 0.105] | -0.147 [-0.204, -0.074] |

#### Reference B (history rank, evaluation only), placebo rate `departure` as is (1.5%)

| scorer | threshold | placebo flagged | recall <450 (n=336) | recall 450-2000 (n=47) | recall >2000 (n=18) | recall all (n=401) | all: minus `departure` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `departure` | 0.9582 | 1.48% | 0.208 [0.132, 0.280] | 0.234 [0.059, 0.373] | 0.778 [0.500, 0.889] | 0.237 [0.159, 0.299] | - |
| `logratio` | 0.9831 | 1.48% | 0.051 [0.013, 0.141] | 0.021 [0.000, 0.153] | 0.500 [0.450, 0.688] | 0.067 [0.039, 0.156] | -0.170 [-0.204, -0.102] |

### `departure`: as-is counts (changed and confirmed)

| size m2 | positives | unlabelled | AUC max rank after | A: found pos | A: flagged unl. | A: placebo flagged | B: found pos | B: flagged unl. | B: placebo flagged |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| <450 | 336 | 3523 | 0.6804 | 28 | 45 | 51 of 4019 (1.3%) | 40 | 51 | 16 of 4019 (0.4%) |
| 450-2000 | 47 | 661 | 0.65 | 4 | 12 | 19 of 780 (2.4%) | 8 | 17 | 5 of 780 (0.6%) |
| >2000 | 18 | 32 | 0.7943 | 8 | 3 | 3 of 60 (5.0%) | 12 | 3 | 0 of 60 (0.0%) |
| all | 401 | 4216 | 0.6824 | 40 | 60 | 73 of 4859 (1.5%) | 60 | 71 | 21 of 4859 (0.4%) |

### `logratio`: as-is counts (changed and confirmed)

| size m2 | positives | unlabelled | AUC max rank after | A: found pos | A: flagged unl. | A: placebo flagged | B: found pos | B: flagged unl. | B: placebo flagged |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| <450 | 336 | 3523 | 0.6854 | 18 | 55 | 70 of 4019 (1.7%) | 27 | 63 | 46 of 4019 (1.1%) |
| 450-2000 | 47 | 661 | 0.5389 | 2 | 38 | 72 of 780 (9.2%) | 3 | 37 | 46 of 780 (5.9%) |
| >2000 | 18 | 32 | 0.6753 | 5 | 5 | 9 of 60 (15.0%) | 9 | 4 | 8 of 60 (13.3%) |
| all | 401 | 4216 | 0.6684 | 25 | 98 | 151 of 4859 (3.1%) | 39 | 104 | 100 of 4859 (2.1%) |

#### Contamination (share of patches above their own normal maximum)

| scorer | dates | passes (cell x pass) | median share | p90 share | 1-30 % | above 30 % | positives own-history only |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `departure` | test | 180 | 0.030 | 0.057 | 171 | 0 | 112 of 401 |
| `departure` | placebo | 190 | 0.010 | 0.087 | 131 | 0 | - |
| `logratio` | test | 180 | 0.037 | 0.073 | 169 | 0 | 155 of 401 |
| `logratio` | placebo | 190 | 0.017 | 0.150 | 148 | 0 | - |

