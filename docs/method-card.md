# Method card

One page on how OrbiTrust dates a change, for anyone who presents it.
Numbers come from `backtest/out/` (scorer `departure`).

## The question

A claimant says a building was destroyed on a certain day.
Between which two radar passes did a lasting change appear at that building, and does that window fit the claimed day?

## The data

Sentinel-1 radar images from the Copernicus Data Space Ecosystem, every pass from 180 days before the claimed date to 45 days after it.
Radar sees through cloud, smoke and darkness, and the satellites pass every few days whether or not anything happened.
For each pass we cut a 3 km square around the building, in 10 m pixels, and average them into 30 m cells.

## What normal looks like

Each satellite track looks at the building from its own angle, so each track gets its own normal.
The normal is built from the passes that end 30 days before the claimed date, so damage a few weeks earlier cannot hide inside it.
For every cell we store the middle value of those passes and how much it usually varies.

## How far a pass departs from normal

On each pass, every cell gets a departure: its difference from the normal, divided by the usual variation, the larger of the two radar polarisations.
A building's score is the mean of its top quarter of cells, so a burnt hall inside a larger plant still counts.

## Compared with 300 neighbours

Rain, snow or a new satellite change the whole image, so a high score alone means little.
We copy the building's shape to 300 places nearby with similar built-up surroundings and score them the same way.
The rank says what share of those places changed less than the building: 0.99 means the building changed more than 297 of 300.

## Pass by pass

- **changed**: rank of at least 0.99.
- **clean**: rank below 0.90.
- **lasting**: a changed pass, confirmed by one of the next two passes at 0.95 or more.
- Where a whole district changes, the patches change too; then the building is compared with its own past instead.

## The window and the verdict

Per track, the window runs from the last clean pass to the first lasting changed pass.

| verdict | meaning |
| --- | --- |
| supported | a lasting change appears in a window that overlaps the claimed day (with two days' tolerance) |
| date differs | a lasting change appears, but in another window, and a person reviews it |
| not detectable | enough passes after the claimed day, and no lasting change |
| inconclusive | too small, too few passes, a change already before, or no confirmation yet |

No verdict rejects a claim.
"Not detectable" says nothing about whether damage occurred.

## Damage probability and changed area

Two numbers per building, beside the verdict, never changing it.

**Damage probability.** How likely UNOSAT would call the building destroyed or severely damaged, given what the radar shows.
It is read from the review level of `departure_cnn` (the mean of the `departure` and `cnn_c12` ranks among the 300 neighbours, at its best lasting pass after the claimed date).
A logistic fit maps the level to a probability, on 933 UNOSAT-labelled buildings of 1,000 m² or more in six areas (Kyiv west, Chernihiv, Borodyanka, Makariv, Trostianets, Okhtyrka; `backtest/calibrate.py`).
The areas have different shares of damage, so the fit's share is replaced by an assumption: a claim is as likely real as not (50 %).
Predicting each area from a fit on the other five, the probability holds: buildings given under 5 % were damaged in 1.8 % of cases, 5–20 % in 7.5 %, 20–50 % in 39 %, over 50 % in 92 % (`backtest/out/calibration.md`).
The range shown covers the fit only, not every place it might be used.
Buildings under 1,000 m² get no probability: they are outside the calibration.
A low value means the radar does not show damage; it does not mean the building is undamaged.

**Changed area.** The share of the building's 30 m radar cells whose departure reaches 3 spreads on that pass and again on one of the next two.
It measures changed backscatter, not how much of the building is destroyed: the burned Epicentr store in Kharkiv shows 28 % changed area at a damage probability of 99 %.

The map can show the departure per 30 m cell (default) or per 10 m pixel (`ORBITRUST_HEAT_M`, `?cell_m=10`); the 10 m view is noisier, as speckle is not averaged, and separated damaged from undamaged worse on Kyiv west (AUC 0.72 against 0.81).

## The record

The result, every pass, every product name and the hash of every raster go into a manifest that we sign with an Ed25519 key.
Each product name leads to a signed trace in Copernicus's Traceability Service.
Change one digit and the check fails; anyone can repeat the computation from the open data.

## What we measured

| case | verdict | window |
| --- | --- | --- |
| Epicentr store, Kharkiv, burned 25 May 2024 | supported | 120 h, 24 to 29 May |
| Flex plant, Mukachevo, partly burned 21 Aug 2025 | supported | 36 h |
| Amstor mall, Kremenchuk, 27 Jun 2022 | supported | 84 h |
| Drama Theatre, Mariupol, 16 Mar 2022 | not detectable | none: 9 cells, a whole city under siege |
| Riviera mall, Fontanka near Odesa, 9 May 2022 | supported | 168 h, 7 to 14 May |
| Retroville mall, Kyiv, partly destroyed 20 Mar 2022 | inconclusive | its own normal period already shows a step |

At Riviera the roof looks the same on Sentinel-2 three days after the strike, while the radar changes on all three tracks.

On UNOSAT's labels of 2022, in 17 squares of 3 km around Kyiv, Chernihiv and Sumy region, 23 of 40 destroyed or severely damaged buildings above 2,000 m² get flagged.
Of 219 undamaged ones, 11 get flagged. That is an upper bound, because some of them may have changed after UNOSAT's image.
The method is for large buildings that were lost, not for single houses or partial damage.

## What it cannot say

Not the cause, not the cost, not the owner, not the exact day.
Below about 2,000 m² the verdict is always "inconclusive, too small".
