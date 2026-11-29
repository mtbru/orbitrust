"""
Detection numbers on the cached 2 km label cells (orbitrust.data).

Every OSM outline in a cell above --min-area is a claim. A building with
a UNOSAT point of class 1 (destroyed) or 2 (severe) within 10 m is
positive; in Mariupol only points that UNOSAT saw undamaged on 14 Mar
2022 count, so the change lies after the normal period. A building
without any UNOSAT point is negative (unlabelled); one with only other
classes is left out.

Claimed date and periods as backtest/unosat.py sets them for a
labelled area: the claimed date lies inside the known period of
fighting, and "after" runs from the start of that period to the
label's image date. A placebo run shifts all three dates back by one
year (2021), where every building is negative.

Each claim runs through engine.analyse unchanged (300 same-shaped
patches, call_passes, confirm, decide). On top, for evaluation only:

- history rank: the building's score on a pass ranked among the pooled
  normal-period scores of all patches of the same group;
- "found": a pass in the after-window that is changed and confirmed by
  one of the next two passes, under either reference; the size rule
  of decide (2,000 m2) is ignored here, the verdict column keeps it;
- contamination: per pass, the share of patches above their own
  normal maximum.

Mariupol is for tuning, north-west Kyiv is held out.

Reference comparison (--winter, --draws, --normal-start-days): the same
claims also on a winter date set (all dates 119 days earlier, claimed
2021-12-15), per claim the levels of three references on each patch
draw: A the same-pass rank, B the history rank above, E the centred
history of config.REFERENCE = "centred_history" (verdict.call_passes).
A longer normal period keeps the patch placement of the engine's
180-day stack, so only the normal changes. --references-report writes
out/references.md.

Usage:
    python backtest/cells.py --areas mariupol --placebo
    python backtest/cells.py --report mariupol,kyiv_nw
    python backtest/cells.py --areas mariupol --placebo --winter \
        --draws 3 --name ref
    python backtest/cells.py --references-report mariupol-ref
"""

import os
import sys
import json
import argparse
import contextlib
from pathlib import Path
from multiprocessing import Pool
from datetime import date, datetime, timedelta, timezone

import numpy as np
from shapely.geometry import box

import orbitrust.scorers  # noqa: F401  (registers every scorer)
from orbitrust.data import stack as data_stack
from orbitrust import cells, config, engine, evaluation, scoring, verdict

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
RUNS = HERE.parent / "cache" / "cells"
CROP_PX = 198
EDGE_M = 30
CELLS = 10
SIZE_CLASSES = [["<450", 0, 450], ["450-2000", 450, 2000], [">2000", 2000, float("inf")]]
AREAS = {
    "mariupol": {
        "claimed": "2022-04-13",
        "start": "2022-03-14",
        "image": "2022-05-12",
        "clean_before": "2022-03-14",
        "role": "tuning",
    },
    "kyiv_nw": {
        "claimed": "2022-03-10",
        "start": "2022-02-24",
        "image": "2022-03-31",
        "clean_before": None,
        "role": "held out",
    },
}
PLACEBO_DAYS = 365
WINTER_DAYS = 119
DATE_SHIFTS = {"real": 0, "placebo": PLACEBO_DAYS, "winter": WINTER_DAYS}
BASELINE = "departure"
DRAWS = 2000
SEED = 2022
REFERENCES = [
    ["A", "level_a", "same-pass rank among the patches"],
    ["B", "level_b", "history rank, evaluation only"],
]


def data_dir():
    from orbitrust.data import config as data_config

    return data_config.CACHE_DIR


def area_json(name):
    return json.loads((data_dir() / "sites" / name / "area.json").read_text())


def chip_of(name):
    """The cell's grid cut to whole 30 m cells from its north-west."""
    grid = area_json(name)["grid"]
    side = CROP_PX * grid["res"]
    return cells.Chip(
        epsg=grid["epsg"],
        west=grid["xmin"],
        south=grid["ymax"] - side,
        side_m=side,
        pixel_m=grid["res"],
    )


def load_cell(name, claimed, until=None, normal_start_days=None):
    """
    The cell's passes as the engine would fetch them for a claim:
    from the normal's start to the test end (engine.periods), or to
    `until` if given; cropped, valid passes only. normal_start_days
    moves the start (default config.NORMAL_START_DAYS).
    """
    start, normal_end, test_end = engine.periods(claimed)
    if normal_start_days is not None:
        day = datetime.combine(claimed, datetime.min.time(), timezone.utc)
        start = day + timedelta(days=normal_start_days)
    end = until or test_end
    stack = data_stack.load_stack(name, normal_end)
    inside = np.array([start <= moment < end for moment in stack.times])
    vv = stack.vv[:, :CROP_PX, :CROP_PX]
    vh = stack.vh[:, :CROP_PX, :CROP_PX]
    valid = (~np.isnan(vv) & ~np.isnan(vh)).mean(axis=(1, 2))
    keep = np.flatnonzero(inside & (valid >= config.MIN_VALID_SHARE))
    return scoring.PassStack(
        times=[stack.times[i] for i in keep],
        groups=[stack.groups[i] for i in keep],
        normal=[stack.normal[i] for i in keep],
        vv=vv[keep],
        vh=vh[keep],
    )


