"""
Run backtest/unosat.py on every chip in unosat_chips.json.

A chip is skipped when its out/unosat-<name>.json already holds every
scorer asked for, and only the missing scorers run otherwise, so an
interrupted run continues where it stopped.

Usage:
    python backtest/unosat_batch.py [--roles dev,test] [--scorers ...]
        [--names a,b]
"""

import sys
import json
import argparse
from pathlib import Path

import numpy as np

import unosat
from orbitrust import scoring

HERE = Path(__file__).resolve().parent
CHIPS = HERE / "unosat_chips.json"
MIN_AREA = 1000


def done(chip):
    """The scorers already in the chip's report."""
    path = unosat.OUT / f"unosat-{chip['name']}.json"
    if not path.exists():
        return []
    return list(json.loads(path.read_text(encoding="utf-8"))["scorers"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--roles", default="dev")
    parser.add_argument("--scorers", default=",".join(sorted(scoring.SCORERS)))
    parser.add_argument("--names", default="", help="only these chips, in this order")
    args = parser.parse_args(argv)

    roles = args.roles.split(",")
    chips = json.loads(CHIPS.read_text(encoding="utf-8"))
    if args.names:
        by_name = {chip["name"]: chip for chip in chips}
        chips = [by_name[name] for name in args.names.split(",")]
    for chip in chips:
        if chip["role"] not in roles:
            continue
        missing = [name for name in args.scorers.split(",") if name not in done(chip)]
        if not missing:
            print("done before:", chip["name"], file=sys.stderr)
            continue
        lon, lat = chip["centre"]
        unosat.main(
            [
                "--name",
                chip["name"],
                "--centre",
                f"{lon},{lat}",
                "--claimed",
                chip["claimed"],
                "--start",
                chip["start"],
                "--image",
                chip["image"],
                "--min-area",
                str(MIN_AREA),
                "--scorers",
                ",".join(missing),
            ]
        )
    return 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
