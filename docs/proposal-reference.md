# Proposal: the reference step

**Problem.** The engine calls a pass "changed" when the building ranks at or above 0.99 among 300 same-shaped patches of the same pass. In a destroyed town many patches are damaged too, so the building does not stand out: on the Mariupol label cells the same-pass rank finds 45 (3.9 %) of 1,156 labelled damaged buildings at a 1 % placebo false-alarm rate, whatever the scorer.

Options in `src/orbitrust/config.py`, all **off by default**: with the defaults every verdict stays as it is, and a result and its signed manifest serialise byte for byte as before (checked on the six dated cases, by every earlier test and by `tests/test_default_output.py`). New result fields appear only when an option is on.

| option | default | what it does | cost |
| --- | --- | --- | --- |
| `REFERENCE` | `"same_pass"` | `"centred_history"`: per pass, subtract the median patch score from the building and every patch; rank the building among the pooled centred patch scores of the normal passes of its group (a normal pass leaves its own patches out). The area-wide clause is not used; passes of a group without normal passes are not judged and do not count as passes after. | none extra; results name it in `method.reference`, show `passes[].level`, and the certificate shows the level |
| `CENTRED_RANK_CHANGED`, `CENTRED_RANK_CLEAN`, `CENTRED_RANK_LASTING` | `None` (= `RANK_CHANGED` 0.99, `RANK_CLEAN` 0.90, `RANK_LASTING` 0.95) | thresholds for the centred level: they decide the pass states and the confirmation under the centred history. The change-before rule (two consecutive normal passes) and the normal-shift check keep `RANK_CHANGED`. | none |
| `AREA_WIDE` | `"own_history"` | `"guarded"` (same-pass rank only): a pass where more than 30 % of the patches exceed their own normal maximum is no longer "changed" through the building's own history; it is "unclear". If that leaves the claim inconclusive the reasons say `area_wide`; on a decided verdict it is a note (`notes`). Today such a pass turns a chip-wide shift (frost, snow) into "supported". | a claim with such passes and no other change becomes inconclusive instead of not detectable |
| `CONFIRM_MIN_GAP_DAYS` | `0` | only passes at least N days (less one hour for orbit timing) after a changed pass may confirm it, so a one-day disturbance seen by two tracks a day apart is not "lasting". | none extra |
| `PATCH_DRAWS` | `1` | judge the claim on N patch sets (seeds claim seed, +1, +2); `result.stability` says whether the verdicts agree, `notes` say `patch_draw` if not; the verdict stays the first draw's. The sets are not disjoint: on the simulated chip two sets of 300 share 87–100 places (each holds 231–242 distinct ones), so agreement can overstate stability where a chip offers few places. | scoring and judging per claim 0.13 → 0.40–0.47 s (Kharkiv, maps cached; fetching the passes is unchanged and dominates) |

## Measured

Mariupol label cells, scorer `departure`, 28 Nov (`backtest/out/references.md`). "Both seasons" = the threshold that flags at most 1 % of the −365 d placebo **and** at most 1 % of a winter placebo (same outlines, claimed 2021-12-15). Positives found of 1,156, 95 % cell-bootstrap interval; "draw change" = share of found positives whose state changes across three patch draws.

| reference | normal period | threshold rule | threshold | found | winter flagged | draw change |
| --- | --- | --- | --- | --- | --- | --- |
| same-pass rank alone | 180 d | both seasons | 0.9967 | 3.9 % [1.7, 5.9] | 0.85 % | 59 % |
| centred history | 180 d | −365 d only | 0.9956 | 13.8 % [9.0, 19.9] | **3.61 %** | 22 % |
| centred history | 180 d | both seasons | 0.9992 | 4.7 % [2.4, 7.4] | 0.99 % | 33 % |
| same-pass rank alone | 395 d | both seasons | 0.9967 | 4.9 % [2.8, 8.8] | 0.93 % | 56 % |
| centred history | 395 d | −365 d only | 0.9959 | 20.7 % [15.9, 27.2] | 2.34 % | 13 % |
| **centred history** | **395 d** | **both seasons** | **0.9986** | **11.5 % [6.6, 18.3]** | 0.99 % | 24 % |

