"""
Fit the damage probability on UNOSAT labels of six areas.

Per model, the level of backtest/operating.py (reference A: the best
persistence-aware rank among the patches after the start of fighting)
of every building of MIN_AREA m² or more on all chips of
backtest/unosat_chips.json, each building once: a logistic regression
on orbitrust.calibration.feature, and BOOTSTRAP refits with damaged
and undamaged buildings resampled apart, so the share of damaged
buildings stays fixed. The fits go to
src/orbitrust/assets/calibration.json.

A fit on Kyiv west alone was overconfident on the sparse test areas
(dense damage makes a middling rank more telling), so the fit uses
all six areas and is read by leaving one area out at a time: each
area is predicted by a fit on the other five, at its own share of
damaged buildings. Brier score against a flat guess, AUC and
reliability in BINS go to backtest/out/calibration.md. The saved
levels cover the start of fighting to the UNOSAT image; the engine's
level covers the claim's test period, about the same span.

Usage:
    python backtest/calibrate.py
"""

import sys
import json
from pathlib import Path
from datetime import date

import numpy as np
from sklearn.metrics import roc_auc_score, brier_score_loss
from sklearn.linear_model import LogisticRegression

from orbitrust import calibration

HERE = Path(__file__).resolve().parent
OUT = HERE / "out" / "calibration.md"
CHIPS = HERE / "unosat_chips.json"
MODELS = ["departure_cnn", "departure", "cnn_c12", "cnn_s1_size"]
MIN_AREA = 1000
REGULARISATION = 10.0
BOOTSTRAP = 1000
BINS = [0.0, 0.05, 0.2, 0.5, 1.0]
SEED = 2022


def buildings():
    """Rows of every chip, each building once, with its area's name."""
    seen = set()
    out = []
    for chip in json.loads(CHIPS.read_text(encoding="utf-8")):
        path = HERE / "out" / f"operating-{chip['name']}.json"
        if not path.exists():
            continue
        for row in json.loads(path.read_text(encoding="utf-8")):
            if row["id"] not in seen:
                seen.add(row["id"])
                out.append(row | {"area": chip["name"].rsplit("-", 1)[0]})
    return out


def labelled(rows, model):
    """Features, labels and areas of buildings of MIN_AREA m² and up."""
    key = f"{model}|A"
    chosen = [row for row in rows if row["area_m2"] >= MIN_AREA and key in row]
    x = calibration.feature([row[key] for row in chosen])
    y = np.array([row["label"] == "damaged" for row in chosen], dtype=int)
    return x, y, np.array([row["area"] for row in chosen])


def left_out(x, y, areas):
    """Each area predicted by a fit on the others, at its own share."""
    p = np.zeros(len(y))
    for area in np.unique(areas):
        inside = areas == area
        intercept, slope = fit_once(x[~inside], y[~inside])
        found = {"intercept": intercept, "slope": slope, "share": y[~inside].mean()}
        p[inside] = predicted(found, x[inside], max(y[inside].mean(), 1e-3))
    return p


def fit_once(x, y):
    found = LogisticRegression(C=REGULARISATION).fit(x[:, None], y)
    return [float(found.intercept_[0]), float(found.coef_[0, 0])]


def fit(x, y, generator):
    damaged = np.flatnonzero(y == 1)
    clear = np.flatnonzero(y == 0)
    refits = []
    for _ in range(BOOTSTRAP):
        rows = np.concatenate(
            [generator.choice(damaged, len(damaged)), generator.choice(clear, len(clear))]
        )
        refits.append([round(value, 5) for value in fit_once(x[rows], y[rows])])
    intercept, slope = fit_once(x, y)
    return {
        "intercept": round(intercept, 5),
        "slope": round(slope, 5),
        "share": round(float(y.mean()), 5),
        "buildings": int(len(y)),
        "damaged": int(y.sum()),
        "bootstrap": refits,
    }


def predicted(found, x, share):
    shift = calibration.logit(share) - calibration.logit(found["share"])
    return calibration.expit(found["intercept"] + found["slope"] * x + shift)


def reliability(p, y):
    lines = []
    for low, high in zip(BINS[:-1], BINS[1:], strict=True):
        inside = (p >= low) & (p < high) if high < 1 else (p >= low)
        if inside.any():
            lines.append(
                f"| {low:.0%} to {high:.0%} | {inside.sum()} | {p[inside].mean():.1%}"
                f" | {y[inside].mean():.1%} |"
            )
    return lines


def main():
    generator = np.random.default_rng(SEED)
    rows = buildings()
    fits = {}
    report = [
        "# Damage probability: fit on six UNOSAT areas, read area by area",
        "",
        (
            f"Buildings of {MIN_AREA} m² or more; logistic regression on logit(level), level ="
            " best persistence-aware rank among the patches after the start of fighting"
            f" (reference A); {BOOTSTRAP} refits for the interval. Read by leaving one area"
            " out: each area predicted by a fit on the other five, at its own share of"
            " damaged buildings."
        ),
        "",
    ]
    for model in MODELS:
        x, y, areas = labelled(rows, model)
        if not len(y):
            continue
        fits[model] = found = fit(x, y, generator)
        p = left_out(x, y, areas)
        flat = brier_score_loss(y, np.full(len(y), y.mean()))
        report += [
            f"## `{model}`",
            "",
            (
                f"Fit on all: intercept {found['intercept']:.3f}, slope {found['slope']:.3f},"
                f" {found['damaged']} damaged of {found['buildings']} buildings in"
                f" {len(np.unique(areas))} areas. One area left out at a time: Brier"
                f" {brier_score_loss(y, p):.4f} against {flat:.4f} for a flat guess,"
                f" AUC {roc_auc_score(y, p):.3f}."
            ),
            "",
            "| predicted | buildings | mean predicted | damaged in fact |",
            "| --- | --- | --- | --- |",
            *reliability(p, y),
            "",
        ]
    data = {
        "id": f"unosat-6-areas-{date.today().isoformat()}",
        "source": "backtest/out/operating-*.json (backtest/calibrate.py)",
        "min_area_m2": MIN_AREA,
        "feature": f"logit(level), level clipped to [{calibration.EDGE:.6f}, 1 - that]",
        "models": fits,
    }
    calibration.PATH.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    text = "\n".join(report) + "\n"
    OUT.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
