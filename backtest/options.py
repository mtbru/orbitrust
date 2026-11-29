"""
The six dated cases with the reference options off and on, side by side.

Each setting is a run of backtest/run.py with --options and --name; this
script reads their out/<name>.json and writes out/options.md: per scorer
and setting the supported count, all-track brackets of the found cases,
early dates and patches-as-claims flagged (supported or date_differs),
verdicts that differ from the first setting, and added reasons or notes.

Usage:
    python backtest/run.py --scorers departure --name opt-off
    python backtest/run.py --scorers departure --name opt-ref \\
        --options REFERENCE=centred_history
    python backtest/options.py --runs "off:opt-off,centred:opt-ref"
"""

import sys
import json
import argparse
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
FLAGGED = ("supported", "date_differs")


def row(label, cases, base, scorer):
    supported, brackets, early, patches, differ, added = 0, [], 0, 0, [], []
    for case in cases:
        found = case["scorers"][scorer]
        true = found["true_date"]
        short = case["key"].split("_")[0]
        supported += true["verdict"] == "supported"
        if true["verdict"] in FLAGGED:
            mark = "" if true["contains_event"] else " (no)"
            brackets.append(f"{short} {true['all_track_h']}{mark}")
        early += found["early_date"]["verdict"] in FLAGGED
        alarms = found["patches_as_claims"]
        patches += sum(n for verdict, n in alarms.items() if verdict in FLAGGED)
        before = base[case["key"]]["scorers"][scorer]["true_date"]
        if true["verdict"] != before["verdict"]:
            differ.append(f"{short}: {before['verdict']} -> {true['verdict']}")
        new = [r for r in true["reasons"] if r not in before["reasons"]]
        new += [f"note {n}" for n in true.get("notes", [])]
        if new:
            added.append(f"{short}: {', '.join(new)}")
    return (
        f"| {label} | {supported} | {'; '.join(brackets)} | {early} | {patches}"
        f" | {'; '.join(differ) or '-'} | {'; '.join(added) or '-'} |"
    )


def table(runs, scorers):
    loaded = [
        [label, json.loads((OUT / f"{name}.json").read_text(encoding="utf-8"))]
        for label, name in runs
    ]
    base = {case["key"]: case for case in loaded[0][1]}
    lines = [
        "# Six dated cases, options off and on",
        "",
        "Written by `backtest/options.py` from runs of `backtest/run.py --options`. Flagged ="
        " supported or date_differs; brackets in hours, '(no)' when the event lies outside;"
        f" verdicts and reasons are compared with the first setting ({runs[0][0]}).",
        "",
    ]
    for scorer in scorers:
        lines += [
            f"## `{scorer}`",
            "",
            "| setting | supported (of 6) | all-track brackets h | early date flagged"
            " | patches as claims flagged (of 120) | verdicts differing | reasons / notes added |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        lines += [row(label, cases, base, scorer) for label, cases in loaded]
        lines.append("")
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--runs", required=True, help="label:name,... (first = reference)")
    parser.add_argument("--scorers", default="departure")
    args = parser.parse_args(argv)
    runs = [item.split(":", 1) for item in args.runs.split(",")]
    lines = table(runs, args.scorers.split(","))
    (OUT / "options.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