- A threshold set on one placebo season does not hold in winter: the centred history then flags 3.6 % of winter claims. Held to both seasons it keeps most of its gain only with a normal period of about twelve months (≈ 30 normal passes per orbit group instead of 12–13). For the 395 d rows the patches stay where the 180-day stack puts them; the engine would place them on its own longer stack.
- With the scorer X1 (research scorer, not in the repo) the same rule gives 18.4 % against 3.1 % for the same-pass rank (R11).
- With `logratio` the gain is smaller: twelve-month normal, both seasons, centred history 4.7 % [2.2, 8.3] against 2.5 % [1.0, 3.6] for the same-pass rank (180-day normal: 2.9 % against 2.1 %).
- With today's thresholds 0.99 / 0.95 and no other change (rows "today's 0.99 / 0.95" in `references.md`), the centred history flags 2.6–2.8 % of the −365 d placebo and 5.5–7.1 % of the winter claims (same-pass rank alone: 3.1–4.1 % and 2.9–3.4 %): switching the reference alone raises false alarms.
- Simulator (`tests/test_reference_options.py`): the centred history finds a −3 dB step on the building, finds it when 20 % of the town drops with it (the same-pass rank alone misses it), and ignores a whole-chip shift of −1 or +2 dB, which today's area-wide clause turns into "supported".
- Six dated cases (`backtest/out/options.md`, from `backtest/run.py --options` and `backtest/options.py`, 180-day normal): with `departure` the centred history adds the Mariupol theatre (not detectable → supported) and widens Kremenchuk's bracket from 84 to 204 h; nothing else changes, early-date and patches-as-claims flags stay at 0 and 3 of 120. With `logratio` it loses Kharkiv (winter dips of the building on two normal passes now count as a change before) and Kremenchuk: use it with `departure`.
- Minimum gap of 5 days: no verdict changes, adds one patch-as-claim flag with `departure` (3 → 4 of 120) and drops Fontanka's all-track bracket with `logratio` (the same-track bracket stays). In the simulator it stops a one-day disturbance seen by two tracks 24 h apart from counting as lasting.
- **The recommended set through the decision code** (centred history, `CENTRED_RANK_CHANGED` 0.9986, `CENTRED_RANK_LASTING` 0.993, gap 5, three draws; 180-day normal, since a twelve-month normal needs passes not in the cache): with `departure` 4 of 6 supported as today (Kharkiv, Mukachevo, Kremenchuk, Fontanka), the Mariupol theatre that the centred history alone found is lost to the stricter thresholds, Kremenchuk's bracket widens from 84 to 492 h, patches-as-claims flagged 2 of 120 (today 3), early dates 0. With `logratio` it keeps 2 of 5 (Kharkiv "change before", Mukachevo and Kremenchuk not detectable).
- Guarded area-wide: no verdict changes on the six cases (`logratio` Mariupol gains the note `area_wide`). Patch draws: no verdict changes; with `logratio` Mukachevo and the Mariupol theatre depend on the draw.

## Recommended settings

1. `REFERENCE = "centred_history"` together with `NORMAL_START_DAYS = -395`, `CENTRED_RANK_CHANGED = 0.9986` and `CENTRED_RANK_LASTING = 0.993` (the both-season 1 % threshold above, 1 − 5 × (1 − r) for confirmation; they apply to the centred level's pass states and confirmation only, `RANK_CHANGED` stays 0.99 for the change-before rule and the normal-shift check). With `departure` only: with `logratio` this set loses three of the five dated cases it finds today. Checked on two placebo seasons; no third season was held out, and north-west Kyiv has not been looked at: read it once before deciding.
2. `CONFIRM_MIN_GAP_DAYS = 5`: cheap protection against a transient seen by two tracks within days; the six cases show only the small costs above.
3. `PATCH_DRAWS = 3` for the record: it says when a verdict hangs on the patch draw, at about three times the scoring time.
4. `AREA_WIDE = "guarded"` only if the team stays with the same-pass rank; the centred history does not use the area-wide clause.

Costs: a twelve-month normal fetches about twice the passes per claim (processing units and fetch time double; the 180-day default stays). The engine keeps `NORMAL_START_DAYS = -180` by default.

## Tried and dropped

- **History rank against the patches' past** (the building's score ranked among the normal-period patch scores, no per-pass centring): finds most, but an image-wide shift fools it — in the simulator it flags an unchanged building on a −1 or +2 dB chip shift in 10 of 10 seeds, and at the −365 d 1 % threshold it flags 2.3–6.3 % of the winter claims (R8, R10, 28 Nov).
- **A per-pass correction inside the scorer** (subtract the chip's or the outlines' median offset per pass before scoring): no recall gain (`departure` with the history rank 16.2 → 12.4 / 11.5 % at 1 % placebo) and no protection against uneven shifts (R10).
- **De-duplicated or spread-out patches, 100 or 600 patches, other seeds**: the same-pass rank stays at 2.7–4.3 % (R8).
- **An adaptive switch** between the same-pass rank and the centred history, by the share of changed patches on a pass: no gain over the centred history alone (4.3 / 8.4 % against 4.7 / 10.7 % at both-season 1 %; with the twelve-month normal 10.5 / 16.9 % against 11.5 / 18.4 %; `departure` / X1, R11).

## Sources

Mariupol label cells 00–09 (UNOSAT labels, OSM outlines, cached Sentinel-1 passes; 8,548 claims of which 1,156 positive, 10,271 claims per placebo set). Runs of 28 Nov 2026: `backtest/out/references.md` (this branch, `backtest/cells.py`), research notes R8, R10, R11 (analysis code outside the repository, same claims and patches; the per-claim levels of the same-pass rank and the centred history match this branch's to the last digit). The held-out north-west Kyiv cells were **not** looked at; no third season was held out, so the thresholds are checked on two placebo seasons only.
