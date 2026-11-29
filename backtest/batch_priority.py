"""
A real batch through the service backend, to test the review priority.

Claims: the six dated cases at their true date and 60 days early. The
verdicts must equal backtest/out/learned-ensemble.json ("departure");
the priority should put the true claims first, and the damage
probability should be higher for them. Results are saved
without pictures, traces or a time stamp, signed with a test key.

ORBITRUST_PRIORITY_SCORER picks the review scorer; ORBITRUST_RESULTS
and ORBITRUST_SIGNING_KEY point outside the repository.

Usage:
    python backtest/batch_priority.py
"""

import sys
import json
import time
from pathlib import Path
from datetime import date, timedelta

import numpy as np

import run as backtest_run
from orbitrust import store, record, footprints
from orbitrust.contracts import Claim
from orbitrust.service.backend import EngineBackend

HERE = Path(__file__).resolve().parent
EARLY_DAYS = 60
save = store.save
write = record.write


def quiet_save(result, prepared, analysis, with_optical=True, with_traces=True):
    return save(result, prepared, analysis, with_optical=False, with_traces=False)


def quiet_write(manifest, folder, stamp=True):
    return write(manifest, folder, stamp=False)


def claims():
    out = []
    for case in backtest_run.load_cases(backtest_run.READY):
        if case.get("footprint"):
            footprint = case["footprint"]
        else:
            lon, lat = case["centroid"]
            footprint = footprints.by_id_anywhere(case["osm"], lon, lat)["footprint"]
        claimed = date.fromisoformat(case["event_date"])
        for suffix, day in [["", claimed], ["-early", claimed - timedelta(days=EARLY_DAYS)]]:
            out.append(
                Claim(
                    claim_id=f"e2e-{case['key']}{suffix}",
                    label=case["name"],
                    footprint=footprint,
                    claimed_date=day,
                )
            )
    return out


def expected():
    found = {}
    path = HERE / "out" / "learned-ensemble.json"
    for case in json.loads(path.read_text(encoding="utf-8")):
        verdicts = case["scorers"]["departure"]
        found[f"e2e-{case['key']}"] = verdicts["true_date"]["verdict"]
        found[f"e2e-{case['key']}-early"] = verdicts["early_date"]["verdict"]
    return found


def main():
    store.save = quiet_save
    record.write = quiet_write
    backend = EngineBackend()
    started = time.time()
    accepted = backend.submit_batch(claims(), "priority end-to-end")
    while backend.batch(accepted.batch_id).state != "done":
        time.sleep(5)
    batch = backend.batch(accepted.batch_id)
    verdicts = expected()
    rows = []
    for row in sorted(batch.rows, key=lambda row: -(row.priority or 0)):
        same = row.verdict == verdicts.get(row.claim_id)
        rows.append(
            [
                row.claim_id,
                row.verdict,
                verdicts.get(row.claim_id),
                same,
                row.priority,
                row.probability,
                row.changed_share,
            ]
        )
        print(
            f"{row.priority!s:>7}  {row.verdict!s:15} as back-test: {same}  probability"
            f" {row.probability!s:>6}  changed {row.changed_share!s:>6}  {row.claim_id}"
        )
    true = [row[4] for row in rows if not row[0].endswith("-early")]
    early = [row[4] for row in rows if row[0].endswith("-early")]
    pairs = sum((a > b) + 0.5 * (a == b) for a in true for b in early) / (len(true) * len(early))
    chance = {
        kind: [row[5] for row in rows if row[0].endswith("-early") == early and row[5] is not None]
        for kind, early in [["true", False], ["early", True]]
    }
    summary = {
        "priority_scorer": batch.priority_scorer,
        "true_above_early": round(pairs, 3),
        "mean_probability": {
            kind: round(float(np.mean(values)), 3) if values else None
            for kind, values in chance.items()
        },
        "verdicts_as_backtest": all(row[3] for row in rows),
        "seconds": round(time.time() - started),
        "rows": rows,
    }
    path = HERE / "out" / f"batch-priority-{batch.priority_scorer}.json"
    path.write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(summary["priority_scorer"], summary["true_above_early"], summary["verdicts_as_backtest"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
