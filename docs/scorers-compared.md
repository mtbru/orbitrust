# Which scorer, where, and why

State of 28 Nov 2026.
Every number comes from files in `backtest/out/` and `ml/weights/`, all on the common split of `ml/split.json`.

## Short answer

| use | scorer | why |
| --- | --- | --- |
| the verdict on a certificate | `departure` | as many damaged buildings found as any other, the fewest false alarms, and the dated cases hold |
| the order of review in a batch (`priority` of each row) | `departure_cnn` | the best average precision on the test areas (0.66 against 0.48 for `departure`), and few false alarms (4 of 120 neighbours) |
| not used | `vision`, `cnn_c14`, the other classical variants | worse on the test areas or on the dated cases (details below) |

The reference step stays the same-pass rank among 300 neighbours.
mtbru's centred history is promising where whole districts are damaged, but it needs a twelve-month normal and has not been checked on the validation area yet.

## How we tested

All methods use one split by area, never at random:

| role | areas | use |
| --- | --- | --- |
| train | 11 UNOSAT areas, from Mariupol to Kherson | training, and tuning of variants |
| validation | Kyiv west (Irpin, Bucha, Hostomel) | choosing epochs, thresholds and variants |
| test | Chernihiv, Borodyanka, Makariv, Trostianets, Okhtyrka, and six dated cases | scored once at the end |

Two kinds of test, because they ask different questions:

- **UNOSAT areas** test detection: whether the scorer finds damaged buildings and leaves undamaged ones alone.
  UNOSAT says a building was damaged by the date of its image, not when, so these areas cannot test the date.
- **Dated cases** test the date: whether the window between two radar passes holds the known day of the strike.
  Epicentr Kharkiv, Mukachevo plant, Amstor Kremenchuk, Riviera near Odesa, Retroville Kyiv, Mariupol theatre.

## Results

### Test areas (UNOSAT, 14 damaged and 199 undamaged buildings above 2,000 m²)

| scorer | AUC above 1,000 m² | damaged flagged | undamaged flagged |
| --- | --- | --- | --- |
| `departure` | 0.80 [0.70, 0.88] | 11 of 14 | 11 of 199 |
| `cnn_c12` | **0.90** [0.84, 0.95] | 11 of 14 | **10 of 199** |
| `cnn_c14` | **0.91** [0.86, 0.95] | 11 of 14 | 13 of 199 |
| `vision` (only the 4 areas outside its training) | 0.73 [0.58, 0.85] | 2 of 7 | 4 of 40 |

"Flagged" means the verdict is "supported" or "date differs".
The AUC asks how often a damaged building ranks above an undamaged one, over the whole range.

### Dated cases

| case | `departure` | `cnn_c12` | `cnn_c14` | `cnn_s1_size` | `departure_cnn` | `vision` |
| --- | --- | --- | --- | --- | --- | --- |
| Epicentr Kharkiv | supported, 120 h | supported, 120 h | supported, 120 h | supported, 120 h | supported, 120 h | not detectable |
| Mukachevo plant | supported, 36 h | supported, 36 h | supported, 36 h | supported, 36 h | supported, 36 h | not detectable |
| Amstor Kremenchuk | supported, 84 h | supported, 84 h | supported, 204 h | supported, 84 h | supported, 84 h | not detectable |
| Riviera near Odesa | supported, 168 h | inconclusive | inconclusive | supported, window misses the day | inconclusive | inconclusive |
| Retroville Kyiv | inconclusive | inconclusive | inconclusive | inconclusive | inconclusive | inconclusive |
| Mariupol theatre | not detectable | date differs | date differs | date differs | not detectable | not detectable |
| fake early dates flagged | 0 of 6 | 0 of 6 | 2 of 6 | 3 of 6 | 1 of 6 | 0 of 6 |
| neighbours as claims, flagged | **3 of 120** | 10 of 120 | 12 of 120 | 11 of 120 | 4 of 120 | 10 of 120 |