def labels_of(name, area):
    """osm_id -> [label, image date]; 1 positive, None left out."""
    settings = AREAS[area]
    out = {}
    for point in json.loads((data_dir() / "sites" / name / "labels.json").read_text()):
        osm_id = point["osm_id"]
        if osm_id is None:
            continue
        positive = point["damage"] in (1, 2)
        if positive and settings["clean_before"]:
            positive = point["prev_damage"] == 6 and str(point["prev_date"]).startswith(
                settings["clean_before"]
            )
        image = str(point["date"])[:10]
        found = out.get(osm_id)
        if positive:
            if found is None or found[0] != 1 or image > found[1]:
                out[osm_id] = [1, image]
        elif found is None:
            out[osm_id] = [None, image]
    return out


def assessed_share(chip, aois_path, aoi):
    """Share of the cell inside the UNOSAT assessment area, or None."""
    if not aois_path or not aoi or not Path(aois_path).exists():
        return None
    import geopandas as gpd

    frame = gpd.read_file(aois_path)
    frame = frame[frame["aoi"] == aoi].to_crs(chip.epsg)
    if frame.empty:
        return None
    square = box(*chip.bbox)
    return round(float(frame.union_all().intersection(square).area / square.area), 3)


def history_rank(building, patches, groups, normal, scored):
    """Rank among the pooled normal-period patch scores of the group."""
    out = np.full(len(building), np.nan)
    groups = np.asarray(groups)
    base = np.asarray(normal, dtype=bool) & scored
    for group in np.unique(groups):
        rows = groups == group
        pool = patches[rows & base].ravel()
        pool = np.sort(pool[~np.isnan(pool)])
        if len(pool) == 0:
            continue
        for row in np.flatnonzero(rows & scored):
            out[row] = np.searchsorted(pool, building[row], side="left") / len(pool)
    return out


def levels(rank, area_wide, above_all, order):
    """
    Persistence-aware level per pass: the pass's level, capped by the
    best of the next two passes; a pass that is area-wide and above
    the building's own normal maximum counts as level 1.
    """
    level = np.where(area_wide & above_all, 1.0, rank)
    out = np.full(len(rank), np.nan)
    for position, row in enumerate(order):
        following = order[position + 1 : position + 1 + config.LASTING_WITHIN_PASSES]
        if not len(following):
            continue
        out[row] = min(level[row], np.nanmax(level[following]))
    return out


@contextlib.contextmanager
def reference(name):
    """config.REFERENCE set to name for the duration."""
    before = config.REFERENCE
    config.REFERENCE = name
    try:
        yield
    finally:
        config.REFERENCE = before


def pool_tie(values, patches, groups, base):
    """Tie-break of values against the group's pooled normal patches."""
    out = np.zeros(len(values))
    for group in np.unique(groups):
        rows = groups == group
        pool = patches[rows & base].ravel()
        pool = pool[~np.isnan(pool)]
        if len(pool):
            centre, spread = evaluation.robust_centre(pool)
            out[rows] = evaluation.tie_break(values[rows], centre, spread)
    return out


def reference_levels(stack, tracks, test, building, patches, after):
    """
    Matched levels of references A, B and E for one patch draw.

    A and E come from verdict.call_passes (REFERENCE "same_pass" and
    "centred_history"); each pass level gets a tie-break below 1e-6
    by the robust excess over its reference, so a placebo rate can be
    met between rank steps.
    """
    groups = np.asarray(stack.groups)
    normal = np.asarray(stack.normal, dtype=bool)
    evidence = verdict.Evidence(
        times=stack.times,
        tracks=tracks,
        groups=stack.groups,
        normal=stack.normal,
        test=test,
        building=building,
        patches=patches,
    )
    with reference("same_pass"):
        same = verdict.call_passes(evidence)
    with reference("centred_history"):
        centred = verdict.call_passes(evidence)
    scored = same.scored
    base = normal & scored
    order = sorted(np.flatnonzero(scored), key=lambda i: stack.times[i])

    centre, spread = evaluation.robust_centre(patches, axis=1)
    level_a = same.rank + evaluation.tie_break(building, centre, spread)
    level_b = history_rank(building, patches, groups, normal, scored)
    level_b = level_b + pool_tie(building, patches, groups, base)
    median = centre[:, None]
    level_e = centred.level + pool_tie(building - centre, patches - median, groups, base)
    return {
        key: evaluation.matched_level(level, after, order)
        for key, level in [["A", level_a], ["B", level_b], ["E", level_e]]
    }


