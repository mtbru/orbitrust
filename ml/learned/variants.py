"""
Train input variants of the learned scorer on the same windows and
report validation and test-window AUC.

Every variant takes UNOSAT classes 1 and 2 as positives and the
settings of train.py (epochs, batch, rate, decay, seed, weights):

- s1: the two departure channels, as cnn_c12;
- s1s2: plus the six Sentinel-2 channels of s2.py;
- s1s2_drop: as s1s2, the S2 channels zeroed in DROP_SHARE of the
  training windows, so the model also works without Sentinel-2;
- s1_size: s1 with the size of the change in the head
  (learned.magnitudes) and synthetic steps: in STEP_SHARE of the
  negative training windows a uniform step of STEP_LOW to STEP_HIGH
  departure units over a centre square, labelled positive;
- s1s2_size: s1s2_drop with the same two additions.

The epoch is chosen on the validation area; the test windows are
scored once, with the chosen epoch.

Usage: python ml/learned/variants.py --variants s1,s1s2 [--folder
learned-v2]
"""

import sys
import json
import time
import argparse
from pathlib import Path

import torch
import numpy as np
from torch import nn
from sklearn.metrics import roc_auc_score

import train
from orbitrust import learned
from orbitrust.config import settings

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "ml" / "learned" / "variants.json"
POSITIVES = [1, 2]
S1_CHANNELS = 2
S2_CHANNELS = 6
DROP_SHARE = 0.3
STEP_SHARE = 0.1
STEP_LOW = 3.0
STEP_HIGH = 8.0
STEP_HALVES = [1, 2, 3]
VARIANTS = {
    "s1": {"s2": False, "drop": 0.0, "size": False},
    "s1s2": {"s2": True, "drop": 0.0, "size": False},
    "s1s2_drop": {"s2": True, "drop": DROP_SHARE, "size": False},
    "s1_size": {"s2": False, "drop": 0.0, "size": True},
    "s1s2_size": {"s2": True, "drop": DROP_SHARE, "size": True},
}


def load(folder, areas, with_s2):
    """Windows of these areas; with_s2 adds the S2 channels."""
    parts = []
    for aoi in areas:
        path = settings().cache / folder / f"{aoi}.npz"
        if not path.exists():
            continue
        found = np.load(path)
        part = {key: found[key] for key in ["x", "damage", "kind"]}
        if with_s2:
            s2 = np.load(settings().cache / folder / f"{aoi}-s2.npz")["s2"]
            part["x"] = np.concatenate([part["x"], s2], axis=1)
        parts.append(part)
    return {key: np.concatenate([part[key] for part in parts]) for key in parts[0]}


def squares():
    """Centre squares of each half size, shape [halves, W, W]."""
    out = np.zeros([len(STEP_HALVES), learned.WINDOW, learned.WINDOW], dtype="float32")
    for index, half in enumerate(STEP_HALVES):
        low = learned.HALF - half
        out[index, low : learned.HALF + half + 1, low : learned.HALF + half + 1] = 1.0
    return torch.from_numpy(out)


def augmented(batch, y, w, setup, positive_weight, shapes):
    """
    Flips, then S2 dropout and synthetic steps as the variant says.
    """
    batch = train.flipped(batch)
    count = len(batch)
    if setup["drop"] > 0:
        dropped = torch.rand(count, device=batch.device) < setup["drop"]
        keep = torch.ones_like(batch)
        keep[dropped, S1_CHANNELS:] = 0.0
        batch = batch * keep
    if setup["size"]:
        chosen = (torch.rand(count, device=batch.device) < STEP_SHARE) & (y < 0.5)
        sign = torch.where(torch.rand(count, device=batch.device) < 0.5, -1.0, 1.0)
        size = STEP_LOW + (STEP_HIGH - STEP_LOW) * torch.rand(count, device=batch.device)
        shape = shapes[torch.randint(len(STEP_HALVES), [count], device=batch.device)]
        step = (chosen * sign * size)[:, None, None, None] * shape[:, None]
        stepped = torch.clamp(batch[:, :S1_CHANNELS] + step, -learned.CLIP, learned.CLIP)
        batch = torch.cat([stepped, batch[:, S1_CHANNELS:]], dim=1)
        y = torch.where(chosen, torch.ones_like(y), y)
        w = torch.where(chosen, torch.full_like(w, positive_weight), w)
    return batch, y, w