`backtest/out/learned.md`, `learned-size.md` and `learned-ensemble.md`; `departure` gives the same in all three runs.

### Fairness tests (`tests/test_fairness.py`)

`departure` passes every check.
The networks miss a large simulated step at the building (`cnn_c12` scores it 0.02).
They score patterns they were trained on, not the size of a change.
`vision` also lets later passes leak into earlier ones and scores tracks without a normal.

### Speed, per claim

`departure` 0.2 s once a square is loaded, `cnn_c12` about 1 s on the CPU, `vision` 2.7 s.

## Why `departure` stays the default, although `cnn_c12` ranks better

1. **The certificate is decided at the top, not across the whole range.**
   A pass counts as changed only when the building beats 99 % of its 300 neighbours, and a later pass confirms it.
   The AUC also rewards a better order in the middle, among buildings that changed a little.
   There `cnn_c12` is better. At the top, where the verdict is made, both find the same 11 of 14 damaged buildings.

2. **At that point the network raises more false alarms.**
   Treated as claims, 10 of 120 neighbours get flagged with `cnn_c12` against 3 with `departure`.
   A false "supported" on a certificate costs more than a missed one, because a claims body would act on it.

3. **It loses a dated case.**
   At Riviera the network already calls passes of the normal period "changed", so the verdict becomes "inconclusive".
   `departure` dates the strike to a 168-hour window.

4. **It does not grow with the size of a change.**
   A large, even change unlike its training data scores almost nothing.
   A certificate has to hold for buildings we never trained on.

5. **It is harder to check.**
   `departure` is one formula on open Copernicus data: anyone can recompute every number in a record.
   A network needs its weights and its training data to be trusted.

One caveat is fair to the network: the thresholds 0.99 and 0.95 were set with `departure`.
With its own threshold, chosen on placebo dates, `cnn_c12` might keep its hits and drop its false alarms.
That has not been measured yet.

## Where each one is better

| situation | better | evidence |
| --- | --- | --- |
| one claim, a date to certify | `departure` | dated cases, false alarms |
| a batch of many claims: the order of review | `departure_cnn` | average precision 0.66 against 0.48 and 0.60 |
| a whole district damaged, neighbours damaged too | centred history (mtbru), with a twelve-month normal | 11.5 % against 4.9 % found at 1 % false alarms in Mariupol |
| small houses, partial damage | none of them | Sentinel-1 at 10 m does not see it |

## Precision or recall: insurer or claimant

An insurer wants few false "damaged" calls: precision first.
A claimant wants their damaged building found: recall first.
The same ranking serves both, with a strict or a loose threshold.

`backtest/operating.py` sets both thresholds on the validation area and reads them once on the test areas:

- **insurer**: the lowest threshold that flags at most 2 % of the undamaged buildings of Kyiv west;
- **claimant**: the highest threshold that still finds 80 % of its damaged buildings.

A building's level is its highest rank after the start of fighting.
Each pass counts at the lower of its own rank and the best of the next two, so one bright pass alone is not enough.
Test areas, buildings above 2,000 m² (14 damaged, 199 undamaged); A is the same-pass rank, C the centred history:

| scorer | average precision | insurer: found, false alarms, precision | claimant: found, false alarms, precision |
| --- | --- | --- | --- |
| `departure`, A | 0.59 | 12 of 14, 23, 0.34 | 13 of 14, 90, 0.13 |
| `departure`, C | 0.62 | 9 of 14, 14, 0.39 | 13 of 14, 76, 0.15 |
| `cnn_c12`, A | 0.69 | 10 of 14, **6**, **0.63** | 14 of 14, 95, 0.13 |
| `cnn_c12`, C | 0.60 | 6 of 14, 2, 0.75 | 13 of 14, 65, 0.17 |
| `cnn_s1_size`, A | 0.63 | 10 of 14, 15, 0.40 | 14 of 14, 111, 0.11 |
| `cnn_s1_size`, C | 0.63 | 8 of 14, 8, 0.50 | 14 of 14, 56, 0.20 |
| `departure_cnn`, A | 0.69 | 12 of 14, 22, 0.35 | 13 of 14, 71, 0.15 |
| `departure_cnn`, C | 0.72 | 12 of 14, 21, 0.36 | 12 of 14, 63, 0.16 |
| the verdict today, `departure` | | 11 of 14, 11, 0.50 | |

