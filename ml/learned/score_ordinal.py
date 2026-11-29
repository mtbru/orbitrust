"""
Score one or more claims with the 5-class ordinal CNN prototype.

Pipeline:
  1. engine.prepare(claim) → stack of signed-departure windows at the mask centre.
  2. Ordinal 5-class softmax (ml/weights/cnn_ord_sm.pt) → per-pass P(level=k)
     for k in {undamaged, possible, moderate, severe, destroyed}.
  3. Gate: keep only passes where the binary cnn_c12 rank among 300 neighbours
     is >= GATE (0.95). On ungated passes the ordinal output is unreliable.
  4. Aggregate across gated post-event passes: both mean and max.

Returns a dict per claim with:
  ordinal_mean, ordinal_max      — list of 5 floats (undamaged..destroyed)
  argmax_mean, argmax_max         — level name
  gated_passes, total_post_passes — ints
  pre_event_mean                  — list of 5 floats (reference baseline)

CLI usage (prints a table):
    python -m ml.learned.score_ordinal demo/claims.json
    python -m ml.learned.score_ordinal demo/claims.json --claim demo-kharkiv-epicentr-1

Not yet plumbed into engine.damage() / the certificate; the frontend can
call this module directly, or the output can be computed inside
engine.run() by replacing the Damage block.
"""

from __future__ import annotations

import sys
import json
import argparse
from pathlib import Path
from datetime import datetime, timezone

import numpy as np
import torch

from orbitrust import engine, learned, scoring
from orbitrust.contracts import Claim
from orbitrust.scorers.learned_cnn import mask_centres

from ml.learned.train_ordinal import OrdinalNet, NUM_LEVELS

ROOT = Path(__file__).resolve().parents[2]
WEIGHTS = ROOT / "ml" / "weights" / "cnn_ord_sm.pt"
LEVELS = ["undamaged", "possible", "moderate", "severe", "destroyed"]
GATE = 0.95
BINARY_SCORER = "cnn_c12"


def load_model(path: Path = WEIGHTS) -> OrdinalNet:
    net = OrdinalNet(head="softmax")
    net.load_state_dict(torch.load(path, map_location="cpu"))
    return net.eval()


def score_claim(claim: Claim, net: OrdinalNet, binary=None) -> dict:
    binary = binary or scoring.scorer(BINARY_SCORER)
    prepared = engine.prepare(claim)
    maps = learned.departure_cells(prepared.stack)
    rows, cols = mask_centres(prepared.mask[None])
    windows = learned.windows(maps, rows, cols)[:, 0].astype("float32")
    known = learned.centre_known(maps, rows, cols)[:, 0]

    with torch.no_grad():
        probs = net.class_probabilities(torch.from_numpy(windows)).numpy()

    analysis = engine.analyse_prepared(prepared, binary)
    ranks = analysis.decision.calls.rank

    event = datetime.combine(claim.claimed_date, datetime.min.time(), timezone.utc)
    times = prepared.stack.times
    pre = [i for i in range(len(times)) if times[i] < event and known[i]]
    post = [i for i in range(len(times)) if times[i] >= event and known[i] and prepared.test[i]]
    gated = [i for i in post if float(ranks[i]) >= GATE]

    def agg(idx, how):
        if not idx:
            return [None] * NUM_LEVELS, None
        row = (probs[idx].mean(axis=0) if how == "mean" else probs[idx].max(axis=0))
        return [round(float(v), 4) for v in row], LEVELS[int(np.argmax(row))]

    mean_vals, argmax_mean = agg(gated, "mean")
    max_vals, argmax_max = agg(gated, "max")
    pre_mean = probs[pre].mean(axis=0) if pre else None

    return {
        "claim_id": claim.claim_id,
        "label": claim.label,
        "claimed_date": str(claim.claimed_date),
        "area_m2": round(float(prepared.area), 1),
        "cells": int(prepared.mask.sum()),
        "levels": LEVELS,
        "gate": GATE,
        "gated_passes": len(gated),
        "total_post_passes": len(post),
        "ordinal_mean": mean_vals,
        "argmax_mean": argmax_mean,
        "ordinal_max": max_vals,
        "argmax_max": argmax_max,
        "pre_event_mean": (
            [round(float(v), 4) for v in pre_mean] if pre_mean is not None else None
        ),
    }


def print_report(results: list[dict]) -> None:
    for r in results:
        print(f"\n{'='*80}")
        print(f"{r['label']}   (claim {r['claim_id']}, {r['claimed_date']})")
        print(f"  area {r['area_m2']} m², {r['cells']} cells")
        if r["gated_passes"] == 0:
            print(f"  → {r['gated_passes']}/{r['total_post_passes']} post-event passes crossed the"
                  f" binary gate ({r['gate']}); ordinal result suppressed.")
            continue
        print(f"  gated post-event passes: {r['gated_passes']}/{r['total_post_passes']}")
        print(f"  {'level':<12}  {'mean':>6}  {'max':>6}")
        for i, name in enumerate(LEVELS):
            print(f"  {name:<12}  {r['ordinal_mean'][i]:>6.3f}  {r['ordinal_max'][i]:>6.3f}")
        print(f"  argmax (mean): {r['argmax_mean']}   argmax (max): {r['argmax_max']}")
        if r["pre_event_mean"]:
            pre = dict(zip(LEVELS, r["pre_event_mean"]))
            print(f"  pre-event mean (reference): " + "  ".join(f"{k}: {v:.2f}" for k, v in pre.items()))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("claims_json", help="A demo/claims.json-style file or a single-claim JSON")
    parser.add_argument("--claim", help="Score only this claim_id", default=None)
    parser.add_argument("--json", action="store_true", help="Output JSON instead of a table")
    args = parser.parse_args(argv)

    data = json.loads(Path(args.claims_json).read_text(encoding="utf-8"))
    items = data["claims"] if "claims" in data else [data]
    if args.claim:
        items = [c for c in items if c["claim_id"] == args.claim]
        if not items:
            print(f"no claim {args.claim!r} in {args.claims_json}", file=sys.stderr)
            return 1

    net = load_model()
    binary = scoring.scorer(BINARY_SCORER)
    results = [score_claim(Claim.model_validate(c), net, binary) for c in items]

    if args.json:
        print(json.dumps(results, indent=1))
    else:
        print_report(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
