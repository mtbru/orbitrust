"""
Learning curve of cnn_c12: the validation AUC when the network trains
on a share of the training places.

Places (a UNOSAT point or an OSM building with all its windows) are
drawn at random per share, so windows of one place stay together.
Settings and validation as in train.py; nothing is saved but the curve.

Usage:
    python ml/learned/curve.py --shares 0.125,0.25,0.5,1
"""

import sys
import json
import time
import argparse
from pathlib import Path

import torch
import numpy as np
from torch import nn

import train
from orbitrust import learned

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "ml" / "learned" / "curve.json"
SEED = 2022


def subset(data, share, generator):
    """The windows of a random share of the places."""
    places = np.unique(data["site"])
    chosen = set(generator.permutation(places)[: max(1, int(round(share * len(places))))])
    keep = np.array([site in chosen for site in data["site"]])
    return {key: value[keep] for key, value in data.items()}, len(chosen)


def fit(data, valid_x, valid_y):
    """Best validation AUC over the epochs of train.py."""
    torch.manual_seed(SEED)
    x_np, y_np = train.labelled(data, train.POSITIVES["c12"])
    w_np = train.weights_of(data, train.POSITIVES["c12"])
    device = learned.device()
    x = torch.from_numpy(x_np).to(device)
    y = torch.from_numpy(y_np).to(device)
    w = torch.from_numpy(w_np).to(device)
    net = learned.Net().to(device)
    loss = nn.BCEWithLogitsLoss(reduction="none")
    optimiser = torch.optim.Adam(net.parameters(), lr=train.RATE, weight_decay=train.DECAY)
    best = -1.0
    for _ in range(train.EPOCHS):
        train.cool_down()
        train.epoch(net, x, y, w, optimiser, loss)
        best = max(best, train.evaluate(net, valid_x, valid_y))
    return best, len(y_np), int(y_np.sum())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--shares", default="0.125,0.25,0.5,1")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args(argv)

    torch.set_num_threads(args.threads)
    split = json.loads(train.SPLIT.read_text(encoding="utf-8"))
    data = train.load(split["train"])
    valid_x, valid_y = train.labelled(train.load(split["validation"]), train.POSITIVES["c12"])
    generator = np.random.default_rng(SEED)
    out = []
    for share in [float(value) for value in args.shares.split(",")]:
        started = time.time()
        part, places = subset(data, share, generator)
        best, windows, positives = fit(part, valid_x, valid_y)
        out.append(
            {
                "share": share,
                "places": places,
                "windows": windows,
                "positives": positives,
                "best_validation_auc": round(best, 4),
                "seconds": round(time.time() - started, 1),
            }
        )
        print(out[-1], file=sys.stderr)
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
