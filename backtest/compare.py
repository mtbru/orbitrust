"""
One table that compares the scorers on every back-test file.

Reads out/summary.json (dated cases) and out/unosat-*.json (damaged
against undamaged buildings) and writes out/scorers.md.
The chips of unosat_chips.json are left out; unosat_pooled.py pools
them.

Usage:
    python backtest/compare.py
"""

import sys
import json
from pathlib import Path

from orbitrust import config

OUT = Path(__file__).resolve().parent / "out"
CHIPS = Path(__file__).resolve().parent / "unosat_chips.json"
DETECTED = ["supported", "date_differs"]


def dated(cases, name):
    """Supported cases, brackets and false alarms on the dated cases."""
    rows = [case["scorers"][name] for case in cases if name in case["scorers"]]
    supported = sum(1 for row in rows if row["true_date"]["verdict"] == "supported")
    widths = [
        row["true_date"]["all_track_h"] for row in rows if row["true_date"]["contains_event"]
    ]
    early = sum(1 for row in rows if row["early_date"]["verdict"] in DETECTED)
    alarms = sum(
        count
        for row in rows
        for verdict, count in row["patches_as_claims"].items()
        if verdict in DETECTED
    )
    patches = sum(sum(row["patches_as_claims"].values()) for row in rows)
    return {
        "supported": f"{supported} of {len(rows)}",
        "brackets_h": ", ".join(str(width) for width in widths if width is not None),
        "early_flagged": f"{early} of {len(rows)}",
        "patch_alarms": f"{alarms} of {patches}",
    }


def flagged(rows, label):
    """
    'found of decidable (found of all)' for one label. Decidable means
    the outline reaches config.MIN_FOOTPRINT_M2: below it the verdict
    is inconclusive whatever the scorer sees.
    """
    chosen = [row for row in rows if row["label"] == label]
    decidable = [row for row in chosen if row["area_m2"] >= config.MIN_FOOTPRINT_M2]

    def hits(group):
        return sum(1 for row in group if row["verdict"] in DETECTED)

    return f"{hits(decidable)} of {len(decidable)} ({hits(chosen)} of {len(chosen)})"


def unosat(reports, name):
    parts = []
    for report in reports:
        found = report["scorers"].get(name)
        if found is None:
            continue
        rows = found["rows"]
        parts.append(
            f"{report['name']}: AUC {found['summary']['auc_max_rank_after']}, damaged"
            f" {flagged(rows, 'damaged')}, undamaged {flagged(rows, 'undamaged')}"
        )
    return "; ".join(parts)


def main():
    cases = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
    pooled = [chip["name"] for chip in json.loads(CHIPS.read_text(encoding="utf-8"))]
    reports = [
        json.loads(path.read_text(encoding="utf-8")) for path in sorted(OUT.glob("unosat-*.json"))
    ]
    reports = [report for report in reports if report["name"] not in pooled]
    names = sorted({name for case in cases for name in case["scorers"]})

    lines = [
        "# Scorers compared",
        "",
        "Written by `backtest/compare.py` from `summary.json` and `unosat-*.json`.",
        (
            "Dated cases: verdict with the true date, all-track bracket widths in hours where the"
            " bracket contains the event, verdicts that flag a date 60 days early, and patches"
            " treated as claims that get flagged."
        ),
        (
            "UNOSAT: AUC of the highest rank after the start of fighting (damaged against"
            " undamaged), and buildings flagged (supported or date differs) per label, as"
            f" found of decidable (outline >= {config.MIN_FOOTPRINT_M2} m2, below it every"
            " verdict is inconclusive), then in brackets found of all sizes."
        ),
        "",
        (
            "| scorer | dated: supported | brackets (h) | early date flagged | patches flagged"
            " | UNOSAT |"
        ),
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name in names:
        row = dated(cases, name)
        lines.append(
            f"| `{name}` | {row['supported']} | {row['brackets_h']} | {row['early_flagged']}"
            f" | {row['patch_alarms']} | {unosat(reports, name)} |"
        )
    (OUT / "scorers.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