Above 1,000 m² (38 damaged, 744 undamaged) the order is the same: `cnn_c12` A gives 27 of 38 with 27 false alarms at the insurer point, `departure` A 31 of 38 with 78.

What this says:

1. **The verdict is already an insurer setting.**
   With 0.99 and a confirming pass it flags 11 of 199 undamaged buildings, 5.5 %.
2. **For an insurer, `cnn_c12` with its own threshold is the most precise.**
   It keeps 10 of 14 with 6 false alarms (3 %).
   The threshold of `departure`, set to allow 2 % in Kyiv west, allows 12 % in the test areas: its ranks move with the area more than the network's do.
3. **For a claimant, no scorer can certify.**
   Finding 13 or 14 of 14 costs 56 to 111 false alarms in 199.
   A recall-first setting can only say "look at this building", as a screen before an assessor visits.
4. **Precision depends on how many claims are real.**
   In the test areas 7 % of the large buildings are damaged.
   Among real claims the share is far higher. If half the claims are real, the insurer point gives a precision of 0.96 with `cnn_c12` and 0.88 with `departure`.

Caveats: 14 damaged buildings is few, so one building moves recall by 7 points.
The validation area has 101 undamaged buildings above 1,000 m², so the 2 % threshold rests on 2 of them.

## Would more data help the network

In principle the network can learn from more labels and `departure` cannot.
In practice, with these labels, it has stopped learning.
`ml/learned/curve.py` trains `cnn_c12` on a random share of the training places (a place is a UNOSAT point or an OSM building with all its windows):

| share of the places | places | validation AUC |
| --- | --- | --- |
| 1/8 | 887 | 0.761 |
| 1/4 | 1,774 | 0.761 |
| 1/2 | 3,549 | 0.758 |
| all | 7,098 | 0.764 |

An eighth of the data already gives the full result.
More of the same UNOSAT points will not help.
What could help is other data: outlines instead of points, dates instead of "by the image", other seasons and years, coherence from Sentinel-1 SLC as an input.
`departure` grows with data of another kind: a longer normal and more tracks per building, as mtbru's twelve-month normal shows.

## The average of the two: `departure_cnn`

Per pass, `departure_cnn` ranks the building among its 300 neighbours once with `departure` and once with `cnn_c12`, and takes the mean of the two ranks.
Ranks need no calibration between the two scales.

Read from the saved test rows, the mean of the two levels had the best average precision.
That was found after looking at the test areas, so the scorer itself went through two checks it had not seen.

**The test areas, as a ranking** (`backtest/operating.py`; 38 damaged and 744 undamaged buildings above 1,000 m²):

| scorer | average precision above 1,000 m² | above 2,000 m² |
| --- | --- | --- |
| `departure` | 0.48 | 0.59 |
| `cnn_c12` | 0.60 | 0.69 |
| `cnn_s1_size` | 0.63 | 0.63 |
| `departure_cnn` | **0.66** | 0.69 |

Resampling the buildings 2,000 times, `departure_cnn` beats `departure` above 1,000 m² by 0.17 (95 % from 0.07 to 0.28).
Against `cnn_c12` the difference is 0.07, from −0.04 to 0.18: no clear winner, and `cnn_c12` has the higher AUC.
Above 2,000 m² there are only 14 damaged buildings, and no difference is clear.

**The dated cases** (`backtest/out/learned-ensemble.md`):

- the network's false alarms mostly cancel: 4 of 120 neighbours flagged, against 10 with `cnn_c12` and 3 with `departure`;
- it still loses Riviera, because the network half already calls the normal period "changed";
- it flags one fake early date (Retroville), `departure` none.

