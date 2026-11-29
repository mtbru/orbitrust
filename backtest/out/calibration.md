# Damage probability: fit on six UNOSAT areas, read area by area

Buildings of 1000 m² or more; logistic regression on logit(level), level = best persistence-aware rank among the patches after the start of fighting (reference A); 1000 refits for the interval. Read by leaving one area out: each area predicted by a fit on the other five, at its own share of damaged buildings.

## `departure_cnn`

Fit on all: intercept -4.895, slope 1.099, 88 damaged of 933 buildings in 6 areas. One area left out at a time: Brier 0.0423 against 0.0854 for a flat guess, AUC 0.922.

| predicted | buildings | mean predicted | damaged in fact |
| --- | --- | --- | --- |
| 0% to 5% | 662 | 1.8% | 1.8% |
| 5% to 20% | 173 | 9.3% | 7.5% |
| 20% to 50% | 51 | 32.6% | 39.2% |
| 50% to 100% | 47 | 81.5% | 91.5% |

## `departure`

Fit on all: intercept -4.422, slope 0.970, 88 damaged of 933 buildings in 6 areas. One area left out at a time: Brier 0.0505 against 0.0854 for a flat guess, AUC 0.914.

| predicted | buildings | mean predicted | damaged in fact |
| --- | --- | --- | --- |
| 0% to 5% | 598 | 2.1% | 1.3% |
| 5% to 20% | 229 | 9.3% | 7.4% |
| 20% to 50% | 56 | 31.7% | 42.9% |
| 50% to 100% | 50 | 76.5% | 78.0% |

## `cnn_c12`

Fit on all: intercept -4.623, slope 0.987, 88 damaged of 933 buildings in 6 areas. One area left out at a time: Brier 0.0464 against 0.0854 for a flat guess, AUC 0.924.

| predicted | buildings | mean predicted | damaged in fact |
| --- | --- | --- | --- |
| 0% to 5% | 686 | 2.0% | 1.9% |
| 5% to 20% | 151 | 9.3% | 9.3% |
| 20% to 50% | 44 | 32.7% | 43.2% |
| 50% to 100% | 52 | 75.2% | 80.8% |

## `cnn_s1_size`

Fit on all: intercept -4.750, slope 1.033, 88 damaged of 933 buildings in 6 areas. One area left out at a time: Brier 0.0465 against 0.0854 for a flat guess, AUC 0.914.

| predicted | buildings | mean predicted | damaged in fact |
| --- | --- | --- | --- |
| 0% to 5% | 673 | 2.1% | 2.1% |
| 5% to 20% | 170 | 9.3% | 9.4% |
| 20% to 50% | 39 | 30.4% | 38.5% |
| 50% to 100% | 51 | 74.9% | 84.3% |

