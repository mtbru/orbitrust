"""
Train an ordinal CNN on signed-departure windows.

Prototype: extends orbitrust.learned.Net with a CORAL head
(K-1 ordered thresholds, shared weights, independent biases). The
ordered label is the inverse of UNOSAT's class number:

    UNOSAT 4 (possible)  -> level 0
    UNOSAT 3 (moderate)  -> level 1
    UNOSAT 2 (severe)    -> level 2
    UNOSAT 1 (destroyed) -> level 3

The three sigmoids predict P(level >= 1), P(level >= 2), P(level >= 3).
P(level = k) = cumulative[k] - cumulative[k+1] (with virtual 1/0 ends).

Reads windows from cache/learned_ordinal/{aoi}.npz (train+validation
split in ORB_ORDINAL_SPLIT or ml/split.json). Writes cnn_ord.pt.

Usage:
    python ml/learned/train_ordinal.py
"""

from __future__ import annotations

import os
import sys
import json
import time
import argparse
from pathlib import Path

import numpy as np
import torch
from torch import nn

from orbitrust import learned
from orbitrust.config import settings
from orbitrust.learned import WIDTH, HALF, DROPOUT, MAGNITUDES, CLIP

ROOT = Path(__file__).resolve().parents[2]
SPLIT = Path(os.environ.get("ORB_ORDINAL_SPLIT", ROOT / "ml" / "split.json"))
WEIGHTS = ROOT / "ml" / "weights"
EPOCHS = 20
BATCH = 128
RATE = 5e-4
DECAY = 1e-3
SEED = 2022
NUM_LEVELS = 5

# UNOSAT class -> ordinal level (0 lowest, 4 highest).
# 0 = undamaged (added by build_windows_ordinal as 'before' at labeled points)
LEVEL_OF = {0: 0, 4: 1, 3: 2, 2: 3, 1: 4}


class OrdinalNet(nn.Module):
    """Same body as learned.Net; CORAL or softmax head over 4 classes."""

    def __init__(self, channels: int = 2, head: str = "coral"):
        super().__init__()
        self.head_kind = head
        self.body = nn.Sequential(
            nn.Conv2d(channels, WIDTH, 3, padding=1),
            nn.BatchNorm2d(WIDTH),
            nn.ReLU(),
            nn.Conv2d(WIDTH, WIDTH, 3, padding=1),
            nn.BatchNorm2d(WIDTH),
            nn.ReLU(),
            nn.Conv2d(WIDTH, 2 * WIDTH, 3, padding=1),
            nn.BatchNorm2d(2 * WIDTH),
            nn.ReLU(),
        )
        self.features = nn.Sequential(
            nn.Dropout(DROPOUT),
            nn.Linear(4 * WIDTH, WIDTH),
            nn.ReLU(),
        )
        if head == "coral":
            self.weight = nn.Linear(WIDTH, 1, bias=False)
            self.biases = nn.Parameter(torch.zeros(NUM_LEVELS - 1))
        elif head == "softmax":
            self.classifier = nn.Linear(WIDTH, NUM_LEVELS)
        else:
            raise ValueError(f"unknown head {head!r}")

    def features_of(self, x: torch.Tensor) -> torch.Tensor:
        body = self.body(x)
        parts = torch.cat([body[:, :, HALF, HALF], body.mean(dim=[2, 3])], dim=1)
        return self.features(parts)

    def logits(self, x: torch.Tensor) -> torch.Tensor:
        feat = self.features_of(x)
        if self.head_kind == "coral":
            return self.weight(feat) + self.biases
        return self.classifier(feat)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.logits(x)

    def class_probabilities(self, x: torch.Tensor) -> torch.Tensor:
        """P(level = k) for k in {0, ..., K-1}."""
        logits = self.logits(x)
        if self.head_kind == "coral":
            cumul = torch.sigmoid(logits)
            cumul, _ = torch.cummin(cumul, dim=1)
            ones = torch.ones(cumul.shape[0], 1, device=cumul.device, dtype=cumul.dtype)
            zeros = torch.zeros(cumul.shape[0], 1, device=cumul.device, dtype=cumul.dtype)
            padded = torch.cat([ones, cumul, zeros], dim=1)
            return padded[:, :-1] - padded[:, 1:]
        return torch.softmax(logits, dim=1)


def coral_targets(levels: np.ndarray) -> np.ndarray:
    """Cumulative binary targets: t[k] = 1 if level >= k+1."""
    thresholds = np.arange(1, NUM_LEVELS)
    return (levels[:, None] >= thresholds[None, :]).astype("float32")


def load_split(roles):
    xs, ys, aois = [], [], []
    for role in roles:
        for aoi in json.loads(SPLIT.read_text())[role]:
            path = settings().cache / "learned_ordinal" / f"{aoi}.npz"
            if not path.exists():
                continue
            d = np.load(path)
            mask = np.isin(d["damage"], list(LEVEL_OF.keys()))
            xs.append(d["x"][mask].astype("float32"))
            levels = np.array([LEVEL_OF[int(c)] for c in d["damage"][mask]], dtype="int64")
            ys.append(levels)
            aois.append([aoi] * int(mask.sum()))
    if not xs:
        raise SystemExit("no training windows found in cache/learned_ordinal")
    return np.concatenate(xs), np.concatenate(ys)