So it does not replace `departure` on a certificate.
It ranks as well as the network with far fewer false alarms, so it orders a batch.
It inherits the network's miss of the simulated step (`tests/test_fairness.py`).

## The order of review in a batch

Every batch row now carries a `priority` from 0 to 1, from `departure_cnn` (`ORBITRUST_PRIORITY_SCORER`; empty turns it off).
It is the building's highest rank among its neighbours in the test period, each pass capped by the best of the next two, as in the confirmation rule.
The verdict still comes from `departure` alone; the priority only sorts the Register, the CSV and the fallback page.

A real batch through the backend (`backtest/batch_priority.py`): the six dated cases at their true date and 60 days early, 12 claims.

| priority from | true claim above a 60-day-early one | verdicts as in the back-test |
| --- | --- | --- |
| `departure` | 88 % of pairs | 12 of 12 |
| `cnn_c12` | 76 % | 12 of 12 |
| `departure_cnn` | 75 % | 12 of 12 |

On these few large, dated buildings `departure` orders better.
On the 782 buildings of the test areas `departure_cnn` does.
The default follows the larger test; switch with `ORBITRUST_PRIORITY_SCORER=departure` if batches are mostly large dated strikes.

## Classes 1 and 2, or 1 to 4

Training on all damage classes (`cnn_c14`) finds no more damaged buildings than classes 1 and 2 (`cnn_c12`), but raises more false alarms: 13 against 10 undamaged buildings, 12 against 10 neighbours, and 2 fake early dates.
Moderate and possible damage are mostly invisible at 10 m, so they teach noise.
Classes 1 and 2 stay the target until sharper images come in.

## Sentinel-2 next to Sentinel-1

Tested as Flo built it: the same network with Sentinel-1 alone and with Sentinel-2 channels added (the change of four bands and of the burn index NBR, `ml/learned/s2.py`, `variants.py`).
Measured on windows of the same split, not yet through the engine.

| variant | validation AUC | test AUC |
| --- | --- | --- |
| plain departure, 3 by 3 cells | 0.71 | 0.74 |
| Sentinel-2 burn index alone | 0.46 | 0.47 |
| Sentinel-1 network (`cnn_c12`) | 0.77 | 0.77 |
| Sentinel-1 network that also sees the size of the change (`cnn_s1_size`) | 0.76 | 0.77 |
| Sentinel-1 and Sentinel-2 | 0.68 | 0.70 |
| Sentinel-1 and Sentinel-2, Sentinel-2 left out in 30 % of training | 0.69 | 0.72 |

Sentinel-2 makes the network worse.
Alone, its burn index is worse than chance in the spring validation and test areas, because most training areas were seen in summer.
Sentinel-2 stays for the pictures and as supporting evidence, not as a model input.

Giving the network the size of the change keeps its AUC and fixes the missed simulated step.
Its look-ahead check still fails by 0.03, like `cnn_c14`.

## A probability instead of a rank

Every result now carries a damage probability read from the `departure_cnn` level (`docs/method-card.md`, `backtest/out/calibration.md`).
The same fit for each scorer, one area left out at a time, 933 buildings of 1,000 m² or more:

| scorer | Brier (flat guess 0.085) | AUC | said over 50 %, damaged in fact |
| --- | --- | --- | --- |
| `departure_cnn` | **0.042** | 0.922 | 92 % |
| `cnn_c12` | 0.046 | 0.924 | 81 % |
| `cnn_s1_size` | 0.047 | 0.914 | 84 % |
| `departure` | 0.051 | 0.914 | 78 % |

`departure_cnn` gives the best-calibrated probability, which agrees with its use for the batch priority.

## What would change the decision

- A threshold for `cnn_c12` of its own. Set on Kyiv west it keeps 10 of 14 with 6 false alarms in 199; it has not been read on the 120 neighbours yet.
- A larger set of dated cases, to choose the priority scorer on claims of the kind a batch holds.
- The centred history with a twelve-month normal, read once on Kyiv west before anyone switches it on.