def evaluate_claim(
    stack,
    tracks,
    test,
    chip,
    geometry,
    area_m2,
    claimed,
    window,
    scorer,
    built_up=None,
    draws=0,
):
    footprint = geometry
    mask = cells.footprint_mask(footprint, chip)
    if not mask.any():
        return None
    seed = cells.seed_for(footprint, claimed)
    analysis = engine.analyse(
        stack, tracks, test, mask, seed, scorer, claimed, area_m2, built_up=built_up, draws=1
    )
    calls = analysis.decision.calls
    scored = calls.scored & ~np.isnan(calls.rank)
    times = stack.times
    after = np.array([scored[i] and window[0] <= t <= window[1] for i, t in enumerate(times)])
    hist = history_rank(analysis.building, analysis.patches, stack.groups, stack.normal, scored)

    order = np.array(sorted(np.flatnonzero(scored), key=lambda i: times[i]))
    state_b = []
    for row in range(len(times)):
        if not scored[row]:
            state_b.append("thin")
        elif hist[row] >= config.RANK_CHANGED or (calls.area_wide[row] and calls.above_all[row]):
            state_b.append("changed")
        else:
            state_b.append("clean")
    lasting_b, _ = verdict.confirm(times, state_b, hist, calls.area_wide, calls.above_all, scored)

    level_a = levels(calls.rank, calls.area_wide, calls.above_all, order)
    level_b = levels(hist, calls.area_wide, calls.above_all, order)
    found_a = bool(
        any(
            after[i] and calls.state[i] == "changed" and calls.lasting[i]
            for i in range(len(times))
        )
    )
    found_b = bool(
        any(after[i] and state_b[i] == "changed" and lasting_b[i] for i in range(len(times)))
    )
    own_only = bool(
        any(
            after[i] and calls.above_all[i] and calls.rank[i] < config.RANK_CHANGED
            for i in range(len(times))
        )
    )

    patch_max = verdict.leave_one_out_max(
        analysis.patches, np.flatnonzero(np.asarray(stack.normal) & scored)
    )
    valid = ~np.isnan(analysis.patches)
    above_share = ((analysis.patches > patch_max) & valid).sum(axis=1) / np.maximum(
        valid.sum(axis=1), 1
    )

    def peak(values):
        chosen = values[after]
        chosen = chosen[~np.isnan(chosen)]
        return round(float(chosen.max()), 4) if len(chosen) else None

    by_reference = {}
    if draws:
        in_window = np.array([window[0] <= t <= window[1] for t in times])
        seeds = engine.draw_seeds(seed, draws)
        for k, draw_seed in enumerate(seeds):
            if k == 0:
                building, patches = analysis.building, analysis.patches
            else:
                masks = engine.place_patches(mask, built_up, draw_seed)
                masks = np.concatenate([mask[None], masks])
                scores = scorer.score(stack, cells.cells_to_pixels(masks))
                building, patches = scores[:, 0], scores[:, 1:]
            found = reference_levels(stack, tracks, test, building, patches, in_window)
            for key, value in found.items():
                by_reference.setdefault(key, []).append(None if np.isnan(value) else value)

    return {
        "levels": by_reference,
        "max_score_after": peak(analysis.building),
        "max_rank_after": peak(calls.rank),
        "history_rank_after": peak(hist),
        "level_a": peak(level_a),
        "level_b": peak(level_b),
        "found_a": found_a,
        "found_b": found_b,
        "own_only": own_only,
        "verdict": analysis.decision.verdict,
        "above_share": above_share,
        "patches": len(analysis.patch_masks),
    }


