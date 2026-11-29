"""
Pool the UNOSAT chips of unosat_chips.json per role and scorer.

A building inside two chips counts once, in the first chip that holds
it.
Per role (dev, test) and scorer: damaged and undamaged buildings, the
AUC of the highest rank after the start of fighting with a bootstrap
interval, and verdict-level detection and false alarms, for all
buildings of at least 1,000 m2 and for those of at least 2,000 m2.

Usage:
    python backtest/unosat_pooled.py [--roles dev]
"""

import sys
import json
import argparse
from pathlib import Path

import numpy as np

from unosat import auc, DETECTED

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
CHIPS = HERE / "unosat_chips.json"
SIZES = [1000, 2000]
DRAWS = 2000
SEED = 7


def pooled_rows(chips):
    """Rows per scorer over all chips, each building once."""
    seen = {}
    rows = {}
    for chip in chips:
        path = OUT / f"unosat-{chip['name']}.json"
        if not path.exists():
            continue
        report = json.loads(path.read_text(encoding="utf-8"))
        for scorer, found in report["scorers"].items():
            for row in found["rows"]:
                owner = seen.setdefault(row["id"], chip["name"])
                if owner == chip["name"]:
                    rows.setdefault(scorer, []).append({**row, "chip": chip["name"]})
    return rows


def interval(positive, negative):
    """A 95 % bootstrap interval of the AUC, resampling buildings."""
    if not positive or not negative:
        return None
    generator = np.random.default_rng(SEED)
    positive = np.asarray(positive, dtype=float)
    negative = np.asarray(negative, dtype=float)
    values = [
        auc(
            generator.choice(positive, len(positive)),
            generator.choice(negative, len(negative)),
        )
        for _ in range(DRAWS)
    ]
    return [
        round(float(np.quantile(values, 0.025)), 3),
        round(float(np.quantile(values, 0.975)), 3),
    ]


def numbers(rows):
    damaged = [row for row in rows if row["label"] == "damaged"]
    clear = [row for row in rows if row["label"] == "undamaged"]
    positive = [row["max_rank_after"] or 0 for row in damaged]
    negative = [row["max_rank_after"] or 0 for row in clear]
    hits = sum(1 for row in damaged if row["verdict"] in DETECTED)
    alarms = sum(1 for row in clear if row["verdict"] in DETECTED)
    return {
        "damaged": len(damaged),
        "undamaged": len(clear),
        "auc": auc(positive, negative),
        "auc_95": interval(positive, negative),
        "detected_damaged": hits,
        "detected_undamaged": alarms,
    }


def table(results, roles):
    lines = [
        "# UNOSAT, pooled over chips",
        "",
        f"Roles: {', '.join(roles)}. Chips from `unosat_chips.json`; each building counts once.",
        (
            "AUC: highest rank after the start of fighting, damaged against undamaged, with a 95 %"
            " bootstrap interval."
        ),
        "Flagged: verdict supported or date differs.",
        "",
        (
            "| scorer | size | damaged | undamaged | AUC | 95 % | damaged flagged | undamaged"
            " flagged |"
        ),
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for scorer, sizes in sorted(results.items()):
        for size, found in sizes.items():
            cells = [
                f"`{scorer}`",
                f">= {size} m2",
                found["damaged"],
                found["undamaged"],
                found["auc"],
                found["auc_95"],
                found["detected_damaged"],
                found["detected_undamaged"],
            ]
            lines.append("| " + " | ".join(str(cell) for cell in cells) + " |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--roles", default="dev")
    args = parser.parse_args(argv)

    roles = args.roles.split(",")
    chips = [
        chip for chip in json.loads(CHIPS.read_text(encoding="utf-8")) if chip["role"] in roles
    ]
    results = {}
    for scorer, rows in pooled_rows(chips).items():
        results[scorer] = {
            str(size): numbers([row for row in rows if row["area_m2"] >= size]) for size in SIZES
        }
    name = "-".join(roles)
    (OUT / f"pooled-unosat-{name}.json").write_text(json.dumps(results, indent=1), "utf-8")
    report = table(results, roles)
    (OUT / f"pooled-unosat-{name}.md").write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