def one_epoch(net, data, setup, optimiser, loss, positive_weight, shapes):
    x, y, w = data
    net.train()
    order = torch.randperm(len(x))
    total = 0.0
    for start in range(0, len(x), train.BATCH):
        index = order[start : start + train.BATCH]
        batch, labels, weights = augmented(
            x[index], y[index], w[index], setup, positive_weight, shapes
        )
        optimiser.zero_grad()
        value = (loss(net(batch), labels) * weights).mean()
        value.backward()
        optimiser.step()
        total += value.item() * len(index)
    return total / len(x)


def auc_of(net, x, y):
    net.eval()
    return float(roc_auc_score(y, learned.predict(net, x)))


def valid_share(data):
    """Share of "after" windows whose centre cell has clear S2."""
    after = data["kind"] == "after"
    centre = data["x"][after, S1_CHANNELS + S2_CHANNELS - 1, learned.HALF, learned.HALF]
    return round(float((centre > 0.5).mean()), 3)


def run(name, folder, split):
    setup = VARIANTS[name]
    torch.manual_seed(train.SEED)
    np.random.seed(train.SEED)
    train_data = load(folder, split["train"], setup["s2"])
    valid_data = load(folder, split["validation"], setup["s2"])
    test_data = load(folder, split["test"], setup["s2"])
    train_x, train_y = train.labelled(train_data, POSITIVES)
    train_w = train.weights_of(train_data, POSITIVES)
    valid_x, valid_y = train.labelled(valid_data, POSITIVES)
    test_x, test_y = train.labelled(test_data, POSITIVES)
    positive_weight = float(train_w[train_y > 0.5][0])

    channels = S1_CHANNELS + (S2_CHANNELS if setup["s2"] else 0)
    net = learned.Net(channels, setup["size"])
    loss = nn.BCEWithLogitsLoss(reduction="none")
    optimiser = torch.optim.Adam(net.parameters(), lr=train.RATE, weight_decay=train.DECAY)
    data = [torch.from_numpy(train_x), torch.from_numpy(train_y), torch.from_numpy(train_w)]
    shapes = squares()
    path = train.WEIGHTS / f"cnn_{name}.pt"
    best = [-1.0, 0]
    history = []
    started = time.time()
    for number in range(1, train.EPOCHS + 1):
        value = one_epoch(net, data, setup, optimiser, loss, positive_weight, shapes)
        score = auc_of(net, valid_x, valid_y)
        history.append(round(score, 4))
        if score > best[0]:
            best = [score, number]
            torch.save(net.state_dict(), path)
        print(
            f"  {name} epoch {number:2d} loss {value:.4f} validation AUC {score:.4f}",
            file=sys.stderr,
        )
    seconds = round(time.time() - started, 1)

    chosen = learned.Net(channels, setup["size"])
    chosen.load_state_dict(torch.load(path))
    out = {
        "variant": name,
        "channels": channels,
        "magnitude": setup["size"],
        "validation_auc": round(best[0], 4),
        "epoch": best[1],
        "test_auc": round(auc_of(chosen, test_x, test_y), 4),
        "seconds": seconds,
        "train_windows": len(train_y),
        "test_windows": len(test_y),
        "validation_history": history,
    }
    if setup["s2"]:
        out["valid_s2"] = {
            "train": valid_share(train_data),
            "validation": valid_share(valid_data),
            "test": valid_share(test_data),
        }
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--variants", default=",".join(VARIANTS))
    parser.add_argument("--folder", default="learned-v2")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args(argv)

    torch.set_num_threads(args.threads)
    split = json.loads(train.SPLIT.read_text(encoding="utf-8"))
    results = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    for name in args.variants.split(","):
        results[name] = run(name, args.folder, split)
        print(
            json.dumps({k: v for k, v in results[name].items() if k != "validation_history"}),
            file=sys.stderr,
        )
        OUT.write_text(json.dumps(results, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