def run_cell(job):
    """All claims of one cell, for every scorer."""
    area, index, dates, scorer_names, min_area, aois, normal_start_days, draws = job
    placebo = dates != "real"
    np.seterr(all="ignore")
    name = f"{area}_cell{index:02d}"
    settings = AREAS[area]
    shift = timedelta(days=DATE_SHIFTS[dates])
    claimed = date.fromisoformat(settings["claimed"]) - shift
    start = datetime.fromisoformat(settings["start"]).replace(tzinfo=timezone.utc) - shift
    normal_end = engine.periods(claimed)[1]
    stack = load_cell(name, claimed, normal_start_days=normal_start_days)
    built_up = engine.built_up_map(load_cell(name, claimed))
    chip = chip_of(name)
    tracks = [int(group.split("-")[1]) for group in stack.groups]
    test = [moment >= normal_end for moment in stack.times]
    labels = {} if placebo else labels_of(name, area)
    inner = box(*chip.bbox).buffer(-EDGE_M)

    features = json.loads((data_dir() / "sites" / name / "buildings.geojson").read_text())
    rows = []
    above = {}
    scorers = {n: scoring.scorer(n) for n in scorer_names}
    for feature in features["features"]:
        props = feature["properties"]
        if props["area_m2"] < min_area:
            continue
        geometry = feature["geometry"]
        if not cells.project(geometry, chip).within(inner):
            continue
        label, image = labels.get(props["osm_id"], [0, settings["image"]])
        if label is None:
            continue
        image_day = date.fromisoformat(image) - shift
        window = [start, datetime.combine(image_day, datetime.max.time(), timezone.utc)]
        row = {
            "area": area,
            "cell": name,
            "building_id": props["osm_id"],
            "area_m2": props["area_m2"],
            "label": label,
            "claimed_date": claimed.isoformat(),
        }
        for scorer_name, scorer in scorers.items():
            found = evaluate_claim(
                stack,
                tracks,
                test,
                chip,
                geometry,
                props["area_m2"],
                claimed,
                window,
                scorer,
                built_up,
                draws,
            )
            if found is None:
                break
            above.setdefault(scorer_name, []).append(found.pop("above_share"))
            row[scorer_name] = found
        else:
            rows.append(row)

    contamination = {}
    for scorer_name, shares in above.items():
        median = np.nanmedian(np.array(shares), axis=0)
        contamination[scorer_name] = [
            {
                "time": stack.times[i].isoformat(),
                "group": stack.groups[i],
                "share": round(float(median[i]), 4),
            }
            for i in range(len(stack.times))
            if test[i]
        ]
    return {
        "area": area,
        "cell": name,
        "placebo": dates == "placebo",
        "dates": dates,
        "normal_start_days": normal_start_days or config.NORMAL_START_DAYS,
        "normal_passes": int(np.sum(stack.normal)),
        "claimed": claimed.isoformat(),
        "passes": len(stack.times),
        "assessed_share": (
            None if placebo else assessed_share(chip, aois, area_json(name)["meta"].get("aoi"))
        ),
        "rows": rows,
        "contamination": contamination,
    }


def auc(positive, negative):
    """As backtest/unosat.py: P(positive > negative), ties half."""
    positive = np.asarray(positive, dtype=float)
    negative = np.asarray(negative, dtype=float)
    if len(positive) == 0 or len(negative) == 0:
        return None
    greater = (positive[:, None] > negative[None, :]).mean()
    ties = (positive[:, None] == negative[None, :]).mean()
    return round(float(greater + ties / 2), 4)


def size_class(area_m2):
    for name, low, high in SIZE_CLASSES:
        if low <= area_m2 < high:
            return name
    return SIZE_CLASSES[-1][0]


def share(rows, key):
    return sum(1 for row in rows if row[key])