def flipped(batch):
    for axis in [-1, -2]:
        chosen = torch.rand(len(batch), device=batch.device) < 0.5
        batch = torch.where(chosen[:, None, None, None], batch.flip(axis), batch)
    return batch


def epoch_coral(net, x, targets, weights, optimiser, loss):
    net.train()
    order = torch.randperm(len(x), device=x.device)
    total = 0.0
    for start in range(0, len(x), BATCH):
        idx = order[start : start + BATCH]
        batch = flipped(x[idx])
        optimiser.zero_grad()
        logits = net(batch)
        value = (loss(logits, targets[idx]).mean(dim=1) * weights[idx]).mean()
        value.backward()
        optimiser.step()
        total += value.item() * len(idx)
    return total / len(x)


def epoch_softmax(net, x, y, weights, optimiser, loss):
    net.train()
    order = torch.randperm(len(x), device=x.device)
    total = 0.0
    for start in range(0, len(x), BATCH):
        idx = order[start : start + BATCH]
        batch = flipped(x[idx])
        optimiser.zero_grad()
        logits = net(batch)
        value = (loss(logits, y[idx]) * weights[idx]).mean()
        value.backward()
        optimiser.step()
        total += value.item() * len(idx)
    return total / len(x)


def thresholded_aucs(net, x, y):
    from sklearn.metrics import roc_auc_score

    net.eval()
    with torch.no_grad():
        if net.head_kind == "coral":
            logits = net(x).cpu().numpy()
        else:
            # Threshold AUCs via P(level >= k+1) from softmax
            probs = torch.softmax(net(x), dim=1).cpu().numpy()
            logits = np.stack([probs[:, k + 1:].sum(axis=1) for k in range(NUM_LEVELS - 1)], axis=1)
    out = []
    for k in range(NUM_LEVELS - 1):
        target = (y.cpu().numpy() >= k + 1).astype("int")
        if 0 < target.sum() < len(target):
            out.append(float(roc_auc_score(target, logits[:, k])))
        else:
            out.append(float("nan"))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--out", default="cnn_ord.pt")
    parser.add_argument("--head", choices=["coral", "softmax"], default="coral")
    parser.add_argument("--epochs", type=int, default=EPOCHS)
    args = parser.parse_args(argv)

    torch.manual_seed(SEED)
    np.random.seed(SEED)

    train_x, train_y = load_split(["train"])
    valid_x, valid_y = load_split(["validation"])
    print(f"head={args.head}  train {len(train_y)} windows, validation {len(valid_y)} windows",
          file=sys.stderr)
    for level in range(NUM_LEVELS):
        print(f"  train level {level}: {int((train_y == level).sum())}", file=sys.stderr)

    train_targets = coral_targets(train_y)
    class_counts = np.bincount(train_y, minlength=NUM_LEVELS)
    inv = (len(train_y) / np.maximum(class_counts, 1)).astype("float32")
    sample_w = inv[train_y] / inv[train_y].mean()

    dev = learned.device()
    x = torch.from_numpy(train_x).to(dev)
    y = torch.from_numpy(train_y).to(dev)
    t = torch.from_numpy(train_targets).to(dev)
    w = torch.from_numpy(sample_w).to(dev)
    vx = torch.from_numpy(valid_x).to(dev)
    vy = torch.from_numpy(valid_y).to(dev)

    net = OrdinalNet(head=args.head).to(dev)
    if args.head == "coral":
        loss = nn.BCEWithLogitsLoss(reduction="none")
    else:
        loss = nn.CrossEntropyLoss(reduction="none")
    optimiser = torch.optim.Adam(net.parameters(), lr=RATE, weight_decay=DECAY)

    WEIGHTS.mkdir(parents=True, exist_ok=True)
    out = WEIGHTS / args.out
    best = -1.0
    started = time.time()
    history = []
    for n in range(1, args.epochs + 1):
        if args.head == "coral":
            value = epoch_coral(net, x, t, w, optimiser, loss)
        else:
            value = epoch_softmax(net, x, y, w, optimiser, loss)
        aucs = thresholded_aucs(net, vx, vy)
        score = float(np.nanmean(aucs))
        history.append({"epoch": n, "loss": round(value, 4), "val_aucs": [round(a, 4) for a in aucs]})
        if score > best:
            best = score
            torch.save(net.state_dict(), out)
        print(f"  epoch {n:2d} loss {value:.4f} val AUCs {aucs} mean {score:.4f}", file=sys.stderr)
    seconds = round(time.time() - started, 1)
    (WEIGHTS / args.out.replace(".pt", "_metrics.json")).write_text(
        json.dumps({"best_mean_auc": round(best, 4), "seconds": seconds, "history": history}, indent=1)
    )
    print(f"best mean val AUC {best:.4f} in {seconds} s, saved {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