def area_tables(results, placebo_results, scorer_names):
    """Markdown lines: as-is counts per scorer and size, A and B."""
    rows = [row for result in results for row in result["rows"]]
    placebo = [row for result in placebo_results for row in result["rows"]]
    lines = []
    for name in scorer_names:
        lines += [
            f"### `{name}`: as-is counts (changed and confirmed)",
            "",
            (
                "| size m2 | positives | unlabelled | AUC max rank after | A: found pos"
                " | A: flagged unl. | A: placebo flagged | B: found pos | B: flagged unl."
                " | B: placebo flagged |"
            ),
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for size in [c[0] for c in SIZE_CLASSES] + ["all"]:
            chosen = [row for row in rows if size == "all" or size_class(row["area_m2"]) == size]
            pos = [row[name] for row in chosen if row["label"] == 1]
            neg = [row[name] for row in chosen if row["label"] == 0]
            plc = [
                row[name] for row in placebo if size == "all" or size_class(row["area_m2"]) == size
            ]
            value = auc(
                [row["max_rank_after"] or 0 for row in pos],
                [row["max_rank_after"] or 0 for row in neg],
            )

            def placebo_count(key, plc=plc):
                if not plc:
                    return "-"
                return f"{share(plc, key)} of {len(plc)} ({share(plc, key) / len(plc):.1%})"

            lines.append(
                f"| {size} | {len(pos)} | {len(neg)} | {value} | {share(pos, 'found_a')}"
                f" | {share(neg, 'found_a')} | {placebo_count('found_a')}"
                f" | {share(pos, 'found_b')} | {share(neg, 'found_b')}"
                f" | {placebo_count('found_b')} |"
            )
        lines.append("")
    return lines


def level_of(found, key):
    value = found[key]
    return np.nan if value is None else float(value)


def matched_rates(placebo_results, scorer_names):
    """1 %, and the baseline's as-is (rule A) placebo flag rate."""
    rates = [["1 %", 0.01]]
    placebo = [row for result in placebo_results for row in result["rows"]]
    if BASELINE in scorer_names and placebo:
        rate = float(np.mean([row[BASELINE]["found_a"] for row in placebo]))
        rates.append([f"`{BASELINE}` as is ({rate:.1%})", rate])
    return rates


def estimate(point, interval, i, signed=False):
    """'0.093 [0.051, 0.140]': point estimate and interval."""
    low, high = interval[i]
    sign = "+" if signed else ""
    return f"{point[i]:{sign}.3f} [{low:{sign}.3f}, {high:{sign}.3f}]"


def matched_tables(results, placebo_results, scorer_names, draws=DRAWS, seed=SEED):
    """
    Markdown lines: per reference and placebo rate, each scorer's
    threshold on its level, recall by size class with a 95 % cluster
    bootstrap interval over cells, and the paired difference to the
    baseline scorer.
    """
    positives = [row for result in results for row in result["rows"] if row["label"] == 1]
    placebo = [row for result in placebo_results for row in result["rows"]]
    if not positives or not placebo:
        return ["No placebo run or no positives: no matched table.", ""]
    names = sorted({row["cell"] for row in positives + placebo})
    index = {name: i for i, name in enumerate(names)}
    pos_cell = np.array([index[row["cell"]] for row in positives])
    plc_cell = np.array([index[row["cell"]] for row in placebo])
    sizes = [c[0] for c in SIZE_CLASSES] + ["all"]
    in_size = [
        np.array([size == "all" or size_class(row["area_m2"]) == size for row in positives])
        for size in sizes
    ]
    baseline = BASELINE if BASELINE in scorer_names else None
    others = [name for name in scorer_names if name != baseline]
    lines = []
    for label, key, meaning in REFERENCES:
        pos = {n: np.array([level_of(row[n], key) for row in positives]) for n in scorer_names}
        plc = {n: np.array([level_of(row[n], key) for row in placebo]) for n in scorer_names}
        for rate_label, rate in matched_rates(placebo_results, scorer_names):

            def statistic(weights, pos=pos, plc=plc, rate=rate):
                pos_w = weights[pos_cell]
                plc_w = weights[plc_cell]
                out, recall_all = [], {}
                for name in scorer_names:
                    threshold = evaluation.threshold_at_rate(plc[name], rate, plc_w)
                    out += [threshold, evaluation.share_at(plc[name], threshold, plc_w)]
                    for size, chosen in zip(sizes, in_size, strict=True):
                        value = evaluation.share_at(pos[name][chosen], threshold, pos_w[chosen])
                        out.append(value)
                        if size == "all":
                            recall_all[name] = value
                if baseline:
                    out += [recall_all[n] - recall_all[baseline] for n in others]
                return out

            point, samples = evaluation.bootstrap(statistic, len(names), draws, seed)
            interval = evaluation.percentile_interval(samples)
            width = 2 + len(sizes)

            counts = [int(chosen.sum()) for chosen in in_size]
            header = " | ".join(f"recall {s} (n={n})" for s, n in zip(sizes, counts, strict=True))
            diff = f" | all: minus `{baseline}`" if baseline else ""
            lines += [
                f"#### Reference {label} ({meaning}), placebo rate {rate_label}",
                "",
                f"| scorer | threshold | placebo flagged | {header}{diff} |",
                "| --- " * (3 + len(sizes) + (1 if baseline else 0)) + "|",
            ]
            for j, name in enumerate(scorer_names):
                base = j * width
                threshold = point[base]
                shown = "above every level" if np.isinf(threshold) else f"{threshold:.4f}"
                recalls = " | ".join(
                    estimate(point, interval, base + 2 + k) for k in range(len(sizes))
                )
                extra = ""
                if baseline:
                    extra = (
                        " | -"
                        if name == baseline
                        else " | "
                        + estimate(
                            point, interval, len(scorer_names) * width + others.index(name), True
                        )
                    )
                lines.append(f"| `{name}` | {shown} | {point[base + 1]:.2%} | {recalls}{extra} |")
            lines.append("")
    return lines


def contamination_lines(results, placebo, scorer_names):
    """Patches above their own normal maximum, test and placebo."""
    lines = [
        "| scorer | dates | passes (cell x pass) | median share | p90 share | 1-30 % | above 30 %"
        " | positives own-history only |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    rows = [row for result in results for row in result["rows"]]
    for name in scorer_names:
        for label, chosen in [["test", results], ["placebo", placebo]]:
            shares = np.array(
                [c["share"] for result in chosen for c in result["contamination"].get(name, [])]
            )
            if len(shares) == 0:
                continue
            pos = [row[name] for row in rows if row["label"] == 1]
            own = f"{share(pos, 'own_only')} of {len(pos)}" if label == "test" else "-"
            lines.append(
                f"| `{name}` | {label} | {len(shares)} | {np.median(shares):.3f} |"
                f" {np.percentile(shares, 90):.3f}"
                f" | {int(((shares >= 0.01) & (shares <= 0.30)).sum())}"
                f" | {int((shares > 0.30).sum())} | {own} |"
            )
    return lines


def write_csv(results, scorer_name, path):
    columns = [
        "area",
        "cell",
        "building_id",
        "area_m2",
        "label",
        "claimed_date",
        "max_score_after",
        "max_rank_after",
        "history_rank_after",
        "verdict",
    ]
    lines = [",".join(columns)]
    for result in results:
        for row in result["rows"]:
            found = row[scorer_name]
            values = [
                row["area"],
                row["cell"],
                row["building_id"],
                row["area_m2"],
                row["label"],
                row["claimed_date"],
                found["max_score_after"],
                found["max_rank_after"],
                found["history_rank_after"],
                found["verdict"],
            ]
            lines.append(",".join("" if value is None else str(value) for value in values))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def dates_of(result):
    """real, placebo or winter (older runs: from the placebo flag)."""
    return result.get("dates", "placebo" if result["placebo"] else "real")


def rows_of(results):
    return [row for result in results for row in result["rows"]]


def report(tags, scorer_names, csv_dir=None):
    """Tabulate saved runs; each shows the given scorers it holds."""
    lines = [
        "# Detection on the label cells",
        "",
        "Written by `backtest/cells.py --report` from the runs in `cache/cells/*.json`.",
        (
            "A = same-pass rank among the 300 patches (verdict.call_passes as it is);"
            " B = history rank among the pooled normal-period patch scores of the group, with"
            " the same own-history clause and confirmation. Found = a pass in the after-window"
            " changed and confirmed by one of the next two passes (size rule ignored)."
        ),
        (
            "Matched tables: every scorer is set to the same flag rate on the placebo claims"
            " (the same outlines and dates one year earlier), by a threshold on its level: the"
            " best after-window pass level, each pass capped by the better of the next two (a"
            " continuous stand-in for changed and confirmed). Recall is the share of positives"
            " at or above that threshold; one threshold for all sizes. Rates: 1 %, and"
            f" `{BASELINE}`'s as-is placebo rate (held fixed in the bootstrap)."
        ),
        (
            f"Intervals: 95 % percentile, cluster bootstrap over cells ({DRAWS} draws, seed"
            f" {SEED}): the cells are resampled with replacement, positives and placebo claims"
            " of a drawn cell go in together, and the threshold is re-estimated in every draw."
            f" The last column is the paired difference to `{BASELINE}` in the same draw; an"
            " interval that contains 0 does not separate the two scorers."
        ),
        (
            "Unlabelled means UNOSAT has no point there, not that the building is undamaged: in a"
            " war zone part of the unlabelled flags can be real damage (see the assessed share)."
            " Mariupol is the tuning area; north-west Kyiv is held out: choose settings on"
            " Mariupol only."
        ),
        (
            "Contamination has a chance level without any change (a pass beats the maximum of n"
            " normal passes about 1/(n+1) of the time), so compare test with placebo dates; the"
            " direct count of changed patches is `backtest/patch_change.py`."
        ),
        "",
    ]
    every = []
    for tag in tags:
        results = json.loads((RUNS / f"{tag}.json").read_text(encoding="utf-8"))
        real = [r for r in results if dates_of(r) == "real"]
        placebo = [r for r in results if dates_of(r) == "placebo"]
        area = real[0]["area"]
        shares = [r["assessed_share"] for r in real if r["assessed_share"] is not None]
        lines += [
            f"## {area} ({AREAS[area]['role']}), run `{tag}`",
            "",
            (
                f"{len(real)} cells, claimed {real[0]['claimed']}, after-window from"
                f" {AREAS[area]['start']} to the label's image date; UNOSAT assessed share of the"
                " cells: " + (", ".join(f"{s:.2f}" for s in shares) if shares else "unknown") + "."
            ),
            "",
        ]
        names = [name for name in scorer_names if all(name in row for row in rows_of(real))]
        lines += ["### Placebo-matched recall", ""]
        lines += matched_tables(real, placebo, names)
        lines += area_tables(real, placebo, names)
        lines += ["#### Contamination (share of patches above their own normal maximum)", ""]
        lines += contamination_lines(real, placebo, names)
        lines.append("")
        every += real
    if csv_dir:
        for name in scorer_names:
            if all(name in row for row in rows_of(every)):
                write_csv(every, name, Path(csv_dir) / f"radar_{name}.csv")
    (OUT / "cells.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


REFERENCE_ROWS = [
    ["A", "same-pass rank alone"],
    ["B", "history rank (evaluation only)"],
    ["E", "centred history (REFERENCE option)"],
]


def reference_arrays(results, name, key):
    """Per claim: cell, label and the levels per draw."""
    rows = [row for result in results for row in result["rows"] if name in row]
    levels = np.array(
        [[np.nan if v is None else v for v in row[name]["levels"][key]] for row in rows],
        dtype=float,
    ).reshape(len(rows), -1 if rows else 1)
    return {
        "cell": [row["cell"] for row in rows],
        "label": np.array([row["label"] for row in rows]),
        "levels": levels,
    }


def found_share_changing(levels, threshold):
    """Of claims found under any draw, the share not found under all."""
    if levels.shape[1] < 2 or np.isinf(threshold):
        return np.nan
    hit = np.where(np.isnan(levels), False, levels >= threshold)
    anyone = hit.any(axis=1)
    if not anyone.any():
        return np.nan
    return float((anyone & ~hit.all(axis=1)).sum() / anyone.sum())


# The verdict's own rule: changed at RANK_CHANGED and confirmed at
# 1 - 5 (1 - RANK_CHANGED) = RANK_LASTING; less the tie-break so that a
# level of exactly 0.99 counts.
TODAY = config.RANK_CHANGED - evaluation.TIE_EPS


def share_or_dash(values, threshold):
    return "-" if len(values) == 0 else f"{evaluation.share_at(values, threshold):.2%}"


def reference_table(results, name, rate=0.01, draws=DRAWS, seed=SEED):
    """Table rows for one run and scorer: references by rule."""
    real = [r for r in results if dates_of(r) == "real"]
    sets = {
        "placebo": [r for r in results if dates_of(r) == "placebo"],
        "winter": [r for r in results if dates_of(r) == "winter"],
    }
    lines = []
    for key, meaning in REFERENCE_ROWS:
        pos = reference_arrays(real, name, key)
        keep = pos["label"] == 1
        pos_levels = pos["levels"][keep]
        pos_cells = [c for c, k in zip(pos["cell"], keep, strict=True) if k]
        plc = reference_arrays(sets["placebo"], name, key)
        win = reference_arrays(sets["winter"], name, key)
        names = sorted(set(pos_cells) | set(plc["cell"]) | set(win["cell"]))
        index = {cell: i for i, cell in enumerate(names)}
        pos_i = np.array([index[c] for c in pos_cells], dtype=int)
        plc_i = np.array([index[c] for c in plc["cell"]], dtype=int)
        win_i = np.array([index[c] for c in win["cell"]], dtype=int)
        first = [pos_levels[:, 0], plc["levels"][:, 0], win["levels"][:, 0]]
        winter = len(first[2]) > 0

        def statistic(weights, first=first, pos_i=pos_i, plc_i=plc_i, win_i=win_i):
            p, q, w = first
            pw, qw, ww = weights[pos_i], weights[plc_i], weights[win_i]
            single = evaluation.threshold_at_rate(q, rate, qw)
            both = max(single, evaluation.threshold_at_rate(w, rate, ww)) if len(w) else np.nan
            return [
                evaluation.share_at(p, single, pw),
                evaluation.share_at(p, both, pw),
                evaluation.share_at(p, TODAY, pw),
            ]

        point, samples = evaluation.bootstrap(statistic, len(names), draws, seed)
        interval = evaluation.percentile_interval(samples)
        single = evaluation.threshold_at_rate(first[1], rate)
        rules = [["-365 d only", single, 0]]
        if winter:
            both = max(single, evaluation.threshold_at_rate(first[2], rate))
            rules.append(["both seasons", both, 1])
        rules.append(["today's 0.99 / 0.95", TODAY, 2])
        for label, threshold, column in rules:
            found = int(np.sum(np.where(np.isnan(first[0]), False, first[0] >= threshold)))
            shown = "above every level" if np.isinf(threshold) else f"{threshold:.6f}"
            if column == 2:
                shown = f"{config.RANK_CHANGED:.2f}"
            low, high = interval[column]
            lines.append(
                f"| `{name}` | {key}: {meaning} | {label} | {shown}"
                f" | {found} of {len(first[0])} = {point[column]:.1%} [{low:.1%}, {high:.1%}]"
                f" | {share_or_dash(first[1], threshold)}"
                f" | {share_or_dash(first[2], threshold)}"
                f" | {found_share_changing(pos_levels, threshold):.0%} |"
            )
    return lines


def references_report(tags, scorer_names):
    """out/references.md: references A, B, E on both placebo sets."""
    lines = [
        "# References on the label cells",
        "",
        "Written by `backtest/cells.py --references-report` from `cache/cells/<tag>.json`.",
        (
            "Rows: A = same-pass rank alone among the 300 patches (verdict.call_passes,"
            " without today's area-wide clause),"
            " B = history rank among the pooled normal-period patch scores of the group"
            ' (evaluation only), E = centred history (config.REFERENCE = "centred_history",'
            " computed by verdict.call_passes). No area-wide clause in any row."
        ),
        (
            "Level per claim: the best after-window pass, min(level, 1 - (1 - c) / 5) with c"
            " the better of the next two scored passes, so threshold 0.99 means the verdict's"
            " 0.99 / 0.95; each pass level carries a tie-break below 1e-6 (robust excess over"
            " its reference). Date sets: real (claimed 2022-04-13), placebo (all dates -365 d)"
            f" and winter (all dates -{WINTER_DAYS} d, claimed 2021-12-15), the same outlines;"
            " every placebo and winter flag is a false alarm."
        ),
        (
            "Thresholds: '-365 d only' = lowest level flagging at most 1 % of the -365 d"
            " placebo claims; 'both seasons' = the larger of that and the same on the winter"
            " claims (left out for a run without the winter set); 'today's 0.99 / 0.95' = the"
            " verdict's thresholds as they are. Printed thresholds carry the tie-break (below"
            " 1e-6), so set as RANK_CHANGED they act a hair lower. Recall interval: 95 %,"
            " cluster bootstrap over cells"
            f" ({DRAWS} draws, seed {SEED}), the same cells drawn for all three date sets,"
            " thresholds re-estimated per draw. Draw change: of the positives found under any"
            " of the patch draws (seeds: claim seed, +1, +2) at the row's threshold, the share"
            " not found under all of them."
        ),
        (
            "Unlabelled is not undamaged; Mariupol is the tuning area, north-west Kyiv is held"
            " out and not shown here."
        ),
        "",
    ]
    for tag in tags:
        results = json.loads((RUNS / f"{tag}.json").read_text(encoding="utf-8"))
        real = [r for r in results if dates_of(r) == "real"]
        if not real:
            continue
        normal = sorted({r["normal_passes"] for r in results if "normal_passes" in r})
        lines += [
            (
                f"## {real[0]['area']}, run `{tag}`: normal period from"
                f" {real[0].get('normal_start_days')} d to {config.NORMAL_END_DAYS} d"
            ),
            "",
            (
                f"{len(real)} cells; normal passes per cell and date set {normal[0]}"
                f"-{normal[-1]}; patch placement from the {config.NORMAL_START_DAYS} d stack."
                if normal
                else ""
            ),
            "",
            (
                "| scorer | reference | threshold rule | threshold | positives found"
                " | -365 d placebo flagged | winter flagged | draw change |"
            ),
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for name in scorer_names:
            if all(name in row for row in rows_of(real)):
                lines += reference_table(results, name)
        lines.append("")
    options = OUT / "options.md"
    if options.exists():
        body = options.read_text(encoding="utf-8").splitlines()[1:]
        lines += ["## Six dated cases, options off and on", ""]
        lines += [
            line.replace("## ", "### ", 1) if line.startswith("## ") else line for line in body
        ]
    (OUT / "references.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


def run(areas, scorer_names, min_area, workers, date_sets, aois, normal_start_days=None, draws=0):
    jobs = [
        [area, index, dates, scorer_names, min_area, aois, normal_start_days, draws]
        for area in areas
        for dates in date_sets
        for index in range(CELLS)
    ]
    with Pool(workers) as pool:
        results = pool.map(run_cell, jobs, chunksize=1)
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--areas", default="mariupol")
    parser.add_argument("--scorers", default=",".join(scoring.SCORERS))
    parser.add_argument("--min-area", type=float, default=100)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    parser.add_argument("--placebo", action="store_true", help="also run 2021 placebo dates")
    parser.add_argument("--winter", action="store_true", help="also run the winter date set")
    parser.add_argument(
        "--normal-start-days", type=int, default=None, help="normal start (default config)"
    )
    parser.add_argument("--draws", type=int, default=0, help="patch draws for the references")
    parser.add_argument("--references-report", default="", help="tags for out/references.md")
    parser.add_argument("--aois", default="", help="unosat_aois.geojson for the assessed share")
    parser.add_argument("--name", default="")
    parser.add_argument("--report", default="", help="tags of saved runs to tabulate")
    parser.add_argument("--csv-dir", default="", help="also write radar_<scorer>.csv")
    args = parser.parse_args(argv)

    scorer_names = args.scorers.split(",")
    if args.report:
        report(args.report.split(","), scorer_names, args.csv_dir or None)
        return 0
    if args.references_report:
        references_report(args.references_report.split(","), scorer_names)
        return 0
    if not os.environ.get("ORBITRUST_DATA_CACHE"):
        print(
            "cells.py: set ORBITRUST_DATA_CACHE to the label-cell cache"
            " (backtest/README.md, section 'Cell test')",
            file=sys.stderr,
        )
        return 2
    for area in args.areas.split(","):
        date_sets = ["real"] + ["placebo"] * args.placebo + ["winter"] * args.winter
        results = run(
            [area],
            scorer_names,
            args.min_area,
            args.workers,
            date_sets,
            args.aois,
            args.normal_start_days,
            args.draws,
        )
        RUNS.mkdir(parents=True, exist_ok=True)
        tag = f"{area}{'-' + args.name if args.name else ''}"
        (RUNS / f"{tag}.json").write_text(json.dumps(results), encoding="utf-8")
        print(tag, sum(len(r["rows"]) for r in results), "claims", file=sys.stderr)
    return 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
